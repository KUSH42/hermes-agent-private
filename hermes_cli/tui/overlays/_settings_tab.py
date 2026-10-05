"""SettingsTab body — WIRE-13 settings tab inside ConfigOverlay.

Read-only summary of three runtime knobs (config path, codex-runtime mode,
Gemini quota placeholder) plus two action buttons. The body widget is a
plain ``Widget`` per overlay-consolidation contract §2.1 — tab bodies do
NOT subclass overlay chrome (no ModalOverlayMixin, no BINDINGS).

Hosted by ``ConfigOverlay`` at the ``#co-body-settings`` mount point.
Buttons:
  * ``#settings-edit-codex`` — dismisses overlay and dispatches ``/codex-runtime``
    (handled by WIRE-1C-CODEX). Wired in ``ConfigOverlay.on_button_pressed``.
  * ``#settings-refresh``    — re-reads config via ``read_raw_config()`` and
    refreshes the displayed rows.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Button, Static

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)


_GQUOTA_PLACEHOLDER = "unavailable (not wired yet)"


class SettingsTabBody(Widget):
    """Read-only settings rows + two action buttons.

    Composition is static; ``refresh_rows()`` re-runs the data lookups so
    the Refresh button can pick up out-of-band config edits.
    """

    DEFAULT_CSS = """
    SettingsTabBody { height: auto; }
    SettingsTabBody .settings-row { height: auto; margin-bottom: 1; }
    SettingsTabBody .settings-lbl { width: 18; color: $text-muted; }
    SettingsTabBody .settings-val { width: 1fr; }
    SettingsTabBody .settings-btn { min-width: 18; height: 1; margin-right: 1; }
    """

    def compose(self) -> ComposeResult:
        yield Static("  Settings", classes="co-section-header")
        with Vertical():
            with Horizontal(classes="settings-row"):
                yield Static("Config path:", classes="settings-lbl")
                yield Static("", id="settings-config-path", classes="settings-val")
            with Horizontal(classes="settings-row"):
                yield Static("Codex runtime:", classes="settings-lbl")
                yield Static("", id="settings-codex-mode", classes="settings-val")
            with Horizontal(classes="settings-row"):
                yield Static("Gemini quota:", classes="settings-lbl")
                yield Static("", id="settings-gemini-quota", classes="settings-val")
            with Horizontal(classes="settings-row"):
                yield Button("Edit codex-runtime", id="settings-edit-codex", classes="settings-btn")
                yield Button("Refresh", id="settings-refresh", classes="settings-btn")
        yield Static("[dim]Esc close · 1-7 switch tab[/dim]", classes="co-footer")

    def on_mount(self) -> None:
        # ILSUPER-1: forward through Widget.on_mount before refreshing rows.
        parent_on_mount = getattr(super(), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()
        self.refresh_rows()

    def refresh_rows(self) -> None:
        """Re-read config + update the three Static rows. Safe to call repeatedly."""
        # Config path
        try:
            from hermes_cli.config import get_config_path
            path_str = str(get_config_path())
        except Exception:  # il-ex-1-exempt: config helper unavailable in stub apps — fall back to placeholder
            _log.debug("SettingsTabBody.refresh_rows: get_config_path failed", exc_info=True)
            path_str = "(unavailable)"
        self._safe_update("#settings-config-path", path_str)

        # Codex runtime mode
        try:
            from hermes_cli.config import read_raw_config
            raw = read_raw_config() or {}
            mode = (raw.get("codex_runtime") or {}).get("mode", "auto")
        except Exception:  # il-ex-1-exempt: config read failure should not crash overlay open
            _log.debug("SettingsTabBody.refresh_rows: read_raw_config failed", exc_info=True)
            mode = "auto"
        self._safe_update("#settings-codex-mode", str(mode))

        # Gemini quota — placeholder until a real helper lands (see WIRE-13b GQuotaOverlay).
        self._safe_update("#settings-gemini-quota", _GQUOTA_PLACEHOLDER)

    def _safe_update(self, selector: str, value: str) -> None:
        try:
            self.query_one(selector, Static).update(value)
        except NoMatches:  # il-ex-1-exempt: row not yet mounted during initial compose race
            _log.debug("SettingsTabBody._safe_update: %s missing", selector)
