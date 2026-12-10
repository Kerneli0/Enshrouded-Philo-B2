#!/bin/bash
# Run on an isolated amd64 node, with prefetched Proton archives and the Q4 deny log.
set -euo pipefail

usage() {
    echo "Usage: bash tools/a2-validate.sh NEW_EVIDENCE_DIRECTORY [--candidate-only | --with-no-winbind]" >&2
    exit 2
}
[[ $# -ge 1 && $# -le 2 ]] || usage
build_groups=(candidate)
scan_groups=(candidate)
proton_versions=(11-16)
case "${2-}" in
    '')
        build_groups=(control candidate no-winbind)
        scan_groups+=(no-winbind)
        proton_versions=(11-9 11-16)
        ;;
    --candidate-only) ;;
    --with-no-winbind)
        build_groups+=(no-winbind)
        scan_groups+=(no-winbind)
        ;;
    *) usage ;;
esac
for tool in docker trivy python3 git; do
    command -v "$tool" >/dev/null || { echo "A2 requires $tool" >&2; exit 127; }
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "A2 requires Python 3.11 or later")'
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo "A2 requires Linux amd64" >&2; exit 2; }
case "$(docker info --format '{{.OSType}}/{{.Architecture}}')" in
    linux/x86_64|linux/amd64) ;;
    *) echo "A2 requires a Linux amd64 Docker daemon" >&2; exit 2 ;;
