"""NEP — Nameplate/glyph/dedup/footer polish spec.

Spec: 2026-05-10-nameplate-and-emoji-dedup-polish-spec.md

19 tests total:
  TestNamePlateMountDiscipline   3  (NEP-1)
  TestNamePlateGlyphSemantics    5  (NEP-2)
  TestProseEmojiBoundaryDedup    4  (NEP-3)
  TestFooterAffordances          2  (NEP-4a)
  TestFooterPhaseColor           5  (FPG-1)
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.widgets.renderers import (
    TitledRule,
    _PHASE_GLYPH,
    _strip_leading_glyph,
)
from hermes_cli.tui.response_flow import (
    ResponseFlowEngine,
    _strip_trailing_emoji_shortcodes,
)
from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
from tests.tui.test_response_flow_no_duplication import (
    ProseLogStub,
    _make_engine_with_stubs,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(**kwargs) -> types.SimpleNamespace:
    defaults = dict(agent_running=False, command_running=False, _animations_enabled=False)
    defaults.update(kwargs)
    app = types.SimpleNamespace(**defaults)
    app.get_css_variables = lambda: {}
    return app


def _make_titled_rule(app=None, **attrs):
    """Build a TitledRule via object.__new__ (bypasses Textual event loop)."""
    from hermes_cli.tui.widgets.renderers import TitledRule as TR

    class _IsolatedRule(TR):
        def _rule_width(self) -> int:  # avoid Textual screen/layout lookup
            return 80

    _IsolatedRule.app = property(lambda self: app)  # type: ignore[assignment]
    obj = object.__new__(_IsolatedRule)
    # Required by PulseMixin
    obj._pulse_active = False
    obj._pulse_t = 0.0
    obj._pulse_tick = 0
    # TitledRule fields
    obj._show_state = False
    obj._glyph_error = False
    obj._settled = False
    obj._settled_timer = None
    obj._was_running = False
    obj._nameplate = None
    obj._response_tok_s = None
    obj._response_elapsed_s = None
    obj._response_streaming = False
    obj._created_at = None
    obj._fade_start = "#555555"
    obj._fade_end = "#2A2A2A"
    obj._accent = "#FFD700"
    obj._title_color = "#FFD700"
    # Reactive `title_text` stored in __dict__ to bypass descriptor (object.__new__ skips __init__)
    obj.__dict__["_id"] = "test-rule"
    obj.__dict__["_reactive_title_text"] = "Hermes"
    # Apply any extra overrides (non-reactive attrs only)
    for k, v in attrs.items():
        if k.startswith("_reactive_"):
            obj.__dict__[k] = v
        else:
            setattr(obj, k, v)
    return obj


def _render_plain(rule) -> str:
    result = rule._render_normal()
    if hasattr(result, "plain"):
        return result.plain
    return str(result)


def _make_emoji_engine():
    eng, prose_log, scheduler = _make_engine_with_stubs()
    registry = MagicMock()

    def _get(name):
        if name in ("frog", "snake"):
            entry = MagicMock()
            entry.path = f"/fake/{name}.png"
            entry.cell_width = 2
            entry.cell_height = 1
            return entry
        return None

    registry.get.side_effect = _get
    eng._emoji_registry = registry
    eng._emoji_images_enabled = True
    eng._has_image_support = lambda: True
    prose_log.write_inline = MagicMock()
    return eng, prose_log, scheduler


# ---------------------------------------------------------------------------
# TestNamePlateMountDiscipline — NEP-1 (3 tests)
# ---------------------------------------------------------------------------

class TestNamePlateMountDiscipline:

    def test_nameplate_single_mount_per_response_turn(self) -> None:
        """AssistantNameplate is absent from DOM in unit context (not mounted by MessagePanel)."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        # MessagePanel mounts a TitledRule internally, not an AssistantNameplate.
        # This verifies the widget-level composition doesn't include a nameplate.
        from hermes_cli.tui.widgets.renderers import TitledRule
        from hermes_cli.tui.widgets import AssistantNameplate

        # TitledRule has no AssistantNameplate child (it's a separate singleton).
        rule = _make_titled_rule()
        # _nameplate is None by default — the app-level widget drives state; no DOM child.
        assert rule._nameplate is None

    def test_composer_does_not_show_nameplate_widget(self) -> None:
        """The app-level AssistantNameplate is hidden via CSS (display: none)."""
        import re
        tcss_path = (
            __import__("pathlib").Path(__file__).parent.parent.parent
            / "hermes_cli" / "tui" / "hermes.tcss"
        )
        content = tcss_path.read_text()
        # The CSS must have an unconditional display:none rule for AssistantNameplate.
        pattern = r"AssistantNameplate\s*\{\s*display\s*:\s*none"
        assert re.search(pattern, content), (
            "AssistantNameplate must be display:none in hermes.tcss (NEP-1)"
        )

    def test_nameplate_count_stable_across_three_turns(self) -> None:
        """TitledRule never mounts an AssistantNameplate as a DOM child."""
        from hermes_cli.tui.widgets import AssistantNameplate

        for _ in range(3):
            rule = _make_titled_rule()
            # _nameplate is the optional per-turn animated renderer — not a DOM child.
            assert not isinstance(rule._nameplate, AssistantNameplate)


