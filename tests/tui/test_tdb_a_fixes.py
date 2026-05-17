"""TDB-A: Critical crashes & dead code fixes.

Covers:
- A-1: pane_manager.on_resize → update_for_size (app.py:1137)
- A-2: drop-count metric reuses module-level _queue_probe (io.py:220-221)
- A-3: compact thresholds read from app.cli._cfg (watchers.py:354-358)
- A-4: WorkspaceService deleted from services/, app.py, lifecycle_hooks.py
- A-5: BrowseService.mount_minimap_default instance alias removed
"""
from __future__ import annotations

import asyncio
import types
from unittest.mock import MagicMock, patch

import pytest


# ── A-1: v2 layout resize calls correct PaneManager method ────────────────────

def test_v2_layout_resize_no_exception():
    """A-1: _flush_resize must call pane_manager.update_for_size, not the non-existent on_resize."""
    from hermes_cli.tui.app import HermesApp

    app = object.__new__(HermesApp)
    # Minimal surface for _flush_resize
    app._pending_resize = types.SimpleNamespace(
        size=types.SimpleNamespace(width=120, height=40)
    )
    app._resize_timer = None
    app._compact_manual = "manual"  # skip the auto-compact branch (avoids reactive set)
    app._maybe_reload_emoji = MagicMock()
    app._apply_min_size_overlay = MagicMock()
    pm = MagicMock()
    pm.enabled = True
    pm.update_for_size = MagicMock(return_value=False)
    app._pane_manager = pm

    HermesApp._flush_resize(app)

    pm.update_for_size.assert_called_once_with(120, 40)
    # The dead attribute must not be called.
    assert not pm.on_resize.called


# ── A-2: head-drop path increments module-level _queue_probe ──────────────────

def test_io_drop_count_incremented():
    """A-2: head-drop branch in IOService.flush_output must increment perf._queue_probe.record_drop."""
    from hermes_cli.tui.services import io as io_mod
    from hermes_cli.tui import perf

    app = MagicMock()
    app._event_loop = MagicMock()
    app._io_dropped_chunks_this_turn = 0

    # Queue mock: first 10 put_nowait calls raise QueueFull (exhaust retry loop),
    # then the post-drop put_nowait succeeds.
    queue = MagicMock()
    put_calls = {"n": 0}

    def _put_side_effect(_):
        put_calls["n"] += 1
        if put_calls["n"] <= 10:
            raise asyncio.QueueFull
        return None

    queue.put_nowait = MagicMock(side_effect=_put_side_effect)
    queue.get_nowait = MagicMock(return_value=b"old chunk")
    app._output_queue = queue

    # Capture the coroutine handed to run_coroutine_threadsafe so we can drive it.
    captured: dict = {}

    def _run_coro_threadsafe(coro, _loop):
        captured["coro"] = coro
        return MagicMock()

    svc = object.__new__(io_mod.IOService)
    svc.app = app

    async def _fast_sleep(_):
        return None

    with patch("hermes_cli.tui.services.io.asyncio.run_coroutine_threadsafe", _run_coro_threadsafe), \
         patch("hermes_cli.tui.services.io.asyncio.sleep", _fast_sleep), \
         patch.object(perf._queue_probe, "record_drop") as mock_record_drop:
        io_mod.IOService.flush_output(svc)
        coro = captured.get("coro")
        assert coro is not None, "flush_output should schedule a coroutine"
        asyncio.run(coro)

    mock_record_drop.assert_called_once()
    assert app._io_dropped_chunks_this_turn == 1


# ── A-3: compact thresholds read from app.cli._cfg ────────────────────────────

def _make_watchers():
    from hermes_cli.tui.services.watchers import WatchersService
    svc = object.__new__(WatchersService)
    svc._phase_before_error = ""
    svc._compact_warn_flashed = False
    app = MagicMock()
    app._compaction_warn_99 = False
    svc.app = app
    return svc, app


def test_compact_threshold_from_config():
    """A-3: watcher must honour overrides from app.cli._cfg['display'], not the missing app.config."""
    from textual.css.query import NoMatches

    svc, app = _make_watchers()
    app.cli = types.SimpleNamespace(
        _cfg={"display": {"compact_warn_threshold": 0.70, "compact_badge_threshold": 0.80}}
    )
    # The DOM query inside the watcher must not crash the test.
    app.query_one = MagicMock(side_effect=NoMatches)

    # 0.75 > 0.70 (override warn) but < 0.80 (override crit) → warn flash fires.
    svc.on_status_compaction_progress(0.75)

    assert svc._compact_warn_flashed is True, "warn flash should fire when value crosses overridden 0.70 threshold"


def test_compact_threshold_default_when_no_cfg():
    """A-3: without app.cli._cfg, fall back to 0.85/0.95 defaults."""
    from textual.css.query import NoMatches

    svc, app = _make_watchers()
    app.cli = None  # no CLI plumbing
    app.query_one = MagicMock(side_effect=NoMatches)

    # 0.75 < 0.85 default → no flash.
    svc.on_status_compaction_progress(0.75)
    assert svc._compact_warn_flashed is False

    # 0.86 ≥ 0.85 default → flash.
    svc.on_status_compaction_progress(0.86)
    assert svc._compact_warn_flashed is True


# ── A-4: WorkspaceService deleted ─────────────────────────────────────────────

def test_no_workspace_service_module():
    """A-4: services/workspace.py must be gone."""
    with pytest.raises(ModuleNotFoundError):
        __import__("hermes_cli.tui.services.workspace")


def test_no_workspace_service_in_teardown_order():
    """A-4: _svc_workspace must be removed from TEARDOWN_ORDER."""
    from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER
    assert "_svc_workspace" not in TEARDOWN_ORDER


def test_no_workspace_service_references_in_codebase():
    """A-4: zero references to WorkspaceService or _svc_workspace anywhere under hermes_cli/."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli"
    bad: list[str] = []
    for py in root.rglob("*.py"):
        try:
            text = py.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if "WorkspaceService" in text or "_svc_workspace" in text:
            bad.append(str(py.relative_to(root)))
    assert not bad, f"unexpected WorkspaceService references remain: {bad}"


# ── A-5: BrowseService.mount_minimap_default alias removed ────────────────────

def test_mount_minimap_default_instance_alias_removed():
    """A-5: neither class nor instance exposes mount_minimap_default after __init__."""
    from hermes_cli.tui.services.browse import BrowseService

    svc = object.__new__(BrowseService)
    BrowseService.__init__(svc, MagicMock())

    assert getattr(BrowseService, "mount_minimap_default", None) is None, \
        "class-level mount_minimap_default must stay absent"
    assert "mount_minimap_default" not in svc.__dict__, \
        "instance-level mount_minimap_default alias must be removed (A-5)"
    # The private fallback used by the legacy alias must still exist for callers that pin to it.
    assert callable(getattr(svc, "_mount_minimap_default_compat", None))
