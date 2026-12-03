#!/usr/bin/env bash
# Require both worker probes and new denies from the actual egress policy.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: bash tools/a2-q4-check.sh EVIDENCE_DIRECTORY POLICY_LOG" >&2; exit 2; }
evidence=$(cd -- "$1" && pwd -P)
policy=$(realpath -- "$2")
[[ -f $policy && -r $policy ]] || { echo "A2 needs a readable Q4 deny log" >&2; exit 2; }
cd -- "$(dirname -- "$0")/.."

read -r identity offset <<< "$(stat -Lc '%d:%i %s' -- "$policy")"
printf 'started=%s\n' "$(date -u +%FT%TZ)" > "$evidence/q4-policy-window.txt"
result=0
# Clear Docker's client proxy build args so the RUNs exercise the node policy.
docker buildx build --no-cache --platform linux/amd64 --target a2-network-check --output type=cacheonly \
    --build-arg HTTP_PROXY= --build-arg http_proxy= --build-arg HTTPS_PROXY= --build-arg https_proxy= \
    --build-arg ALL_PROXY= --build-arg all_proxy= image 2>&1 | tee "$evidence/q4-build-network.log" || result=$?
printf 'finished=%s\n' "$(date -u +%FT%TZ)" >> "$evidence/q4-policy-window.txt"
read -r current_identity current_size <<< "$(stat -Lc '%d:%i %s' -- "$policy")"
if [[ $identity != "$current_identity" ]] || (( current_size < offset )); then
    echo "Q4 deny log rotated or was truncated during the probes. Retry with a stable policy log." >&2
    exit 1
fi
denies=0
dd if="$policy" iflag=skip_bytes,count_bytes skip="$offset" count="$((current_size - offset))" status=none |
    awk '
        BEGIN {
            required["host=ghcr.io"] = 1
            required["host=github.com"] = 1
            required["host=codeload.github.com"] = 1
        }
        $1 ~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9:]+Z$/ && $2 == "DENY" {
            for (i = 3; i <= NF; ++i) {
                if ($i in required) {
                    print $1, $2, $i
                    seen[$i] = 1
                }
            }
        }
        END {
            for (field in required) {
                if (!(field in seen)) {
                    print "Missing fresh Q4 policy deny for " substr(field, 6) > "/dev/stderr"
                    missing = 1
                }
            }
            exit missing
        }
    ' > "$evidence/q4-policy-denials.log" || denies=$?
if (( result != 0 || denies != 0 )) || ! grep -Fq 'PHILO_A2_UPSTREAM_PROBES_PASS' "$evidence/q4-build-network.log"; then
    exit 1
fi
printf 'PHILO_A2_Q4_POLICY_PASS\n'
