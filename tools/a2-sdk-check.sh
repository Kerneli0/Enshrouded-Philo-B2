#!/usr/bin/env bash
# Test one loaded runtime image with an empty temporary home and Valve egress.
set -euo pipefail
[[ $# -eq 1 || $# -eq 2 ]] || { echo "Usage: bash tools/a2-sdk-check.sh RUNTIME_IMAGE [NEW_ATTEMPT_DIRECTORY]" >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
id=$(docker image inspect --format '{{.Id}}' "$1")
printf 'A2 SDK image=%s\n' "$id"
# Keep the image's tini entrypoint so orphan processes can be reaped during drain.
run_sdk() {
    docker run --rm --read-only --tmpfs /home/container:rw,exec,nosuid,mode=1777,size=2g \
        --tmpfs /tmp:rw,exec,nosuid,mode=1777,size=256m -i "$id" \
        /usr/bin/python3 -I -B - < "$root/a2-steam-sdk.py"
}
if [[ $# -eq 1 ]]; then
    run_sdk
    exit 0
fi

mkdir -- "$2"
for attempt in 1 2 3; do
    log="$2/attempt-$attempt.log"
    result=0
    run_sdk > "$log" 2>&1 || result=$?
    printf 'image=%s attempt=%s exit=%s\n' "$id" "$attempt" "$result" | tee "$2/attempt-$attempt.result"
    cat -- "$log"
    if (( result == 0 )); then
        grep -q '^PHILO_A2_STEAM_SDK_PASS ' "$log"
        exit 0
    fi
    if (( result != 75 || attempt == 3 )) ||
        ! grep -Eq '^A2_SDK_QUERY_FAILED APP_INFO_ROOT steamcmd_log_bytes=[0-9]+$' "$log"; then
        exit "$result"
    fi
    sleep 30
done
