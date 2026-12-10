#!/usr/bin/env bash
# Isolated VM only. No Wings/Panel/GHCR writes. Keep image tar outside small evidence archive.
set -euo pipefail
umask 077
[[ $# == 2 && $EUID != 0 ]] || { echo 'Usage (non-root): bash tools/maintenance-vm-build.sh NEW_OUTPUT_DIR EXPECTED_GIT_TREE' >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] && ( . /etc/os-release; [[ "$ID" == debian && "$VERSION_ID" == 13 ]] ) || { echo 'Requires Debian 13 amd64' >&2; exit 2; }
for tool in docker python3 php trivy curl git sha256sum; do command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; exit 127; }; done
[[ $(git rev-parse 'HEAD^{tree}') == "$2" && -z $(git status --porcelain --untracked-files=normal) ]] || { echo 'SOURCE_TREE_OR_DIRTY_CHECKOUT' >&2; exit 2; }
case $(docker info --format '{{.OSType}}/{{.Architecture}}') in linux/amd64|linux/x86_64) ;; *) exit 2;; esac
version=$(cat image/VERSION)
[[ $version == v1.1.1-rc1 ]] || { echo 'UNEXPECTED_VERSION' >&2; exit 2; }
out=$(realpath -m -- "$1")
[[ $out != "$root" && $out != "$root/"* ]] || { echo 'Output must be outside checkout' >&2; exit 2; }
mkdir -- "$out"
evidence="$out/evidence"; mkdir "$evidence"
phase=preflight; builder_created=false; probe_created=false
finish() {
    status=$?; trap - EXIT
    set +e
    if $probe_created; then docker image rm "$probe" > "$evidence/probe-cleanup.log" 2>&1 || status=1; fi
    if $builder_created; then docker buildx rm "$builder" > "$evidence/builder-cleanup.log" 2>&1 || status=1; fi
    rm -f -- "$out/images.tar.partial"
    printf '%s\n' "$phase" > "$evidence/last-phase.txt"
    printf '%s\n' "$status" > "$evidence/exit-code.txt"
    (cd "$evidence" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 -r sha256sum > SHA256SUMS) || status=1
    tar -czf "$out/maintenance-evidence.tar.gz" -C "$out" evidence || status=1
    if [[ $status == 0 ]]; then echo "PHILO_MAINT_EVIDENCE_READY $out"; else echo "PHILO_MAINT_EVIDENCE_INCOMPLETE phase=$phase path=$out" >&2; fi
    exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
{ date -u; uname -a; cat /etc/os-release; id; python3 --version; php --version; docker version; docker buildx version; df -hP -- "$out"; docker system df; } > "$evidence/environment.txt"
git rev-parse HEAD > "$evidence/source-commit.txt"
git rev-parse 'HEAD^{tree}' > "$evidence/source-tree.txt"
phase=regression
python3 -B tools/generate-candidate-egg.py --check | tee "$evidence/egg-check.log"
PYTHONPATH=image:tests python3 -B -m unittest discover -s tests -v 2>&1 | tee "$evidence/regression.log"
if grep -q '^OK (skipped=' "$evidence/regression.log"; then echo 'UNEXPECTED_SKIPPED_TEST' >&2; exit 1; fi
phase=security-inputs
bash tools/verify-openssl-inputs.sh "$out/openssl-inputs" 2>&1 | tee "$evidence/openssl-inputs.log"
cp -a -- "$out/openssl-inputs/review" "$evidence/openssl-review"
# Corresponding source is retained outside the small evidence tar.
phase=proton-input
export PHILO_PROTON_DIR="$out/proton-inputs"
sh image/base/proton-archive.sh fetch image/base/proton.lock.tsv 11-16 "$PHILO_PROTON_DIR" | tee "$evidence/proton-input.log"
phase=builder
builder="philo-maint-$(python3 -c 'import secrets;print(secrets.token_hex(8))')"
probe="local/philo-maint-probe:$builder"
docker buildx create --name "$builder" --driver docker-container
builder_created=true
export BUILDX_BUILDER="$builder" BUILDKIT_PROGRESS=plain
docker buildx inspect "$builder" --bootstrap > "$evidence/buildkit.txt"
docker buildx du --builder "$builder" > "$evidence/initial-cache.txt"
mkdir "$out/probe-context"; printf 'FROM scratch\nCOPY probe /probe\n' > "$out/probe-context/Dockerfile"; printf '%s\n' "$builder" > "$out/probe-context/probe"
phase=oci-probe
docker buildx build --platform linux/amd64 --load --provenance=false --sbom=false --output "type=oci,dest=$out/probe.tar" --tag "$probe" "$out/probe-context" 2>&1 | tee "$evidence/oci-probe.log"
probe_created=true
docker image inspect "$probe" | python3 -I -B tools/a2-oci-evidence.py "$out/probe.tar" "$evidence/oci-probe" | tee -a "$evidence/oci-probe.log"
phase=dual-build
mkdir "$evidence/build-metadata"
PHILO_BUILD_METADATA_DIR="$evidence/build-metadata" bash build-check.sh 2>&1 | tee "$evidence/build.log"
grep -Fxq PHILO_BUILD_PASS "$evidence/build.log"
runtime="local/philo-b2:$version"; installer="local/philo-b2-installer:$version"
for role in runtime installer; do
    tag=$runtime; [[ $role == runtime ]] || tag=$installer
    docker image inspect "$tag" > "$evidence/$role.inspect.json"
    docker image inspect --format '{{.Id}}' "$tag" > "$evidence/candidate-$role.image-id"
    docker image inspect --format '{{json .RootFS.Layers}}' "$tag" > "$evidence/candidate-$role.diffids.json"
    python3 -I -B - "$evidence" "$role" <<'PY'
import sys,json
from pathlib import Path
p=Path(sys.argv[1]); role=sys.argv[2]
identity=json.loads((p/'build-metadata'/f'{role}.identity.json').read_text())
assert identity['image_id']==(p/f'candidate-{role}.image-id').read_text().strip(), 'OCI_IMAGE_CHANGED'
PY
    docker run --rm --read-only --network none --entrypoint /usr/bin/python3 -i "$(cat "$evidence/candidate-$role.image-id")" -I -B - < tools/a2-proton-inventory.py > "$evidence/$role.proton.json"
done
# Export immediately after identity and smoke pass, even if subsequent network/scan fails.
phase=image-export
docker image save --output "$out/images.tar.partial" "$runtime" "$installer"
python3 -I -B tools/verify-image-tar.py "$out/images.tar.partial" "$evidence" "$version" > "$evidence/IMAGE-IDS.tsv"
mv -T -- "$out/images.tar.partial" "$out/images.tar"
(cd "$out" && sha256sum images.tar > IMAGE-TAR-SHA256SUMS && sha256sum -c --strict IMAGE-TAR-SHA256SUMS)
cp "$out/IMAGE-TAR-SHA256SUMS" "$evidence/"
cp "$evidence/IMAGE-IDS.tsv" "$out/"
echo "PHILO_MAINT_IMAGES_EXPORTED $out/images.tar"
phase=steam-sdk
bash tools/a2-sdk-check.sh "$(cat "$evidence/candidate-runtime.image-id")" "$evidence/sdk-attempts" 2>&1 | tee "$evidence/steam-sdk.log"
phase=baseline-pull
for role in runtime installer; do
    if [[ $role == runtime ]]; then
        repository=ghcr.io/kerneli0/enshrouded-philo-b2; manifest=d59e79ed2e2a4339ec484eb987b9063d32f1827e1782c4a994f1af5045cc0e37
    else
        repository=ghcr.io/kerneli0/enshrouded-philo-b2-installer; manifest=24e7382ee65c80b4b9b4b0253fa32a3b9cf716c1f4b65a28fd82bd6437a75dd7
    fi
    ref="$repository@sha256:$manifest"
    docker pull --platform linux/amd64 "$ref" 2>&1 | tee "$evidence/baseline-$role-pull.log"
    docker image inspect "$ref" > "$evidence/baseline-$role.inspect.json"
    docker image inspect --format '{{.Id}}' "$ref" > "$evidence/baseline-$role.image-id"
done
phase=scan
cache="$out/trivy-cache"
trivy --config '' --version > "$evidence/trivy-version.txt"
trivy --config '' --cache-dir "$cache" image --disable-telemetry --download-db-only --no-progress 2>&1 | tee "$evidence/trivy-db-download.log"
cp "$cache/db/metadata.json" "$evidence/trivy-db-metadata.json"
sha256sum "$cache/db/trivy.db" | cut -d' ' -f1 > "$evidence/trivy-db.sha256"
python3 -I -B tools/a2-trivy-db.py "$evidence/trivy-db-metadata.json" > "$evidence/trivy-db-freshness.json"
touch "$evidence/.empty-trivyignore"
scan=(trivy --config '' --cache-dir "$cache" image --disable-telemetry --platform linux/amd64 --scanners vuln --skip-db-update --skip-java-db-update --offline-scan --list-all-pkgs --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --ignore-unfixed=false --ignorefile "$evidence/.empty-trivyignore" --no-progress --image-src docker)
printf '%s\n' "${scan[@]}" --format json > "$evidence/trivy-scan-profile.txt"
for role in runtime installer; do
    for group in baseline candidate; do
        id=$(cat "$evidence/$group-$role.image-id")
        "${scan[@]}" --format json --output "$evidence/$group-$role.vuln.json" "$id"
        python3 -I -B tools/a2-security-diff.py --stamp "$evidence/$group-$role.vuln.json"
    done
    "${scan[@]}" --format cyclonedx --output "$evidence/candidate-$role.cdx.json" "$(cat "$evidence/candidate-$role.image-id")"
    python3 -I -B tools/a2-security-diff.py --check-sbom "$evidence/candidate-$role.cdx.json" | tee -a "$evidence/sbom-identities.log"
done
[[ $(sha256sum "$cache/db/trivy.db" | cut -d' ' -f1) == "$(cat "$evidence/trivy-db.sha256")" ]]
cmp "$cache/db/metadata.json" "$evidence/trivy-db-metadata.json"
python3 -I -B tools/a2-security-diff.py "$evidence" | tee "$evidence/security-summary.txt"
phase=collected
# Evidence collection does not itself authorize a vulnerability exception or release.
