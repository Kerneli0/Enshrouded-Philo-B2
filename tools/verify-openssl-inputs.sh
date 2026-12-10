#!/usr/bin/env bash
# Verify the A4 OpenSSL lock against authenticated Debian security metadata.
set -euo pipefail
umask 077
[[ $# == 1 && $EUID != 0 ]] || { echo 'Usage (non-root): bash tools/verify-openssl-inputs.sh NEW_DIRECTORY' >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
[[ $(dpkg --print-architecture) == amd64 ]] && ( . /etc/os-release; [[ "$ID" == debian && "$VERSION_ID" == 13 ]] ) || { echo 'Requires Debian 13 amd64' >&2; exit 2; }
out=$(realpath -m -- "$1")
mkdir -- "$out"
printf '取证目录 %s\n' "$out"
review="$out/review"
mkdir -p -- "$out/apt/lists/partial" "$out/apt/cache/archives/partial" "$out/debs" "$out/corresponding-source" "$review"
keyring=/usr/share/keyrings/debian-archive-keyring.gpg
test -r "$keyring"
repo=https://deb.debian.org/debian-security
printf 'deb [arch=amd64 signed-by=%s] %s trixie-security main\ndeb-src [signed-by=%s] %s trixie-security main\n' \
    "$keyring" "$repo" "$keyring" "$repo" > "$out/apt/sources.list"
apt_options=(
    -o "Dir::Etc::sourcelist=$out/apt/sources.list"
    -o Dir::Etc::sourceparts=-
    -o "Dir::State::lists=$out/apt/lists/"
    -o Dir::State::status=/dev/null
    -o "Dir::Cache::archives=$out/apt/cache/archives/"
    -o Dir::Cache::pkgcache=
    -o Dir::Cache::srcpkgcache=
    -o APT::Architecture=amd64
    -o APT::Update::Error-Mode=any
    -o Acquire::Retries=1
    -o Acquire::https::Timeout=30
    -o Acquire::AllowInsecureRepositories=false
    -o Acquire::AllowDowngradeToInsecureRepositories=false
    -o Acquire::Check-Valid-Until=true
    -o APT::Get::AllowUnauthenticated=false
)
apt-get "${apt_options[@]}" update 2>&1 | tee "$review/security-index.log"
cp -- "$out/apt/lists/deb.debian.org_debian-security_dists_trixie-security_InRelease" \
    "$review/trixie-security.InRelease"

version='3.5.10-1~deb13u1'
packages=(openssl libssl3t64 openssl-provider-legacy)
declarations=()
for package in "${packages[@]}"; do
    declaration="$package:amd64=$version"
    declarations+=("$declaration")
    apt-cache "${apt_options[@]}" show "$declaration" > "$review/$package.apt.txt"
done
(
    cd -- "$out/debs"
    apt-get "${apt_options[@]}" download "${declarations[@]}"
) 2>&1 | tee "$review/security-binaries.log"

python3 -I -B - "$root/image/base/debian.lock.tsv" "$out" "${packages[@]}" <<'PY' | tee "$review/openssl-verification.log"
import csv
import hashlib
import subprocess
import sys
from pathlib import Path

lockfile, directory, *packages = sys.argv[1:]
root = Path(directory)
with open(lockfile) as stream:
    lock = {row["package"]: row for row in csv.DictReader(stream, delimiter="\t")
            if row["package"] in packages and row["arch"] == "amd64"}

def parse_fields(text):
    return dict(line.split(": ", 1) for line in text.splitlines()
                if line and not line[0].isspace() and ": " in line)

files = {}
for path in (root / "debs").glob("*.deb"):
    fields = parse_fields(subprocess.check_output(
        ["dpkg-deb", "-f", str(path), "Package", "Architecture", "Version"], text=True
    ))
    package = fields.get("Package")
    if package not in lock or package in files:
        raise SystemExit(f"包文件异常 {path.name}")
    files[package] = path, fields
if set(packages) != set(files):
    raise SystemExit("下载包清单不完整")
for package in packages:
    row = lock[package]
    path, fields = files[package]
    expected = {"Package": package, "Architecture": "amd64", "Version": row["version"]}
    records = (root / "review" / f"{package}.apt.txt").read_text().strip().split("\n\n")
    matches = [record for record in map(parse_fields, records)
               if all(record.get(key) == value for key, value in expected.items())]
    if fields != expected or len(matches) != 1:
        raise SystemExit(f"包或签名索引记录异常 {package}")
    index = matches[0]
    filename = index.get("Filename", "")
    if (not filename.startswith("pool/updates/main/o/openssl/")
            or row["url"] != "https://deb.debian.org/debian-security/" + filename
            or index.get("Source", package) not in {"openssl", f"openssl ({row['version']})"}
            or row["source"] != "openssl" or row["source_version"] != row["version"]
            or (index.get("Size"), index.get("SHA256")) != (row["size"], row["sha256"])):
        raise SystemExit(f"签名索引与锁表不匹配 {package}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if path.stat().st_size != int(row["size"]) or digest != row["sha256"]:
        raise SystemExit(f"下载包未通过校验 {package}")
    print(package, row["version"], row["size"], digest)
print("PHILO_MAINT_OPENSSL_INPUTS_OK")
PY

(
    cd -- "$out/corresponding-source"
    apt-get "${apt_options[@]}" source --download-only "openssl=$version"
    shopt -s nullglob
    dsc=(*.dsc)
    archives=(*.tar.*)
    (( ${#dsc[@]} == 1 && ${#archives[@]} >= 1 ))
    sha256sum -- "${dsc[@]}" "${archives[@]}" > "$review/OPENSSL-SOURCE-SHA256SUMS"
) 2>&1 | tee "$review/security-source.log"
printf 'PHILO_MAINT_OPENSSL_EVIDENCE_READY %s\n' "$out"
