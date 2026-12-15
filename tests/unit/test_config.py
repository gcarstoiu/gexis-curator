# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

import pytest

from gexis_curator.config import DEFAULT_PORT, ConfigError, from_env


def test_defaults() -> None:
    config = from_env({})
    assert config.port == DEFAULT_PORT == 8484
    assert config.config_dir == Path("/config")
    assert config.ui_dir.parts[-2:] == ("ui", "dist")


def test_values_from_the_environment() -> None:
    config = from_env(
        {"CURATOR_PORT": " 9000 ", "CURATOR_CONFIG": "/data", "CURATOR_UI": "/srv/ui"}
    )
    assert config.port == 9000
    assert config.config_dir == Path("/data")
    assert config.ui_dir == Path("/srv/ui")


@pytest.mark.parametrize("text", ["", "abc", "0", "65536", "-1", "84.84"])
def test_unusable_port_is_refused(text: str) -> None:
    with pytest.raises(ConfigError, match="CURATOR_PORT"):
        from_env({"CURATOR_PORT": text})
