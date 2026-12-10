"""Developer build-check must report real failures, never a synthetic PASS."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
class BuildCheckTests(unittest.TestCase):
    def test_failed_docker_build_does_not_claim_pass(self):
        script=ROOT/"build-check.sh"
        self.assertTrue(script.is_file(),"build-check missing")
        with tempfile.TemporaryDirectory() as td:
            fake=Path(td)/"docker"
            fake.write_text("#!/bin/sh\nexit 42\n");fake.chmod(0o755)
            p=subprocess.run(["bash",str(script)],env={**os.environ,"PATH":td+":"+os.environ["PATH"],
                                                        "PHILO_PROTON_DIR":td},
                             capture_output=True,text=True)
            self.assertEqual(p.returncode,42)
            self.assertNotIn("PHILO_BUILD_PASS",p.stdout)
