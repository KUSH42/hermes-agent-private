"""MCPPickerOverlay — two-pane modal listing MCP servers + status.  # il-glyph-exempt: pre-DSR literal

Trigger paths:
  1. ``/mcp`` slash command (handled in services/commands.py).

Read-only view: list servers from ``tools.mcp_tool._servers`` under
``_lock``, render glyph + name on the left, transport/tool count/state/
error count on the right. Per-server connect/disconnect deferred — see
spec WIRE-MCP-SLASH-CONNECT.

Esc dismisses.
"""
from __future__ import annotations

import logging

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

_log = logging.getLogger(__name__)


_GLYPH_CONNECTED = "●"  # il-glyph-exempt: status indicator literal
_GLYPH_DISCONNECTED = "○"  # il-glyph-exempt: status indicator literal
_GLYPH_ERROR = "!"


class MCPPickerOverlay(ModalOverlayMixin, Widget):
    """Two-pane MCP server picker overlay (read-only).

    Mount via ``app._open_mcp_picker()``. Mirrors SkillPickerOverlay shape;
    list servers from ``tools.mcp_tool._servers`` snapshotted under
    ``_lock``. Each row shows a status glyph + server name.
    """

    DEFAULT_CSS = """
    MCPPickerOverlay {
        layer: overlay;
        dock: bottom;
        height: 20;
        width: 1fr;
        background: $surface;
        border: tall $primary 20%;
        border-title-align: left;
        border-title-color: $accent;
    }
    MCPPickerOverlay > Horizontal {
        height: 1fr;
    }
    MCPPickerOverlay #picker-left {
        width: 1fr;
        min-width: 24;
        border-right: solid $pane-border;
    }
    MCPPickerOverlay #picker-filter {
        dock: top;
        width: 1fr;
    }
    MCPPickerOverlay #picker-list {
        height: 1fr;
        overflow-y: auto;
    }
    MCPPickerOverlay #picker-right {
        width: 2fr;
        padding: 0 1;
        overflow-y: auto;
    }
    MCPPickerOverlay #picker-footer {
        dock: bottom;
        height: 1;
        background: $surface-darken-1;
        color: $text-muted;
        padding: 0 1;
    }
    MCPPickerOverlay .detail-section-header {
        color: $accent;
        text-style: bold;
    }
    """

    BINDINGS = [
        Binding("escape", "dismiss_picker", "close", priority=True, show=False),
    ]

    border_subtitle = "Esc cancel"

    def __init__(self) -> None:
        super().__init__()
        self._filter: str = ""
        # Snapshot fields populated by _refresh_rows under _lock then released.
        self._snapshot: list[tuple[str, object]] = []
        self._errors: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Compose / mount
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Horizontal(
            Vertical(
                Input(
                    value=self._filter,
                    placeholder="Filter servers…",
                    id="picker-filter",
                ),
                OptionList(id="picker-list"),
                id="picker-left",
            ),
            ScrollableContainer(id="picker-right"),
        )
        yield Static("Esc cancel", id="picker-footer")

    def on_mount(self) -> None:
        super().on_mount()  # ModalOverlayMixin: capture caller, push_modal, add --modal
        self.border_title = "🔌 MCP Servers"
        self._refresh_rows()
        self._refresh_detail()
        try:
            self.query_one("#picker-filter", Input).focus()
        except NoMatches:  # il-ex-1-exempt: swallow — picker not fully composed yet
            pass

    def show_overlay(self) -> None:
        """Mark the overlay visible.

        Ephemeral overlay: mount already added it to the DOM, so this is just
        a visibility hook for callers that want to keep parity with permanent
        overlays' API. Adds ``--visible`` for any caller that styles on it.
        """
        self.add_class("--visible")

    # ------------------------------------------------------------------
    # Data refresh — snapshot under lock, render after release
    # ------------------------------------------------------------------

    def _refresh_rows(self) -> None:
        """Snapshot ``_servers`` + ``_server_error_counts`` under lock, then render.

        The lock is released before any widget mutation so a long render path
        (or a re-entrant Textual event) cannot deadlock with the MCP thread.
        """
        # Imported lazily so tests can patch the module attributes.
        try:
            from tools import mcp_tool as _mt
        except ImportError:  # il-ex-1-exempt: best-effort — module absent in minimal test envs
            self._snapshot = []
            self._errors = {}
            self._rebuild_list()
            return

        try:
            with _mt._lock:
                snapshot = list(_mt._servers.items())
                errors = dict(_mt._server_error_counts)
        except Exception:
            # If the lock itself isn't constructed (e.g. import order in tests),
            # fall back to an unsynchronised read. Logged for diagnostics.
            _log.debug("MCPPickerOverlay._refresh_rows: lock acquire failed", exc_info=True)
            snapshot = list(getattr(_mt, "_servers", {}).items())  # il-gal-exempt: tools.mcp_tool module attribute, owned outside hermes_cli/tui/
            errors = dict(getattr(_mt, "_server_error_counts", {}))  # il-gal-exempt: tools.mcp_tool module attribute, owned outside hermes_cli/tui/

        self._snapshot = snapshot
        self._errors = errors
        self._rebuild_list()

    def _glyph_for(self, name: str, server: object) -> str:
        """Return the 1-cell status glyph for ``server``.

        Order of precedence: error > connected > disconnected. ``server`` may
        be a stub without a ``_ready`` attribute — falls back to disconnected.
        """
        if self._errors.get(name, 0) > 0:
            return _GLYPH_ERROR
        ready = getattr(server, "_ready", None)  # il-gal-exempt: MCP server instance attr from tools.mcp_tool, owned outside tui
        try:
            if ready is not None and ready.is_set():
                return _GLYPH_CONNECTED
        except Exception:  # il-ex-1-exempt: swallow safe — stub MCP server in tests lacks is_set; glyph defaults to disconnected which is correct fallback for unknown state
            _log.debug("MCPPickerOverlay._glyph_for: ready.is_set() failed", exc_info=True)
        return _GLYPH_DISCONNECTED

    def _filtered_snapshot(self) -> list[tuple[str, object]]:
        q = self._filter.lower()
        if not q:
            return list(self._snapshot)
        return [(n, s) for (n, s) in self._snapshot if q in n.lower()]

    def _rebuild_list(self) -> None:
        try:
            option_list = self.query_one("#picker-list", OptionList)
        except NoMatches:  # il-ex-1-exempt: swallow — list not yet mounted
            return
        option_list.clear_options()
        filtered = self._filtered_snapshot()
        if not filtered:
            if self._snapshot:
                msg = f"No servers match '{self._filter}'"
            else:
                msg = "No MCP servers configured (see ~/.hermes/config.yaml)"
            option_list.add_option(Option(msg, disabled=True))
            return
        for name, server in sorted(filtered, key=lambda it: it[0]):
            glyph = self._glyph_for(name, server)
            # Status column capped at 2 cells (glyph + space).
            option_list.add_option(Option(f"{glyph} {name}", id=name))

    # ------------------------------------------------------------------
    # Detail pane
    # ------------------------------------------------------------------

    def _selected_name(self) -> str | None:
        try:
            option_list = self.query_one("#picker-list", OptionList)
            if option_list.highlighted is None or option_list.highlighted < 0:
                return None
            opt = option_list.get_option_at_index(option_list.highlighted)
            return opt.id
        except Exception:  # il-ex-1-exempt: swallow safe — empty/invalid highlight index means no selection; return None drives the detail pane to its empty-state placeholder
            return None

    def _render_detail(self, name: str | None) -> None:
        try:
            detail = self.query_one("#picker-right", ScrollableContainer)
        except NoMatches:  # il-ex-1-exempt: swallow — detail not mounted
            return
        detail.remove_children()
        if name is None:
            if not self._snapshot:
                detail.mount(Static(
                    "No MCP servers configured (see ~/.hermes/config.yaml)",
                    classes="detail-empty",
                ))
            else:
                detail.mount(Static("Select a server to see details.", classes="detail-empty"))
            return
        server = dict(self._snapshot).get(name)
        if server is None:
            detail.mount(Static(f"[dim]{name} not in snapshot[/dim]", markup=True))
            return
        transport = getattr(server, "transport", None) or "unknown"
        tool_names = getattr(server, "_registered_tool_names", []) or []  # il-gal-exempt: MCP server instance attr from tools.mcp_tool, owned outside tui
        tool_count = len(tool_names)
        ready = getattr(server, "_ready", None)  # il-gal-exempt: MCP server instance attr from tools.mcp_tool, owned outside tui
        try:
            state = "connected" if (ready is not None and ready.is_set()) else "disconnected"
        except Exception:  # il-ex-1-exempt: swallow safe — stub MCP server in tests lacks is_set; default to disconnected matches glyph_for fallback for consistency
            state = "disconnected"
        err_count = self._errors.get(name, 0)

        widgets = [
            Static(f"[bold]{name}[/bold]", classes="detail-section-header", markup=True),
            Static(f"Transport: {transport}"),
            Static(f"Tools: {tool_count}"),
            Static(f"State: {state}"),
            Static(f"Recent errors: {err_count}"),
        ]
        detail.mount(*widgets)

    def _refresh_detail(self) -> None:
        self._render_detail(self._selected_name())

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "picker-filter":
            self._filter = event.value
            self._rebuild_list()
            self._refresh_detail()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self._refresh_detail()

    def on_key(self, event: events.Key) -> None:
        # No Enter dispatch — picker is read-only. Esc handled by BINDINGS.
        return

    # ------------------------------------------------------------------
    # Dismiss
    # ------------------------------------------------------------------

    def action_dismiss_picker(self) -> None:
        self.dismiss_overlay()

    def dismiss(self) -> None:
        """Public alias matching the convention used by other overlays."""
        self.action_dismiss_picker()
