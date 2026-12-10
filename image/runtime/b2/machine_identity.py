"""Container-local D-Bus identity without writing to the read-only Wings root.

/etc/machine-id is a regular empty mount target in the image. Wings supplies
its per-server ID there. The legacy D-Bus path points to a private file in
/tmp; use the injected ID when valid, otherwise a random container-local ID.
No ID is stored in the game volume or logged. Without an injection, callers
that insist on /etc/machine-id (rather than D-Bus) still need an external mount.
"""
import os
from pathlib import Path
import re
import secrets
import stat
import uuid


class IdentityError(OSError):
    pass


def _read(fd):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > 33:
        raise IdentityError("MACHINE_ID_FILE")
    raw = os.read(fd, 34)
    if len(raw) > 33:
        raise IdentityError("MACHINE_ID_FILE")
    return raw


def _valid(raw):
    value = raw.removesuffix(b"\n")
    return value if re.fullmatch(rb"[0-9a-f]{32}", value) and value != b"0" * 32 else None


def prepare(etc=Path("/etc/machine-id"), temp=Path("/tmp")):
    """Return only the identity source label, never the ID itself."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(etc, flags)
    except FileNotFoundError:
        injected = None
    else:
        try:
            raw = _read(fd)
            injected = _valid(raw)
            if raw and injected is None:
                raise IdentityError("MACHINE_ID_INVALID_INJECTION")
        finally:
            os.close(fd)
    directory = temp / "philo-b2-identity"
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        pass
    dfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(dfd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise IdentityError("MACHINE_ID_DIRECTORY")
        try:
            fd = os.open("machine-id", flags, dir_fd=dfd)
        except FileNotFoundError:
            current = None
        else:
            try:
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600:
                    raise IdentityError("MACHINE_ID_LOCAL_FILE")
                current = _valid(_read(fd))
                if current is None:
                    raise IdentityError("MACHINE_ID_LOCAL_INVALID")
            finally:
                os.close(fd)
        value = injected or current or uuid.uuid4().hex.encode("ascii")
        if current != value:
            name = ".new-" + secrets.token_hex(16)
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(value + b"\n")
                os.replace(name, "machine-id", src_dir_fd=dfd, dst_dir_fd=dfd)
            finally:
                try:
                    os.unlink(name, dir_fd=dfd)
                except FileNotFoundError:
                    pass
        return "injected" if injected is not None else "container-local"
    finally:
        os.close(dfd)
