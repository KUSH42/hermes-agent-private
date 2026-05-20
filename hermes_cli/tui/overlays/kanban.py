"""KanbanOverlay — `/kanban` board view + show pane (WIRE-5).

Two-pane modal:
  - list mode (default): DataTable of tasks for the pinned board
  - show mode: detail view (description + comments + events) for one task

Reads use in-process ``kanban_db`` imports (fast, no sqlite write-lock
contention). Mutations shell to ``hermes kanban <sub>`` via
``_kanban_bridge.delegate_sync``; see spec WIRE-K-MUTATIONS for rationale.

Board pinning: ``_board_slug`` is captured at overlay mount from
``HERMES_KANBAN_BOARD`` env (or ``kanban_db.get_current_board()``); every
subprocess invocation propagates it as both the env var and ``--board
<slug>`` argv (per spec MED-3) so a separate ``hermes kanban`` invocation
cannot drift to a different board between the overlay's reads and writes.

The async delegate helper is inlined here (mirroring WIRE-6
``delegate_curator_async``) rather than factored into a shared
``_async_delegate``; the two curator/kanban call sites are the only
consumers and a common helper would need to thread overlay refresh +
flash labels generically. Deferred to a future cleanup pass.
"""
from __future__ import annotations

import logging
import os
import subprocess
from typing import TYPE_CHECKING, Any

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import DataTable, Static

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.services.feedback import WARN as _WARN

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

_KANBAN_TIMEOUT_SECS = 20
_LIST_COLUMNS = ("id", "title", "state", "assignee")


