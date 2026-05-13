"""Tests for _pop_pending_gen_for exact gen_index matching (TAUD-3)."""
from __future__ import annotations

import types
from unittest.mock import MagicMock

from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState, ToolRenderingService


def _make_view(tool_name: str, state: ToolCallState) -> ToolCallViewState:
    v = MagicMock(spec=ToolCallViewState)
    v.tool_name = tool_name
    v.state = state
    return v


def _make_service_with_views(
    views: dict[int, ToolCallViewState],
) -> ToolRenderingService:
    """Return a ToolRenderingService whose _tool_views_by_gen_index is pre-populated."""
    svc = object.__new__(ToolRenderingService)
    svc._tool_views_by_gen_index = dict(views)
    return svc


class TestPopPendingGenFor:
    def test_pop_pending_exact_gen_index_match(self):
        """Exact gen_index=1 returns the gi=1 stub, leaves gi=0 intact."""
        v0 = _make_view("bash", ToolCallState.GENERATED)
        v1 = _make_view("bash", ToolCallState.GENERATED)
        svc = _make_service_with_views({0: v0, 1: v1})

        result = svc._pop_pending_gen_for("bash", gen_index=1)

        assert result is v1
        assert 1 not in svc._tool_views_by_gen_index
        assert 0 in svc._tool_views_by_gen_index

    def test_pop_pending_fifo_fallback_when_no_index(self):
        """gen_index=None uses FIFO: returns the entry with the smallest key."""
        v0 = _make_view("bash", ToolCallState.GENERATED)
        v1 = _make_view("bash", ToolCallState.GENERATED)
        svc = _make_service_with_views({0: v0, 1: v1})

        result = svc._pop_pending_gen_for("bash", gen_index=None)

        assert result is v0
        assert 0 not in svc._tool_views_by_gen_index
        assert 1 in svc._tool_views_by_gen_index

    def test_pop_pending_no_exact_match_falls_back_to_fifo(self):
        """gen_index miss falls through to FIFO walk per concept v3.6.1.

        f1346087 deliberately restored the FIFO fallback after TAUD-3 introduced
        the gen_index param: exact-index lookup is preferred, but on miss the
        walker returns the oldest matching GENERATED entry of the same tool.
        """
        v0 = _make_view("bash", ToolCallState.GENERATED)
        svc = _make_service_with_views({0: v0})

        result = svc._pop_pending_gen_for("bash", gen_index=2)

        assert result is v0
        assert svc._tool_views_by_gen_index == {}

    def test_pop_pending_wrong_tool_name_skipped(self):
        """Exact-index match that has a different tool_name returns None; dict unchanged."""
        v0 = _make_view("write_file", ToolCallState.GENERATED)
        svc = _make_service_with_views({0: v0})

        result = svc._pop_pending_gen_for("bash", gen_index=0)

        assert result is None
        assert svc._tool_views_by_gen_index == {0: v0}

    def test_pop_pending_state_filter(self):
        """Exact-index match whose state is not GENERATED returns None; dict unchanged."""
        v0 = _make_view("bash", ToolCallState.COMPLETING)
        svc = _make_service_with_views({0: v0})

        result = svc._pop_pending_gen_for("bash", gen_index=0)

        assert result is None
        assert svc._tool_views_by_gen_index == {0: v0}
