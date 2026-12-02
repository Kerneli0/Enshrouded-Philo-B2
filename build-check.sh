#!/bin/bash
# Developer-only actual dual build and image smoke check. No Panel writes or game launch.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v docker >/dev/null || { echo "Docker Engine is required for the actual build." >&2; exit 127; }
command -v python3 >/dev/null
version=v1.1.0-a1
proton=11-16
if [[ $# -eq 1 && $1 == --proton=11-9 ]]; then
    version+=-proton11-9
    proton=11-9
elif [[ $# -ne 0 ]]; then
    echo "Usage: $0 [--proton=11-9]" >&2
    exit 2
fi
bash ./build.sh "$@"
python3 -I -B - "$version" "$proton" <<'PY'
import csv, json, pathlib, subprocess, sys
version, proton=sys.argv[1:]
runtime="local/philo-b2:"+version
installer="local/philo-b2-installer:"+version
with pathlib.Path("image/base/debian.lock.tsv").open() as lock:
    inventory=sorted([row["package"],row["arch"],row["version"]] for row in csv.DictReader(lock,delimiter="\t"))
smoke=r"""
import ctypes, json, os, pathlib, subprocess, sys
sys.path.insert(0,"/opt/b2")
from b2 import config, data_protection, preflight, runtime_ready, update
role=sys.argv[1]
expected=json.loads(sys.argv[2])
rows=subprocess.check_output(["dpkg-query","-W","-f=${db:Status-Status}\\t${Package}\\t${Architecture}\\t${Version}\\n"],text=True)
actual=sorted(row.split("\t")[1:] for row in rows.splitlines() if row.startswith("installed\t"))
if actual!=expected:raise SystemExit("PACKAGE_INVENTORY_DRIFT")
for p in ("/opt/proton/proton","/opt/proton/files/bin/wine","/opt/proton/files/bin/wineserver","/usr/bin/tini",
          "/opt/b2/install.sh","/opt/b2/launch-game.sh"):
    if not os.access(p,os.X_OK):raise SystemExit("EXECUTABLE_MISSING "+p)
ctypes.CDLL("libvulkan.so.1")
if role=="runtime" and os.geteuid()==0:raise SystemExit("RUNTIME_ROOT")
if role=="installer" and os.geteuid()!=0:raise SystemExit("INSTALLER_USER")
for filename in ("/opt/b2/LICENSE","/opt/proton/LICENSE","/opt/b2/licenses/OuiHeberg-yolks-LICENSE.md",
                 "/opt/b2/licenses/GE-Proton-LICENSE","/opt/b2/licenses/GE-Proton-LICENSE.proton",
                 "/opt/b2/licenses/GE-Proton-dist.LICENSE"):
    if not pathlib.Path(filename).is_file():raise SystemExit("LICENSE_MISSING")
if "Visitor" not in [r["name"] for r in config.template_data()["userGroups"]]:raise SystemExit("ROLE_TEMPLATE")
print("PHILO_IMAGE_SMOKE_PASS "+role+" PACKAGES="+str(len(expected)),flush=True)
"""
revision=None
for role,tag in (("runtime",runtime),("installer",installer)):
    meta=json.loads(subprocess.check_output(["docker","image","inspect",tag],text=True))[0]
    if (meta["Os"],meta["Architecture"])!=("linux","amd64"):raise SystemExit("IMAGE_PLATFORM "+role)
    cfg=meta["Config"];labels=cfg.get("Labels") or {}
    rev=labels.get("org.opencontainers.image.revision","")
    if len(rev)!=64 or (revision is not None and revision!=rev):raise SystemExit("SOURCE_REVISION "+role)
    revision=rev
    if labels.get("org.opencontainers.image.version")!=version:raise SystemExit("VERSION_LABEL "+role)
    if "GE_PROTON_VERSION="+proton not in cfg["Env"]:raise SystemExit("PROTON_VERSION "+role)
    if cfg.get("StopSignal")!="SIGINT":raise SystemExit("STOP_SIGNAL "+role)
    if role=="runtime" and (cfg["Entrypoint"]!=["/usr/bin/tini","-g","--"] or cfg["Cmd"]!=["/usr/bin/python3","-I","-B","/opt/b2/supervisor.py"]):raise SystemExit("ENTRYPOINT")
    if role=="installer" and cfg.get("Entrypoint"):raise SystemExit("INSTALLER_ENTRYPOINT")
    subprocess.run(["docker","run","--rm","--network","none","--entrypoint","/usr/bin/python3","-i",tag,"-I","-B","-",role,json.dumps(inventory)],input=smoke,text=True,check=True)
    print("PHILO_IMAGE "+role+" "+tag+" "+meta["Id"],flush=True)
print("PHILO_SOURCE_REVISION "+revision)
PY
echo "PHILO_BUILD_PASS"
