#!/bin/sh
# Fetch on the build client or verify inside a network-disabled build stage.
set -eu
test "$#" -eq 4 || { echo "Usage: sh proton-archive.sh fetch|verify LOCK VERSION DIRECTORY" >&2; exit 2; }
mode=$1
lock=$2
version=$3
directory=$4
case "$mode" in fetch|verify) ;; *) exit 2 ;; esac
case "$version" in ''|*[!0-9-]*) echo "Invalid Proton version" >&2; exit 2 ;; esac
checksum=$(awk -F '\t' -v version="$version" '$1==version {print $3}' "$lock")
if [ "${#checksum}" -ne 128 ]; then
    echo "Missing or ambiguous Proton lock for $version" >&2
    exit 1
fi
case "$checksum" in *[!0-9a-f]*) echo "Invalid Proton SHA-512" >&2; exit 1 ;; esac

release="GE-Proton$version"
archive="$release-x86_64.tar.gz"
path="$directory/$archive"
verify() {
    if ! [ -f "$1" ] || [ -L "$1" ]; then
        printf 'Expected a regular Proton archive at %s\n' "$1" >&2
        return 1
    fi
    actual=$(sha512sum < "$1") || return 1
    test "${actual%% *}" = "$checksum"
}

if ! [ -e "$path" ] && ! [ -L "$path" ]; then
    if [ "$mode" = verify ]; then
        printf 'Missing %s. Prepare the locked archives before enabling the Q4 GitHub block, or use an existing PHILO_PROTON_DIR.\n' "$path" >&2
        exit 1
    fi
    mkdir -p -- "$directory"
    temporary=$(mktemp -- "$directory/.$archive.XXXXXXXX")
    trap 'rm -f -- "$temporary"' EXIT
    trap 'exit 1' HUP INT TERM
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 20 \
        "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/$release/$archive" -o "$temporary" || {
        result=$?
        printf 'Download failed for %s. Prepare the locked archives before enabling the Q4 GitHub block.\n' "$archive" >&2
        exit "$result"
    }
    if ! verify "$temporary"; then
        printf 'Proton SHA-512 mismatch for %s\n' "$archive" >&2
        exit 1
    fi
    mv -T -- "$temporary" "$path"
elif ! verify "$path"; then
    printf 'Proton verification failed for %s\n' "$archive" >&2
    exit 1
fi
printf 'PHILO_PROTON_ARCHIVE_PASS %s sha512=%s\n' "$archive" "$checksum"
