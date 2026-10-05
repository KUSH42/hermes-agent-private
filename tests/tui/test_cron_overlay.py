"""WIRE-4 — /cron overlay + slash dispatch tests.

Test classes mirror the spec layout:
  TestSlashBase        (2)  WIRE-CRON-SLASH-BASE
  TestOverlayClass     (6)  WIRE-CRON-OVERLAY-CLASS
  TestListLoad         (5)  WIRE-CRON-LIST-LOAD
  TestRowActions       (13) WIRE-CRON-ROW-ACTIONS
  TestSlashList        (2)  WIRE-CRON-SLASH-LIST
  TestSlashSingleJob   (8)  WIRE-CRON-SLASH-PAUSE/RESUME/RUN/REMOVE
  TestSlashAddEdit     (3)  WIRE-CRON-SLASH-ADD/EDIT

Plus 1 HIGH-1 mitigation gate (exclusive worker group). Total: 39 tests.

Tests instantiate CronOverlay sidestepping Textual Widget.__init__
(no full app boot); slash-dispatch tests use a SimpleNamespace app stub
patterned on tests/tui/test_gquota_overlay.py.
"""
from __future__ import annotations

import inspect
import re
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_overlay(*, visible: bool = False, jobs: list[dict] | None = None):
    """Construct CronOverlay sidestepping Textual Widget.__init__."""
    from hermes_cli.tui.overlays.cron import CronOverlay

    overlay = CronOverlay.__new__(CronOverlay)
    overlay._jobs = list(jobs or [])
    overlay._armed_for_row = None
    overlay._armed_timer = None
    overlay._last_cursor_row = 0
    overlay._modal_registered = False
    overlay._focus_caller = None
    overlay._is_mounted = False
    overlay.refresh = MagicMock()

    classes: set[str] = set()
    if visible:
        classes.add("--visible")
    overlay.has_class = lambda name: name in classes  # type: ignore[attr-defined]
    overlay.add_class = lambda *names: classes.update(names)  # type: ignore[attr-defined]
    overlay.remove_class = lambda *names: [classes.discard(n) for n in names]  # type: ignore[attr-defined]
    overlay._classes_set = classes

    # Table stub with cursor + add_row tracking.
    tbl = MagicMock()
    tbl.columns = {}
    tbl._rows_added: list[tuple] = []
    tbl._cursor_key: str | None = None

    def _add_row(*cells, key=None):
        tbl._rows_added.append((cells, key))
        # Move cursor to first row added if none set.
        if tbl._cursor_key is None:
            tbl._cursor_key = key

    def _clear():
        tbl._rows_added.clear()
        tbl._cursor_key = None

    def _add_column(label, key=None):
        tbl.columns[key or label] = label

    def _coordinate_to_cell_key(_coord):
        return SimpleNamespace(row_key=SimpleNamespace(value=tbl._cursor_key))

    tbl.add_row.side_effect = _add_row
    tbl.add_column.side_effect = _add_column
    tbl.clear.side_effect = _clear
    tbl.coordinate_to_cell_key.side_effect = _coordinate_to_cell_key
    tbl.cursor_coordinate = (0, 0)

    title = MagicMock()
    title.update = MagicMock()

    def _query_one(selector, _cls=None):
        if selector == "#cron-table":
            return tbl
        if selector == "#cron-title":
            return title
        if selector == "#cron-footer":
            return MagicMock()
        return MagicMock()

    overlay.query_one = _query_one  # type: ignore[attr-defined]
    overlay._test_table = tbl
    overlay._test_title = title

    overlay._capture_focus_caller = lambda: None  # type: ignore[attr-defined]
    overlay._restore_focus_to = lambda: None  # type: ignore[attr-defined]
    overlay.focus = MagicMock()
    overlay.border_title = ""

    app = MagicMock()
    app._flash_hint = MagicMock()
    app.push_modal = MagicMock()
    app.pop_modal = MagicMock()
    overlay._test_app = app
    type(overlay).app = property(lambda self: self._test_app)

    # set_timer returns a timer stub with .stop().
    timer_stub = MagicMock()
    timer_stub.stop = MagicMock()
    overlay.set_timer = MagicMock(return_value=timer_stub)
    overlay._test_timer_stub = timer_stub

    return overlay


