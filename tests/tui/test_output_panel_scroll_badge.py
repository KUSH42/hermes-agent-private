"""Tests for OutputPanelScrollBadge render and visibility — spec_scroll_chip SCR-1."""
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

import textual.dom
import textual.message_pump

from hermes_cli.tui.widgets.output_panel import (
    OutputPanel,
    OutputPanelScrollBadge,
    ScrollState,
)


def _make_mock_panel(scroll_state: ScrollState, pending_count: int) -> MagicMock:
    panel = MagicMock(spec=OutputPanel)
    panel.scroll_state = scroll_state
    panel._anchored_pending_count = pending_count
    return panel


def _call_render(mock_panel: MagicMock) -> str:
    badge = object.__new__(OutputPanelScrollBadge)
    mock_app = MagicMock()
    mock_app.query_one.return_value = mock_panel
    with patch.object(
        textual.message_pump.MessagePump,
        "app",
        new_callable=PropertyMock,
        return_value=mock_app,
    ):
        return badge.render()


class TestScrollBadgeRender(unittest.TestCase):
    def test_badge_hidden_when_anchored_with_no_new_content(self):
        panel = _make_mock_panel(ScrollState.ANCHORED, 0)
        assert _call_render(panel) == ""

    def test_badge_shown_when_anchored_with_new_content(self):
        panel = _make_mock_panel(ScrollState.ANCHORED, 3)
        assert _call_render(panel) == "↓ 3 new"

    def test_badge_hidden_when_pinned(self):
        panel = _make_mock_panel(ScrollState.PINNED, 0)
        assert _call_render(panel) == ""

    def test_badge_jumped_shows_hint(self):
        # regression guard — JUMPED branch unchanged by this fix
        panel = _make_mock_panel(ScrollState.JUMPED, 0)
        assert _call_render(panel) == "↑ jump · End to latest"

    def test_update_badge_hides_for_anchored_zero(self):
        obj = object.__new__(OutputPanel)
        obj.__dict__["_id"] = "test-op"
        # Bypass reactive setter (setter calls refresh() which requires _is_mounted);
        # write to internal storage directly so the watcher never fires.
        obj.__dict__["_reactive_scroll_state"] = ScrollState.ANCHORED
        obj._anchored_pending_count = 0
        mock_badge = MagicMock(spec=OutputPanelScrollBadge)
        with patch.object(textual.dom.DOMNode, "query_one", return_value=mock_badge):
            obj._update_scroll_badge()
        mock_badge.remove_class.assert_called_with("--visible")
        assert mock_badge.add_class.call_count == 0