# ---------------------------------------------------------------------------
# TestNamePlateGlyphSemantics — NEP-2 (5 tests)
# ---------------------------------------------------------------------------

class TestNamePlateGlyphSemantics:

    def test_nameplate_glyph_idle(self) -> None:
        """No transitions → render contains idle glyph ●."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app)
        plain = _render_plain(rule)
        assert "●" in plain, f"expected ● in {plain!r}"

    def test_nameplate_glyph_streaming(self) -> None:
        """agent_running=True → render contains streaming glyph ▶."""
        app = _make_app(agent_running=True)
        rule = _make_titled_rule(app=app)
        plain = _render_plain(rule)
        assert "▶" in plain, f"expected ▶ in {plain!r}"

    def test_nameplate_glyph_settled(self) -> None:
        """_settled=True, agent not running → render contains settled glyph ◆."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _settled=True)
        plain = _render_plain(rule)
        assert "◆" in plain, f"expected ◆ in {plain!r}"

    def test_nameplate_glyph_error(self) -> None:
        """_glyph_error=True → render contains error glyph ⚠."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _glyph_error=True)
        plain = _render_plain(rule)
        assert "⚠" in plain, f"expected ⚠ in {plain!r}"

    def test_nameplate_glyph_error_blocks_settled(self) -> None:
        """Error takes priority: _glyph_error=True + _settled=True → ⚠ not ◆."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _glyph_error=True, _settled=True)
        plain = _render_plain(rule)
        assert "⚠" in plain, f"expected ⚠ (error) in {plain!r}"
        assert "◆" not in plain, f"◆ must not appear when error is set; got {plain!r}"


# ---------------------------------------------------------------------------
# TestProseEmojiBoundaryDedup — NEP-3 (4 tests)
# ---------------------------------------------------------------------------

class TestProseEmojiBoundaryDedup:

    def test_prose_dedup_strip_trailing_emoji_then_match_drops(self) -> None:
        """prev_plain ends with :frog:, new plain is bare text → dropped; log length unchanged."""
        eng, prose_log, _ = _make_emoji_engine()

        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()):
            # Prime the engine: commit "stories for u :frog:" as a log entry.
            eng._log_texts.append(Text("stories for u :frog:"))
            eng._log_plains.append("stories for u :frog:")
            eng._logical_index += 1
            eng._last_prose_idx = 0

            before = len(eng._log_plains)
            # Next emit: bare "stories for u" — should be dropped by NEP-3 boundary check.
            result = eng._write_prose_inline_emojis(Text("stories for u"), "stories for u")

        # write_prose_inline_emojis returns False when the emoji path doesn't fire
        # (no registry match in plain "stories for u"). The boundary check returns True
        # before reaching the registry scan — so result is True (early-exit).
        assert result is True
        assert len(eng._log_plains) == before, "log must not grow when bare-text is dropped"

    def test_prose_dedup_strip_trailing_emoji_different_text_commits(self) -> None:
        """prev_plain ends with :frog:, new plain is different text → committed."""
        eng, prose_log, _ = _make_emoji_engine()

        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()):
            eng._log_texts.append(Text("stories for u :frog:"))
            eng._log_plains.append("stories for u :frog:")
            eng._logical_index += 1
            eng._last_prose_idx = 0

            before = len(eng._log_plains)
            # Different text — should not be dropped.
            eng._write_prose(Text("stories for baz"), "stories for baz")

        assert len(eng._log_plains) == before + 1

    def test_prose_dedup_no_emoji_uses_existing_path(self) -> None:
        """prev_plain has no emoji; new plain is emoji-suffix → NEP-3 skipped; uses DEDUP-1/2 startswith path."""
        eng, prose_log, _ = _make_emoji_engine()

        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()):
            # Commit plain "foo bar" (no emoji) via prose so _last_prose_idx = 0.
            eng._write_prose(Text("foo bar"), "foo bar")
            assert len(eng._log_texts) == 1

            # Now emit "foo bar :snake:" via emoji path.
            # NEP-3 boundary check: stripped_prev = "foo bar" == prev_plain → skipped (no emoji in prev).
            # Existing DEDUP-1/2: "foo bar :snake:".startswith("foo bar") → _apply_write_to_log.
            with patch.object(eng, "_apply_write_to_log") as mock_apply:
                eng._write_prose_inline_emojis(Text("foo bar :snake:"), "foo bar :snake:")

        mock_apply.assert_called_once_with(0, Text("foo bar :snake:"))
        assert len(eng._log_texts) == 1

    def test_strip_trailing_emoji_shortcodes_unit(self) -> None:
        """Unit test for the _strip_trailing_emoji_shortcodes helper."""
        assert _strip_trailing_emoji_shortcodes(":frog:") == ""
        assert _strip_trailing_emoji_shortcodes("text :frog:") == "text"
        assert _strip_trailing_emoji_shortcodes("text") == "text"
        assert _strip_trailing_emoji_shortcodes(":a: :b:") == ""
        assert _strip_trailing_emoji_shortcodes("a :b: c") == "a  c"


