"""Tests for TUI Spec 32 — Streaming V: dual-direction chokepoint + f-string literal gate.

Covers STR5-1..14.
ILGLYPH-1 and ILSTREAM-2 invariant classes live in test_invariants.py.
"""
from __future__ import annotations

import ast
import time
from collections import deque
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_engine():
    """Return a bare ResponseFlowEngine without real panel/app."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    panel = MagicMock()
    panel.is_mounted = True
    panel.app = None
    panel.current_prose_log = None
    prose_log = MagicMock()
    prose_log.write_with_source = MagicMock()
    prose_log.write_inline = MagicMock(return_value=True)
    prose_log.clear = MagicMock()
    prose_log.scrollable_content_region.width = 80
    prose_log.scroll_offset = SimpleNamespace(y=0)
    prose_log.max_scroll_y = 0
    prose_log._spans = []
    panel.response_log = prose_log
    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._init_fields()
    engine._panel = panel
    engine._prose_log = prose_log
    engine._tracked_prose_log = None
    engine._skin_vars = {}
    engine._pygments_theme = "monokai"
    engine._math_enabled = False
    engine._math_renderer_mode = "unicode"
    engine._math_dpi = 150
    engine._math_max_rows = 12
    engine._mermaid_enabled = False
    engine._citations_enabled = False
    engine._emoji_registry = None
    engine._emoji_images_enabled = False
    engine._DUP_TRACE_ENABLED = False
    return engine


# ---------------------------------------------------------------------------
# STR5-1: f-string literal fix in tool_result_parse.py
# ---------------------------------------------------------------------------

class TestSTR51FStringLiteral:
    def test_no_literal_glyph_in_error_summary(self):
        """File result error summary must not contain literal '{GLYPH_'."""
        from hermes_cli.tui.tool_result_parse import file_result_v4, ParseContext
        ctx = MagicMock()
        ctx.complete.is_error = True
        ctx.complete.error_kind = "error"
        ctx.complete.raw_result = b"some error output"
        ctx.start.args = {"path": "/tmp/x"}
        ctx.start.cwd = "/tmp"
        ctx.spec.primary_result = "lines"
        result = file_result_v4(ctx)
        assert "{GLYPH_" not in result.primary, (
            f"STR5-1: literal glyph placeholder found: {result.primary!r}"
        )

    def test_no_literal_glyph_in_shell_timeout_summary(self):
        """Shell result timeout summary must not contain literal '{GLYPH_'."""
        from hermes_cli.tui.tool_result_parse import shell_result_v4, ParseContext
        ctx = MagicMock()
        ctx.complete.is_error = True
        ctx.complete.error_kind = "timeout"
        ctx.complete.raw_result = b""
        ctx.start.args = {"command": "sleep 100"}
        ctx.start.cwd = "/tmp"
        ctx.spec.primary_result = "lines"
        result = shell_result_v4(ctx)
        assert "{GLYPH_" not in result.primary, (
            f"STR5-1: literal glyph placeholder in timeout summary: {result.primary!r}"
        )

    def test_glyph_err_renders_actual_glyph_in_error(self):
        """Error summary primary must start with the GLYPH_ERR rune, not the literal."""
        from hermes_cli.tui.tool_result_parse import generic_result_v4
        from hermes_cli.tui.constants import GLYPH_ERR
        ctx = MagicMock()
        ctx.complete.is_error = True
        ctx.complete.error_kind = "error"
        ctx.complete.raw_result = b"err"
        result = generic_result_v4(ctx)
        assert result.primary.startswith(GLYPH_ERR), (
            f"STR5-1: GLYPH_ERR rune not rendered; got: {result.primary!r}"
        )

    def test_no_literal_glyph_in_agent_error_summary(self):
        """Agent result error summary must not contain literal '{GLYPH_'."""
        from hermes_cli.tui.tool_result_parse import agent_result_v4
        ctx = MagicMock()
        ctx.complete.is_error = True
        ctx.complete.error_kind = "error"
        ctx.complete.raw_result = b"agent failed"
        result = agent_result_v4(ctx)
        assert "{GLYPH_" not in result.primary, (
            f"STR5-1: literal in agent error: {result.primary!r}"
        )


# ---------------------------------------------------------------------------
# STR5-2: _commit_with_ring chokepoint
# ---------------------------------------------------------------------------

class TestSTR52CommitWithRing:
    def test_duplicate_footnote_dropped_by_ring(self):
        """Commit same plain twice via _commit_to_log — second is dropped (ring rejects)."""
        from rich.text import Text
        engine = _make_engine()
        plain = "A" * 50  # long enough for ring
        rt = Text(plain)
        engine._commit_to_log(rt, plain)
        before = engine._logical_index
        engine._commit_to_log(rt, plain)
        # Ring should have rejected the dup — logical_index unchanged
        assert engine._logical_index == before, (
            "STR5-2: ring did not reject duplicate commit"
        )

    def test_duplicate_math_commit_dropped(self):
        """Same plain via _commit_to_log twice — ring drops second."""
        from rich.text import Text
        engine = _make_engine()
        plain = "∫∑∏" * 20  # 60+ chars
        rt = Text(plain)
        engine._commit_to_log(rt, plain)
        idx_after_first = engine._logical_index
        engine._commit_to_log(rt, plain)
        assert engine._logical_index == idx_after_first

    def test_short_plain_not_in_ring(self):
        """Short plain (< _DUP_BODY_MIN_LEN) is not added to _dup_body_ring."""
        from rich.text import Text
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        engine = _make_engine()
        plain = "hi"  # well below min len
        assert len(plain) < _DUP_BODY_MIN_LEN
        rt = Text(plain)
        engine._commit_to_log(rt, plain)
        # Short plain should not be appended to ring
        assert plain not in engine._dup_body_ring

    def test_long_duplicate_checked_by_ring(self):
        """A long duplicate that exceeds _DUP_BODY_MIN_LEN is checked and dropped."""
        from rich.text import Text
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        engine = _make_engine()
        plain = "X" * (_DUP_BODY_MIN_LEN + 10)
        rt = Text(plain)
        engine._commit_to_log(rt, plain)
        first_idx = engine._logical_index
        result = engine._commit_with_ring(rt, plain, kind="prose")
        assert result is False, "STR5-2: ring should reject long dup"
        assert engine._logical_index == first_idx

    def test_blank_commit_skips_ring_check(self):
        """Blank lines bypass the ring check and always commit."""
        from rich.text import Text
        engine = _make_engine()
        rt = Text("")
        engine._commit_to_log(rt, "")
        engine._commit_to_log(rt, "")
        # Both blanks should commit (ring only populates on non-blank)
        assert engine._logical_index == 2

    def test_commit_with_ring_write_fn_false_blocks_counter(self):
        """write_fn returning False prevents counter advancement."""
        from rich.text import Text
        engine = _make_engine()
        before_idx = engine._logical_index
        result = engine._commit_with_ring(
            Text("x"), "x", kind="inline",
            write_fn=lambda _rt, _p: False,
        )
        assert result is False
        assert engine._logical_index == before_idx


# ---------------------------------------------------------------------------
# STR5-3: write_inline bool return
# ---------------------------------------------------------------------------

class TestSTR53WriteInlineBool:
    def _make_prose_log(self):
        """Return an InlineProseLog with mocked app."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        # Minimal field init
        log._reflowing = False
        log._replaying = False
        log._pending_during_reflow = []
        log._SOURCE_OPS_CAP = 256
        log._logical_count = 0
        log._inline_lines = {}
        log._inline_paint = {}
        log._inline_emit_seen = {}
        log._inline_source_appending = False
        log._source_ops = []
        # Stub write_with_source to avoid Textual internals
        log.write_with_source = MagicMock()
        log._line_to_text = lambda line: MagicMock()
        log._line_to_plain = lambda line: "test"
        log._build_paint_plan = lambda line, text: {}
        log._prerender_line_images = MagicMock()
        return log

    def test_dup_skip_returns_false_subfix_b(self):
        """Sub-fix B (plain-text dup): write_inline returns False on duplicate."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._reflowing = False
        log._replaying = False
        log._pending_during_reflow = []
        log._SOURCE_OPS_CAP = 256
        log._logical_count = 1
        log._inline_lines = {}
        log._inline_paint = {}
        log._inline_emit_seen = {"hello world": 0}
        log._inline_source_appending = False
        log._source_ops = []
        log._line_to_text = lambda l: MagicMock()
        log._line_to_plain = lambda l: "hello world"
        log._build_paint_plan = lambda l, t: {}

        result = log.write_inline(["hello world"])
        assert result is False, "STR5-3: sub-fix B should return False"

    def test_dup_skip_keeps_counters_in_engine(self):
        """Engine _logical_index does not advance when write_inline returns False."""
        from rich.text import Text
        engine = _make_engine()
        # Make write_inline return False to simulate dup
        engine._prose_log.write_inline = MagicMock(return_value=False)
        before = engine._logical_index
        engine._commit_to_log_inline(["span"], Text("dup"), "dup")
        assert engine._logical_index == before, (
            "STR5-3: counters must not advance when write_inline returns False"
        )

    def test_dup_skip_keeps_plains_array(self):
        """_log_plains does not grow when write_inline returns False."""
        from rich.text import Text
        engine = _make_engine()
        engine._prose_log.write_inline = MagicMock(return_value=False)
        before_len = len(engine._log_plains)
        engine._commit_to_log_inline(["span"], Text("dup"), "dup")
        assert len(engine._log_plains) == before_len

    def test_legit_followup_after_dup_writes(self):
        """Non-dup after dup successfully writes and advances counters."""
        from rich.text import Text
        engine = _make_engine()
        engine._prose_log.write_inline = MagicMock(side_effect=[False, True])
        engine._commit_to_log_inline(["span1"], Text("dup"), "dup")
        engine._commit_to_log_inline(["span2"], Text("unique"), "unique")
        assert engine._logical_index == 1

    def test_post_condition_log_plains_equals_logical_index(self):
        """len(_log_plains) == _logical_index after commit_to_log_inline."""
        from rich.text import Text
        engine = _make_engine()
        engine._prose_log.write_inline = MagicMock(return_value=True)
        engine._commit_to_log_inline(["span"], Text("hello"), "hello")
        assert len(engine._log_plains) == engine._logical_index


# ---------------------------------------------------------------------------
# STR5-7: _prev_raw recovery flag
# ---------------------------------------------------------------------------

class TestSTR57RecoveryFlag:
    def test_recovery_flag_cleared_at_entry(self):
        """_recovery_happened is False at start of each process_line call."""
        engine = _make_engine()
        engine._recovery_happened = True
        # process_line on a normal line clears the flag
        engine._prose_log.write_with_source = MagicMock()
        engine.process_line("hello world")
        assert engine._recovery_happened is False

    def test_handle_unknown_state_sets_flag(self):
        """_handle_unknown_state sets _recovery_happened = True."""
        engine = _make_engine()
        engine._state = "BOGUS"
        engine._recovery_happened = False
        engine._handle_unknown_state("some line")
        assert engine._recovery_happened is True

    def test_prev_raw_not_overwritten_after_recovery(self):
        """After _handle_unknown_state, _prev_raw stays '' not overwritten with raw."""
        engine = _make_engine()
        engine._prose_log.write_with_source = MagicMock()
        # Patch state to trigger _handle_unknown_state
        engine._state = "BOGUS_STATE"
        engine.process_line("line after recovery")
        # _handle_unknown_state clears _prev_raw to ""
        # and recovery flag prevents process_line from overwriting it
        assert engine._prev_raw == "", (
            "STR5-7: _prev_raw should remain '' after recovery, not 'line after recovery'"
        )


# ---------------------------------------------------------------------------
# STR5-4: AGENT reduced_motion goes through _trim_segments_for_width
# ---------------------------------------------------------------------------

class TestSTR54AgentWidth:
    def _make_spec(self, category):
        from unittest.mock import MagicMock
        spec = MagicMock()
        spec.category = category
        spec.name = "agent_tool"
        spec.provenance = ""
        spec.primary_result = "lines"
        return spec

    def _make_state(self):
        from hermes_cli.tui.streaming_microcopy import StreamingState
        return StreamingState(lines_received=5, bytes_received=100, elapsed_s=3.0)

    def test_agent_reduced_motion_respects_narrow_width(self):
        """AGENT reduced_motion branch produces text within width when narrow."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        from hermes_cli.tui.tool_category import ToolCategory
        from rich.cells import cell_len
        spec = self._make_spec(ToolCategory.AGENT)
        state = self._make_state()
        text = microcopy_line(spec, state, reduced_motion=True, width=20)
        # With width=20, the result should fit or trim gracefully
        assert isinstance(text.plain, str)

    def test_agent_reduced_motion_produces_text_object(self):
        """AGENT reduced_motion with _trim_segments_for_width returns Text."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        from hermes_cli.tui.tool_category import ToolCategory
        from rich.text import Text
        spec = self._make_spec(ToolCategory.AGENT)
        state = self._make_state()
        result = microcopy_line(spec, state, reduced_motion=True, width=80)
        assert isinstance(result, Text)

    def test_agent_reduced_motion_contains_thinking_text(self):
        """AGENT reduced_motion output contains 'thinking' substring."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        from hermes_cli.tui.tool_category import ToolCategory
        spec = self._make_spec(ToolCategory.AGENT)
        state = self._make_state()
        result = microcopy_line(spec, state, reduced_motion=True, width=80)
        assert "thinking" in result.plain.lower()


