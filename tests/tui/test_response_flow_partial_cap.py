"""Tests for LIFE-V2-5: _partial capped at 64 KiB.

STR-PARTIAL-UNBOUNDED: self._partial grows without bound on very long lines.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch


def _make_rf_stub():
    """Minimal stub for ResponseFlowEngine.feed()."""
    stub = types.SimpleNamespace(
        _detached=False,
        _partial="",
        _active_block=None,
        _state="IDLE",
    )

    def fake_reset_fence_state():
        pass

    def fake_clear_partial_preview():
        stub._partial = ""

    def fake_route_partial(fragment: str):
        pass

    stub._reset_fence_state = fake_reset_fence_state
    stub._clear_partial_preview = fake_clear_partial_preview
    stub._route_partial = fake_route_partial
    return stub


class TestPartialCap:
    """LIFE-V2-5: _partial buffer is capped at 64 KiB."""

    def test_partial_capped_at_65536(self):
        """LIFE-V2-5: feeding a 100 KiB chunk keeps _partial at <= 65536 bytes."""
        from hermes_cli.tui.response_flow import ResponseFlowEngine as ResponseFlow

        stub = _make_rf_stub()

        chunk = "x" * (100 * 1024)  # 100 KiB, no newline
        ResponseFlow.feed(stub, chunk)

        assert len(stub._partial) <= 65536, (
            f"_partial must be capped at 65536 bytes, got {len(stub._partial)}"
        )

    def test_partial_cap_warning_logged(self):
        """LIFE-V2-5: exceeding 64 KiB logs a [STREAM-BUF] warning."""
        import hermes_cli.tui.response_flow as rf_mod
        from hermes_cli.tui.response_flow import ResponseFlowEngine as ResponseFlow

        stub = _make_rf_stub()
        stub._partial = "a" * 60000  # pre-fill near limit

        warning_msgs = []
        original_warning = rf_mod._log.warning

        def capture_warning(msg, *a, **kw):
            warning_msgs.append(msg)

        rf_mod._log.warning = capture_warning
        try:
            chunk = "b" * 10000  # push over 65536
            ResponseFlow.feed(stub, chunk)
        finally:
            rf_mod._log.warning = original_warning

        assert any("[STREAM-BUF]" in msg for msg in warning_msgs), (
            "_log.warning with [STREAM-BUF] must be called when partial overflows"
        )

    def test_partial_cap_retains_tail(self):
        """LIFE-V2-5: after cap, _partial contains the last 65536 bytes (tail)."""
        from hermes_cli.tui.response_flow import ResponseFlowEngine as ResponseFlow

        stub = _make_rf_stub()
        stub._partial = "a" * 60000

        chunk = "b" * 10000
        with patch("hermes_cli.tui.response_flow._log"):
            ResponseFlow.feed(stub, chunk)

        assert stub._partial.endswith("b" * min(5464, len(stub._partial))), (
            "_partial must contain the tail (newest bytes) after cap"
        )
        assert len(stub._partial) == 65536
