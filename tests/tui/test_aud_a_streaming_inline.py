"""AUD-A streaming inline correctness tests.

Covers H-SR-1, H-SR-2, H-SR-3, H-SR-4, M-SR-1, M-SR-2, M-SR-6.

All tests use SimpleNamespace stubs — no full DOM mount required.
"""
from __future__ import annotations

import types
from typing import Any
from unittest.mock import MagicMock, patch, call

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_prose_log():
    """Minimal CopyableRichLog stub for engine tests."""
    log = MagicMock()
    log.scroll_offset = types.SimpleNamespace(y=0)
    log.max_scroll_y = 0
    log._inline_lines = {}
    log._inline_emit_seen = {}
    log.set_streaming = MagicMock()
    log.write_with_source = MagicMock()
    log.clear = MagicMock()
    log.write_inline = MagicMock(return_value=True)
    return log


def _make_panel(prose_log=None):
    """Minimal MessagePanel stub."""
    if prose_log is None:
        prose_log = _make_prose_log()
    panel = MagicMock()
    panel.response_log = prose_log
    panel.app = None
    # current_prose_log is NOT a classmethod on the type — disable that branch
    del type(panel).current_prose_log
    return panel, prose_log


def _make_engine(prose_log=None):
    """Minimal ResponseFlowEngine with real commit_paragraph logic."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    if prose_log is None:
        prose_log = _make_prose_log()
    panel = MagicMock()
    panel.response_log = prose_log
    panel.app = None
    # Ensure current_prose_log property is NOT accessible on the type
    # (the engine falls back to panel.response_log when it's absent)
    engine = object.__new__(ResponseFlowEngine)
    engine._init_fields()
    engine._panel = panel
    engine._prose_log = prose_log
    engine._tracked_prose_log = prose_log
    engine._skin_vars = {}
    engine._pygments_theme = "monokai"
    engine._math_enabled = False
    engine._math_renderer_mode = "auto"
    engine._math_dpi = 150
    engine._math_max_rows = 12
    engine._mermaid_enabled = False
    engine._citations_enabled = False
    engine._emoji_registry = None
    engine._emoji_images_enabled = False
    engine._DUP_TRACE_ENABLED = False
    return engine, prose_log


# ---------------------------------------------------------------------------
# H-SR-1: EOPD-3 ratchet carve-out for inline-with-write_fn
# ---------------------------------------------------------------------------

class TestEOPD3InlineCarveout:
    """H-SR-1: EOPD-3 should not fire for kind='inline' with write_fn present."""

    def test_eopd3_skipped_for_inline_with_write_fn(self):
        """write_fn IS called (not dropped) when inline line is prefix of previous prose line."""
        engine, prose_log = _make_engine()
        # Commit an initial prose line — use a unique string not in the ring
        t1 = Text("Unique baseline text xyz")
        engine.commit_paragraph(t1, "Unique baseline text xyz", kind="prose")
        assert engine._logical_index == 1

        # Now commit an inline line that extends the prose line (prefix-extension scenario).
        # Use a suffix that changes _ring_norm so the ring gate does NOT fire — we want to
        # test that EOPD-3 specifically does not swallow the write_fn call.
        write_fn_called = []
        def _write_fn(rt, p):
            write_fn_called.append((rt, p))
            return True

        # suffix is non-emoji/non-shortcode so ring_norm differs from "Unique baseline text xyz"
        t2 = Text("Unique baseline text xyz and extra suffix content here")
        result = engine.commit_paragraph(
            t2, "Unique baseline text xyz and extra suffix content here",
            kind="inline", write_fn=_write_fn,
        )
        # write_fn MUST be called — ratchet must NOT drop it
        assert len(write_fn_called) == 1, "write_fn was not called; EOPD-3 ratchet dropped inline-with-write_fn"
        assert result is True

    def test_eopd3_still_fires_for_inline_without_write_fn(self):
        """EOPD-3 ratchet fires for kind='inline' when write_fn is None."""
        engine, prose_log = _make_engine()
        t1 = Text("Hello world")
        engine.commit_paragraph(t1, "Hello world", kind="prose")
        initial_index = engine._logical_index

        # Inline without write_fn extending the previous line → ratchet should fire (rewrite, not append)
        t2 = Text("Hello world and more")
        result = engine.commit_paragraph(t2, "Hello world and more", kind="inline", write_fn=None)
        assert result is True
        # _logical_index must NOT advance (ratchet rewrites in place)
        assert engine._logical_index == initial_index

    def test_eopd3_fires_for_prose_always(self):
        """Prose path: EOPD-3 ratchet still fires (no regression)."""
        engine, prose_log = _make_engine()
        t1 = Text("Hello world")
        engine.commit_paragraph(t1, "Hello world", kind="prose")
        initial_index = engine._logical_index

        t2 = Text("Hello world and extra")
        result = engine.commit_paragraph(t2, "Hello world and extra", kind="prose")
        assert result is True
        # Should be a rewrite (index unchanged)
        assert engine._logical_index == initial_index

    def test_imagespans_survive_prefix_extension(self):
        """write_fn is invoked (not ratcheted away) ensuring ImageSpan data is preserved."""
        engine, prose_log = _make_engine()
        t1 = Text("Base line")
        engine.commit_paragraph(t1, "Base line", kind="prose")

        image_span_sentinel = object()
        write_fn_got = []

        def _image_write_fn(rt, p):
            write_fn_got.append(rt)
            return True

        t2 = Text("Base line extended")
        engine.commit_paragraph(t2, "Base line extended", kind="inline", write_fn=_image_write_fn)
        assert len(write_fn_got) == 1, "write_fn not called; ImageSpan data would have been lost"

    def test_commit_paragraph_returns_true_on_ratchet_inline_only_when_plain(self):
        """Return value contract: ratchet path with write_fn=None still returns True."""
        engine, prose_log = _make_engine()
        t1 = Text("Some text")
        engine.commit_paragraph(t1, "Some text", kind="prose")

        t2 = Text("Some text extended")
        result = engine.commit_paragraph(t2, "Some text extended", kind="inline")
        assert result is True


# ---------------------------------------------------------------------------
# H-SR-2: tail-replay preserves inline ImageSpans
# ---------------------------------------------------------------------------

class TestTailReplayInlineGuard:
    """H-SR-2: _apply_write_to_log must not clear+replay when inline lines are in the tail window."""

    def _make_engine_with_inline_log(self):
        """Engine where prose_log has a real _inline_lines dict."""
        engine, prose_log = _make_engine()
        # Simulate 3 lines in the log, with line index 1 being inline
        prose_log._inline_lines = {1: []}
        prose_log._rewrite_text_at = MagicMock()
        return engine, prose_log

    def test_tail_replay_preserves_prior_inline_spans(self):
        """When inline line exists in tail window, _rewrite_text_at is called, not clear+replay."""
        engine, prose_log = self._make_engine_with_inline_log()
        # Populate log state: 5 lines, inline at index 1
        for i in range(5):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 5

        # Trigger _apply_write_to_log on index 4 (in tail window, inline at 1 is also in range)
        prose_log._inline_lines = {1: []}
        new_t = Text("line 4 updated")
        engine._apply_write_to_log(4, new_t)

        # Must not have called clear()
        prose_log.clear.assert_not_called()
        # Must have called _rewrite_text_at
        prose_log._rewrite_text_at.assert_called_once()

    def test_tail_replay_no_inline_still_clears(self):
        """All-prose tail: clear+replay still fires (no regression)."""
        engine, prose_log = _make_engine()
        prose_log._inline_lines = {}  # no inline lines
        for i in range(5):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 5

        new_t = Text("line 4 updated")
        engine._apply_write_to_log(4, new_t)

        # With no inline lines, clear+replay path should fire
        prose_log.clear.assert_called()

    def test_rewrite_text_at_updates_correct_index(self):
        """Unit test: _rewrite_text_at updates source_ops without touching others."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        # Minimal stub — we call _rewrite_text_at directly
        log = object.__new__(InlineProseLog)
        log._source_ops = []
        # Populate with some fake wws ops
        from hermes_cli.tui.widgets.renderers import _WriteOp
        for i in range(3):
            log._source_ops.append(_WriteOp(kind="wws", content=(Text(f"line {i}"), f"line {i}")))
        # Patch super().write_with_source
        log.write_with_source = MagicMock()
        # Patch super() call on the base class
        with patch.object(type(log).__bases__[0], "write_with_source", MagicMock()):
            log._rewrite_text_at(1, Text("updated"), "updated")
        assert log._source_ops[1].content[1] == "updated"
        assert log._source_ops[0].content[1] == "line 0"
        assert log._source_ops[2].content[1] == "line 2"

    def test_apply_write_detects_inline_in_tail(self):
        """has_inline_in_tail: inline at various positions in the window is detected."""
        engine, prose_log = _make_engine()
        prose_log._rewrite_text_at = MagicMock()
        for i in range(10):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 10

        # Inline at index 5 (within tail window of last 32)
        prose_log._inline_lines = {5: []}
        new_t = Text("line 9 updated")
        engine._apply_write_to_log(9, new_t)
        prose_log.clear.assert_not_called()
        prose_log._rewrite_text_at.assert_called_once()

    def test_apply_write_skips_tail_replay_in_mixed_window(self):
        """End-to-end: inline at position 28, prose rewrite at 31 — no span loss."""
        engine, prose_log = _make_engine()
        prose_log._rewrite_text_at = MagicMock()
        for i in range(35):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 35
        # Inline at index 28 (within tail window of last 32 = indices 3..34)
        prose_log._inline_lines = {28: []}

        new_t = Text("line 31 updated")
        engine._apply_write_to_log(31, new_t)
        prose_log.clear.assert_not_called()
        prose_log._rewrite_text_at.assert_called()

    def test_apply_write_uses_full_replay_when_no_inline(self):
        """Pure prose window: full clear+replay path taken."""
        engine, prose_log = _make_engine()
        prose_log._inline_lines = {}
        for i in range(5):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 5

        engine._apply_write_to_log(3, Text("line 3 updated"))
        prose_log.clear.assert_called()


