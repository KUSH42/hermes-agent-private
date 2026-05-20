"""CronOverlay — `/cron` scheduled-job management overlay (WIRE-4).

Read/write surface over ``cron.jobs.list_jobs`` and the public mutators
(``pause_job``, ``resume_job``, ``trigger_job``, ``remove_job``). Worker
fetch and mutations off the event loop (file I/O). Permanent widget;
mirrors GQuotaOverlay / CuratorOverlay lifecycle.

HIGH-1 mitigation: mutations run on a single exclusive worker group
``cron-overlay-mutate`` so a burst of keypresses cannot fan out parallel
writes from the TUI. Cross-process race vs the cron gateway is a known
limitation documented in the spec; not closed here.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, List

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import DataTable, Static

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.services.feedback import WARN as _WARN

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

_COLUMNS = ("Name", "Schedule", "Next run", "Last run", "State")
_PLACEHOLDER_TEXT = "No scheduled jobs — use `/cron add`"
_DISARM_SECS = 3.0


class CronOverlay(ModalOverlayMixin, Widget):
    """Scheduled-job overlay. Open with /cron or /cron list."""

    _push_modal_on_mount: bool = False  # permanent widget; mirrors GQuotaOverlay

    DEFAULT_CSS = """
    CronOverlay {
        display: none;
        layer: overlay;
        dock: top;
        height: auto;
        max-height: 70%;
        min-height: 6;
        width: 1fr;
        max-width: 120;
        margin: 1 2;
        padding: 0 1;
        background: $surface;
        border: tall $primary 15%;
        border-title-align: left;
        border-title-color: $accent;
    }
    CronOverlay.--visible { display: block; }
    CronOverlay #cron-title { height: 1; padding: 0 1; color: $accent; }
    CronOverlay #cron-table { height: auto; max-height: 50%; }
    CronOverlay #cron-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
        Binding("r", "refresh", show=False),
        Binding("enter", "toggle_pause", show=False),
        Binding("space", "toggle_pause", show=False),
        Binding("x", "run_now", show=False),
        Binding("d", "remove_row", show=False),
    ]

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._jobs: list[dict] = []
        # MED-2 two-press remove confirm state machine
        self._armed_for_row: str | None = None
        self._armed_timer: Any = None  # textual.timer.Timer | None
        # Track last cursor row to detect cursor-move disarm.
        self._last_cursor_row: int = 0

    def compose(self) -> ComposeResult:
        yield Static("", id="cron-title")
        yield DataTable(id="cron-table", cursor_type="row", zebra_stripes=True)
        yield Static(
            "[dim]Enter/Space pause·resume · x run-now · d delete (2×) · r refresh · Esc close[/dim]",
            id="cron-footer",
        )

    def on_mount(self) -> None:
        # Permanent-widget lifecycle: walk past mixin (mirrors GQuotaOverlay.on_mount).
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()
        # Pre-populate columns once.
        try:
            tbl = self.query_one("#cron-table", DataTable)
            if not tbl.columns:
                for col in _COLUMNS:
                    tbl.add_column(col, key=col)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, columns added on first populate
            _log.debug("CronOverlay.on_mount: #cron-table missing")

    def on_unmount(self) -> None:
        # _modal_registered guard in ModalOverlayMixin prevents double-pop.
        super().on_unmount()

    # ------------------------------------------------------------------ API

    def action_dismiss(self) -> None:
        self.dismiss_overlay()

    def dismiss_overlay(self) -> None:
        """Permanent-widget dismiss: hide without removing from DOM."""
        # MED-2: cancel any pending arm-timer; clear state.
        self._disarm_remove()
        target = self._restore_focus_to()
        self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent widget override)
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: pop_modal absent in tests/stub apps — graceful degrade
                _log.debug("CronOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("CronOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    def show_overlay(self) -> None:
        """Show overlay and refresh job list in worker thread."""
        self._show_overlay_chrome("Loading…")
        self._load_jobs()

    # Back-compat alias mirroring CuratorOverlay/GQuotaOverlay naming.
    open_overlay = show_overlay

    def _show_overlay_chrome(self, placeholder: str) -> None:
        self.border_title = "Cron — scheduled jobs"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("CronOverlay.show_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by _show_overlay_chrome (permanent widget override)
        try:
            self.query_one("#cron-title", Static).update(f"[dim]{placeholder}[/dim]")
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title not composed yet
            pass
        try:
            self.focus()
        except Exception:
            _log.debug("CronOverlay._show_overlay_chrome: focus failed", exc_info=True)

    # ------------------------------------------------------------- worker

    # il-w1: thread worker; top-level try wraps full body incl. imports + marshalling
    @work(thread=True)
    def _load_jobs(self) -> None:
        """Off-event-loop job list fetch."""
        try:
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            from cron.jobs import list_jobs as _list_jobs
            try:
                jobs = _list_jobs(include_disabled=True)
            except Exception as exc:
                _log.exception("CronOverlay._load_jobs: list_jobs failed")
                _scft(self.app, self._render_error, exc)
                return
            _scft(self.app, self._populate, list(jobs))
        except Exception as exc:  # catch-all so worker never dies silently
            _log.exception("CronOverlay._load_jobs: unexpected failure")
            try:
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(self.app, self._render_error, exc)
            except Exception:
                _log.exception("CronOverlay._load_jobs: error-marshal also failed")

    # --------------------------------------------------------- render path

    def _populate(self, jobs: List[dict]) -> None:
        """Event-loop only: render rows into the DataTable."""
        if not self.has_class("--visible"):
            return
        self._jobs = list(jobs)
        try:
            tbl = self.query_one("#cron-table", DataTable)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, snapshot still cached
            return
        tbl.clear()
        if not tbl.columns:
            for col in _COLUMNS:
                tbl.add_column(col, key=col)
        try:
            self.query_one("#cron-title", Static).update(
                f"[bold]Cron[/bold]  ({len(jobs)} job{'s' if len(jobs) != 1 else ''})"
            )
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title widget missing, table still populated
            pass
        if not jobs:
            # Empty-state placeholder row carries job_id=None (sentinel key).
            tbl.add_row(_PLACEHOLDER_TEXT, "", "", "", "", key="__placeholder__")
            return
        from cron.jobs import _schedule_display_for_job
        for j in jobs:
            job_id = str(j.get("id", "") or "")
            name = str(j.get("name") or (job_id[:8] if job_id else ""))
            try:
                schedule = _schedule_display_for_job(j)
            except Exception:  # il-ex-1-exempt: schedule formatter is best-effort — bad job records still render with "?" rather than crash the populate loop
                schedule = "?"
            next_run = str(j.get("next_run_at") or "—")
            last_run = str(j.get("last_run_at") or "—")
            state = str(j.get("state") or "scheduled")
            tbl.add_row(name, schedule, next_run, last_run, state, key=job_id or "__noid__")

    def _render_error(self, exc: Exception) -> None:
        if not self.has_class("--visible"):
            return
        self.app._flash_hint(f"Cron list failed: {exc}", 3.0, level=_WARN)

    # ------------------------------------------------------------- helpers

    def _current_job_id(self) -> str | None:
        """Return the job_id under the cursor, or None for placeholder/no-row."""
        try:
            tbl = self.query_one("#cron-table", DataTable)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — no table means no cursor; row action no-ops safely
            return None
        try:
            row_key = tbl.coordinate_to_cell_key(tbl.cursor_coordinate).row_key
        except Exception:
            _log.debug("CronOverlay._current_job_id: cursor lookup failed", exc_info=True)
            return None
        val = getattr(row_key, "value", row_key)
        if val in (None, "", "__placeholder__", "__noid__"):
            return None
        return str(val)

    def _job_by_id(self, job_id: str) -> dict | None:
        for j in self._jobs:
            if str(j.get("id", "")) == job_id:
                return j
        return None

    def _disarm_remove(self) -> None:
        """Cancel arm-timer and clear armed-row state."""
        timer = self._armed_timer
        if timer is not None:
            try:
                timer.stop()
            except Exception:  # il-ex-1-exempt: timer already expired or absent in test stubs — best-effort discard since clearing the reference below is the only required cleanup
                pass
        self._armed_timer = None
        self._armed_for_row = None

    def _flash_no_selection(self) -> None:
        try:
            self.app._flash_hint("No job selected", 1.5)
        except Exception:
            _log.debug("CronOverlay: _flash_hint unavailable", exc_info=True)

    # ------------------------------------------------------------- actions

    def action_refresh(self) -> None:
        # MED-2: refresh invalidates row positions — cancel any pending arm.
        self._disarm_remove()
        self._load_jobs()

    def action_toggle_pause(self) -> None:
        job_id = self._current_job_id()
        if job_id is None:
            self._flash_no_selection()
            return
        # Cursor moved off a previously armed row? Disarm silently.
        if self._armed_for_row and self._armed_for_row != job_id:
            self._disarm_remove()
        job = self._job_by_id(job_id) or {}
        state = str(job.get("state") or "scheduled")
        verb = "resume" if state == "paused" else "pause"
        name = str(job.get("name") or job_id[:8])
        self._do_mutation(verb, job_id, name)

    def action_run_now(self) -> None:
        job_id = self._current_job_id()
        if job_id is None:
            self._flash_no_selection()
            return
        if self._armed_for_row and self._armed_for_row != job_id:
            self._disarm_remove()
        job = self._job_by_id(job_id) or {}
        name = str(job.get("name") or job_id[:8])
        self._do_mutation("run", job_id, name)

    def action_remove_row(self) -> None:
        job_id = self._current_job_id()
        if job_id is None:
            self._flash_no_selection()
            return
        # First press or different-row press → arm (or re-arm).
        if self._armed_for_row is None or self._armed_for_row != job_id:
            # Cancel prior arm if any (different-row re-arm).
            self._disarm_remove()
            self._armed_for_row = job_id
            try:
                self._armed_timer = self.set_timer(_DISARM_SECS, self._disarm_remove)  # il-timer-exempt: arm-timer reference stored on self._armed_timer so dismiss_overlay/action_refresh/different-row-arm can cancel it deterministically before fire
            except Exception:
                _log.debug("CronOverlay.action_remove_row: set_timer unavailable", exc_info=True)
                self._armed_timer = None
            job = self._job_by_id(job_id) or {}
            name = str(job.get("name") or job_id[:8])
            try:
                self.app._flash_hint(f"Press d again to delete {name}", _DISARM_SECS)
            except Exception:
                _log.debug("CronOverlay.action_remove_row: flash failed", exc_info=True)
            return
        # Second press on same row within 3s → fire remove.
        job = self._job_by_id(job_id) or {}
        name = str(job.get("name") or job_id[:8])
        self._disarm_remove()
        self._do_mutation("remove", job_id, name)

    def on_data_table_row_highlighted(self, event: Any) -> None:
        """Cursor moved to a different row — clear armed state silently."""
        if self._armed_for_row is None:
            return
        # Best-effort: re-resolve current job under cursor and compare.
        current = self._current_job_id()
        if current != self._armed_for_row:
            self._disarm_remove()

    # ------------------------------------------------------------- mutator

    # HIGH-1: exclusive worker group prevents fan-out of parallel writes from
    # rapid keypresses. Cross-process race against the gateway is documented
    # in the spec — not closed here.
    # il-w1: thread worker; top-level try wraps full body incl. imports + marshalling
    @work(thread=True, exclusive=True, group="cron-overlay-mutate")
    def _do_mutation(self, verb: str, job_id: str, name: str) -> None:
        """Off-event-loop mutation dispatch (pause/resume/run/remove)."""
        try:
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            from cron.jobs import (
                pause_job as _pause_job,
                resume_job as _resume_job,
                trigger_job as _trigger_job,
                remove_job as _remove_job,
            )
            try:
                if verb == "pause":
                    _pause_job(job_id)
                    msg = f"Paused '{name}'"
                elif verb == "resume":
                    _resume_job(job_id)
                    msg = f"Resumed '{name}'"
                elif verb == "run":
                    _trigger_job(job_id)
                    msg = f"Queued '{name}' for next scheduler tick"
                elif verb == "remove":
                    _remove_job(job_id)
                    msg = f"Removed '{name}'"
                else:
                    msg = f"Unknown action: {verb}"
            except Exception as exc:
                _log.exception("CronOverlay._do_mutation: %s failed for %r", verb, job_id)
                _scft(self.app, self.app._flash_hint, f"Cron {verb} failed: {exc}", 3.0, level=_WARN)
                return
            _scft(self.app, self.app._flash_hint, msg, 2.0)
            # Refresh table after mutation.
            _scft(self.app, self._load_jobs)
        except Exception:  # catch-all so worker never dies silently
            _log.exception("CronOverlay._do_mutation: unexpected failure")
