import importlib.util
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def load_tool(filename):
    spec = importlib.util.spec_from_file_location(filename, TOOLS / (filename + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DB = load_tool("a2-trivy-db")
DIFF = load_tool("a2-security-diff")
OCI = load_tool("a2-oci-evidence")


class ScanEvidenceTests(unittest.TestCase):
    def test_sbom_requires_the_candidate_image_id_and_layers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = root / "candidate-runtime.cdx.json"
            image_id = "sha256:" + "1" * 64
            layers = ["sha256:" + digit * 64 for digit in ("2", "3")]
            (root / "candidate-runtime.image-id").write_text(image_id + "\n")
            (root / "candidate-runtime.diffids.json").write_text(json.dumps(layers))
            properties = [{"name": "aquasecurity:trivy:ImageID", "value": image_id}]
            properties += [{"name": "aquasecurity:trivy:DiffID", "value": layer} for layer in reversed(layers)]
            document = {
                "bomFormat": "CycloneDX",
                "metadata": {"component": {"type": "container", "properties": properties}},
                "components": [{"name": "debian"}],
            }
            report.write_text(json.dumps(document))
            DIFF.check_sbom(report)

            for position in range(len(properties)):
                with self.subTest(property=properties[position]["name"]):
                    original = properties[position]["value"]
                    properties[position]["value"] = "sha256:" + "4" * 64
                    report.write_text(json.dumps(document))
                    with self.assertRaisesRegex(ValueError,"SBOM does not match"):
                        DIFF.check_sbom(report)
                    properties[position]["value"] = original

    def test_oci_hashes_raw_manifest_and_binds_it_to_the_loaded_image(self):
        files = {}

        def store_blob(data, media_type):
            digest = hashlib.sha256(data).hexdigest()
            files["blobs/sha256/" + digest] = data
            return {"digest": "sha256:" + digest, "size": len(data), "mediaType": media_type}

        def write_archive(path):
            with tarfile.open(path, "w:") as tar:
                for name, data in files.items():
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    tar.addfile(entry, io.BytesIO(data))

        diff_id = "sha256:" + "a" * 64
        config = store_blob(json.dumps({"os": "linux", "architecture": "amd64",
                                        "rootfs": {"diff_ids": [diff_id]}}).encode(), OCI.CONFIG)
        layer = store_blob(b"test layer", "application/vnd.oci.image.layer.v1.tar+gzip")
        manifest = store_blob(json.dumps({"schemaVersion": 2, "mediaType": OCI.MANIFEST,
                                          "config": config, "layers": [layer]}, indent=2).encode(), OCI.MANIFEST)
        files["index.json"] = json.dumps({"schemaVersion": 2, "manifests": [manifest]}).encode()
        loaded = {"Id": config["digest"], "RootFS": {"Layers": [diff_id]}}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive, prefix = root / "image.tar", root / "runtime"
            write_archive(archive)
            summary = OCI.collect(archive, loaded, prefix)
            self.assertEqual(summary["manifest_digest"], manifest["digest"])
            self.assertNotEqual(summary["manifest_digest"], summary["config_digest"])
            self.assertEqual(
                hashlib.sha256(prefix.with_suffix(".manifest.json").read_bytes()).hexdigest(),
                manifest["digest"].split(":")[1],
            )
            for changed in ({**loaded, "Id": manifest["digest"]},
                            {**loaded, "RootFS": {"Layers": [layer["digest"]]}}):
                with self.assertRaisesRegex(ValueError, "OCI config or diff IDs differ"):
                    OCI.collect(archive, changed, prefix)

            files["blobs/sha256/" + manifest["digest"].split(":")[1]] += b" "
            write_archive(archive)
            with self.assertRaisesRegex(ValueError, "Invalid OCI blob size"):
                OCI.collect(archive, loaded, prefix)

    def test_db_accepts_current_window_and_rejects_stale_or_future(self):
        raw = json.dumps({"Version": 2, "UpdatedAt": "2026-12-03T01:13:53.815589918Z",
                          "NextUpdate": "2026-12-04T01:13:53.815589477Z"})
        now = datetime(2026, 12, 3, 5, tzinfo=timezone.utc)
        self.assertEqual(DB.validate(raw, now)["schema"], 2)
        for instant in (datetime(2026, 12, 3, 1, tzinfo=timezone.utc),
                        datetime(2026, 12, 4, 5, tzinfo=timezone.utc)):
            with self.subTest(instant=instant), self.assertRaises(ValueError):
                DB.validate(raw, instant)

    def test_rejects_reports_swapped_across_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_id = "sha256:" + "1" * 64
            report = root / "candidate-runtime.vuln.json"
            raw = {
                "Metadata": {"OS": {"Family": "debian"}, "ImageID": image_id},
                "Results": [{"Class": "os-pkgs", "Type": "debian", "Target": "image",
                             "Packages": [{"Name": "liblmdb0", "Arch": "amd64"}]}],
            }
            report.write_text(json.dumps(raw))
            (root / "candidate-runtime.image-id").write_text(image_id)
            for name in ("trivy-version.txt", "trivy-db-metadata.json",
                         "trivy-db-freshness.json", "trivy-scan-profile.txt"):
                (root / name).write_text("scan input")
            db_hash = root / "trivy-db.sha256"
            db_hash.write_text("2" * 64)
            DIFF.provenance_file(report).write_text(json.dumps(DIFF.provenance(report)))
            self.assertTrue(DIFF.parse(report)[0])

            db_hash.write_text("3" * 64)
            with self.assertRaisesRegex(ValueError, "Scan provenance differs"):
                DIFF.parse(report)
            db_hash.write_text("2" * 64)
            report.write_text(json.dumps(raw, indent=2))
            with self.assertRaisesRegex(ValueError, "Scan provenance differs"):
                DIFF.parse(report)

    def test_no_winbind_scan_has_its_own_role_by_role_difference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("trivy-version.txt", "trivy-db-metadata.json",
                         "trivy-db-freshness.json", "trivy-scan-profile.txt"):
                (root / name).write_text("same scan input")
            (root / "trivy-db.sha256").write_text("2" * 64)
            for role in ("runtime", "installer"):
                for group, image_id in (("baseline", "1" * 64), ("no-winbind", "3" * 64)):
                    identity = f"sha256:{image_id}"
                    packages = [{"Name": "tini"}]
                    findings = []
                    if group == "baseline":
                        packages.append({"Name": "liblmdb0"})
                        findings.append({"PkgName": "liblmdb0", "Severity": "CRITICAL",
                                         "VulnerabilityID": "CVE-2019-16224"})
                    path = root / f"{group}-{role}.vuln.json"
                    path.write_text(json.dumps({
                        "Metadata": {"OS": {"Family": "debian"}, "ImageID": identity},
                        "Results": [{"Class": "os-pkgs", "Type": "debian", "Target": "image",
                                     "Packages": packages, "Vulnerabilities": findings}],
                    }))
                    (root / f"{group}-{role}.image-id").write_text(identity)
                    DIFF.provenance_file(path).write_text(json.dumps(DIFF.provenance(path)))
            (root / "security-diff.tsv").write_text("stock data\n")
            DIFF.main(root, "no-winbind")
            self.assertEqual((root / "security-diff.tsv").read_text(), "stock data\n")
            output = (root / "security-diff-no-winbind.tsv").read_text()
            self.assertEqual(output.count("package_not_in_inventory"), 2)
