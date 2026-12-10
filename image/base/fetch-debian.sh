#!/bin/sh
# Fetch only the packages selected from authenticated Debian indexes.
set -eu

lock=$1
destination=$2
ca_bundle=$3
mkdir -p "$destination"
tab=$(printf '\t')
fetch() {
    /usr/lib/apt/apt-helper -o "Acquire::https::CaInfo=$ca_bundle" \
        -o Acquire::https::Timeout=60 -o Acquire::Retries=2 \
        download-file "$@"
}

set --
while IFS="$tab" read -r package arch version source source_version digest size url; do
    [ "$package" != package ] || continue
    [ "$url" != - ] || continue
    case "$url" in
        https://deb.debian.org/debian/pool/*|https://deb.debian.org/debian-security/pool/*) ;;
        *) printf 'Invalid Debian URL for %s\n' "$package" >&2; exit 1 ;;
    esac
    set -- "$@" "$url" "$destination/$package.deb" "SHA256:$digest"
done < "$lock"
test "$#" -gt 0
if ! fetch "$@"; then
    printf 'Checking downloaded packages and retrying missing files from Debian Snapshot.\n' >&2
fi

while IFS="$tab" read -r package arch version source source_version digest size url; do
    [ "$package" != package ] || continue
    [ "$url" != - ] || continue
    case "$url" in
        https://deb.debian.org/debian/pool/*) archive=debian ;;
        https://deb.debian.org/debian-security/pool/*) archive=debian-security ;;
        *) printf 'Invalid Debian URL for %s\n' "$package" >&2; exit 1 ;;
    esac
    path="$destination/$package.deb"
    if ! [ -f "$path" ] || ! printf '%s  %s\n' "$digest" "$path" | sha256sum -c --status --strict -; then
        rm -f "$path"
        snapshot=20261202T120000Z
        # A4 OpenSSL update postdates the original frozen snapshot. The live
        # signed-index URL remains primary; snapshot fallback is hash-bound.
        case "$source:$source_version" in
            openssl:3.5.10-1~deb13u1) snapshot=20261209T120000Z ;;
        esac
        fetch "https://snapshot.debian.org/archive/$archive/$snapshot/${url#https://deb.debian.org/$archive/}" "$path" "SHA256:$digest"
    fi
    test "$(stat -c %s "$path")" = "$size"
    printf '%s  %s\n' "$digest" "$path" | sha256sum -c --strict -
done < "$lock"
