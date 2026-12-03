import importlib.util
import json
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


class ScanEvidenceTests(unittest.TestCase):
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