def _make_job(job_id="j1", name="job-1", state="scheduled", schedule="*/5 * * * *",
              next_run_at="2026-05-20T12:00:00", last_run_at=None):
    return {
        "id": job_id,
        "name": name,
        "state": state,
        "schedule_display": schedule,
        "next_run_at": next_run_at,
        "last_run_at": last_run_at,
    }


# ---------------------------------------------------------------------------
# Slash-dispatch app stub (patterned on test_gquota_overlay)
# ---------------------------------------------------------------------------


def _make_app_stub():
    from hermes_cli.tui.overlays.cron import CronOverlay
    app = SimpleNamespace()
    app._flash_hint = MagicMock()
    app.cli = SimpleNamespace()
    app.agent_running = False
    app.ctx = SimpleNamespace(dismiss_all_info_overlays=MagicMock())
    overlay_mock = MagicMock(spec=CronOverlay)
    overlay_mock.has_class = MagicMock(return_value=False)

    def _query_one(cls):
        if cls is CronOverlay:
            return overlay_mock
        from textual.css.query import NoMatches
        raise NoMatches(str(cls))

    app.query_one = _query_one
    app._cron_overlay_mock = overlay_mock
    return app


# ===========================================================================
# WIRE-CRON-SLASH-BASE (2)
# ===========================================================================


class TestSlashBase:
    def test_cron_command_visible_in_tui_completer(self):
        """CommandDef('cron', ...).cli_only is False after wiring."""
        from hermes_cli.commands import COMMAND_REGISTRY
        cron = next((c for c in COMMAND_REGISTRY if c.name == "cron"), None)
        assert cron is not None
        assert cron.cli_only is False

    def test_cron_subcommands_unchanged(self):
        """8 subcommands present and identical to pre-wire registry."""
        from hermes_cli.commands import COMMAND_REGISTRY
        cron = next(c for c in COMMAND_REGISTRY if c.name == "cron")
        names = [s[0] for s in (cron.subcommands or ())]
        assert names == ["list", "add", "create", "edit", "pause", "resume", "run", "remove"]


# ===========================================================================
# WIRE-CRON-OVERLAY-CLASS (6)
# ===========================================================================


class TestOverlayClass:
    def test_cron_overlay_inherits_modal_overlay_mixin(self):
        """MED-1: MRO includes ModalOverlayMixin and base widget is Widget."""
        from hermes_cli.tui.overlays.cron import CronOverlay
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from textual.widget import Widget
        assert ModalOverlayMixin in CronOverlay.__mro__
        assert Widget in CronOverlay.__mro__
        # First non-self base is the mixin (matches SessionOverlay/GQuotaOverlay).
        assert CronOverlay.__mro__[1] is ModalOverlayMixin

    def test_cron_overlay_mounts_with_datatable(self):
        """compose yields a DataTable child for the job list."""
        from hermes_cli.tui.overlays.cron import CronOverlay
        from textual.widgets import DataTable
        src = inspect.getsource(CronOverlay.compose)
        assert "DataTable" in src
        # And the DataTable id is the one queried by populate/_current_job_id.
        assert '"cron-table"' in src or "'cron-table'" in src

    def test_cron_overlay_columns_match_spec(self):
        """Columns are Name, Schedule, Next run, Last run, State."""
        from hermes_cli.tui.overlays.cron import _COLUMNS
        assert _COLUMNS == ("Name", "Schedule", "Next run", "Last run", "State")

    def test_cron_overlay_escape_dismisses(self):
        """action_dismiss → dismiss_overlay (removes --visible)."""
        overlay = _make_overlay(visible=True)
        overlay._modal_registered = True
        overlay.action_dismiss()
        assert "--visible" not in overlay._classes_set

    def test_cron_overlay_visible_class_toggled_on_show_dismiss(self):
        overlay = _make_overlay(visible=False)
        with patch.object(type(overlay), "_load_jobs", lambda self: None):
            overlay.show_overlay()
        assert "--visible" in overlay._classes_set
        overlay.dismiss_overlay()
        assert "--visible" not in overlay._classes_set

    def test_cron_overlay_key_bindings_registered(self):
        """BINDINGS include r, enter, space, x, d, escape."""
        from hermes_cli.tui.overlays.cron import CronOverlay
        keys = {b.key for b in CronOverlay.BINDINGS}
        assert {"escape", "r", "enter", "space", "x", "d"}.issubset(keys)


