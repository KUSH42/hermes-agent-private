"""Tests for LIFE-V2-10: kitty cell-px cache invalidates on resize.

KTY-1: _reset_cell_px_cache() called in on_resize so stale dims are cleared.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import hermes_cli.tui.kitty_graphics as kitty_graphics


class TestKittyResizeCacheInvalidation:
    """LIFE-V2-10: _cell_px_cache is cleared on every resize event."""

    def test_resize_clears_cell_px_cache(self):
        """LIFE-V2-10: set cache to stale value; call on_resize; assert cache is None."""
        kitty_graphics._cell_px_cache = (8, 16)

        stub = types.SimpleNamespace(
            is_mounted=True,
            _resize_timer=None,
            _pending_resize=None,
            _RESIZE_DEBOUNCE_S=0.06,
            _flush_resize=MagicMock(),
        )
        stub.set_timer = MagicMock(return_value=MagicMock())

        from hermes_cli.tui.app import HermesApp
        event = MagicMock()
        HermesApp.on_resize(stub, event)

        assert kitty_graphics._cell_px_cache is None, (
            "_cell_px_cache must be None after on_resize"
        )

    def test_resize_clears_cache_even_when_not_mounted(self):
        """LIFE-V2-10: cache is cleared even if is_mounted is False (reset always happens)."""
        kitty_graphics._cell_px_cache = (10, 20)

        stub = types.SimpleNamespace(
            is_mounted=False,
            _resize_timer=None,
        )
        stub.set_timer = MagicMock()

        from hermes_cli.tui.app import HermesApp
        event = MagicMock()
        HermesApp.on_resize(stub, event)

        assert kitty_graphics._cell_px_cache is None, (
            "_cell_px_cache must be cleared even when not mounted"
        )
        stub.set_timer.assert_not_called()
