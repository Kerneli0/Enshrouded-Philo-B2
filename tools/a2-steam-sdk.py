"""Exercise Valve's real SDKs in a disposable non-root candidate container."""

import hashlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "/opt/b2")
from b2 import data_protection, update, machine_identity
from b2.lifecycle import StopLatch


def main():
    latch = StopLatch()
    latch.install()
    try:
        source = machine_identity.prepare()
    except OSError:
        raise SystemExit("A2_SDK_MACHINE_ID_PREPARATION") from None
    print("B2_MACHINE_ID_READY source=" + source, flush=True)
    with TemporaryDirectory(dir="/home/container") as temporary:
        work = Path(temporary)
        volume, state = work / "volume", work / "state"
        for directory in (volume, state):
            directory.mkdir(mode=0o700)
        archive = work / "steamcmd.tar.gz"
        print("A2 SDK phase=bootstrap", flush=True)
        try:
            sha = data_protection.download_bootstrap(archive, latch)
        except (OSError, update.UpdateError) as error:
            raise SystemExit(f"A2_SDK_BOOTSTRAP_FAILED {type(error).__name__}: {error}") from None
        print(f"A2 SDK phase=anonymous-metadata-query bootstrap_sha256={sha}", flush=True)
        try:
            target = update.query_target(
                volume, state, latch, bootstrap_archive=archive, bootstrap_sha=sha, public_stage=True
            )
        except update.UpdateError as error:
            log_size = sum(log.stat().st_size for log in state.glob("metadata-*.log"))
            print(f"A2_SDK_QUERY_FAILED {error} steamcmd_log_bytes={log_size}", file=sys.stderr, flush=True)
            # A fresh metadata query may recover from the missing-root response.
            # Parser, bootstrap and SDK integrity failures use the normal error exit.
            raise SystemExit(75 if str(error) == "APP_INFO_ROOT" else 1) from None
        print(f"A2 SDK phase=copy metadata_build={target['buildid']}", flush=True)
        update.sync_sdk(volume)
        for bits in (32, 64):
            source = update.sdk_data(volume / f"steamcmd/linux{bits}/steamclient.so", bits)
            installed = update.sdk_data(volume / f".steam/sdk{bits}/steamclient.so", bits)
            if installed != source:
                raise SystemExit(f"STEAM_SDK_COPY_MISMATCH bits={bits}")
            print(f"STEAM_SDK bits={bits} sha256={hashlib.sha256(source).hexdigest()}", flush=True)
        print(f"PHILO_A2_STEAM_SDK_PASS metadata_build={target['buildid']} bootstrap_sha256={sha}", flush=True)


if __name__ == "__main__":
    main()
