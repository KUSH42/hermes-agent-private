# tests/tui/test_layout_resolver_config_fallback.py
"""
Regression guards for _read_hero_min_width_config fallback behavior.

TAUD-9: The function must return THRESHOLDS["HERO_MIN_WIDTH"] on any
config-load failure (exception or non-integer value), and the configured
integer when valid.

load_config is imported lazily inside the function body, so we patch the
canonical source module hermes_cli.config.load_config (not the
layout_resolver namespace).
"""

from unittest.mock import patch

from hermes_cli.tui.tool_panel.layout_resolver import (
    _read_hero_min_width_config,
    THRESHOLDS,
)


class TestHeroMinWidthConfigFallback:
    def test_returns_default_on_config_load_failure(self):
        """RuntimeError from load_config must yield the threshold default."""
        with patch("hermes_cli.config.load_config", side_effect=RuntimeError("no cfg")):
            result = _read_hero_min_width_config()
        assert result == THRESHOLDS["HERO_MIN_WIDTH"]

    def test_returns_default_on_invalid_int(self):
        """Non-integer string value must yield the threshold default."""
        with patch(
            "hermes_cli.config.load_config",
            return_value={"display": {"tool_hero_min_width": "abc"}},
        ):
            result = _read_hero_min_width_config()
        assert result == THRESHOLDS["HERO_MIN_WIDTH"]

    def test_returns_config_value_when_valid(self):
        """Valid integer string must be returned as an int."""
        with patch(
            "hermes_cli.config.load_config",
            return_value={"display": {"tool_hero_min_width": "42"}},
        ):
            result = _read_hero_min_width_config()
        assert result == 42
