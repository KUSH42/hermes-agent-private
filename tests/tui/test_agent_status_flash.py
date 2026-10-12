"""Agent retry status must reach the TUI hint bar, or a failing endpoint looks like a hung turn."""
import inspect
from unittest.mock import MagicMock, patch

import cli as cli_mod


def test_regression_agent_retry_status_flashes_hint_bar():
    """A 404 retry loop showed only 'streaming' for 5 min; each retry must flash its message."""
    tui = MagicMock()
    tui.call_from_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
    with patch.object(cli_mod, "_hermes_app", tui):
        cli_mod.HermesCLI._on_agent_status(MagicMock(), "lifecycle", "⏳ Retrying in 2.9s (attempt 1/10)...")
    tui._flash_hint.assert_called_once()
    args, kwargs = tui._flash_hint.call_args
    assert args[0] == "⏳ Retrying in 2.9s (attempt 1/10)..."
    assert kwargs == {"level": 0, "key": "agent-status"}


def test_regression_agent_warn_status_uses_warn_level():
    """Warn-kind status (degraded side path) must be visibly marked as a warning."""
    from hermes_cli.tui.app import _FLASH_WARN
    tui = MagicMock()
    tui.call_from_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
    with patch.object(cli_mod, "_hermes_app", tui):
        cli_mod.HermesCLI._on_agent_status(MagicMock(), "warn", "compression failed")
    assert tui._flash_hint.call_args.kwargs["level"] == _FLASH_WARN


def test_regression_agent_status_noop_without_tui():
    """Classic CLI mode has no TUI; the callback must not raise on the agent thread."""
    with patch.object(cli_mod, "_hermes_app", None):
        cli_mod.HermesCLI._on_agent_status(MagicMock(), "lifecycle", "x")


def test_regression_agent_constructed_with_status_callback():
    """The callback was never passed to AIAgent, so retry status was dropped."""
    assert "status_callback=self._on_agent_status" in inspect.getsource(cli_mod.HermesCLI._init_agent)
