"""Deterministic synthetic child. Never runs a game."""
import json
import os
from pathlib import Path
import signal
import sys
import time

mode, path = sys.argv[1:]
events = Path(path)
count = 0

def record(event, **extra):
    with events.open("a") as f:
        f.write(json.dumps(dict(event=event, **extra))+"\n")
        f.flush()

record("child_started",pid=os.getpid(),pgid=os.getpgrp(),sid=os.getsid(0))
if mode == "error":
    sys.exit(7)
if mode in ("no_safe","no_safe_long"):
    time.sleep(7 if mode=="no_safe_long" else .55)
    record("natural_exit")
    sys.exit(0)
if mode == "partial":
    sys.stdout.write("B2_FIXTURE_SAFE")
    sys.stdout.flush()
    time.sleep(.55)
    sys.exit(0)
# The fake Wine handler is deliberately absent until the safe point.
if mode == "gated":
    deadline=time.monotonic()+15
    while not (events.parent/"release-safe").exists():
        if time.monotonic()>=deadline:
            sys.exit(12)
        time.sleep(.015)
else:
    time.sleep(.35 if mode == "early" else .015)
def handle(sig, frame):
    global count
    count += 1
    record("signal",signal=signal.Signals(sig).name)
signal.signal(signal.SIGINT,handle)
signal.signal(signal.SIGTERM,handle)
record("safe")
print("B2_FIXTURE_SAFE",flush=True)
end=time.monotonic()+(8 if mode in ("gated","normal") else 3)
while not count and time.monotonic()<end:
    time.sleep(.01)
if not count:
    sys.exit(9)
time.sleep(.12)
record("exit",signal_count=count)
sys.exit(0)