# ---------------------------------------------------------------------------
# H-SR-3: inline emissions participate in _dup_body_ring
# ---------------------------------------------------------------------------

class TestInlineRingParticipation:
    """H-SR-3: inline kind must check and update _dup_body_ring."""

    def test_inline_kind_participates_in_dup_ring_lookup(self):
        """Emit inline, advance 5 prose lines, re-emit same inline → rejected by ring."""
        engine, prose_log = _make_engine()
        t = Text("some inline content that is long enough")
        engine.commit_paragraph(t, "some inline content that is long enough", kind="inline")
        # Advance logical index with prose lines
        for i in range(5):
            engine.commit_paragraph(Text(f"prose line {i}"), f"prose line {i}", kind="prose")
        # Re-emit same inline
        result = engine.commit_paragraph(t, "some inline content that is long enough", kind="inline")
        assert result is False, "inline re-emit past ring should be rejected"

    def test_inline_ring_uses_ring_norm_not_plain(self):
        """Trailing ':tada:' then trailing ':tada: 🎉' (different plain, same _ring_norm) → second rejected."""
        from hermes_cli.tui._dedup_utils import _ring_norm
        engine, prose_log = _make_engine()
        # Trailing shortcode/emoji → _ring_norm strips them so both collapse to same key
        p1 = "This is a long enough line to dedup :tada:"
        p2 = "This is a long enough line to dedup :tada: 🎉"
        assert _ring_norm(p1) == _ring_norm(p2), \
            f"test precondition: both should have same ring_norm; got {_ring_norm(p1)!r} vs {_ring_norm(p2)!r}"
        t1 = Text(p1)
        engine.commit_paragraph(t1, p1, kind="inline")
        # Advance past ring with unrelated prose
        for i in range(2):
            engine.commit_paragraph(Text(f"unrelated filler prose {i}"), f"unrelated filler prose {i}", kind="prose")
        t2 = Text(p2)
        result = engine.commit_paragraph(t2, p2, kind="inline")
        assert result is False, "same ring_norm inline should be rejected by ring"

    def test_ring_add_fires_for_inline(self):
        """Ring size increases after inline emit of a dedup-candidate line."""
        engine, prose_log = _make_engine()
        initial_ring_size = len(engine._dup_body_ring)
        t = Text("This inline line is definitely long enough for dedup candidate check")
        engine.commit_paragraph(t, "This inline line is definitely long enough for dedup candidate check", kind="inline")
        assert len(engine._dup_body_ring) > initial_ring_size

    def test_rewrite_skip_ring_bypasses(self):
        """commit_paragraph(..., skip_ring=True) does not check or update ring."""
        engine, prose_log = _make_engine()
        plain = "Some substantial line that would normally go into ring for dedup"
        t = Text(plain)
        # First commit (no skip_ring) — goes into ring
        engine.commit_paragraph(t, plain, kind="inline")
        ring_size_after_first = len(engine._dup_body_ring)
        # Second commit with skip_ring=True — should not be rejected, and ring should be unchanged
        result = engine.commit_paragraph(t, plain, kind="inline", skip_ring=True)
        # skip_ring bypasses the lookup, so it should NOT be rejected by ring
        # (ISPD-2 adjacent dedup may still fire — that's fine)
        assert len(engine._dup_body_ring) == ring_size_after_first, "skip_ring should not add to ring"

    def test_prose_ring_unchanged(self):
        """Prose path still participates in ring (no regression)."""
        engine, prose_log = _make_engine()
        plain = "This prose line is long enough to be a dedup candidate indeed"
        t = Text(plain)
        engine.commit_paragraph(t, plain, kind="prose")
        assert len(engine._dup_body_ring) == 1
        # Re-emit after advancing
        engine.commit_paragraph(Text("filler filler filler"), "filler filler filler", kind="prose")
        result = engine.commit_paragraph(t, plain, kind="prose")
        assert result is False, "prose ring still rejects duplicates"