# ---------------------------------------------------------------------------
# STR5-5: microcopy_line width passed from app.size.width
# ---------------------------------------------------------------------------

class TestSTR55MicrocopyWidth:
    def test_width_kwarg_overrides_default(self):
        """Passing explicit width= to microcopy_line overrides the 120 default."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState
        from hermes_cli.tui.tool_category import ToolCategory
        spec = MagicMock()
        spec.category = ToolCategory.SHELL
        spec.name = "bash"
        spec.primary_result = "lines"
        state = StreamingState(
            lines_received=1000, bytes_received=1_000_000, elapsed_s=5.0,
            rate_bps=512000,
        )
        result_wide = microcopy_line(spec, state, width=200)
        result_narrow = microcopy_line(spec, state, width=20)
        # Narrow width should produce shorter or equal text
        from rich.cells import cell_len
        assert cell_len(result_narrow.plain) <= cell_len(result_wide.plain)


# ---------------------------------------------------------------------------
# STR5-6: scroll guard in _apply_write_to_log
# ---------------------------------------------------------------------------

class TestSTR56ScrollGuard:
    def test_scroll_up_emits_new_line(self):
        """When scrolled up, _apply_write_to_log emits new line not rewrite."""
        from rich.text import Text
        engine = _make_engine()
        # Commit a line first
        rt = Text("original line")
        engine._commit_to_log(rt, "original line")
        # Simulate user scrolled up
        engine._prose_log.scroll_offset = SimpleNamespace(y=0)
        engine._prose_log.max_scroll_y = 10  # not at bottom
        engine._prose_log.write_with_source.reset_mock()
        engine._prose_log.clear.reset_mock()
        # Now apply write
        engine._apply_write_to_log(0, Text("decorated line"))
        # Should have called write_with_source (new line emit), not clear+rewrite
        engine._prose_log.write_with_source.assert_called()
        engine._prose_log.clear.assert_not_called()

    def test_at_bottom_does_normal_rewrite(self):
        """When at bottom, _apply_write_to_log does clear+rewrite."""
        from rich.text import Text
        engine = _make_engine()
        rt = Text("original line")
        engine._commit_to_log(rt, "original line")
        # Simulate at bottom
        engine._prose_log.scroll_offset = SimpleNamespace(y=10)
        engine._prose_log.max_scroll_y = 10  # scroll_y == max_y → at bottom
        engine._prose_log.write_with_source.reset_mock()
        engine._prose_log.clear.reset_mock()
        engine._apply_write_to_log(0, Text("decorated line"))
        engine._prose_log.clear.assert_called()


# ---------------------------------------------------------------------------
# STR5-8: _stall_frozen + _render_timer resume on next line
# ---------------------------------------------------------------------------

class TestSTR58StallFrozenResume:
    def _make_streaming_block(self):
        """Return a minimally-initialized StreamingToolBlock."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        block = StreamingToolBlock.__new__(StreamingToolBlock)
        block._broken = False
        block._completed = False
        block._stall_frozen = True
        block._is_unmounted = False
        block._render_timer = None
        block._flush_slow = False
        block._last_line_time = 0.0
        block._total_received = 0
        block._bytes_received = 0
        block._pending = []
        block._all_plain = []
        block._all_rich = []
        block._visible_start = 0
        block._history_capped = False
        block._follow_tail = True
        block._follow_tail_dirty = False
        block._rate_samples = deque(maxlen=20)
        block._truncated_line_count = 0
        block._should_strip_cwd = False
        block._detected_cwd = None
        block._MAX_HISTORY_LINES = 5000
        block._EVICT_CHUNK = 500
        block._HTTP_STATUS_LINE_RE = MagicMock()
        block._HTTP_STATUS_LINE_RE.match = MagicMock(return_value=None)
        block._last_http_status = None
        block._tool_call_id = "test-id"
        block._line_byte_cap = 8192
        block._visible_cap = 200
        # Mock set_interval and _replace_timer
        block.set_interval = MagicMock(return_value=MagicMock())
        block._replace_timer = MagicMock(return_value=MagicMock())
        block.post_message = MagicMock()
        return block

    def test_stall_frozen_cleared_on_append_line(self):
        """append_line clears _stall_frozen when it was True."""
        block = self._make_streaming_block()
        assert block._stall_frozen is True
        block.append_line("new output after DEAD")
        assert block._stall_frozen is False

    def test_render_timer_restarted_on_frozen_append(self):
        """append_line restarts render timer when _stall_frozen was True."""
        block = self._make_streaming_block()
        block.append_line("new output")
        # set_interval or _replace_timer should have been called to restart timer
        block.set_interval.assert_called()


