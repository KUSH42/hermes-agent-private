"""InputLegendBar — single-row legend strip above HermesInput.

Shows mode-specific affordance hints (bash, rev-search, completion, ghost text).
Controlled by show_legend(mode) / hide_legend() — safe to call from anywhere;
the widget may not be mounted in compact density mode.
"""
from __future__ import annotations

import logging
from typing import ClassVar

from rich.text import Text
from textual.widgets import Static

_log = logging.getLogger(__name__)

# Each entry: (key, desc) — key=None means plain dim label, key=str means bold+colored key.
_Entry = tuple[str | None, str | None]
_SEP = " [dim]·[/dim] "


class InputLegendBar(Static):
    """Single-row legend above HermesInput showing active input mode affordances."""

    DEFAULT_CSS = """
    InputLegendBar {
        display: none;
        height: 1;
        padding: 0 2;
        color: $text-muted 70%;
        background: $surface;
    }
    InputLegendBar.--visible { display: block; }
    """

    # (key | None, desc | None): key=None → dim label; key=str → bold-colored key + dim desc
    LEGEND_ENTRIES: ClassVar[dict[str, list[_Entry]]] = {
        "bash":       [(None, "shell mode"), ("Tab", "path"), ("Enter", "run"), ("⌃C", "clear")],
        "rev_search": [(None, "rev-search"), ("↑↓", "cycle"), ("Esc", "accept"), ("⌃G", "abort")],
        "completion": [(None, "@file"), ("Tab", "accept"), ("Enter", "accept"), ("Esc", "cancel"), ("Ctrl+U", "clear line"), ("Ctrl+K", "cut to end")],  # CMP-3/CMP-15
        "ghost":      [(None, "suggestion"), ("Tab", "accept"), ("→", "accept")],  # il-glyph-exempt: pre-DSR literal
        "locked":     [("⌃C", "interrupt")],
        "picker":     [("Enter", "run"), ("Tab", "paste"), ("?", "docs"), ("Esc", "cancel")],
    }

    def _key_color(self) -> str:
        try:
            v = self.app.get_css_variables() or {}
            return v.get("accent-interactive", v.get("primary", "#5f87d7"))  # il-hex-1-exempt: CSS var fallback default
        except Exception:
            _log.warning("input_legend_bar._key_color: CSS var lookup failed; using fallback", exc_info=True)
            return "#5f87d7"  # il-hex-1-exempt: CSS var fallback default

    def _cmd_token_color(self) -> str:
        try:
            v = self.app.get_css_variables() or {}
            return v.get("slash-cmd-color", v.get("accent-interactive", v.get("primary", "#5f87d7")))  # il-hex-1-exempt: CSS var fallback default
        except Exception:
            _log.warning("input_legend_bar._cmd_token_color: CSS var lookup failed; using fallback", exc_info=True)
            return "#5f87d7"  # il-hex-1-exempt: CSS var fallback default

    def _build_normal_mode_markup(self) -> str:
        k = self._key_color()
        cmd_color = self._cmd_token_color()
        return (
            f"[bold {k}]F1[/] [dim]help[/dim]"
            + _SEP
            + f"[bold {k}]^F[/] [dim]search[/dim]"
            + _SEP
            + f"[{cmd_color}]/[/] [dim]cmd[/dim]"
            + _SEP
            + f"[bold {k}]^J[/] [dim]session[/dim]"
            + _SEP
            + f"[bold {k}]Ctrl+U[/] [dim]clear line[/dim]"  # CMP-15
            + _SEP
            + f"[bold {k}]Ctrl+K[/] [dim]cut to end[/dim]"  # CMP-15
        )

    def _build_markup(self, entries: list[_Entry]) -> str:
        k = self._key_color()
        parts: list[str] = []
        for key, desc in entries:
            if key is None:
                # plain dim label
                parts.append(f"[dim]{desc}[/dim]" if desc else "")
            elif desc is not None:
                parts.append(f"[bold {k}]{key}[/] [dim]{desc}[/dim]")
            else:
                parts.append(f"[bold {k}]{key}[/]")
        return _SEP.join(p for p in parts if p)

    def _active_mode(self) -> str | None:
        """Return the active mode CSS class suffix, or None if legend is hidden."""
        for cls in self.classes:
            if cls.startswith("--legend-") and cls != "--legend-":
                return cls[len("--legend-"):].replace("-", "_")
        return None

    def _rebuild_legend_bar(self) -> None:
        """CMP-12: re-render the current legend using fresh theme colors.

        Called after a theme change so key colors refresh without a mode toggle.
        """
        if not self.has_class("--visible"):
            return
        mode = self._active_mode()
        if mode is None:
            return
        self.show_legend(mode)

    def on_app_theme_changed(self, _event: object) -> None:  # CMP-12: Textual 8.x theme event
        """Rebuild legend on theme change so key colors stay in sync."""
        self._rebuild_legend_bar()

    def show_legend(self, mode: str) -> None:
        """Show the legend for the given mode key."""
        if mode == "normal":
            markup = self._build_normal_mode_markup()
        else:
            entries = self.LEGEND_ENTRIES.get(mode)
            markup = self._build_markup(entries) if entries is not None else ""
        try:
            self.update(Text.from_markup(markup))
        except Exception:
            _log.warning("input_legend_bar.show_legend: markup parse failed for %r; using raw string", markup, exc_info=True)
            self.update(markup)
        for key in self.LEGEND_ENTRIES.keys():
            self.remove_class(f"--legend-{key.replace('_', '-')}")
        self.add_class(f"--legend-{mode.replace('_', '-')}")
        self.add_class("--visible")

    def hide_legend(self) -> None:
        """Hide the legend strip."""
        self.remove_class("--visible")
