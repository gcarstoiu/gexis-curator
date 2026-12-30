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
    # The data folder itself, where the service couldn't write in it.
    if ! setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- test -w "$CURATOR_CONFIG"; then
        chown "$PUID:$PGID" "$CURATOR_CONFIG" || true
    fi
    # And the curator's own files in it that belong to someone else, as after a backup copied
    # back as administrator or another PUID. Only these (own_files.py has the same list): never
    # what a link leads to, another disk, or a file that has a second name somewhere, which can
    # be music. Where it is refused, the service says what to do.
    for name in curator.db curator.db-wal curator.db-shm password artists catalogue covers \
        find-art logs models plugins refresh undo-images uploads; do
        if [ -e "$CURATOR_CONFIG/$name" ] && [ ! -L "$CURATOR_CONFIG/$name" ]; then
            # A plugin placed by hand stays its owner's, as long as it can be read; not the
            # folder they are in, or none could be installed.
            shut=""
            if [ "$name" = plugins ]; then
                shut="! -perm -004"
                find "$CURATOR_CONFIG/$name" -maxdepth 0 ! -user "$PUID" -type d \
                    -exec chown -h "$PUID:$PGID" {} + 2>/dev/null || true
            fi
            # shellcheck disable=SC2086
            find "$CURATOR_CONFIG/$name" -xdev ! -user "$PUID" $shut \
                \( -type d -o -type f -links 1 \) \
                -exec chown -h "$PUID:$PGID" {} + 2>/dev/null || true
        fi
    done
    exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"
fi
exec "$@"