# ===========================================================================
# WIRE-CRON-LIST-LOAD (5)
# ===========================================================================


def _run_load_jobs_body(overlay):
    """Strip @work decorator and call the raw function."""
    from hermes_cli.tui.overlays.cron import CronOverlay
    fn = CronOverlay._load_jobs
    raw = getattr(fn, "__wrapped__", fn)
    while hasattr(raw, "__wrapped__") and raw.__wrapped__ is not raw:
        raw = raw.__wrapped__
    raw(overlay)


class TestListLoad:
    def test_load_jobs_invokes_list_jobs_with_include_disabled_true(self):
        overlay = _make_overlay(visible=True)
        with patch("cron.jobs.list_jobs", return_value=[]) as m_list, \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"):
            _run_load_jobs_body(overlay)
        m_list.assert_called_once_with(include_disabled=True)

    def test_load_jobs_populates_rows_in_order(self):
        overlay = _make_overlay(visible=True)
        jobs = [_make_job("a", "alpha"), _make_job("b", "beta"), _make_job("c", "gamma")]
        overlay._populate(jobs)
        names = [r[0][0] for r in overlay._test_table._rows_added]
        assert names == ["alpha", "beta", "gamma"]

    def test_load_jobs_empty_shows_placeholder(self):
        overlay = _make_overlay(visible=True)
        overlay._populate([])
        assert len(overlay._test_table._rows_added) == 1
        cells, key = overlay._test_table._rows_added[0]
        assert "No scheduled jobs" in cells[0]
        assert key == "__placeholder__"

    def test_load_jobs_worker_exception_logs_and_flashes(self):
        overlay = _make_overlay(visible=True)
        with patch("cron.jobs.list_jobs", side_effect=RuntimeError("boom")), \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as m_scft, \
             patch("hermes_cli.tui.overlays.cron._log") as m_log:
            _run_load_jobs_body(overlay)
        assert m_log.exception.called
        # _render_error should have been marshalled.
        last = m_scft.call_args
        assert last.args[1] == overlay._render_error

    def test_schedule_display_uses_cron_helper(self):
        """_populate routes schedule through cron.jobs._schedule_display_for_job."""
        overlay = _make_overlay(visible=True)
        with patch("cron.jobs._schedule_display_for_job", return_value="EVERY 5 MIN") as m_sdf:
            overlay._populate([_make_job("a", "alpha")])
        assert m_sdf.called
        # Second cell is schedule.
        cells = overlay._test_table._rows_added[0][0]
        assert cells[1] == "EVERY 5 MIN"


# ===========================================================================
# WIRE-CRON-ROW-ACTIONS (13)
# ===========================================================================


def _seed_table(overlay, jobs):
    """Populate the overlay's table from jobs and set cursor to first job."""
    overlay._jobs = list(jobs)
    overlay._test_table._cursor_key = str(jobs[0]["id"]) if jobs else None


@pytest.fixture
def patched_mutators():
    """Patch all four cron.jobs public mutators; yield the four mocks."""
    with patch("cron.jobs.pause_job") as m_pause, \
         patch("cron.jobs.resume_job") as m_resume, \
         patch("cron.jobs.trigger_job") as m_trigger, \
         patch("cron.jobs.remove_job") as m_remove, \
         patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as m_scft:
        yield SimpleNamespace(
            pause=m_pause, resume=m_resume, trigger=m_trigger, remove=m_remove,
            scft=m_scft,
        )


def _run_mutation_body(overlay, verb, job_id, name):
    """Strip @work decorator and call _do_mutation raw."""
    from hermes_cli.tui.overlays.cron import CronOverlay
    fn = CronOverlay._do_mutation
    raw = getattr(fn, "__wrapped__", fn)
    while hasattr(raw, "__wrapped__") and raw.__wrapped__ is not raw:
        raw = raw.__wrapped__
    raw(overlay, verb, job_id, name)


