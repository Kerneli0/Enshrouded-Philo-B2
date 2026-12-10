#!/bin/sh
# Check the effective egress policy from the same BuildKit worker.
set -eu
export LC_ALL=C
trace=$(mktemp)
trap 'rm -f -- "$trace"' EXIT

probe_denied() {
    url=$1
    status=0
    started=$(date -u +%FT%TZ)
    code=$(curl -q -sSv --proto '=https' --connect-timeout 5 --max-time 10 \
        -o /dev/null -w '%{http_code}' "$url" 2>"$trace") || status=$?
    finished=$(date -u +%FT%TZ)
    destinations=$(awk '/^\* +Trying / {sub(/\.\.\.$/, "", $3); print $3}' "$trace" | paste -sd, -)
    hello=0
    if grep -Fq 'TLS handshake, Client hello (1)' "$trace"; then hello=1; fi
    printf 'A2 EGRESS %s HTTP=%s CURL=%s START=%s END=%s DST=%s TLS_HELLO=%s\n' \
        "$url" "$code" "$status" "$started" "$finished" "${destinations:--}" "$hello"
    # Curl can time out before its TLS handshake. Require the attempt to have
    # emitted ClientHello so an SNI denial can actually refer to this probe.
    test "$hello" = 1 || return 1
    case "$status:$code" in
        0:403|0:451|28:000|35:000|52:000|56:000) ;;
        *) printf 'Old upstream was reachable or its policy could not be verified.\n' >&2; return 1 ;;
    esac
}

curl -q -fsS --proto '=https' --connect-timeout 10 --max-time 30 \
    -o /dev/null https://deb.debian.org/debian/dists/trixie/InRelease
printf 'PHILO_A2_DEBIAN_EGRESS_PASS\n'
failed=0
probe_denied 'https://ghcr.io/v2/ouiheberg/yolks/manifests/sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf' || failed=1
probe_denied 'https://github.com/OuiHeberg/yolks.git/info/refs?service=git-upload-pack' || failed=1
probe_denied 'https://codeload.github.com/OuiHeberg/yolks/tar.gz/e98d04742d6a5e69fa0f026392cd0d9c6858bc03' || failed=1
test "$failed" = 0
printf 'PHILO_A2_UPSTREAM_PROBES_PASS\n'
