"""Timing hooks from e9898e72220: classifier, ToolPanel mount, renderer swap record into PerfRegistry."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from hermes_cli.tui import perf
from hermes_cli.tui.content_classifier import _cache_clear, classify_content
from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin


def test_classify_content_records_short_and_worker_labels() -> None:
    """Perf budgets need per-size classifier samples; a missing label hides slow classification."""
    _cache_clear()
    short = SimpleNamespace(output_raw="hello", tool_name="x", args={})
    long = SimpleNamespace(output_raw="a\n" * 300, tool_name="x", args={})
    n_short = len(perf._registry.samples("content_classify_ms"))
    n_long = len(perf._registry.samples("content_classify_worker_ms"))
    classify_content(short)
    classify_content(long)
    assert len(perf._registry.samples("content_classify_ms")) == n_short + 1
    assert len(perf._registry.samples("content_classify_worker_ms")) == n_long + 1


def test_swap_renderer_records_renderer_swap_ms() -> None:
    """The swap wrapper must time the real body so slow renderer swaps show in stats."""
    stub = MagicMock()
    n = len(perf._registry.samples("renderer_swap_ms"))
    _ToolPanelCompletionMixin._swap_renderer(stub, object, None, None)
    stub._swap_renderer_impl.assert_called_once_with(object, None, None)
    assert len(perf._registry.samples("renderer_swap_ms")) == n + 1


def test_tool_panel_on_mount_records_mount_ms() -> None:
    """Mount cost is the hot path for tool-heavy turns; the wrapper must record it."""
    from hermes_cli.tui.tool_panel._core import ToolPanel

    stub = MagicMock()
    n = len(perf._registry.samples("tool_panel_v3_mount_ms"))
    ToolPanel.on_mount(stub)
    stub._on_mount_impl.assert_called_once_with()
    assert len(perf._registry.samples("tool_panel_v3_mount_ms")) == n + 1