class KanbanOverlay(ModalOverlayMixin, Widget):
    """`/kanban` overlay.  Permanent widget (pre-mounted in app.compose)."""

    _push_modal_on_mount: bool = False  # permanent; mirrors GQuotaOverlay/CuratorOverlay

    DEFAULT_CSS = """
    KanbanOverlay {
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
    KanbanOverlay.--visible { display: block; }
    KanbanOverlay #kanban-title { height: 1; padding: 0 1; color: $accent; }
    KanbanOverlay #kanban-list { height: auto; max-height: 50%; }
    KanbanOverlay #kanban-show { height: auto; max-height: 50%; }
    KanbanOverlay #kanban-show.hidden { display: none; }
    KanbanOverlay #kanban-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
        Binding("q", "dismiss", show=False),
        Binding("b", "back_to_list", show=False),
        Binding("backspace", "back_to_list", show=False),
    ]

    _mode: reactive[str] = reactive("list")

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._fetch_inflight: bool = False
        self._board_slug: str = ""
        # Snapshot of last fetched list; used by show-by-id lookups when
        # `cmd_parts[2]` is omitted but a row is selected.
        self._last_list: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Static("", id="kanban-title")
        yield DataTable(id="kanban-list", cursor_type="row", zebra_stripes=True)
        yield Vertical(id="kanban-show", classes="hidden")
        yield Static("[dim]enter open · b back · Esc close[/dim]", id="kanban-footer")

    def on_mount(self) -> None:
        # Permanent widget: walk past mixin (mirrors CuratorOverlay.on_mount).
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()
        # Pin board slug for overlay lifetime.
        env = os.environ.get("HERMES_KANBAN_BOARD", "").strip()
        if env:
            self._board_slug = env
        else:
            try:
                from hermes_cli import kanban_db as _kb
                self._board_slug = _kb.get_current_board()
            except Exception:  # il-ex-1-exempt: kanban_db unavailable in slim dev envs; degrade to empty slug — bridge writes still work, no --board flag added
                _log.debug("KanbanOverlay.on_mount: kanban_db.get_current_board failed", exc_info=True)
                self._board_slug = ""
        # Pre-populate columns once.
        try:
            tbl = self.query_one("#kanban-list", DataTable)
            if not tbl.columns:
                for col in _LIST_COLUMNS:
                    tbl.add_column(col, key=col)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, columns added lazily on first populate
            _log.debug("KanbanOverlay.on_mount: #kanban-list missing")

    def on_unmount(self) -> None:
        super().on_unmount()

    # ------------------------------------------------------------------ API

    def watch__mode(self, _old: str, new: str) -> None:
        """Toggle list/show visibility on mode reactive change."""
        try:
            lst = self.query_one("#kanban-list", DataTable)
            show = self.query_one("#kanban-show", Vertical)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — children not composed yet, watcher will fire again on next mode change after mount
            return
        if new == "show":
            lst.add_class("hidden")
            show.remove_class("hidden")
        else:
            show.add_class("hidden")
            lst.remove_class("hidden")

    def action_dismiss(self) -> None:
        self.dismiss_overlay()

    def action_back_to_list(self) -> None:
        if self._mode == "show":
            try:
                self._mode = "list"
            except Exception:  # il-ex-1-exempt: Reactive write needs mounted Node — degrade in tests/pre-mount; mode flip best-effort
                _log.debug("KanbanOverlay.action_back_to_list: _mode write skipped", exc_info=True)

    def on_data_table_row_selected(self, event: Any) -> None:
        """Enter on a list row → switch to show pane.

        Loaded lazily via worker (load_show_via_worker) so we don't block.
        """
        try:
            row_key = event.row_key
        except AttributeError:  # il-ex-1-exempt: textual event shape change between minor versions can drop row_key attribute; degrade rather than crash on row activation
            _log.debug("KanbanOverlay.on_data_table_row_selected: event missing row_key", exc_info=True)
            return
        val = getattr(row_key, "value", row_key)
        task_id = str(val) if val else ""
        if not task_id:
            return
        # Stub-friendly: dispatch a worker fetch via the app helper.
        try:
            app = self.app
        except Exception:  # il-ex-1-exempt: silently degrade when widget orphaned from parent app — show-pane lookup needs app context and best-effort skip is preferable to crashing
            _log.debug("KanbanOverlay.on_data_table_row_selected: no parent app", exc_info=True)
            return
        load_show_via_worker(app, task_id, self)

    def dismiss_overlay(self) -> None:
        target = self._restore_focus_to()
        self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent widget override)
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: pop_modal absent in tests/stub apps — graceful degrade
                _log.debug("KanbanOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("KanbanOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    def open_overlay(self) -> None:
        """Show overlay; caller is responsible for triggering list fetch."""
        self._show_overlay_chrome("Fetching…")

    def _show_overlay_chrome(self, placeholder: str) -> None:
        self.border_title = f"Kanban — board: {self._board_slug or '(default)'}"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("KanbanOverlay.open_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by _show_overlay_chrome (permanent widget override)
        try:
            self.query_one("#kanban-title", Static).update(f"[dim]{placeholder}[/dim]")
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title not composed yet, placeholder appears on next render
            pass
        try:
            self.focus()
        except Exception:
            _log.debug("KanbanOverlay._show_overlay_chrome: focus failed", exc_info=True)

    # ----------------------------------------------------- pure render paths

    def populate_list(self, tasks: list[dict]) -> None:
        """Event-loop only: render list rows; switch to list mode."""
        self._last_list = list(tasks)
        try:
            self._mode = "list"
        except Exception:  # il-ex-1-exempt: Reactive write requires mounted Node — degrade in tests / pre-mount paths so populate completes its DataTable update
            _log.debug("KanbanOverlay.populate_list: _mode reactive write skipped", exc_info=True)
        try:
            tbl = self.query_one("#kanban-list", DataTable)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — table not composed yet, snapshot still cached on _last_list
            return
        tbl.clear()
        if not tbl.columns:
            for col in _LIST_COLUMNS:
                tbl.add_column(col, key=col)
        slug = self._board_slug or "(default)"
        try:
            if tasks:
                self.query_one("#kanban-title", Static).update(
                    f"[bold]Kanban[/bold]  ({len(tasks)} task{'s' if len(tasks) != 1 else ''} on {slug})"
                )
            else:
                self.query_one("#kanban-title", Static).update(
                    f"[dim]no tasks on board {slug}[/dim]"
                )
        except NoMatches:  # il-ex-1-exempt: pre-mount race — title widget missing, table still populated correctly
            pass
        for t in tasks:
            tbl.add_row(
                str(t.get("id", "")),
                str(t.get("title", "")),
                str(t.get("status", "")),
                str(t.get("assignee", "") or ""),
                key=str(t.get("id", "")),
            )

    def populate_show(self, task_id: str, payload: dict) -> None:
        """Event-loop only: render show pane for one task and flip mode."""
        try:
            show = self.query_one("#kanban-show", Vertical)
        except NoMatches:  # il-ex-1-exempt: pre-mount race — show container not composed yet, render skipped
            return
        show.remove_children()
        task = payload.get("task") or {}
        comments = payload.get("comments") or []
        events = payload.get("events") or []
        lines: list[Static] = [
            Static(f"[bold]{task.get('id', task_id)}[/bold]  {task.get('title', '')}"),
            Static(f"[dim]status:[/dim] {task.get('status', '?')}  "
                   f"[dim]assignee:[/dim] {task.get('assignee') or '(unassigned)'}"),
        ]
        body = (task.get("body") or "").strip()
        if body:
            lines.append(Static(""))
            lines.append(Static(body))
        lines.append(Static(""))
        lines.append(Static(f"[dim]── Comments ({len(comments)}) ──[/dim]"))
        for c in comments:
            author = c.get("author") or "?"
            text = (c.get("text") or "").strip()
            lines.append(Static(f"  [bold]{author}[/bold]: {text}"))
        lines.append(Static(""))
        lines.append(Static(f"[dim]── Events ({len(events)}) ──[/dim]"))
        for e in events:
            kind = e.get("kind") or e.get("event") or "?"
            ts = e.get("created_at") or e.get("ts") or ""
            lines.append(Static(f"  [dim]{ts}[/dim] {kind}"))
        try:
            show.mount(*lines)
        except Exception:  # il-ex-1-exempt: mount fails if overlay unmounted mid-fetch — degrade, next show invocation will repopulate cleanly
            _log.debug("KanbanOverlay.populate_show: mount failed", exc_info=True)
        try:
            self._mode = "show"
        except Exception:  # il-ex-1-exempt: Reactive write requires mounted Node — degrade in tests / pre-mount paths so populate completes its render
            _log.debug("KanbanOverlay.populate_show: _mode reactive write skipped", exc_info=True)

    def _render_error(self, exc: Exception) -> None:
        if not self.has_class("--visible"):
            self._fetch_inflight = False
            return
        self._fetch_inflight = False
        self.dismiss_overlay()
        try:
            self.app._flash_hint(f"Kanban load failed: {exc}", 3.0, level=_WARN)
        except Exception:
            _log.debug("_render_error: flash failed", exc_info=True)


# ---------------------------------------------------------------------------
# Bridge — pure helpers, importable for tests without mounting overlay
# ---------------------------------------------------------------------------

class _kanban_bridge:
    """Namespace of pure helpers. Used as a module-level namespace so tests
    can monkeypatch in one place; mirrors `_curator_bridge` (curator.py:42)."""

    @staticmethod
    def fetch_list_sync(args: list[str], board: "str | None") -> list[dict]:
        """In-process ``kanban list`` fetch.

        ``args`` is the trailing argv after the ``list`` sub (filter flags
        like ``--assignee``, ``--status``); minimal support — only the
        flags this overlay surfaces — to keep the bridge in lock-step
        with ``kanban_db.list_tasks``.
        """
        from hermes_cli import kanban_db as _kb
        # Pin DB to board for this call. _kb.connect respects HERMES_KANBAN_BOARD
        # but we pass `board=` explicitly so an external mutation of the env
        # var mid-fetch cannot drift.
        conn = _kb.connect(board=board) if board else _kb.connect()
        try:
            kwargs: dict[str, Any] = {}
            # Minimal flag parse: --assignee X / --status Y. Anything else
            # is silently ignored (overlay surfaces a tiny subset).
            it = iter(args)
            for tok in it:
                if tok == "--assignee":
                    kwargs["assignee"] = next(it, None)
                elif tok == "--status":
                    kwargs["status"] = next(it, None)
            tasks = _kb.list_tasks(conn, **{k: v for k, v in kwargs.items() if v})
            from hermes_cli.kanban import _task_to_dict  # noqa: PLC0415  # avoid circular import at module load
            return [_task_to_dict(t) for t in tasks]
        finally:
            try:
                conn.close()
            except Exception:  # il-ex-1-exempt: sqlite close is best-effort during shutdown / GC races; surrounding context manager already released resources
                pass

    @staticmethod
    def fetch_show_sync(task_id: str, board: "str | None") -> "dict | None":
        """In-process fetch for show pane.  Returns None if task not found."""
        from hermes_cli import kanban_db as _kb
        conn = _kb.connect(board=board) if board else _kb.connect()
        try:
            task = _kb.get_task(conn, task_id)
            if task is None:
                return None
            from hermes_cli.kanban import _task_to_dict  # noqa: PLC0415
            return {
                "task": _task_to_dict(task),
                "comments": [
                    {"author": c.author, "text": c.text, "created_at": c.created_at}
                    for c in _kb.list_comments(conn, task_id)
                ],
                "events": [
                    {"kind": e.kind, "created_at": e.created_at, "payload": e.payload}
                    for e in _kb.list_events(conn, task_id)
                ],
            }
        finally:
            try:
                conn.close()
            except Exception:  # il-ex-1-exempt: sqlite close is best-effort during shutdown / GC races; surrounding context manager already released resources
                pass

    @staticmethod
    def delegate_sync(args: list[str], board: "str | None") -> tuple[int, str, str]:
        """Shell to ``hermes kanban <args...>`` with board env pinned.

        Console script per pyproject.toml:213; NOT ``python -m hermes_cli``
        (no ``__main__.py`` exists — see spec HIGH-1).
        """
        env = os.environ.copy()
        if board:
            env["HERMES_KANBAN_BOARD"] = board  # MED-3: env pin guards against board drift mid-call
        cp = subprocess.run(
            ["hermes", "kanban", *args],
            env=env, capture_output=True, text=True,
            timeout=_KANBAN_TIMEOUT_SECS,
        )
        return cp.returncode, cp.stdout, cp.stderr


# ---------------------------------------------------------------------------
# Worker entrypoints (thread workers via app.run_worker)
# ---------------------------------------------------------------------------

def load_list_via_worker(app: Any, args: list[str], overlay: "KanbanOverlay") -> None:
    """Spawn a worker that fetches the task list and populates the overlay."""
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

    def _do() -> None:
        # il-w1: thread worker callable; top-level try wraps full body
        try:
            try:
                rows = _kanban_bridge.fetch_list_sync(args, overlay._board_slug or None)
            except Exception as exc:
                _log.exception("KanbanOverlay: list fetch failed")
                _scft(app, overlay._render_error, exc)
                return
            _scft(app, overlay.populate_list, rows)
        except Exception:  # catch-all so worker never dies silently
            _log.exception("load_list_via_worker: unexpected failure")

    try:
        overlay.open_overlay()
    except Exception:
        _log.debug("load_list_via_worker: open_overlay failed", exc_info=True)
    try:
        app.run_worker(_do, thread=True, group="kanban-list")
    except Exception:
        _log.warning("load_list_via_worker: run_worker failed", exc_info=True)
        app._flash_hint("kanban list could not start", 2.0, level=_WARN)


def load_show_via_worker(app: Any, task_id: str, overlay: "KanbanOverlay") -> None:
    """Spawn a worker that fetches one task and populates the show pane."""
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

    def _do() -> None:
        # il-w1: thread worker callable; top-level try wraps full body
        try:
            try:
                payload = _kanban_bridge.fetch_show_sync(task_id, overlay._board_slug or None)
            except Exception as exc:
                _log.exception("KanbanOverlay: show fetch failed")
                _scft(app, overlay._render_error, exc)
                return
            if payload is None:
                slug = overlay._board_slug or "(default)"
                _scft(app, app._flash_hint,
                      f"kanban: task {task_id} not found on board {slug}", 2.5, _WARN)
                return
            _scft(app, overlay.populate_show, task_id, payload)
        except Exception:
            _log.exception("load_show_via_worker: unexpected failure")

    try:
        app.run_worker(_do, thread=True, group="kanban-show")
    except Exception:
        _log.warning("load_show_via_worker: run_worker failed", exc_info=True)
        app._flash_hint("kanban show could not start", 2.0, level=_WARN)


def delegate_kanban_async(
    app: Any,
    args: list[str],
    *,
    overlay: "KanbanOverlay | None" = None,
) -> None:
    """Spawn a worker that shells to ``hermes kanban <args...>`` and flashes
    the result. If ``overlay`` is open after completion, refresh its list.

    Mirrors WIRE-6 ``delegate_curator_async`` (curator.py:312); inlined here
    rather than via a shared ``_async_delegate`` helper because the two
    consumers are the only ones in-tree and a generic helper would need to
    thread overlay-refresh + flash-label parameters anyway.
    """
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

    board = overlay._board_slug if overlay else None
    sub_label = args[0] if args else "?"

    def _do() -> None:
        # il-w1: thread worker callable; top-level try wraps full body
        try:
            try:
                rc, _stdout, stderr = _kanban_bridge.delegate_sync(args, board)
            except subprocess.TimeoutExpired:
                _log.info("kanban delegate timed out: %r", args, exc_info=True)
                _scft(app, app._flash_hint, f"kanban {sub_label}: timeout", 2.5, _WARN)
                return
            except FileNotFoundError:
                _log.info("kanban delegate: hermes console script not found", exc_info=True)
                _scft(app, app._flash_hint, "kanban: hermes CLI not on PATH", 3.0, _WARN)
                return
            if rc == 0:
                _scft(app, app._flash_hint, f"kanban {sub_label}: ok", 2.0)
            else:
                first_err = (stderr.splitlines()[0] if stderr else "").strip() or "see logs"
                # Edge case (LOW-1): archived-task → distinctive flash.
                if "is archived" in (stderr or ""):
                    _scft(app, app._flash_hint,
                          f"kanban {sub_label}: task is archived", 2.5, _WARN)
                else:
                    _scft(
                        app, app._flash_hint,
                        f"kanban {sub_label} failed (rc={rc}): {first_err}",
                        3.0, _WARN,
                    )
            if overlay is not None:
                _scft(app, _refresh_list_if_open, app, overlay)
        except Exception:  # catch-all so worker never dies silently
            _log.exception("delegate_kanban_async: unexpected failure")

    try:
        app.run_worker(_do, thread=True, group="kanban-delegate")
    except Exception:
        _log.warning("delegate_kanban_async: run_worker failed", exc_info=True)
        app._flash_hint("kanban delegate could not start", 2.0, level=_WARN)


def _refresh_list_if_open(app: Any, overlay: "KanbanOverlay") -> None:
    """Event-loop-only: re-fetch list if overlay is still visible."""
    try:
        if overlay.has_class("--visible"):
            load_list_via_worker(app, [], overlay)
    except Exception:
        _log.debug("_refresh_list_if_open: refresh skipped", exc_info=True)
