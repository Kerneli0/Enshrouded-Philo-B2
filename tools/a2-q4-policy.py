"""Match node policy denials to the TLS probe destination and time window."""
import ipaddress
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

HOSTS = {"ghcr.io", "github.com", "codeload.github.com"}
TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
PROBE = re.compile(
    rf"\bA2 EGRESS (\S+) HTTP=\d{{3}} CURL=\d+ START=({TIME}) END=({TIME}) DST=(\S+) TLS_HELLO=1$"
)
DENIAL = re.compile(rf"^({TIME}) DENY dst=(\S+) host=(\S+)(?:\s|$)")


def destination(value):
    address, _, port = value.rpartition(":")
    if port == "443":
        try:
            return ipaddress.ip_address(address.strip("[]"))
        except ValueError:
            pass
    return None


def confirm(build_log, policy_log):
    windows = {}
    for line in build_log.splitlines():
        if match := PROBE.search(line):
            url, start, finish, attempts = match.groups()
            host = urlsplit(url).hostname
            windows[host] = (start, finish, set(map(destination, attempts.split(","))) - {None})

    seen = set()
    for line in policy_log:
        if not (match := DENIAL.match(line)):
            continue
        instant, address, host = match.groups()
        if host in HOSTS and host in windows:
            start, finish, attempts = windows[host]
            if start <= instant <= finish and destination(address) in attempts:
                print(line.rstrip())
                seen.add(host)
    missing = HOSTS - seen
    for host in sorted(missing):
        print(f"Missing fresh Q4 policy deny for {host}", file=sys.stderr)
    return not missing


if __name__ == "__main__":
    raise SystemExit(0 if confirm(Path(sys.argv[1]).read_text(), sys.stdin) else 1)
