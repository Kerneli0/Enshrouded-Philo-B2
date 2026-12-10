"""Standard Wings installer: install into /mnt/server as its non-root owner."""
from pathlib import Path
import os
import pwd
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from b2 import update, machine_identity
from b2.lifecycle import StopLatch

def drop_to_volume_owner(root):
    if not update.real_dir(root) or root==Path("/"):
        raise update.UpdateError("INSTALL_VOLUME_PATH")
    st=root.stat()
    if os.geteuid()==0:
        if st.st_uid==0:
            if any(root.iterdir()):
                raise update.UpdateError("INSTALL_ROOT_OWNED_NONEMPTY_VOLUME: use the Wings data owner")
            account=pwd.getpwnam("container")
            os.chown(root,account.pw_uid,account.pw_gid)
            st=root.stat()
        if st.st_uid==0:
            raise update.UpdateError("STEAMCMD_ROOT_FORBIDDEN")
        os.setgroups([])
        os.setgid(st.st_gid);os.setuid(st.st_uid)
    if os.geteuid()==0 or not os.access(root,os.W_OK|os.X_OK):
        raise update.UpdateError("INSTALL_VOLUME_PERMISSION")
    os.environ["HOME"]=str(root)

def main(argv):
    if argv:
        raise update.UpdateError("INSTALL_ARGUMENTS")
    root=Path("/mnt/server")
    validate=os.environ.get("VALIDATE","0")
    if validate not in ("0","1"):
        raise update.UpdateError("VALIDATE_INVALID")
    os.umask(0o077)
    latch=StopLatch();latch.install()
    drop_to_volume_owner(root)
    try:
        source=machine_identity.prepare()
    except OSError as e:
        raise update.UpdateError("MACHINE_ID_PREPARATION") from e
    print("B2_MACHINE_ID_READY source="+source,flush=True)
    proof=update.update_game(root,mode="repair",validate=validate,latch=latch)
    print("B2_INSTALL_READY BUILD_ID="+str(proof["buildid"]),flush=True)

if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except (update.UpdateError,OSError,ValueError,KeyError) as e:
        print("B2_INSTALL_FAILED",str(e) if isinstance(e,update.UpdateError) else type(e).__name__,flush=True)
        sys.exit(1)
