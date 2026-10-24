"""Tests for spec_committed_hr_resize — re-derive committed HRs on resize.

CHR-1:
- step 1: _hr_logical_indices captured at standalone-HR `_emit_rule` else-arm.
- step 2: cleared in teardown + _reset_log_state.
- step 2b: discarded by _apply_write_to_log when rewrite changes plain.
- step 3: _replay_log_no_inline helper + reflow_hrs_for_width.
- step 4/4b: backref set on _sync_prose_log, cleared on teardown/swap.
- step 5: InlineProseLog.on_resize calls engine.reflow_hrs_for_width.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


class _FakeProseLog:
    """Minimal stand-in for InlineProseLog.

    Records write_with_source calls in `writes` and clear() in `clear_count`.
    Carries `_inline_lines` as a real dict and `app.size.width` for _make_rule's
    cap calculation.
    """

    def __init__(self, *, width: int = 120) -> None:
        self.writes: list[tuple] = []
        self.clear_count = 0
        self._inline_lines: dict = {}
        self.scrollable_content_region = SimpleNamespace(width=width)
        self.app = SimpleNamespace(size=SimpleNamespace(width=width + 6))
        self._response_engine = None
        self.scroll_offset = SimpleNamespace(y=0)
        self.max_scroll_y = 0

    def write_with_source(self, t, p, *args, **kwargs) -> None:
        self.writes.append((t, p))

    def write(self, content, *args, **kwargs) -> None:
        self.writes.append(("write", content))

    def write_inline(self, spans) -> None:
        self.writes.append(("inline", spans))

    def clear(self):
        self.clear_count += 1
        self.writes.clear()
        return self

    def set_streaming(self, on: bool) -> None:
        pass


class _FakePanel:
    """Class-based panel so getattr(type(panel), 'current_prose_log') resolves."""

    def __init__(self, log: _FakeProseLog) -> None:
        self._next_log = log
        self.app = MagicMock()
        self.app._thread_id = threading.get_ident()
        self.app.call_from_thread = MagicMock(
            side_effect=lambda fn, *a, **kw: fn(*a, **kw)
        )
        self.show_response_rule = MagicMock()

    def current_prose_log(self) -> _FakeProseLog:
        return self._next_log


def _make_engine(width: int = 120) -> tuple[ResponseFlowEngine, _FakeProseLog, _FakePanel]:
    log = _FakeProseLog(width=width)
    panel = _FakePanel(log)
    eng = ResponseFlowEngine(panel=panel)
    eng._prose_log = log
    eng._tracked_prose_log = log
    log._response_engine = eng
    return eng, log, panel


# ---------------------------------------------------------------------------
# TestHrIndexTracking — step 1 capture
# ---------------------------------------------------------------------------


class TestHrIndexTracking:
    def test_emit_rule_tracks_index_standalone(self) -> None:
        eng, log, _ = _make_engine()
        assert eng._pending_heading is None
        eng._emit_rule()
        assert eng._log_plains == ["---"]
        assert eng._hr_logical_indices == {0}

    def test_emit_rule_skips_index_when_log_plains_not_advanced(self) -> None:
        """Guard `if self._log_plains and self._log_plains[-1] == "---"` must
        protect against a future path that suppresses the commit. We can't
        reach that state through the public dedup ring today (HRs are
        section-rule exempt), so we stub _commit_to_log to a no-op.
        """
        eng, log, _ = _make_engine()
        eng._commit_to_log = lambda rt, plain: None  # type: ignore[method-assign]
        eng._emit_rule()
        assert eng._log_plains == []
        assert eng._hr_logical_indices == set()

    def test_emit_rule_combined_heading_rule_not_tracked(self) -> None:
        eng, log, _ = _make_engine()
        eng._pending_heading = (Text("Heading"), "Heading")
        eng._emit_rule()
        # Combined branch fires; entry plain ends with "\n---" but is not "---".
        assert eng._log_plains[-1] == "Heading\n---"
        assert eng._hr_logical_indices == set()


# ---------------------------------------------------------------------------
# TestReflowHrsForWidth — step 3
# ---------------------------------------------------------------------------


class TestReflowHrsForWidth:
    def test_replaces_text_at_tracked_indices(self) -> None:
        # Start at width=120. HR is committed at 120 dashes.
        eng, log, _ = _make_engine(width=120)
        eng._log_texts.extend([Text("a"), Text("─" * 120, style="dim"), Text("b")])
        eng._log_plains.extend(["a", "---", "b"])
        eng._logical_index = 3
        eng._hr_logical_indices.add(1)
        # Now "resize" the fake log so _make_rule produces a NEW width.
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        log.clear_count = 0
        log.writes.clear()
        eng.reflow_hrs_for_width(80)
        # After replay, fake log has captured all 3 entries.
        assert log.clear_count == 1
        assert len(log.writes) == 3
        # The HR entry was rewritten to the new width.
        rule_text = eng._log_texts[1]
        assert rule_text.cell_len == 80

    def test_noop_when_width_unchanged(self) -> None:
        eng, log, _ = _make_engine(width=120)
        eng._emit_rule()
        assert 0 in eng._hr_logical_indices
        # current width matches; reflow should short-circuit.
        log.clear_count = 0
        existing_writes = list(log.writes)
        eng.reflow_hrs_for_width(120)
        assert log.clear_count == 0
        assert log.writes == existing_writes

    def test_noop_with_inline_image_lines(self) -> None:
        eng, log, _ = _make_engine(width=120)
        eng._emit_rule()
        hr_idx = next(iter(eng._hr_logical_indices))
        before = eng._log_texts[hr_idx]
        log._inline_lines = {2: [object()]}
        log.clear_count = 0
        eng.reflow_hrs_for_width(186)
        assert log.clear_count == 0
        assert eng._log_texts[hr_idx] is before

    def test_noop_when_no_hrs_tracked(self) -> None:
        eng, log, _ = _make_engine()
        log.clear_count = 0
        eng.reflow_hrs_for_width(186)
        assert log.clear_count == 0

    def test_noop_on_zero_width(self) -> None:
        eng, log, _ = _make_engine(width=120)
        eng._emit_rule()
        snapshot = list(eng._log_texts)
        log.clear_count = 0
        eng.reflow_hrs_for_width(0)
        assert log.clear_count == 0
        assert eng._log_texts == snapshot

    def test_two_hrs_two_resizes(self) -> None:
        # Width 200 → engine.app.size.width = 206 → rule width capped at 200.
        eng, log, _ = _make_engine(width=200)
        eng._emit_rule()
        assert len(eng._hr_logical_indices) == 1
        # Narrow the prose log: app width drops to 86 (cap = 80).
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        # Pretend another HR was committed at the original wider state.
        eng._log_texts.append(Text("─" * 200, style="dim"))
        eng._log_plains.append("---")
        eng._hr_logical_indices.add(len(eng._log_plains) - 1)
        eng._logical_index = len(eng._log_plains)
        eng.reflow_hrs_for_width(80)
        # Both HRs should now share the new narrower rule.
        widths = {eng._log_texts[i].cell_len for i in eng._hr_logical_indices}
        assert widths == {80}


# ---------------------------------------------------------------------------
# TestOnResizeWiring — steps 4, 5
# ---------------------------------------------------------------------------


class TestOnResizeWiring:
    def test_on_resize_invokes_engine_hook(self) -> None:
        """Step 5 — width_changed branch calls engine.reflow_hrs_for_width."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        import inspect
        # Static check: verify the call site is wired in the source. The
        # actual on_resize method requires a fully-mounted Textual widget;
        # this static check pins the wiring without spinning up a DOM.
        src = inspect.getsource(InlineProseLog.on_resize)
        assert "reflow_hrs_for_width" in src
        assert "_response_engine" in src

    def test_sync_prose_log_sets_engine_backref(self) -> None:
        """Step 4 — _sync_prose_log assigns _response_engine and clears on swap."""
        log_a = _FakeProseLog(width=100)
        panel = _FakePanel(log_a)
        eng = ResponseFlowEngine(panel=panel)
        # ResponseFlowEngine.__init__ assigns _prose_log via type.current_prose_log
        # in its constructor — but does not run _sync_prose_log. Call it once.
        eng._sync_prose_log()
        assert log_a._response_engine is eng

        # Swap: panel returns a new log.
        log_b = _FakeProseLog(width=100)
        panel._next_log = log_b
        eng._sync_prose_log()
        assert log_a._response_engine is None
        assert log_b._response_engine is eng


