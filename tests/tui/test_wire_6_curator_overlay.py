"""WIRE-6 — /curator overlay tests.

Covers:
  - WIRE-C-READ-API   (4) — list_skills_status() composition
  - WIRE-C-OVERLAY    (5) — overlay construction, populate, p/u/r keys
  - WIRE-C-SLASH      (5) — /curator dispatch
  - WIRE-C-FLASH      (1) — refresh-on-mutation when overlay open
Total: 15 tests
"""
from __future__ import annotations

import os
import subprocess
import types
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_stub():
    """Minimal app stub for /curator dispatch tests."""
    app = SimpleNamespace()
    app._flash_hint = MagicMock()
    app.run_worker = MagicMock()
    app.ctx = MagicMock()
    app.cli = MagicMock()
    app._clear_animation_in_progress = False
    app.query_one = MagicMock()
    return app


def _make_service(app):
    from hermes_cli.tui.services.commands import CommandsService
    svc = CommandsService.__new__(CommandsService)
    svc.app = app
    svc._revert_timers = []
    return svc


def _make_overlay_stub(*, visible: bool = False, snapshot=None):
    """Construct CuratorOverlay sidestepping Widget.__init__."""
    from hermes_cli.tui.overlays.curator import CuratorOverlay

    overlay = CuratorOverlay.__new__(CuratorOverlay)
    overlay._fetch_inflight = False
    overlay._modal_registered = False
    overlay._focus_caller = None
    overlay._is_mounted = False
    overlay._last_snapshot = list(snapshot or [])
    overlay.refresh = MagicMock()

    classes: set[str] = set()
    if visible:
        classes.add("--visible")
    overlay.has_class = lambda n: n in classes
    overlay.add_class = lambda *names: classes.update(names)
    overlay.remove_class = lambda *names: [classes.discard(n) for n in names]
    overlay._classes_set = classes

    # DataTable + Static stubs
    tbl = MagicMock()
    tbl.columns = {}
    tbl.rows_added = []

    def _add_row(*vals, key=None, **kw):
        tbl.rows_added.append((vals, key))
    tbl.add_row.side_effect = _add_row

    def _add_column(label, key=None):
        tbl.columns[key or label] = label
    tbl.add_column.side_effect = _add_column

    tbl.clear = MagicMock()
    tbl.cursor_coordinate = (0, 0)

    title = MagicMock()
    title.update = MagicMock()
    footer = MagicMock()

    def _query_one(selector, _cls=None):
        from textual.css.query import NoMatches
        if selector == "#curator-status":
            return tbl
        if selector == "#curator-title":
            return title
        if selector == "#curator-footer":
            return footer
        if _cls is not None and "DataTable" in _cls.__name__:
            return tbl
        raise NoMatches(selector)

    overlay.query_one = _query_one
    overlay._test_table = tbl
    overlay._test_title = title
    overlay._capture_focus_caller = lambda: None
    overlay._restore_focus_to = lambda: None
    overlay.focus = MagicMock()

    app = MagicMock()
    app._flash_hint = MagicMock()
    app.push_modal = MagicMock()
    app.pop_modal = MagicMock()
    overlay._test_app = app
    type(overlay).app = property(lambda self: self._test_app)  # type: ignore[attr-defined]
    return overlay


# ---------------------------------------------------------------------------
# WIRE-C-READ-API — agent.curator.list_skills_status
# ---------------------------------------------------------------------------


