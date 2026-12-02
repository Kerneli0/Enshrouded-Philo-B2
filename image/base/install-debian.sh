#!/bin/sh
# This entry runs in a disposable build stage with the network disabled.
set -eu
export LC_ALL=C DEBIAN_FRONTEND=noninteractive

lock=$1
packages=$2
tab=$(printf '\t')
set --
while IFS="$tab" read -r package arch version source source_version digest size url; do
    [ "$package" != package ] || continue
    [ "$url" != - ] || continue
    path="$packages/$package.deb"
    test "$(stat -c %s "$path")" = "$size"
    printf '%s  %s\n' "$digest" "$path" | sha256sum -c --strict -
    test "$(dpkg-deb -f "$path" Package)" = "$package"
    test "$(dpkg-deb -f "$path" Architecture)" = "$arch"
    test "$(dpkg-deb -f "$path" Version)" = "$version"
    set -- "$@" "$path"
done < "$lock"
test "$#" -gt 0

# Suppress daemon startup during package configuration. Restore the base policy.
policy=/usr/sbin/policy-rc.d
scratch=$(mktemp -d)
mkdir "$scratch/sources" "$scratch/lists"
touch "$scratch/sources.list"
restore_policy() {
    if [ -e "$scratch/policy" ] || [ -L "$scratch/policy" ]; then
        mv -f "$scratch/policy" "$policy"
    else
        rm -f "$policy"
    fi
    rm -rf "$scratch"
}
if [ -e "$policy" ] || [ -L "$policy" ]; then
    mv "$policy" "$scratch/policy"
fi
trap restore_policy EXIT
printf '#!/bin/sh\nexit 101\n' > "$policy"
chmod 0755 "$policy"

apt_offline() {
    apt-get -o Dir::Etc::sourcelist="$scratch/sources.list" \
        -o Dir::Etc::sourceparts="$scratch/sources" -o Dir::State::lists="$scratch/lists" \
        -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache= -o Dpkg::Use-Pty=false "$@"
}
apt_offline -y --no-remove --no-install-recommends install "$@"
test -z "$(dpkg --audit)"
apt_offline check

awk -F '\t' 'NR>1 {print $1 "\t" $2 "\t" $3}' "$lock" | sort > "$scratch/expected"
dpkg-query -W -f='${db:Status-Status}\t${Package}\t${Architecture}\t${Version}\n' > "$scratch/status"
awk -F '\t' '$1=="installed" {print $2 "\t" $3 "\t" $4}' "$scratch/status" | sort > "$scratch/actual"
diff -u "$scratch/expected" "$scratch/actual"
printf 'PHILO_DEBIAN_LOCK_PASS packages=%s\n' "$(wc -l < "$scratch/actual")"