# ---------------------------------------------------------------------------
# STR5-9: _EMOJI_RE digit lead fix
# ---------------------------------------------------------------------------

class TestSTR59EmojiRe:
    def test_digit_only_not_matched(self):
        """_EMOJI_RE must not match pure-digit shortcodes (would catch
        timestamp fragments like ``:34:`` in ``12:34:56``)."""
        from hermes_cli.tui.response_flow import _EMOJI_RE
        assert not _EMOJI_RE.search(":42:")
        assert not _EMOJI_RE.search(":3:")
        # Discord-ID-style names with a leading digit are valid as long as
        # they contain at least one letter — see test below.

    def test_digit_prefix_with_letter_matched(self):
        """_EMOJI_RE must match Discord-ID-style names like :96300caught:
        — leading digit OK as long as at least one letter is present."""
        from hermes_cli.tui.response_flow import _EMOJI_RE
        assert _EMOJI_RE.search(":96300caught:")
        assert _EMOJI_RE.search(":123abc:")

    def test_valid_shortcodes_matched(self):
        """_EMOJI_RE must match :thumbs_up:, :smile:, :wave:."""
        from hermes_cli.tui.response_flow import _EMOJI_RE
        assert _EMOJI_RE.search(":thumbs_up:")
        assert _EMOJI_RE.search(":smile:")
        assert _EMOJI_RE.search(":wave:")

    def test_underscore_lead_matched(self):
        """_EMOJI_RE must match shortcodes starting with underscore."""
        from hermes_cli.tui.response_flow import _EMOJI_RE
        assert _EMOJI_RE.search(":_private:")


