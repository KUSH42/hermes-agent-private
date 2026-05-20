"""CuratorOverlay — `/curator` skill status display (WIRE-6).

Read-only DataTable surface over ``agent.curator.list_skills_status()``.
Worker fetch off the event loop (filesystem walk + report read). Permanent
widget; mirrors GQuotaOverlay lifecycle (gquota.py:35).

Mutating row actions (p/u/r) shell to ``hermes curator <sub>`` via the
``_curator_bridge.delegate_sync`` helper; reasons documented in
spec_tui_wire_6_curator_overlay.md (Read/write split rationale).
"""
from __future__ import annotations

import logging
import os
import subprocess
from typing import TYPE_CHECKING, Any, List

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import DataTable, Static

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.services.feedback import WARN as _WARN

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

_CURATOR_TIMEOUT_SECS = 20  # ~50ms typical; 20s ceiling guards against hung CLI
_COLUMNS = ("name", "kind", "last_run", "pinned", "idle_days", "size")


# ---------------------------------------------------------------------------
# Bridge — pure functions, importable for tests without mounting overlay
# ---------------------------------------------------------------------------

class _curator_bridge:
    """Namespace of pure helpers. Not a typical class; used as a module-level
    namespace so tests can monkeypatch in one place."""

    @staticmethod
    def fetch_status_sync() -> List[dict]:
        """In-process curator status fetch. Lazy-imports agent.curator to keep
        TUI cold-start cost down."""
        from agent.curator import list_skills_status as _lss
        return _lss()

    @staticmethod
    def delegate_sync(args: List[str]) -> tuple[int, str, str]:
        """Shell to ``hermes curator <args...>``; returns (rc, stdout, stderr).

        Console script per pyproject.toml:213; NOT ``python -m hermes_cli``.
        """
        env = os.environ.copy()
        cp = subprocess.run(
            ["hermes", "curator", *args],
            env=env, capture_output=True, text=True,
            timeout=_CURATOR_TIMEOUT_SECS,
        )
        return cp.returncode, cp.stdout, cp.stderr


# ---------------------------------------------------------------------------
# Overlay
# ---------------------------------------------------------------------------

