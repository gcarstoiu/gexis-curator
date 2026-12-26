# SPDX-License-Identifier: GPL-3.0-or-later
"""Start the service: python -m gexis_curator."""

from __future__ import annotations

import logging
import os
import sys
import threading

from aiohttp import web

from . import __version__, logs, own_files
from .app import create_app
from .config import ConfigError, from_env

log = logging.getLogger("gexis_curator")


def main() -> int:
    # Clean lines from the first one (decision 0061); the service's own log takes over
    # once the data folder is known, and keys never reach either (Phase 3, criterion 3).
    logs.early()
    try:
        config = from_env(os.environ)
    except ConfigError as error:
        log.error("%s", error)
        return 2
    # The service changes users' files, so it never runs with root's reach
    # (the wiki's Architecture page, section 5).
    if os.geteuid() == 0:
        log.error(
            "Refusing to run as root. Set PUID and PGID to the user and group that own the music."
        )
        return 2
    # Everything the service creates in its data folder is its own: the
    # database holds the logins and the keys.
    os.umask(0o077)
    try:
        config.config_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        log.error("Can't create the data folder %s: %s", config.config_dir, error.strerror)
        return 2
    # Said in plain words, where it was a programmer's error. Without the database nothing
    # works; without another part, the rest does.
    if not {".", *own_files.DATABASE}.isdisjoint(own_files.tell(config.config_dir)):
        return 2
    try:  # where plugins are placed, so it's there to be found
        config.plugin_folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        log.warning("Can't create the plugins folder %s: %s", config.plugin_folder, error.strerror)
    log.info("gexis curator %s listening on port %d", __version__, config.port)
    # In the container the service answers on every address; the port mapping
    # decides who reaches it. aiohttp's own request log would carry what was asked
    # for and who asked: the curator logs each request itself, by its route.
    web.run_app(
        create_app(config),
        host="0.0.0.0",  # noqa: S104
        port=config.port,
        print=None,
        access_log=None,
        # Docker waits 10 seconds for all of it: requests under way get 3, not a minute.
        shutdown_timeout=3,
    )
    return 0


if __name__ == "__main__":
    ended = main()
    # A thread still reading, as from a share that doesn't answer, isn't waited for for ever.
    # Only here: a test that calls main would be ended with it, and look like one that passed.
    last = threading.Timer(2, os._exit, (ended,))
    last.daemon = True
    last.start()
    sys.exit(ended)