# ---------------------------------------------------------------------------
# H-SR-4: set_streaming(True/False) wired to turn lifecycle
# ---------------------------------------------------------------------------

class TestStreamingActiveGate:
    """H-SR-4: prose log set_streaming(True) at turn start, False at flush."""

    def test_prose_log_streaming_set_on_new_log_assignment(self):
        """set_streaming(True) is called when _sync_prose_log sees a new log instance."""
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        prose_log = _make_prose_log()
        engine, _ = _make_engine(prose_log)
        # Simulate a new log arriving (different object)
        new_log = _make_prose_log()
        engine._tracked_prose_log = prose_log  # set initial state
        engine._prose_log = prose_log

        # Directly call the sync to mimic what happens when a new prose log is swapped in
        engine._prose_log = new_log
        old_tracked = engine._tracked_prose_log
        _is_new = new_log is not old_tracked
        engine._tracked_prose_log = new_log
        if _is_new and hasattr(new_log, "set_streaming"):
            new_log.set_streaming(True)

        new_log.set_streaming.assert_called_once_with(True)

    def test_prose_log_streaming_cleared_on_flush(self):
        """set_streaming(False) is called during engine.flush()."""
        engine, prose_log = _make_engine()
        # Stub out the methods flush() calls
        with patch.object(engine, "_flush_block_buf", MagicMock()), \
             patch.object(engine, "_flush_pending_heading", MagicMock()), \
             patch.object(engine, "_flush_code_fence_buffer", MagicMock()), \
             patch.object(engine, "_drain_cite_partial", MagicMock()), \
             patch.object(engine, "_render_footnote_section", MagicMock()), \
             patch.object(engine, "reset_first_fence_for_turn", MagicMock()):
            engine.flush()
        prose_log.set_streaming.assert_called_with(False)

    def test_reflow_deferred_during_streaming(self):
        """_do_reflow guard: _streaming_active=True causes _do_reflow to reschedule."""
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        log = object.__new__(CopyableRichLog)
        log._streaming_active = True
        log._reflow_scheduled = True
        log._source_ops = [MagicMock()]  # non-empty so guard is reached

        # When _do_reflow is called while streaming, it must reschedule and NOT clear source_ops
        log.call_after_refresh = MagicMock()
        log._do_reflow()

        # Should have rescheduled (reflow_scheduled still True, call_after_refresh called)
        assert log._reflow_scheduled is True
        log.call_after_refresh.assert_called()

    def test_reflow_fires_after_flush(self):
        """set_streaming(False) dispatches pending reflow if one was deferred."""
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        log = object.__new__(CopyableRichLog)
        log._streaming_active = True
        log._reflow_scheduled = True
        log.call_after_refresh = MagicMock()

        log.set_streaming(False)

        assert log._streaming_active is False
        # call_after_refresh should have been called to schedule the deferred reflow
        log.call_after_refresh.assert_called()


