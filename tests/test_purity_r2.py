"""R2 package cleanup and container-local identity regression tests (no Docker)."""
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from runtime.b2 import machine_identity as identity

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "image/base/finalize-packages.sh"


class IdentityTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.etc = self.root / "etc-id"
        self.etc.touch()
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.directory = self.tmp / "philo-b2-identity"
        self.local = self.directory / "machine-id"

    def prepare(self):
        return identity.prepare(self.etc, self.tmp)

    def test_injected_read_only_id_is_used_without_modification(self):
        expected = b"a" * 32 + b"\n"
        self.etc.write_bytes(expected)
        self.etc.chmod(0o444)
        self.assertEqual(self.prepare(), "injected")
        self.assertEqual(self.local.read_bytes(), expected)
        self.assertEqual(self.etc.read_bytes(), expected)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.local.stat().st_mode), 0o600)

    def test_injected_id_without_newline(self):
        self.etc.write_bytes(b"b" * 32)
        self.assertEqual(self.prepare(), "injected")
        self.assertEqual(self.local.read_bytes(), b"b" * 32 + b"\n")

    def test_no_injection_is_random_and_stable_in_container(self):
        self.assertEqual(self.prepare(), "container-local")
        first = self.local.read_bytes()
        self.assertRegex(first, rb"^[0-9a-f]{32}\n$")
        self.assertEqual(self.prepare(), "container-local")
        self.assertEqual(first, self.local.read_bytes())
        self.assertEqual(self.etc.read_bytes(), b"")
        other = self.root / "other-tmp"
        other.mkdir()
        self.assertEqual(identity.prepare(self.etc, other), "container-local")
        self.assertNotEqual(first, (other / "philo-b2-identity/machine-id").read_bytes())

    def test_injected_id_replaces_local_fallback(self):
        self.prepare()
        self.etc.write_bytes(b"c" * 32 + b"\n")
        self.assertEqual(self.prepare(), "injected")
        self.assertEqual(self.local.read_bytes(), self.etc.read_bytes())
        self.assertEqual(list(self.directory.iterdir()), [self.local])

    def test_absent_mount_target_uses_fallback(self):
        self.etc.unlink()
        self.assertEqual(self.prepare(), "container-local")
        self.assertFalse(self.etc.exists())

    def test_malformed_nonempty_injection_is_rejected_without_output(self):
        for raw in (b"x", b"0" * 32, b"A" * 32, b"a" * 34):
            self.etc.write_bytes(raw)
            with self.assertRaises(OSError):
                self.prepare()
        self.assertFalse(self.directory.exists())

    def test_injected_symlink_rejected(self):
        self.etc.unlink()
        self.etc.symlink_to("/dev/null")
        with self.assertRaises(OSError):
            self.prepare()

    def test_private_directory_symlink_or_wrong_mode_rejected(self):
        self.directory.symlink_to(self.root)
        with self.assertRaises(OSError):
            self.prepare()
        self.directory.unlink()
        self.directory.mkdir(mode=0o700)
        # chmod is independent of the caller's umask. Assert the bad fixture.
        self.directory.chmod(0o755)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o755)
        with self.assertRaises(OSError):
            self.prepare()

    def test_existing_identity_symlink_and_hardlink_rejected(self):
        self.directory.mkdir(mode=0o700)
        victim = self.root / "victim"
        victim.write_bytes(b"d" * 32 + b"\n")
        victim.chmod(0o600)
        self.local.symlink_to(victim)
        with self.assertRaises(OSError):
            self.prepare()
        self.local.unlink()
        os.link(victim, self.local)
        with self.assertRaises(OSError):
            self.prepare()
        self.assertEqual(victim.read_bytes(), b"d" * 32 + b"\n")

    def test_corrupt_local_file_not_silently_replaced(self):
        self.directory.mkdir(mode=0o700)
        self.local.write_bytes(b"invalid")
        self.local.chmod(0o600)
        with self.assertRaises(OSError):
            self.prepare()
        self.assertEqual(self.local.read_bytes(), b"invalid")


class CleanupTests(unittest.TestCase):
    removed = (
        "var/log/apt/eipp.log.xz", "var/log/apt/history.log", "var/log/apt/term.log",
        "var/log/dpkg.log", "var/cache/debconf/templates.dat-old", "var/cache/debconf/config.dat-old",
    )
    kept = ("var/cache/debconf/templates.dat", "var/cache/debconf/config.dat",
            "var/lib/dpkg/status", "etc/shadow", "etc/gshadow", "etc/shadow-", "etc/gshadow-",
            "var/cache/apt/archives/lock", "var/lib/apt/lists/lock")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        for path in (*self.removed, *self.kept, "etc/machine-id", "var/lib/dbus/machine-id"):
            p = self.root / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(path.encode())
        for path in ("tmp", "var/tmp"):
            (self.root / path).mkdir(parents=True)

    def clean(self):
        return subprocess.run(["sh", str(CLEAN), str(self.root)], capture_output=True, text=True)

    def test_same_stage_cleanup_preserves_active_databases(self):
        for _ in range(2):
            proc = self.clean()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("PHILO_PACKAGE_PURITY_PASS", proc.stdout)
        for path in self.removed:
            self.assertFalse((self.root / path).exists())
        for path in self.kept:
            self.assertEqual((self.root / path).read_bytes(), path.encode())
        etc = self.root / "etc/machine-id"
        self.assertFalse(etc.is_symlink())
        self.assertEqual(etc.read_bytes(), b"")
        self.assertEqual(stat.S_IMODE(etc.stat().st_mode), 0o444)
        self.assertEqual(os.readlink(self.root / "var/lib/dbus/machine-id"), "/tmp/philo-b2-identity/machine-id")

    def test_cache_residue_fails_without_recursive_deletion(self):
        p = self.root / "var/cache/apt/archives/unexpected.deb"
        p.write_bytes(b"residue")
        proc = self.clean()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("PHILO_PACKAGE_CACHE_RESIDUE", proc.stderr)
        self.assertEqual(p.read_bytes(), b"residue")

    def test_temp_residue_fails_without_recursive_deletion(self):
        p = self.root / "tmp/unexpected"
        p.write_bytes(b"residue")
        proc = self.clean()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("PHILO_PACKAGE_TEMP_RESIDUE", proc.stderr)
        self.assertEqual(p.read_bytes(), b"residue")

    def test_dockerfile_cleanup_occurs_in_packages_stage(self):
        text = (ROOT / "image/Dockerfile").read_text()
        packages = text.split("FROM debian-base AS packages", 1)[1].split("FROM packages AS a2-network-check", 1)[0]
        self.assertIn("sh /input/install-debian.sh", packages)
        self.assertIn("&& sh /input/finalize-packages.sh /", packages)
        self.assertNotIn("dbus-uuidgen --ensure", text)
        self.assertEqual(packages.count("\nRUN "), 1)

    def test_r2_egg_changes_only_identity_fields(self):
        r1 = json.loads((ROOT / "tests/fixtures/eggs/Philo-B2-v1.1.1-rc1-egg.json").read_text())
        r2 = json.loads((ROOT / "tools/candidates/Philo-B2-v1.1.1-rc2-egg.json").read_text())
        self.assertEqual(list(r2["docker_images"].values()), ["~local/philo-b2:v1.1.1-rc2"])
        self.assertEqual(r2["scripts"]["installation"]["container"], "local/philo-b2-installer:v1.1.1-rc2")
        r1["name"] = r2["name"]
        r1["docker_images"] = r2["docker_images"]
        r1["scripts"]["installation"]["container"] = r2["scripts"]["installation"]["container"]
        self.assertEqual(r1, r2)
