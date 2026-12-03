#!/bin/bash
# Run on an isolated amd64 build node after applying the Q4 egress policy.
set -euo pipefail

[[ $# -eq 1 ]] || { echo "Usage: bash tools/a2-validate.sh NEW_EVIDENCE_DIRECTORY" >&2; exit 2; }
for tool in docker trivy python3 git; do
    command -v "$tool" >/dev/null || { echo "A2 requires $tool" >&2; exit 127; }
done
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo "A2 requires Linux amd64" >&2; exit 2; }
case "$(docker info --format '{{.OSType}}/{{.Architecture}}')" in
    linux/x86_64|linux/amd64) ;;
    *) echo "A2 requires a Linux amd64 Docker daemon" >&2; exit 2 ;;
esac
out=$1
[[ $out == /* ]] || out="$PWD/$out"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
[[ -z $(git status --porcelain --untracked-files=normal) ]] || { echo "Use the clean A2 Git checkout" >&2; exit 2; }
mkdir -- "$out"
evidence=$(cd -- "$out" && pwd -P)
git rev-parse HEAD > "$evidence/source-commit.txt"
docker version > "$evidence/docker-version.txt"
docker buildx version > "$evidence/buildx-version.txt"
trivy --config '' --version > "$evidence/trivy-version.txt"
grep -Fxq 'Version: 0.77.0' "$evidence/trivy-version.txt"
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests 2>&1 | tee "$evidence/regression.log"

export BUILDKIT_PROGRESS=plain
builder="philo-a2-$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
builder_options=()
if [[ -n ${A2_BUILDER_NETWORK:-} ]]; then
    builder_options+=(--driver-opt "network=$A2_BUILDER_NETWORK")
fi
docker buildx create --name "$builder" --driver docker-container "${builder_options[@]}"
trap 'docker buildx rm "$builder" >/dev/null' EXIT
docker buildx inspect "$builder" --bootstrap > "$evidence/buildkit.txt"
docker buildx du --builder "$builder" > "$evidence/initial-cache.txt"
export BUILDX_BUILDER="$builder"
docker buildx build --platform linux/amd64 --target a2-network-check --output type=cacheonly image \
    2>&1 | tee "$evidence/q4-build-network.log"
grep -Fq 'PHILO_A2_UPSTREAM_PROBES_PASS' "$evidence/q4-build-network.log"

for group in control candidate; do
    args=()
    tag=v1.1.0-rc1
    if [[ $group == control ]]; then
        args+=(--proton=11-9)
        tag+=-proton11-9
    fi
    metadata="$evidence/$group-build-metadata"
    mkdir "$metadata"
    PHILO_BUILD_METADATA_DIR="$metadata" bash build-check.sh "${args[@]}" 2>&1 | tee "$evidence/$group-build.log"
    docker run --rm --read-only --tmpfs /home/container:rw,exec,nosuid,mode=1777,size=2g \
        --tmpfs /tmp:rw,exec,nosuid,mode=1777,size=256m --entrypoint /usr/bin/python3 -i \
        "local/philo-b2:$tag" -I -B - < tools/a2-steam-sdk.py 2>&1 | tee "$evidence/$group-steam-sdk.log"
    for role in runtime installer; do
        repository=local/philo-b2
        if [[ $role == installer ]]; then repository+=-installer; fi
        docker image inspect --format '{{.Id}}' "$repository:$tag" > "$evidence/$group-$role.image-id"
        docker image inspect --format '{{json .RootFS.Layers}}' "$repository:$tag" > "$evidence/$group-$role.diffids.json"
        python3 -I -B - "$metadata/$role.build.json" "$evidence/$group-$role.image-id" <<'PY'
import json, pathlib, re, sys
metadata, identity = (pathlib.Path(s) for s in sys.argv[1:])
data = json.loads(metadata.read_text())
if not re.fullmatch(r"sha256:[0-9a-f]{64}", data.get("containerimage.digest", "")):
    raise SystemExit("Missing Buildx manifest digest")
if data.get("containerimage.config.digest") != identity.read_text().strip():
    raise SystemExit("Buildx config digest differs from the loaded image")
PY
    done
done

cache="$evidence/.trivy-cache"
if [[ -n ${TRIVY_CACHE_DIR:-} ]]; then
    source_db="$TRIVY_CACHE_DIR/db"
    python3 -I -B tools/a2-trivy-db.py "$source_db/metadata.json" >/dev/null
    mkdir -p "$cache/db"
    cp "$source_db/metadata.json" "$cache/db/metadata.json"
    cp --reflink=auto "$source_db/trivy.db" "$cache/db/trivy.db"
    cmp "$source_db/metadata.json" "$cache/db/metadata.json"
    cmp "$source_db/trivy.db" "$cache/db/trivy.db"
else
    trivy --config '' --cache-dir "$cache" image --disable-telemetry --download-db-only --no-progress
fi
test -s "$cache/db/trivy.db"
cp "$cache/db/metadata.json" "$evidence/trivy-db-metadata.json"
sha256sum "$cache/db/trivy.db" | cut -d' ' -f1 > "$evidence/trivy-db.sha256"
python3 -I -B tools/a2-trivy-db.py "$evidence/trivy-db-metadata.json" > "$evidence/trivy-db-freshness.json"
touch "$evidence/.empty-trivyignore"
scan=(trivy --config '' --cache-dir "$cache" image --disable-telemetry --platform linux/amd64 --scanners vuln
      --skip-db-update --skip-java-db-update --offline-scan --list-all-pkgs
      --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --ignore-unfixed=false
      --ignorefile "$evidence/.empty-trivyignore" --no-progress)
printf '%s\n' "${scan[@]}" --image-src docker --format json > "$evidence/trivy-scan-profile.txt"

for role in runtime installer; do
    case "$role" in
        runtime)
            repository=ghcr.io/kerneli0/enshrouded-philo-b2
            manifest=86fecb78c3371201c01d52c745ae9ab75ff3f44c1d48e22f3e76fefd5306c253
            config=8e1cfe68f7f717407795612be22b71dfe668bac05882e163b4932f63503d3fbf
            ;;
        installer)
            repository=ghcr.io/kerneli0/enshrouded-philo-b2-installer
            manifest=2540a0b5400b43c10a2c92011da93ba2b3fb3c29cf98332c387ac210aa7524f7
            config=9a20b93fb4a2e839f9a7504e62b773a6a84fbfd7d7d9b01805feb4da83405caf
            ;;
    esac
    if ! docker image inspect "sha256:$config" >/dev/null 2>&1; then
        docker pull --platform linux/amd64 "$repository@sha256:$manifest"
    fi
    printf 'sha256:%s\n' "$config" > "$evidence/baseline-$role.image-id"
    "${scan[@]}" --image-src docker --format json --output "$evidence/baseline-$role.vuln.json" "sha256:$config"
    python3 -I -B tools/a2-security-diff.py --stamp "$evidence/baseline-$role.vuln.json"
    image_id=$(cat "$evidence/candidate-$role.image-id")
    "${scan[@]}" --image-src docker --format json --output "$evidence/candidate-$role.vuln.json" "$image_id"
    python3 -I -B tools/a2-security-diff.py --stamp "$evidence/candidate-$role.vuln.json"
    "${scan[@]}" --image-src docker --format cyclonedx --output "$evidence/candidate-$role.cdx.json" "$image_id"
    docker run --rm --read-only --network none --entrypoint /usr/bin/python3 -i "$image_id" -I -B - \
        < tools/a2-proton-inventory.py > "$evidence/candidate-$role.proton.json"
done
[[ $(sha256sum "$cache/db/trivy.db" | cut -d' ' -f1) == "$(cat "$evidence/trivy-db.sha256")" ]]
cmp "$cache/db/metadata.json" "$evidence/trivy-db-metadata.json"
python3 -I -B tools/a2-security-diff.py "$evidence" | tee "$evidence/security-summary.txt"
(
    cd "$evidence"
    find . -path './.trivy-cache' -prune -o -type f ! -name SHA256SUMS -print0 |
        sort -z | xargs -0 -r sha256sum > SHA256SUMS
)
echo "PHILO_A2_EVIDENCE_READY $evidence"
