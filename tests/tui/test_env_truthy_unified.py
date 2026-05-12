"""Tests for ENV-1: all boolean env flags route through is_truthy_env."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from hermes_cli.tui._env import is_truthy_env


class TestEnvTruthyUnified(unittest.TestCase):
    def test_dup_trace_accepts_true(self):
        """HERMES_DUP_TRACE=true must be truthy — the concrete bug from ENV-H1."""
        with patch.dict("os.environ", {"HERMES_DUP_TRACE": "true"}):
            assert is_truthy_env("HERMES_DUP_TRACE") is True

    def test_yolo_mode_accepts_yes(self):
        """HERMES_YOLO_MODE=yes must be truthy after ENV-1 migration."""
        with patch.dict("os.environ", {"HERMES_YOLO_MODE": "yes"}):
            assert is_truthy_env("HERMES_YOLO_MODE") is True

    def test_keystroke_log_rejects_false(self):
        """HERMES_KEYSTROKE_LOG=false must not enable logging."""
        with patch.dict("os.environ", {"HERMES_KEYSTROKE_LOG": "false"}, clear=False):
            # Ensure HERMES_CI is absent so it doesn't short-circuit
            import os
            os.environ.pop("HERMES_CI", None)
            from hermes_cli.tui.tool_panel._keystroke_log import _is_enabled
            assert _is_enabled() is False
