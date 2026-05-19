"""Tests for spec_eopd3_image_tail_dup — EOPD3-IT-1.

Path B: prose at _last_prose_idx, image-tail rows after it.
Replaces pinned test_extension_with_image_tail_falls_through_to_append.
"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine
from hermes_cli.tui.inline_prose import ImageSpan


# ---------------------------------------------------------------------------
# Stub with _inline_lines support
# ---------------------------------------------------------------------------


class _StubProseLog:
    def __init__(self, width: int = 186) -> None:
        self._content_width = width
        self.calls: list[tuple] = []
        self._inline_lines: dict = {}
        self.scroll_offset = SimpleNamespace(y=0)
        self.max_scroll_y = 0

    @property
    def scrollable_content_region(self):
        from textual.geometry import Region
        return Region(0, 0, self._content_width, 100)

    @property
    def size(self):
        from textual.geometry import Size
        return Size(self._content_width, 100)

    @property
    def app(self):
        return SimpleNamespace(size=SimpleNamespace(width=self._content_width + 6))

    def write_with_source(self, styled, plain, *a, **kw) -> None:
        self.calls.append(("wws", plain))

    def write(self, content, *a, **kw) -> None:
        self.calls.append(("write",))

    def clear(self) -> None:
        self.calls.append(("clear",))

    @property
    def lines(self):
        return []


def _make_engine() -> tuple[ResponseFlowEngine, _StubProseLog]:
    stub = _StubProseLog()
    panel = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    panel.current_prose_log = MagicMock(return_value=stub)
    panel.response_log = stub
    eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
    eng._init_fields()
    eng._panel = panel
    eng._prose_log = stub
    eng._tracked_prose_log = stub
    eng._skin_vars = {}
    eng._pygments_theme = "monokai"
    eng._math_enabled = False
    eng._math_renderer_mode = "unicode"
    eng._math_dpi = 150
    eng._math_max_rows = 12
    eng._mermaid_enabled = False
    eng._citations_enabled = False
    eng._emoji_registry = None
    eng._emoji_images_enabled = False
    eng._DUP_TRACE_ENABLED = False
    return eng, stub


def _wp(eng: ResponseFlowEngine, plain: str) -> None:
    eng._write_prose(Text(plain), plain)


def _inject_image_tail(eng: ResponseFlowEngine, stub: _StubProseLog) -> int:
    """Append a fake image row to eng and stub._inline_lines. Returns the new index."""
    idx = len(eng._log_plains)
    img_span = ImageSpan(image_path=Path("/dev/null"), cell_width=1)
    eng._log_texts.append(Text(""))
    eng._log_plains.append("")
    eng._logical_index += 1
    stub._inline_lines[idx] = [img_span]
    return idx


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestPathB:
    def test_extension_with_image_tail_rewrites_prose_in_place(self) -> None:
        """Path B: prose extended + image tail → no duplicate, log stays same length."""
        eng, stub = _make_engine()
        a = "alpha bravo charlie delta echo foxtrot golf hotel"
        _wp(eng, a)
        prose_idx = len(eng._log_plains) - 1
        _inject_image_tail(eng, stub)
        log_len_before = len(eng._log_plains)
        b = a + " india juliet"
        _wp(eng, b)
        assert len(eng._log_plains) == log_len_before, "no new row appended"
        assert eng._log_plains[prose_idx] == b

    def test_extension_with_image_tail_preserves_image_span(self) -> None:
        """ImageSpan entry in _inline_lines is unchanged after Path B rewrite."""
        eng, stub = _make_engine()
        a = "alpha bravo charlie"
        _wp(eng, a)
        img_idx = _inject_image_tail(eng, stub)
        original_entry = stub._inline_lines[img_idx]
        b = a + " delta echo"
        _wp(eng, b)
        assert stub._inline_lines[img_idx] is original_entry

    def test_extension_with_multiple_image_tail_rows(self) -> None:
        """Two image tail rows; both preserved, prose rewritten."""
        eng, stub = _make_engine()
        a = "alpha bravo charlie"
        _wp(eng, a)
        prose_idx = len(eng._log_plains) - 1
        img1 = _inject_image_tail(eng, stub)
        img2 = _inject_image_tail(eng, stub)
        b = a + " delta"
        _wp(eng, b)
        assert eng._log_plains[prose_idx] == b
        assert img1 in stub._inline_lines
        assert img2 in stub._inline_lines

    def test_extension_with_mixed_tail_falls_through_to_append(self) -> None:
        """Non-image row between prose and image tail → Path B guard fails → append."""
        eng, stub = _make_engine()
        a = "alpha bravo charlie"
        _wp(eng, a)
        # Plain text row after prose (not in _inline_lines).
        eng._log_texts.append(Text("some other row"))
        eng._log_plains.append("some other row")
        eng._logical_index += 1
        # Now inject an image beyond that.
        _inject_image_tail(eng, stub)
        log_len_before = len(eng._log_plains)
        b = a + " delta echo"
        _wp(eng, b)
        # Falls through to append because the mixed tail doesn't satisfy the guard.
        assert len(eng._log_plains) == log_len_before + 1

    def test_rewrite_prose_at_index_calls_ring_rewrite(self) -> None:
        """_rewrite_prose_at_index uses _ring_rewrite, not _replay_log_no_inline."""
        eng, stub = _make_engine()
        _wp(eng, "alpha bravo charlie")
        ring_calls: list[tuple[str, str]] = []
        orig_rr = eng._ring_rewrite
        eng._ring_rewrite = lambda old, new: (ring_calls.append((old, new)), orig_rr(old, new))  # type: ignore[method-assign]
        replay_calls: list[int] = [0]
        eng._replay_log_no_inline = lambda: replay_calls.__setitem__(0, replay_calls[0] + 1)  # type: ignore[method-assign]
        eng._rewrite_prose_at_index(0, "alpha bravo charlie delta")
        assert len(ring_calls) == 1
        assert replay_calls[0] == 0  # _replay_log_no_inline NOT called

    def test_rewrite_prose_at_index_width_unchanged(self) -> None:
        """Log length is unchanged after _rewrite_prose_at_index."""
        eng, stub = _make_engine()
        _wp(eng, "alpha bravo")
        n = len(eng._log_plains)
        eng._rewrite_prose_at_index(0, "alpha bravo charlie")
        assert len(eng._log_plains) == n

    def test_rewrite_prose_at_index_empty_inline_lines_falls_through(self) -> None:
        """_inline_lines empty (no image rows) → Path B guard fails → append."""
        eng, stub = _make_engine()
        a = "alpha bravo charlie"
        _wp(eng, a)
        # Manually set _last_prose_idx to simulate prose NOT at tail.
        eng._log_texts.append(Text("placeholder"))
        eng._log_plains.append("placeholder")
        eng._logical_index += 1
        # _inline_lines is still empty → no image tail → guard fails.
        log_len_before = len(eng._log_plains)
        b = a + " delta"
        # Drive commit_paragraph directly to avoid _write_prose filtering.
        eng.commit_paragraph(Text(b), b, kind="prose")
        assert len(eng._log_plains) == log_len_before + 1

    def test_rewrite_ring_rotation_not_triggered(self) -> None:
        """_rewrite_prose_at_index should NOT rotate the ring (no ring eviction)."""
        eng, stub = _make_engine()
        _wp(eng, "alpha bravo charlie")
        ring_before = dict(eng._dup_body_ring)
        eng._rewrite_prose_at_index(0, "alpha bravo charlie delta")
        # Ring still has one entry (same slot, updated norm), not 2.
        assert len(eng._dup_body_ring) == len(ring_before)

    def test_rewrite_inherits_in_reasoning_flow(self) -> None:
        """ReasoningFlowEngine inherits _rewrite_prose_at_index without override."""
        from hermes_cli.tui.response_flow import ReasoningFlowEngine
        assert "_rewrite_prose_at_index" not in ReasoningFlowEngine.__dict__
        assert hasattr(ReasoningFlowEngine, "_rewrite_prose_at_index")

    def test_assert_log_invariant_passes_post_rewrite(self) -> None:
        """_assert_log_invariant green after Path B rewrite (no exception)."""
        eng, stub = _make_engine()
        _wp(eng, "alpha bravo charlie")
        prose_idx = len(eng._log_plains) - 1
        _inject_image_tail(eng, stub)
        b = "alpha bravo charlie delta"
        _wp(eng, b)
        # _assert_log_invariant is called inside _rewrite_prose_at_index; if it
        # raised, the _wp call above would have propagated the exception.
        assert eng._log_plains[prose_idx] == b
