"""Tests for CopyableRichLog.clear() field-reset contract (CRL-1).

Uses __new__ + manual field setup to avoid mounting a Textual app.
super().clear() is patched to isolate CopyableRichLog's own field resets
from Textual internals.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch


def _make_log():
    """Construct a CopyableRichLog with the minimal fields needed to test clear()."""
    from hermes_cli.tui.widgets.renderers import CopyableRichLog

    log = CopyableRichLog.__new__(CopyableRichLog)
    log._plain_lines = []
    log._line_links = []
    log._plain_replay_index = 0
    log._source_ops = []
    log._rendered_max_width = 0
    log._wws_active = False
    log._render_width = None
    log._reflow_scheduled = False
    log._replaying = False
    log._streaming_active = False
    return log


class TestClearContract:
    def test_clear_resets_source_ops(self):
        """After write_with_source populates _source_ops, clear() must zero it."""
        from hermes_cli.tui.widgets.renderers import _WriteOp

        log = _make_log()
        # Manually populate _source_ops as write_with_source would.
        log._source_ops.append(
            _WriteOp(kind="wws", content=MagicMock(), plain="hello", link=None)
        )
        assert len(log._source_ops) == 1

        with patch.object(type(log).__mro__[1], "clear", return_value=log):
            log.clear()

        assert len(log._source_ops) == 0, (
            "CopyableRichLog.clear() must call self._source_ops.clear()"
        )

    def test_clear_resets_rendered_max_width(self):
        """After write_with_source sets _rendered_max_width > 0, clear() must zero it."""
        log = _make_log()
        log._rendered_max_width = 120
        assert log._rendered_max_width == 120

        with patch.object(type(log).__mro__[1], "clear", return_value=log):
            log.clear()

        assert log._rendered_max_width == 0, (
            "CopyableRichLog.clear() must assign self._rendered_max_width = 0"
        )
