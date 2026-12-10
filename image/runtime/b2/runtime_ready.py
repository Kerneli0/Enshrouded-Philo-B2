"""Instance-local fresh log and Proton process readiness, without host permits."""
import os
from pathlib import Path
import stat
import re
import tempfile
from collections import Counter
from . import config
from .game_probe import FreshGameLog, find_game, remaining_processes

class RuntimePreparationError(RuntimeError):pass

def need(ok,code):
    if not ok:raise RuntimePreparationError(code)

def safe_child(volume,path):
    try:
        need(path.is_relative_to(volume) and path!=volume,"VOLUME_SUBPATH")
        return config.safe_dir(volume,str(path.relative_to(volume)))
    except (ValueError,config.ConfigError):raise RuntimePreparationError("VOLUME_SUBPATH") from None

# Only generations created by this version are eligible for retention.
HISTORY_COUNT=16
HISTORY_BYTES=128*1024**2
MANAGED=re.compile(r"managed-v2-([0-9]{20})-[a-z0-9_]{8}")
MAX_HISTORY_SEQUENCE=10**20-1

HISTORY_LOG="enshrouded_server.log"
HISTORY_RECEIPT=".philo-generation"

def history_record(name):
    return ("philo-log-generation-2 "+name+"\n").encode("ascii")

def new_history_generation(history):
    # The supervisor holds the instance lock across rotation and pruning.
    # Derive the next ordinal from surviving names (including interrupted
    # generations), not wall-clock time, mtime or a mutable counter file.
    last=max((int(m.group(1)) for name in os.listdir(history)
              if (m:=MANAGED.fullmatch(name))),default=0)
    # An exhausted/foreign namespace must not prevent game startup. Preserve
    # the log as an unmanaged generation instead of wrapping/reusing ordinals.
    prefix=f"managed-v2-{last+1:020d}-" if last<MAX_HISTORY_SEQUENCE else "generation-"
    return Path(tempfile.mkdtemp(prefix=prefix,dir=history))

