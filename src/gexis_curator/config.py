# SPDX-License-Identifier: GPL-3.0-or-later
"""What the service listens on and where it keeps its data, read from the environment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# Confirmed by George on 14 December 2026 (the wiki's Settings page).
DEFAULT_PORT = 8484

# The built screens, when running from a checkout; the image sets CURATOR_UI.
_CHECKOUT_UI = Path(__file__).resolve().parents[2] / "ui" / "dist"


class ConfigError(ValueError):
    """A setting in the environment can't be used; the message says which and why."""


@dataclass(frozen=True)
class Config:
    port: int
    config_dir: Path
    ui_dir: Path
    # The curator's own AcoustID application key (decision 0015), if this build has one.
    acoustid_app_key: str | None = None
    # Where plugins are placed; by default the plugins folder in the data folder.
    plugins_dir: Path | None = None
    # The folders a library can be; by default those mounted into the container.
    folders: tuple[Path, ...] | None = None
    # Where the plugin catalogue is read, and the key its signature is checked with
    # (Phase 9); by default gcarstoiu/gexis-curator-plugins and the key the curator carries.
    catalogue_url: str | None = None
    catalogue_key: Path | None = None

    @property
    def plugin_folder(self) -> Path:
        return self.plugins_dir or self.config_dir / "plugins"


def _app_key(env: Mapping[str, str]) -> str | None:
    key = env.get("CURATOR_ACOUSTID_APP_KEY", "").strip()
    name = env.get("CURATOR_ACOUSTID_APP_KEY_FILE", "")
    if not key and name:
        try:
            key = Path(name).read_text(encoding="ascii").strip()
        except OSError, UnicodeDecodeError:
            key = ""
    return key or None


def from_env(env: Mapping[str, str]) -> Config:
    """Read CURATOR_PORT, CURATOR_CONFIG, CURATOR_UI and the AcoustID application key:
    CURATOR_ACOUSTID_APP_KEY, or else the file CURATOR_ACOUSTID_APP_KEY_FILE names,
    which the image sets."""
    text = env.get("CURATOR_PORT", str(DEFAULT_PORT)).strip()
    try:
        port = int(text)
    except ValueError:
        raise ConfigError(f"CURATOR_PORT must be a number from 1 to 65535, not {text!r}") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"CURATOR_PORT must be a number from 1 to 65535, not {port}")
    return Config(
        port=port,
        config_dir=Path(env.get("CURATOR_CONFIG", "/config")),
        ui_dir=Path(env.get("CURATOR_UI", str(_CHECKOUT_UI))),
        acoustid_app_key=_app_key(env),
        plugins_dir=Path(env["CURATOR_PLUGINS"]) if env.get("CURATOR_PLUGINS") else None,
        folders=tuple(Path(p) for p in env["CURATOR_FOLDERS"].split(":") if p)
        if env.get("CURATOR_FOLDERS")
        else None,
        catalogue_url=env.get("CURATOR_CATALOGUE") or None,
        catalogue_key=(
            Path(env["CURATOR_CATALOGUE_KEY"]) if env.get("CURATOR_CATALOGUE_KEY") else None
        ),
    )
