"""Signal-latched lifecycle primitive.

A caller-provided safe point is not by itself proof of game readiness or saved data.
No update, restart, or forced termination is performed by this module.
The production container caller can opt in to a bounded nonzero exit; Docker
then terminates the container namespace, without claiming a successful save.
"""
from dataclasses import dataclass
import os
import selectors
import signal
import subprocess
import time


class StopLatch:
    def __init__(self):
        self.requested_at = None

    def request(self, *_):
        if self.requested_at is None:
            self.requested_at = time.monotonic()

    @property
    def requested(self):
        return self.requested_at is not None

    def install(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, self.request)


@dataclass(frozen=True)
class Result:
    outcome: str
    child_returncode: int | None
    exit_code: int
    safe_seen: bool
    signal_sent: bool
    stop_timed_out: bool


class LineMatcher:
    """Only a complete, exact, bounded current-stream line can be a marker."""
    def __init__(self, marker, max_line=4096):
        self.marker = marker
        self.limit = max_line
        self.buf = bytearray()
        self.dropped = False

    def feed(self, data):
        found = False
        for part in data.splitlines(keepends=True):
            # splitlines() also sees CR; only LF closes a record.
            ends = part.endswith(b"\n")
            body = part[:-1] if ends else part
            if not self.dropped:
                if len(self.buf)+len(body) > self.limit:
                    self.dropped = True
                    self.buf.clear()
                else:
                    self.buf.extend(body)
            if ends:
                if not self.dropped and bytes(self.buf).removesuffix(b"\r") == self.marker:
                    found = True
                self.buf.clear()
                self.dropped = False
        return found


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def run_lifecycle(command, latch, *, safe_line=None, safe_probe=None, signal_guard=None,
                  safe_label="B2_SIM_SAFEPOINT", residual_check=None, verify_drain=False,
                  cwd=None, ready_timeout=300, stop_timeout=90, emit=None, log_pump=None,
                  container_deadlines=False, diagnostic=None):
    if (safe_line is None)==(safe_probe is None):
        raise ValueError("EXACTLY_ONE_SAFE_SOURCE")
    if safe_probe is not None and signal_guard is None:
        raise ValueError("EXTERNAL_SAFE_REQUIRES_SIGNAL_GUARD")
    if verify_drain and residual_check is None:
        raise ValueError("VERIFIED_DRAIN_REQUIRES_NAMESPACE_AUDIT")
    if emit is None:
        def emit(message):
            print(message, flush=True)

    output_tail=bytearray()
    tail_truncated=False
    def finish(outcome, rc, code, safe=False, sent=False, timeout=False):
        if code and diagnostic is not None and output_tail:
            raw=bytes(output_tail)
            if tail_truncated:raw=raw.partition(b"\n")[2]
            for line in raw.splitlines():
                if line:diagnostic(line)
        emit(f"B2_LIFECYCLE_END outcome={outcome} runner_rc={rc} exit={code} save=SAVE_STATUS_UNSPECIFIED")
        return Result(outcome, rc, code, safe, sent, timeout)

    # The latch is installed by the entrypoint before preflight. This check
    # linearizes cancellation versus STARTING (stop after it stays latched).
    if latch.requested:
        return finish("CANCELLED_BEFORE_START", None, 0)
    emit("B2_PHASE STARTING")
    if latch.requested:
        return finish("CANCELLED_BEFORE_START", None, 0)
    try:
        child = subprocess.Popen(command, cwd=cwd, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, bufsize=0)
    except OSError:
        return finish("LAUNCH_FAILED", None, 69)
    emit("B2_CHILD_STARTED")
    started = time.monotonic()
    safe = attempted = sent = timed_out = pending_logged = start_alarm = residual_logged = False
    runner_exit_at = empty_since = None
    audit_unknown = False
    matcher = LineMatcher(safe_line) if safe_line is not None else None
    sel = selectors.DefaultSelector()
    fd = child.stdout.fileno()
    os.set_blocking(fd, False)
    sel.register(fd, selectors.EVENT_READ)
    try:
        while True:
            for _, _ in sel.select(.025):
                try:
                    data = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                if not data:
                    sel.unregister(fd)
                else:
                    if diagnostic is not None:
                        output_tail.extend(data)
                        if len(output_tail)>16384:
                            del output_tail[:-16384];tail_truncated=True
                    if matcher is not None and matcher.feed(data) and not safe:
                        safe = True
                        emit(safe_label)
            if log_pump is not None:log_pump()
            now = time.monotonic()
            rc = child.poll()
            if rc is None and safe_probe is not None and not safe and safe_probe(child.pid):
                safe = True
                emit(safe_label)
            if not safe and not start_alarm and now-started >= ready_timeout:
                start_alarm = True
                emit("B2_STARTING_TIMEOUT")
            if latch.requested:
                if not pending_logged:
                    pending_logged = True
                    emit("B2_STOP_PENDING")
                if not timed_out and now-latch.requested_at >= stop_timeout:
                    timed_out = True
                    emit("B2_STOP_TIMEOUT SAVE_UNVERIFIED")
                if safe and rc is None and not attempted and not timed_out and (signal_guard is None or signal_guard(child.pid)):
                    # A slow external guard must not extend the stop deadline.
                    if time.monotonic()-latch.requested_at >= stop_timeout:
                        timed_out = True
                        emit("B2_STOP_TIMEOUT SAVE_UNVERIFIED")
                        continue
                    attempted = True
                    try:
                        if os.getpgid(child.pid) != child.pid:
                            emit("B2_SIGNAL_GROUP_MISMATCH")
                        else:
                            os.killpg(child.pid, signal.SIGINT)
                            sent = True
                            emit("B2_SIGNAL_SENT SIGINT")
                    except ProcessLookupError:
                        emit("B2_SIGNAL_TARGET_EXITED")
            if container_deadlines:
                if timed_out:
                    return finish("STOP_TIMEOUT",rc,75,safe,sent,True)
                if start_alarm and not latch.requested and rc is None:
                    return finish("START_TIMEOUT",None,75,safe,sent)
            if rc is None:
                continue
            # Preserve runner status and wait for all remaining processes.
            # The complete private-namespace audit is opt-in; legacy group
            # checks do not prove that other sessions have drained.
            if runner_exit_at is None:
                runner_exit_at = time.monotonic()
                if verify_drain:
                    emit(f"B2_RUNNER_EXIT runner_rc={rc}")
            busy = group_alive(child.pid)
            if verify_drain:
                try:
                    external = residual_check()
                except (OSError,ValueError,IndexError):
                    external = None
                if external is not True and external is not False:
                    if not audit_unknown:
                        emit("B2_RESIDUAL_CHECK_UNKNOWN")
                    audit_unknown = True
                    busy = True
                else:
                    busy = busy or external
            elif residual_check is not None:
                busy = busy or residual_check()
            if busy:
                if container_deadlines and now-runner_exit_at >= stop_timeout:
                    emit("B2_PROCESS_DRAIN_TIMEOUT SAVE_UNVERIFIED")
                    return finish("DRAIN_TIMEOUT",rc,75,safe,sent)
                empty_since = None
                if not residual_logged:
                    residual_logged = True
                    emit("B2_RESIDUAL_GROUP SAVE_UNVERIFIED")
                continue
            if verify_drain:
                # Require a stable empty process group AND namespace, with
                # multiple polls separated in time. A later live/unknown
                # result starts the confirmation interval over.
                now = time.monotonic()
                if empty_since is None:
                    empty_since = now
                if now-empty_since < .1:
                    continue
                if latch.requested and not timed_out and now-latch.requested_at >= stop_timeout:
                    timed_out = True
                    emit("B2_STOP_TIMEOUT SAVE_UNVERIFIED")
                if audit_unknown:
                    emit("B2_PROCESS_DRAIN_UNVERIFIED")
                else:
                    emit(f"B2_PROCESS_DRAIN_COMPLETE observed={int(residual_logged)} drain_ms={int((now-runner_exit_at)*1000)}")
                    emit("B2_NO_LIVE_RESIDUAL_PROCESSES")
            code = 128-rc if rc < 0 else rc
            if timed_out:
                return finish("STOP_TIMEOUT",rc,code or 75,safe,sent,True)
            if sent and rc == 0 and not audit_unknown and (not residual_logged or verify_drain):
                return finish("STOPPED_DRAINED" if residual_logged else "STOPPED",rc,0,safe,sent)
            if latch.requested:
                return finish("STOP_UNVERIFIED",rc,code or 75,safe,sent)
            return finish("RUNNER_EXITED",rc,code or 70,safe,sent)
    finally:
        sel.close()
        child.stdout.close()
