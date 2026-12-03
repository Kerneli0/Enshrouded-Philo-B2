#!/usr/bin/env bash
# Test one loaded runtime image with an empty temporary home and Valve egress.
set -euo pipefail
[[ $# -eq 1 ]] || { echo "Usage: bash tools/a2-sdk-check.sh RUNTIME_IMAGE" >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
id=$(docker image inspect --format '{{.Id}}' "$1")
printf 'A2 SDK image=%s\n' "$id"
# Keep the image's tini entrypoint so orphan processes can be reaped during drain.
docker run --rm --read-only --tmpfs /home/container:rw,exec,nosuid,mode=1777,size=2g \
    --tmpfs /tmp:rw,exec,nosuid,mode=1777,size=256m -i "$id" \
    /usr/bin/python3 -I -B - < "$root/a2-steam-sdk.py"