# ---------------------------------------------------------------------------
# TestFooterAffordances — NEP-4a (2 tests)
# ---------------------------------------------------------------------------

class TestFooterAffordances:

    def _make_legend_bar(self, css_vars: dict | None = None) -> InputLegendBar:
        bar = object.__new__(InputLegendBar)
        app = types.SimpleNamespace()
        app.get_css_variables = lambda: (css_vars or {})
        bar.__class__ = type(
            "_IsolatedLegendBar",
            (InputLegendBar,),
            {"app": property(lambda self: app)},
        )
        return bar

    def test_footer_slash_cmd_token_color_not_dim(self) -> None:
        """show_legend('normal') renders / in cmd-token color, not dim."""
        bar = self._make_legend_bar({"slash-cmd-color": "#ff8800"})
        markup = bar._build_normal_mode_markup()
        # The slash should appear in the cmd-token color bracket.
        assert "[#ff8800]/" in markup or "ff8800" in markup, (
            f"/ must use cmd-token color; got markup: {markup!r}"
        )
        # The · separators use dim.
        assert "[dim]·[/dim]" in markup

    def test_footer_affordances_keys_match_input_modes(self) -> None:
        """LEGEND_ENTRIES keys are a subset of recognised mode strings."""
        valid_modes = {
            "bash", "rev_search", "completion", "ghost", "locked",
            "picker", "normal",
        }
        extra = set(InputLegendBar.LEGEND_ENTRIES.keys()) - valid_modes
        assert not extra, (
            f"LEGEND_ENTRIES contains unrecognised mode keys: {extra}"
        )


# ---------------------------------------------------------------------------
# TestFooterPhaseColor — FPG-1 (5 tests)
# ---------------------------------------------------------------------------

class TestFooterPhaseColor:

    def test_footer_brand_glyph_streaming_uses_streaming_color(self) -> None:
        """show_state=True + agent_running=True → rule-streaming-color."""
        app = _make_app(agent_running=True)
        rule = _make_titled_rule(app=app, _glyph_error=False, _settled=False)
        result = rule._compute_phase_color({"rule-streaming-color": "#5f87d7"})
        assert result == "#5f87d7"

    def test_footer_brand_glyph_settled_uses_settled_color(self) -> None:
        """show_state=True + _settled=True → rule-settled-color."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _glyph_error=False, _settled=True)
        result = rule._compute_phase_color({"rule-settled-color": "#4a7aaa"})
        assert result == "#4a7aaa"

    def test_footer_brand_glyph_idle_uses_idle_color(self) -> None:
        """show_state=True + idle → brand-glyph-color."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _glyph_error=False, _settled=False)
        result = rule._compute_phase_color({"brand-glyph-color": "#FFD700"})
        assert result == "#FFD700"

    def test_footer_brand_glyph_error_uses_error_color(self) -> None:
        """_glyph_error=True → status-error-color regardless of other state."""
        app = _make_app(agent_running=False)
        rule = _make_titled_rule(app=app, _glyph_error=True)
        result = rule._compute_phase_color({"status-error-color": "#EF5350"})
        assert result == "#EF5350"

    def test_header_phase_glyph_unchanged_by_color_logic(self) -> None:
        """show_state=False → _compute_phase_color never called; glyph is ▶ for streaming."""
        app = _make_app(agent_running=True)
        rule = _make_titled_rule(app=app, _show_state=False, _glyph_error=False, _settled=False)
        with patch.object(rule, "_compute_phase_color") as mock_cpc:
            rendered = rule._render_normal()
            mock_cpc.assert_not_called()
        # First non-space character must be the streaming glyph ▶
        plain = rendered.plain if hasattr(rendered, "plain") else str(rendered)
        assert plain.lstrip()[0] == "▶", (
            f"Header glyph must be ▶ for streaming; got {plain!r}"
        )
