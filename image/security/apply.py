"""Install only the acquired Debian security packages in a disposable offline container."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

ROOT=Path("/mnt")
ENV={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LC_ALL":"C","DEBIAN_FRONTEND":"noninteractive","HOME":"/root","PYTHONDONTWRITEBYTECODE":"1"}
EXPECTED={
 "libgssapi-krb5-2":("1.21.3-5+deb13u1","1.21.3-5+deb13u2"),
 "libk5crypto3":("1.21.3-5+deb13u1","1.21.3-5+deb13u2"),
 "libkrb5-3":("1.21.3-5+deb13u1","1.21.3-5+deb13u2"),
 "libkrb5support0":("1.21.3-5+deb13u1","1.21.3-5+deb13u2"),
 "libzstd1":("1.5.7+dfsg-1","1.5.7+dfsg-1+deb13u1"),
 "login.defs":("1:4.17.4-2","1:4.17.4-2+deb13u1"),
 "passwd":("1:4.17.4-2","1:4.17.4-2+deb13u1"),
 "libc-bin":("2.41-12+deb13u4","2.41-12+deb13u5"),
 "libc-l10n":("2.41-12+deb13u4","2.41-12+deb13u5"),
 "libc6":("2.41-12+deb13u4","2.41-12+deb13u5"),
 "libc6-i386":("2.41-12+deb13u4","2.41-12+deb13u5"),
 "locales":("2.41-12+deb13u4","2.41-12+deb13u5"),
 "libfreetype6":("2.13.3+dfsg-1+deb13u1","2.13.3+dfsg-1+deb13u2"),
 "libnghttp2-14":("1.64.0-1.1+deb13u1","1.64.0-1.1+deb13u2"),
}

def need(ok, code):
    if not ok:
        raise RuntimeError(code)

def cmd(*args,env=ENV,timeout=120):
    result=subprocess.run(args,env=env,cwd="/",stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
    if result.returncode:
        print(result.stdout,flush=True)
        raise RuntimeError("OFFLINE_COMMAND_FAILED_"+Path(args[0]).name)
    return result.stdout

def parse_lock(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            need(k not in out,"DUPLICATE_LOCK_KEY")
            out[k]=v
        return out
    lock=json.loads(raw,object_pairs_hook=unique)
    need(type(lock) is dict and set(lock)==set(EXPECTED),"LOCK_PACKAGE_SET")
    names=set()
    for name,row in lock.items():
        need(type(row) is dict and set(row)=={"architecture","bytes","local_filename","repository_filename","sha256","version","old_version"},"LOCK_ROW")
        arch="all" if name in ("libc-l10n","locales","login.defs") else "amd64"
        need(row["architecture"]==arch and (row["old_version"],row["version"])==EXPECTED[name],"LOCK_VERSION")
        need(type(row["bytes"]) is int and 0<row["bytes"]<=32*1024**2 and type(row["sha256"]) is str and re.fullmatch(r"[a-f0-9]{64}",row["sha256"]),"LOCK_DIGEST")
        f=row["local_filename"];r=row["repository_filename"]
        need(type(f) is str and re.fullmatch(r"[A-Za-z0-9.+_%:~\-]+\.deb",f) and f not in names,"LOCK_FILENAME")
        need(type(r) is str and re.fullmatch(r"pool/[A-Za-z0-9.+_~/-]+\.deb",r) and not any(x in ("","..",".") for x in r.split("/")),"LOCK_REPOSITORY")
        names.add(f)
    need(sum(row["bytes"] for row in lock.values())<=64*1024**2,"LOCK_BUDGET")
    return lock

def verify_artifacts(root,lock):
    need(root.resolve()==root and root.is_dir(),"ARTIFACT_ROOT")
    paths=[]
    for name,row in sorted(lock.items()):
        f=root/row["local_filename"]
        fd=os.open(f,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as src:
            st=os.fstat(src.fileno())
            need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size==row["bytes"],"DEB_FILE_"+name)
            need(hashlib.file_digest(src,"sha256").hexdigest()==row["sha256"],"DEB_HASH_"+name)
            end=f.lstat()
            need((st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)==(end.st_dev,end.st_ino,end.st_size,end.st_mtime_ns,end.st_ctime_ns),"DEB_DRIFT")
        fields=[cmd("/usr/bin/dpkg-deb","-f",str(f),key).strip() for key in ("Package","Version","Architecture")]
        need(fields==[name,row["version"],row["architecture"]],"DEB_METADATA_"+name)
        paths.append(str(f))
    return paths

def inventory():
    rows={}
    output=cmd("/usr/bin/dpkg-query","-W","-f=${db:Status-Status}\\t${Package}\\t${Architecture}\\t${Version}\\n")
    for line in output.splitlines():
        state,p,a,v=line.split("\t")
        if state=="installed":
            need(re.fullmatch(r"[a-z0-9][a-z0-9.+-]+",p) and re.fullmatch(r"[a-z0-9-]+",a) and v and p+":"+a not in rows,"INVENTORY_FORMAT")
            rows[p+":"+a]=v
    return rows

def expected_after(before,lock):
    expected=dict(before)
    for p,r in lock.items():
        key=p+":"+r["architecture"]
        need(before.get(key)==r["old_version"] and [x for x in before if x.startswith(p+":")]==[key],"BASE_PACKAGE_"+p)
        expected[key]=r["version"]
    return expected

def plan_check(text,lock):
    changes={}
    configured={}
    for line in text.splitlines():
        need(not line.startswith(("Remv ","Purg ")),"APT_REMOVAL")
        if line.startswith("Inst "):
            m=re.fullmatch(r"Inst ([a-z0-9.+-]+)(?::([a-z0-9-]+))? \[([^\]]+)\] \(([^ )]+) local-deb \[([a-z0-9-]+)\]\)(?: \[.*\])?",line)
            need(m is not None and m[1] in lock and m[1] not in changes,"APT_PLAN_FORMAT")
            row=lock[m[1]]
            need(m[2] in (None,row["architecture"]) and m[3]==row["old_version"] and m[4]==row["version"] and m[5]==row["architecture"],"APT_PLAN_VERSION")
            changes[m[1]]=m[4]
        elif line.startswith("Conf "):
            m=re.fullmatch(r"Conf ([a-z0-9.+-]+)(?::([a-z0-9-]+))? \(([^ )]+) local-deb \[([a-z0-9-]+)\]\)(?: \[.*\])?",line)
            need(m is not None and m[1] in lock and m[1] not in configured,"APT_CONFIG_FORMAT")
            row=lock[m[1]]
            need(m[2] in (None,row["architecture"]) and m[3]==row["version"] and m[4]==row["architecture"],"APT_CONFIG_VERSION")
            configured[m[1]]=m[3]
    wanted={p:r["version"] for p,r in lock.items()}
    need(changes==configured==wanted,"APT_PLAN_NOT_EXACT")

def apt_environment(scratch, extended_states):
    for d in ("parts","lists","lists/partial","archives","archives/partial","logs"):
        (scratch/d).mkdir(mode=0o700)
    (scratch/"empty.list").touch()
    (scratch/"extended_states").write_bytes(extended_states.read_bytes() if extended_states is not None and extended_states.exists() else b"")
    # Read no image-specific APT hooks, sources, repositories, authentication overrides
    # or network preferences. APT itself and dpkg remain Debian's installed tools.
    config=scratch/"apt.conf"
    config.write_text(f'Dir::Etc::Parts "{scratch/"parts"}";\nDir::Etc::Main "/dev/null";\n')
    opts=[]
    for k,v in {
        "Dir::Etc::sourcelist":scratch/"empty.list","Dir::Etc::sourceparts":scratch/"parts",
        "Dir::State::lists":scratch/"lists","Dir::State::extended_states":scratch/"extended_states",
        "Dir::Cache::archives":scratch/"archives","Dir::Cache::pkgcache":"","Dir::Cache::srcpkgcache":"",
        "Dir::Log":str(scratch/"logs")+"/","APT::Sandbox::User":"root",
        "APT::Get::AllowUnauthenticated":"false","Acquire::AllowInsecureRepositories":"false",
        "Acquire::AllowDowngradeToInsecureRepositories":"false","Acquire::Retries":"0",
        "Dpkg::Use-Pty":"false",
    }.items():
        opts+=["-o",str(k)+"="+str(v)]
    for value in ("--log="+str(scratch/"logs/dpkg.log"),"--force-confdef","--force-confold"):
        opts+=["-o","DPkg::Options::="+value]
    return opts,{**ENV,"APT_CONFIG":str(config),"TMPDIR":str(scratch)}

def install_command(opts,paths):
    # --no-download breaks APT 3.0.3 explicit local packages (relative filename
    # passed to dpkg). Instead use empty sources, no index, exact absolute .debs
    # and the container's hard network=none boundary. Local reads are required.
    return ["/usr/bin/apt-get",*opts,"--no-remove","--only-upgrade","--no-install-recommends","-y","install",*paths]

@contextlib.contextmanager
def no_services(path):
    original=os.path.lexists(path)
    if original:
        s=path.lstat()
        need(stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode),"POLICY_RC_TYPE")
    # Unique sibling backup is moved back even if APT raises; no original bytes lost.
    fd,name=tempfile.mkstemp(prefix=".philo-policy-",dir=path.parent)
    os.close(fd);backup=Path(name);backup.unlink()
    try:
        if original:os.replace(path,backup)
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o755)
        with os.fdopen(fd,"wb") as f:
            f.write(b"#!/bin/sh\nexit 101\n")
            os.fchmod(f.fileno(),0o755)
        yield
    finally:
        if os.path.lexists(backup):os.replace(backup,path)
        elif not original and os.path.lexists(path):path.unlink()

def check_dpkg():
    need(not cmd("/usr/bin/dpkg","--audit").strip(),"DPKG_AUDIT")

def run():
    need(os.geteuid()==0 and cmd("/usr/bin/dpkg","--print-architecture").strip()=="amd64","PLATFORM")
    need("VERSION_CODENAME=trixie" in Path("/etc/os-release").read_text(),"DEBIAN_RELEASE")
    need(ROOT.resolve()==ROOT and ROOT.is_dir() and os.statvfs(ROOT).f_flag&os.ST_RDONLY,"ARTIFACT_MOUNT_NOT_READONLY")
    lockfile=ROOT/"lock.json"
    need(lockfile.resolve()==lockfile and lockfile.is_file() and 0<lockfile.stat().st_size<64*1024,"LOCK_FILE")
    lock=parse_lock(lockfile.read_bytes())
    paths=verify_artifacts(ROOT,lock)
    # No partial/base-package repair: only an already fully configured base is eligible.
    check_dpkg()
    before=inventory()
    expected=expected_after(before,lock)
    with tempfile.TemporaryDirectory(prefix="philo-security-",dir="/tmp") as tmp:
        opts,env=apt_environment(Path(tmp),Path("/var/lib/apt/extended_states"))
        command=install_command(opts,paths)
        plan=cmd(command[0],"-s",*command[1:],env=env)
        print(plan,flush=True)
        plan_check(plan,lock)
        print("PHILO_SECURITY_OFFLINE_EXACT_PLAN_OK",flush=True)
        with no_services(Path("/usr/sbin/policy-rc.d")):
            print(cmd(*command,env=env,timeout=600),flush=True)
        check_dpkg()
        print(cmd("/usr/bin/apt-get",*opts,"check",env=env),flush=True)
        after=inventory()
        need(after==expected,"FINAL_PACKAGE_INVENTORY_DRIFT")
        verify_artifacts(ROOT,lock)
    print("PHILO_SECURITY_APPLY="+json.dumps({"before":before,"after":after},sort_keys=True,separators=(",",":")),flush=True)
    print("PHILO_SECURITY_APPLY_OK",flush=True)

if __name__=="__main__":
    run()
