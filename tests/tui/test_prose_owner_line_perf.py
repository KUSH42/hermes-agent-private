"""Tests for the O(log N) _owner_line_for_visual_y prefix-sum optimisation (EXC-M2).

Classes:
  TestOwnerLineEquivalence   — fuzz + sentinel correctness (2 tests)
  TestVisualRowOffsetsInvariant — prefix-sum stays in sync (3 tests)
  TestOwnerLinePerf           — time budget sanity check (1 test)
Total: 6 tests
"""

from __future__ import annotations

import random
import time

import pytest

# ---------------------------------------------------------------------------
# Widget factory (mirrors test_inline_prose.py pattern)
# ---------------------------------------------------------------------------

def _make_test_widget_class(width: int = 80):
    """Return a test subclass of InlineProseLog with a fixed scrollable_content_region."""
    from hermes_cli.tui.widgets import InlineProseLog
    from textual.geometry import Region

    class _TestWidget(InlineProseLog):
        _test_width: int = width

        @property
        def scrollable_content_region(self):  # type: ignore[override]
            return Region(0, 0, self._test_width, 100)

    return _TestWidget


def _make_widget(width: int = 80):
    """Create a minimal InlineProseLog for unit tests (no Textual app needed)."""
    cls = _make_test_widget_class(width)
    return cls(markup=False, highlight=False, wrap=True)


# ---------------------------------------------------------------------------
# Reference (old linear-walk) implementation — used only in the fuzz test.
# ---------------------------------------------------------------------------

def _owner_line_linear(widget, content_y: int) -> tuple[int, int]:
    """Original O(N) implementation — reference for the fuzz test."""
    cumulative = 0
    for logical_idx in range(widget._logical_count):
        n_rows = widget._logical_visual_rows.get(logical_idx, 1)
        if cumulative + n_rows > content_y:
            is_inline = logical_idx in widget._inline_lines
            return (logical_idx if is_inline else -1, content_y - cumulative)
        cumulative += n_rows
    return (-1, 0)


# ---------------------------------------------------------------------------
# TestOwnerLineEquivalence
# ---------------------------------------------------------------------------

class TestOwnerLineEquivalence:
    """New bisect implementation must return the same tuple as the linear walk."""

    def test_owner_line_matches_old_implementation_for_random_inputs(self):
        """Fuzz: random _logical_visual_rows, all lines inline; bisect == linear for every query."""
        random.seed(0)
        widget = _make_widget()

        # Build a random layout: 20 logical lines, 1–4 visual rows each.
        n_lines = 20
        from hermes_cli.tui.inline_prose import TextSpan
        from rich.text import Text

        row_counts = [random.randint(1, 4) for _ in range(n_lines)]
        for i, rows in enumerate(row_counts):
            widget._logical_visual_rows[i] = rows
            # Mark every line as inline so bisect returns the real index (not -1).
            widget._inline_lines[i] = [TextSpan(text=Text(f"line{i}"))]
        widget._logical_count = n_lines
        # Rebuild prefix-sum (simulating what on_resize would do after bulk mutation).
        widget._rebuild_visual_row_offsets()

        total_visual = sum(row_counts)
        # Query every valid visual row index (in-bounds only).
        # Out-of-bounds behaviour intentionally differs: bisect clamps to the last
        # logical line (see spec behavior table row 6), while the old linear walk
        # returns (-1, 0).  Equivalence is only guaranteed for 0 <= content_y < total_visual.
        for content_y in range(total_visual):
            expected = _owner_line_linear(widget, content_y)
            got = widget._owner_line_for_visual_y(content_y)
            assert got == expected, (
                f"content_y={content_y}: bisect={got} != linear={expected}"
            )

    def test_owner_line_plain_text_returns_sentinel(self):
        """Logical line not in _inline_lines → first element of tuple is -1."""
        widget = _make_widget()
        widget._logical_count = 3
        widget._logical_visual_rows = {0: 1, 1: 2, 2: 1}
        # No entries in _inline_lines → all plain text lines.
        widget._rebuild_visual_row_offsets()

        # All queries must return sentinel -1 in the first element.
        for content_y in range(4):
            result = widget._owner_line_for_visual_y(content_y)
            assert result[0] == -1, (
                f"content_y={content_y}: expected sentinel -1, got {result[0]}"
            )


