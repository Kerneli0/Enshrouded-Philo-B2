#!/bin/sh
# Check the effective egress policy from the same BuildKit worker.
set -eu

probe_denied() {
    url=$1
    status=0
    code=$(curl -sS --proto '=https' --connect-timeout 5 --max-time 10 \
        -o /dev/null -w '%{http_code}' "$url") || status=$?
    printf 'A2 EGRESS %s HTTP=%s CURL=%s\n' "$url" "$code" "$status"
    case "$status:$code" in
        0:403|0:451|6:000|7:000|28:000) ;;
        *) printf 'Old upstream was reachable or its policy could not be verified.\n' >&2; exit 1 ;;
    esac
}

curl -fsS --proto '=https' --connect-timeout 10 --max-time 30 \
    -o /dev/null https://deb.debian.org/debian/dists/trixie/InRelease
curl -fsSI --proto '=https' --connect-timeout 10 --max-time 30 \
    -o /dev/null https://github.com/GloriousEggroll/proton-ge-custom/releases/tag/GE-Proton11-16
probe_denied 'https://ghcr.io/v2/ouiheberg/yolks/manifests/sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf'
probe_denied 'https://github.com/OuiHeberg/yolks.git/info/refs?service=git-upload-pack'
probe_denied 'https://codeload.github.com/OuiHeberg/yolks/tar.gz/e98d04742d6a5e69fa0f026392cd0d9c6858bc03'
printf 'PHILO_A2_UPSTREAM_PROBES_PASS\n'
