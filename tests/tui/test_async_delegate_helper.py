"""Tests for the shared _async_delegate helper (spec ADEL-1..3)."""
from __future__ import annotations

import logging
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.services._async_delegate import _async_delegate
from hermes_cli.tui.services.feedback import WARN as _WARN


def _make_app() -> MagicMock:
    app = MagicMock()
    app._flash_hint = MagicMock()

    def _run_worker(fn, **kw):
        fn()
    app.run_worker = MagicMock(side_effect=_run_worker)
    return app


def _flash_calls_via_scft(scft_mock: MagicMock) -> list[tuple[tuple, dict]]:
    """Return (args, kwargs) of every _scft call targeting app._flash_hint."""
    out: list[tuple[tuple, dict]] = []
    for call in scft_mock.call_args_list:
        if len(call.args) >= 2 and getattr(call.args[1], "_mock_name", "") == "_flash_hint" \
                or (len(call.args) >= 2 and getattr(call.args[1], "__name__", None) == "_flash_hint"):
            out.append((call.args, call.kwargs))
        else:
            # Heuristic: _scft(app, app._flash_hint, msg, dur, level=...) — second arg is mock attr
            if len(call.args) >= 2 and call.args[1] is call.args[0]._flash_hint:
                out.append((call.args, call.kwargs))
    return out


# ---------- helper-only tests ----------

def test_helper_success_flashes_ok():
    """rc==0 path flashes 'ok' with no WARN level (asserts absence of level kwarg)."""
    app = _make_app()
    bridge = MagicMock(return_value=(0, "", ""))
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(app, kind="kanban", args=["edit"], delegate_sync=bridge)
    # Find flash call
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint]
    assert len(flash) == 1
    msg = flash[0].args[2]
    assert msg == "kanban edit: ok"
    # DD-4 absence assertion: no level kwarg AND no level positional
    assert "level" not in flash[0].kwargs
    assert len(flash[0].args) == 4  # app, fn, msg, dur — no extra positional


def test_helper_nonzero_default_flashes_rc():
    """rc != 0 default branch flashes with first stderr line + WARN kwarg."""
    app = _make_app()
    bridge = MagicMock(return_value=(2, "", "boom\nmore"))
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(app, kind="kanban", args=["edit"], delegate_sync=bridge)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert flash.args[2] == "kanban edit failed (rc=2): boom"
    # DD-4 presence assertion
    assert flash.kwargs.get("level") == _WARN


def test_helper_nonzero_empty_stderr_uses_see_logs():
    app = _make_app()
    bridge = MagicMock(return_value=(2, "", ""))
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(app, kind="curator", args=["status"], delegate_sync=bridge)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert "see logs" in flash.args[2]


def test_helper_timeout_flashes_timeout(caplog):
    """Encodes WHY (operator forensics): log record carries kind + args repr."""
    app = _make_app()
    bridge = MagicMock(side_effect=subprocess.TimeoutExpired(cmd=["hermes"], timeout=5))
    caplog.set_level(logging.INFO, logger="hermes_cli.tui.services._async_delegate")
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(app, kind="kanban", args=["edit"], delegate_sync=bridge)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert flash.args[2] == "kanban edit: timeout"
    assert flash.kwargs.get("level") == _WARN
    # Forensic assertion: log record args include kind + args list
    rec = next(r for r in caplog.records if "delegate timed out" in r.getMessage())
    assert "kanban" in rec.getMessage()
    assert "edit" in rec.getMessage()


def test_helper_filenotfound_flashes_path_hint(caplog):
    """FNF flash + log record carries kind."""
    app = _make_app()
    bridge = MagicMock(side_effect=FileNotFoundError("hermes"))
    caplog.set_level(logging.INFO, logger="hermes_cli.tui.services._async_delegate")
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(app, kind="curator", args=["edit"], delegate_sync=bridge)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert "hermes CLI not on PATH" in flash.args[2]
    assert flash.kwargs.get("level") == _WARN
    rec = next(r for r in caplog.records if "console script not found" in r.getMessage())
    assert "curator" in rec.getMessage()


def test_helper_special_case_wins_over_default_rc_flash():
    """When special_case_rc_nonzero returns a string, default rc!=0 flash is suppressed."""
    app = _make_app()
    bridge = MagicMock(return_value=(2, "", "task is archived"))
    sc = MagicMock(return_value="custom message")
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(
            app, kind="kanban", args=["edit"], delegate_sync=bridge,
            special_case_rc_nonzero=sc,
        )
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert flash.args[2] == "custom message"
    assert flash.kwargs.get("level") == _WARN
    sc.assert_called_once_with("task is archived")