class TestCuratorReadAPI:
    def test_list_skills_status_returns_empty_when_no_skills_dir(self, tmp_path, monkeypatch):
        # HERMES_HOME with no skills/ dir → empty list.
        monkeypatch.setenv("HERMES_HOME", str(tmp_path))
        import importlib
        import hermes_constants
        importlib.reload(hermes_constants)
        import agent.curator as _c
        importlib.reload(_c)
        # Force agent_created_report to return [] too, so we isolate the FS walk.
        monkeypatch.setattr(_c, "_skills_root", lambda: tmp_path / "skills")
        monkeypatch.setattr(_c, "_archive_root", lambda: tmp_path / "skills" / ".archive")

        import tools.skill_usage as _su
        monkeypatch.setattr(_su, "agent_created_report", lambda: [])

        assert _c.list_skills_status() == []

    def test_list_skills_status_reflects_agent_created_report_pinned(self, tmp_path, monkeypatch):
        import agent.curator as _c
        monkeypatch.setattr(_c, "_skills_root", lambda: tmp_path / "skills")
        monkeypatch.setattr(_c, "_archive_root", lambda: tmp_path / "skills" / ".archive")
        # Create skill md so size_bytes path runs.
        (tmp_path / "skills" / "foo").mkdir(parents=True)
        (tmp_path / "skills" / "foo" / "SKILL.md").write_text("# foo\n")

        import tools.skill_usage as _su
        monkeypatch.setattr(_su, "agent_created_report", lambda: [
            {"name": "foo", "pinned": True, "state": "active",
             "last_activity_at": "2026-05-19T00:00:00+00:00",
             "last_used_at": "2026-05-19T00:00:00+00:00",
             "last_patched_at": None,
             "activity_count": 5},
        ])

        rows = _c.list_skills_status()
        assert len(rows) == 1
        assert rows[0]["name"] == "foo"
        assert rows[0]["pinned"] is True
        assert rows[0]["kind"] == "agent"
        assert rows[0]["size_bytes"] > 0

    def test_list_skills_status_marks_external_orphans(self, tmp_path, monkeypatch):
        import agent.curator as _c
        monkeypatch.setattr(_c, "_skills_root", lambda: tmp_path / "skills")
        monkeypatch.setattr(_c, "_archive_root", lambda: tmp_path / "skills" / ".archive")
        (tmp_path / "skills" / "bar").mkdir(parents=True)
        (tmp_path / "skills" / "bar" / "SKILL.md").write_text("# bar\n")

        import tools.skill_usage as _su
        monkeypatch.setattr(_su, "agent_created_report", lambda: [])

        rows = _c.list_skills_status()
        assert len(rows) == 1
        assert rows[0]["name"] == "bar"
        assert rows[0]["kind"] == "external"
        assert rows[0]["pinned"] is False
        assert rows[0]["state"] is None

    def test_list_skills_status_marks_archived_kind(self, tmp_path, monkeypatch):
        import agent.curator as _c
        monkeypatch.setattr(_c, "_skills_root", lambda: tmp_path / "skills")
        monkeypatch.setattr(_c, "_archive_root", lambda: tmp_path / "skills" / ".archive")
        (tmp_path / "skills" / ".archive" / "baz").mkdir(parents=True)
        (tmp_path / "skills" / ".archive" / "baz" / "SKILL.md").write_text("# baz\n")

        import tools.skill_usage as _su
        monkeypatch.setattr(_su, "agent_created_report", lambda: [])

        rows = _c.list_skills_status()
        assert len(rows) == 1
        assert rows[0]["name"] == "baz"
        assert rows[0]["kind"] == "archived"


# ---------------------------------------------------------------------------
# WIRE-C-OVERLAY — CuratorOverlay
# ---------------------------------------------------------------------------


class TestCuratorOverlay:
    def test_curator_overlay_constructs(self):
        from hermes_cli.tui.overlays.curator import CuratorOverlay
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from textual.widget import Widget
        # MRO sanity: mixin first, Widget after.
        assert issubclass(CuratorOverlay, ModalOverlayMixin)
        assert issubclass(CuratorOverlay, Widget)
        # Bindings: p/u/r/escape.
        names = {b.action for b in CuratorOverlay.BINDINGS}
        assert {"pin_row", "unpin_row", "restore_row", "dismiss"} <= names

    def test_status_populates_table(self):
        overlay = _make_overlay_stub(visible=True)
        overlay.populate([
            {"name": "alpha", "kind": "agent", "pinned": True,
             "state": "active", "last_activity_at": None,
             "size_bytes": 1500},
            {"name": "beta", "kind": "external", "pinned": False,
             "state": None, "last_activity_at": None, "size_bytes": 0},
        ])
        # _skill_count is a Reactive that no-ops without a mounted Node (test stub);
        # the count is observable via _last_snapshot length and row count.
        assert len(overlay._last_snapshot) == 2
        rows = overlay._test_table.rows_added
        assert len(rows) == 2
        assert rows[0][0][0] == "alpha"  # name
        assert rows[0][0][3] == "yes"    # pinned column
        assert rows[1][0][3] == "no"
        assert overlay._last_snapshot[0]["name"] == "alpha"

    def test_p_key_on_row_invokes_pin_delegate(self):
        overlay = _make_overlay_stub(visible=True, snapshot=[{"name": "alpha"}])
        # Populate so cursor lookup returns "alpha".
        overlay.populate([{"name": "alpha", "kind": "agent", "pinned": False,
                          "state": "active", "last_activity_at": None, "size_bytes": 0}])
        # Fake coordinate_to_cell_key.
        overlay._test_table.coordinate_to_cell_key = MagicMock(
            return_value=SimpleNamespace(row_key=SimpleNamespace(value="alpha"))
        )
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async") as deleg:
            overlay.action_pin_row()
        deleg.assert_called_once()
        args, kwargs = deleg.call_args
        assert args[1] == ["pin", "alpha"]
        assert kwargs["overlay"] is overlay

    def test_u_key_invokes_unpin_delegate(self):
        overlay = _make_overlay_stub(visible=True)
        overlay.populate([{"name": "beta", "kind": "agent", "pinned": True,
                          "state": "active", "last_activity_at": None, "size_bytes": 0}])
        overlay._test_table.coordinate_to_cell_key = MagicMock(
            return_value=SimpleNamespace(row_key=SimpleNamespace(value="beta"))
        )
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async") as deleg:
            overlay.action_unpin_row()
        deleg.assert_called_once()
        assert deleg.call_args[0][1] == ["unpin", "beta"]

    def test_r_key_invokes_restore_delegate(self):
        overlay = _make_overlay_stub(visible=True)
        overlay.populate([{"name": "gamma", "kind": "archived", "pinned": False,
                          "state": "archived", "last_activity_at": None, "size_bytes": 0}])
        overlay._test_table.coordinate_to_cell_key = MagicMock(
            return_value=SimpleNamespace(row_key=SimpleNamespace(value="gamma"))
        )
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async") as deleg:
            overlay.action_restore_row()
        deleg.assert_called_once()
        assert deleg.call_args[0][1] == ["restore", "gamma"]


