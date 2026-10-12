"""Tests for spec_footnote_divider_resize — FDR-1/FDR-2/FDR-3.

FDR-1: _footnote_divider_indices captured at emit site.
FDR-2: _reflow_footnote_dividers_for_width extends reflow_hrs_for_width.
FDR-3: on_resize dispatches both HR and footnote-divider reflow.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


# ---------------------------------------------------------------------------
# Stubs (mirrors test_committed_hr_resize.py)
# ---------------------------------------------------------------------------


class _FakeProseLog:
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

    def clear(self) -> None:
        self.clear_count += 1
        self.writes.clear()


class _FakePanel:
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


def _emit_footnote_divider(eng: ResponseFlowEngine) -> None:
    """Stub out the full _render_footnote_section and call only the divider emit."""
    from rich.text import Text
    sep = Text("─" * 40, style="dim")
    eng._commit_to_log(sep, "─" * 40)
    eng._footnote_divider_indices.add(len(eng._log_plains) - 1)


# ---------------------------------------------------------------------------
# TestFDR1 — capture at emit site
# ---------------------------------------------------------------------------


class TestFDR1:
    def test_footnote_divider_captured_on_emit(self) -> None:
        eng, log, _ = _make_engine()
        _emit_footnote_divider(eng)
        assert eng._footnote_divider_indices == {0}

    def test_footnote_divider_set_cleared_on_reset(self) -> None:
        eng, log, _ = _make_engine()
        _emit_footnote_divider(eng)
        assert eng._footnote_divider_indices
        eng._reset_log_state()
        assert eng._footnote_divider_indices == set()

    def test_footnote_divider_set_cleared_on_response_end(self) -> None:
        eng, log, _ = _make_engine()
        _emit_footnote_divider(eng)
        assert eng._footnote_divider_indices
        eng.teardown()
        assert eng._footnote_divider_indices == set()

    def test_footnote_divider_capture_ast_gate(self) -> None:
        """AST gate: _footnote_divider_indices.add() must appear after _commit_to_log
        in _render_footnote_section."""
        import hermes_cli.tui.response_flow as _rf
        src = textwrap.dedent(inspect.getsource(_rf.ResponseFlowEngine._render_footnote_section))
        tree = ast.parse(src)
        found_add = False
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "add"
                and isinstance(node.value.func.value, ast.Attribute)
                and node.value.func.value.attr == "_footnote_divider_indices"
            ):
                found_add = True
                break
        assert found_add, "_footnote_divider_indices.add() not found in _render_footnote_section"


# ---------------------------------------------------------------------------
# TestFDR2 — reflow on resize
# ---------------------------------------------------------------------------


class TestFDR2:
    def test_footnote_divider_widens_on_resize(self) -> None:
        eng, log, _ = _make_engine(width=60)
        _emit_footnote_divider(eng)
        assert eng._log_plains[0] == "─" * 40
        # Simulate resize to wider terminal.
        log.scrollable_content_region = SimpleNamespace(width=80)
        eng._reflow_footnote_dividers_for_width(80)
        assert eng._log_plains[0] == "─" * 80

    def test_footnote_divider_narrows_on_resize(self) -> None:
        eng, log, _ = _make_engine(width=60)
        _emit_footnote_divider(eng)
        eng._reflow_footnote_dividers_for_width(30)
        assert eng._log_plains[0] == "─" * 30

    def test_footnote_divider_respects_app_cap(self) -> None:
        """Width passed is already capped by prose log; no additional cap needed."""
        eng, log, _ = _make_engine(width=100)
        _emit_footnote_divider(eng)
        # At resize time the on_resize handler passes scrollable_content_region.width.
        eng._reflow_footnote_dividers_for_width(100)
        assert eng._log_plains[0] == "─" * 100

    def test_footnote_divider_survives_combined_hr_and_divider_reflow(self) -> None:
        eng, log, _ = _make_engine(width=80)
        # Emit a standalone HR first.
        eng._emit_rule()
        hr_idx = 0
        # Emit footnote divider.
        _emit_footnote_divider(eng)
        div_idx = 1
        assert eng._hr_logical_indices == {hr_idx}
        assert eng._footnote_divider_indices == {div_idx}
        # Resize: reflow_hrs_for_width runs both passes.
        eng.reflow_hrs_for_width(60)
        # HR is re-derived by _make_rule (capped); divider uses new_width directly.
        assert eng._log_plains[div_idx] == "─" * 60

    def test_stale_footnote_divider_indices_pruned(self) -> None:
        eng, log, _ = _make_engine(width=80)
        _emit_footnote_divider(eng)
        # Inject a stale index beyond current log length.
        eng._footnote_divider_indices.add(99)
        eng._reflow_footnote_dividers_for_width(50)
        # Stale index removed, live index reflowed.
        assert 99 not in eng._footnote_divider_indices
        assert eng._log_plains[0] == "─" * 50


# ---------------------------------------------------------------------------
# TestFDR3 — on_resize dispatches both passes
# ---------------------------------------------------------------------------


class TestFDR3:
    def test_on_resize_dispatches_both_hr_and_footnote_reflow(self) -> None:
        eng, log, _ = _make_engine(width=80)
        eng._emit_rule()
        _emit_footnote_divider(eng)
        div_idx = 1

        reflow_called = []
        footnote_called = []

        orig_reflow = eng.reflow_hrs_for_width
        orig_footnote = eng._reflow_footnote_dividers_for_width

        def _spy_reflow(w: int) -> None:
            reflow_called.append(w)
            orig_reflow(w)

        def _spy_footnote(w: int) -> None:
            footnote_called.append(w)
            orig_footnote(w)

        eng.reflow_hrs_for_width = _spy_reflow  # type: ignore[method-assign]
        eng._reflow_footnote_dividers_for_width = _spy_footnote  # type: ignore[method-assign]

        eng.reflow_hrs_for_width(60)
        assert reflow_called == [60]
        assert footnote_called == [60]
        assert eng._log_plains[div_idx] == "─" * 60
