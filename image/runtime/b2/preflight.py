"""Required runtime prerequisites only; no private host or resource policy."""
import ctypes
import os
from pathlib import Path
import platform
import tempfile
from . import config

class PreflightError(RuntimeError):pass

def runtime_options(env):
    port=config.allocation(env)
    auto=env.get("AUTO_UPDATE","0");validate=env.get("VALIDATE","0")
    if auto not in ("0","1"):raise PreflightError("AUTO_UPDATE_INVALID")
    if validate not in ("0","1"):raise PreflightError("VALIDATE_INVALID")
    return port,auto,validate

def write_probe(root):
    try:
        with tempfile.NamedTemporaryFile(prefix=".philo-probe-",dir=root) as f:
            f.write(b"probe");f.flush()
        return True
    except OSError:return False

def check_runtime(root):
    if platform.machine()!="x86_64":raise PreflightError("ARCH_AMD64_REQUIRED")
    if os.geteuid()==0:raise PreflightError("NON_ROOT_REQUIRED")
    if not root.is_absolute() or root==Path("/") or not root.is_dir() or root.resolve()!=root:
        raise PreflightError("VOLUME_PATH")
    if not write_probe(root):raise PreflightError("VOLUME_NOT_WRITABLE")
    if not write_probe(Path("/tmp")):raise PreflightError("TMP_NOT_WRITABLE")
    for name in ("/opt/proton/proton","/opt/proton/files/bin/wine","/opt/proton/files/bin/wineserver"):
        if not Path(name).is_file() or not os.access(name,os.X_OK):
            raise PreflightError("PROTON_DEPENDENCY")
    try:ctypes.CDLL("libvulkan.so.1")
    except OSError:raise PreflightError("VULKAN_DEPENDENCY") from None
