"""EffectsOverlay — picker over the TerminalTextEffects catalogue (WIRE-15).

Source: ``hermes_cli.tui.tte_runner.EFFECT_MAP`` — entries are
``{name: (module_path, ClassName)}``. Selecting a row dismisses the
overlay and calls :func:`run_effect(name, "Hermes")` for a fixed preview.

Per spec MED-3 we do NOT pass ``skin=``; ``app.skin`` is not a real attribute
on ``HermesApp``. ``run_effect`` falls back to its baked-in gradient stops.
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
from hermes_cli.tui.services.feedback import WARN as _WARN

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)


_PREVIEW_TEXT = "Hermes"  # fixed; per-effect user text comes via /effects <name> <text>


def _format_effect_row(name: str, class_name: str) -> str:
    """Render one OptionList row from ``EFFECT_MAP`` entry.

    Width 18 mirrors the spec; ClassName follows after two spaces.
    """
    return f"{name:18}  {class_name}"


class EffectsOverlay(_DraftStashMixin, ModalOverlayMixin, Widget):
    """Effects picker. Open with /effects (no arg) or /easteregg."""

    _push_modal_on_mount: bool = False  # permanent widget lifecycle

    DEFAULT_CSS = """
    EffectsOverlay {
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
    EffectsOverlay.--visible { display: block; }
    EffectsOverlay #effects-list { height: auto; max-height: 24; }
    EffectsOverlay #effects-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
    ]

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        # Parallel list to OptionList rows so OptionList.Selected → effect name.
        self._effect_names: list[str] = []

    def compose(self) -> ComposeResult:
        yield Static("", id="effects-header")
        yield Vertical(id="effects-body")
        yield Static(
            "[dim]Esc=close · Enter=preview (3s in OutputPanel)[/dim]",
            id="effects-footer",
        )

    def on_mount(self) -> None:
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()

    def on_unmount(self) -> None:
        super().on_unmount()

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def show_overlay(self) -> None:
        rows = self._gather_effects()
        self._render_body(rows)
        self.border_title = "Effects"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("EffectsOverlay.show_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by show_overlay (permanent widget override)
        try:
            self.focus()
        except Exception:
            _log.debug("EffectsOverlay.show_overlay: focus failed", exc_info=True)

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
                _log.debug("EffectsOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("EffectsOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    # ── Data ──────────────────────────────────────────────────────────────

    def _gather_effects(self) -> list[tuple[str, str]]:
        """Return ``[(name, ClassName), ...]`` sorted by name."""
        try:
            from hermes_cli.tui.tte_runner import EFFECT_MAP
        except Exception:  # il-ex-1-exempt: tte_runner import fails without optional dep; empty list keeps overlay alive
            _log.debug("EffectsOverlay._gather_effects: EFFECT_MAP import failed", exc_info=True)
            return []
        rows: list[tuple[str, str]] = []
        for name in sorted(EFFECT_MAP.keys()):
            spec = EFFECT_MAP[name]
            class_name = spec[1] if len(spec) > 1 else "?"
            rows.append((name, str(class_name)))
        return rows

    def _render_body(self, rows: list[tuple[str, str]]) -> None:
        self._effect_names = [name for name, _ in rows]
        try:
            body = self.query_one("#effects-body", Vertical)
        except NoMatches:  # il-ex-1-exempt: body not composed yet during pre-mount race
            return
        body.remove_children()
        try:
            self.query_one("#effects-header", Static).update(
                f"[bold]Effects ({len(rows)})[/bold]"
            )
        except NoMatches:  # il-ex-1-exempt: header missing during pre-mount race
            pass
        if not rows:
            body.mount(Static("No effects available.", id="effects-empty"))
            return
        ol = OptionList(id="effects-list")
        body.mount(ol)
        for name, class_name in rows:
            ol.add_option(Option(_format_effect_row(name, class_name)))

    # ── Selection ─────────────────────────────────────────────────────────

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        """Activate row → dismiss + run_effect preview."""
        event.stop()
        idx = event.option_index
        if idx is None or idx < 0 or idx >= len(self._effect_names):
            return
        name = self._effect_names[idx]
        self.dismiss_overlay()
        self._run_preview(name)

    def _run_preview(self, name: str) -> None:
        """Call run_effect; flash WARN if the optional dep is missing."""
        try:
            from hermes_cli.tui.tte_runner import run_effect
        except Exception:  # il-ex-1-exempt: tte_runner unavailable — flash WARN and bail
            _log.debug("EffectsOverlay._run_preview: tte_runner import failed", exc_info=True)
            self.app._flash_hint("Effects require terminaltexteffects; install hermes-agent[fun]", 3.0, level=_WARN)
            return
        ok = False
        try:
            ok = bool(run_effect(name, _PREVIEW_TEXT))
        except Exception:  # il-ex-1-exempt: TTE runtime errors should surface as flash not crash the TUI
            _log.warning("EffectsOverlay._run_preview: run_effect raised", exc_info=True)
            ok = False
        if not ok:
            self.app._flash_hint(
                f"Effect {name!r} unavailable (terminaltexteffects not installed?)",
                3.0,
                level=_WARN,
            )