esac
: "${PHILO_PROTON_DIR:?Set PHILO_PROTON_DIR to the directory with the verified GE-Proton archives for this run}"
: "${A2_Q4_POLICY_LOG:?Set A2_Q4_POLICY_LOG to a readable Q4 deny log from the node}"
PHILO_PROTON_DIR=$(realpath -m -- "$PHILO_PROTON_DIR")
A2_Q4_POLICY_LOG=$(realpath -- "$A2_Q4_POLICY_LOG")
[[ -f $A2_Q4_POLICY_LOG && -r $A2_Q4_POLICY_LOG ]] || { echo "A2 needs a readable Q4 deny log" >&2; exit 2; }
export PHILO_PROTON_DIR PHILO_Q4_DIRECT_EGRESS=1
out=$1
[[ $out == /* ]] || out="$PWD/$out"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
[[ -z $(git status --porcelain --untracked-files=normal) ]] || { echo "Use the clean A2 Git checkout" >&2; exit 2; }
mkdir -- "$out"
evidence=$(cd -- "$out" && pwd -P)
phase=preflight
builder_created=false
cleanup() {
    result=$?
    trap - EXIT
    if $builder_created; then
        if docker image inspect "$probe_image" >/dev/null 2>&1; then
            docker image rm "$probe_image" > "$evidence/oci-probe-cleanup.log" 2>&1 || result=1
        fi
        if ! docker buildx rm "$builder" > "$evidence/builder-cleanup.log" 2>&1; then
            printf 'Builder cleanup failed for %s\n' "$builder" >&2
            result=1
        fi
    fi
    printf '%s\n' "$phase" > "$evidence/a2-last-phase.txt"
    (
        cd "$evidence"
        find . -path './.trivy-cache' -prune -o -type f ! -name SHA256SUMS -print0 |
            sort -z | xargs -0 -r sha256sum > SHA256SUMS
    ) || result=1
    if [[ $result -eq 0 ]]; then
        echo "PHILO_A2_EVIDENCE_READY $evidence"
    else
        printf 'PHILO_A2_EVIDENCE_INCOMPLETE phase=%s directory=%s\n' "$phase" "$evidence" >&2
    fi
    exit "$result"
}
trap cleanup EXIT
git rev-parse HEAD > "$evidence/source-commit.txt"
git rev-parse 'HEAD^{tree}' > "$evidence/source-tree.txt"
printf '%s\n' "${build_groups[@]}" > "$evidence/build-groups.txt"
docker version > "$evidence/docker-version.txt"
docker buildx version > "$evidence/buildx-version.txt"
trivy --config '' --version > "$evidence/trivy-version.txt"
grep -Fxq 'Version: 0.77.0' "$evidence/trivy-version.txt"
phase=proton-inputs
for proton in "${proton_versions[@]}"; do
    sh image/base/proton-archive.sh verify image/base/proton.lock.tsv "$proton" "$PHILO_PROTON_DIR" || exit $?
done | tee "$evidence/proton-inputs.log"
phase=regression
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests 2>&1 | tee "$evidence/regression.log"

# Resolve the comparison images before the expensive builds. On the Q4 VM with
# a host-wide GHCR deny, load these exact images before applying that policy.
phase=baseline-images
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
        if ! docker pull --platform linux/amd64 "$repository@sha256:$manifest" 2>&1 | tee "$evidence/baseline-$role-pull.log"; then
            echo "Load the pinned v1.0.2 $role comparison image into Docker before this A2 run." >&2
            exit 1
        fi
    fi
    docker image inspect --format '{{.Id}}' "sha256:$config" > "$evidence/baseline-$role.image-id"
done

export BUILDKIT_PROGRESS=plain
builder="philo-a2-$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
builder_options=()
if [[ -n ${A2_BUILDER_NETWORK:-} ]]; then
    builder_options+=(--driver-opt "network=$A2_BUILDER_NETWORK")
fi
phase=builder-create
probe_image="local/philo-a2-oci-probe:$builder"
docker buildx create --name "$builder" --driver docker-container "${builder_options[@]}"
builder_created=true
phase=builder-bootstrap
docker buildx inspect "$builder" --bootstrap > "$evidence/buildkit.txt"
docker buildx du --builder "$builder" > "$evidence/initial-cache.txt"
export BUILDX_BUILDER="$builder"
phase=oci-preflight
probe_context="$evidence/oci-probe-context"
mkdir -- "$probe_context"
printf 'FROM scratch\nCOPY probe /probe\n' > "$probe_context/Dockerfile"
printf '%s\n' "$builder" > "$probe_context/probe"
docker buildx build --platform linux/amd64 --load --provenance=false --sbom=false \
    --output "type=oci,dest=$evidence/oci-probe.tar" --tag "$probe_image" "$probe_context" \
    2>&1 | tee "$evidence/oci-preflight.log"
docker image inspect "$probe_image" | python3 -I -B tools/a2-oci-evidence.py \
    "$evidence/oci-probe.tar" "$evidence/oci-preflight" | tee -a "$evidence/oci-preflight.log"
phase=q4-network
bash tools/a2-q4-check.sh "$evidence" "$A2_Q4_POLICY_LOG" 2>&1 | tee "$evidence/q4-policy-check.log"

sdk_failed=0
for group in "${build_groups[@]}"; do
    phase="$group-build"
    args=()
    tag=$(cat image/VERSION)
    case "$group" in
        control) args+=(--proton=11-9); tag+=-proton11-9 ;;
        no-winbind) args+=(--no-winbind); tag+=-no-winbind ;;
    esac
    metadata="$evidence/$group-build-metadata"
    mkdir "$metadata"
    PHILO_BUILD_METADATA_DIR="$metadata" bash build-check.sh "${args[@]}" 2>&1 | tee "$evidence/$group-build.log"
    for role in runtime installer; do
        repository=local/philo-b2
        if [[ $role == installer ]]; then repository+=-installer; fi
        docker image inspect --format '{{.Id}}' "$repository:$tag" > "$evidence/$group-$role.image-id"
        docker image inspect --format '{{json .RootFS.Layers}}' "$repository:$tag" > "$evidence/$group-$role.diffids.json"
        python3 -I -B - "$metadata/$role.identity.json" "$evidence/$group-$role.image-id" <<'PY'
import json, pathlib, sys
identity, observed = (pathlib.Path(s) for s in sys.argv[1:])
if json.loads(identity.read_text())["image_id"] != observed.read_text().strip():
    raise SystemExit("Loaded image changed after OCI verification")
PY
        image_id=$(cat "$evidence/$group-$role.image-id")
        docker run --rm --read-only --network none --entrypoint /usr/bin/python3 -i "$image_id" -I -B - \
            < tools/a2-proton-inventory.py > "$evidence/$group-$role.proton.json"
    done
    phase="$group-steam-sdk"
    if ! bash tools/a2-sdk-check.sh "$(cat "$evidence/$group-runtime.image-id")" "$evidence/$group-sdk-attempts" \
        2>&1 | tee "$evidence/$group-steam-sdk.log"; then
        sdk_failed=1
    elif ! grep -q '^PHILO_A2_STEAM_SDK_PASS ' "$evidence/$group-steam-sdk.log"; then
        sdk_failed=1
    fi
done

phase=scan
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
    image_id=$(cat "$evidence/baseline-$role.image-id")
    "${scan[@]}" --image-src docker --format json --output "$evidence/baseline-$role.vuln.json" "$image_id"
    python3 -I -B tools/a2-security-diff.py --stamp "$evidence/baseline-$role.vuln.json"
    for group in "${scan_groups[@]}"; do
        image_id=$(cat "$evidence/$group-$role.image-id")
        "${scan[@]}" --image-src docker --format json --output "$evidence/$group-$role.vuln.json" "$image_id"
        python3 -I -B tools/a2-security-diff.py --stamp "$evidence/$group-$role.vuln.json"
        "${scan[@]}" --image-src docker --format cyclonedx --output "$evidence/$group-$role.cdx.json" "$image_id"
        python3 -I -B tools/a2-security-diff.py --check-sbom "$evidence/$group-$role.cdx.json" |
            tee -a "$evidence/sbom-identities.log"
    done
done
[[ $(sha256sum "$cache/db/trivy.db" | cut -d' ' -f1) == "$(cat "$evidence/trivy-db.sha256")" ]]
cmp "$cache/db/metadata.json" "$evidence/trivy-db-metadata.json"
python3 -I -B tools/a2-security-diff.py "$evidence" | tee "$evidence/security-summary.txt"
if [[ ${#scan_groups[@]} -gt 1 ]]; then
    python3 -I -B tools/a2-security-diff.py --no-winbind "$evidence" | tee "$evidence/security-summary-no-winbind.txt"
fi
if (( sdk_failed )); then
    phase=steam-sdk
    exit 1
fi
phase=collected
