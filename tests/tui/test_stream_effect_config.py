"""Skin stream effects must survive the DESIGN.md format migration."""

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg


@pytest.mark.parametrize("suffix", [".yaml", "/DESIGN.md"])
@pytest.mark.parametrize("extension", [False, True])
def test_skin_override_survives_markdown_body(tmp_path, suffix, extension, caplog):
    """Skin overrides must work with Markdown bodies and legacy YAML files."""
    path = tmp_path / ("skin" + suffix)
    path.parent.mkdir(exist_ok=True)
    effect = "stream_effect:\n  enabled: decrypt\n  length: 23\n  cascade_ticks: 4\n"
    if extension:
        effect = "stream_effect: flash\nx-hermes:\n" + "\n".join(
            "  " + line for line in effect.splitlines()
        ) + "\n"
    content = "name: synthetic-skin\n" + effect
    if path.name == "DESIGN.md":
        content = "---\n" + content + "---\n# Skin design\n\n---\nBody text.\n"
    path.write_text(content, encoding="utf-8")
    raw = {"display": {"skin": "synthetic-skin"},
           "terminal": {"stream_effect": {"enabled": "flash", "settle_frames": 9}}}
    with patch("hermes_cli.config.read_raw_config", return_value=raw), patch(
        "hermes_cli.skin_engine._resolve_skin_path", return_value=path
    ), caplog.at_level(logging.WARNING):
        cfg = _stream_effect_cfg()
    assert cfg["stream_effect"] == "decrypt"
    assert cfg["stream_effect_length"] == 23
    assert cfg["stream_effect_cascade_ticks"] == 4
    assert cfg["stream_effect_settle_frames"] == 9
    assert not caplog.records


def test_bundled_sisyphus_effect_loads_without_yaml_warning(caplog):
    """The reported Sisyphus startup failure must load the skin override."""
    path = Path(__file__).parents[2] / "hermes_cli/skins/sisyphus/DESIGN.md"
    with patch("hermes_cli.config.read_raw_config", return_value={
        "display": {"skin": "sisyphus"}
    }), patch("hermes_cli.skin_engine._resolve_skin_path", return_value=path), \
            caplog.at_level(logging.WARNING):
        cfg = _stream_effect_cfg()
    assert cfg["stream_effect"] == "generator"
    assert not caplog.records
