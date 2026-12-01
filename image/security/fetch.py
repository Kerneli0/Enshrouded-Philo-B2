"""Acquire the exact historically authenticated Debian packages for the image build."""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request

MAX_PACKAGE_BYTES = 32 * 1024 * 1024
DEBIAN = "https://deb.debian.org/debian/"
SECURITY = "https://deb.debian.org/debian-security/"


def verify(path: Path, row: dict) -> None:
    if path.is_symlink() or not path.is_file() or path.stat().st_size != row["bytes"]:
        raise ValueError(f"Package length/type mismatch: {path.name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
            raise ValueError(f"Package digest mismatch: {path.name}")


def download_package(url: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as source, target.open("wb") as out:
        if not source.geturl().startswith("https://"):
            raise ValueError("Security package redirected away from HTTPS")
        total = 0
        while block := source.read(128 * 1024):
            total += len(block)
            if total > MAX_PACKAGE_BYTES:
                raise ValueError("Security package exceeds download limit")
            out.write(block)


def acquire_one(root: Path, row: dict, *, download=download_package) -> Path:
    """Use a local exact cache if present; otherwise fetch the locked official file."""
    target = root / row["local_filename"]
    cache = root / "debs" / row["local_filename"]
    if target.exists() or target.is_symlink():
        verify(target, row)
        return target
    with tempfile.TemporaryDirectory(prefix="fetch-", dir=root) as tmpdir:
        pending = Path(tmpdir) / target.name
        if cache.exists() or cache.is_symlink():
            verify(cache, row)
            shutil.copyfile(cache, pending)
        else:
            repository = row["repository_filename"]
            origin = SECURITY if repository.startswith("pool/updates/") else DEBIAN
            download(origin + repository, pending)
        verify(pending, row)
        pending.replace(target)
    return target


def main() -> None:
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root))
    from apply import parse_lock
    lock = parse_lock((root / "lock.json").read_bytes())
    for name, row in sorted(lock.items()):
        try:
            acquire_one(root, row)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Cannot acquire locked package {name}: {exc}. "
                             "Supply the matching original Debian .deb in image/security/debs/ "
                             "or intentionally review and update the dependency baseline.") from exc
        print(f"Verified {name} {row['version']}", flush=True)


if __name__ == "__main__":
    main()
