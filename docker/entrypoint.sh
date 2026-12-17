#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# The service never runs as root (the wiki's Architecture page, section 5). Started
# as root, this switches to PUID and PGID, which must be set; started as
# another user (docker run --user), it runs as that user.
set -eu

if [ "$(id -u)" = "0" ]; then
    if [ -z "${PUID:-}" ] || [ -z "${PGID:-}" ]; then
        echo "Set PUID and PGID to the user and group that own the music folders." >&2
        exit 2
    fi
    case "$PUID$PGID" in
        *[!0-9]*) echo "PUID and PGID must be numbers." >&2; exit 2 ;;
    esac
    if [ "$PUID" = "0" ]; then
        echo "PUID 0 is root; the service doesn't run as root." >&2
        exit 2
    fi
    mkdir -p "$CURATOR_CONFIG"
    # Only the data folder itself: its contents are the service's own.
    if ! setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- test -w "$CURATOR_CONFIG"; then
        chown "$PUID:$PGID" "$CURATOR_CONFIG"
    fi
    exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"
fi
exec "$@"