# ---------------------------------------------------------------------------
# TestApplyWriteToLogDiscard — step 2b
# ---------------------------------------------------------------------------


class TestApplyWriteToLogDiscard:
    def test_apply_write_to_log_discards_hr_index_on_non_hr_rewrite(self) -> None:
        eng, log, _ = _make_engine(width=120)
        # Set up: index 1 is an HR.
        eng._log_texts.extend([Text("a"), Text("─" * 120, style="dim")])
        eng._log_plains.extend(["a", "---"])
        eng._logical_index = 2
        eng._hr_logical_indices.add(1)
        eng._apply_write_to_log(1, Text("not a rule"))
        assert eng._hr_logical_indices == set()


# ---------------------------------------------------------------------------
# Teardown clearing — step 2 + 4b
# ---------------------------------------------------------------------------


def test_teardown_clears_hr_indices_and_backref() -> None:
    eng, log, _ = _make_engine(width=120)
    eng._emit_rule()
    assert eng._hr_logical_indices == {0}
    assert log._response_engine is eng
    eng.teardown()
    assert eng._hr_logical_indices == set()
    assert log._response_engine is None


def test_reset_log_state_clears_hr_indices() -> None:
    eng, log, _ = _make_engine(width=120)
    eng._emit_rule()
    assert eng._hr_logical_indices == {0}
    eng._reset_log_state()
    assert eng._hr_logical_indices == set()


