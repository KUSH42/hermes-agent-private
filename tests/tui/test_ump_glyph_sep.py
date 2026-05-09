"""Tests for UMP-GLYPH-1 and UMP-SEP-1 (user message glyph + separation).

UMP-GLYPH-1: _EchoBullet uses ● (U+25CF) not ❯
UMP-SEP-1:   UserMessagePanel has no internal PlainRule; border-top uses $user-accent

Run with:
    pytest tests/tui/test_ump_glyph_sep.py -v
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from hermes_cli.tui.widgets.message_panel import _EchoBullet, UserMessagePanel

_TCSS_PATH = Path(__file__).parents[2] / "hermes_cli" / "tui" / "hermes.tcss"


# ===========================================================================
# TestGlyph — UMP-GLYPH-1
# ===========================================================================


class TestGlyph:
    def _make_bullet(self, msg: str = "hello") -> _EchoBullet:
        b = _EchoBullet(msg)
        # no mount — _pulse_timer is None, color falls back to __init__ default
        return b

    def test_render_glyph_is_circle(self) -> None:
        b = self._make_bullet("hello")
        text = b.render()
        plain = text.plain
        assert plain.startswith("● "), f"render() must start with '● ', got {plain!r}"

    def test_get_text_glyph_is_circle(self) -> None:
        b = self._make_bullet("hello")
        text = b.get_text()
        plain = text.plain
        assert plain.startswith("● "), f"get_text() must start with '● ', got {plain!r}"

    def test_no_chevron_in_render_or_get_text(self) -> None:
        b = self._make_bullet("hello world")
        assert "❯" not in b.render().plain, "render() must not contain ❯ (regression guard)"
        assert "❯" not in b.get_text().plain, "get_text() must not contain ❯ (regression guard)"


# ===========================================================================
# TestSepCompose — UMP-SEP-1 compose/DOM
# ===========================================================================


class TestSepCompose:
    def _compose_children(self, message: str = "hi", images: int = 0) -> list:
        panel = UserMessagePanel(message, images=images)
        return list(panel.compose())

    def test_compose_no_plain_rule(self) -> None:
        from hermes_cli.tui.widgets.renderers import PlainRule

        children = self._compose_children("hello")
        ids = [getattr(w, "_id", None) or getattr(w, "id", None) for w in children]
        assert "echo-rule-top" not in ids, "echo-rule-top must not be in compose() output"
        for w in children:
            assert not isinstance(w, PlainRule), "No PlainRule expected in compose()"

    def test_compose_has_echo_bullet(self) -> None:
        children = self._compose_children("hello")
        assert any(isinstance(w, _EchoBullet) for w in children), (
            "_EchoBullet must be in compose() output"
        )
        # _EchoBullet must be the first child
        assert isinstance(children[0], _EchoBullet), "_EchoBullet must be first child"

    def test_compose_with_images_no_plain_rule(self) -> None:
        from hermes_cli.tui.widgets.renderers import PlainRule

        children = self._compose_children("image msg", images=2)
        ids = [getattr(w, "_id", None) or getattr(w, "id", None) for w in children]
        assert "echo-rule-top" not in ids
        for w in children:
            assert not isinstance(w, PlainRule), "PlainRule must not appear even with images=2"

    def test_echo_rule_width_removed(self) -> None:
        assert not hasattr(UserMessagePanel, "_ECHO_RULE_WIDTH"), (
            "_ECHO_RULE_WIDTH must be removed from UserMessagePanel (UMP-SEP-1)"
        )


# ===========================================================================
# TestSepCSS — UMP-SEP-1 CSS assertions
# ===========================================================================


def _bare_ump_block(tcss: str) -> str:
    """Extract the bare `UserMessagePanel { ... }` block (not prefixed selectors)."""
    # Match blocks that start at line beginning with exactly "UserMessagePanel {"
    pattern = r"(?m)^UserMessagePanel\s*\{([^}]*)\}"
    match = re.search(pattern, tcss)
    assert match, "Could not find bare 'UserMessagePanel { }' block in hermes.tcss"
    return match.group(0)


class TestSepCSS:
    @pytest.fixture(scope="class")
    def tcss(self) -> str:
        return _TCSS_PATH.read_text(encoding="utf-8")

    def test_border_top_css_uses_user_accent(self, tcss: str) -> None:
        block = _bare_ump_block(tcss)
        assert "border-top: hkey $user-accent" in block, (
            "bare UserMessagePanel block must use 'border-top: hkey $user-accent'"
        )
        assert "$surface-darken-2" not in block, (
            "bare UserMessagePanel block must not use $surface-darken-2 for border-top"
        )

    def test_border_top_not_suppressed_by_default(self, tcss: str) -> None:
        block = _bare_ump_block(tcss)
        assert "border-top: none" not in block, (
            "bare UserMessagePanel block must not suppress border-top (that belongs in --no-turn-boundary)"
        )

    def test_no_turn_boundary_class_overrides_in_tcss(self, tcss: str) -> None:
        # --no-turn-boundary selector must still suppress the border
        assert re.search(
            r"--no-turn-boundary\s+UserMessagePanel[^{]*\{[^}]*border-top:\s*none", tcss
        ), "HermesApp.--no-turn-boundary UserMessagePanel must set border-top: none"