class TestRowActions:
    def test_pause_invokes_pause_job_on_scheduled_row(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha", state="scheduled")])
        _run_mutation_body(overlay, "pause", "j1", "alpha")
        patched_mutators.pause.assert_called_once_with("j1")
        patched_mutators.resume.assert_not_called()

    def test_pause_toggle_invokes_resume_on_paused_row(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha", state="paused")])
        # action_toggle_pause should detect paused state and call _do_mutation("resume", …).
        with patch.object(overlay, "_do_mutation") as m_dm:
            overlay.action_toggle_pause()
        verb = m_dm.call_args.args[0]
        assert verb == "resume"

    def test_run_now_invokes_trigger_job(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        _run_mutation_body(overlay, "run", "j1", "alpha")
        patched_mutators.trigger.assert_called_once_with("j1")

    def test_run_now_flash_says_queued_not_ran(self, patched_mutators):
        """MED-3: trigger_job only sets next_run_at — flash must say Queued, never Ran."""
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        _run_mutation_body(overlay, "run", "j1", "alpha")
        # safe_call_from_thread was called with _flash_hint and a msg containing 'Queued'.
        flash_msgs = [
            call.args[2] for call in patched_mutators.scft.call_args_list
            if len(call.args) >= 3 and call.args[1] is overlay._test_app._flash_hint
        ]
        assert any("Queued" in m for m in flash_msgs)
        assert all("Ran" not in m for m in flash_msgs)

    def test_remove_first_press_arms_confirm_does_not_call_remove_job(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        overlay.action_remove_row()
        assert overlay._armed_for_row == "j1"
        assert overlay._armed_timer is not None
        patched_mutators.remove.assert_not_called()

    def test_remove_second_press_within_3s_invokes_remove_job(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        overlay.action_remove_row()  # arm
        with patch.object(overlay, "_do_mutation") as m_dm:
            overlay.action_remove_row()  # fire
        verb = m_dm.call_args.args[0]
        assert verb == "remove"
        # State cleared after fire.
        assert overlay._armed_for_row is None

    def test_remove_second_press_after_3s_rearms_not_removes(self, patched_mutators):
        """Simulate timer expiry between presses → second press is a fresh arm."""
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        overlay.action_remove_row()  # arm
        # Simulate disarm-by-timer.
        overlay._disarm_remove()
        with patch.object(overlay, "_do_mutation") as m_dm:
            overlay.action_remove_row()  # should re-arm, not fire
        m_dm.assert_not_called()
        assert overlay._armed_for_row == "j1"

    def test_remove_second_press_on_different_row_rearms_on_new_row(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha"), _make_job("j2", "beta")])
        overlay.action_remove_row()  # arm j1
        first_timer = overlay._armed_timer
        # Move cursor to j2.
        overlay._test_table._cursor_key = "j2"
        with patch.object(overlay, "_do_mutation") as m_dm:
            overlay.action_remove_row()  # different-row press → re-arm
        m_dm.assert_not_called()
        assert overlay._armed_for_row == "j2"
        # Prior timer cancelled.
        first_timer.stop.assert_called()

    def test_cursor_move_clears_armed_state(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha"), _make_job("j2", "beta")])
        overlay.action_remove_row()  # arm j1
        # Move cursor; fire DataTable.RowHighlighted handler.
        overlay._test_table._cursor_key = "j2"
        overlay.on_data_table_row_highlighted(SimpleNamespace())
        assert overlay._armed_for_row is None
        assert overlay._armed_timer is None

    def test_dismiss_while_armed_cancels_timer_and_clears_state(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        overlay.action_remove_row()  # arm
        timer = overlay._armed_timer
        overlay.dismiss_overlay()
        timer.stop.assert_called()
        assert overlay._armed_for_row is None
        assert overlay._armed_timer is None

    def test_placeholder_row_keys_flash_and_no_api_call(self, patched_mutators):
        """LOW-3: placeholder row (job_id is None) must early-return + flash on all action keys."""
        overlay = _make_overlay(visible=True)
        overlay._jobs = []
        # Cursor on placeholder → _current_job_id returns None.
        overlay._test_table._cursor_key = "__placeholder__"

        overlay.action_toggle_pause()
        overlay.action_run_now()
        overlay.action_remove_row()

        # No API calls.
        patched_mutators.pause.assert_not_called()
        patched_mutators.resume.assert_not_called()
        patched_mutators.trigger.assert_not_called()
        patched_mutators.remove.assert_not_called()
        # At least one flash mentioned "No job selected".
        flash_msgs = [c.args[0] for c in overlay._test_app._flash_hint.call_args_list]
        assert any("No job selected" in m for m in flash_msgs)

    def test_action_failure_logs_exception_and_flashes(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        patched_mutators.pause.side_effect = RuntimeError("boom")
        with patch("hermes_cli.tui.overlays.cron._log") as m_log:
            _run_mutation_body(overlay, "pause", "j1", "alpha")
        assert m_log.exception.called
        # Flash marshalled with WARN-level failure.
        warn_flashed = any(
            call.args[1] is overlay._test_app._flash_hint
            and "failed" in str(call.args[2])
            for call in patched_mutators.scft.call_args_list
            if len(call.args) >= 3
        )
        assert warn_flashed

    def test_action_success_reloads_table(self, patched_mutators):
        overlay = _make_overlay(visible=True)
        _seed_table(overlay, [_make_job("j1", "alpha")])
        _run_mutation_body(overlay, "pause", "j1", "alpha")
        # safe_call_from_thread should have been invoked with overlay._load_jobs once.
        loaded = any(
            call.args[1] == overlay._load_jobs
            for call in patched_mutators.scft.call_args_list
            if len(call.args) >= 2
        )
        assert loaded


# ===========================================================================
# WIRE-CRON-SLASH-LIST (2)
# ===========================================================================


class TestSlashList:
    def test_slash_cron_opens_overlay(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = _make_app_stub()
        svc = CommandsService(app)
        assert svc.handle_tui_command("/cron") is True
        assert app._cron_overlay_mock.show_overlay.called

    def test_slash_cron_list_opens_overlay(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = _make_app_stub()
        svc = CommandsService(app)
        assert svc.handle_tui_command("/cron list") is True
        assert app._cron_overlay_mock.show_overlay.called


# ===========================================================================
# WIRE-CRON-SLASH-PAUSE / RESUME / RUN / REMOVE (8)
# ===========================================================================


class TestSlashSingleJob:
    def _svc(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = _make_app_stub()
        return CommandsService(app), app

    def test_slash_cron_pause_calls_pause_job(self):
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=_make_job("j1", "alpha")), \
             patch("cron.jobs.pause_job") as m_pause, \
             patch("cron.jobs.resume_job"), patch("cron.jobs.trigger_job"), \
             patch("cron.jobs.remove_job"):
            assert svc.handle_tui_command("/cron pause alpha") is True
        m_pause.assert_called_once_with("j1")

    def test_slash_cron_resume_calls_resume_job(self):
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=_make_job("j1", "alpha")), \
             patch("cron.jobs.pause_job"), \
             patch("cron.jobs.resume_job") as m_resume, \
             patch("cron.jobs.trigger_job"), patch("cron.jobs.remove_job"):
            assert svc.handle_tui_command("/cron resume alpha") is True
        m_resume.assert_called_once_with("j1")

    def test_slash_cron_run_calls_trigger_job(self):
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=_make_job("j1", "alpha")), \
             patch("cron.jobs.pause_job"), patch("cron.jobs.resume_job"), \
             patch("cron.jobs.trigger_job") as m_trigger, patch("cron.jobs.remove_job"):
            assert svc.handle_tui_command("/cron run alpha") is True
        m_trigger.assert_called_once_with("j1")
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("Queued" in m for m in flash_msgs)

    def test_slash_cron_remove_calls_remove_job(self):
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=_make_job("j1", "alpha")), \
             patch("cron.jobs.pause_job"), patch("cron.jobs.resume_job"), \
             patch("cron.jobs.trigger_job"), patch("cron.jobs.remove_job") as m_remove:
            assert svc.handle_tui_command("/cron remove alpha") is True
        m_remove.assert_called_once_with("j1")

    def test_slash_cron_pause_missing_ref_flashes_usage(self):
        svc, app = self._svc()
        # No mocks needed — short-circuit at usage check.
        assert svc.handle_tui_command("/cron pause") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("Usage" in m and "pause" in m for m in flash_msgs)

    def test_slash_cron_pause_unknown_ref_flashes_not_found(self):
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=None), \
             patch("cron.jobs.pause_job"), patch("cron.jobs.resume_job"), \
             patch("cron.jobs.trigger_job"), patch("cron.jobs.remove_job"):
            assert svc.handle_tui_command("/cron pause ghost") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("No cron job matching" in m for m in flash_msgs)

    def test_slash_cron_pause_ambiguous_ref_flashes_ambiguous(self):
        from cron.jobs import AmbiguousJobReference
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", side_effect=AmbiguousJobReference("dup", [])), \
             patch("cron.jobs.pause_job"), patch("cron.jobs.resume_job"), \
             patch("cron.jobs.trigger_job"), patch("cron.jobs.remove_job"):
            assert svc.handle_tui_command("/cron pause dup") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("Ambiguous" in m for m in flash_msgs)

    def test_slash_cron_remove_does_not_require_double_press(self):
        """CLI form removes directly — overlay's two-press confirm is overlay-only."""
        svc, app = self._svc()
        with patch("cron.jobs.resolve_job_ref", return_value=_make_job("j1", "alpha")), \
             patch("cron.jobs.pause_job"), patch("cron.jobs.resume_job"), \
             patch("cron.jobs.trigger_job"), patch("cron.jobs.remove_job") as m_remove:
            assert svc.handle_tui_command("/cron remove alpha") is True
        # Removed on first call — no double-press needed.
        m_remove.assert_called_once_with("j1")


# ===========================================================================
# WIRE-CRON-SLASH-ADD / EDIT (3)
# ===========================================================================


class TestSlashAddEdit:
    def _svc(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = _make_app_stub()
        return CommandsService(app), app

    def test_slash_cron_add_flashes_delegate_hint(self):
        svc, app = self._svc()
        assert svc.handle_tui_command("/cron add") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("hermes cron add" in m for m in flash_msgs)

    def test_slash_cron_create_flashes_delegate_hint(self):
        svc, app = self._svc()
        assert svc.handle_tui_command("/cron create") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("hermes cron add" in m for m in flash_msgs)

    def test_slash_cron_edit_with_name_flashes_delegate_hint(self):
        svc, app = self._svc()
        assert svc.handle_tui_command("/cron edit alpha") is True
        flash_msgs = [c.args[0] for c in app._flash_hint.call_args_list]
        assert any("hermes cron edit" in m for m in flash_msgs)


# ===========================================================================
# HIGH-1 mitigation gate (1) — exclusive worker group on _do_mutation
# ===========================================================================


class TestHIGH1WorkerGroup:
    def test_overlay_worker_uses_exclusive_group(self):
        """HIGH-1: _do_mutation must declare exclusive=True + group='cron-overlay-mutate'.

        AST-introspect the source rather than the wrapped attribute because
        textual.work stores the metadata differently across versions.
        """
        import ast
        from hermes_cli.tui.overlays import cron as _cron_mod
        src = inspect.getsource(_cron_mod)
        tree = ast.parse(src)
        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_do_mutation":
                for deco in node.decorator_list:
                    if not isinstance(deco, ast.Call):
                        continue
                    kws = {k.arg: k.value for k in deco.keywords}
                    excl = kws.get("exclusive")
                    grp = kws.get("group")
                    if (
                        isinstance(excl, ast.Constant) and excl.value is True
                        and isinstance(grp, ast.Constant) and grp.value == "cron-overlay-mutate"
                    ):
                        found = True
                        break
        assert found, "HIGH-1: @work on _do_mutation must declare exclusive=True + group='cron-overlay-mutate'"
