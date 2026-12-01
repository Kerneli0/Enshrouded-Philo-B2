#!/bin/sh
set -eu
# Executed by the normal Wings installation container, not on the node host.
umask 077
exec /usr/bin/python3 -I -B /opt/b2/update-entry.py "$@"