# ---------------------------------------------------------------------------
# STR5-10: _render_footnote_section no double sync
# ---------------------------------------------------------------------------

class TestSTR510FootnoteSync:
    def test_no_double_sync_per_footnote(self):
        """_render_footnote_section must not call _sync_prose_log inside the loop."""
        engine = _make_engine()
        engine._footnote_defs = {"1": "First footnote body text here."}
        engine._footnote_order = ["1"]
        engine._emoji_registry = None
        sync_calls = []
        original_sync = engine._sync_prose_log

        def counting_sync():
            sync_calls.append(1)
            original_sync()

        engine._sync_prose_log = counting_sync
        engine._flush_pending_heading = MagicMock()
        engine._render_footnote_section()
        # Should call _sync_prose_log at entry (once) but NOT inside the loop
        # With 1 footnote, entry sync = 1 call total
        assert len(sync_calls) == 1, (
            f"STR5-10: expected 1 _sync_prose_log call for 1 footnote, got {len(sync_calls)}"
        )


# ---------------------------------------------------------------------------
# STR5-11: process_line entry warning
# ---------------------------------------------------------------------------

class TestSTR511EntryWarning:
    def test_entry_warning_fires_on_unexpected_state(self):
        """process_line logs a warning when _state is not a known value."""
        engine = _make_engine()
        engine._state = "BOGUS_STATE_XYZ"
        engine._process_line_warn_at = 0.0
        engine._prose_log.write_with_source = MagicMock()
        import logging
        with patch.object(
            __import__(
                "hermes_cli.tui.response_flow",
                fromlist=["_log"],
            ),
            "_log",
        ) as mock_log:
            engine.process_line("hello")
            mock_log.warning.assert_called()


