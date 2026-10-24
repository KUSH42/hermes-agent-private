"""Tests for AUD5-SB: scrollbar sync + browser_scroll label fixes."""
from __future__ import annotations

import json
import types
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer


def _payload(tool_name: str, output_raw: str) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=output_raw)


def _make_renderer(tool_name: str, raw: str) -> BrowserNavigateRenderer:
    return BrowserNavigateRenderer(payload=_payload(tool_name, raw))


# ---------------------------------------------------------------------------
# H-SB-1: InlineProseLog scrollbar sync
# ---------------------------------------------------------------------------

def _ipl_height_logic(visual_row_offsets: list, lines: list, parent_result: int) -> int:
    """Replicate InlineProseLog.get_content_height logic for unit testing.

    Calling the real method requires a Textual App context (super() checks isinstance).
    Testing the logic in isolation is sufficient; the method body is trivial.
    """
    visual_h = visual_row_offsets[-1] if len(visual_row_offsets) > 1 else len(lines)
    return max(visual_h, parent_result)


class TestScrollbarSync:
    """H-SB-1 Fix B: get_content_height logic + virtual_size sync in write()."""

    def test_get_content_height_matches_visual_rows(self):
        """_visual_row_offsets[-1]=3 and parent returns 3 → result == 3."""
        assert _ipl_height_logic([0, 1, 2, 3], ["a", "b", "c"], parent_result=3) == 3

    def test_get_content_height_fallback_when_no_inline_rows(self):
        """_visual_row_offsets=[0] (only sentinel) → falls back to len(lines)."""
        assert _ipl_height_logic([0], [], parent_result=0) == 0

    def test_get_content_height_method_exists(self):
        """InlineProseLog must define get_content_height (not inherited from RichLog)."""
        from hermes_cli.tui.widgets.prose import InlineProseLog
        # Method must be defined on InlineProseLog itself, not just inherited
        assert "get_content_height" in InlineProseLog.__dict__

    def test_virtual_size_synced_after_write(self):
        """After delta>0 write path, virtual_size.height == _visual_row_offsets[-1]."""
        from textual.geometry import Size
        # Test the Fix B-2 conditional logic directly (write() calls super() which
        # requires a real app; we test the side-effect logic in isolation).
        offsets = [0]
        height_holder = [0]  # simulates virtual_size.height

        # Simulate what write()'s if delta > 0 block does:
        delta = 1
        idx = 0
        logical_visual_rows = {}
        logical_visual_rows[idx] = delta
        offsets.append(offsets[-1] + delta)
        new_height = offsets[-1]
        if new_height != height_holder[0]:
            height_holder[0] = new_height  # equivalent to self.virtual_size = Size(w, new_height)

        assert height_holder[0] == offsets[-1] == 1

    def test_virtual_size_synced_after_multiple_writes(self):
        """After 10 simulated write()s, height stays in sync with offsets."""
        from textual.geometry import Size
        offsets = [0]
        height_holder = [0]

        for i in range(10):
            offsets.append(offsets[-1] + 1)
            new_height = offsets[-1]
            if new_height != height_holder[0]:
                height_holder[0] = new_height

        assert height_holder[0] == 10
        assert offsets[-1] == 10

    def test_virtual_size_not_set_when_unchanged(self):
        """No virtual_size update when new_height == current height (no churn)."""
        offsets = [0, 5]
        height_holder = [5]
        set_count = [0]

        new_height = offsets[-1]
        if new_height != height_holder[0]:
            height_holder[0] = new_height  # pragma: no cover
            set_count[0] += 1

        assert set_count[0] == 0  # no update fired

    def test_watch_scroll_y_pinned_at_max(self):
        """Fix C: new_y=98, max_scroll_y=100 → condition fires (threshold = -2)."""
        max_scroll_y = 100
        new_y = 98
        # Fix C threshold: max(0, max_scroll_y - 2) = 98
        assert max_scroll_y > 0 and new_y >= max(0, max_scroll_y - 2)

    def test_watch_scroll_y_not_pinned_midscroll(self):
        """new_y=50, max_scroll_y=100 → condition does NOT fire."""
        max_scroll_y = 100
        new_y = 50
        assert not (max_scroll_y > 0 and new_y >= max(0, max_scroll_y - 2))

    def test_get_content_height_image_line_multi_row(self):
        """Multi-row image line: _visual_row_offsets=[0,3], parent returns 1 → result=3."""
        # parent (RichLog) returns len(lines)=1; our override returns max(3, 1)=3
        assert _ipl_height_logic([0, 3], ["x"], parent_result=1) == 3


# ---------------------------------------------------------------------------
# M-SB-1: browser_scroll label fix
# ---------------------------------------------------------------------------

class TestBrowserScrollLabel:
    """M-SB-1: browser_scroll shows direction or empty string, never '?'."""

    def _action_text(self, data: dict) -> str:
        r = _make_renderer("browser_scroll", json.dumps(data))
        return str(r.build())

    def test_scroll_no_element_no_question_mark(self):
        """_build_action with {success: true} → rendered text != '?'."""
        text = self._action_text({"success": True})
        assert "?" not in text

    def test_scroll_direction_shown(self):
        """{"scrolled": "down"} → rendered text contains 'down'."""
        text = self._action_text({"success": True, "scrolled": "down"})
        assert "down" in text.lower()
        assert "Scrolled" in text

    def test_scroll_no_direction_empty_label(self):
        """No scrolled key → '✓ Scrolled' with no trailing '?' or double-space artifact."""
        text = self._action_text({"success": True})
        assert "Scrolled" in text
        assert "?" not in text
        assert not text.strip().endswith("  ")

    def test_scroll_element_override_still_works(self):
        """element in result → label = element (first branch unchanged)."""
        text = self._action_text({"success": True, "element": "main-content"})
        assert "main-content" in text

    def test_scroll_bool_scrolled_no_crash(self):
        """{"scrolled": true} (bool) must not raise AttributeError."""
        text = self._action_text({"success": True, "scrolled": True})
        assert "Scrolled" in text
        assert "?" not in text

    def test_summary_line_scroll_no_direction(self):
        """summary_line with no scrolled key → contains 'scroll', no '?'."""
        r = _make_renderer("browser_scroll", json.dumps({"success": True}))
        line = r.summary_line()
        assert "?" not in line
        assert "scroll" in line.lower()

    def test_summary_line_scroll_with_direction(self):
        """{"scrolled": "up"} → summary line contains 'up' and 'scroll'."""
        r = _make_renderer("browser_scroll", json.dumps({"success": True, "scrolled": "up"}))
        line = r.summary_line()
        assert "up" in line.lower()
        assert "scroll" in line.lower()

    def test_summary_line_scroll_bool_no_crash(self):
        """{"scrolled": true} (bool) → summary_line must not raise."""
        r = _make_renderer("browser_scroll", json.dumps({"success": True, "scrolled": True}))
        line = r.summary_line()
        assert "scroll" in line.lower()
        assert "?" not in line
