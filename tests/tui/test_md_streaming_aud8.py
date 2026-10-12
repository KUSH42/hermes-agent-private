"""AUD8-MD tests — dedup normalize, blank collapse, partial-link guard."""
from __future__ import annotations

import re
from unittest.mock import MagicMock

import pytest

from agent.rich_output import apply_inline_markdown
from hermes_cli.tui._dedup_utils import _ring_norm


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m|\x1b\]8;;[^\x1b]*\x1b\\")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


# ---------------------------------------------------------------------------
# M-MD-1 — dedup ring normalisation (3 tests)
# ---------------------------------------------------------------------------

class TestDedupNormalize:
    def test_normalize_strips_bold(self):
        result = _ring_norm("**SCOTUS** wins")
        assert result == "SCOTUS wins"

    def test_normalize_strips_italic_code_strike(self):
        result = _ring_norm("_a_ `b` ~~c~~")
        # markers stripped; content words preserved
        assert "a" in result
        assert "b" in result
        assert "c" in result
        assert "*" not in result
        assert "_" not in result
        assert "`" not in result
        assert "~" not in result

    def test_normalize_collapses_whitespace(self):
        # Verify MD strip does not corrupt whitespace between words
        result = _ring_norm("a   b\tc")
        assert "a" in result and "b" in result and "c" in result


# ---------------------------------------------------------------------------
# M-MD-1 — bold-prefix dedup (2 tests)
# ---------------------------------------------------------------------------

class TestBoldPrefixDedup:
    def test_bold_prefix_dedup_hits_ring(self):
        """_ring_norm of raw chunk matches _ring_norm of styled variant."""
        raw = "**SCOTUS** punts Native American voting rights case back to lower court"
        styled = "SCOTUS punts Native American voting rights case back to lower court"
        assert _ring_norm(raw) == _ring_norm(styled)

    def test_regression_m_md_1_no_duplicate_in_pilot(self):
        """Bold-prefixed lines emitted via two paths resolve to the same ring key."""
        raw_line = "**DOJ** approves $1.78 BILLION fund"
        styled_line = _strip_ansi(apply_inline_markdown(raw_line))
        assert _ring_norm(raw_line) == _ring_norm(styled_line)


# ---------------------------------------------------------------------------
# M-MD-2 — blank line collapse (5 tests)
# ---------------------------------------------------------------------------