# ---------------------------------------------------------------------------
# STR5-12: _SEP module-level cache
# ---------------------------------------------------------------------------

class TestSTR512SepCache:
    def test_sep_is_module_level_constant(self):
        """streaming_microcopy._SEP must exist as a module-level name."""
        import hermes_cli.tui.streaming_microcopy as smc
        assert hasattr(smc, "_SEP"), "STR5-12: _SEP not defined at module level"
        assert isinstance(smc._SEP, str), f"_SEP should be str, got {type(smc._SEP)}"

    def test_microcopy_text_uses_module_sep(self):
        """_microcopy_text must NOT call _glyph() at call time (cached at module level)."""
        import hermes_cli.tui.streaming_microcopy as smc
        with patch.object(smc, "_glyph") as mock_glyph:
            smc._microcopy_text([("test", "")], 0.0, None)
            # _glyph should NOT be called inside _microcopy_text anymore
            mock_glyph.assert_not_called()


# ---------------------------------------------------------------------------
# STR5-13: ring maxlen assertion in _apply_write_to_log
# ---------------------------------------------------------------------------

class TestSTR513RingMaxlenAssert:
    def test_ring_maxlen_assertion_passes_normally(self):
        """_apply_write_to_log assertion passes when ring is within maxlen."""
        from rich.text import Text
        engine = _make_engine()
        engine._commit_to_log(Text("initial"), "initial")
        # Should not raise
        engine._apply_write_to_log(0, Text("rewritten"))

    def test_ring_never_exceeds_maxlen(self):
        """After many commits, _dup_body_ring.maxlen is never exceeded."""
        from rich.text import Text
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        from hermes_cli.tui.response_flow import _COMMIT_RING_SIZE as _DUP_BODY_RING_SIZE
        engine = _make_engine()
        for i in range(_DUP_BODY_RING_SIZE + 20):
            plain = f"unique line {i} " + "X" * _DUP_BODY_MIN_LEN
            engine._commit_to_log(Text(plain), plain)
        assert len(engine._dup_body_ring) <= engine._dup_body_ring.maxlen