# ---------------------------------------------------------------------------
# WIRE-C-SLASH — /curator dispatch
# ---------------------------------------------------------------------------


def _patch_query_one_for_overlay(app, overlay):
    """Make app.query_one(CuratorOverlay) return our stub."""
    from hermes_cli.tui.overlays import CuratorOverlay as _CO

    def _q(cls):
        if cls is _CO:
            return overlay
        from textual.css.query import NoMatches
        raise NoMatches(cls.__name__)
    app.query_one = _q


class TestCuratorSlash:
    def test_curator_head_opens_overlay(self):
        app = _make_app_stub()
        overlay = _make_overlay_stub()
        overlay.open_overlay = MagicMock()
        _patch_query_one_for_overlay(app, overlay)
        svc = _make_service(app)
        assert svc.handle_tui_command("/curator") is True
        overlay.open_overlay.assert_called_once()

    def test_curator_pin_delegates_via_hermes_console_script(self):
        app = _make_app_stub()
        overlay = _make_overlay_stub(snapshot=[{"name": "alpha"}])
        _patch_query_one_for_overlay(app, overlay)
        svc = _make_service(app)

        captured = {}

        def _fake_async(app_, args, *, overlay=None):
            captured["args"] = args
            captured["overlay"] = overlay
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async", side_effect=_fake_async):
            assert svc.handle_tui_command("/curator pin alpha") is True
        assert captured["args"] == ["pin", "alpha"]
        assert captured["overlay"] is overlay

        # Also: argv[0] of delegate_sync must be "hermes" (not python -m).
        from hermes_cli.tui.overlays.curator import _curator_bridge
        with patch("hermes_cli.tui.overlays.curator.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            _curator_bridge.delegate_sync(["pin", "alpha"])
        argv = run.call_args[0][0]
        assert argv[0] == "hermes"
        assert argv[:3] == ["hermes", "curator", "pin"]

    def test_curator_pin_nonexistent_skill_flashes(self):
        app = _make_app_stub()
        overlay = _make_overlay_stub(snapshot=[{"name": "alpha"}])
        _patch_query_one_for_overlay(app, overlay)
        svc = _make_service(app)
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async") as deleg:
            assert svc.handle_tui_command("/curator pin nosuch") is True
        deleg.assert_not_called()
        msg = app._flash_hint.call_args[0][0]
        assert "not found" in msg and "nosuch" in msg

    def test_curator_pause_resume_delegate(self):
        app = _make_app_stub()
        overlay = _make_overlay_stub()
        _patch_query_one_for_overlay(app, overlay)
        svc = _make_service(app)
        with patch("hermes_cli.tui.overlays.curator.delegate_curator_async") as deleg:
            assert svc.handle_tui_command("/curator pause") is True
            assert svc.handle_tui_command("/curator resume") is True
        assert deleg.call_count == 2
        assert deleg.call_args_list[0][0][1] == ["pause"]
        assert deleg.call_args_list[1][0][1] == ["resume"]

    def test_curator_archive_flashes_cli_redirect(self):
        app = _make_app_stub()
        svc = _make_service(app)
        # No overlay query needed for cli-only branch.
        assert svc.handle_tui_command("/curator archive") is True
        msg = app._flash_hint.call_args[0][0]
        assert "use CLI" in msg


# ---------------------------------------------------------------------------
# WIRE-C-FLASH — refresh overlay after mutation
# ---------------------------------------------------------------------------


class TestCuratorFlash:
    def test_pin_refreshes_overlay_when_open(self):
        """Happy path: pin completes rc=0, overlay open → _fetch_status_worker called."""
        from hermes_cli.tui.overlays.curator import (
            delegate_curator_async, _refresh_overlay_if_open,
        )
        app = _make_app_stub()
        overlay = _make_overlay_stub(visible=True)
        overlay._fetch_status_worker = MagicMock()

        # Capture worker callable; run synchronously.
        ran = {}

        def _run_worker(fn, **kw):
            ran["fn"] = fn
            fn()
        app.run_worker = _run_worker

        # safe_call_from_thread → just call.
        def _scft(_app, target, *args, **kw):
            target(*args, **kw)

        with patch(
            "hermes_cli.tui.services._thread_utils.safe_call_from_thread", _scft
        ), patch(
            "hermes_cli.tui.overlays.curator._curator_bridge.delegate_sync",
            return_value=(0, "", ""),
        ):
            delegate_curator_async(app, ["pin", "alpha"], overlay=overlay)

        # _refresh_overlay_if_open calls _fetch_status_worker.
        overlay._fetch_status_worker.assert_called_once()
        # And flash "ok" was emitted.
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("ok" in m for m in flash_msgs)
