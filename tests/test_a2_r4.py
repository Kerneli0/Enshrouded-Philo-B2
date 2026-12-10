"""A2 gate regressions. Stub only external Docker, network and sleep calls."""
import hashlib
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_a2_scan_evidence import load_tool

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "image/runtime"))


class ShellTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)
        self.env = {**os.environ, "PATH": f"{self.work}:{os.environ['PATH']}"}

    def executable(self, name, content):
        path = self.work / name
        path.write_text(content)
        path.chmod(0o755)

    def call(self, script, *args):
        return subprocess.run(
            ["bash", str(ROOT / script), *map(str, args)],
            cwd=ROOT, env=self.env, text=True, capture_output=True,
        )


class Q4Tests(ShellTests):
    def setUp(self):
        super().setUp()
        self.executable("curl", """#!/bin/sh
case "$*" in
    *deb.debian.org*) exit 0 ;;
    *GloriousEggroll*) exit 22 ;;
    *github.com/OuiHeberg/yolks.git*) host=github.com; http=$Q4_TEST_GIT_HTTP ;;
    *ghcr.io*) host=ghcr.io; http=$Q4_TEST_REGISTRY_HTTP ;;
    *codeload.github.com/OuiHeberg*) host=codeload.github.com; http=000 ;;
    *) exit 99 ;;
esac
case " $Q4_TEST_DENY_HOSTS " in
    *" $host "*)
        printf '%s DENY dst=%s:443 host=%s\\n' \
            "${Q4_TEST_TIME:-$(date -u +%FT%TZ)}" "${Q4_TEST_DESTINATION:-192.0.2.1}" "$host" >> "$Q4_TEST_POLICY" ;;
esac
printf '%s' "$http"
if [ "$http" = 000 ]; then
    if [ "${Q4_TEST_DNS_FAIL:-0}" = 1 ]; then exit 6; fi
    printf '%s\\n' '*   Trying 192.0.2.1:443...' '* TLSv1.3 (OUT), TLS handshake, Client hello (1):' >&2
    exit 28
fi
""")
        # A timeout has no HTTP response.
        self.env["Q4_TEST_GIT_HTTP"] = "000"
        self.env["Q4_TEST_REGISTRY_HTTP"] = "000"

    def probe(self):
        return self.call("image/base/check-build-network.sh")

    def test_restricted_builder_does_not_need_proton_http_access(self):
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("github.com/OuiHeberg/yolks.git/info/refs", result.stdout)
        self.assertIn("PHILO_A2_UPSTREAM_PROBES_PASS", result.stdout)

    def test_reachable_old_git_or_registry_fails(self):
        for variable, response in (("Q4_TEST_GIT_HTTP", "200"),
                                   ("Q4_TEST_REGISTRY_HTTP", "401")):
            with self.subTest(variable=variable), patch.dict(self.env, {variable: response}):
                result = self.probe()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"HTTP={response}", result.stdout)
                self.assertNotIn("PHILO_A2_UPSTREAM_PROBES_PASS", result.stdout)

    def run_worker(self, new_hosts):
        hosts = ("ghcr.io", "github.com", "codeload.github.com")
        self.evidence = Path(tempfile.mkdtemp(dir=self.work))
        policy = self.work / "policy.log"

        def log(hostnames):
            return "".join(
                f"2026-12-03T08:00:00Z DENY dst=192.0.2.1:443 host={host}\n"
                for host in hostnames
            )

        policy.write_text(log(hosts))
        self.env.update(Q4_TEST_POLICY=str(policy), Q4_TEST_DENY_HOSTS=" ".join(new_hosts))
        self.executable("docker", """#!/bin/sh
case "$*" in *'--target a2-network-check'*) ;; *) exit 96 ;; esac
exec sh image/base/check-build-network.sh
""")
        return self.call("tools/a2-q4-check.sh", self.evidence, policy)

    def test_worker_requires_a_fresh_policy_deny_for_every_old_host(self):
        result = self.run_worker(("ghcr.io", "codeload.github.com"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing fresh Q4 policy deny for github.com", result.stderr)

    def test_worker_records_new_denies_from_the_build_window(self):
        result = self.run_worker(("ghcr.io", "github.com", "codeload.github.com"))
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = (self.evidence / "q4-policy-denials.log").read_text().splitlines()
        self.assertEqual(len(recorded), 3)
        self.assertIn("PHILO_A2_Q4_POLICY_PASS", result.stdout)

    def test_mismatched_policy_records_do_not_confirm_worker_denies(self):
        hosts = ("ghcr.io", "github.com", "codeload.github.com")
        for variable, value in (("Q4_TEST_TIME", "2000-01-01T00:00:00Z"),
                                ("Q4_TEST_DESTINATION", "192.0.2.9"),
                                ("Q4_TEST_DNS_FAIL", "1")):
            with self.subTest(variable=variable), patch.dict(self.env, {variable: value}):
                result = self.run_worker(hosts)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("PHILO_A2_Q4_POLICY_PASS", result.stdout)


class SdkRetryTests(ShellTests):
    def sdk(self, *outcomes):
        (self.work / "outcomes").write_text("\n".join(outcomes) + "\n")
        self.env["SDK_TEST_WORK"] = str(self.work)
        self.executable("sleep", "#!/bin/sh\nexit 0\n")
        self.executable("docker", """#!/bin/sh
case "$1" in
    image) printf 'sha256:%064d\\n' 1 ;;
    run)
        count=0
        if [ -f "$SDK_TEST_WORK/count" ]; then read -r count < "$SDK_TEST_WORK/count"; fi
        count=$((count + 1))
        printf '%s\\n' "$count" > "$SDK_TEST_WORK/count"
        outcome=$(sed -n "$count p" "$SDK_TEST_WORK/outcomes")
        case "$outcome" in
            metadata) echo "A2_SDK_QUERY_FAILED APP_INFO_ROOT steamcmd_log_bytes=3390" >&2; exit 75 ;;
            integrity) echo "STEAM_SDK_COPY_MISMATCH bits=32" >&2; exit 1 ;;
            pass) echo "PHILO_A2_STEAM_SDK_PASS metadata_build=1" ;;
            *) exit 95 ;;
        esac ;;
    *) exit 96 ;;
esac
""")
        return self.call("tools/a2-sdk-check.sh", "test:rc1", self.work / "attempts")

    def test_metadata_retry_keeps_failed_attempt_and_success(self):
        result = self.sdk("metadata", "pass")
        self.assertEqual(result.returncode, 0, result.stderr)
        logs = self.work / "attempts"
        self.assertIn("APP_INFO_ROOT", (logs / "attempt-1.log").read_text())
        self.assertIn("PHILO_A2_STEAM_SDK_PASS", (logs / "attempt-2.log").read_text())

    def test_persistent_metadata_failure_is_bounded_and_fails(self):
        result = self.sdk("metadata", "metadata", "metadata", "pass")
        self.assertEqual(result.returncode, 75, result.stderr)
        self.assertEqual((self.work / "count").read_text().strip(), "3")

    def test_integrity_failure_is_immediate(self):
        result = self.sdk("integrity", "pass")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((self.work / "count").read_text().strip(), "1")

    def test_query_classifies_only_missing_app_info_root_as_retryable(self):
        sdk = load_tool("a2-steam-sdk")
        for raw, code, reason in ((b"Logged in OK\n", 75, "APP_INFO_ROOT"),
                                  (b'"620" { "name" "Other app" }', 1, "APP_INFO_APP_ID")):
            def query(*args, **kwargs):
                return sdk.update.parse_app_info(raw)

            stderr = StringIO()
            with self.subTest(reason=reason), patch.multiple(
                sdk,
                TemporaryDirectory=lambda **_: tempfile.TemporaryDirectory(),
                StopLatch=lambda: type("Latch", (), {"install": lambda self: None})(),
            ), patch.object(sdk.machine_identity, "prepare", return_value="container-local"), \
                    patch.object(sdk.data_protection, "download_bootstrap", return_value="sha"), \
                    patch.object(sdk.update, "query_target", side_effect=query), \
                    redirect_stdout(StringIO()), redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as caught:
                    sdk.main()
                self.assertEqual(caught.exception.code, code)
                self.assertIn(reason, stderr.getvalue())


class BuildInputTests(ShellTests):
    def test_missing_archive_explains_preparation_before_q4(self):
        result=self.call("image/base/proton-archive.sh","verify",
                         ROOT/"image/base/proton.lock.tsv","11-16",self.work)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("GE-Proton11-16-x86_64.tar.gz",result.stderr)
        self.assertIn("before enabling the Q4 GitHub block",result.stderr)

    def test_failed_fetch_keeps_curl_status_and_explains_q4_order(self):
        self.executable("curl","#!/bin/sh\nexit 28\n")
        destination=self.work/"archives"
        result=self.call("image/base/proton-archive.sh","fetch",
                         ROOT/"image/base/proton.lock.tsv","11-16",destination)
        self.assertEqual(result.returncode,28)
        self.assertIn("before enabling the Q4 GitHub block",result.stderr)
        self.assertEqual(list(destination.iterdir()),[])

    def test_prepared_archive_must_match_the_lock(self):
        archive = self.work / "GE-Proton11-16-x86_64.tar.gz"
        archive.write_bytes(b"locked original")
        digest = hashlib.sha512(archive.read_bytes()).hexdigest()
        lock = self.work / "proton.lock.tsv"
        lock.write_text(f"version\tcommit\tsha512\n11-16\t{'a' * 40}\t{digest}\n")
        command = ["sh", str(ROOT / "image/base/proton-archive.sh"),
                   "verify", str(lock), "11-16", str(self.work)]
        result = subprocess.run(command, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        archive.write_bytes(b"modified archive")
        result = subprocess.run(command, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("PHILO_PROTON_ARCHIVE_PASS", result.stdout)

    def test_preview_selects_local_proton_and_experimental_lock(self):
        self.env["PHILO_PROTON_DIR"] = str(self.work)
        result = self.call("build.sh", "--dry-run", "--no-winbind")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count(f"--build-context proton_material={self.work}"), 2)
        self.assertEqual(result.stdout.count("B2_DEBIAN_LOCK=debian-no-winbind.lock.tsv"), 2)
        self.assertIn("--tag local/philo-b2:v1.1.1-rc2-no-winbind", result.stdout)
        self.assertIn("--tag local/philo-b2-installer:v1.1.1-rc2-no-winbind", result.stdout)
