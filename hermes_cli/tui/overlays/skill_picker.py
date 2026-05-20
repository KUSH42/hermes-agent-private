"""SkillPickerOverlay — two-pane modal for $skill invocation.  # il-glyph-exempt: pre-DSR literal

Trigger paths:
  1. Typing ``$`` at column 0 in InputMode.NORMAL → overlay opens with filter
     initialised to whatever fragment followed the ``$``.

Enter dispatches the selected skill and closes.
Tab inserts ``$name `` into the input buffer and closes (no dispatch).
Esc cancels.
"""
from __future__ import annotations

import logging
from typing import Literal

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

_log = logging.getLogger(__name__)

from hermes_cli.tui.completion_overlay import _NO_DESCRIPTION_FALLBACK  # shared em-dash fallback
from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.services.feedback import WARN as _WARN  # WIRE-SKL-3: warn-level for unknown-skill flash

# Source labels shown as group headers in the left pane.
_SOURCE_LABELS: dict[str, str] = {
    "hermes": "Hermes",
    "claude": "Claude Code",
    "plugin": "Plugins",
    "user": "User",
}


class SkillPickerOverlay(ModalOverlayMixin, Widget):
    """Two-pane skill picker overlay.

    Mount via ``app._open_skill_picker(seed_filter, trigger_source)``.
    Valid trigger sources: ``"prefix"`` (user typed ``$`` at column 0) and
    ``"banner"`` (startup banner skill-picker button).
    Prefix-triggered pickers are auto-dismissed when the input no longer
    matches ``_SKILL_RE``.
    """

    DEFAULT_CSS = """
    SkillPickerOverlay {
        layer: overlay;
        dock: bottom;
        height: 20;
        width: 1fr;
        background: $surface;
        border: tall $primary 20%;
        border-title-align: left;
        border-title-color: $accent;
    }
    SkillPickerOverlay > Horizontal {
        height: 1fr;
    }
    SkillPickerOverlay #picker-left {
        width: 1fr;
        min-width: 24;
        border-right: solid $pane-border;
    }
    SkillPickerOverlay #picker-filter {
        dock: top;
        width: 1fr;
    }
    SkillPickerOverlay #picker-list {
        height: 1fr;
        overflow-y: auto;
    }
    SkillPickerOverlay #picker-right {
        width: 2fr;
        padding: 0 1;
        overflow-y: auto;
    }
    SkillPickerOverlay #picker-footer {
        dock: bottom;
        height: 1;
        background: $surface-darken-1;
        color: $text-muted;
        padding: 0 1;
    }
    SkillPickerOverlay .picker-source-header {
        color: $accent;
        text-style: bold;
        padding: 0 1;
    }
    SkillPickerOverlay .picker-disabled {
        color: $text-muted;
    }
    SkillPickerOverlay .detail-section-header {
        color: $accent;
        text-style: bold;
    }
    """

    BINDINGS = [
        # ModalOverlayMixin is not a DOMNode subclass, so its BINDINGS are invisible to
        # Textual's _merge_bindings (which only visits issubclass(base, DOMNode) classes).
        # Escape must be declared here to be visible to the framework.
        Binding("escape", "dismiss_picker", "close", priority=True, show=False),
    ]

    # CMP-13: footer subtitle shows key affordances
    border_subtitle = "Enter run · ? docs · Esc cancel"

    def __init__(
        self,
        seed_filter: str = "",
        trigger_source: Literal["prefix", "banner", "chord", "slash"] = "prefix",  # WIRE-SKL-1 (MED-3): widened to close existing `chord` drift + add `slash`
        focus_name: str | None = None,
    ) -> None:
        super().__init__()
        self._filter: str = seed_filter
        self._trigger: str = trigger_source  # WIRE-SKL-1 (MED-3): "prefix" | "banner" | "chord" | "slash"
        self._focus_name: str | None = focus_name  # WIRE-SKL-3: name to highlight after rebuild
        self._candidates: list = []  # list[SkillCandidate]
        self._draft_before_dispatch: str | None = None  # CMO4-1: externalised stash

    def compose(self) -> ComposeResult:
        yield Horizontal(
            Vertical(
                Input(
                    value=self._filter,
                    placeholder="Filter skills…",
                    id="picker-filter",
                ),
                OptionList(id="picker-list"),
                id="picker-left",
            ),
            ScrollableContainer(id="picker-right"),
        )
        yield Static("", id="picker-footer")

    @staticmethod
    def _build_footer_text(k: str) -> str:
        """C6: build colored key-chip footer string."""
        return (
            f"[bold {k}]Enter[/] run  ·  "
            f"[bold {k}]Tab[/] paste  ·  "
            f"[bold {k}]?[/] view docs  ·  "
            f"[bold {k}]Esc[/] cancel"
        )

    def on_mount(self) -> None:
        super().on_mount()  # ModalOverlayMixin: capture caller, push_modal, add --modal
        self.border_title = "⚡ Skills"
        self._load_candidates()
        self._rebuild_list()
        self._refresh_detail()
        self._focus_named_row()  # WIRE-SKL-3: highlight inspect target if any
        try:
            self.query_one("#picker-filter", Input).focus()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        try:
            k = self.app.get_css_variables().get("primary", "cyan")
        except Exception:
            # get_css_variables() may raise before CSS is fully resolved;
            # unstyled fallback is functionally identical to the user.
            _log.debug("SkillPickerOverlay.on_mount: get_css_variables failed", exc_info=True)
            k = ""
        footer_text = self._build_footer_text(k) if k else (
            # Fallback plain text — must stay in sync with _build_footer_text verbs.
            "Enter run  ·  Tab paste  ·  ? view docs  ·  Esc cancel"
        )
        self.query_one("#picker-footer", Static).update(footer_text)

    def _load_candidates(self) -> None:
        """Pull SkillCandidates from HermesInput._skills if available."""
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            inp = self.app.query_one(_HI)
            self._candidates = list(getattr(inp, "_skills", []))
            if not self._candidates:
                repopulate = getattr(self.app, "_populate_skills", None)
                if callable(repopulate):
                    repopulate()
                    self._candidates = list(getattr(inp, "_skills", []))
        except Exception:
            self._candidates = []
            _log.debug("Could not load skill candidates from HermesInput", exc_info=True)

    def _focus_named_row(self) -> None:
        """WIRE-SKL-3: highlight the row whose Option.id matches ``self._focus_name``.

        If a focus_name was passed (slash ``/skills inspect <name>``), highlight
        that row. Flash a hint if the name is unknown but DO NOT close — leaves
        the overlay open with the seed filter applied so the user can pick from
        fuzzy matches.
        """
        if not self._focus_name:
            return
        try:
            option_list = self.query_one("#picker-list", OptionList)
        except NoMatches:  # il-ex-1-exempt: list not yet mounted; no-op
            return
        for idx in range(option_list.option_count):
            opt = option_list.get_option_at_index(idx)
            if opt.id == self._focus_name:
                option_list.highlighted = idx
                self._refresh_detail()
                return
        # MED-5: overlay may be unmounted by the time the unknown-name flash fires.
        # `app` is a Widget property that raises if no active app; try __dict__
        # override first (test stub path), then fall back to the property.
        app = self.__dict__.get("app")
        if app is None:
            try:
                app = self.app
            except Exception:  # il-ex-1-exempt: expected NoActiveAppError when overlay detached; fallback to absent app
                app = None
        if app is not None:
            app._flash_hint(f"Skill not found: {self._focus_name}", 2.5, level=_WARN)

    def _filtered_candidates(self) -> list:
        q = self._filter.lower()
        if not q:
            return list(self._candidates)
        return [
            c for c in self._candidates
            if q in c.name.lower() or q in c.description.lower()
        ]

    def _rebuild_list(self) -> None:
        try:
            option_list = self.query_one("#picker-list", OptionList)
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        option_list.clear_options()
        filtered = self._filtered_candidates()
        if not filtered:
            q = self._filter or ""
            option_list.add_option(Option(f"No skills match '{q}'", disabled=True))  # CMP-6: capital N
            return
        # Group by source
        seen_sources: set[str] = set()
        for candidate in sorted(filtered, key=lambda c: (c.source, c.name)):
            src = candidate.source
            if src not in seen_sources:
                seen_sources.add(src)
                label = _SOURCE_LABELS.get(src, src.title())
                option_list.add_option(Option(f"── {label} ──", disabled=True))
            disabled_badge = "  [dim](disabled)[/dim]" if not candidate.enabled else ""
            if candidate.description:
                _desc = candidate.description[:40]
                option_list.add_option(
                    Option(
                        f"${candidate.name}{disabled_badge}  [dim]{_desc}[/dim]",
                        id=candidate.name,
                    )
                )
            else:
                # CMP-6: dim italic for undocumented skills in list row
                from rich.text import Text as _RichText
                _undoc = _RichText("(undocumented)", style="dim italic")
                option_list.add_option(
                    Option(
                        f"${candidate.name}{disabled_badge}  " + _undoc.markup,
                        id=candidate.name,
                    )
                )

    def _refresh_detail(self) -> None:
        try:
            detail = self.query_one("#picker-right", ScrollableContainer)
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        detail.remove_children()

        # Guard: if there are no filtered candidates at all, show empty state.
        filtered = self._filtered_candidates()
        if not filtered:
            if self._filter:
                # CMP-6: capital N, action path
                msg = f"[dim]No skills match '{self._filter}' · clear filter to see all[/dim]"
            else:
                msg = "[dim]No skills installed · see /help skills[/dim]"
            detail.mount(Static(msg, classes="detail-empty", markup=True))
            return

        selected = self._selected_candidate()
        if selected is None:
            # F4: if all filtered candidates are disabled, show a specific message
            if all(not c.enabled for c in filtered):
                detail.mount(Static("[dim]All matching skills are disabled.[/dim]", classes="detail-empty", markup=True))
            else:
                detail.mount(Static("Select a skill to see details.", classes="detail-empty"))
            return
        from rich.text import Text as _RichText
        widgets = []
        widgets.append(Static(f"[bold]${selected.name}[/bold]", classes="detail-section-header"))
        if selected.description:
            widgets.append(Static(selected.description, markup=True))
        else:
            # CMP-6: use dim italic for undocumented skills in detail panel
            _undoc = _RichText("(undocumented)", style="dim italic")
            widgets.append(Static(_undoc))
        if selected.trigger_phrases:
            widgets.append(Static("", classes="detail-spacer"))
            widgets.append(Static("TRIGGER when:", classes="detail-section-header"))
            for phrase in selected.trigger_phrases[:8]:
                widgets.append(Static(f"  • {phrase}"))
        if selected.do_not_trigger:
            widgets.append(Static("", classes="detail-spacer"))
            widgets.append(Static("DO NOT TRIGGER when:", classes="detail-section-header"))
            for phrase in selected.do_not_trigger[:6]:
                widgets.append(Static(f"  • {phrase}"))
        if not selected.enabled:
            widgets.append(Static("", classes="detail-spacer"))
            widgets.append(Static("[dim][d] Skill is disabled[/dim]"))
        if widgets:
            detail.mount(*widgets)

    def _selected_candidate(self):
        """Return the highlighted SkillCandidate, or None."""
        try:
            option_list = self.query_one("#picker-list", OptionList)
            if option_list.highlighted is None or option_list.highlighted < 0:
                return None
            highlighted_id = option_list.get_option_at_index(option_list.highlighted).id
            if not highlighted_id:
                return None
            for c in self._candidates:
                if c.name == highlighted_id:
                    return c
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            pass  # option list not yet rendered or highlighted index invalid; treat as no selection
        return None

    def set_filter(self, seed: str) -> None:
        """Update the filter and rebuild the list (called by _open_skill_picker for idempotency)."""
        self._filter = seed
        try:
            self.query_one("#picker-filter", Input).value = seed
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        self._rebuild_list()
        self._refresh_detail()

    # --- Event handlers ---

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "picker-filter":
            self._filter = event.value
            self._rebuild_list()
            self._refresh_detail()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self._refresh_detail()

    def on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            focused = self.app.focused
            if getattr(focused, "id", None) == "picker-filter":
                return  # let Input.Submitted handler take it (do not event.stop())
            event.stop()
            self._dispatch_selected()
        elif event.key == "tab":
            event.stop()
            self._insert_selected_fragment()
        elif event.key == "question_mark":
            event.stop()
            self._open_skill_md()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "picker-filter":
            self._dispatch_selected()

    def _stash_draft_before_dispatch(self, inp) -> None:
        """CMO4-1: externalise draft stash before overwriting composer value."""
        text = getattr(inp, "text", "")
        self._draft_before_dispatch = text if text else None

    def _restore_draft_after_dispatch(self, inp) -> None:
        """CMO4-1: restore draft after submit; clears _draft_before_dispatch."""
        if self._draft_before_dispatch:
            inp.load_text(self._draft_before_dispatch)
        self._draft_before_dispatch = None

    def _dispatch_selected(self) -> None:
        """Enter: submit $name and close.

        CMO5-4: write inp.value FIRST, then action_submit() (which internally
        calls _resolve_assist(NONE), transitioning out of PICKER state before
        the dismiss fires). The explicit dismiss_overlay() is removed — the
        PICKER teardown path in _resolve_assist handles it.
        """
        candidate = self._selected_candidate()
        if candidate is None:
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            inp = self.app.query_one(_HI)
            if inp.disabled:
                self.app._flash_hint("composer locked — skill not run")
                return
            # M-OV-4: restore draft in finally so it always runs, even if action_submit raises.
            try:
                self._stash_draft_before_dispatch(inp)  # CMO4-1: externalised stash
                inp.focus()
                inp.value = f"${candidate.name}"
                inp.action_submit()  # clears PICKER via _resolve_assist(NONE) internally
            finally:
                self._restore_draft_after_dispatch(inp)  # CMO4-1: restore draft post-submit
        except Exception:
            _log.debug("SkillPickerOverlay._dispatch_selected failed", exc_info=True)

    def _insert_selected_fragment(self) -> None:
        """Tab: replace $fragment in input with $name (trailing space), no dispatch."""
        candidate = self._selected_candidate()
        if candidate is None:
            return
        self.dismiss_overlay()  # CMO3-16: use single teardown verb
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            inp = self.app.query_one(_HI)
            inp.focus()
            value = inp.value
            # Replace everything from the leading $ to the first space/end
            if value.startswith("$"):
                # Find where the $fragment ends
                space_idx = value.find(" ")
                if space_idx == -1:
                    prefix = ""
                    suffix = ""
                else:
                    prefix = ""
                    suffix = value[space_idx:]
                new_value = f"${candidate.name} {suffix}".rstrip(" ") + " "
            else:
                new_value = f"${candidate.name} "
            # CMO5-9: guard the programmatic write with _history_loading so
            # on_text_area_changed's stash-invalidation block doesn't fire.
            prev_loading = getattr(inp, "_history_loading", False)
            inp._history_loading = True
            try:
                inp.value = new_value
            finally:
                inp._history_loading = prev_loading
            inp.cursor_position = len(inp.value)
        except Exception:
            _log.debug("SkillPickerOverlay._insert_selected_fragment failed", exc_info=True)

    def _open_skill_md(self) -> None:
        """?: open the skill's SKILL.md in the workspace viewer or flash path."""
        candidate = self._selected_candidate()
        if candidate is None:
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from agent.skill_commands import get_skill_commands
            cmds = get_skill_commands()
            info = cmds.get(f"/{candidate.name}", {})
            path = info.get("skill_md_path", "")
            if path:
                self.app._flash_hint(f"SKILL.md: {path}", 4.0)
        except Exception:
            _log.debug("SkillPickerOverlay._open_skill_md failed", exc_info=True)

    def action_dismiss_picker(self) -> None:
        """Esc: dismiss without dispatch; input retains whatever fragment it had."""
        self.dismiss_overlay()  # WID2-9: delegate to mixin entry point

    def dismiss(self) -> None:
        """M-OV2-7: public alias matching the convention used by other overlays."""
        self.action_dismiss_picker()
