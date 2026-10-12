"""PluginsOverlay — read-only listing of discovered plugins (WIRE-14).

Wraps :func:`hermes_cli.plugins.PluginManager.list_plugins` for the TUI.
No mutation: ``PluginManager`` has no public ``enable_plugin`` /
``disable_plugin`` mutator at HEAD; the footer says ``(NOT YET)``. Toggle
work is deferred until an upstream mutator lands (see spec
``spec_tui_wire_settings_plugins_effects.md`` "Out-of-scope").

Permanent widget; lifecycle parallels GQuotaOverlay.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui._composer_shared import _DraftStashMixin

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)


# Status glyphs — these are user-facing literals; each occurrence is exempted
# from IL-Glyph-1 inline. Centralising them in constants would require a
# DSR-registry edit out of scope for WIRE-14.
_GLYPH_ENABLED = "●"   # il-glyph-exempt: plugin status indicator (enabled)
_GLYPH_DISABLED = "○"  # il-glyph-exempt: plugin status indicator (disabled)
_GLYPH_ERROR = "✗"     # il-glyph-exempt: plugin status indicator (failed to load)


def _plugin_glyph(plugin: dict) -> str:
    """Map plugin info dict → status glyph."""
    if plugin.get("error"):
        return _GLYPH_ERROR
    if plugin.get("enabled"):
        return _GLYPH_ENABLED
    return _GLYPH_DISABLED


def _format_plugin_row(plugin: dict) -> str:
    """Render one OptionList row from a ``list_plugins()`` dict.

    ``tools`` is already an int count in the live `list_plugins()` contract;
    the ``len(...)`` fallback handles older fixtures that pass a list.
    """
    name = str(plugin.get("name") or "?")
    version = str(plugin.get("version") or "?")
    kind = str(plugin.get("kind") or "?")
    tools = plugin.get("tools", 0)
    tool_count = len(tools) if isinstance(tools, (list, tuple)) else int(tools or 0)
    glyph = _plugin_glyph(plugin)
    return f"{glyph} {name:24} v{version:10} {kind:8} tools={tool_count}"


class PluginsOverlay(_DraftStashMixin, ModalOverlayMixin, Widget):
    """Read-only plugins listing. Open with /plugins."""

    _push_modal_on_mount: bool = False  # permanent widget lifecycle

    DEFAULT_CSS = """
    PluginsOverlay {
        display: none;
        layer: overlay;
        dock: top;
        height: auto;
        max-height: 60%;
        width: 1fr;
        max-width: 80;
        margin: 1 2;
        padding: 0 1;
        background: $surface;
        border: tall $primary 15%;
        border-title-align: left;
        border-title-color: $accent;
    }
    PluginsOverlay.--visible { display: block; }
    PluginsOverlay #plugins-list { height: auto; max-height: 20; }
    PluginsOverlay #plugins-footer { height: 1; padding: 0 1; color: $text-muted; }
    PluginsOverlay #plugins-empty { color: $text-muted; padding: 1 2; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
    ]

    def compose(self) -> ComposeResult:
        yield Static("", id="plugins-header")
        yield Vertical(id="plugins-body")
        yield Static(
            "[dim]Esc=close · Enter=toggle (NOT YET)[/dim]",
            id="plugins-footer",
        )

    def on_mount(self) -> None:
        # Permanent widget — same skip as GQuotaOverlay/ConfigOverlay.
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()

    def on_unmount(self) -> None:
        super().on_unmount()

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def show_overlay(self) -> None:
        """Open overlay and populate from ``PluginManager.list_plugins()``."""
        plugins = self._fetch_plugins()
        self._render_body(plugins)
        self.border_title = "Plugins"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("PluginsOverlay.show_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by show_overlay (permanent widget override)
        try:
            self.focus()
        except Exception:
            _log.debug("PluginsOverlay.show_overlay: focus failed", exc_info=True)

    def action_dismiss(self) -> None:
        self.dismiss_overlay()

    def dismiss_overlay(self) -> None:
        target = self._restore_focus_to()
        self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: pop_modal absent in tests/stub apps — graceful degrade
                _log.debug("PluginsOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("PluginsOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    # ── Data + render ─────────────────────────────────────────────────────

    def _fetch_plugins(self) -> list[dict]:
        """Pull plugin info dicts; return [] on any failure (stub apps)."""
        try:
            from hermes_cli.plugins import PluginManager
            mgr = PluginManager()
            return list(mgr.list_plugins())
        except Exception:  # il-ex-1-exempt: plugin discovery raises in tests/stubs without a config dir — empty list is the right fallback
            _log.debug("PluginsOverlay._fetch_plugins: list_plugins failed", exc_info=True)
            return []

    def _render_body(self, plugins: list[dict]) -> None:
        """Replace body with header + (OptionList | empty Static)."""
        try:
            body = self.query_one("#plugins-body", Vertical)
        except NoMatches:  # il-ex-1-exempt: body not composed yet during pre-mount race
            return
        body.remove_children()
        try:
            self.query_one("#plugins-header", Static).update(
                f"[bold]Plugins ({len(plugins)} loaded)[/bold]"
            )
        except NoMatches:  # il-ex-1-exempt: header missing during pre-mount race
            pass
        if not plugins:
            body.mount(Static("No plugins discovered.", id="plugins-empty"))
            return
        ol = OptionList(id="plugins-list")
        body.mount(ol)
        for p in plugins:
            ol.add_option(Option(_format_plugin_row(p)))
