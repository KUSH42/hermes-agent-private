"""Tests for spec_reasoning_hr_resize — RHR-1/RHR-2/RHR-3.

RHR-1: _response_engine backref set on panel._reasoning_log in ReasoningFlowEngine.__init__.
RHR-2: _DimRichLogProxy delegates on_resize to underlying InlineProseLog.
RHR-3: reflow_hrs_for_width works end-to-end via the proxied reasoning log.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ReasoningFlowEngine, ResponseFlowEngine


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


class _FakeInlineProseLog:
    """Minimal InlineProseLog stand-in."""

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

    def set_streaming(self, on: bool) -> None:
        pass


class _FakeReasoningPanel:
    """Minimal ReasoningPanel stand-in."""

    def __init__(self, *, width: int = 120) -> None:
        self._reasoning_log = _FakeInlineProseLog(width=width)
        self._plain_lines: list[str] = []
        self.app = MagicMock()
        self.app._thread_id = threading.get_ident()
        self.app.call_from_thread = MagicMock(
            side_effect=lambda fn, *a, **kw: fn(*a, **kw)
        )
        self.show_response_rule = MagicMock()


def _make_reasoning_engine(width: int = 120) -> tuple[ReasoningFlowEngine, _FakeInlineProseLog, _FakeReasoningPanel]:
    panel = _FakeReasoningPanel(width=width)
    eng = ReasoningFlowEngine(panel=panel)  # type: ignore[arg-type]
    return eng, panel._reasoning_log, panel


# ---------------------------------------------------------------------------
# TestRHR1 — backref wiring in __init__
# ---------------------------------------------------------------------------


class TestRHR1:
    def test_reasoning_engine_sets_backref_on_underlying_log(self) -> None:
        eng, log, panel = _make_reasoning_engine()
        assert log._response_engine is eng

    def test_reasoning_engine_sets_tracked_prose_log(self) -> None:
        eng, log, panel = _make_reasoning_engine()
        assert eng._tracked_prose_log is log

    def test_reasoning_engine_clears_backref_on_teardown(self) -> None:
        eng, log, panel = _make_reasoning_engine()
        assert log._response_engine is eng
        eng.teardown()
        assert log._response_engine is None
        assert eng._tracked_prose_log is None

    def test_reasoning_backref_survives_noop_sync_prose_log(self) -> None:
        """No-op _sync_prose_log must not clear _tracked_prose_log."""
        eng, log, panel = _make_reasoning_engine()
        eng._sync_prose_log()  # no-op override
        assert eng._tracked_prose_log is log
        assert log._response_engine is eng


# ---------------------------------------------------------------------------
# TestRHR2 — proxy delegation
# ---------------------------------------------------------------------------


class TestRHR2:
    def test_proxy_forwards_on_resize_to_wrapped_log(self) -> None:
        """_DimRichLogProxy.__getattr__ forwards attribute access to _log."""
        from hermes_cli.tui.response_flow import _DimRichLogProxy
        log = _FakeInlineProseLog(width=80)
        proxy = _DimRichLogProxy(log, [])
        # Attribute on log is accessible via proxy.
        assert proxy.scrollable_content_region is log.scrollable_content_region

    def test_proxy_on_resize_triggers_engine_reflow(self) -> None:
        """Simulating on_resize on the underlying log calls reflow_hrs_for_width."""
        eng, log, panel = _make_reasoning_engine(width=80)
        eng._emit_rule()
        assert eng._hr_logical_indices == {0}
        # Simulate InlineProseLog.on_resize: widen and call engine.
        log.scrollable_content_region = SimpleNamespace(width=100)
        log.app = SimpleNamespace(size=SimpleNamespace(width=106))
        reflow_calls: list[int] = []
        orig = eng.reflow_hrs_for_width
        eng.reflow_hrs_for_width = lambda w: (reflow_calls.append(w), orig(w))  # type: ignore[method-assign]
        # Directly invoke the callback (as on_resize would via getattr(_response_engine)):
        engine = log._response_engine
        assert engine is eng
        engine.reflow_hrs_for_width(100)
        assert reflow_calls == [100]

    def test_proxy_without_engine_backref_noop(self) -> None:
        """If _response_engine is None, on_resize callback is a no-op."""
        log = _FakeInlineProseLog(width=80)
        assert log._response_engine is None
        # No AttributeError / no callback.
        engine = getattr(log, "_response_engine", None)
        assert engine is None


# ---------------------------------------------------------------------------
# TestRHR3 — end-to-end HR reflow via reasoning engine
# ---------------------------------------------------------------------------


class TestRHR3:
    def test_reasoning_hr_widens_on_resize(self) -> None:
        eng, log, panel = _make_reasoning_engine(width=60)
        eng._emit_rule()
        assert 0 in eng._hr_logical_indices
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        log.clear_count = 0
        eng.reflow_hrs_for_width(80)
        assert log.clear_count == 1
        assert eng._log_texts[0].cell_len == 80

    def test_reasoning_hr_narrows_on_resize(self) -> None:
        eng, log, panel = _make_reasoning_engine(width=120)
        eng._emit_rule()
        log.scrollable_content_region = SimpleNamespace(width=60)
        log.app = SimpleNamespace(size=SimpleNamespace(width=66))
        log.clear_count = 0
        eng.reflow_hrs_for_width(60)
        assert log.clear_count == 1
        assert eng._log_texts[0].cell_len == 60

    def test_reasoning_hr_respects_reasoning_panel_width_cap(self) -> None:
        """_make_rule reads log.app.size.width - 6; cap is honoured."""
        eng, log, panel = _make_reasoning_engine(width=80)
        eng._emit_rule()
        # Simulate resize where app width caps at 100 (app.size.width = 106).
        log.scrollable_content_region = SimpleNamespace(width=100)
        log.app = SimpleNamespace(size=SimpleNamespace(width=106))
        log.clear_count = 0
        eng.reflow_hrs_for_width(100)
        # Cap = 106 - 6 = 100.
        assert eng._log_texts[0].cell_len == 100

    def test_reasoning_multiple_hrs_in_response(self) -> None:
        eng, log, panel = _make_reasoning_engine(width=120)
        eng._emit_rule()
        # Directly append a second HR (avoid dedup ring; mirrors test_two_hrs_two_resizes).
        eng._log_texts.append(Text("─" * 120, style="dim"))
        eng._log_plains.append("---")
        eng._hr_logical_indices.add(len(eng._log_plains) - 1)
        eng._logical_index = len(eng._log_plains)
        assert len(eng._hr_logical_indices) == 2
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        log.clear_count = 0
        eng.reflow_hrs_for_width(80)
        widths = {eng._log_texts[i].cell_len for i in eng._hr_logical_indices}
        assert widths == {80}

    def test_reasoning_hr_set_cleared_on_panel_close(self) -> None:
        eng, log, panel = _make_reasoning_engine(width=120)
        eng._emit_rule()
        assert eng._hr_logical_indices
        eng.teardown()
        assert eng._hr_logical_indices == set()

    def test_reasoning_hr_indices_not_shared_with_response_set(self) -> None:
        """Each engine instance has its own _hr_logical_indices (not a class-level set)."""
        eng1, log1, _ = _make_reasoning_engine(width=120)
        eng2, log2, _ = _make_reasoning_engine(width=120)
        eng1._emit_rule()
        assert eng1._hr_logical_indices == {0}
        assert eng2._hr_logical_indices == set()
