#!/bin/bash
# Developer-only actual dual build and image smoke check. No Panel writes or game launch.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v docker >/dev/null || { echo "Docker Engine is required for the actual build." >&2; exit 127; }
command -v python3 >/dev/null
version=$(cat image/VERSION)
[[ $version =~ ^v[0-9]+\.[0-9]+\.[0-9]+-rc[0-9]+$ ]] || { echo "Invalid candidate version" >&2; exit 2; }
proton=11-16
debian_lock=image/base/debian.lock.tsv
for option in "$@"; do
    case "$option" in
        --proton=11-9) proton=11-9 ;;
        --no-winbind) debian_lock=image/base/debian-no-winbind.lock.tsv ;;
        *) echo "Usage: $0 [--proton=11-9] [--no-winbind]" >&2; exit 2 ;;
    esac
done
if [[ $proton == 11-9 ]]; then
    version+=-proton11-9
fi
if [[ $debian_lock == image/base/debian-no-winbind.lock.tsv ]]; then
    version+=-no-winbind
fi
bash ./build.sh "$@"
python3 -I -B - "$version" "$proton" "$debian_lock" <<'PY'
import csv, json, pathlib, re, subprocess, sys, tempfile, time
version, proton, debian_lock=sys.argv[1:]
runtime="local/philo-b2:"+version
installer="local/philo-b2-installer:"+version
with pathlib.Path(debian_lock).open() as lock:
    inventory=sorted([row["package"],row["arch"],row["version"]] for row in csv.DictReader(lock,delimiter="\t"))
smoke=r"""
import ctypes, json, os, pathlib, struct, subprocess, sys
sys.path.insert(0,"/opt/b2")
from b2 import config, data_protection, preflight, runtime_ready, update
role=sys.argv[1]
expected=json.loads(sys.argv[2])
if pathlib.Path("/opt/b2/version").read_text().strip()!=sys.argv[3]:raise SystemExit("VERSION_FILE")
rows=subprocess.check_output(["dpkg-query","-W","-f=${db:Status-Status}\\t${Package}\\t${Architecture}\\t${Version}\\n"],text=True)
actual=sorted(row.split("\t")[1:] for row in rows.splitlines() if row.startswith("installed\t"))
if actual!=expected:raise SystemExit("PACKAGE_INVENTORY_DRIFT")
for p in ("/opt/proton/proton","/opt/proton/files/bin/wine","/opt/proton/files/bin/wineserver","/usr/bin/tini",
          "/opt/b2/install.sh","/opt/b2/launch-game.sh"):
    if not os.access(p,os.X_OK):raise SystemExit("EXECUTABLE_MISSING "+p)
ctypes.CDLL("libvulkan.so.1")
wine=pathlib.Path("/opt/proton/files/lib/wine")
for bits,arch,machine in ((32,"i386",0x14c),(64,"x86_64",0x8664)):
    update.sdk_data(wine/f"{arch}-unix/lsteamclient.so",bits)
    with (wine/f"{arch}-windows/lsteamclient.dll").open("rb") as dll:
        header=dll.read(64)
        if len(header)!=64 or header[:2]!=b"MZ":raise SystemExit("STEAM_BRIDGE_PE")
        dll.seek(struct.unpack_from("<I",header,60)[0])
        if dll.read(6)!=b"PE\0\0"+struct.pack("<H",machine):raise SystemExit("STEAM_BRIDGE_ARCH")
if "lsteamclient=d" in pathlib.Path("/opt/proton/proton").read_text():
    raise SystemExit("STEAM_BRIDGE_DISABLED")
if role=="runtime" and os.geteuid()==0:raise SystemExit("RUNTIME_ROOT")
if role=="installer" and os.geteuid()!=0:raise SystemExit("INSTALLER_USER")
for filename in ("/opt/b2/LICENSE","/opt/proton/LICENSE","/opt/b2/licenses/OuiHeberg-yolks-LICENSE.md",
                 "/opt/b2/licenses/GE-Proton-LICENSE","/opt/b2/licenses/GE-Proton-LICENSE.proton",
                 "/opt/b2/licenses/GE-Proton-dist.LICENSE"):
    if not pathlib.Path(filename).is_file():raise SystemExit("LICENSE_MISSING")
if "Visitor" not in [r["name"] for r in config.template_data()["userGroups"]]:raise SystemExit("ROLE_TEMPLATE")
if pathlib.Path("/etc/machine-id").read_bytes()!=b"":raise SystemExit("BAKED_MACHINE_ID")
for p in ("/var/log/apt/eipp.log.xz","/var/log/apt/history.log","/var/log/apt/term.log","/var/log/dpkg.log",
          "/var/cache/debconf/templates.dat-old","/var/cache/debconf/config.dat-old"):
    if os.path.lexists(p):raise SystemExit("PACKAGE_RESIDUE "+p)
for p in ("/var/cache/debconf/templates.dat","/var/cache/debconf/config.dat","/var/lib/dpkg/status"):
    if not pathlib.Path(p).is_file():raise SystemExit("ACTIVE_PACKAGE_DB_MISSING "+p)
print("PHILO_IMAGE_SMOKE_PASS "+role+" PACKAGES="+str(len(expected)),flush=True)
"""

