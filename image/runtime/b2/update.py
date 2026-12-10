"""World-free SteamCMD installation and update worker.

Only the trusted node coordinator may supply state_dir and expected_build.
State storage must be private and not mounted by the game. Caller must ensure
an isolated, stopped volume, private PID namespace, non-root SteamCMD and no
other writers. Existing worlds are handled outside this worker by the host coordinator.
No command here launches the game.
"""
from contextlib import contextmanager
from functools import partial
from dataclasses import dataclass
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import stat
import struct
import subprocess
import tarfile
import tempfile
import time
from .lifecycle import StopLatch,group_alive

APP="2278520"
WINDOWS_DEPOT="2278521"
MAX_BUILD=10**20-1
MAX_DEPOT_MANIFEST=2**64-1
BOOTSTRAP_SHA256="cebf0046bfd08cf45da6bc094ae47aa39ebf4155e5ede41373b579b8f1071e7c"
MAX_LOG=16*1024**2
MAX_SDK=128*1024**2
DEFAULT_RESERVE=8*1024**3
INITIAL_REQUIRED=16*1024**3
# Public transactions calculate asset space separately and keep a small
# shared-filesystem buffer instead of the historical fixed 8/16 GiB floors.
PUBLIC_DISK_RESERVE=1024**3
STATE="update-state.json"
PENDING="update.pending"

class UpdateError(RuntimeError):pass

def need(ok,code):
    if not ok:raise UpdateError(code)

def require_disk_space(path,required):
    try:
        free = shutil.disk_usage(path).free
    except OSError:
        raise UpdateError(
            "DISK_HEADROOM_UNKNOWN 无法读取服务端数据卷，当前可用空间未知，面板磁盘配额未知。"
            "请让节点管理员检查数据卷所在文件系统，并在翼龙面板核对磁盘配额。"
        ) from None
    if free < required:
        gib = 1024**3
        shortfall = required - free
        raise UpdateError(
            f"DISK_HEADROOM available_bytes={free} required_bytes={required} "
            f"shortfall_bytes={shortfall} "
            f"容器可见的服务端数据卷空间可用 {free / gib:.2f} GiB，"
            f"本次操作需 {required / gib:.2f} GiB，尚缺 {shortfall / gib:.2f} GiB。"
            "面板磁盘配额未知。请在翼龙面板核对配额并让节点管理员检查数据卷所在文件系统。"
            "请保留世界存档和唯一可恢复备份。"
        )

def real_dir(path):
    return path.is_absolute() and path.is_dir() and not path.is_symlink() and path.resolve()==path

def absent(path):return not os.path.lexists(path)