class CuratorOverlay(ModalOverlayMixin, Widget):
    """Read-only skill curator overlay. Open with /curator."""

    _push_modal_on_mount: bool = False  # permanent widget; mirrors GQuotaOverlay

    DEFAULT_CSS = """
    CuratorOverlay {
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
    CuratorOverlay.--visible { display: block; }
    CuratorOverlay #curator-title { height: 1; padding: 0 1; color: $accent; }
    CuratorOverlay #curator-status { height: auto; max-height: 50%; }
    CuratorOverlay #curator-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
        Binding("p", "pin_row", show=False),
        Binding("u", "unpin_row", show=False),
        Binding("r", "restore_row", show=False),
    ]

    _skill_count: reactive[int] = reactive(0)

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._fetch_inflight: bool = False
        # Cached snapshot from last fetch — used by slash handler to validate
        # `pin <name>` against existing skills (LOW-1).
        self._last_snapshot: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Static("", id="curator-title")
        yield DataTable(id="curator-status", cursor_type="row", zebra_stripes=True)
        yield Static("[dim]p pin · u unpin · r restore · Esc close[/dim]", id="curator-footer")

    def on_mount(self) -> None:
        # Permanent-widget lifecycle: walk past mixin (mirrors GQuotaOverlay.on_mount).
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()
        # Pre-populate columns once.
        try:
            tbl = self.query_one("#curator-status", DataTable)
            if not tbl.columns:
                for col in _COLUMNS:
                    tbl.add_column(col, key=col)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, columns added on first populate
            _log.debug("CuratorOverlay.on_mount: #curator-status missing")

    def on_unmount(self) -> None:
        super().on_unmount()

    # ------------------------------------------------------------------ API

    def action_dismiss(self) -> None:
        self.dismiss_overlay()

    def dismiss_overlay(self) -> None:
        target = self._restore_focus_to()
        self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent widget override)
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: pop_modal absent in tests/stub apps — graceful degrade
                _log.debug("CuratorOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("CuratorOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    def open_overlay(self) -> None:
        """Show overlay and dispatch status fetch in worker thread."""
        if self._fetch_inflight:
            self._show_overlay_chrome("Fetching…")
            return
        self._fetch_inflight = True
        self._show_overlay_chrome("Fetching…")
        self._fetch_status_worker()

    def _show_overlay_chrome(self, placeholder: str) -> None:
        self.border_title = "Curator — skill status"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("CuratorOverlay.open_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by _show_overlay_chrome (permanent widget override)
        try:
            self.query_one("#curator-title", Static).update(f"[dim]{placeholder}[/dim]")
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title not composed yet
            pass
        try:
            self.focus()
        except Exception:
            _log.debug("CuratorOverlay._show_overlay_chrome: focus failed", exc_info=True)

    # ------------------------------------------------------------- worker

    # il-w1: thread worker; top-level try wraps full body incl. imports + marshalling
    @work(thread=True)
    def _fetch_status_worker(self) -> None:
        """Off-event-loop curator status fetch."""
        try:
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            try:
                rows = _curator_bridge.fetch_status_sync()
            except Exception as exc:
                _log.info("CuratorOverlay: status fetch failed", exc_info=True)
                _scft(self.app, self._render_error, exc)
                return
            _scft(self.app, self.populate, rows)
        except Exception as exc:  # catch-all so worker never dies silently
            _log.exception("CuratorOverlay._fetch_status_worker: unexpected failure")
            try:
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(self.app, self._render_error, exc)
            except Exception:
                _log.exception("CuratorOverlay._fetch_status_worker: error-marshal also failed")

    # --------------------------------------------------------- render path

    def populate(self, rows: List[dict]) -> None:
        """Event-loop only: render rows into the DataTable."""
        if not self.has_class("--visible"):
            self._fetch_inflight = False
            return
        self._fetch_inflight = False
        self._last_snapshot = list(rows)
        try:
            self._skill_count = len(rows)
        except Exception:  # il-ex-1-exempt: Reactive write requires mounted Node — degrade in tests / pre-mount paths so populate completes its DataTable update
            _log.debug("CuratorOverlay.populate: _skill_count reactive write skipped", exc_info=True)
        try:
            tbl = self.query_one("#curator-status", DataTable)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, snapshot still cached
            return
        tbl.clear()
        if not tbl.columns:
            for col in _COLUMNS:
                tbl.add_column(col, key=col)
        try:
            self.query_one("#curator-title", Static).update(
                f"[bold]Curator[/bold]  ({len(rows)} skill{'s' if len(rows) != 1 else ''})"
            )
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title widget missing, table still populated
            pass
        for r in rows:
            last_run = r.get("last_activity_at") or "—"
            pinned = "yes" if r.get("pinned") else "no"
            idle = _format_idle_days(r.get("last_activity_at"))
            size_kb = f"{(r.get('size_bytes') or 0) // 1024}k"
            tbl.add_row(
                str(r.get("name", "")),
                str(r.get("kind", "")),
                str(last_run),
                pinned,
                idle,
                size_kb,
                key=str(r.get("name", "")),
            )

    def _render_error(self, exc: Exception) -> None:
        if not self.has_class("--visible"):
            self._fetch_inflight = False
            return
        self._fetch_inflight = False
        self.dismiss_overlay()
        self.app._flash_hint(f"Curator status failed: {exc}", 3.0, level=_WARN)

    # ------------------------------------------------------------ actions

    def _current_row_name(self) -> str | None:
        """Return the name (row key) under the cursor, or None."""
        try:
            tbl = self.query_one("#curator-status", DataTable)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — no table means no cursor; row action no-ops safely
            return None
        try:
            row_key = tbl.coordinate_to_cell_key(tbl.cursor_coordinate).row_key
        except Exception:
            _log.debug("CuratorOverlay._current_row_name: cursor lookup failed", exc_info=True)
            return None
        # row_key.value is the key string we set in add_row.
        val = getattr(row_key, "value", row_key)
        return str(val) if val else None

    def action_pin_row(self) -> None:
        name = self._current_row_name()
        if name:
            delegate_curator_async(self.app, ["pin", name], overlay=self)

    def action_unpin_row(self) -> None:
        name = self._current_row_name()
        if name:
            delegate_curator_async(self.app, ["unpin", name], overlay=self)

    def action_restore_row(self) -> None:
        name = self._current_row_name()
        if name:
            delegate_curator_async(self.app, ["restore", name], overlay=self)


# ---------------------------------------------------------------------------
# Helpers (module-level, importable from commands.py)
# ---------------------------------------------------------------------------

def _format_idle_days(last_iso: Any) -> str:
    """Render idle-days as integer string; '—' if no timestamp."""
    if not last_iso:
        return "—"
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(str(last_iso))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt
        return f"{max(0, delta.days)}d"
    except (TypeError, ValueError):  # il-ex-1-exempt: malformed timestamp from report or legacy state.json — degrade to em-dash placeholder rather than crashing overlay render
        return "—"


def delegate_curator_async(app: Any, args: List[str], *, overlay: "CuratorOverlay | None" = None) -> None:
    """Spawn a worker that shells to ``hermes curator <args...>`` and flashes
    the result. If ``overlay`` is open after completion, re-fetch its status.

    Mirrors the kanban ``_async_delegate`` contract from WIRE-K-MUTATIONS;
    parameterised CLI head ``"curator"``.
    """
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

    def _do() -> None:
        # il-w1: thread worker callable; top-level try wraps full body
        try:
            try:
                rc, _stdout, stderr = _curator_bridge.delegate_sync(args)
            except subprocess.TimeoutExpired:
                _log.info("curator delegate timed out: %r", args, exc_info=True)
                _scft(app, app._flash_hint, f"curator {args[0]}: timeout", 2.5, _WARN)
                return
            except FileNotFoundError:
                _log.info("curator delegate: hermes console script not found", exc_info=True)
                _scft(app, app._flash_hint, "curator: hermes CLI not on PATH", 3.0, _WARN)
                return
            sub_label = args[0] if args else "?"
            if rc == 0:
                _scft(app, app._flash_hint, f"curator {sub_label}: ok", 2.0)
            else:
                first_err = (stderr.splitlines()[0] if stderr else "").strip() or "see logs"
                _scft(
                    app, app._flash_hint,
                    f"curator {sub_label} failed (rc={rc}): {first_err}",
                    3.0, _WARN,
                )
            # Refresh overlay if still open.
            if overlay is not None:
                _scft(app, _refresh_overlay_if_open, overlay)
        except Exception:  # catch-all so worker never dies silently
            _log.exception("delegate_curator_async: unexpected failure")

    try:
        app.run_worker(_do, thread=True, group="curator-delegate")
    except Exception:
        _log.warning("delegate_curator_async: run_worker failed", exc_info=True)
        app._flash_hint("curator delegate could not start", 2.0, level=_WARN)


def _refresh_overlay_if_open(overlay: "CuratorOverlay") -> None:
    """Event-loop-only: re-fetch status if overlay is still visible."""
    try:
        if overlay.has_class("--visible") and not overlay._fetch_inflight:
            overlay._fetch_inflight = True
            overlay._fetch_status_worker()
    except Exception:
        _log.debug("_refresh_overlay_if_open: refresh skipped", exc_info=True)
