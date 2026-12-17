# SPDX-License-Identifier: GPL-3.0-or-later
"""Start the service: python -m gexis_curator."""

from __future__ import annotations

import logging
import os
import sys

from aiohttp import web

from . import __version__
from .app import create_app
from .config import ConfigError, from_env
from .keys import Redact

log = logging.getLogger("gexis_curator")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # No key reaches the log, whichever module writes the record (Phase 3, criterion 3).
    for handler in logging.getLogger().handlers:
        handler.addFilter(Redact())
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
    try:  # where plugins are placed, so it's there to be found
        config.plugin_folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        log.warning("Can't create the plugins folder %s: %s", config.plugin_folder, error.strerror)
    if not os.access(config.config_dir, os.W_OK):
        log.error(
            "The data folder %s can't be written by user %d.", config.config_dir, os.geteuid()
        )
        return 2
    log.info("gexis curator %s listening on port %d", __version__, config.port)
    # In the container the service answers on every address; the port mapping
    # decides who reaches it.
    web.run_app(create_app(config), host="0.0.0.0", port=config.port, print=None)  # noqa: S104
    return 0


if __name__ == "__main__":
    sys.exit(main())
