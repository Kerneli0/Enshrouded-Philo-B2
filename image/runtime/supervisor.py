"""Standard Wings runtime: one instance lock, optional maintenance, actual game."""
import os
from pathlib import Path
import sys
if __package__:
    from .b2 import config, data_protection, preflight, runtime_ready, update, machine_identity
    from .b2.lifecycle import StopLatch, run_lifecycle
else:
    sys.path.insert(0,"/opt/b2")
    from b2 import config, data_protection, preflight, runtime_ready, update, machine_identity
    from b2.lifecycle import StopLatch, run_lifecycle

def console(message):print(message,flush=True)

def run_server(root,env,latch,*,emit=console):
    if latch.requested:return 0
    try:
        _,auto,validate=preflight.runtime_options(env)
        preflight.check_runtime(root)
        with data_protection.instance_lock(root):
            if latch.requested:return 0
            data_protection.recover(root)
            if auto=="1":
                emit("B2_PHASE UPDATE")
                data_protection.update_game_locked(root,mode="auto",validate=validate,latch=latch)
            if latch.requested:return 0
            proof=update.inspect_install(root)
            emit("B2_INSTALL_OK BUILD_ID="+str(proof["buildid"]))
            prepared=config.create_or_merge_config(root,env)
            if prepared.deferred:
                emit("B2_CONFIG: Custom preset required for "+",".join(prepared.deferred))
            if latch.requested:return 0
            runtime_ready.prepare_prefix(root)
            path=runtime_ready.prepare_log(root,prepared.log_path)
            raw,_=config.read_config(root/"enshrouded_server.json")
            obj=config.strict(raw)
            secrets=[obj.get("password","")]+[g.get("password","") for g in obj.get("userGroups",[]) or []]
            ready=runtime_ready.Readiness(path,emit,secrets=secrets)
            try:
                # Fixed image-owned executable. Secrets are never interpolated into shell commands.
                result=run_lifecycle(["/opt/b2/launch-game.sh"],latch,
                    safe_probe=ready.probe,signal_guard=ready.signal_guard,
                    safe_label="B2_READY: HostOnline",residual_check=ready.residual,
                    verify_drain=True,cwd=root,ready_timeout=300,stop_timeout=150,emit=emit,log_pump=ready.poll_log,
                    container_deadlines=True,diagnostic=ready.forward_diagnostic)
                return result.exit_code
            finally:ready.close()
    except (preflight.PreflightError,config.ConfigError,update.UpdateError,runtime_ready.RuntimePreparationError) as e:
        if latch.requested and isinstance(e,update.UpdateError):
            emit("B2_CANCELLED_BEFORE_START");return 0
        emit("B2_START_FAILED "+str(e));return 78
    except (OSError,ValueError,KeyError,TypeError):
        emit("B2_START_FAILED RUNTIME_PREPARATION");return 78

def main():
    latch=StopLatch();latch.install()
    if latch.requested:return 0
    try:
        source=machine_identity.prepare()
    except OSError:
        console("B2_START_FAILED MACHINE_ID_PREPARATION");return 78
    console("B2_MACHINE_ID_READY source="+source)
    return run_server(Path("/home/container"),os.environ,latch)

if __name__=="__main__":sys.exit(main())
