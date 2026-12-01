#!/bin/bash
# Developer-only actual dual build and image smoke check. No Panel writes or game launch.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v docker >/dev/null || { echo "Docker Engine is required for the actual build." >&2; exit 127; }
command -v python3 >/dev/null
[[ $# -eq 0 ]] || { echo "Usage: $0" >&2; exit 2; }
bash ./build.sh
python3 -I -B - <<'PY'
import json, pathlib, subprocess
root=pathlib.Path(".")
egg=json.loads((root/"Philo-B2-v1.0.2-egg.json").read_text())
runtime=next(iter(egg["docker_images"].values())).removeprefix("~")
installer=egg["scripts"]["installation"]["container"]
lock=json.loads((root/"image/security/lock.json").read_text())
versions={k:v["version"] for k,v in lock.items()}
smoke=r"""
import ctypes, json, os, pathlib, subprocess, sys
sys.path.insert(0,"/opt/b2")
from b2 import config, data_protection, preflight, runtime_ready, update
role=sys.argv[1]
expected=json.loads(sys.argv[2])
for name,version in expected.items():
    got=subprocess.check_output(["dpkg-query","-W","-f=${Version}",name],text=True).strip()
    if got!=version:raise SystemExit("PACKAGE_VERSION "+name)
for p in ("/opt/proton/proton","/opt/proton/files/bin/wine","/opt/proton/files/bin/wineserver","/usr/bin/tini",
          "/opt/b2/install.sh","/opt/b2/launch-game.sh"):
    if not os.access(p,os.X_OK):raise SystemExit("EXECUTABLE_MISSING "+p)
ctypes.CDLL("libvulkan.so.1")
if role=="runtime" and os.geteuid()==0:raise SystemExit("RUNTIME_ROOT")
if role=="installer" and os.geteuid()!=0:raise SystemExit("INSTALLER_USER")
for filename in ("LICENSE","licenses/OuiHeberg-yolks-LICENSE.md","licenses/GE-Proton-LICENSE","licenses/GE-Proton-LICENSE.proton","licenses/GE-Proton-dist.LICENSE"):
    if not pathlib.Path("/opt/b2",filename).is_file():raise SystemExit("LICENSE_MISSING")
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
    if labels.get("org.opencontainers.image.version")!="v1.0.2":raise SystemExit("VERSION_LABEL "+role)
    if role=="runtime" and (cfg["Entrypoint"]!=["/usr/bin/tini","-g","--"] or cfg["Cmd"]!=["/usr/bin/python3","-I","-B","/opt/b2/supervisor.py"]):raise SystemExit("ENTRYPOINT")
    if role=="installer" and cfg.get("Entrypoint"):raise SystemExit("INSTALLER_ENTRYPOINT")
    subprocess.run(["docker","run","--rm","--network","none","--entrypoint","/usr/bin/python3","-i",tag,"-I","-B","-",role,json.dumps(versions)],input=smoke,text=True,check=True)
    print("PHILO_IMAGE "+role+" "+tag+" "+meta["Id"],flush=True)
print("PHILO_SOURCE_REVISION "+revision)
PY
echo "PHILO_BUILD_PASS"