def verify_tini_signal(tag):
    probe = (
        "import signal,time\n"
        "def stop(*args):\n"
        "    print('SIGINT_RECEIVED',flush=True)\n"
        "    raise SystemExit(0)\n"
        "signal.signal(signal.SIGINT,stop)\n"
        "print('SIGNAL_READY',flush=True)\n"
        "time.sleep(45)\n"
        "raise SystemExit(1)\n"
    )
    container=subprocess.check_output(
        ["docker","run","-d","--network","none","--read-only",tag,"/usr/bin/python3","-I","-B","-c",probe],
        text=True,timeout=30,
    ).strip()
    try:
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            logs=subprocess.check_output(["docker","logs",container],text=True,timeout=5)
            if "SIGNAL_READY" in logs.splitlines():
                break
            time.sleep(0.25)
        else:
            raise SystemExit("TINI_PROBE_START_TIMEOUT")
        subprocess.run(["docker","kill","--signal=SIGINT",container],check=True,stdout=subprocess.DEVNULL,timeout=10)
        result=subprocess.check_output(["docker","wait",container],text=True,timeout=10).strip()
        logs=subprocess.check_output(["docker","logs",container],text=True,timeout=5)
        if result!="0" or "SIGINT_RECEIVED" not in logs.splitlines():
            raise SystemExit("TINI_SIGINT_NOT_DELIVERED")
        print("PHILO_A2_TINI_SIGINT_PASS "+tag,flush=True)
    finally:
        subprocess.run(["docker","rm","-f",container],check=True,stdout=subprocess.DEVNULL,timeout=15)

def verify_machine_identity(role, tag):
    # Use the same read-only root / writable tmpfs contract as Wings. Installer
    # runs the application only after dropping to the volume owner.
    probe = r"""
import ctypes, hashlib, os, pathlib, stat, subprocess, sys
sys.path.insert(0, "/opt/b2")
from b2 import machine_identity
source=sys.argv[1]
assert os.geteuid()!=0
etc=pathlib.Path("/etc/machine-id")
legacy=pathlib.Path("/var/lib/dbus/machine-id")
assert stat.S_ISREG(etc.lstat().st_mode)
assert legacy.is_symlink() and str(legacy.readlink())=="/tmp/philo-b2-identity/machine-id"
assert machine_identity.prepare()==source
value=legacy.read_bytes().strip()
assert len(value)==32 and value!=b"0"*32
assert machine_identity.prepare()==source and legacy.read_bytes().strip()==value
assert etc.read_bytes().strip()==(value if source=="injected" else b"")
assert subprocess.check_output(["dbus-uuidgen","--get"]).strip()==value
lib=ctypes.CDLL("libdbus-1.so.3")
lib.dbus_get_local_machine_id.restype=ctypes.c_void_p
lib.dbus_free.argtypes=[ctypes.c_void_p]
ptr=lib.dbus_get_local_machine_id()
assert ptr
try: assert ctypes.string_at(ptr)==value
finally: lib.dbus_free(ptr)
print(hashlib.sha256(value).hexdigest())
"""
    def run(source, mount=()):
        command=["docker","run","--rm","--pull=never","--network","none","--read-only",
                 "--tmpfs","/tmp:rw,nosuid,nodev,mode=1777,size=16m"]
        if role=="installer":command += ["--user","988:988"]
        command += [*mount,"--entrypoint","/usr/bin/python3","-i",tag,"-I","-B","-",source]
        result=subprocess.check_output(command,input=probe,text=True,timeout=30).strip()
        if not re.fullmatch(r"[0-9a-f]{64}",result):raise SystemExit("MACHINE_ID_PROBE_OUTPUT")
        return result
    with tempfile.TemporaryDirectory() as directory:
        path=pathlib.Path(directory)/"machine-id"
        path.write_text("1234567890abcdef1234567890abcdef\n");path.chmod(0o444)
        run("injected",["--mount",f"type=bind,source={path},target=/etc/machine-id,readonly"])
    if run("container-local")==run("container-local"):
        raise SystemExit("MACHINE_ID_INSTANCE_COLLISION")
    print("PHILO_R2_MACHINE_ID_PASS "+role,flush=True)

revision=None
for role,tag in (("runtime",runtime),("installer",installer)):
    meta=json.loads(subprocess.check_output(["docker","image","inspect",tag],text=True))[0]
    if (meta["Os"],meta["Architecture"])!=("linux","amd64"):raise SystemExit("IMAGE_PLATFORM "+role)
    cfg=meta["Config"];labels=cfg.get("Labels") or {}
    rev=labels.get("org.opencontainers.image.revision","")
    if not re.fullmatch(r"[0-9a-f]{64}",rev) or (revision is not None and revision!=rev):raise SystemExit("SOURCE_REVISION "+role)
    revision=rev
    if labels.get("org.opencontainers.image.version")!=version:raise SystemExit("VERSION_LABEL "+role)
    if "GE_PROTON_VERSION="+proton not in cfg["Env"]:raise SystemExit("PROTON_VERSION "+role)
    if cfg.get("StopSignal")!="SIGINT":raise SystemExit("STOP_SIGNAL "+role)
    expectation=("container","/home/container") if role=="runtime" else ("root","/mnt/server")
    if (cfg.get("User"),cfg.get("WorkingDir"))!=expectation:raise SystemExit("USER_OR_WORKDIR "+role)
    if role=="runtime" and (cfg["Entrypoint"]!=["/usr/bin/tini","-g","--"] or cfg["Cmd"]!=["/usr/bin/python3","-I","-B","/opt/b2/supervisor.py"]):raise SystemExit("ENTRYPOINT")
    if role=="installer" and cfg.get("Entrypoint"):raise SystemExit("INSTALLER_ENTRYPOINT")
    subprocess.run(["docker","run","--rm","--network","none","--entrypoint","/usr/bin/python3","-i",tag,"-I","-B","-",role,json.dumps(inventory),version],input=smoke,text=True,check=True)
    verify_machine_identity(role,tag)
    if role=="runtime":
        verify_tini_signal(tag)
    print("PHILO_IMAGE "+role+" "+tag+" "+meta["Id"],flush=True)
print("PHILO_SOURCE_REVISION "+revision)
PY
echo "PHILO_BUILD_PASS"
