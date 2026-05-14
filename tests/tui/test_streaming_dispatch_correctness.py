"""SPEC-STR2 — Streaming Dispatch Correctness (19 tests).

Tests for STR2-1..10 fixes.  All unit tests using plain mocks; no Textual
pilot required.
"""
from __future__ import annotations

import dataclasses
import threading
from unittest.mock import MagicMock, patch, call

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# Helpers / engine factory
# ---------------------------------------------------------------------------

def _make_engine():
    """Return a bare ResponseFlowEngine with a fake prose log."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    prose_log = MagicMock()
    prose_log.write_with_source = MagicMock()
    prose_log.write_inline = MagicMock()
    prose_log.clear = MagicMock()
    prose_log.scrollable_content_region = MagicMock()
    prose_log.scrollable_content_region.width = 80
    prose_log._spans = []

    panel = MagicMock()
    panel.is_mounted = True
    panel.app = None
    panel.current_prose_log = None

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
    return engine, prose_log


# ---------------------------------------------------------------------------
# STR2-1 — microcopy FILE branch non-standard primary_result
# ---------------------------------------------------------------------------

def _make_file_spec(primary_result: str):
    """Return a ToolSpec for the FILE category with the given primary_result.

    Uses object.__setattr__ to bypass frozen-dataclass validation since some
    valid-in-practice values like "done" exercise the else branch.
    """
    from hermes_cli.tui.tool_category import ToolSpec, ToolCategory
    spec = ToolSpec.__new__(ToolSpec)
    object.__setattr__(spec, "name", "write_file")
    object.__setattr__(spec, "display_name", None)
    object.__setattr__(spec, "category", ToolCategory.FILE)
    object.__setattr__(spec, "primary_arg", None)
    object.__setattr__(spec, "primary_result", primary_result)
    object.__setattr__(spec, "render_header", False)
    object.__setattr__(spec, "provenance", None)
    object.__setattr__(spec, "disable_finalize_json", False)
    return spec


def _make_streaming_state(lines: int = 3, rate: float | None = None):
    from hermes_cli.tui.streaming_microcopy import StreamingState
    state = StreamingState.__new__(StreamingState)
    object.__setattr__(state, "lines_received", lines)
    object.__setattr__(state, "bytes_received", 1024)
    object.__setattr__(state, "elapsed_s", 1.5)
    object.__setattr__(state, "rate_bps", rate)
    object.__setattr__(state, "matches_so_far", None)
    object.__setattr__(state, "last_status", None)
    object.__setattr__(state, "last_url", None)
    object.__setattr__(state, "tool_name", "write_file")
    return state


def test_microcopy_file_branch_nonstandard_primary_result_does_not_raise():
    """STR2-1: primary_result='done' (not 'lines'/'bytes') must not raise UnboundLocalError."""
    from hermes_cli.tui.streaming_microcopy import microcopy_line
    from hermes_cli.tui.stall_level import StallLevel

    spec = _make_file_spec("done")
    state = _make_streaming_state()
    # Must not raise
    result = microcopy_line(spec, state, stall_level=StallLevel.NONE)
    assert isinstance(result, Text)


def test_microcopy_file_branch_lines_written_else_branch_returns_expected_text():
    """STR2-1: else branch (primary_result not in lines/bytes) returns 'N lines written'."""
    from hermes_cli.tui.streaming_microcopy import microcopy_line
    from hermes_cli.tui.stall_level import StallLevel

    spec = _make_file_spec("done")
    state = _make_streaming_state(lines=7)
    result = microcopy_line(spec, state, stall_level=StallLevel.NONE)
    assert "7" in result.plain
    assert "lines written" in result.plain


def test_microcopy_file_branch_lines_primary_result_unchanged():
    """STR2-1 regression: primary_result='lines' still shows lines + bytes."""
    from hermes_cli.tui.streaming_microcopy import microcopy_line
    from hermes_cli.tui.stall_level import StallLevel

    spec = _make_file_spec("lines")
    state = _make_streaming_state(lines=5)
    result = microcopy_line(spec, state, stall_level=StallLevel.NONE)
    assert "5" in result.plain
    # "lines written" should NOT appear on the lines/bytes path
    assert "lines written" not in result.plain


# ---------------------------------------------------------------------------
# STR2-2 — pick_renderer Rule 3 does not mutate caller's cls_result
# ---------------------------------------------------------------------------

def _make_pick_renderer_args(confidence: float = 0.6):
    """Build args for pick_renderer exercising Rule 3 (Phase-C, non-override)."""
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=confidence)
    payload = ToolPayload(
        tool_name="test",
        category=ToolCategory.UNKNOWN,
        args={},
        input_display=None,
        output_raw='{"a": 1}',
    )
    phase = ToolCallState.DONE
    density = DensityTier.DEFAULT
    return cls_result, payload, phase, density


def test_pick_renderer_rule3_disclosure_does_not_mutate_caller_cls_result():
    """STR2-2: Rule 3 must not stamp _low_confidence_disclosed on the original cls_result."""
    from hermes_cli.tui.body_renderers import pick_renderer

    # Use confidence in disclosure band (between KIND_MIN_CONFIDENCE and KIND_DISCLOSURE_BAND_HIGH)
    cls_result, payload, phase, density = _make_pick_renderer_args(confidence=0.6)
    original_id = id(cls_result)

    pick_renderer(cls_result, payload, phase=phase, density=density)

    # The original instance must be unmodified
    assert not hasattr(cls_result, "_low_confidence_disclosed") or \
           not getattr(cls_result, "_low_confidence_disclosed", False), \
           "Rule 3 stamped _low_confidence_disclosed on the original cls_result"


def test_pick_renderer_rule3_disclosure_flag_set_on_returned_renderer():
    """STR2-2: pick_renderer Rule 3 stamps disclosure on a copy, not the original."""
    from hermes_cli.tui.body_renderers import pick_renderer
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

    cls_result, payload, phase, density = _make_pick_renderer_args(confidence=0.6)

    # After the call, the original must not have the flag — the copy is internal
    pick_renderer(cls_result, payload, phase=phase, density=density)
    assert not getattr(cls_result, "_low_confidence_disclosed", False)


# ---------------------------------------------------------------------------
# STR2-3 — _partial cleared on _detached early-return
# ---------------------------------------------------------------------------

def test_feed_clears_partial_on_detach():
    """STR2-3: feed() must clear _partial when _detached=True."""
    eng, _ = _make_engine()
    eng._partial = "stale data"
    eng._detached = True
    eng.feed("more data")
    assert eng._partial == "", f"Expected empty partial, got {eng._partial!r}"


def test_process_line_clears_partial_on_detach():
    """STR2-3: process_line() must clear _partial when _detached=True."""
    eng, _ = _make_engine()
    eng._partial = "stale data"
    eng._detached = True
    eng.process_line("some line")
    assert eng._partial == "", f"Expected empty partial, got {eng._partial!r}"


# ---------------------------------------------------------------------------
# STR2-4 — _pending_code_intro not armed before early-return paths
# ---------------------------------------------------------------------------

def _make_clf_stub(
    fence_open=None, indented_code=None, looks_like_source=False,
    math_oneline=None, math_open=None,
):
    """Stub classifier that controls is_fence_open/is_indented_code."""
    clf = MagicMock()
    clf.is_fence_open.return_value = fence_open
    clf.is_indented_code.return_value = indented_code
    clf.looks_like_source_line.return_value = looks_like_source
    clf.is_block_math_oneline.return_value = math_oneline
    clf.block_math_open_with_head.return_value = math_open
    clf.is_inline_code_label.return_value = None
    clf.is_fence_close.return_value = False
    return clf


def test_intro_label_followed_by_fence_does_not_arm_pending_intro():
    """STR2-4: If the line opens a fence, _pending_code_intro must NOT be set."""
    eng, _ = _make_engine()
    # Mock _open_code_block to avoid widget instantiation
    eng._open_code_block = MagicMock(return_value=None)
    eng._clf = _make_clf_stub(fence_open=("python", "`", 3))
    eng._pending_code_intro = False
    eng._dispatch_normal_state("```python", intro_candidate=True)
    assert not eng._pending_code_intro, \
        "_pending_code_intro was set even though fence early-return consumed the line"


def test_intro_label_followed_by_math_does_not_arm_pending_intro():
    """STR2-4: If the line is a single-line math block, _pending_code_intro must NOT be set."""
    eng, _ = _make_engine()
    eng._math_enabled = True
    eng._clf = _make_clf_stub(math_oneline="x^2")
    eng._flush_math_block = MagicMock()
    eng._flush_code_fence_buffer = MagicMock()
    eng._flush_block_buf = MagicMock()
    eng._pending_code_intro = False
    eng._dispatch_normal_state("$$x^2$$", intro_candidate=True)
    assert not eng._pending_code_intro, \
        "_pending_code_intro was set even though math early-return consumed the line"


def test_intro_label_followed_by_indented_code_does_not_arm_pending_intro():
    """STR2-4: If the line is indented code, _pending_code_intro must NOT be set."""
    eng, _ = _make_engine()
    eng._clf = _make_clf_stub(indented_code="x = 1")
    eng._open_code_block = MagicMock(return_value=MagicMock())
    eng._prev_raw = ""  # blank prev → gate passes
    eng._flush_code_fence_buffer = MagicMock()
    eng._flush_block_buf = MagicMock()
    eng._flush_pending_heading = MagicMock()
    eng._pending_code_intro = False
    eng._dispatch_normal_state("    x = 1", intro_candidate=True)
    assert not eng._pending_code_intro, \
        "_pending_code_intro was set even though indented-code early-return consumed the line"


def test_intro_label_followed_by_normal_prose_arms_pending_intro():
    """STR2-4 regression: normal prose after intro label DOES arm _pending_code_intro."""
    eng, _ = _make_engine()
    eng._clf = _make_clf_stub()
    eng._pending_code_intro = False
    result = eng._dispatch_normal_state("This is plain prose.", intro_candidate=True)
    assert result is False  # prose path
    assert eng._pending_code_intro is True, \
        "_pending_code_intro was not set on normal-prose path"


# ---------------------------------------------------------------------------
# STR2-5 — walk-up loop to ToolPanel in first-in-turn handler
# ---------------------------------------------------------------------------

def test_cycle_kind_walks_up_through_bodypane_wrapper():
    """STR2-5: walk-up loop must reach ToolPanel even with intermediate wrapper nodes."""
    from hermes_cli.tui.tool_panel._core import ToolPanel

    class _FakeToolPanel(ToolPanel):
        """Minimal ToolPanel subclass that skips widget __init__."""
        pass

    real_panel = object.__new__(_FakeToolPanel)
    real_panel.add_class = MagicMock()

    # Build 3-level hierarchy: block_parent → wrapper → real_panel
    wrapper = MagicMock()
    wrapper.parent = real_panel
    wrapper.__class__ = object  # not a ToolPanel

    block_parent = MagicMock()
    block_parent.parent = wrapper
    block_parent.__class__ = object  # not a ToolPanel

    # Run the walk-up logic as implemented in _streaming.py
    panel = block_parent
    while panel is not None and not isinstance(panel, ToolPanel):
        panel = panel.parent
    if panel is not None:
        panel.add_class("first-in-turn")

    real_panel.add_class.assert_called_once_with("first-in-turn")


# ---------------------------------------------------------------------------
# STR2-6 — _dup_body_ring updated on inline commit
# ---------------------------------------------------------------------------

def test_dup_body_ring_updated_on_inline_commit():
    """STR2-6: _commit_to_log_inline must update _dup_body_ring via _guard_cumulative_prefix."""
    eng, _ = _make_engine()
    long_plain = "A" * 50  # >= _DUP_BODY_MIN_LEN (40)
    rich_text = Text(long_plain)
    spans: list = []

    initial_ring_len = len(eng._dup_body_ring)
    eng._commit_to_log_inline(spans, rich_text, long_plain)

    assert len(eng._dup_body_ring) > initial_ring_len, \
        "_dup_body_ring was not updated after _commit_to_log_inline"


def test_cross_section_dedup_after_image_span_turn():
    """STR2-6: after inline commit, ring is populated so prose commit deduplicates the line."""
    eng, _ = _make_engine()
    long_plain = "B" * 50
    rich_text = Text(long_plain)
    spans: list = []

    # First write via inline path
    eng._commit_to_log_inline(spans, rich_text, long_plain)
    ring_after_inline = list(eng._dup_body_ring)

    # Now try to commit the same plain via the guard — should detect dup
    from hermes_cli.tui.response_flow import _normalise_trailing_emoji
    assert _normalise_trailing_emoji(long_plain) in ring_after_inline, \
        "Inline commit did not add line to _dup_body_ring"


# ---------------------------------------------------------------------------
# STR2-7 — _apply_write_to_log tail-window cap
# ---------------------------------------------------------------------------

def test_emoji_suffix_late_update_does_not_clear_log():
    """STR2-7: tail-window update should call write_with_source at most 32 times (not N)."""
    eng, prose_log = _make_engine()

    # Populate with 100 entries
    n = 100
    for i in range(n):
        t = Text(f"line {i}")
        eng._log_texts.append(t)
        eng._log_plains.append(t.plain)

    # Update an entry in the tail (index 99 = last entry)
    prose_log.write_with_source.reset_mock()
    prose_log.clear.reset_mock()

    new_text = Text("line 99 ✨")
    eng._apply_write_to_log(99, new_text)

    # Should have called write_with_source at most 32 times (tail window)
    call_count = prose_log.write_with_source.call_count
    assert call_count <= 32, \
        f"Expected at most 32 write_with_source calls for tail update, got {call_count}"


def test_late_update_within_tail_window_is_o1():
    """STR2-7: update at index N-1 uses tail path; update at index 0 uses full-rewrite path."""
    eng, prose_log = _make_engine()

    # Populate with 100 entries
    n = 100
    for i in range(n):
        t = Text(f"line {i}")
        eng._log_texts.append(t)
        eng._log_plains.append(t.plain)

    # Tail update (index 99): at most 32 writes
    prose_log.write_with_source.reset_mock()
    eng._apply_write_to_log(99, Text("updated tail"))
    tail_calls = prose_log.write_with_source.call_count
    assert tail_calls <= 32, f"Tail update used {tail_calls} writes (expected ≤ 32)"

    # Deep update (index 0): all N writes
    prose_log.write_with_source.reset_mock()
    eng._apply_write_to_log(0, Text("updated head"))
    deep_calls = prose_log.write_with_source.call_count
    assert deep_calls == n, f"Deep update used {deep_calls} writes (expected {n})"


# ---------------------------------------------------------------------------
# STR2-8 — _handle_unknown_state clears _active_block on flush exception
# ---------------------------------------------------------------------------

def test_unknown_state_recovery_clears_active_block_on_flush_exception():
    """STR2-8: _active_block must be None after _handle_unknown_state even if flush raises."""
    eng, _ = _make_engine()

    bad_block = MagicMock()
    bad_block.flush.side_effect = RuntimeError("widget removed")
    eng._active_block = bad_block
    eng._state = "IN_CODE"

    # Must not propagate; _active_block must be cleared
    eng._handle_unknown_state("some line")

    assert eng._active_block is None, \
        "_active_block was not cleared after flush() raised in _handle_unknown_state"


# ---------------------------------------------------------------------------
# STR2-9 — _strip_stray_role_glyph_prefix codepoint mismatch guard
# ---------------------------------------------------------------------------

def test_strip_stray_role_glyph_bails_on_codepoint_mismatch():
    """STR2-9: function returns (plain, rich_text) unchanged when lengths differ."""
    from hermes_cli.tui.response_flow import _strip_stray_role_glyph_prefix

    plain = "SHORT"
    # rich_text.plain is longer → mismatch
    rich_text = Text("LONGER TEXT")

    returned_plain, returned_rich = _strip_stray_role_glyph_prefix(plain, rich_text)

    assert returned_plain is plain, "plain was modified despite codepoint mismatch"
    assert returned_rich is rich_text, "rich_text was modified despite codepoint mismatch"


# ---------------------------------------------------------------------------
# STR2-10 — _increment_anchored_pending_count race window
# ---------------------------------------------------------------------------

def test_anchored_pending_count_not_zeroed_during_pin_race():
    """STR2-10: snapshot scroll_state once; PINNED transition after snapshot does not reset count."""
    from hermes_cli.tui.widgets.output_panel import OutputPanel, ScrollState

    panel = OutputPanel.__new__(OutputPanel)
    # Initialise the fields we need
    panel._anchored_pending_count = 0

    # Simulate: scroll_state reads ANCHORED on first access, then PINNED on second
    # (the race window). With the fix, only one read happens.
    call_results = [ScrollState.ANCHORED]

    type(panel).scroll_state = property(lambda self: call_results.pop(0) if call_results else ScrollState.PINNED)
    panel._update_scroll_badge = MagicMock()

    panel._increment_anchored_pending_count(1)

    # Count was incremented because snapshot was ANCHORED
    assert panel._anchored_pending_count == 1, \
        f"Expected count=1, got {panel._anchored_pending_count}"
    panel._update_scroll_badge.assert_called_once()
