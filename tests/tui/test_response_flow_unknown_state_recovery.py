"""Tests for _handle_unknown_state recovery in ResponseFlowEngine.

Covers TAUD-4: _prev_raw must be cleared on unknown-state recovery so the
indented-code blank-line gate works correctly on the next NORMAL line.
"""
from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock


def _make_engine():
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    log = MagicMock()
    log.write_with_source = MagicMock()
    panel = MagicMock()
    panel._msg_id = 1
    panel._prose_blocks = []
    panel.response_log = log
    panel._mount_nonprose_block = MagicMock()
    panel.app.get_css_variables.return_value = {"preview-syntax-theme": "monokai"}
    engine = ResponseFlowEngine(panel=panel)
    engine._prose_log = log
    return engine, log, panel


class TestCore4UnknownStateRecovery:
    def test_unknown_state_recovery_clears_prev_raw(self):
        """Recovery clears _prev_raw and STR5-7 keeps it cleared.

        Prod (response_flow.py:1559-1588 + 1753-1756): _handle_unknown_state
        clears _prev_raw to give the same-call IN_INDENTED_CODE blank-line gate
        a clean slate (STR3-6), then sets _recovery_happened=True so the
        process_line finally block skips the usual _prev_raw=raw assignment
        (STR5-7). Net effect: _prev_raw stays "" after a recovery turn.
        """
        engine, _log, _panel = _make_engine()
        engine._state = "BOGUS"
        engine._prev_raw = "existing line"
        engine.process_line("any")
        assert engine._prev_raw == "", "STR5-7: finally must not overwrite cleared _prev_raw on recovery"
        assert engine._recovery_happened is True
        assert engine._state == "NORMAL"

    def test_indented_code_opens_after_unknown_recovery(self):
        engine, _log, _panel = _make_engine()
        # Stale non-blank _prev_raw would block indented-code gate without the fix
        engine._state = "BOGUS"
        engine._prev_raw = "non-blank"
        # Recovery clears _prev_raw to "" before _dispatch_normal_state runs for
        # this same line, so the blank-line gate passes and IN_INDENTED_CODE opens.
        engine.process_line("    print('x')")
        assert engine._state == "IN_INDENTED_CODE"

    def test_unknown_recovery_does_not_reset_block_buf(self):
        engine, _log, _panel = _make_engine()
        buf = engine._block_buf
        # Feed a line to give _block_buf some internal state (_pending lookahead)
        engine._block_buf.process_line("buffered")
        engine._state = "BOGUS"
        engine._prev_raw = "something"
        engine.process_line("any")
        # Same object — _handle_unknown_state must not replace _block_buf
        assert engine._block_buf is buf
        # _pending was set by the earlier process_line call and must survive recovery
        assert engine._block_buf._pending is not None
