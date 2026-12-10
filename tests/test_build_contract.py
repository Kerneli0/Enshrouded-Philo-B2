"""Verify the A1 build contract without Docker."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "image/base"
EXPECTED_BASE = "docker.io/library/debian@sha256:ab3b3c8c5159eebfca4376430132d53c4d425f869c765ecbe47177a030da575d"

class BuildContractTests(unittest.TestCase):
    def test_two_standard_targets_with_shared_pinned_debian_layer(self):
        dockerfile = (ROOT / "image/Dockerfile").read_text()
        self.assertEqual([line.split()[1] for line in dockerfile.splitlines()
                          if line.startswith("FROM ") and "/" in line.split()[1]], [EXPECTED_BASE])
        self.assertIn("--network=none --mount=type=bind,from=debian-fetch", dockerfile)
        self.assertIn("FROM packages AS common", dockerfile)
        self.assertIn("COPY --from=proton /opt/proton/ /opt/proton/", dockerfile)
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
                                     ("local/philo-b2:v1.1.0-rc1", "local/philo-b2-installer:v1.1.0-rc1"), lines):
            self.assertIn(f"--target {target}", line)
            self.assertIn(f"--tag {tag}", line)
            self.assertIn("--platform linux/amd64", line)
            self.assertIn("--provenance=false", line)
            self.assertIn("--sbom=false", line)
            self.assertNotIn("unix:///run/docker.sock", line)
            self.assertNotIn("/var/lib/philo-b2", line)
            self.assertIn("B2_PROTON_VERSION=11-16", line)
            self.assertRegex(line, r"B2_SOURCE_SHA=[0-9a-f]{64}")
        control = subprocess.check_output(["bash", str(ROOT/"build.sh"), "--dry-run", "--proton=11-9"], text=True)
        self.assertEqual(control.count("B2_PROTON_VERSION=11-9"), 2)
        self.assertEqual(control.count("-rc1-proton11-9"), 4)

    def test_debian_lock_covers_entire_inventory_and_download_digests(self):
        with (BASE/"debian.lock.tsv").open() as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertTrue(rows)
        self.assertEqual(len({(row["package"],row["arch"]) for row in rows}),len(rows))
        self.assertTrue({"python3","tini","lib32gcc-s1","libvulkan1"} <= {r["package"] for r in rows})
        for row in rows:
            self.assertIn(row["arch"], {"all", "amd64"})
            self.assertTrue(row["source"] and row["source_version"])
            if row["url"] == "-":
                self.assertEqual((row["size"],row["sha256"]),("-","-"))
            else:
                self.assertRegex(row["url"],r"^https://deb\.debian\.org/(debian|debian-security)/pool/")
                self.assertRegex(row["sha256"],r"^[0-9a-f]{64}$")
                self.assertGreater(int(row["size"]),0)
        ca = next(row for row in rows if row["package"] == "ca-certificates")
        dockerfile = (ROOT/"image/Dockerfile").read_text()
        self.assertIn("--checksum=sha256:"+ca["sha256"],dockerfile)

    def test_proton_patch_fails_closed_on_upstream_drift(self):
        line = 'append_to_env_str(self.env, "WINEDLLOVERRIDES", "lsteamclient=d", ";")'
        with tempfile.TemporaryDirectory() as directory:
            proton = Path(directory)/"proton"
            command = [sys.executable,"-I","-B",str(BASE/"prepare-proton.py"),str(proton)]
            proton.write_text(f"if True:\n    {line}\n")
            subprocess.run(command,check=True)
            self.assertEqual(proton.read_text(),"if True:\n    pass\n")
            for content in ("pass\n",f"{line}\n{line}\n",f"  {line}\n"):
                proton.write_text(content)
                self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0)
                self.assertEqual(proton.read_text(),content)

if __name__ == "__main__":
    unittest.main()
