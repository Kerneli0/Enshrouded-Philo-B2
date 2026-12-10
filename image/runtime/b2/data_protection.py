"""Instance-local Steam asset transactions and update-protection backups.

All game/installer writers share instance_lock. SteamCMD only sees disposable
staging HOME and install directories; the game is never launched here.
Panel backups remain independent of these short-term protection archives.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import uuid

from . import config, update as u

SDK = {".steam/sdk32", ".steam/sdk64"}
PROTECTED = {"savegame", "enshrouded_server.json", "logs", "log",
             "compatdata", "proton-prefix", "wineprefix", "steam"}
BOOTSTRAP_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"
BACKUP_PREFIX = "philo-protection-"

def need(ok, code):
    u.need(ok, code)

def exists(p):
    return os.path.lexists(p)

def directory(p):
    if not exists(p):
        p.mkdir(mode=0o700)
    need(u.real_dir(p), "UNSAFE_DIRECTORY")
    return p

def control(root):
    need(u.real_dir(root) and root != Path("/"), "VOLUME_PATH")
    p = directory(root/".philo")
    need(p.stat().st_dev == root.stat().st_dev, "STAGING_FILESYSTEM")
    u.private_state(p,normalize=True)
    return p

@contextmanager
def instance_lock(root):
    # The same lock must be held across a future supervisor's game lifetime.
    with u.lock(control(root),normalize=True):
        yield

def require_space(root, required):
    u.require_disk_space(root,required)

def json_write(p, value):
    fd, name = tempfile.mkstemp(dir=p.parent, prefix=".json-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, sort_keys=True); f.write("\n")
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p); u.sync_dir(p.parent)
    finally:
        tmp.unlink(missing_ok=True)

def json_read(p):
    return json.loads(u.read(p, 64*1024**2))

def protected_paths(root):
    cfg = root/"enshrouded_server.json"
    result = [root/"savegame", root/"logs"]
    if exists(cfg):
        try:
            data = config.strict(config.read_config(cfg)[0])
            result += config.validate_paths(data,root)
        except (config.ConfigError, KeyError):
            raise u.UpdateError("UNSAFE_CONFIG_PATH") from None
    result += [q for q in (root/"steamapps/compatdata",root/"Steam/steamapps/compatdata") if exists(q)]
    return result

def asset_name(name, root, protected):
    need(type(name) is str and name not in ("", ".", ".."), "ASSET_PATH")
    if name not in SDK:
        need(len(PurePosixPath(name).parts) == 1 and not name.startswith(".")
             and not any(c in name for c in "/\\:") and not any(ord(c)<32 for c in name)
             and not name.endswith((".", " "))
             and (name == "Steam" or name.casefold() not in PROTECTED)
             and not name.casefold().startswith(("proton-prefix", "wineprefix")), "PROTECTED_ASSET")
    p = root/name
    need(not any(config.paths_overlap(p,q) for q in protected), "ASSET_DATA_OVERLAP")
    return p

def names_ok(names, root, protected):
    need(isinstance(names, list) and all(isinstance(n,str) for n in names), "ASSET_LIST")
    need(len(names)==len(set(n.casefold() for n in names)), "ASSET_ALIAS")
    for name in names:
        asset_name(name, root, protected)
    return names

def sweep(path, *, legacy_sdk=False):
    """Never follow symlinks, devices or cross-filesystem directory mounts."""
    dev = path.parent.stat().st_dev
    legacy_alias = path/"steamservice.so" if legacy_sdk else None
    def walk(p):
        s = p.lstat()
        if p == legacy_alias and stat.S_ISLNK(s.st_mode):
            # The old community entrypoint created this exact sibling alias.
            # Omit it from the old inventory so the journal can replace the
            # SDK directory intact and restore it intact on interruption.
            client = path/"steamclient.so"
            need(s.st_dev == dev and os.readlink(p) == client.name and exists(client),
                 "UNSAFE_ASSET_OR_SAVE")
            target = client.lstat()
            need(target.st_dev == dev and stat.S_ISREG(target.st_mode) and target.st_nlink == 1,
                 "UNSAFE_ASSET_OR_SAVE")
            return
        need(s.st_dev == dev and (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)),
             "UNSAFE_ASSET_OR_SAVE")
        if stat.S_ISREG(s.st_mode):
            need(s.st_nlink==1, "HARDLINK_FILE")
        yield p, s
        if stat.S_ISDIR(s.st_mode):
            for child in sorted(p.iterdir()):
                yield from walk(child)
    yield from walk(path)

def inventory(root, names, *, legacy_sdks=False):
    return sorted(str(p.relative_to(root)) for n in names
                  for p,_ in sweep(root/n,legacy_sdk=legacy_sdks and n in SDK))

def backup_world(root):
    """Archive config and both default/custom world paths, then read back each file."""
    protected_paths(root)
    cfg = root/"enshrouded_server.json"
    try:
        paths = [config.safe_dir(root,"./savegame",case_insensitive=True)]
        if exists(cfg):
            data = config.strict(config.read_config(cfg)[0])
            paths.append(config.safe_dir(root,data.get("saveDirectory","./savegame"),case_insensitive=True))
    except config.ConfigError:
        raise u.UpdateError("UNSAFE_CONFIG_PATH") from None
    paths = sorted(set(p for p in [cfg,*paths] if exists(p)))
    paths = [p for p in paths if not any(q != p and p.is_relative_to(q) for q in paths)]
    if not paths:return None
    files = {str(p.relative_to(root)):(p,s) for path in paths for p,s in sweep(path)}
    require_space(root,sum(s.st_size for _,s in files.values())+16*1024**2)
    dest = directory(control(root)/"backups")
    base = BACKUP_PREFIX + str(time.time_ns()) + "-" + uuid.uuid4().hex
    tmp = dest/(base+".part")
    final = dest/(base+".tar.gz")
    expected = {}
    try:
        with tmp.open("xb") as raw:
            with tarfile.open(fileobj=raw,mode="w:gz") as tar:
                for name,(p,s) in files.items():
                    info=tar.gettarinfo(str(p),arcname=name)
                    need(info.isdir() or info.isreg(), "BACKUP_TYPE")
                    if info.isdir():
                        tar.addfile(info);expected[name]=None
                    else:
                        with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),"rb") as f:
                            need(config.stamp(os.fstat(f.fileno()))==config.stamp(s),"BACKUP_CHANGED")
                            expected[name]=hashlib.file_digest(f,"sha256").hexdigest()
                            f.seek(0);tar.addfile(info,f)
                            need(config.stamp(os.fstat(f.fileno()))==config.stamp(s),"BACKUP_CHANGED")
            raw.flush();os.fsync(raw.fileno())
        with tarfile.open(tmp,"r:gz") as tar:
            found={}
            for entry in tar:
                need(entry.name not in found and entry.name in expected,"BACKUP_MEMBER")
                if entry.isdir():found[entry.name]=None
                else:
                    need(entry.isreg(),"BACKUP_MEMBER")
                    with tar.extractfile(entry) as f:
                        found[entry.name]=hashlib.file_digest(f,"sha256").hexdigest()
            need(found==expected,"BACKUP_VERIFY")
        for p,s in files.values():
            need(config.stamp(p.lstat())==config.stamp(s),"BACKUP_CHANGED")
        os.replace(tmp,final);u.sync_dir(dest)
        # Only a completed, verified archive obtains a retention receipt.
        json_write(dest/(base+".json"),{"format":"philo-update-protection-2",
                                        "archive":final.name,"sha256":u.sha(final)})
        return final
    finally:
        tmp.unlink(missing_ok=True)

def backup_identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns

def verify_backup(receipt,archive):
    value=json_read(receipt)
    need(type(value) is dict and set(value)=={"format","archive","sha256"}
         and value["format"]=="philo-update-protection-2" and value["archive"]==archive.name
         and isinstance(value["sha256"],str) and re.fullmatch(r"[0-9a-f]{64}",value["sha256"]),
         "BACKUP_RECEIPT")
    with u.regular(archive) as raw:
        identity=backup_identity(os.fstat(raw.fileno()))
        need(hashlib.file_digest(raw,"sha256").hexdigest()==value["sha256"],"BACKUP_HASH")
        raw.seek(0);seen=set()
        with tarfile.open(fileobj=raw,mode="r:gz") as tar:
            for entry in tar:
                path=PurePosixPath(entry.name)
                need(entry.name not in seen and path.parts and not path.is_absolute()
                     and ".." not in path.parts and "\\" not in entry.name,"BACKUP_MEMBER")
                seen.add(entry.name)
                need(entry.isdir() or entry.isreg(),"BACKUP_TYPE")
                if entry.isreg():
                    with tar.extractfile(entry) as f:
                        while f.read(1024**2):pass
        need(backup_identity(os.fstat(raw.fileno()))==identity,"BACKUP_CHANGED")
        return identity

def retire_backup(receipt,archive,identity):
    # Atomic rename first; do not remove a replacement captured by the rename.
    dest=archive.parent
    retired=dest/("."+archive.name+".retire-"+uuid.uuid4().hex)
    move(archive,retired)
    if backup_identity(retired.lstat())!=identity or exists(archive):
        if not exists(archive):move(retired,archive)
        return False
    retired.unlink();receipt.unlink();u.sync_dir(dest)
    return True

def retain_backups(root):
    dest=control(root)/"backups"
    if not exists(dest):return
    need(u.real_dir(dest),"UNSAFE_BACKUP_DIRECTORY")
    verified=[];retained=0
    for p in dest.glob(BACKUP_PREFIX+"*.json"):
        if not re.fullmatch(r"philo-protection-[0-9]+-[0-9a-f]{32}\.json",p.name):continue
        archive=dest/(p.stem+".tar.gz")
        try:
            verified.append((p,archive,verify_backup(p,archive)))
        except (ValueError,OSError,EOFError,tarfile.TarError,u.UpdateError):
            retained+=1
    for receipt,archive,identity in sorted(verified,key=lambda x:int(x[0].name.split("-")[2]),reverse=True)[3:]:
        try:
            if not retire_backup(receipt,archive,identity):retained+=1
        except (OSError,u.UpdateError):retained+=1
    if retained:
        print(f"B2_UPDATE: {retained} legacy/unverified protection archives or receipts retained; review .philo/backups if disk space is low",flush=True)

BOOTSTRAP_TIMEOUT=120
BOOTSTRAP_CONNECT_TIMEOUT=15
BOOTSTRAP_LIMIT=128*1024**2

class BootstrapRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections=3
    max_repeats=1
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        need(newurl.startswith("https://"),"BOOTSTRAP_HTTPS")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def bootstrap_worker(path):
    # A child isolates potentially blocking DNS, TLS and socket reads. The
    # parent owns the wall-clock deadline and never publishes partial content.
    version_path=Path("/opt/b2/version")
    version=version_path.read_text().strip() if version_path.is_file() else "development"
    need(re.fullmatch(r"[a-zA-Z0-9._-]{1,80}",version) is not None,"BOOTSTRAP_VERSION")
    req=urllib.request.Request(BOOTSTRAP_URL,headers={"User-Agent":"Philo-B2/"+version})
    digest=hashlib.sha256();size=0
    opener=urllib.request.build_opener(BootstrapRedirect())
    with opener.open(req,timeout=BOOTSTRAP_CONNECT_TIMEOUT) as response, path.open("wb") as out:
        need(response.geturl().startswith("https://"),"BOOTSTRAP_HTTPS")
        while True:
            chunk=response.read(1024**2)
            if not chunk:break
            size+=len(chunk);need(size<=BOOTSTRAP_LIMIT,"BOOTSTRAP_SIZE")
            out.write(chunk);digest.update(chunk)
        out.flush();os.fsync(out.fileno())
    need(size>0,"BOOTSTRAP_EMPTY")
    return digest.hexdigest()

def download_bootstrap(path,latch):
    need(not latch.requested,"UPDATE_CANCELLED")
    need(not exists(path),"BOOTSTRAP_EXISTS")
    fd,name=tempfile.mkstemp(prefix=".bootstrap-",dir=path.parent)
    os.close(fd);tmp=Path(name);child=None
    worker=("import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
            "from b2.data_protection import bootstrap_worker; print(bootstrap_worker(Path(sys.argv[2])))")
    try:
        deadline=time.monotonic()+BOOTSTRAP_TIMEOUT
        child=subprocess.Popen([sys.executable,"-I","-B","-c",worker,str(Path(__file__).resolve().parent.parent),str(tmp)],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        while child.poll() is None:
            need(not latch.requested,"UPDATE_CANCELLED")
            need(time.monotonic()<deadline,"BOOTSTRAP_TIMEOUT")
            time.sleep(.05)
        need(not latch.requested,"UPDATE_CANCELLED")
        need(time.monotonic()<deadline,"BOOTSTRAP_TIMEOUT")
        raw=child.stdout.read(128)
        need(child.returncode==0 and re.fullmatch(rb"[0-9a-f]{64}\n",raw) is not None,"BOOTSTRAP_DOWNLOAD")
        # Exclusive publication, no overwrite of a competing file.
        os.link(tmp,path,follow_symlinks=False)
        tmp.unlink();u.sync_dir(path.parent)
        return raw.decode().strip()
    finally:
        if child is not None:
            if child.poll() is None:child.kill();child.wait()
            child.stdout.close()
        tmp.unlink(missing_ok=True)

def move(src,dst):
    need(not exists(dst),"TRANSACTION_COLLISION")
    os.replace(src,dst)
    u.sync_dir(src.parent);u.sync_dir(dst.parent)

def sdk_parent(root,name):
    if name in SDK:directory(root/".steam")

def old_inventory(root):
    p=control(root)/"assets.json"
    if not exists(p):return None
    obj=json_read(p)
    need(isinstance(obj,dict) and isinstance(obj.get("paths"),list),"ASSET_INVENTORY")
    names_ok(obj.get("roots"),root,protected_paths(root))
    return obj

def transaction_id(work):
    need(u.real_dir(work),"TRANSACTION_OWNERSHIP")
    value=json_read(work/"transaction.json")
    need(type(value) is dict and set(value)=={"format","id"}
         and value["format"]=="philo-asset-transaction-1"
         and isinstance(value["id"],str) and re.fullmatch(r"[0-9a-f]{32}",value["id"]),
         "TRANSACTION_OWNERSHIP")
    return value["id"]

def begin_transaction(work,transaction=None):
    need(u.real_dir(work) and not exists(work/"transaction.json"),"TRANSACTION_COLLISION")
    transaction=transaction or uuid.uuid4().hex
    json_write(work/"transaction.json",{"format":"philo-asset-transaction-1","id":transaction})
    return transaction

def quarantine_work(root,work):
    dest=directory(control(root)/"recovered-transactions")
    move(work,dest/("pre-journal-"+uuid.uuid4().hex))
    print("B2_UPDATE: unregistered work preserved in .philo/recovered-transactions; review if space is low",flush=True)

def remove_owned_trash(root,trash):
    need(trash.parent==control(root) and trash.name=="discard-"+transaction_id(trash),"TRANSACTION_OWNERSHIP")
    # Internal work may contain Steam-created symlinks and hardlinks. Unlink
    # those entries themselves; never traverse them or mounted directories.
    need(shutil.rmtree.avoids_symlink_attacks,"UNSAFE_CLEANUP")
    dev=trash.lstat().st_dev
    need(not os.path.ismount(trash),"STAGING_FILESYSTEM")
    for path,dirs,_ in os.walk(trash,followlinks=False):
        for name in dirs:
            child=Path(path)/name
            st=child.lstat()
            if stat.S_ISLNK(st.st_mode):continue
            need(stat.S_ISDIR(st.st_mode) and st.st_dev==dev and not os.path.ismount(child),"STAGING_FILESYSTEM")
    shutil.rmtree(trash);u.sync_dir(trash.parent)

def discard_work(root,work):
    need(work==control(root)/"work","TRANSACTION_OWNERSHIP")
    try:
        transaction=transaction_id(work)
    except (OSError,ValueError,u.UpdateError):
        quarantine_work(root,work)
        return
    trash=work.parent/("discard-"+transaction)
    move(work,trash)
    try:remove_owned_trash(root,trash)
    except (OSError,ValueError,u.UpdateError):
        print("B2_UPDATE: completed work cleanup deferred; review .philo/discard-* if space is low",flush=True)

def untracked_paths(old_paths, known_paths, retired):
    """Keep topmost unknown entries only, never whole managed trees for drift."""
    retained = []
    roots = [PurePosixPath(n) for n in retired]
    for name in sorted(old_paths - set(known_paths), key=lambda n:(len(PurePosixPath(n).parts),n)):
        rel = PurePosixPath(name)
        if any(rel.is_relative_to(p) for p in roots):
            continue
        retained.append(name)
        roots.append(rel)
    return retained

def recovery_paths(journal):
    """Validate nested recovery entries before any rename, including replay."""
    extra = journal.get("untracked", [])
    need(type(extra) is list and all(type(n) is str for n in extra), "TRANSACTION_JOURNAL")
    names = journal.get("retired", []) + extra
    roots = [PurePosixPath(n) for n in journal["old"]]
    paths = []
    for n in names:
        rel = PurePosixPath(n)
        need(rel.parts and not rel.is_absolute() and ".." not in rel.parts
             and rel.as_posix() == n and any(rel.is_relative_to(r) for r in roots)
             and not any(rel.is_relative_to(p) or p.is_relative_to(rel) for p in paths),
             "TRANSACTION_JOURNAL")
        paths.append(rel)
    return paths

def finish(root,work,journal):
    previous=work/"previous"
    preserved=recovery_paths(journal)
    if journal["preserve_previous"]:
        destination=directory(control(root)/"recovered-assets")/journal["id"]
        if exists(previous) and any(previous.iterdir()):
            need(u.real_dir(previous) and not exists(destination),"RECOVERY_COLLISION")
            move(previous,destination)
        need(u.real_dir(destination),"RECOVERY_REQUIRED")
        print("B2_UPDATE: previous untracked assets retained in .philo/recovered-assets",flush=True)
    elif preserved:
        destination=directory(directory(control(root)/"recovered-assets")/journal["id"])
        for name in preserved:
            parent=destination
            for part in name.parts[:-1]:
                parent=directory(parent/part)
            src,dst=previous/name,destination/name
            if exists(src):
                need(u.real_dir(src.parent),"RECOVERY_PARENT")
                # Entries were enumerated before the swap; validate again on replay.
                for _ in sweep(src,legacy_sdk=name.as_posix() in SDK):pass
                move(src,dst)
            else:need(exists(dst),"RECOVERY_REQUIRED")
        print("B2_UPDATE: untracked or retired assets retained in .philo/recovered-assets",flush=True)
    json_write(control(root)/"assets.json",journal["inventory"])
    try:discard_work(root,work)
    except (OSError,ValueError,u.UpdateError):
        print("B2_UPDATE: committed game retained; work retirement deferred until next recovery",flush=True)

def recover(root):
    """Caller holds instance_lock. Roll back an interrupted swap, not a game build."""
    base=control(root)
    unclean=0
    for p in base.glob("discard-*"):
        if not re.fullmatch(r"discard-[0-9a-f]{32}",p.name):continue
        try:remove_owned_trash(root,p)
        except (OSError,ValueError,u.UpdateError):unclean+=1
    if unclean:
        print(f"B2_UPDATE: {unclean} unregistered/unremoved temporary directories retained",flush=True)
    work=base/"work"
    if not exists(work):return
    need(u.real_dir(work),"UNSAFE_TRANSACTION")
    j=work/"journal.json"
    if not exists(j):
        need(not exists(work/"previous") or (u.real_dir(work/"previous") and all(stat.S_ISDIR(st.st_mode) for _,st in sweep(work/"previous"))),"RECOVERY_REQUIRED")
        discard_work(root,work);return
    journal=json_read(j)
    need(type(journal) is dict,"TRANSACTION_JOURNAL")
    names=names_ok(journal["names"],root,protected_paths(root))
    retired=names_ok(journal.get("retired",[]),root,protected_paths(root))
    need(journal["phase"] in ("swapping","committed") and isinstance(journal.get("id"),str)
         and re.fullmatch(r"[0-9a-f]{32}",journal["id"]) is not None
         and type(journal["preserve_previous"]) is bool
         and type(journal.get("inventory")) is dict and type(journal["old"]) is list
         and set(retired)<=set(journal["old"])<=set(names),"TRANSACTION_JOURNAL")
    recovery_paths(journal)
    if not exists(work/"transaction.json"):begin_transaction(work,journal["id"])
    else:transaction_id(work)
    stage=work/"stage"
    previous=work/"previous"
    if journal["phase"]=="committed":
        finish(root,work,journal);return
    need(u.real_dir(stage) and u.real_dir(previous),"RECOVERY_REQUIRED")
    for name in reversed(names):
        a,b,c=root/name,stage/name,previous/name
        for parent in (a.parent,b.parent,c.parent):
            need(u.real_dir(parent),"RECOVERY_PARENT")
        if exists(c):
            if exists(a):
                need(not exists(b),"RECOVERY_COLLISION")
                move(a,b)
            move(c,a)
        elif name in journal["old"]:
            need(exists(a) and (name in retired or exists(b)),"RECOVERY_REQUIRED")
        elif exists(a):
            need(not exists(b),"RECOVERY_COLLISION")
            move(a,b)
        else:
            need(exists(b),"RECOVERY_REQUIRED")
    discard_work(root,work)
    print("B2_UPDATE: interrupted asset swap rolled back",flush=True)

def commit(root,work,target,latch):
    stage=work/"stage"
    previous=directory(work/"previous")
    protected=protected_paths(root)
    names=sorted([p.name for p in stage.iterdir() if not p.name.startswith(".")
                  and p.name not in ("steamcmd_linux.tar.gz","logs","log")]+list(SDK))
    names_ok(names,root,protected)
    new_names=names
    known=old_inventory(root)
    retired=sorted(n for n in (known["roots"] if known else []) if n not in new_names and exists(root/n))
    names=sorted(new_names+retired)
    names_ok(names,root,protected)
    case_alias={p.name.casefold():p.name for p in root.iterdir()}
    for name in names:
        sdk_parent(root,name);sdk_parent(previous,name)
        if name not in SDK:
            need(case_alias.get(name.casefold(),name)==name,"ASSET_CASE_ALIAS")
    new_inventory={"roots":new_names,"paths":inventory(stage,new_names)}
    old=[n for n in names if exists(root/n)]
    old_paths=set(inventory(root,old,legacy_sdks=True))
    preserve=bool(old_paths and known is None)
    untracked=untracked_paths(old_paths,known["paths"],retired) if known is not None else []
    # Flush downloaded regular files and directory entries before publishing
    # the rename journal. SteamCMD exiting alone is not an fsync guarantee.
    for name in new_names:
        for p,s in sweep(stage/name):
            if stat.S_ISREG(s.st_mode):
                with p.open("rb") as f:os.fsync(f.fileno())
            else:u.sync_dir(p)
    journal={"id":transaction_id(work),"phase":"swapping","names":names,"old":old,"retired":retired,
             "preserve_previous":preserve,"untracked":untracked,"inventory":new_inventory}
    recovery_paths(journal)
    need(not latch.requested,"UPDATE_CANCELLED")
    json_write(work/"journal.json",journal)
    for name in names:
        need(not latch.requested,"UPDATE_CANCELLED")
        if name in old:move(root/name,previous/name)
        if name not in retired:move(stage/name,root/name)
    proof=u.inspect_install(root,expected_build=target["buildid"],expected_depot=target["depot_manifest"])
    need(not latch.requested,"UPDATE_CANCELLED")
    journal["phase"]="committed";json_write(work/"journal.json",journal)
    finish(root,work,journal)
    return proof

def seed_stage(root,stage,state,target_size):
    """Reuse previously installed assets for Steam delta/validate when safe.

    Never seed unknown/legacy directories into SteamCMD's writable staging
    environment. A fresh verified download remains the recovery path.
    """
    known=old_inventory(root)
    if known is None:return False
    try:
        proof=u.inspect_install(root)
        names=known["roots"]
        if not all(exists(root/n) for n in names):return False
        if inventory(root,names)!=known["paths"]:return False
        manifest=u.parse_manifest(u.read(root/"steamapps/appmanifest_2278520.acf",4*1024**2))
        depot=manifest["installeddepots"][u.WINDOWS_DEPOT]["manifest"]
        if not u.valid_depot(depot):return False
        with u.regular(root/"steamcmd/steamcmd.sh",1024**2):pass
        if not os.access(root/"steamcmd/steamcmd.sh",os.X_OK):return False
    except (u.UpdateError,OSError,KeyError):return False
    size=sum(st.st_size for n in names for _,st in sweep(root/n) if stat.S_ISREG(st.st_mode))
    require_space(root,max(size,target_size)+u.PUBLIC_DISK_RESERVE)
    for n in names:
        sdk_parent(stage,n)
        src,dst=root/n,stage/n
        if src.is_dir():shutil.copytree(src,dst)
        else:shutil.copy2(src,dst)
    staged=u.inspect_install(stage,expected_build=proof["buildid"],expected_depot=depot)
    need(staged==proof,"STAGING_COPY")
    u.state_write(state,{"state":"READY","volume":str(stage),
                        "volume_identity":[stage.stat().st_dev,stage.stat().st_ino],
                        "target_build":proof["buildid"],"target_depot_manifest":depot,"proof":proof})
    return True

def retain_steam_diagnostics(root,work,*,failed=False):
    """Keep bounded private Steam tails before the disposable stage is retired."""
    try:
        attempts=sorted((work/"state").glob("steam-*.log"))
        if failed:
            logs=attempts+sorted((work/"metadata-state").glob("metadata-*.log"))
            if not logs:return
            logs=[max(logs,key=lambda p:p.stat().st_mtime_ns)]
            filename="last-update-error.log"
        elif len(attempts)==2:
            logs=attempts
            filename="last-steam-retry.log"
        else:
            return
        destination=control(root)/filename
        fd,name=tempfile.mkstemp(dir=destination.parent,prefix=".steam-diagnostic-")
        try:
            with os.fdopen(fd,"wb") as out:
                limit=16*1024
                for log in logs:
                    try:
                        with u.regular(log,u.MAX_LOG) as f:
                            f.seek(max(0,os.fstat(f.fileno()).st_size-limit))
                            tail=f.read(limit)
                    except (OSError,u.UpdateError):
                        if failed:raise
                        tail=b"[SteamCMD output unavailable]"
                    if not failed:
                        tail=f"=== {log.name} ===\n".encode("utf-8",errors="backslashreplace")+tail+b"\n"
                    out.write(tail)
                out.flush()
                os.fsync(out.fileno())
            os.replace(name,destination)
        finally:
            Path(name).unlink(missing_ok=True)
        print(f"B2_UPDATE: diagnostic retained at .philo/{filename}",flush=True)
    except (OSError,u.UpdateError):
        pass


def update_game_locked(root, *, mode, validate, latch):
    need(mode in ("install","repair","auto") and validate in ("0","1"),"UPDATE_ARGS")
    recover(root)
    cfg=root/"enshrouded_server.json"
    if exists(cfg):
        try:
            data=config.strict(config.read_config(cfg)[0])
            if mode!="auto":config.validate_public(data,root)
            # On runtime auto-update, explicit Panel overrides can repair
            # native values later. The update must still protect world paths.
        except config.ConfigError:
            raise u.UpdateError("CONFIG_RESTORE_REQUIRED: restore a valid enshrouded_server.json from Panel backup or file manager; existing world and config kept") from None
    if exists(cfg):protected_paths(root)
    work=control(root)/"work"
    need(not exists(work),"UPDATE_CLEANUP_PENDING: review .philo/work in the file manager")
    directory(work)
    begin_transaction(work)
    # Keep metadata and game install separate so the proven SteamCMD worker
    # still receives two disposable world-free volumes and private states.
    try:
        meta=directory(work/"metadata")
        ms=directory(work/"metadata-state")
        stage=directory(work/"stage")
        state=directory(work/"state")
        print("B2_UPDATE: querying Steam public Windows build",flush=True)
        archive=work/"steamcmd_linux.tar.gz"
        sha=download_bootstrap(archive,latch)
        target=u.query_target(meta,ms,latch,bootstrap_archive=archive,bootstrap_sha=sha,public_stage=True)
        try:
            proof=u.inspect_install(root,expected_build=target["buildid"],expected_depot=target["depot_manifest"])
        except u.UpdateError:proof=None
        if proof is not None and validate=="0":
            need(not latch.requested,"UPDATE_CANCELLED")
            config.create_initial_config(root)
            print("B2_UPDATE: game already current",flush=True)
            return proof
        protected_paths(root)
        backup_world(root)
        retain_backups(root)
        target_size=target.get("size_bytes",0)
        need(type(target_size) is int and 0<=target_size<=2**63-1,"TARGET_SIZE")
        seeded=seed_stage(root,stage,state,target_size)
        if not seeded:require_space(root,target_size+u.PUBLIC_DISK_RESERVE)
        print("B2_UPDATE: downloading and verifying game assets",flush=True)
        try:
            u.run(stage,state,latch,expected_build=target["buildid"],expected_depot=target["depot_manifest"],
                  validate=validate,kind="refresh" if seeded else "install",
                  bootstrap_archive=None if seeded else archive,bootstrap_sha=sha,public_stage=True)
        finally:
            retain_steam_diagnostics(root,work)
        proof=commit(root,work,target,latch)
        config.create_initial_config(root)
        return proof
    except (u.UpdateError,OSError,ValueError):
        retain_steam_diagnostics(root,work,failed=True)
        raise
    finally:
        # Failed downloads never touch the live assets. If a swap began, leave
        # its durable journal and both asset sets for automatic recovery.
        if exists(work) and not exists(work/"journal.json"):
            try:discard_work(root,work)
            except (OSError,ValueError,u.UpdateError):
                print("B2_UPDATE: temporary cleanup deferred; inspect .philo/work before next update if needed",flush=True)

def update_game(root, *, mode, validate, latch):
    with instance_lock(root):
        return update_game_locked(root,mode=mode,validate=validate,latch=latch)