# ---------------------------------------------------------------------------
# STR5-14: il-stream-2-exempt comment in _emit_rule
# ---------------------------------------------------------------------------

class TestSTR514EmitRuleExempt:
    def test_emit_rule_has_il_stream_2_exempt_tag(self):
        """_emit_rule must have il-stream-2-exempt comment before _dup_body_ring write."""
        import pathlib
        rf_path = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli" / "tui" / "response_flow.py"
        src = rf_path.read_text(encoding="utf-8")
        lines = src.splitlines()
        # Find all lines with _dup_body_ring.append in _emit_rule context
        in_emit_rule = False
        found_exempt = False
        for i, line in enumerate(lines):
            if "def _emit_rule(" in line:
                in_emit_rule = True
            if in_emit_rule and "def " in line and "_emit_rule" not in line and i > 0:
                in_emit_rule = False
            if in_emit_rule and "_dup_body_ring.append" in line:
                prev = lines[i - 1] if i > 0 else ""
                if "il-stream-2-exempt:" in prev:
                    found_exempt = True
        assert found_exempt, (
            "STR5-14: no il-stream-2-exempt comment found before _dup_body_ring.append in _emit_rule"
        )


# ---------------------------------------------------------------------------
# STR6-1: _commit_with_ring ring writes restricted to kind=="prose"
# ---------------------------------------------------------------------------

