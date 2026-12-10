import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from runtime.b2.lifecycle import StopLatch, run_lifecycle

CHILD=Path(__file__).parent/"fixtures/lifecycle_child.py"
DRIVER="""from runtime.b2.lifecycle import StopLatch,run_lifecycle
import sys
latch=StopLatch(); latch.install()
r=run_lifecycle([sys.executable,sys.argv[1],sys.argv[2],sys.argv[3]],latch,
                safe_line=b'B2_FIXTURE_SAFE',ready_timeout=.15,stop_timeout=.25 if sys.argv[2] in ('no_safe','partial') else 2)
sys.exit(r.exit_code)
"""

class LifecycleTests(unittest.TestCase):
    def test_container_start_deadline_returns_without_safe_signal(self):
        import unittest.mock as mock
        latch=StopLatch();lines=[]
        # A short-lived worker would naturally exit later. The container
        # boundary returns immediately instead of waiting for it indefinitely.
        actual=subprocess.Popen;children=[]
        def launch(*a,**kw):
            child=actual(*a,**kw);children.append(child);return child
        try:
            started=time.monotonic()
            with mock.patch("runtime.b2.lifecycle.subprocess.Popen",side_effect=launch):
                r=run_lifecycle([sys.executable,"-c","import time; time.sleep(1.5)"],latch,
                    safe_line=b"not ready",ready_timeout=.12,container_deadlines=True,emit=lines.append)
            self.assertEqual(r.outcome,"START_TIMEOUT")
            self.assertLess(time.monotonic()-started,1)
            self.assertFalse(r.signal_sent)
            self.assertNotEqual(r.exit_code,0)
        finally:
            for p in children:
                if p.poll() is None:p.kill()
                p.wait()

    def test_container_stop_deadline_returns_without_unsafe_signal(self):
        import unittest.mock as mock
        latch=StopLatch();lines=[];children=[];actual=subprocess.Popen
        def launch(*a,**kw):
            p=actual(*a,**kw);children.append(p);latch.request();return p
        try:
            started=time.monotonic()
            with mock.patch("runtime.b2.lifecycle.subprocess.Popen",side_effect=launch):
                r=run_lifecycle([sys.executable,"-c","import time; time.sleep(1.5)"],latch,
                    safe_line=b"not ready",ready_timeout=5,stop_timeout=.12,container_deadlines=True,emit=lines.append)
            self.assertEqual(r.outcome,"STOP_TIMEOUT")
            self.assertLess(time.monotonic()-started,1)
            self.assertFalse(r.signal_sent)
            self.assertTrue(r.stop_timed_out)
        finally:
            for p in children:
                if p.poll() is None:p.kill()
                p.wait()

    def test_failed_launch_emits_bounded_diagnostic_tail(self):
        diagnostics=[]
        result=run_lifecycle([sys.executable,"-c","import sys; print('x'*20000); print('Proton error: missing driver'); sys.exit(9)"],
            StopLatch(),safe_probe=lambda _:False,signal_guard=lambda _:False,diagnostic=diagnostics.append,emit=lambda _:None)
        self.assertEqual(result.exit_code,9)
        self.assertIn(b"Proton error: missing driver",diagnostics)
        self.assertLessEqual(sum(map(len,diagnostics)),16384)

    def test_pending_stop_cancels_before_spawn(self):
        latch=StopLatch()
        latch.request()
        r=run_lifecycle(["/not-a-real-executable"],latch,safe_line=b"B2_FIXTURE_SAFE")
        self.assertEqual(r.outcome,"CANCELLED_BEFORE_START")
        self.assertIsNone(r.child_returncode)
        self.assertEqual(r.exit_code,0)

    def exercise(self,mode,wait_for,signals,driver=DRIVER):
        with tempfile.TemporaryDirectory() as d:
            events=Path(d)/"events.jsonl"
            p=subprocess.Popen([sys.executable,"-c",driver,str(CHILD),mode,str(events)],
                               stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
            out=b""
            sel=selectors.DefaultSelector()
            sel.register(p.stdout,selectors.EVENT_READ)
            try:
                deadline=time.monotonic()+12
                sent=False
                while time.monotonic()<deadline:
                    if not sent and wait_for is not None and wait_for in out:
                        for sig in signals:
                            os.killpg(p.pid,sig)
                            time.sleep(.02)
                        sent=True
                    if p.poll() is not None:
                        out+=p.stdout.read()
                        break
                    for key,_ in sel.select(.05):
                        chunk=os.read(key.fd,65536)
                        if chunk: out+=chunk
                else:
                    self.fail("supervisor process hung: "+out.decode(errors="replace"))
                if wait_for is not None: self.assertTrue(sent,out.decode())
                parsed=[json.loads(x) for x in events.read_text().splitlines()] if events.exists() else []
                return p.returncode,out.decode(),parsed,p.pid
            finally:
                if p.poll() is None:
                    p.kill(); p.wait()
                sel.close(); p.stdout.close()

    def test_early_stop_latched_until_safe_and_sent_once(self):
        rc,log,events,parent=self.exercise("early",b"B2_CHILD_STARTED",[signal.SIGINT,signal.SIGTERM,signal.SIGINT])
        self.assertEqual(rc,0,log)
        self.assertEqual([e["event"] for e in events],["child_started","safe","signal","exit"])
        self.assertEqual(events[2]["signal"],"SIGINT")
        self.assertEqual(events[3]["signal_count"],1)
        self.assertNotEqual(events[0]["pgid"],parent)
        self.assertEqual(events[0]["pid"],events[0]["sid"])
        self.assertEqual(log.count("B2_SIGNAL_SENT"),1)
        self.assertIn("outcome=STOPPED",log)
        self.assertNotIn("B2_READY",log)

    def test_running_stop(self):
        rc,log,events,_=self.exercise("normal",b"B2_SIM_SAFEPOINT",[signal.SIGINT,signal.SIGINT])
        self.assertEqual(rc,0,log)
        self.assertEqual(events[-1]["signal_count"],1)
        self.assertIn("outcome=STOPPED",log)

    def test_stop_timeout_never_sends_to_unsafe_child(self):
        rc,log,events,_=self.exercise("no_safe",b"B2_CHILD_STARTED",[signal.SIGINT])
        self.assertNotEqual(rc,0)
        self.assertIn("B2_STOP_TIMEOUT",log)
        self.assertIn("SAVE_UNVERIFIED",log)
        self.assertNotIn("B2_SIGNAL_SENT",log)
        self.assertEqual(events[-1]["event"],"natural_exit")

    def test_incomplete_line_is_not_a_safe_point(self):
        rc,log,events,_=self.exercise("partial",b"B2_CHILD_STARTED",[signal.SIGINT])
        self.assertNotEqual(rc,0)
        self.assertNotIn("B2_SIM_SAFEPOINT",log)
        self.assertNotIn("B2_SIGNAL_SENT",log)

    def test_runner_nonzero_is_preserved(self):
        rc,log,events,_=self.exercise("error",None,[])
        self.assertEqual(rc,7,log)
        self.assertIn("runner_rc=7",log)
        self.assertNotIn("B2_SIM_SAFEPOINT",log)

    def test_external_safety_probe_and_guard(self):
        driver = """from runtime.b2.lifecycle import StopLatch,run_lifecycle
import pathlib,sys
latch=StopLatch(); latch.install()
events=pathlib.Path(sys.argv[3])
def has_safe(pid):
    return events.exists() and '"event": "safe"' in events.read_text()
r=run_lifecycle([sys.executable,sys.argv[1],sys.argv[2],sys.argv[3]],latch,
                safe_probe=has_safe,signal_guard=has_safe,safe_label="B2_TEST_EXTERNAL_SAFE",
                ready_timeout=.15,stop_timeout=2)
sys.exit(r.exit_code)
"""
        rc,log,events,_=self.exercise("early",b"B2_CHILD_STARTED",[signal.SIGINT],driver)
        self.assertEqual(rc,0,log)
        self.assertIn("B2_TEST_EXTERNAL_SAFE",log)
        self.assertNotIn("B2_SIM_SAFEPOINT",log)
        self.assertEqual(events[-1]["signal_count"],1)

    def test_external_guard_never_signals_wrong_target(self):
        driver = """from runtime.b2.lifecycle import StopLatch,run_lifecycle
import pathlib,sys
latch=StopLatch(); latch.install()
events=pathlib.Path(sys.argv[3])
def has_safe(pid):
    return events.exists() and '"event": "safe"' in events.read_text()
r=run_lifecycle([sys.executable,sys.argv[1],sys.argv[2],sys.argv[3]],latch,
                safe_probe=has_safe,signal_guard=lambda pid: False,
                safe_label="B2_TEST_EXTERNAL_SAFE",ready_timeout=.15,stop_timeout=.25)
sys.exit(r.exit_code)
"""
        rc,log,events,_=self.exercise("early",b"B2_CHILD_STARTED",[signal.SIGINT],driver)
        self.assertEqual(rc,9,log)
        self.assertIn("B2_STOP_TIMEOUT",log)
        self.assertNotIn("B2_SIGNAL_SENT",log)
        self.assertNotIn("signal",[e["event"] for e in events])

    def exercise_drain(self, scenario):
        # Real runner receives SIGINT; a separate-session helper models a
        # residual Wine process. The audit owns/reaps only this test helper.
        driver = """from runtime.b2.lifecycle import StopLatch,run_lifecycle
import subprocess,sys,time
latch=StopLatch(); latch.install()
helper=None
calls=0
scenario=SCENARIO
def residual():
    global helper,calls
    calls+=1
    if helper is None:
        helper=subprocess.Popen([sys.executable,"-c","import time; time.sleep(.45)"],start_new_session=True)
    if scenario=="unknown" and calls==1:
        return None
    return helper.poll() is None
kwargs=dict(residual_check=residual)
if scenario!="legacy":
    kwargs["verify_drain"]=True
try:
    r=run_lifecycle([sys.executable,sys.argv[1],sys.argv[2],sys.argv[3]],latch,
                    safe_line=b'B2_FIXTURE_SAFE',ready_timeout=.15,
                    stop_timeout=.25 if scenario=="timeout" else 2,**kwargs)
    sys.exit(r.exit_code)
finally:
    if helper is not None:
        helper.wait(timeout=2)
""".replace("SCENARIO",repr(scenario))
        return self.exercise("normal",b"B2_SIM_SAFEPOINT",[signal.SIGINT],driver)

    def test_verified_bounded_process_drain_is_distinct_from_immediate_stop(self):
        rc, log, events, _ = self.exercise_drain("verified")
        self.assertEqual(rc, 0,log)
        self.assertIn("B2_RESIDUAL_GROUP",log)
        self.assertIn("B2_PROCESS_DRAIN_COMPLETE observed=1",log)
        self.assertIn("B2_NO_LIVE_RESIDUAL_PROCESSES",log)
        self.assertIn("outcome=STOPPED_DRAINED runner_rc=0 exit=0 save=SAVE_STATUS_UNSPECIFIED",log)
        self.assertEqual(log.count("B2_SIGNAL_SENT"),1)
        self.assertEqual(events[-1]["signal_count"],1)

    def test_drain_after_existing_stop_deadline_is_not_success(self):
        rc, log, _, _ = self.exercise_drain("timeout")
        self.assertEqual(rc,75,log)
        self.assertIn("B2_STOP_TIMEOUT",log)
        self.assertIn("outcome=STOP_TIMEOUT runner_rc=0",log)
        self.assertNotIn("outcome=STOPPED",log)

    def test_unknown_process_audit_stays_unverified_even_after_empty_scan(self):
        rc, log, _, _ = self.exercise_drain("unknown")
        self.assertEqual(rc,75,log)
        self.assertIn("B2_PROCESS_DRAIN_UNVERIFIED",log)
        self.assertIn("outcome=STOP_UNVERIFIED",log)
        self.assertNotIn("outcome=STOPPED",log)

    def test_legacy_residual_callback_is_not_implicitly_upgraded(self):
        rc, log, _, _ = self.exercise_drain("legacy")
        self.assertEqual(rc,75,log)
        self.assertIn("outcome=STOP_UNVERIFIED",log)
        self.assertNotIn("outcome=STOPPED",log)