# ---------------------------------------------------------------------------
# _FrozenReflowState — post-section-switch HR reflow (bug fix)
# ---------------------------------------------------------------------------


from hermes_cli.tui.response_flow import _FrozenReflowState
from types import SimpleNamespace


class TestFrozenReflowState:
    """_FrozenReflowState.reflow() must re-derive HRs and footnote dividers
    on an InlineProseLog after the engine has moved to a new prose section."""

    def test_reflow_updates_hr_and_replays(self) -> None:
        log = _FakeProseLog(width=120)
        texts = [Text("intro"), Text("─" * 120, style="dim"), Text("tail")]
        plains = ["intro", "---", "tail"]
        state = _FrozenReflowState(texts, plains, {1}, set())
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        state.reflow(log, 80)
        assert log.clear_count == 1
        hr_text = log.writes[1][0]
        assert len(hr_text.plain) == 80

    def test_reflow_no_op_when_width_unchanged(self) -> None:
        log = _FakeProseLog(width=80)
        texts = [Text("─" * 80, style="dim")]
        plains = ["---"]
        state = _FrozenReflowState(texts, plains, {0}, set())
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        state.reflow(log, 80)
        assert log.clear_count == 0

    def test_reflow_skipped_with_inline_lines(self) -> None:
        log = _FakeProseLog(width=120)
        log._inline_lines = {0: []}
        texts = [Text("─" * 120, style="dim")]
        plains = ["---"]
        state = _FrozenReflowState(texts, plains, {0}, set())
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        state.reflow(log, 80)
        assert log.clear_count == 0

    def test_sync_prose_log_snapshots_to_old_log(self) -> None:
        """_sync_prose_log must set _frozen_reflow on old log when switching sections."""
        eng, log1, panel = _make_engine(width=120)
        eng._emit_rule()
        assert eng._hr_logical_indices == {0}

        log2 = _FakeProseLog(width=120)
        panel._next_log = log2
        eng._sync_prose_log()

        assert hasattr(log1, "_frozen_reflow")
        frozen = log1._frozen_reflow
        assert isinstance(frozen, _FrozenReflowState)
        assert 0 in frozen._hr_indices
        assert eng._hr_logical_indices == set()
        assert eng._log_texts == []

    def test_frozen_reflow_after_section_switch(self) -> None:
        """Full path: emit HR, switch section, resize old log → HR re-derived."""
        eng, log1, panel = _make_engine(width=120)
        eng.process_line("some intro")
        eng._emit_rule()
        log2 = _FakeProseLog(width=120)
        panel._next_log = log2
        eng._sync_prose_log()

        frozen = getattr(log1, "_frozen_reflow", None)
        assert frozen is not None

        log1.scrollable_content_region = SimpleNamespace(width=80)
        log1.app = SimpleNamespace(size=SimpleNamespace(width=86))
        frozen.reflow(log1, 80)

        assert log1.clear_count == 1
        hr_texts = [t for t, p in log1.writes if p == "---"]
        assert hr_texts and len(hr_texts[0].plain) == 80
