"""Exercise Valve's real SDKs in a disposable non-root candidate container."""

import hashlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "/opt/b2")
from b2 import data_protection, update
from b2.lifecycle import StopLatch


def main():
    latch = StopLatch()
    latch.install()
    with TemporaryDirectory(dir="/home/container") as temporary:
        work = Path(temporary)
        volume, state = work / "volume", work / "state"
        for directory in (volume, state):
            directory.mkdir(mode=0o700)
        archive = work / "steamcmd.tar.gz"
        sha = data_protection.download_bootstrap(archive, latch)
        target = update.query_target(
            volume, state, latch, bootstrap_archive=archive, bootstrap_sha=sha, public_stage=True
        )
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
