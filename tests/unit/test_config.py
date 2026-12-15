# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

import pytest

from gexis_curator.config import DEFAULT_PORT, ConfigError, from_env


def test_defaults() -> None:
    config = from_env({})
    assert config.port == DEFAULT_PORT == 8484
    assert config.config_dir == Path("/config")
    assert config.ui_dir.parts[-2:] == ("ui", "dist")
    assert config.acoustid_app_key is None


def test_values_from_the_environment() -> None:
    config = from_env(
        {"CURATOR_PORT": " 9000 ", "CURATOR_CONFIG": "/data", "CURATOR_UI": "/srv/ui"}
    )
    assert config.port == 9000
    assert config.config_dir == Path("/data")
    assert config.ui_dir == Path("/srv/ui")


@pytest.mark.parametrize(("text", "key"), [(" abc123 \n", "abc123"), ("", None), ("  ", None)])
def test_the_acoustid_application_key(text: str, key: str | None) -> None:
    assert from_env({"CURATOR_ACOUSTID_APP_KEY": text}).acoustid_app_key == key


def test_the_image_reads_the_application_key_from_its_file(tmp_path: Path) -> None:
    (tmp_path / "key").write_text("fromfile1\n")
    env = {"CURATOR_ACOUSTID_APP_KEY_FILE": str(tmp_path / "key")}
    assert from_env(env).acoustid_app_key == "fromfile1"
    assert from_env({**env, "CURATOR_ACOUSTID_APP_KEY": "fromenv2"}).acoustid_app_key == "fromenv2"
    missing = {"CURATOR_ACOUSTID_APP_KEY_FILE": str(tmp_path / "missing")}
    assert from_env(missing).acoustid_app_key is None


@pytest.mark.parametrize("text", ["", "abc", "0", "65536", "-1", "84.84"])
def test_unusable_port_is_refused(text: str) -> None:
    with pytest.raises(ConfigError, match="CURATOR_PORT"):
        from_env({"CURATOR_PORT": text})
