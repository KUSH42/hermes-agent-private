"""Tests for emoji shortcode coverage additions: H-EMO-1, L-EMO-REG-1."""
from __future__ import annotations

import pytest

from hermes_cli.tui.emoji_registry import shortcode_to_unicode


def test_regression_h_emo_1_globe_renders():
    """globe shortcode maps to U+1F310 (globe with meridians)."""
    assert shortcode_to_unicode("globe") == "\U0001F310"


@pytest.mark.parametrize("name,expected", [
    ("globe",               "\U0001F310"),   # 🌐
    ("earth",               "\U0001F30D"),   # 🌍
    ("earth_africa",        "\U0001F30D"),   # 🌍
    ("earth_asia",          "\U0001F30F"),   # 🌏
    ("globe_with_meridians","\U0001F310"),   # 🌐
])
def test_earth_variants_render(name, expected):
    assert shortcode_to_unicode(name) == expected, f":{name}: should map to {expected!r}"


@pytest.mark.parametrize("name,expected", [
    ("mega",       "\U0001F4E3"),   # 📣
    ("loudspeaker","\U0001F4E2"),   # 📢
])
def test_news_shortcodes_render(name, expected):
    assert shortcode_to_unicode(name) == expected, f":{name}: should map to {expected!r}"


@pytest.mark.parametrize("name", [
    "ballot_box",
    "scales",
    "classical_building",
])
def test_political_shortcodes_render(name):
    result = shortcode_to_unicode(name)
    assert result is not None, f":{name}: must be registered"
    assert len(result) > 0


@pytest.mark.parametrize("name,expected", [
    ("white_check_mark", "✅"),
    ("question",         "❓"),
    ("exclamation",      "❗"),
    ("rotating_light",   "\U0001F6A8"),   # 🚨
])
def test_status_shortcodes_render(name, expected):
    assert shortcode_to_unicode(name) == expected, f":{name}: should map to {expected!r}"


def test_unknown_shortcode_passthrough_unchanged():
    """Unknown names return None — caller keeps the literal :name: per policy."""
    assert shortcode_to_unicode("totally_made_up_xyz") is None
