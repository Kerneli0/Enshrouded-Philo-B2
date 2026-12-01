#!/bin/bash
# Build the two Philo-B2 versioned OCI targets using the current Docker context.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
dry_run=false
case "${1:-}" in
  '') ;;
  --dry-run) dry_run=true; shift ;;
  *) echo "Usage: $0 [--dry-run]" >&2; exit 2 ;;
esac
[[ $# -eq 0 ]] || exit 2
version=v1.0.2
# Identify source inputs, not the prior private release or optional verified package cache.
source_sha=$(python3 -I -B - "$root/image" <<'PY'
from pathlib import Path
import hashlib
import sys
root=Path(sys.argv[1])
h=hashlib.sha256()
for p in sorted(root.rglob("*")):
    rel=p.relative_to(root)
    if rel.parts[:2] == ("security","debs") or "__pycache__" in rel.parts or ".pytest_cache" in rel.parts or p.suffix in {".pyc",".pyo"}:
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
build() {
    local target="$1" tag="$2"
    local command=(docker build --platform linux/amd64 --provenance=false --sbom=false --target "$target"
        --build-arg "B2_SOURCE_SHA=$source_sha" --build-arg "B2_VERSION=$version"
        --tag "$tag" "$root/image")
    if $dry_run; then
        printf '%q ' "${command[@]}"; printf '\n'
    else
        DOCKER_BUILDKIT=1 "${command[@]}"
    fi
}
build runtime "ghcr.io/kerneli0/enshrouded-philo-b2:$version"
build installer "ghcr.io/kerneli0/enshrouded-philo-b2-installer:$version"
