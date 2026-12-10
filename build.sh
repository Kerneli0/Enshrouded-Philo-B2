#!/bin/bash
# Build both local Philo-B2 release candidate images.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
dry_run=false
proton=11-16
debian_lock=debian.lock.tsv
while (( $# )); do
    case "$1" in
        --dry-run) dry_run=true ;;
        --proton=11-9) proton=11-9 ;;
        --no-winbind) debian_lock=debian-no-winbind.lock.tsv ;;
        *) echo "Usage: $0 [--dry-run] [--proton=11-9] [--no-winbind]" >&2; exit 2 ;;
    esac
    shift
done
version=$(cat "$root/image/VERSION")
[[ $version =~ ^v[0-9]+\.[0-9]+\.[0-9]+-rc[0-9]+$ ]] || { echo "Invalid candidate version" >&2; exit 2; }
if [[ $proton == 11-9 ]]; then
    version+=-proton11-9
fi
if [[ $debian_lock == debian-no-winbind.lock.tsv ]]; then
    version+=-no-winbind
fi
if [[ -n ${PHILO_PROTON_DIR:-} ]]; then
    proton_directory=$(cd -- "$PHILO_PROTON_DIR" && pwd -P)
elif [[ ${PHILO_Q4_DIRECT_EGRESS:-} == 1 ]]; then
    echo "A2 requires PHILO_PROTON_DIR with the prepared locked archives." >&2
    exit 2
elif $dry_run; then
    proton_directory=/tmp/philo-proton-preview
else
    proton_directory=$(mktemp -d)
    trap 'rm -rf -- "$proton_directory"' EXIT
    sh "$root/image/base/proton-archive.sh" fetch "$root/image/base/proton.lock.tsv" "$proton" "$proton_directory"
fi
# Identify the source and locked build inputs.
source_sha=$(python3 -I -B - "$root/image" <<'PY'
from pathlib import Path
import hashlib
import sys
root=Path(sys.argv[1])
h=hashlib.sha256()
for p in sorted(root.rglob("*")):
    rel=p.relative_to(root)
    if "__pycache__" in rel.parts or ".pytest_cache" in rel.parts or p.suffix in {".pyc",".pyo"}:
        continue
    if p.is_symlink():
        raise SystemExit("Unexpected symlink in image source: "+str(rel))
    if not p.is_file():
        continue
    name=rel.as_posix().encode()
    content=p.read_bytes()
    h.update(len(name).to_bytes(8,"big")+name+len(content).to_bytes(8,"big")+content)
print(h.hexdigest())
PY
)
build() (
    local target="$1" tag="$2"
    local command=(docker buildx build --load --platform linux/amd64 --provenance=false --sbom=false --target "$target"
        --build-arg "B2_SOURCE_SHA=$source_sha" --build-arg "B2_VERSION=$version"
        --build-arg "B2_PROTON_VERSION=$proton" --build-arg "B2_DEBIAN_LOCK=$debian_lock"
        --build-context "proton_material=$proton_directory"
        --tag "$tag")
    if [[ ${PHILO_Q4_DIRECT_EGRESS:-} == 1 ]]; then
        command+=(--build-arg HTTP_PROXY= --build-arg http_proxy= --build-arg HTTPS_PROXY= --build-arg https_proxy=
            --build-arg ALL_PROXY= --build-arg all_proxy=)
    fi
    if [[ -n ${PHILO_BUILD_METADATA_DIR:-} ]]; then
        local scratch
        if $dry_run; then
            scratch=/tmp/philo-a2-preview
        else
            scratch=$(mktemp -d)
            trap 'rm -rf -- "$scratch"' EXIT
        fi
        command+=(--metadata-file "$PHILO_BUILD_METADATA_DIR/$target.build.json"
            --output "type=oci,dest=$scratch/image.tar")
    fi
    command+=("$root/image")
    if $dry_run; then
        printf '%q ' "${command[@]}"; printf '\n'
    else
        DOCKER_BUILDKIT=1 "${command[@]}"
        if [[ -n ${PHILO_BUILD_METADATA_DIR:-} ]]; then
            docker image inspect "$tag" | python3 -I -B "$root/tools/a2-oci-evidence.py" \
                "$scratch/image.tar" "$PHILO_BUILD_METADATA_DIR/$target"
        fi
    fi
)
build runtime "local/philo-b2:$version"
build installer "local/philo-b2-installer:$version"