@contextmanager
def regular(path,limit=None):
    try:
        need(real_dir(path.parent),"UNSAFE_PARENT")
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            s=os.fstat(f.fileno())
            need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size>0
                 and (limit is None or s.st_size<=limit),"UNSAFE_FILE")
            yield f
            after=os.fstat(f.fileno());now=path.lstat()
            def sig(x):return (x.st_dev,x.st_ino,x.st_mode,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
            need(sig(s)==sig(after)==sig(now),"FILE_CHANGED")
    except OSError:raise UpdateError("FILE_IO") from None

def read(path,limit):
    with regular(path,limit) as f:return f.read(limit+1)

def sha(path):
    with regular(path) as f:return hashlib.file_digest(f,"sha256").hexdigest()

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def private_state(path, *, normalize=False):
    need(real_dir(path),"PRIVATE_STATE_REQUIRED")
    s=path.stat()
    need(s.st_uid==os.geteuid(),"PRIVATE_STATE_REQUIRED")
    if normalize and s.st_mode & 0o077:
        # Standard Wings restore can recreate directories as 0750. Repair
        # only our own real state directory, never chown data or follow links.
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            opened=os.fstat(fd)
            need((opened.st_dev,opened.st_ino,opened.st_uid)==
                 (s.st_dev,s.st_ino,os.geteuid()),"PRIVATE_STATE_REQUIRED")
            os.fchmod(fd,0o700)
            s=os.fstat(fd)
        finally:os.close(fd)
    need(s.st_mode & 0o077==0,"PRIVATE_STATE_REQUIRED")

@contextmanager
def lock(state_dir, *, normalize=False):
    private_state(state_dir,normalize=normalize)
    fd=os.open(state_dir/"update.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.geteuid(),"LOCK_FILE")
        if normalize and s.st_mode & 0o077:
            os.fchmod(fd,0o600)
            s=os.fstat(fd)
        need(s.st_mode & 0o077==0,"LOCK_FILE")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise UpdateError("LOCK_BUSY") from None
        yield
    finally:os.close(fd)

def read_state(path):
    def unique(pairs):
        out={}
        for key,value in pairs:
            need(key not in out,"STATE_DUPLICATE")
            out[key]=value
        return out
    try:return json.loads(read(path,64*1024),object_pairs_hook=unique)
    except (ValueError,UnicodeError):raise UpdateError("STATE_JSON") from None

def state_write(directory,value):
    fd,n=tempfile.mkstemp(dir=directory,prefix=".update-")
    tmp=Path(n)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(value,f,sort_keys=True,separators=(",",":"));f.write("\n")
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,directory/STATE);sync_dir(directory)
    finally:tmp.unlink(missing_ok=True)

def pending_create(directory):
    fd=os.open(directory/PENDING,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(b"UNKNOWN\n");f.flush();os.fsync(f.fileno())
    sync_dir(directory)

def audit_namespace():
    """Only the updater and its trusted ancestors may remain visible.

    Intended for a dedicated private container PID namespace, never the host.
    Reject unfamiliar processes, including detached sessions and zombies.
    """
    try:
        pid=os.getpid();ancestors=set()
        while pid:
            if pid in ancestors:return False
            ancestors.add(pid)
            if pid==1:break
            raw=Path(f"/proc/{pid}/stat").read_text()
            pid=int(raw.rpartition(")")[2].split()[1])
        if 1 not in ancestors:return False
        visible={int(p.name) for p in Path("/proc").iterdir() if p.name.isdecimal()}
        return visible==ancestors
    except (ValueError,OSError,IndexError):return False

def parse_manifest(raw, *, root="appstate"):
    # Steam appmanifest is a bounded Valve KeyValues text document, not JSON.
    try:text=raw.decode("utf-8-sig")
    except UnicodeError:raise UpdateError("MANIFEST_ENCODING") from None
    need(len(text)<=4*1024**2,"MANIFEST_LIMIT")
    pat=re.compile(r'\s*(?:"((?:[^"\\\r\n]|\\.)*)"|([{}]))')
    pos=0;tokens=[]
    while pos<len(text):
        m=pat.match(text,pos)
        if m is None:
            need(not text[pos:].strip(),"MANIFEST_SYNTAX")
            break
        tokens.append(("s",m[1]) if m[1] is not None else (m[2],m[2]))
        pos=m.end()
        need(len(tokens)<=100000,"MANIFEST_LIMIT")
    i=0
    def obj(depth):
        nonlocal i
        need(depth<=16 and i<len(tokens) and tokens[i][0]=="{","MANIFEST_SYNTAX")
        i+=1;out={}
        while i<len(tokens) and tokens[i][0]!="}":
            need(tokens[i][0]=="s" and i+1<len(tokens),"MANIFEST_SYNTAX")
            key=tokens[i][1].casefold();i+=1
            need(key and key not in out,"MANIFEST_DUPLICATE")
            if tokens[i][0]=="{":out[key]=obj(depth+1)
            else:
                need(tokens[i][0]=="s","MANIFEST_SYNTAX");out[key]=tokens[i][1];i+=1
        need(i<len(tokens) and tokens[i][0]=="}","MANIFEST_SYNTAX");i+=1
        return out
    need(tokens and tokens[0][0]=="s" and tokens[0][1].casefold()==root,"MANIFEST_ROOT")
    i=1;result=obj(0);need(i==len(tokens),"MANIFEST_TRAILING")
    return result

def valid_build(value):
    return type(value) is int and 0 < value <= MAX_BUILD

def valid_depot(value):
    return (type(value) is str and re.fullmatch(r"[1-9][0-9]{0,19}",value) is not None
            and int(value)<=MAX_DEPOT_MANIFEST)

def parse_app_info(raw):
    """Parse the one public Windows target from a fresh anonymous SteamCMD log.

    The console envelope and KeyValues document are separate. Reject errors
    even alongside valid metadata, ambiguous documents, inaccessible public
    branches and malformed/overflowing identifiers. No other branch can be
    selected; a target is not evidence that the subsequent download matched.
    """
    need(type(raw) is bytes and 0<len(raw)<=MAX_LOG,"APP_INFO_LIMIT")
    try:text=raw.decode("utf-8-sig")
    except UnicodeError:raise UpdateError("APP_INFO_ENCODING") from None
    text=re.sub(r"\x1b\[[0-9;]*m","",text)
    need(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]",text),"APP_INFO_CONTROL")
    root=re.search(r'(?m)^[ \t]*"([0-9]+)"[ \t\r\n]*\{',text)
    # Nested numeric depot keys are legitimate. Start at the first numeric
    # KeyValues root, then lex to its matching brace rather than regex braces.
    need(root is not None,"APP_INFO_ROOT")
    need(root[1]==APP,"APP_INFO_APP_ID")
    start=root.start()
    brace=root.end()-1
    token=re.compile(r'\s*(?:"(?:[^"\\\r\n]|\\.)*"|[{}])')
    depth=0;end=None;pos=brace
    while pos<len(text):
        m=token.match(text,pos)
        need(m is not None,"APP_INFO_SYNTAX")
        t=m[0].strip()
        if t=="{":depth+=1
        elif t=="}":
            depth-=1
            if depth==0:
                end=m.end()
                break
        pos=m.end()
        need(pos-start<=4*1024**2,"APP_INFO_LIMIT")
    need(end is not None,"APP_INFO_SYNTAX")
    post=text[end:]
    prefix=text[:start]
    envelope=prefix+"\n"+post
    need(not re.search(r'"[^"\r\n]+"[ \t\r\n]*\{',envelope),"APP_INFO_DUPLICATE")
    # The pinned first bootstrap emits precisely this benign localization
    # warning. Other errors/failures in the console cannot be ignored merely
    # because valid-looking metadata was also printed.
    envelope=re.sub(r'(?m)^ILocalize::AddFile\(\) failed to load file "public/steambootstrapper_english\.txt"\.[ \t\r]*$',"",envelope)
    need(not re.search(r"\b(?:ERROR|failed|failure|fatal|timeout)\b|not logged (?:in|on)|no connection|no app ?info|app ?info (?:not found|unavailable)|unable to (?:connect|get|load|fetch|update)",envelope,re.I),
         "APP_INFO_FAILED")
    connected=list(re.finditer(r"(?m)^Connecting anonymously to Steam Public\.\.\.OK[ \t\r]*$",prefix))
    user_info=list(re.finditer(r"(?m)^Waiting for user info\.\.\.OK[ \t\r]*$",prefix))
    need(len(connected)==len(user_info)==1 and connected[0].end()<user_info[0].start(),"APP_INFO_LOGIN")
    # Reuse the bounded strict KeyValues parser (including case-insensitive
    # duplicate checks); only the document root differs from appmanifest.
    obj=parse_manifest(text[start:end].encode("utf-8"),root=APP)
    if "appid" in obj:need(obj["appid"]==APP,"APP_INFO_APPID")
    try:
        depots=obj["depots"]
        branch=depots["branches"]["public"]
        depot=depots[WINDOWS_DEPOT]
        manifest=depot["manifests"]["public"]
        build=branch["buildid"]
        gid=manifest["gid"]
        need(type(branch) is dict and type(manifest) is dict
             and branch.get("passwordrequired","0")=="0" and branch.get("pwdrequired","0")=="0",
             "APP_INFO_PUBLIC_BRANCH")
        need(depot["config"]["oslist"]=="windows","APP_INFO_WINDOWS_DEPOT")
    except (KeyError,TypeError,AttributeError):raise UpdateError("APP_INFO_PUBLIC_TARGET") from None
    need(type(build) is str and re.fullmatch(r"[1-9][0-9]{0,19}",build) is not None
         and valid_build(int(build)),"APP_INFO_BUILD")
    need(valid_depot(gid),"APP_INFO_DEPOT")
    target={"buildid":int(build),"depot_manifest":gid}
    # The uncompressed public depot size is optional in Steam metadata.
    # Treat absent/invalid sizes as unknown rather than imposing a large
    # fixed estimate. The isolated worker also monitors free space.
    size=manifest.get("size")
    if isinstance(size,str) and re.fullmatch(r"[1-9][0-9]{0,18}",size) and int(size)<=2**63-1:
        target["size_bytes"]=int(size)
    return target

def integer_field(d,k):
    v=d.get(k);need(type(v) is str and re.fullmatch(r"[0-9]{1,20}",v) is not None,"MANIFEST_FIELD")
    return int(v)

def check_manifest(raw,expected_build,expected_depot=None):
    need(expected_build is None or valid_build(expected_build),"EXPECTED_BUILD")
    need(expected_depot is None or valid_depot(expected_depot),"EXPECTED_DEPOT")
    d=parse_manifest(raw)
    need(d.get("appid")==APP and integer_field(d,"stateflags")==4,"MANIFEST_INCOMPLETE")
    build=integer_field(d,"buildid")
    need(valid_build(build) and (expected_build is None or build==expected_build),"BUILD_MISMATCH")
    # Complete StateFlags plus matching app/version; manifest depot presence
    # rules are based on the observed dedicated server Windows depot 2278521.
    depots=d.get("installeddepots")
    need(type(depots) is dict and type(depots.get(WINDOWS_DEPOT)) is dict
         and integer_field(depots[WINDOWS_DEPOT],"manifest")>0,"MANIFEST_DEPOT")
    if expected_depot is not None:
        need(depots[WINDOWS_DEPOT]["manifest"]==expected_depot,"DEPOT_MISMATCH")
    if "sizeondisk" in d:need(integer_field(d,"sizeondisk")>0,"MANIFEST_SIZE")
    return build

def check_pe(path):
    with regular(path) as f:
        header=f.read(64)
        need(len(header)==64 and header[:2]==b"MZ","EXE_MZ")
        pos=struct.unpack_from("<I",header,60)[0]
        need(64<=pos<=1024**2,"EXE_HEADER")
        f.seek(pos);h=f.read(26)
        need(len(h)==26 and h[:4]==b"PE\0\0" and struct.unpack_from("<H",h,4)[0]==0x8664
             and struct.unpack_from("<H",h,20)[0]>=2 and struct.unpack_from("<H",h,24)[0]==0x20b,"EXE_AMD64")
        f.seek(0);return hashlib.file_digest(f,"sha256").hexdigest()

def sdk_data(path,bits):
    raw=read(path,MAX_SDK)
    need(len(raw)>=52 and raw[:4]==b"\x7fELF" and raw[4]==(1 if bits==32 else 2)
         and raw[5]==1 and struct.unpack_from("<H",raw,18)[0]==(3 if bits==32 else 62),"SDK_ELF")
    return raw

def inspect_install(volume,*,expected_build=None,match_source=True,expected_depot=None):
    need(real_dir(volume),"VOLUME_PATH")
    steamapps=volume/"steamapps"
    manifest=steamapps/f"appmanifest_{APP}.acf"
    executable=volume/"enshrouded_server.exe"
    need(absent(steamapps) or real_dir(steamapps),"UNSAFE_PARENT")
    missing=0
    for path in (manifest,executable):
        try:path.lstat()
        except FileNotFoundError:missing+=1
        except OSError:raise UpdateError("FILE_IO") from None
    need(missing!=2,"NOT_INSTALLED")
    raw=read(manifest,4*1024**2)
    result={"buildid":check_manifest(raw,expected_build,expected_depot),"manifest_sha256":hashlib.sha256(raw).hexdigest(),
            "exe_sha256":check_pe(executable)}
    for bits in (32,64):
        data=sdk_data(volume/f".steam/sdk{bits}/steamclient.so",bits)
        if match_source:need(data==sdk_data(volume/f"steamcmd/linux{bits}/steamclient.so",bits),"SDK_SOURCE_MISMATCH")
        result[f"sdk{bits}_sha256"]=hashlib.sha256(data).hexdigest()
    return result

def safe_mkdir(path):
    if absent(path):path.mkdir(mode=0o700)
    need(real_dir(path),"SDK_PATH")

def sync_sdk(volume):
    # Validate *both* sources before changing either target.
    sources={b:sdk_data(volume/f"steamcmd/linux{b}/steamclient.so",b) for b in (32,64)}
    steam=volume/".steam";safe_mkdir(steam)
    for b,data in sources.items():
        directory=steam/f"sdk{b}";safe_mkdir(directory)
        target=directory/"steamclient.so"
        if not absent(target):
            current=read(target,MAX_SDK)
            if current==data:continue
        fd,n=tempfile.mkstemp(dir=directory,prefix=".sdk-");tmp=Path(n)
        try:
            with os.fdopen(fd,"wb") as f:
                os.fchmod(f.fileno(),0o644);f.write(data);f.flush();os.fsync(f.fileno())
            need(hashlib.sha256(read(tmp,MAX_SDK)).digest()==hashlib.sha256(data).digest(),"SDK_COPY")
            os.replace(tmp,target);sync_dir(directory)
        finally:tmp.unlink(missing_ok=True)
    sync_dir(steam);sync_dir(volume)

def command(volume,validate,*,refresh_metadata=False):
    need(type(validate) is str and validate in ("0","1"),"VALIDATE_INVALID")
    result=[str(volume/"steamcmd/steamcmd.sh"),"+@ShutdownOnFailedCommand","1","+@NoPromptForPassword","1",
        "+@sSteamCmdForcePlatformType","windows","+force_install_dir",str(volume),"+login","anonymous"]
    if refresh_metadata:result+=["+app_info_update","1"]
    result+=["+app_update",APP]
    if validate=="1":result.append("validate")
    return result+["+quit"]

@dataclass(frozen=True)
class ProcessResult:
    code:int
    reason:str

def terminate_group(child):
    # Private container PID namespace required. A noncooperating extra
    # session is beyond this primitive and requires external container drain.
    for sig,wait in ((signal.SIGTERM,2),(signal.SIGKILL,2)):
        if group_alive(child.pid):
            try:os.killpg(child.pid,sig)
            except ProcessLookupError:pass
        end=time.monotonic()+wait
        while time.monotonic()<end:
            child.poll()
            if not group_alive(child.pid):break
            time.sleep(.05)
        if not group_alive(child.pid):break
    try:child.wait(timeout=2)
    except subprocess.TimeoutExpired:raise UpdateError("STEAMCMD_DRAIN") from None
    need(not group_alive(child.pid),"STEAMCMD_DRAIN")

def run_process(argv,log,latch,timeout,cwd,*,progress=False,space_floor=0):
    need(os.geteuid()!=0,"STEAMCMD_ROOT_FORBIDDEN")
    if latch.requested:return ProcessResult(-1,"CANCELLED")
    if space_floor:require_disk_space(cwd,space_floor)
    with log.open("xb") as out:
        child=subprocess.Popen(argv,cwd=cwd,stdin=subprocess.DEVNULL,stdout=out,
            stderr=subprocess.STDOUT,start_new_session=True,env={"PATH":"/usr/bin:/bin","HOME":str(cwd),"LANG":"C.UTF-8"})
        start=time.monotonic();last_progress=start;next_space_check=start+1
        try:
            while True:
                if progress and time.monotonic()-last_progress>=15:
                    print('B2_UPDATE: SteamCMD working...',flush=True);last_progress=time.monotonic()
                reason=("CANCELLED" if latch.requested else "TIMEOUT" if time.monotonic()-start>=timeout
                        else "LOG_LIMIT" if os.fstat(out.fileno()).st_size>MAX_LOG else None)
                rc=child.poll()
                if space_floor and not reason and (rc is not None or time.monotonic()>=next_space_check):
                    require_disk_space(cwd,space_floor)
                    next_space_check=time.monotonic()+1
                if reason:
                    terminate_group(child);return ProcessResult(child.returncode,reason)
                if rc is not None:
                    if group_alive(child.pid):
                        terminate_group(child);return ProcessResult(rc,"RESIDUAL")
                    out.flush();os.fsync(out.fileno());return ProcessResult(rc,"EXITED")
                time.sleep(.05)
        except BaseException:
            terminate_group(child)
            raise

def log_result(log):
    raw=read(log,MAX_LOG)
    # SteamCMD emits SGR color/reset bytes even to a non-TTY log. Normalize
    # only these presentation codes, without changing the retained raw file.
    lines=re.sub(r"\x1b\[[0-9;]*m","",raw.decode("utf-8",errors="replace")).splitlines()
    good=any(line.strip() in (f"Success! App '{APP}' fully installed.",f"Success! App '{APP}' already up to date.") for line in lines)
    # An unrecognized prefix must never hide a failure beside a success.
    # Retry still requires the entire normalized line to match the allowlist.
    errors=[line.strip() for line in lines if re.search(r"ERROR!",line,re.I)]
    transient={f"ERROR! Failed to install app '{APP}' (Missing configuration)",
               f"ERROR! Failed to install app '{APP}' (No Connection)",
               f"ERROR! Failed to install app '{APP}' (Connection Timeout)",
               f"Error! App '{APP}' state is 0x402 after update job."}
    return good and not errors, bool(errors) and not good and all(e in transient for e in errors)

def world_free(volume):
    need(absent(volume/".steam") or real_dir(volume/".steam"),"UNSAFE_STEAM_DIRECTORY")
    for p in ("enshrouded_server.json","savegame",".steam/compatdata"):
        need(absent(volume/p),"EXISTING_WORLD_OR_PREFIX_DENIED")
    # A genuine newly installed volume must have no mount alias/symlink in
    # the paths we manipulate. Game-owned nested symlinks are not followed.
    return True

def run(volume,state_dir,latch,*,expected_build,validate,kind,runner=None,
        min_free_bytes=None,timeout=3600,retry_delay=3,
        bootstrap_archive=None,bootstrap_sha=BOOTSTRAP_SHA256,audit=None,expected_depot=None,public_stage=False):
    need(real_dir(volume) and real_dir(state_dir) and not state_dir.is_relative_to(volume)
         and not volume.is_relative_to(state_dir),"STATE_VOLUME_BOUNDARY")
    private_state(state_dir)
    need(valid_build(expected_build),"EXPECTED_BUILD")
    need(expected_depot is None or valid_depot(expected_depot),"EXPECTED_DEPOT")
    need(kind in ("install","refresh") and type(timeout) in (int,float) and 0<timeout<=7200
         and type(retry_delay) in (int,float) and 0<=retry_delay<=60,"UPDATE_ARGS")
    if min_free_bytes is None:
        min_free_bytes=PUBLIC_DISK_RESERVE if public_stage else (INITIAL_REQUIRED if kind=="install" else DEFAULT_RESERVE)
    need(type(min_free_bytes) is int and min_free_bytes>=0,"DISK_POLICY")
    if runner is None:
        need(os.geteuid()!=0,"STEAMCMD_ROOT_FORBIDDEN")
        need(kind!="install" or bootstrap_archive is not None,"PINNED_BOOTSTRAP_REQUIRED")
        runner=partial(run_process,progress=True,space_floor=min_free_bytes) if public_stage else run_process
        need(audit is None,"TRUSTED_AUDIT_REQUIRED")
        audit=None if public_stage else audit_namespace
    need(bootstrap_archive is None or kind=="install","BOOTSTRAP_ACTION")
    command(volume,validate)
    with lock(state_dir):
        need(absent(state_dir/PENDING),"PENDING_RECOVERY_REQUIRED")
        world_free(volume)
        if audit is not None:need(audit() is True,"STEAMCMD_RESIDUAL")
        if bootstrap_archive is None:
            with regular(volume/"steamcmd/steamcmd.sh",1024**2):pass
            need(os.access(volume/"steamcmd/steamcmd.sh",os.X_OK),"STEAMCMD_NOT_EXECUTABLE")
        else:
            need(absent(volume/"steamcmd"),"BOOTSTRAP_DEST")
        state=state_dir/STATE
        ident=[volume.stat().st_dev,volume.stat().st_ino]
        prior=None
        if kind=="install":
            need(absent(state) and set(p.name for p in volume.iterdir())<=
                 {"steamcmd","steamcmd_linux.tar.gz"},"FRESH_INSTALL_REQUIRED")
        else:
            prior=read_state(state)
            need(type(prior) is dict and prior.get("state")=="READY" and prior.get("volume")==str(volume)
                 and prior.get("volume_identity")==ident and type(prior.get("proof")) is dict,"STATE_NOT_READY")
            need(valid_build(prior.get("target_build")) and type(prior["proof"].get("buildid")) is int
                 and prior["proof"]["buildid"]==prior["target_build"],"STATE_TARGET")
            old_depot=prior.get("target_depot_manifest")
            need("target_depot_manifest" not in prior or valid_depot(old_depot),"STATE_TARGET")
            # Formal receipts cannot be silently downgraded to the historical
            # build-only contract, or vice versa during a refresh transaction.
            need((expected_depot is None)==(old_depot is None),"STATE_TARGET_SCHEMA")
            need(inspect_install(volume,expected_build=prior["target_build"],expected_depot=old_depot)==prior["proof"],"INSTALL_DRIFT")
        require_disk_space(volume,min_free_bytes)
        txn={"state":"UNKNOWN","volume":str(volume),"volume_identity":ident,
             "target_build":expected_build,"kind":kind,"started_ns":time.time_ns()}
        if expected_depot is not None:txn["target_depot_manifest"]=expected_depot
        try:
            pending_create(state_dir)
            state_write(state_dir,txn)
            need(not latch.requested,"UPDATE_CANCELLED")
            if bootstrap_archive is not None:
                bootstrap(bootstrap_archive,volume/"steamcmd",bootstrap_sha)
            for attempt in (1,2):
                need(not latch.requested,"UPDATE_CANCELLED")
                require_disk_space(volume,min_free_bytes)
                log=state_dir/f"steam-{txn['started_ns']}-{attempt}.log"
                need(absent(log),"LOG_COLLISION")
                r=runner(command(volume,validate,refresh_metadata=attempt==2),log,latch,timeout,volume)
                need(r.reason=="EXITED" and not latch.requested,"UPDATE_INTERRUPTED")
                if audit is not None:need(audit() is True,"STEAMCMD_RESIDUAL")
                good,retry=log_result(log)
                if r.code==0 and good:break
                need(attempt==1 and retry,"STEAMCMD_FAILED")
                print("B2_UPDATE: retrying SteamCMD with fresh metadata (attempt 2/2)",flush=True)
                end=time.monotonic()+retry_delay
                while (remaining:=end-time.monotonic())>0:
                    need(not latch.requested,"UPDATE_CANCELLED");time.sleep(min(.05,remaining))
            need(not latch.requested,"UPDATE_CANCELLED")
            # Validate the current manifest/exe before SDK target mutation.
            check_manifest(read(volume/"steamapps/appmanifest_2278520.acf",4*1024**2),expected_build,expected_depot)
            check_pe(volume/"enshrouded_server.exe")
            sync_sdk(volume)
            proof=inspect_install(volume,expected_build=expected_build,expected_depot=expected_depot)
            world_free(volume);need(not latch.requested,"UPDATE_CANCELLED")
            state_write(state_dir,{**txn,"state":"READY","proof":proof})
            need(not latch.requested,"UPDATE_CANCELLED")
            (state_dir/PENDING).unlink();sync_dir(state_dir)
            need(not latch.requested,"UPDATE_CANCELLED")
            return proof
        except BaseException as error:
            # A successful READY rename followed by fsync failure must not
            # authorize refresh. Keep/recreate the durable pending gate.
            try:
                if absent(state_dir/PENDING):pending_create(state_dir)
            except OSError:pass
            try:state_write(state_dir,txn)
            except OSError:pass
            if isinstance(error,OSError):raise UpdateError("UPDATE_IO") from None
            raise

def metadata_command(volume):
    return [str(volume/"steamcmd/steamcmd.sh"),"+@ShutdownOnFailedCommand","1",
            "+@NoPromptForPassword","1","+@sSteamCmdForcePlatformType","windows",
            "+login","anonymous","+app_info_update","1","+app_info_print",APP,"+quit"]

def query_target(volume,state_dir,latch,*,bootstrap_archive=None,timeout=300,
                 bootstrap_sha=BOOTSTRAP_SHA256,runner=None,audit=None,public_stage=False):
    """The trusted launcher provides a private empty disposable HOME.

    No game asset, original volume, config, prefix or save mount is permitted.
    Metadata querying has no authority to write install or permit receipts.
    Fresh raw logs are retained in the separate private state only.
    """
    need(real_dir(volume) and real_dir(state_dir) and not state_dir.is_relative_to(volume)
         and not volume.is_relative_to(state_dir),"STATE_VOLUME_BOUNDARY")
    private_state(state_dir)
    need(type(timeout) in (int,float) and 0<timeout<=600,"METADATA_TIMEOUT")
    if runner is None:
        need(os.geteuid()!=0,"STEAMCMD_ROOT_FORBIDDEN")
        need(bootstrap_archive is not None and audit is None,"PINNED_BOOTSTRAP_REQUIRED")
        runner=partial(run_process,progress=True,space_floor=PUBLIC_DISK_RESERVE) if public_stage else run_process
        audit=None if public_stage else audit_namespace
    with lock(state_dir):
        need(absent(state_dir/PENDING) and absent(state_dir/STATE),"METADATA_ISOLATION")
        world_free(volume)
        if audit is not None:need(audit() is True,"STEAMCMD_RESIDUAL")
        need(not latch.requested,"UPDATE_CANCELLED")
        if bootstrap_archive is not None:
            need(not any(volume.iterdir()),"METADATA_EMPTY_REQUIRED")
            bootstrap(bootstrap_archive,volume/"steamcmd",bootstrap_sha)
        else:need(set(p.name for p in volume.iterdir())<={"steamcmd"},"METADATA_EMPTY_REQUIRED")
        wrapper=volume/"steamcmd/steamcmd.sh"
        with regular(wrapper,1024**2):pass
        need(os.access(wrapper,os.X_OK),"STEAMCMD_NOT_EXECUTABLE")
        log=state_dir/f"metadata-{time.time_ns()}.log"
        need(absent(log),"LOG_COLLISION")
        result=runner(metadata_command(volume),log,latch,timeout,volume)
        need(result.reason=="EXITED" and result.code==0 and not latch.requested,"METADATA_QUERY_FAILED")
        if audit is not None:need(audit() is True,"STEAMCMD_RESIDUAL")
        world_free(volume)
        return parse_app_info(read(log,MAX_LOG))

def bootstrap(archive,destination,expected_sha=BOOTSTRAP_SHA256):
    """Pinned bootstrap archive; stage only trusted regular files, never links."""
    need(real_dir(destination.parent) and absent(destination),"BOOTSTRAP_DEST")
    raw=read(archive,128*1024**2)
    need(hashlib.sha256(raw).hexdigest()==expected_sha,"BOOTSTRAP_HASH")
    temp=Path(tempfile.mkdtemp(dir=destination.parent,prefix=".steam-bootstrap-"))
    try:
        seen=set();total=0
        with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
            for i,m in enumerate(tar):
                need(i<1024,"BOOTSTRAP_MEMBER_LIMIT")
                p=PurePosixPath(m.name)
                if not p.parts and m.isdir():continue
                need(p.parts and not p.is_absolute() and ".." not in p.parts
                     and "\\" not in m.name and ":" not in m.name and p not in seen,"BOOTSTRAP_MEMBER")
                seen.add(p);target=temp.joinpath(*p.parts)
                need(m.isdir() or m.isreg(),"BOOTSTRAP_TYPE")
                if m.isdir():target.mkdir(mode=0o755,parents=True,exist_ok=True);continue
                total+=m.size;need(0<=m.size<=128*1024**2 and total<=256*1024**2,"BOOTSTRAP_SIZE")
                target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
                with tar.extractfile(m) as src,target.open("xb") as dst:
                    shutil.copyfileobj(src,dst);dst.flush();os.fchmod(dst.fileno(),0o755 if m.mode&0o111 else 0o644)
                    os.fsync(dst.fileno())
        need(all((temp/p).is_file() and os.access(temp/p,os.X_OK)
                 for p in ("steamcmd.sh","linux32/steamcmd")),"BOOTSTRAP_LAYOUT")
        need(absent(destination),"BOOTSTRAP_DEST")
        os.rename(temp,destination);sync_dir(destination.parent)
    except (tarfile.TarError,OSError,EOFError):raise UpdateError("BOOTSTRAP_IO") from None
    finally:
        if temp.exists():shutil.rmtree(temp)


def update_game(root, *, mode, validate, latch):
    """Standard Wings install/repair/auto-update entrypoint."""
    from .data_protection import update_game as transaction
    return transaction(root,mode=mode,validate=validate,latch=latch)
