#!/bin/sh
# Run in the same packages RUN as apt and user creation, never in a later layer.
set -eu
root=${1:?root directory required}
test -d "$root/etc"
test -d "$root/var/lib/dbus"
# Preserve the regular mount target for Wings; never bake a generated ID.
rm -f -- "$root/etc/machine-id" "$root/var/lib/dbus/machine-id"
install -m 0444 /dev/null "$root/etc/machine-id"
ln -s /tmp/philo-b2-identity/machine-id "$root/var/lib/dbus/machine-id"
# Preserve active debconf/dpkg databases, package inventory and licensing.
rm -f -- "$root/var/log/apt/eipp.log.xz" "$root/var/log/apt/history.log" \
    "$root/var/log/apt/term.log" "$root/var/log/dpkg.log" \
    "$root/var/cache/debconf/templates.dat-old" "$root/var/cache/debconf/config.dat-old"
# These are residue checks, not recursive deletion of system directories.
for dir in "$root/var/cache/apt/archives" "$root/var/lib/apt/lists"; do
    if [ -d "$dir" ]; then
        residue=$(find "$dir" -mindepth 1 ! -type d ! \( -type f -name lock \) -print -quit)
        test -z "$residue" || { echo "PHILO_PACKAGE_CACHE_RESIDUE" >&2; exit 1; }
    fi
done
for dir in "$root/tmp" "$root/var/tmp"; do
    if [ -d "$dir" ]; then
        residue=$(find "$dir" -mindepth 1 ! -type d -print -quit)
        test -z "$residue" || { echo "PHILO_PACKAGE_TEMP_RESIDUE" >&2; exit 1; }
    fi
done
printf 'PHILO_PACKAGE_PURITY_PASS\n'
