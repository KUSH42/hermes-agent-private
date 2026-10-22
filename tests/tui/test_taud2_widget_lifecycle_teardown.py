"""Tests for widget lifecycle teardown (TAUD-2 + LIFE-V2-2 extension).

Extended from TAUD-2 implementation.
LIFE-V2-2 addition: test_resize_after_unmount_no_new_timer.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch


class TestResizeGuard:
    """LIFE-V2-2: on_resize guard against creating timers after unmount."""

    def test_resize_after_unmount_no_new_timer(self):
        """LIFE-V2-2: on_resize returns early when is_mounted=False; no set_timer called."""
        set_timer_calls = []

        stub = types.SimpleNamespace(
            is_mounted=False,
            _resize_timer=None,
            _pending_resize=None,
        )

        def fake_set_timer(delay, cb):
            set_timer_calls.append((delay, cb))
            return MagicMock()

        stub.set_timer = fake_set_timer

        with patch("hermes_cli.tui.kitty_graphics._reset_cell_px_cache"):
            from hermes_cli.tui.app import HermesApp
            event = MagicMock()
            HermesApp.on_resize(stub, event)

        assert set_timer_calls == [], "set_timer must not be called when is_mounted is False"
        assert stub._resize_timer is None

    def test_resize_mounted_creates_timer(self):
        """Mounted resize must schedule app work without owning screen delivery."""
        timer_mock = MagicMock()
        set_timer_calls = []

        stub = types.SimpleNamespace(
            is_mounted=True,
            _app_resize_timer=None,
            _pending_resize=None,
            _RESIZE_DEBOUNCE_S=0.06,
            _flush_resize=MagicMock(),
        )

        def fake_set_timer(delay, cb):
            set_timer_calls.append((delay, cb))
            return timer_mock

        stub.set_timer = fake_set_timer

        with patch("hermes_cli.tui.kitty_graphics._reset_cell_px_cache"):
            from hermes_cli.tui.app import HermesApp
            event = MagicMock()
            HermesApp.on_resize(stub, event)

        assert len(set_timer_calls) == 1
        assert stub._app_resize_timer is timer_mock
