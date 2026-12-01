# syntax=docker/dockerfile:1
# The original validated Proton base remains pinned; both images inherit the same 14 security fixes.
FROM ghcr.io/ouiheberg/yolks@sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf AS security-fetch
USER root
COPY security/ /opt/b2-security/
RUN /usr/bin/python3 -I -B /opt/b2-security/fetch.py

FROM ghcr.io/ouiheberg/yolks@sha256:2f0145f9549184ee224943b6bea5396b7b078bf26dafbcdaefd3c54f68f0ebcf AS common
USER root
# No package files persist in the final image; the exact Debian updates are applied offline.
RUN --network=none --mount=type=bind,from=security-fetch,source=/opt/b2-security,target=/mnt,ro /usr/bin/python3 -I -B /mnt/apply.py
ARG B2_SOURCE_SHA
ARG B2_VERSION=v1.0.2
COPY LICENSE /opt/b2/LICENSE
COPY licenses/ /opt/b2/licenses/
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
RUN case "$B2_SOURCE_SHA" in *[!0-9a-f]*|'') exit 1;; esac; test "${#B2_SOURCE_SHA}" = 64 && printf '%s\n' "$B2_SOURCE_SHA" > /opt/b2/release-id && chown -R 0:0 /opt/b2 && chmod 0555 /opt/b2/launch-game.sh /opt/b2/install.sh && chmod -R a-w,a+rX /opt/b2
ENV LD_PRELOAD="" LD_AUDIT="" LD_LIBRARY_PATH="" PYTHONPATH="" PYTHONHOME="" BASH_ENV="" ENV="" WINEPREFIX=""
LABEL org.opencontainers.image.revision=$B2_SOURCE_SHA org.opencontainers.image.title="Philo-B2" org.opencontainers.image.source="https://github.com/Kerneli0/Enshrouded-Philo-B2" org.opencontainers.image.version=$B2_VERSION
FROM common AS runtime
USER container
WORKDIR /home/container
STOPSIGNAL SIGINT
ENTRYPOINT ["/usr/bin/tini", "-g", "--"]
CMD ["/usr/bin/python3", "-I", "-B", "/opt/b2/supervisor.py"]

# Wings installation container; Wings supplies the install script and mount.
FROM common AS installer
USER root
WORKDIR /mnt/server
# Wings supplies the complete install command in container.Cmd.
ENTRYPOINT []
CMD ["/bin/bash"]
