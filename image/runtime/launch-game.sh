#!/bin/sh
set -eu
# Verified Wine process group: the game installs its own Ctrl+C handler.
trap '' INT TERM
cd /home/container
export HOME=/home/container
export PROTON_PATH=/opt/proton
export GE_PROTON_VERSION=11-9
export STEAM_COMPAT_CLIENT_INSTALL_PATH=/home/container/steamcmd
export STEAM_COMPAT_DATA_PATH=/home/container/.steam/compatdata/2278520
export WINEDEBUG=-all UMU_ID=0
unset LD_PRELOAD LD_AUDIT LD_LIBRARY_PATH PYTHONPATH PYTHONHOME BASH_ENV ENV WINEPREFIX
unset SRV_PW SRV_PW2 SRV_PW3 SRV_PW4
exec /opt/proton/proton run enshrouded_server.exe