# ---------------------------------------------------------------------------
# TestVisualRowOffsetsInvariant
# ---------------------------------------------------------------------------

class TestVisualRowOffsetsInvariant:
    """_visual_row_offsets must stay consistent with _logical_visual_rows."""

    def _assert_invariant(self, widget) -> None:
        """Assert _visual_row_offsets[i] == sum of first i _logical_visual_rows entries."""
        n = widget._logical_count
        assert len(widget._visual_row_offsets) == n + 1, (
            f"offsets length {len(widget._visual_row_offsets)} != _logical_count+1 = {n + 1}"
        )
        expected = 0
        for i in range(n):
            assert widget._visual_row_offsets[i] == expected, (
                f"offsets[{i}]={widget._visual_row_offsets[i]} expected {expected}"
            )
            expected += widget._logical_visual_rows.get(i, 1)
        assert widget._visual_row_offsets[n] == expected

    def test_visual_row_offsets_invariant_after_reflow(self):
        """After _do_reflow, prefix-sum satisfies the invariant for all i."""
        from hermes_cli.tui.inline_prose import TextSpan
        from rich.text import Text

        widget = _make_widget()
        # Populate a few lines via write_inline (these get replayed in _do_reflow).
        for i in range(5):
            widget.write_inline([TextSpan(text=Text(f"line {i}"))])

        # Simulate a reflow.
        widget._do_reflow()

        self._assert_invariant(widget)

    def test_visual_row_offsets_updated_on_write_inline(self):
        """Each write_inline call appends to _visual_row_offsets incrementally."""
        from hermes_cli.tui.inline_prose import TextSpan
        from rich.text import Text

        widget = _make_widget()
        assert widget._visual_row_offsets == [0]

        widget.write_inline([TextSpan(text=Text("first line"))])
        assert len(widget._visual_row_offsets) == widget._logical_count + 1

        widget.write_inline([TextSpan(text=Text("second line"))])
        assert len(widget._visual_row_offsets) == widget._logical_count + 1

        self._assert_invariant(widget)

    def test_visual_row_offsets_updated_on_resize(self):
        """on_resize calls _rebuild_visual_row_offsets; invariant holds after resize."""
        from hermes_cli.tui.inline_prose import TextSpan
        from rich.text import Text
        from textual import events
        from textual.geometry import Size

        widget = _make_widget()
        for i in range(4):
            widget.write_inline([TextSpan(text=Text(f"x" * (10 * (i + 1))))])

        # Directly mutate _logical_visual_rows as on_resize does (non-incremental).
        for idx in widget._inline_lines:
            widget._logical_visual_rows[idx] = 2

        # Trigger rebuild via _rebuild_visual_row_offsets (mirrors on_resize behaviour).
        widget._rebuild_visual_row_offsets()

        self._assert_invariant(widget)


# ---------------------------------------------------------------------------
# TestOwnerLinePerf
# ---------------------------------------------------------------------------

class TestOwnerLinePerf:
    """Time-budget sanity check for the O(log N) path."""

    def test_owner_line_perf_under_threshold(self):
        """N=1000 lines, 1000 _owner_line_for_visual_y calls; total time < 50 ms."""
        from hermes_cli.tui.inline_prose import TextSpan
        from rich.text import Text

        widget = _make_widget()
        n = 1000
        for i in range(n):
            widget._logical_visual_rows[i] = 1
            widget._inline_lines[i] = [TextSpan(text=Text(f"l{i}"))]
        widget._logical_count = n
        widget._rebuild_visual_row_offsets()

        # Warm the bisect path.
        widget._owner_line_for_visual_y(0)

        start = time.perf_counter()
        for content_y in range(n):
            widget._owner_line_for_visual_y(content_y)
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 50, (
            f"1000 _owner_line_for_visual_y calls took {elapsed_ms:.1f} ms (threshold 50 ms)"
        )
