"""Tests for STREAM-DUP-IMG-1: _rewrite_text_at in-place prose rewrite.

Verifies that _rewrite_text_at patches widget state in place rather than
appending a new visual row, fixing the duplication in copy_content() and
the inflated virtual_size that occurred when a response contained an inline
image and the EOPD-3 ratchet emitted prefix-extending paragraphs.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console
from rich.segment import Segment
from rich.text import Text
from textual.geometry import Region, Size
from textual.strip import Strip

from hermes_cli.tui.widgets.prose import InlineProseLog
from hermes_cli.tui.widgets.renderers import _WriteOp


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_prose_log(width: int = 80) -> InlineProseLog:
    """Create a testable InlineProseLog stub without a running app.

    Overrides app/scrollable_content_region/size/refresh so the widget can
    run its logic without a Textual event loop.
    """

    class _StubLog(InlineProseLog):
        _test_width: int = width
        auto_scroll = False

        @property
        def scrollable_content_region(self):  # type: ignore[override]
            return Region(0, 0, self._test_width, 100)

        @property
        def size(self):  # type: ignore[override]
            return Size(self._test_width, 100)

        @property
        def app(self):  # type: ignore[override]
            if not hasattr(self, "_mock_app"):
                m = MagicMock()
                m.console = Console(
                    force_terminal=False,
                    width=self._test_width,
                    highlight=False,
                )
                self._mock_app = m
            return self._mock_app

        @property
        def container_size(self):  # type: ignore[override]
            # Return a tall container so max_scroll_y stays 0 for unmounted widget,
            # preventing _apply_write_to_log from misdetecting "scrolled up".
            return Size(self._test_width, 10_000)

        def refresh(self, *args, **kwargs) -> None:  # type: ignore[override]
            pass

    widget = _StubLog(markup=False, highlight=False, wrap=True)
    widget._render_width = width
    widget._size_known = True
    return widget


def _prime_log(log: InlineProseLog, plain: str, text: "Text | None" = None) -> None:
    """Manually inject one logical prose entry into the log's parallel arrays.

    Sets _logical_count=1, _plain_lines=[plain], _line_links=[None],
    _logical_visual_rows={0:1}, _visual_row_offsets=[0,1], and appends one
    Strip to self.lines. This bypasses write() (which needs a mounted app to
    produce delta > 0) and puts the widget in the state that _rewrite_text_at
    expects as its precondition.
    """
    if text is None:
        text = Text(plain)
    strip = Strip([Segment(plain)])
    log.lines.append(strip)
    log._plain_lines.append(plain)
    log._line_links.append(None)
    log._source_ops.append(_WriteOp(kind="wws", content=text, plain=plain, link=None))
    log._logical_visual_rows[0] = 1
    log._visual_row_offsets = [0, 1]
    log._logical_count = 1


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

class TestRewriteTextAtInPlace:
    """11 unit tests for InlineProseLog._rewrite_text_at."""

    def test_rewrite_text_at_does_not_append_to_plain_lines(self):
        """Rewrite must not grow _plain_lines — fails against pre-fix code."""
        log = _make_prose_log()
        _prime_log(log, "original text")

        log._rewrite_text_at(0, Text("updated text"), "updated text")

        assert len(log._plain_lines) == 1

    def test_rewrite_text_at_patches_plain_lines_in_place(self):
        """_plain_lines[0] holds the new plain after rewrite."""
        log = _make_prose_log()
        _prime_log(log, "original")

        log._rewrite_text_at(0, Text("patched"), "patched")

        assert log._plain_lines[0] == "patched"

    def test_rewrite_text_at_preserves_logical_count(self):
        """_logical_count must not change after a rewrite."""
        log = _make_prose_log()
        _prime_log(log, "hello")
        before = log._logical_count

        log._rewrite_text_at(0, Text("hello world"), "hello world")

        assert log._logical_count == before

    def test_rewrite_text_at_updates_logical_visual_rows(self):
        """_logical_visual_rows[0] reflects the new rendered row count."""
        log = _make_prose_log(width=80)
        _prime_log(log, "short")

        log._rewrite_text_at(0, Text("short"), "short")

        # Row count must be at least 1.
        assert log._logical_visual_rows[0] >= 1

    def test_rewrite_text_at_rebuilds_visual_row_offsets(self):
        """_visual_row_offsets[-1] equals the sum of _logical_visual_rows after rewrite."""
        log = _make_prose_log()
        _prime_log(log, "x")

        log._rewrite_text_at(0, Text("x extended"), "x extended")

        expected = sum(log._logical_visual_rows.get(i, 1) for i in range(log._logical_count))
        assert log._visual_row_offsets[-1] == expected

    def test_rewrite_text_at_updates_virtual_size(self):
        """virtual_size.height equals _visual_row_offsets[-1] after rewrite."""
        log = _make_prose_log()
        _prime_log(log, "y")

        log._rewrite_text_at(0, Text("y extended"), "y extended")

        assert log.virtual_size.height == log._visual_row_offsets[-1]

    def test_rewrite_text_at_splices_self_lines(self):
        """len(self.lines) matches new_row_count after in-place splice (no append)."""
        log = _make_prose_log()
        _prime_log(log, "one line")
        before = len(log.lines)

        log._rewrite_text_at(0, Text("one line updated"), "one line updated")

        # Should not have grown beyond what the new render produces.
        assert len(log.lines) == log._logical_visual_rows[0]
        # Sanity: was 1 before; still exactly 1 for a single-row update.
        assert len(log.lines) >= 1

    def test_rewrite_text_at_preserves_inline_image_at_other_index(self):
        """_inline_lines at other indices is not touched by a rewrite of idx 0."""
        log = _make_prose_log()
        _prime_log(log, "prose line")
        sentinel = object()
        log._inline_lines[5] = sentinel  # arbitrary inline slot

        log._rewrite_text_at(0, Text("prose line updated"), "prose line updated")

        assert log._inline_lines[5] is sentinel

    def test_rewrite_text_at_patches_source_op_in_place(self):
        """_source_ops length is unchanged and the wws op carries the new content."""
        log = _make_prose_log()
        _prime_log(log, "original")
        before_len = len(log._source_ops)
        new_text = Text("updated")

        log._rewrite_text_at(0, new_text, "updated")

        assert len(log._source_ops) == before_len
        wws_ops = [op for op in log._source_ops if op.kind == "wws"]
        assert len(wws_ops) >= 1
        assert wws_ops[0].plain == "updated"

    def test_copy_content_after_rewrite_has_single_entry(self):
        """copy_content() returns only the new plain after a rewrite (no snapshots)."""
        log = _make_prose_log()
        _prime_log(log, "snapshot 1")

        log._rewrite_text_at(0, Text("snapshot 2"), "snapshot 2")

        content = log.copy_content()
        assert content == "snapshot 2"
        # Verify no "snapshot 1" survives — the old value must be gone.
        assert "snapshot 1" not in content

    def test_repeated_rewrites_no_growth(self):
        """Three consecutive rewrites of idx 0 produce no growth in parallel arrays."""
        log = _make_prose_log()
        _prime_log(log, "T0")

        log._rewrite_text_at(0, Text("T1"), "T1")
        log._rewrite_text_at(0, Text("T2"), "T2")
        log._rewrite_text_at(0, Text("T3"), "T3")

        assert len(log._plain_lines) == 1
        assert log._logical_count == 1
        assert log._plain_lines[0] == "T3"
        assert log.virtual_size.height == log._logical_visual_rows.get(0, 1)


# ---------------------------------------------------------------------------
# Bounds / error-path tests
# ---------------------------------------------------------------------------

class TestRewriteTextAtGuards:
    """Bounds check and error-path behaviour."""

    def test_out_of_range_index_logs_warning_and_returns(self, caplog):
        """logical_index >= _logical_count emits a warning and does not crash."""
        import logging
        log = _make_prose_log()
        _prime_log(log, "hello")

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.widgets.prose"):
            log._rewrite_text_at(99, Text("ignored"), "ignored")

        assert any("out of range" in r.message for r in caplog.records)
        # State must be unchanged.
        assert log._plain_lines[0] == "hello"

    def test_render_failure_logs_exception_and_returns(self, caplog):
        """If _render_text_to_strips raises, method logs and leaves state intact."""
        import logging
        log = _make_prose_log()
        _prime_log(log, "safe")

        with patch.object(log, "_render_text_to_strips", side_effect=RuntimeError("boom")):
            with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.widgets.prose"):
                log._rewrite_text_at(0, Text("new"), "new")

        # Exception is logged.
        assert any("_render_text_to_strips failed" in r.message for r in caplog.records)
        # State unchanged — no partial corruption.
        assert log._plain_lines[0] == "safe"
        assert len(log._plain_lines) == 1


# ---------------------------------------------------------------------------
# Integration regression test
# ---------------------------------------------------------------------------

class TestRegressionStreamDupImg1:
    """STREAM-DUP-IMG-1: EOPD-3 prefix extensions with inline image don't duplicate."""

    def test_regression_stream_dup_img_1_eopd3_with_image_no_dup(self):
        """Engine _apply_write_to_log N-times with inline image → single plain entry.

        Simulates the EOPD-3 ratchet scenario: prose entry exists at logical_index=0,
        an inline image is present (has_inline_anywhere=True), and N successive calls
        to _apply_write_to_log extend the prose in place. After N rewrites:
        - copy_content() must contain exactly one prose snapshot (no chain of T1..TN).
        - virtual_size.height must equal the actual rendered row count.
        """
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        # Build a stub log that supports the full _rewrite_text_at path.
        log = _make_prose_log(width=80)
        _prime_log(log, "initial prose")
        # Plant an inline image so has_inline_anywhere=True in _apply_write_to_log.
        log._inline_lines[0] = [object()]  # minimal sentinel; not actually rendered

        # Wire engine to use our stub log.
        panel = MagicMock()
        panel.app._thread_id = threading.get_ident()
        panel.app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
        panel.current_prose_log = MagicMock(return_value=log)
        panel.response_log = log

        eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
        eng._init_fields()
        eng._panel = panel
        eng._prose_log = log
        eng._tracked_prose_log = log
        eng._skin_vars = {}
        eng._pygments_theme = "monokai"
        eng._math_enabled = False
        eng._math_renderer_mode = "unicode"
        eng._math_dpi = 150
        eng._math_max_rows = 12

        # Prime engine-side log arrays to match the widget state.
        initial_text = Text("initial prose")
        eng._log_texts.append(initial_text)
        eng._log_plains.append("initial prose")
        eng._logical_index = 1

        # Simulate N EOPD-3 prefix extensions.
        extensions = [
            "initial prose extended",
            "initial prose extended further",
            "initial prose extended even more",
        ]
        for ext in extensions:
            eng._apply_write_to_log(0, Text(ext))

        content = log.copy_content()
        # Must contain exactly one entry — the final extension.
        lines = [ln for ln in content.split("\n") if ln.strip()]
        assert len(lines) == 1, f"Expected 1 line, got {len(lines)}: {lines!r}"
        assert extensions[-1] in content

        # virtual_size.height must match the actual rendered row count.
        assert log.virtual_size.height == log._visual_row_offsets[-1]
        assert log.virtual_size.height == len(log.lines)