def managed_generation(history_fd,name):
    """Open a recognized generation by dirfd, never follow a link."""
    if not MANAGED.fullmatch(name):return None
    fd=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=history_fd)
    try:
        st=os.fstat(fd)
        if st.st_dev!=os.fstat(history_fd).st_dev:return None
        if set(os.listdir(fd))!={HISTORY_LOG,HISTORY_RECEIPT}:return None
        receipt=os.open(HISTORY_RECEIPT,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        try:
            r=os.fstat(receipt);expected=history_record(name)
            if not stat.S_ISREG(r.st_mode) or r.st_nlink!=1 or r.st_dev!=st.st_dev or r.st_size!=len(expected):return None
            if os.read(receipt,len(expected)+1)!=expected:return None
        finally:os.close(receipt)
        log=os.stat(HISTORY_LOG,dir_fd=fd,follow_symlinks=False)
        if not stat.S_ISREG(log.st_mode) or log.st_nlink!=1 or log.st_dev!=st.st_dev:return None
        result=(fd,config.stamp(st),config.stamp(log),log.st_size)
        fd=None
        return result
    finally:
        if fd is not None:os.close(fd)

def prune_history(history):
    # Retention is best effort. Missing/malformed receipts, unexpected files,
    # legacy generations, links and mounts are retained for manual review.
    fd=os.open(history,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        candidates=[]
        names=os.listdir(fd)
        # A restored/merged directory can contain duplicate ordinals. Their
        # relative age is unknowable; retain all ambiguous generations.
        ordinals=Counter(m.group(1) for name in names if (m:=MANAGED.fullmatch(name)))
        for name in names:
            try:
                if os.path.ismount(history/name) or os.path.ismount(history/name/HISTORY_LOG):continue
                match=MANAGED.fullmatch(name)
                if match is None or ordinals[match.group(1)]!=1:continue
                record=managed_generation(fd,name)
                if record is None:continue
                generation,stamp,log_stamp,size=record
                try:candidates.append((int(match.group(1)),name,stamp,log_stamp,size))
                finally:os.close(generation)
            except OSError:continue
        size=sum(x[4] for x in candidates);count=len(candidates)
        for _,name,stamp,log_stamp,bytes_used in sorted(candidates):
            if count<=HISTORY_COUNT and size<=HISTORY_BYTES:break
            try:
                if os.path.ismount(history/name) or os.path.ismount(history/name/HISTORY_LOG):continue
                record=managed_generation(fd,name)
                if record is None:continue
                generation,current,current_log,_=record
                try:
                    if current!=stamp or current_log!=log_stamp:continue
                    if config.stamp(os.stat(name,dir_fd=fd,follow_symlinks=False))!=stamp:continue
                    if config.stamp(os.stat(HISTORY_LOG,dir_fd=generation,follow_symlinks=False))!=log_stamp:continue
                    os.unlink(HISTORY_LOG,dir_fd=generation)
                    os.unlink(HISTORY_RECEIPT,dir_fd=generation)
                    os.fsync(generation)
                    os.rmdir(name,dir_fd=fd);os.fsync(fd)
                    count-=1;size-=bytes_used
                finally:os.close(generation)
            except OSError:continue
    finally:os.close(fd)

def prepare_log(volume,directory):
    # Preserve the previous log first; only prune recognized older generations.
    try:
        directory=safe_child(volume,directory)
        directory.mkdir(parents=True,exist_ok=True,mode=0o750)
        need(safe_child(volume,directory)==directory,"LOG_PATH")
        path=directory/"enshrouded_server.log"
        if not os.path.lexists(path):return path
        st=path.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"LOG_FILE")
        history=safe_child(volume,directory/".b2-history")
        history.mkdir(mode=0o750,exist_ok=True)
        need(safe_child(volume,history)==history,"LOG_HISTORY_PATH")
        generation=new_history_generation(history)
        os.rename(path,generation/path.name)
        config.sync_dir(generation);config.sync_dir(history);config.sync_dir(directory)
        # A crash before writing the receipt leaves an unrecognized generation,
        # which is intentionally retained. Retention failure must not stop play.
        try:
            if MANAGED.fullmatch(generation.name):
                with (generation/HISTORY_RECEIPT).open("xb") as receipt:
                    receipt.write(history_record(generation.name));receipt.flush();os.fsync(receipt.fileno())
                config.sync_dir(generation)
            prune_history(history)
        except OSError:pass
        return path
    except OSError:raise RuntimePreparationError("LOG_PREPARATION_FAILED") from None

def prepare_prefix(volume):
    prefix=safe_child(volume,volume/".steam/compatdata/2278520")
    try:
        prefix.mkdir(mode=0o750,parents=True,exist_ok=True)
        need(safe_child(volume,prefix)==prefix,"PREFIX_PATH")
    except OSError:raise RuntimePreparationError("PREFIX_PREPARATION_FAILED") from None

# The successful game session transition, not a token inside an error message.
ONLINE=re.compile(rb"\[Session\] 'HostOnline' \(up\)!")

class Readiness:
    """Use only the current log generation and one live signal-capable identity.

    Once the safe point was observed, an ordinary log rotation must not make a
    stop signal unsafe. Revalidate the same runner/game identity at signal time.
    """
    def __init__(self,log,emit,proc=Path("/proc"),*,secrets=()):
        self.emit=emit;self.proc=proc
        self.secrets=tuple(sorted({v for v in secrets if isinstance(v,str) and v},key=len,reverse=True))
        self.reader=FreshGameLog(log,marker=ONLINE,on_line=self.forward)
        self.identity=None;self.failed=False;self.candidate_reported=False
        self.residual_reported=False
        self.log_follow_reported=False
    def forward(self,line,prefix="[GAME] "):
        def printable(value):return "".join(c for c in value if c=="\t" or c.isprintable())
        value=printable(line.decode("utf-8",errors="replace"))
        if "password" in value.casefold():value="[password-related log omitted]"
        else:
            for secret in self.secrets:
                secret=printable(secret)
                if secret:value=value.replace(secret,"[redacted]")
        # Do not let user-controlled game text masquerade as the supervisor status.
        value=value.replace("B2_READY: HostOnline","[status text omitted]")
        self.emit(prefix+value)
    def forward_diagnostic(self,line):
        self.forward(line,prefix="[PROTON] ")
    def poll_log(self):
        self.reader.poll()
        if self.identity is not None and self.reader.invalid and not self.log_follow_reported:
            self.log_follow_reported=True
            self.emit("B2_LOG_FOLLOW_FAILED: inspect the game log in the file manager")
    def close(self):self.reader.close()
    def probe(self,runner_pid):
        if self.failed:return False
        if self.identity is not None:return self.signal_guard(runner_pid)
        try:
            candidate=self.reader.poll()
            if self.reader.invalid:
                self.failed=True;self.emit("B2_LOG_GENERATION_INVALID");return False
            if candidate is None:return False
            if not self.candidate_reported:
                self.emit(f"B2_HOSTONLINE_CANDIDATE line={candidate.line_number} sha256={candidate.sha256}")
                self.candidate_reported=True
            p=find_game(self.proc,runner_pid)
            if p is None:return False
            self.identity=(p.pid,p.pgid,p.sid,p.start_ticks)
            self.reader.follow_rotation=True
            self.emit(f"B2_GAME_IDENTITY pid={p.pid} pgid={p.pgid} sid={p.sid} start={p.start_ticks} SIGINT_CAUGHT=1")
            return True
        except (OSError,ValueError,IndexError):
            self.failed=True;self.emit("B2_GAME_EVIDENCE_UNKNOWN");return False
    def signal_guard(self,runner_pid):
        if self.failed or self.identity is None:return False
        try:
            p=find_game(self.proc,runner_pid)
            if p is None:return False
            if (p.pid,p.pgid,p.sid,p.start_ticks)!=self.identity:
                self.failed=True;self.emit("B2_GAME_IDENTITY_DRIFT");return False
            return True
        except (OSError,ValueError,IndexError):
            self.failed=True;self.emit("B2_GAME_EVIDENCE_UNKNOWN");return False
    def residual(self):
        try:
            left=remaining_processes(self.proc,os.getpid())
            if left and not self.residual_reported:
                self.emit("B2_RESIDUAL_PROCESSES count="+str(len(left)));self.residual_reported=True
            return bool(left)
        except (OSError,ValueError,IndexError):return None
