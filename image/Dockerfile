# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
ARG B2_DEBIAN_LOCK=debian.lock.tsv
FROM docker.io/library/debian@sha256:ab3b3c8c5159eebfca4376430132d53c4d425f869c765ecbe47177a030da575d AS debian-base

FROM debian-base AS debian-fetch
ARG B2_DEBIAN_LOCK
# Bootstrap HTTPS trust with the exact Debian CA package from debian.lock.tsv.
ADD --checksum=sha256:c10585ac22c7f617a73d394eea29ba71d0356f350ae973b19043d1b017f80f54 https://snapshot.debian.org/archive/debian/20261202T120000Z/pool/main/c/ca-certificates/ca-certificates_20250419+deb13u1_all.deb /tmp/b2-ca.deb
COPY base/$B2_DEBIAN_LOCK /input/debian.lock.tsv
COPY base/fetch-debian.sh /input/
RUN dpkg-deb -x /tmp/b2-ca.deb /tmp/b2-ca \
    && cat /tmp/b2-ca/usr/share/ca-certificates/mozilla/*.crt > /tmp/b2-ca.pem \
    && sh /input/fetch-debian.sh /input/debian.lock.tsv /debs /tmp/b2-ca.pem

FROM debian-base AS packages
ARG B2_DEBIAN_LOCK
RUN --network=none --mount=type=bind,from=debian-fetch,source=/debs,target=/debs,ro \
    --mount=type=bind,source=base,target=/input,ro \
    sh /input/install-debian.sh "/input/$B2_DEBIAN_LOCK" /debs \
    && printf 'en_US.UTF-8 UTF-8\n' > /etc/locale.gen \
    && locale-gen \
    && useradd -m -d /home/container -u 988 -s /bin/bash container \
    && sh /input/finalize-packages.sh /

# Explicit A2-only target. It is not an input to either shipping image.
FROM packages AS a2-network-check
RUN --mount=type=bind,source=base,target=/input,ro sh /input/check-build-network.sh

# Replaced by the client's named local context. No registry fallback.
FROM scratch AS proton_material

FROM packages AS proton
ARG B2_PROTON_VERSION=11-16
RUN --network=none --mount=type=bind,source=base,target=/input,ro \
    --mount=type=bind,from=proton_material,source=/,target=/archives,ro \
    set -eu; \
    sh /input/proton-archive.sh verify /input/proton.lock.tsv "$B2_PROTON_VERSION" /archives; \
    archive="GE-Proton$B2_PROTON_VERSION-x86_64.tar.gz"; \
    mkdir /opt/proton; \
    tar -xzf "/archives/$archive" --no-same-owner --strip-components=1 -C /opt/proton; \
    python3 -I -B /input/prepare-proton.py /opt/proton/proton; \
    for name in proton files/bin/wine files/bin/wineserver; do test -x "/opt/proton/$name"; done; \
    test -s /opt/proton/LICENSE; \
    chmod -R go-w /opt/proton

FROM packages AS common
ARG B2_PROTON_VERSION=11-16
COPY --from=proton /opt/proton/ /opt/proton/
COPY base/$B2_DEBIAN_LOCK /opt/b2/dependencies/debian.lock.tsv
COPY base/proton.lock.tsv /opt/b2/dependencies/

ARG B2_SOURCE_SHA
ARG B2_VERSION
COPY LICENSE /opt/b2/LICENSE
COPY licenses/ /opt/b2/licenses/
COPY runtime/b2/machine_identity.py /opt/b2/b2/machine_identity.py
COPY runtime/b2/config.py /opt/b2/b2/config.py
COPY runtime/b2/game_probe.py /opt/b2/b2/game_probe.py
COPY runtime/b2/lifecycle.py /opt/b2/b2/lifecycle.py
COPY runtime/b2/preflight.py /opt/b2/b2/preflight.py
COPY runtime/b2/runtime_ready.py /opt/b2/b2/runtime_ready.py
COPY runtime/b2/update.py /opt/b2/b2/update.py
COPY runtime/b2/data_protection.py /opt/b2/b2/data_protection.py
COPY runtime/supervisor.py /opt/b2/supervisor.py
COPY runtime/launch-game.sh /opt/b2/launch-game.sh
COPY installer/install.sh /opt/b2/install.sh
COPY installer/update-entry.py /opt/b2/update-entry.py
COPY schema/enshrouded-config.zh-CN.json /opt/b2/schema/enshrouded-config.zh-CN.json
COPY schema/native-template.sanitized.json /opt/b2/schema/native-template.sanitized.json
RUN case "$B2_VERSION" in *[!a-zA-Z0-9._-]*|'') exit 1;; esac; case "$B2_SOURCE_SHA" in *[!0-9a-f]*|'') exit 1;; esac; test "${#B2_SOURCE_SHA}" = 64 && printf '%s\n' "$B2_SOURCE_SHA" > /opt/b2/release-id && printf '%s\n' "$B2_VERSION" > /opt/b2/version && chown -R 0:0 /opt/b2 && chmod 0555 /opt/b2/launch-game.sh /opt/b2/install.sh && chmod -R a-w,a+rX /opt/b2
ENV LD_PRELOAD="" LD_AUDIT="" LD_LIBRARY_PATH="" PYTHONPATH="" PYTHONHOME="" BASH_ENV="" ENV="" WINEPREFIX=""
ENV USER=container HOME=/home/container LANG=en_US.UTF-8 GE_PROTON_VERSION=$B2_PROTON_VERSION
ENV PROTON_PATH=/opt/proton UMU_ID=0 WINEDEBUG=-all
ENV STEAM_COMPAT_CLIENT_INSTALL_PATH=/home/container/steamcmd STEAM_COMPAT_DATA_PATH=/home/container/.steam/compatdata/2278520
LABEL org.opencontainers.image.revision=$B2_SOURCE_SHA org.opencontainers.image.title="Philo-B2" org.opencontainers.image.source="https://github.com/Kerneli0/Enshrouded-Philo-B2" org.opencontainers.image.version=$B2_VERSION
STOPSIGNAL SIGINT
FROM common AS runtime
USER container
WORKDIR /home/container
ENTRYPOINT ["/usr/bin/tini", "-g", "--"]
CMD ["/usr/bin/python3", "-I", "-B", "/opt/b2/supervisor.py"]

# Wings installation container; Wings supplies the install script and mount.
FROM common AS installer
USER root
WORKDIR /mnt/server
# Wings supplies the complete install command in container.Cmd.
ENTRYPOINT []
CMD ["/bin/bash"]