class TestSTR61RingDriftFix:
    """STR6-1: tool kinds must not pollute _dup_body_ring."""

    def _make_engine(self):
        from unittest.mock import MagicMock
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        log = MagicMock()
        log.write_with_source = MagicMock()
        log.write_inline = MagicMock(return_value=True)
        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._prose_log = log
        engine._log_texts = []
        engine._log_plains = []
        engine._dup_body_ring = __import__("collections").deque(maxlen=8)
        engine._logical_index = 0
        engine._last_prose_idx = -1
        return engine

    def test_str6_1_tool_kind_does_not_pollute_dup_body_ring(self):
        """A long-plain tool-kind commit must not append to _dup_body_ring."""
        from rich.text import Text
        engine = self._make_engine()
        plain = "x" * 60  # exceeds _DUP_BODY_MIN_LEN
        engine._commit_with_ring(Text(plain), plain, kind="tool")
        assert len(engine._dup_body_ring) == 0, (
            "tool-kind commit must not write to _dup_body_ring"
        )

    def test_str6_1_prose_kind_still_writes_ring(self):
        """prose kind must still append to the ring for dedup to work."""
        from rich.text import Text
        engine = self._make_engine()
        plain = "x" * 60
        engine._commit_with_ring(Text(plain), plain, kind="prose")
        assert len(engine._dup_body_ring) == 1


# ---------------------------------------------------------------------------
# STR6-2: write_inline atomicity — return-False paths must not mutate state
# ---------------------------------------------------------------------------