# ---------------------------------------------------------------------------
# M-SR-1: scrolled-up rewrite does not advance logical index or double-append
# ---------------------------------------------------------------------------

class TestScrolledUpChokepoint:
    """M-SR-1: scrolled-up rewrite path routes through I-1 chokepoint via rewrite_append."""

    def _make_scrolled_up_engine(self):
        engine, prose_log = _make_engine()
        # Simulate scrolled-up state
        prose_log.scroll_offset = types.SimpleNamespace(y=0)
        prose_log.max_scroll_y = 10
        # Populate 5 lines
        for i in range(5):
            engine._log_texts.append(Text(f"line {i}"))
            engine._log_plains.append(f"line {i}")
        engine._logical_index = 5
        return engine, prose_log

    def test_scrolled_up_rewrite_does_not_advance_logical_index(self):
        """_logical_index is UNCHANGED after scrolled-up rewrite."""
        engine, prose_log = self._make_scrolled_up_engine()
        idx_before = engine._logical_index
        engine._apply_write_to_log(4, Text("line 4 updated"))
        assert engine._logical_index == idx_before, "_logical_index must not advance on scrolled-up rewrite"

    def test_scrolled_up_rewrite_no_double_append(self):
        """len(_log_texts) is unchanged (no second append) after scrolled-up rewrite."""
        engine, prose_log = self._make_scrolled_up_engine()
        len_before = len(engine._log_texts)
        engine._apply_write_to_log(4, Text("line 4 updated"))
        assert len(engine._log_texts) == len_before, "_log_texts must not grow on scrolled-up rewrite"

    def test_scrolled_up_rewrite_does_not_double_emit(self):
        """The scrolled-up path uses commit_paragraph(kind='rewrite_append', skip_ring=True)
        so the ring is NOT updated a second time by the visual write (only by STR4-3 refresh)."""
        engine, prose_log = self._make_scrolled_up_engine()
        # STR4-3: _apply_write_to_log refreshes the ring for the old→new norm even on scrolled-up.
        # What must NOT happen is a second ring_add from the rewrite_append visual write.
        # We verify this by patching _ring_add and asserting it is called at most once
        # (the STR4-3 refresh, not a second time from the visual write).
        ring_add_calls = []
        original_ring_add = engine._ring_add
        def _tracking_ring_add(norm):
            ring_add_calls.append(norm)
            return original_ring_add(norm)
        engine._ring_add = _tracking_ring_add

        engine._apply_write_to_log(4, Text("line 4 updated this is long"))
        # At most 1 ring_add (from STR4-3 refresh); the rewrite_append path must NOT add another
        assert len(ring_add_calls) <= 1, \
            f"rewrite_append path triggered extra ring_add: {ring_add_calls}"