def test_helper_special_case_returns_none_falls_through():
    app = _make_app()
    bridge = MagicMock(return_value=(2, "", "permission denied"))
    sc = MagicMock(return_value=None)
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(
            app, kind="kanban", args=["edit"], delegate_sync=bridge,
            special_case_rc_nonzero=sc,
        )
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert "permission denied" in flash.args[2]
    assert "rc=2" in flash.args[2]


def test_helper_run_worker_start_failure_flashes_hint(caplog):
    """app.run_worker raises → outer-try flash fires; log.warning with exc_info."""
    app = MagicMock()
    app._flash_hint = MagicMock()
    app.run_worker = MagicMock(side_effect=RuntimeError("teardown race"))
    caplog.set_level(logging.WARNING, logger="hermes_cli.tui.services._async_delegate")
    bridge = MagicMock(return_value=(0, "", ""))
    _async_delegate(app, kind="kanban", args=["edit"], delegate_sync=bridge)
    app._flash_hint.assert_called_once_with("kanban delegate could not start", 2.0, level=_WARN)
    rec = next(r for r in caplog.records if "run_worker failed" in r.getMessage())
    assert rec.exc_info is not None


def test_helper_does_not_invoke_refresh_cb_inline(caplog):
    """Contract pin: helper schedules refresh_cb via _scft; never calls inline."""
    app = _make_app()
    bridge = MagicMock(return_value=(0, "", ""))
    refresh_cb = MagicMock(side_effect=RuntimeError("should not be invoked"))
    caplog.set_level(logging.ERROR, logger="hermes_cli.tui.services._async_delegate")
    with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        _async_delegate(
            app, kind="kanban", args=["edit"], delegate_sync=bridge,
            refresh_cb=refresh_cb,
        )
    # Last _scft call should be the refresh schedule
    last = scft.call_args_list[-1]
    assert last.args[1] is refresh_cb
    # Inline assertion: refresh_cb was never called directly
    assert refresh_cb.call_count == 0
    # Outer catch-all log.exception NOT triggered
    assert not any("unexpected failure" in r.getMessage() for r in caplog.records)


# ---------- kanban migration tests ----------

def test_kanban_archived_stderr_routes_to_special_case():
    """Archived-task path produces the distinctive flash, not the generic rc!=0 form."""
    from hermes_cli.tui.overlays import kanban as kanban_mod
    app = _make_app()
    with patch.object(kanban_mod._kanban_bridge, "delegate_sync",
                      return_value=(2, "", "task is archived")), \
         patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        kanban_mod.delegate_kanban_async(app, ["edit"], overlay=None)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert flash.args[2] == "kanban edit: task is archived"
    assert flash.kwargs.get("level") == _WARN


def test_kanban_non_archived_stderr_uses_default():
    from hermes_cli.tui.overlays import kanban as kanban_mod
    app = _make_app()
    with patch.object(kanban_mod._kanban_bridge, "delegate_sync",
                      return_value=(2, "", "permission denied")), \
         patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        kanban_mod.delegate_kanban_async(app, ["edit"], overlay=None)
    flash = [c for c in scft.call_args_list if c.args[1] is app._flash_hint][0]
    assert "kanban edit failed (rc=2)" in flash.args[2]
    assert "permission denied" in flash.args[2]


# ---------- curator migration tests ----------

def test_curator_helper_schedules_refresh_cb_when_overlay_passed():
    """delegate_curator_async with overlay → helper schedules refresh_cb via _scft."""
    from hermes_cli.tui.overlays import curator as curator_mod
    app = _make_app()
    overlay = MagicMock()
    with patch.object(curator_mod._curator_bridge, "delegate_sync",
                      return_value=(0, "", "")), \
         patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        curator_mod.delegate_curator_async(app, ["edit"], overlay=overlay)
    # Last _scft is the refresh schedule (a closure lambda, not _flash_hint)
    last = scft.call_args_list[-1]
    assert last.args[1] is not app._flash_hint
    assert callable(last.args[1])


def test_curator_no_overlay_skips_refresh():
    """overlay=None → helper never schedules any non-flash _scft (refresh_cb is None)."""
    from hermes_cli.tui.overlays import curator as curator_mod
    app = _make_app()
    with patch.object(curator_mod._curator_bridge, "delegate_sync",
                      return_value=(0, "", "")), \
         patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as scft:
        curator_mod.delegate_curator_async(app, ["edit"], overlay=None)
    # Every _scft call should target _flash_hint; no refresh closure scheduled
    for call in scft.call_args_list:
        assert call.args[1] is app._flash_hint