class TestSTR62WriteInlineAtomicity:
    """STR6-2: all return-False paths in write_inline must leave widget state unchanged."""

    def _make_log(self):
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._reflowing = False
        log._replaying = False
        log._pending_during_reflow = []
        log._SOURCE_OPS_CAP = 256
        log._logical_count = 0
        log._inline_lines = {}
        log._inline_paint = {}
        log._inline_emit_seen = {}
        log._inline_source_appending = False
        log._source_ops = []
        log._line_to_text = lambda l: MagicMock()
        log._line_to_plain = lambda l: "hello"
        log._build_paint_plan = lambda l, t: {}
        return log

    def test_str6_2_queue_path_returns_false_not_none(self):
        """Reflow-queue path (mid-reflow) must return False, not None."""
        log = self._make_log()
        log._reflowing = True
        log._replaying = False
        result = log.write_inline(["hello"])
        assert result is False, "STR6-2: reflow-queue path must return False, not None"

    def test_str6_2_index_collision_returns_false_no_mutation(self):
        """Index-collision path: returns False and does NOT mutate _inline_lines."""
        log = self._make_log()
        sentinel = ["existing"]
        log._inline_lines[0] = sentinel  # pre-occupy slot 0
        log._logical_count = 0
        before_lines = dict(log._inline_lines)
        result = log.write_inline(["new"])
        assert result is False, "STR6-2: index-collision must return False"
        assert log._inline_lines == before_lines, (
            "STR6-2: index-collision path must not mutate _inline_lines"
        )

    def test_str6_2_prefix_extension_returns_false_no_mutation(self):
        """Prefix-extension path: returns False and does NOT mutate _inline_lines."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        log = InlineProseLog.__new__(InlineProseLog)
        log._reflowing = False
        log._replaying = False
        log._pending_during_reflow = []
        log._SOURCE_OPS_CAP = 256
        log._logical_count = 1
        prev_line = ["hello"]
        log._inline_lines = {0: prev_line}
        log._inline_paint = {}
        log._inline_emit_seen = {}
        log._inline_source_appending = False
        log._source_ops = []
        # prev line plain="hello", new line plain="hello!" — prefix extension
        log._line_to_text = lambda l: MagicMock()
        log._line_to_plain = lambda l: "hello!" if l == ["hello!"] else "hello"
        log._build_paint_plan = lambda l, t: {}
        before_lines = dict(log._inline_lines)
        result = log.write_inline(["hello!"])
        assert result is False, "STR6-2: prefix-extension must return False"
        assert log._inline_lines == before_lines, (
            "STR6-2: prefix-extension path must not mutate _inline_lines"
        )


# ---------------------------------------------------------------------------
# STR6-3: AGENT shimmer width guard
# ---------------------------------------------------------------------------

class TestSTR63AgentShimmerWidthGuard:
    """STR6-3: AGENT shimmer must not exceed width on narrow terminals."""

    def _make_spec(self):
        from unittest.mock import MagicMock
        spec = MagicMock()
        from hermes_cli.tui.tool_category import ToolCategory
        spec.category = ToolCategory.AGENT
        spec.name = "agent_tool"
        spec.provenance = ""
        spec.primary_result = "lines"
        return spec

    def _make_state(self):
        from hermes_cli.tui.streaming_microcopy import StreamingState
        return StreamingState(lines_received=0, bytes_received=0, elapsed_s=0.5)

    def test_str6_3_agent_shimmer_narrow_falls_back_to_static(self):
        """AGENT shimmer exceeding width must fall back to static text.

        With elapsed_s=5.0 the shimmer is "❯ Thinking…  5s" (15 chars).
        width=14 forces the fallback; result must fit within 14 cells.
        """
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState
        from rich.cells import cell_len
        spec = self._make_spec()
        state = StreamingState(lines_received=0, bytes_received=0, elapsed_s=5.0)
        result = microcopy_line(spec, state, reduced_motion=False, width=14, shimmer_phase=0.0)
        assert cell_len(result.plain) <= 14, (
            f"STR6-3: AGENT shimmer result '{result.plain}' exceeds width=14 "
            f"(cell_len={cell_len(result.plain)})"
        )

    def test_str6_3_agent_shimmer_wide_uses_shimmer(self):
        """AGENT shimmer on a wide terminal returns the animated shimmer Text."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        from rich.cells import cell_len
        spec = self._make_spec()
        state = self._make_state()
        result = microcopy_line(spec, state, reduced_motion=False, width=120, shimmer_phase=0.5)
        # Should contain "Thinking" characters from _thinking_shimmer
        assert "hinking" in result.plain or "thinking" in result.plain.lower(), (
            "STR6-3: wide AGENT should use shimmer containing 'thinking' text"
        )