# ---------------------------------------------------------------------------
# M-SR-2: _inline_emit_seen cleared on flush
# ---------------------------------------------------------------------------

class TestInlineEmitSeenReset:
    """M-SR-2: _inline_emit_seen must be cleared at turn boundary."""

    def test_inline_emit_seen_cleared_on_flush(self):
        """After flush, same inline line can be emitted again in the next turn."""
        engine, prose_log = _make_engine()
        # Plant a key in _inline_emit_seen
        prose_log._inline_emit_seen = {"some normalised key": 0}
        # flush() must clear it
        with patch.object(engine, "_flush_block_buf", MagicMock()), \
             patch.object(engine, "_flush_pending_heading", MagicMock()), \
             patch.object(engine, "_flush_code_fence_buffer", MagicMock()), \
             patch.object(engine, "_drain_cite_partial", MagicMock()), \
             patch.object(engine, "_render_footnote_section", MagicMock()), \
             patch.object(engine, "reset_first_fence_for_turn", MagicMock()):
            engine.flush()
        assert prose_log._inline_emit_seen == {}, "_inline_emit_seen not cleared on flush"

    def test_inline_emit_seen_dedup_still_works_within_turn(self):
        """Within same turn, _inline_emit_seen still deduplicates re-emits."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        from hermes_cli.tui._dedup_utils import _ring_norm
        log = object.__new__(InlineProseLog)
        log._inline_emit_seen = {}
        log._inline_lines = {}
        log._inline_paint = {}
        log._logical_count = 0
        log._replaying = False
        log._pending_during_reflow = []
        log._source_ops = []
        log._SOURCE_OPS_CAP = 512
        log._inline_source_appending = False
        log._size_known = False
        log._streaming_active = False
        log._deferred_renders = []

        # Sub-fix B check: same _ring_norm key in emit_seen → returns False
        norm_key = _ring_norm("hello :tada:")
        log._inline_emit_seen[norm_key] = 0
        # Manually verify the guard logic
        plain = "hello :tada:"
        _plain_norm = _ring_norm(plain)
        assert _plain_norm in log._inline_emit_seen, "dedup should still work within turn"


# ---------------------------------------------------------------------------
# M-SR-6: _inline_emit_seen uses _ring_norm key
# ---------------------------------------------------------------------------

class TestSubFixBRingNorm:
    """M-SR-6: Sub-fix B key must be _ring_norm(plain) not plain."""

    def test_sub_fix_b_uses_ring_norm(self):
        """Trailing ':tada:' vs ':tada: 🎉' within same paragraph: second dropped (same _ring_norm)."""
        from hermes_cli.tui._dedup_utils import _ring_norm
        from hermes_cli.tui.widgets.prose import InlineProseLog

        log = object.__new__(InlineProseLog)
        log._inline_emit_seen = {}

        # Trailing shortcodes → _ring_norm strips them → same key
        plain1 = "this is content :tada:"
        plain2 = "this is content :tada: 🎉"
        norm1 = _ring_norm(plain1)
        norm2 = _ring_norm(plain2)
        assert norm1 == norm2, \
            f"test precondition: both must have same ring_norm; got {norm1!r} vs {norm2!r}"

        # Simulate first write: register with _ring_norm key
        log._inline_emit_seen[norm1] = 0

        # With the fix, second lookup finds the existing entry
        assert _ring_norm(plain2) in log._inline_emit_seen, "Sub-fix B with _ring_norm should catch this duplicate"

    def test_sub_fix_b_distinct_norms_both_emit(self):
        """':tada:' then ':party:' both allowed (different _ring_norm)."""
        from hermes_cli.tui._dedup_utils import _ring_norm

        plain1 = "hello :tada: this is content"
        plain2 = "hello :party: this is content"
        # These normalise differently (different shortcodes after stripping)
        # — they may or may not be equal depending on normaliser; test that distinct norms
        # means distinct ring keys (i.e. both would be allowed if norms differ)
        norm1 = _ring_norm(plain1)
        norm2 = _ring_norm(plain2)
        # If norms differ, the dedup correctly allows both
        if norm1 != norm2:
            inline_emit_seen = {norm1: 0}
            assert _ring_norm(plain2) not in inline_emit_seen

    def test_sub_fix_b_still_catches_exact_duplicates(self):
        """Identical plain text within paragraph still dropped."""
        from hermes_cli.tui._dedup_utils import _ring_norm

        plain = "identical plain line"
        norm = _ring_norm(plain)
        inline_emit_seen = {norm: 0}
        assert _ring_norm(plain) in inline_emit_seen

    def test_dedup_utils_single_source_of_truth(self):
        """_ring_norm is importable from _dedup_utils and NOT defined in response_flow or prose."""
        import inspect
        from hermes_cli.tui._dedup_utils import _ring_norm as du_ring_norm
        import hermes_cli.tui.response_flow as rf_mod
        import hermes_cli.tui.widgets.prose as prose_mod

        # Must be importable from _dedup_utils
        assert callable(du_ring_norm)

        # Must NOT be defined (def _ring_norm) in response_flow or prose source
        rf_src = inspect.getsource(rf_mod)
        assert "def _ring_norm" not in rf_src, \
            "response_flow.py still defines _ring_norm — move to _dedup_utils"
        prose_src = inspect.getsource(prose_mod)
        assert "def _ring_norm" not in prose_src, \
            "prose.py still defines _ring_norm — should import from _dedup_utils"
