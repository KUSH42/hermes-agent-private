"""MCL-1: Microcopy router tests.

Test layout:
    TestEmitToolMicrocopy       — 4 tests (MCL-1.B)
    TestNoOrphanAfterClose      — 1 test  (MCL-1.C)
    (test_browser_scroll_progress_uses_microcopy_router skipped: W-11 is the only producer
     of "↓ scrolled"; no non-W-11 producer confirmed in MCL-1.A step 0)
"""
from __future__ import annotations

import logging
import types
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.services.tool_microcopy import _find_tool_block, emit_tool_microcopy


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_block(tool_call_id: str, *, completed=False, broken=False, abandoned=False):
    block = types.SimpleNamespace(
        _tool_call_id=tool_call_id,
        _completed=completed,
        _broken=broken,
        _abandoned=abandoned,
        set_microcopy=MagicMock(),
    )
    return block


def _make_app(*blocks):
    """Return a stub app whose query() yields the given blocks."""
    app = types.SimpleNamespace()
    app.query = MagicMock(return_value=list(blocks))
    return app


# ---------------------------------------------------------------------------
# MCL-1.B tests
# ---------------------------------------------------------------------------

class TestEmitToolMicrocopy:
    def test_emit_microcopy_writes_to_open_block_footer(self):
        block = _make_block("call-1")
        app = _make_app(block)
        emit_tool_microcopy(app, tool_call_id="call-1", text="42 lines · 1.0kB")
        block.set_microcopy.assert_called_once_with("42 lines · 1.0kB")

    def test_emit_microcopy_dropped_when_block_closed(self, caplog):
        block = _make_block("call-2", completed=True)
        app = _make_app(block)
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tool_microcopy"):
            emit_tool_microcopy(app, tool_call_id="call-2", text="some text")
        block.set_microcopy.assert_not_called()
        assert any("dropped" in r.message and "closed" in r.message for r in caplog.records)

    def test_emit_microcopy_dropped_when_block_missing(self, caplog):
        app = _make_app()  # no blocks
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tool_microcopy"):
            emit_tool_microcopy(app, tool_call_id="call-unknown", text="some text")
        assert any("dropped" in r.message and "not found" in r.message for r in caplog.records)

    def test_emit_microcopy_unknown_channel_drops(self, caplog):
        block = _make_block("call-3")
        app = _make_app(block)
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tool_microcopy"):
            emit_tool_microcopy(app, tool_call_id="call-3", text="text", channel="inline")
        block.set_microcopy.assert_not_called()
        assert any("unknown channel" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# MCL-1.C tests
# ---------------------------------------------------------------------------

class TestNoOrphanAfterClose:
    def test_no_orphan_microcopy_after_block_close(self):
        """Completed block: emit_tool_microcopy must not call set_microcopy."""
        block = _make_block("call-4", completed=True)
        app = _make_app(block)
        emit_tool_microcopy(app, tool_call_id="call-4", text="leaked text")
        block.set_microcopy.assert_not_called()

    def test_no_orphan_microcopy_broken_block(self):
        block = _make_block("call-5", broken=True)
        app = _make_app(block)
        emit_tool_microcopy(app, tool_call_id="call-5", text="leaked text")
        block.set_microcopy.assert_not_called()

    def test_no_orphan_microcopy_abandoned_block(self):
        block = _make_block("call-6", abandoned=True)
        app = _make_app(block)
        emit_tool_microcopy(app, tool_call_id="call-6", text="leaked text")
        block.set_microcopy.assert_not_called()


# ---------------------------------------------------------------------------
# Import / public-API smoke test
# ---------------------------------------------------------------------------

class TestPublicApiOnStreamingToolBlock:
    def test_set_microcopy_is_importable(self):
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        assert callable(getattr(StreamingToolBlock, "set_microcopy", None))
