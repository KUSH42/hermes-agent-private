"""ToolsetsOverlay — read-only listing of available toolsets (WIRE-14).

Sources (HEAD `5aad12a30`):
  * ``toolsets.get_toolset_names()`` — canonical name set
  * ``toolsets.get_toolset_info(name)`` — per-toolset metadata (tool count)
  * ``hermes_cli.tools_config.CONFIGURABLE_TOOLSETS`` — labels for built-ins
  * ``hermes_cli.tools_config._DEFAULT_OFF_TOOLSETS`` — initial-off set
  * ``hermes_cli.tools_config._get_effective_configurable_toolsets()`` —
    plugin-extended list; plugin entries are tagged ``[plugin]``.

Toggle/edit lives in the `hermes tools` CLI; the overlay is read-only.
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


_GLYPH_ENABLED = "●"   # il-glyph-exempt: toolset status indicator (enabled by default)
_GLYPH_DISABLED = "○"  # il-glyph-exempt: toolset status indicator (default-off)


def _toolset_glyph(name: str, default_off: set[str]) -> str:
    return _GLYPH_DISABLED if name in default_off else _GLYPH_ENABLED


def _format_toolset_row(
    name: str,
    tool_count: int,
    label: str,
    glyph: str,
    is_plugin: bool,
) -> str:
    """Render one OptionList row.

    ``label`` is the human display from ``CONFIGURABLE_TOOLSETS`` (with emoji
    + description) when available; falls back to bare name. Plugin-sourced
    rows get a `[plugin]` suffix per spec.
    """
    suffix = "  [plugin]" if is_plugin else ""
    return f"{glyph} {name:20} {tool_count:>3} tools  {label}{suffix}"


class ToolsetsOverlay(_DraftStashMixin, ModalOverlayMixin, Widget):
    """Read-only toolsets listing. Open with /toolsets."""

    _push_modal_on_mount: bool = False  # permanent widget lifecycle

    DEFAULT_CSS = """
    ToolsetsOverlay {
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
    ToolsetsOverlay.--visible { display: block; }
    ToolsetsOverlay #toolsets-list { height: auto; max-height: 20; }
    ToolsetsOverlay #toolsets-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
    ]

    def compose(self) -> ComposeResult:
        yield Static("", id="toolsets-header")
        yield Vertical(id="toolsets-body")
        yield Static("[dim]Esc=close[/dim]", id="toolsets-footer")

    def on_mount(self) -> None:
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()

    def on_unmount(self) -> None:
        super().on_unmount()

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def show_overlay(self) -> None:
        self._render_body(self._gather_toolsets())
        self.border_title = "Toolsets"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("ToolsetsOverlay.show_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by show_overlay (permanent widget override)
        try:
            self.focus()
        except Exception:
            _log.debug("ToolsetsOverlay.show_overlay: focus failed", exc_info=True)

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
                _log.debug("ToolsetsOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("ToolsetsOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    # ── Data ──────────────────────────────────────────────────────────────

    def _gather_toolsets(self) -> list[tuple[str, int, str, str, bool]]:
        """Return list of (name, tool_count, label, glyph, is_plugin) tuples.

        Resilient to stub apps where helpers don't import: empty list fallback.
        """
        rows: list[tuple[str, int, str, str, bool]] = []
        try:
            import toolsets as _ts_mod
            from hermes_cli.tools_config import (
                CONFIGURABLE_TOOLSETS,
                _DEFAULT_OFF_TOOLSETS,
                _get_effective_configurable_toolsets,
            )
        except Exception:  # il-ex-1-exempt: toolset helpers absent in stub apps — return empty so overlay renders gracefully
            _log.debug("ToolsetsOverlay._gather_toolsets: helper imports failed", exc_info=True)
            return rows

        # Plugin-sourced rows: anything in _get_effective_configurable_toolsets()
        # that is NOT in CONFIGURABLE_TOOLSETS.
        try:
            effective = list(_get_effective_configurable_toolsets() or [])
        except Exception:  # il-ex-1-exempt: plugin discovery may fail without HERMES_HOME — fall back to built-ins only
            _log.debug("ToolsetsOverlay: effective toolset lookup failed", exc_info=True)
            effective = list(CONFIGURABLE_TOOLSETS)
        builtin_keys = {ts[0] for ts in CONFIGURABLE_TOOLSETS}
        label_by_key: dict[str, str] = {}
        plugin_keys: set[str] = set()
        for entry in effective:
            if not entry:
                continue
            key = entry[0]
            label = entry[1] if len(entry) > 1 else key
            label_by_key[key] = str(label)
            if key not in builtin_keys:
                plugin_keys.add(key)

        try:
            names = list(_ts_mod.get_toolset_names() or [])
        except Exception:  # il-ex-1-exempt: get_toolset_names may raise in tests where plugins are mid-load
            _log.debug("ToolsetsOverlay: get_toolset_names failed", exc_info=True)
            names = sorted(label_by_key.keys())

        default_off = set(_DEFAULT_OFF_TOOLSETS)
        for name in names:
            try:
                info = _ts_mod.get_toolset_info(name) or {}
                count = int(info.get("tool_count", 0) or 0)
            except Exception:  # il-ex-1-exempt: per-toolset info lookup is best-effort and must not break the overlay render path so we surface zero count
                count = 0
            label = label_by_key.get(name, "")
            glyph = _toolset_glyph(name, default_off)
            rows.append((name, count, label, glyph, name in plugin_keys))
        return rows

    def _render_body(self, rows: list[tuple[str, int, str, str, bool]]) -> None:
        try:
            body = self.query_one("#toolsets-body", Vertical)
        except NoMatches:  # il-ex-1-exempt: body not composed yet during pre-mount race
            return
        body.remove_children()
        try:
            self.query_one("#toolsets-header", Static).update(
                f"[bold]Toolsets ({len(rows)})[/bold]"
            )
        except NoMatches:  # il-ex-1-exempt: header missing during pre-mount race
            pass
        if not rows:
            body.mount(Static("No toolsets registered.", id="toolsets-empty"))
            return
        ol = OptionList(id="toolsets-list")
        body.mount(ol)
        for name, count, label, glyph, is_plugin in rows:
            ol.add_option(Option(_format_toolset_row(name, count, label, glyph, is_plugin)))