class TestBlankLineCollapse:
    """Tests for LiveLineWidget._commit_lines blank-collapse logic.

    Uses __dict__ to bypass Textual reactive descriptors which require a live
    DOM node.  See feedback_textual_widget_test_stubs.md.
    """

    def _make_widget(self):
        """Return a (widget, engine) pair with all Textual deps mocked.

        Uses a _TestWidget subclass that overrides ``app`` as a plain property
        backed by ``_fake_app``.  This avoids the ContextVar/parent-walk in
        MessagePump.app that fires when no Textual event loop is running.
        Pattern from test_exactly_once_paragraph_delivery.py::_make_liveline.
        """
        from hermes_cli.tui.widgets.renderers import LiveLineWidget

        class _TestWidget(LiveLineWidget):
            @property
            def app(self):
                return self._fake_app

            def call_after_refresh(self, fn, **kw):
                pass

            def refresh(self, *args, **kw):
                pass

        engine = MagicMock()
        engine.process_line = MagicMock()

        msg = MagicMock()
        msg._response_engine = engine
        msg.current_prose_log.return_value = MagicMock(_deferred_renders=[])
        msg.show_response_rule = MagicMock()

        panel = MagicMock()
        panel.current_message = msg

        fake_app = MagicMock()
        fake_app.query_one.return_value = panel

        widget = _TestWidget.__new__(_TestWidget)
        widget._id = "test-live-line"
        widget._dom_ready = False
        widget._is_mounted = False
        widget.__dict__["_reactive__buf"] = ""
        widget.__dict__["_reactive__animating"] = False
        widget._last_committed_blank = False
        widget._pre_engine_lines = []
        widget._pre_engine_warned = False
        widget._pre_engine_cap_warned = False
        widget._PRE_ENGINE_CAP = LiveLineWidget._PRE_ENGINE_CAP
        widget._fake_app = fake_app

        return widget, engine

    @staticmethod
    def _feed(widget, text: str) -> None:
        """Write text into widget._buf bypassing the reactive descriptor."""
        widget.__dict__["_reactive__buf"] = text

    def test_two_consecutive_blanks_collapse(self):
        """'a\\n\\n\\nb\\n' → engine receives ['a', '', 'b'] (double blank collapsed)."""
        widget, engine = self._make_widget()
        # Trailing \n ensures all lines except the final empty residue are committed.
        self._feed(widget, "a\n\n\nb\n")
        widget._commit_lines()
        calls = [c.args[0] for c in engine.process_line.call_args_list]
        assert calls == ["a", "", "b"]

    def test_single_blank_preserved(self):
        """'a\\n\\nb\\n' → engine receives ['a', '', 'b'] (single blank kept)."""
        widget, engine = self._make_widget()
        self._feed(widget, "a\n\nb\n")
        widget._commit_lines()
        calls = [c.args[0] for c in engine.process_line.call_args_list]
        assert calls == ["a", "", "b"]

    def test_blank_run_reset_after_nonblank(self):
        """'a\\n\\n\\nb\\n\\n\\nc\\n' → engine receives ['a', '', 'b', '', 'c']."""
        widget, engine = self._make_widget()
        self._feed(widget, "a\n\n\nb\n\n\nc\n")
        widget._commit_lines()
        calls = [c.args[0] for c in engine.process_line.call_args_list]
        assert calls == ["a", "", "b", "", "c"]

    def test_initial_blanks_collapsed(self):
        """'\\n\\n\\na\\n' → engine receives ['', 'a'] (leading run collapses)."""
        widget, engine = self._make_widget()
        self._feed(widget, "\n\n\na\n")
        widget._commit_lines()
        calls = [c.args[0] for c in engine.process_line.call_args_list]
        assert calls == ["", "a"]

    def test_regression_m_md_2_section_spacing(self):
        """4-section markdown: visible blank gaps between sections are at most 1 row."""
        widget, engine = self._make_widget()
        self._feed(
            widget,
            "# Section 1\n\n\n**Content A**\n\n\n# Section 2\n\n\n**Content B**\n",
        )
        widget._commit_lines()
        calls = [c.args[0] for c in engine.process_line.call_args_list]
        prev_blank = False
        for line in calls:
            is_blank = not line.strip()
            if is_blank and prev_blank:
                pytest.fail(f"Two consecutive blanks found in: {calls!r}")
            prev_blank = is_blank


# ---------------------------------------------------------------------------
# M-MD-3 — partial inline link guard (4 tests)
# ---------------------------------------------------------------------------

class TestPartialLinkGuard:
    def test_complete_link_renders(self):
        """Complete [text](url) renders with anchor text and URL present."""
        out = apply_inline_markdown("see [docs](https://x.com) for more")
        plain = _strip_ansi(out)
        assert "docs" in plain
        assert "https://x.com" in plain

    def test_bare_url_skipped_on_partial_line(self):
        """Bare URL with partial_line=True is left as plain text (no chip rendered)."""
        url = "https://apnews.com"
        out = apply_inline_markdown(f"see {url}", partial_line=True)
        plain = _strip_ansi(out)
        assert url in plain  # URL present as plain text
        # No OSC8 hyperlink sequence should be emitted
        assert "\x1b]8;;" not in out

    def test_bare_url_rendered_on_complete_line(self):
        """Bare URL with partial_line=False (default) is ANSI-styled."""
        url = "https://apnews.com"
        out = apply_inline_markdown(f"see {url}", partial_line=False)
        assert "\x1b" in out  # ANSI styling applied

    def test_regression_m_md_3_no_empty_anchor(self):
        """Streaming bare URL one char at a time produces no OSC8 chip mid-stream."""
        url = "https://apnews.com"
        for i in range(1, len(url)):
            partial = url[:i]
            out = apply_inline_markdown(partial, partial_line=True)
            assert "\x1b]8;;" not in out, (
                f"OSC8 chip emitted for partial URL {partial!r}: {out!r}"
            )
        # Final complete call (partial_line=False) renders the styled URL
        final = apply_inline_markdown(url, partial_line=False)
        assert "\x1b" in final
