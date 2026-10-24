"""Tests for LIFE-V2-11: sdf_splash escape on hang.

SDF-2: baker.bake now runs in a thread with 10s timeout;
timeout returns without calling sys.stdout.write with cursor-hide escape.
"""
from __future__ import annotations

import sys
import threading
import types
from unittest.mock import MagicMock, patch, call


class TestSdfSplashBakeTimeout:
    """LIFE-V2-11: baker.bake timeout skips splash entirely."""

    def test_bake_timeout_returns_without_splash(self):
        """LIFE-V2-11: when bake_done.wait() returns False, run_sdf_splash returns without writing."""
        from hermes_cli.tui import sdf_splash as sdf_mod

        stdout_writes = []

        mock_event = MagicMock()
        mock_event.wait.return_value = False  # simulate timeout

        mock_thread = MagicMock()
        mock_thread.start = MagicMock()

        with patch.object(sdf_mod.threading, "Event", return_value=mock_event), \
             patch.object(sdf_mod.threading, "Thread", return_value=mock_thread), \
             patch.object(sdf_mod, "SDFBaker"), \
             patch("sys.stdout") as mock_stdout:
            mock_stdout.write = MagicMock(side_effect=lambda s: stdout_writes.append(s))

            cfg = types.SimpleNamespace(
                text="HI",
                hold_ms=400,
                morph_ms=600,
                render_mode="dissolve",
                color="#00ff66",
                total_duration_s=5.0,
            )
            sdf_mod.run_sdf_splash(cfg)

        # cursor-hide escape must not have been written
        hide_writes = [s for s in stdout_writes if "\x1b[?25l" in s]
        assert hide_writes == [], (
            "cursor-hide escape must not be written when bake times out"
        )

    def test_bake_thread_is_started(self):
        """LIFE-V2-11: bake is run in a daemon thread (start() is called)."""
        from hermes_cli.tui import sdf_splash as sdf_mod

        mock_event = MagicMock()
        mock_event.wait.return_value = False  # timeout immediately

        mock_thread = MagicMock()
        mock_thread.start = MagicMock()

        with patch.object(sdf_mod.threading, "Event", return_value=mock_event), \
             patch.object(sdf_mod.threading, "Thread", return_value=mock_thread), \
             patch.object(sdf_mod, "SDFBaker"), \
             patch("sys.stdout"):
            cfg = types.SimpleNamespace(
                text="HI",
                hold_ms=400,
                morph_ms=600,
                render_mode="dissolve",
                color="#00ff66",
                total_duration_s=5.0,
            )
            sdf_mod.run_sdf_splash(cfg)

        mock_thread.start.assert_called_once(), "bake thread must be started"
