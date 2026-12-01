"""A0: verify build entrypoints and artifact integrity without Docker."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SECURITY = ROOT / "image/security"
EXPECTED_BASE = "ghcr.io/ouiheberg/yolks@sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf"

class BuildContractTests(unittest.TestCase):
    def test_two_standard_targets_with_shared_security_layer(self):
        dockerfile = (ROOT / "image/Dockerfile").read_text()
        self.assertIn(f"FROM {EXPECTED_BASE} AS security-fetch", dockerfile)
        self.assertIn(f"FROM {EXPECTED_BASE} AS common", dockerfile)
        self.assertIn("--network=none --mount=type=bind,from=security-fetch", dockerfile)
        self.assertIn("FROM common AS runtime", dockerfile)
        self.assertIn("COPY LICENSE /opt/b2/LICENSE", dockerfile)
        self.assertIn("COPY licenses/ /opt/b2/licenses/", dockerfile)
        self.assertEqual((ROOT / "LICENSE").read_bytes(), (ROOT / "image/LICENSE").read_bytes())
        self.assertIn("FROM common AS installer", dockerfile)
        self.assertIn('USER container', dockerfile)
        self.assertIn('WORKDIR /mnt/server', dockerfile)

    def test_build_dry_run_targets_and_no_private_host_binding(self):
        proc = subprocess.run(["bash", str(ROOT / "build.sh"), "--dry-run"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), 2, lines)
        for target, tag, line in zip(("runtime", "installer"),
                                     ("ghcr.io/kerneli0/enshrouded-philo-b2:v1.0.2", "ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.0.2"), lines):
            self.assertIn(f"--target {target}", line)
            self.assertIn(f"--tag {tag}", line)
            self.assertIn("--platform linux/amd64", line)
            self.assertIn("--provenance=false", line)
            self.assertIn("--sbom=false", line)
            self.assertNotIn("unix:///run/docker.sock", line)
            self.assertNotIn("/var/lib/philo-b2", line)
            self.assertRegex(line, r"B2_SOURCE_SHA=[0-9a-f]{64}")

    def test_security_inputs_are_the_original_fourteen(self):
        lock = json.loads((SECURITY / "lock.json").read_text())
        self.assertEqual(len(lock), 14)
        self.assertEqual(lock["libc6"]["version"], "2.41-12+deb13u5")
        self.assertEqual(lock["libc6"]["sha256"], "b59b0625cd1a791375d40dab23a4d5d3d0641e3d0a773501becdc3725b7f99cf")
        self.assertEqual(lock["passwd"]["version"], "1:4.17.4-2+deb13u1")
        self.assertTrue((SECURITY / "apply.py").is_file())
        self.assertTrue((SECURITY / "fetch.py").is_file())

    def test_fetch_rejects_corrupt_cache_and_verifies_download(self):
        fetch_path = SECURITY / "fetch.py"
        self.assertTrue(fetch_path.is_file(), "security fetcher missing")
        spec = importlib.util.spec_from_file_location("security_fetch", fetch_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        payload = b"test-package"
        row = {"bytes":len(payload), "sha256":hashlib.sha256(payload).hexdigest(),
               "local_filename":"test.deb", "repository_filename":"pool/main/t/test/test.deb"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "debs"; cache.mkdir()
            (cache / "test.deb").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                module.acquire_one(root, row, download=lambda *_: self.fail("bad cache must fail"))
            (cache / "test.deb").unlink()
            def download(url, target):
                self.assertEqual(url, "https://deb.debian.org/debian/pool/main/t/test/test.deb")
                target.write_bytes(payload)
            module.acquire_one(root, row, download=download)
            self.assertEqual((root/"test.deb").read_bytes(), payload)
            (root/"test.deb").unlink()
            (cache/"test.deb").write_bytes(payload)
            module.acquire_one(root,row,download=lambda *_: self.fail("verified cache should be reused"))
            self.assertEqual((root/"test.deb").read_bytes(),payload)

if __name__ == "__main__":
    unittest.main()
