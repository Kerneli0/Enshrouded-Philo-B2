"""Current-generation and Linux process evidence.
HostOnline is a candidate, not B2_READY or proof of save.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat

TOKEN=re.compile(rb"(?<![A-Za-z0-9_])HostOnline(?![A-Za-z0-9_])")

@dataclass(frozen=True)
class Candidate:
    line_number: int
    sha256: str

class FreshGameLog:
    """Read only a new regular file, from byte zero, with bounded buffer."""
    def __init__(self,path,*,marker=TOKEN,on_line=None):
        self.path=Path(path)
        self.marker=marker
        self.on_line=on_line
        p=self.path.parent.lstat()
        if not stat.S_ISDIR(p.st_mode) or os.path.lexists(self.path):
            raise ValueError("NON_FRESH_LOG")
        self.parent_id=(p.st_dev,p.st_ino)
        self.fd=None
        self.identity=None
        self.offset=0
        self.buf=bytearray()
        self.dropped=False
        self.lines=0
        self.candidate=None
        self.invalid=False
        self.follow_rotation=False

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd=None

    def reset_stream(self):
        self.close()
        self.identity=None
        self.offset=0
        self.buf.clear()
        self.dropped=False

    def invalidate(self):
        self.invalid=True
        self.candidate=None
        self.close()

    def feed(self,data):
        for i,part in enumerate(data.split(b"\n")):
            if i:
                self.lines+=1
                if not self.follow_rotation and not self.dropped and self.candidate is None and self.marker.search(self.buf):
                    self.candidate=Candidate(self.lines,hashlib.sha256(self.buf).hexdigest())
                if not self.dropped and self.on_line is not None:self.on_line(bytes(self.buf))
                self.buf.clear()
                self.dropped=False
            if not self.dropped:
                if len(self.buf)+len(part)>16384:
                    self.buf.clear()
                    self.dropped=True
                else:
                    self.buf.extend(part)

    def poll(self):
        if self.invalid:
            return None
        try:
            p=self.path.parent.lstat()
            if not stat.S_ISDIR(p.st_mode) or (p.st_dev,p.st_ino)!=self.parent_id:
                raise ValueError("LOG_PARENT_DRIFT")
            try:
                s=self.path.lstat()
            except FileNotFoundError:
                if self.follow_rotation:
                    self.reset_stream()
                    return self.candidate
                if self.fd is None:return None
                raise ValueError("LOG_DISAPPEARED")
            if not stat.S_ISREG(s.st_mode):
                raise ValueError("LOG_NOT_REGULAR")
            identity=(s.st_dev,s.st_ino)
            if self.follow_rotation and self.fd is not None and (identity!=self.identity or s.st_size<self.offset):
                self.reset_stream()
            if self.fd is None:
                self.fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
                f=os.fstat(self.fd)
                if not stat.S_ISREG(f.st_mode) or (f.st_dev,f.st_ino)!=identity:
                    raise ValueError("LOG_OPEN_RACE")
                self.identity=identity
            if identity!=self.identity or s.st_size<self.offset:
                raise ValueError("LOG_GENERATION_DRIFT")
            data=os.read(self.fd,65536)
            self.offset+=len(data)
            self.feed(data)
            return self.candidate
        except (OSError,ValueError):
            self.invalidate()
            return None

@dataclass(frozen=True)
class Process:
    pid: int
    pgid: int
    sid: int
    start_ticks: int
    comm: str
    state: str
    sigint_caught: bool
    threads: int = 1

def parse_stat(raw):
    a,_,tail=raw.rpartition(")")
    pid,_,comm=a.partition(" (")
    f=tail.split()
    return int(pid),int(f[2]),int(f[3]),int(f[19]),comm,f[0]

def read_process(proc,pid,*,strict=False):
    p=Path(proc)/str(pid)
    try:
        a=parse_stat((p/"stat").read_text())
        status=(p/"status").read_text()
        b=parse_stat((p/"stat").read_text())
    except (FileNotFoundError,ProcessLookupError):
        if strict and p.exists():
            raise ValueError("PROCESS_OBSERVATION_INCOMPLETE")
        return None
    if a[:5]!=b[:5] or b[0]!=pid:
        if strict:
            raise ValueError("PROCESS_IDENTITY_DRIFT")
        return None
    match=re.search(r"^SigCgt:\s*([0-9a-fA-F]+)\s*$",status,re.M)
    if match is None:
        raise ValueError("SIGCGT_UNKNOWN")
    threads=1
    if strict and b[-1] in ("Z","X"):
        count=re.search(r"^Threads:[ \t]*([1-9][0-9]*)[ \t]*$",status,re.M)
        if count is None:
            raise ValueError("THREAD_COUNT_UNKNOWN")
        threads=int(count.group(1))
    return Process(*b,bool(int(match.group(1),16)&2),threads)

def processes(proc,*,strict=False):
    result=[]
    for p in Path(proc).iterdir():
        if p.name.isdecimal():
            item=read_process(proc,int(p.name),strict=strict)
            if item is not None and (item.state not in ("Z","X") or item.threads>1):
                result.append(item)
    return sorted(result,key=lambda item:item.pid)

def find_game(proc,runner_pid):
    found=[p for p in processes(proc) if p.comm=="enshrouded_serv"]
    if len(found)!=1:
        return None
    p=found[0]
    return p if p.pgid==runner_pid and p.sid==runner_pid and p.sigint_caught else None

def remaining_processes(proc,supervisor_pid):
    return [p for p in processes(proc,strict=True) if p.pid not in (1,supervisor_pid)]
