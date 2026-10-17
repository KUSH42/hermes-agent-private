"""HermesInput — multiline input bar with history, autocomplete, and ghost text.

Extends Textual's TextArea for multiline (1–3 row) support.  Layers
Hermes-specific features on top via mixins:

- _HistoryMixin: persistent history + Fish-style ghost text
- _PathCompletionMixin: path resolver, overlay visibility, batch results
- _AutocompleteMixin: dispatch logic, accept/dismiss actions
"""
from __future__ import annotations

import logging
import os
import shutil as _shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from textual.timer import Timer

from hermes_cli.file_drop import detect_file_drop_text, parse_dragged_file_paste, resolve_dropped_paths

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text as RichText
from textual import events
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.message import Message
from textual.reactive import reactive
from textual.strip import Strip
from textual.widgets import Label, TextArea

from hermes_cli.tui.constants import ICON_COPY
from hermes_cli.tui.io_boundary import safe_run

from ._assist import AssistKind, SKILL_PICKER_TRIGGER_PREFIX
from ._autocomplete import _AutocompleteMixin
from ._constants import _sanitize_input_text
from ._history import _HistoryMixin
from ._mode import InputMode
from ._path_completion import _PathCompletionMixin

_log = logging.getLogger(__name__)

# KO-1: these editing keys have no KeyDispatchService branch.
_ARRIVAL_ORDER_KEYS = frozenset({
    "backspace", "delete", "left", "right", "home", "end", "ctrl+left", "ctrl+right",
    "ctrl+w", "ctrl+backspace", "alt+backspace", "alt+delete",
})


def _primary_selection_cmd() -> "list[str] | None":
    """Return the right command to read the primary selection, or None."""
    if os.environ.get("WAYLAND_DISPLAY"):
        if _shutil.which("wl-paste"):
            return ["wl-paste", "--primary"]
        # WSLg may bridge via xclip — fall through
    if _shutil.which("xclip"):
        return ["xclip", "-selection", "primary", "-o"]
    if _shutil.which("xsel"):
        return ["xsel", "--primary", "--output"]
    return None


_CHEVRON_GLYPHS: dict[InputMode, str] = {
    InputMode.NORMAL:     "❯ ",  # il-glyph-exempt: pre-DSR literal
    InputMode.BASH:       "$ ",
    InputMode.REV_SEARCH: "⟲ ",
    InputMode.COMPLETION: "⊞ ",
    InputMode.LOCKED:     "⊘ ",
}
_CHEVRON_VAR: dict[InputMode, str] = {
    InputMode.NORMAL:     "accent",
    InputMode.BASH:       "chevron-shell",
    InputMode.REV_SEARCH: "chevron-rev-search",
    InputMode.COMPLETION: "chevron-completion",
    InputMode.LOCKED:     "chevron-locked",
}
_LEGEND_KEY: dict[InputMode, str | None] = {
    InputMode.NORMAL:     None,
    InputMode.BASH:       "bash",
    InputMode.REV_SEARCH: "rev_search",
    InputMode.COMPLETION: "completion",
    InputMode.LOCKED:     "locked",
}

if TYPE_CHECKING:
    pass


class HermesInput(_HistoryMixin, _AutocompleteMixin, _PathCompletionMixin, TextArea):
    """Multiline input bar (1–3 rows) with history, autocomplete, and ghost text.

    Extends TextArea for multiline support.  Shift+Enter inserts a newline;
    Enter submits.  Emits :class:`HermesInput.Submitted` on non-empty submit.
    """

    suggestion: reactive[str] = reactive("")  # L-CMP-19: reactive watcher to clear cache
    suggestion_prefix: reactive[str] = reactive("")  # RSG-1: prefix half of bidir ghost
    DEFAULT_CSS = """
    HermesInput {
        height: auto;
        max-height: 3;
        background: transparent;
        border: none;
        padding: 0;
        width: 1fr;
    }
    """

    BINDINGS = [
        Binding("ctrl+shift+a", "select_all",      "Select all",  show=False),
        Binding("ctrl+shift+z", "redo",             "Redo",        show=False),
        Binding("ctrl+r",       "rev_search",       "History",     show=False),
        Binding("ctrl+g",       "abort_rev_search", "",            show=False, priority=True),
        Binding("ctrl+u",       "kill_line_start",  "",            show=False, priority=True),
        Binding("ctrl+k",       "kill_line_end",    "",            show=False, priority=True),
        Binding("alt+up",       "jump_turn_prev_from_composer", "", show=False, priority=True),
        Binding("alt+down",     "jump_turn_next_from_composer", "", show=False, priority=True),
        Binding("ctrl+enter",   "submit_now",       "",            show=False, priority=True),
        Binding("ctrl+s",       "submit_now",       "",            show=False, priority=True),
    ]

    can_focus = True  # WID2-7: class attr; on_focus redirect below handles modal gating

    def on_focus(self, event: events.Focus) -> None:
        try:
            app = self.app
            if not app.has_focus_capturing_modal():
                return
            self.blur()
            top = app.top_modal()
            if top is not None:
                try:
                    top.focus()
                except Exception:
                    _log.debug("on_focus: modal focus redirect failed", exc_info=True)
            event.stop()  # WID2-20: stop propagation after redirect
        except AttributeError:
            _log.debug("on_focus pre-mount; app not yet bound", exc_info=True)

    # --- Messages ---
    class Submitted(Message):
        """Emitted when the user submits input."""

        def __init__(self, value: str, interrupt: bool = False) -> None:
            super().__init__()
            self.value = value
            self.interrupt = interrupt

    class FilesDropped(Message):
        """Emitted when terminal drag-and-drop pastes one or more local paths."""

        def __init__(self, paths: list[Path], remainder_text: str = "") -> None:
            super().__init__()
            self.paths = paths
            self.remainder_text = remainder_text

    def __init__(
        self,
        *,
        placeholder: str = "",
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        _default_placeholder = "Type a message · @file · /cmd · $skill · !shell"
        _effective_placeholder = placeholder if placeholder else _default_placeholder
        super().__init__(
            text="",
            soft_wrap=True,
            compact=True,
            tab_behavior="indent",
            show_line_numbers=False,
            highlight_cursor_line=False,
            max_checkpoints=50,
            placeholder=_effective_placeholder,
            id=id,
            classes=classes,
        )
        self._history: list[str] = []
        self._history_last_lines: list[str] = []  # H-CMP-2: cache for update_suggestion perf
        self._history_idx: int = -1
        self._history_loading: bool = False
        self._slash_commands: list[str] = []
        self._skills: list = []  # SkillCandidate list populated by theme.populate_skills
        self._slash_descriptions: dict[str, str] = {}
        self._slash_args_hints: dict[str, str] = {}
        self._slash_keybind_hints: dict[str, str] = {}
        self._slash_subcommands: dict[str, list[str]] = {}
        self._idle_placeholder: str = _effective_placeholder
        self._chevron_label: str = "❯ "  # il-glyph-exempt: pre-DSR literal
        self._rev_mode: bool = False
        self._rev_saved_value: str = ""
        self._rev_match_idx: int = -1
        self._rev_total_matches: int = 0
        self._input_height_override: int = 3
        self._suppress_autocomplete_once: bool = False
        self._sanitizing: bool = False
        # _handling_file_drop: True while on_text_area_changed is processing a file-drop event.
        # Invariant: no watch_* method on HermesInput calls load_text(); if one ever does,
        # it must guard with `if self._handling_file_drop: return` to avoid re-entrant drops.
        self._handling_file_drop: bool = False
        # Path that the drop service last re-inserted as a link token. Drop detection
        # skips it, or the re-inserted absolute path is detected as a new drop forever.
        self._drop_echo_path: "Path | None" = None
        self._last_slash_hint_fragment: str = ""
        self._last_slash_hint_time: float = 0.0
        self._dym_timer: "Timer | None" = None  # CMP-7: debounced did-you-mean hint timer
        self._dym_generation: int = 0  # M-IC-4: declared here so vars(self) reflects it from construction
        self._history_write_gen: int = 0  # H-IC-2: generation counter; stale rollbacks that post after a newer save are dropped
        self._history_disk_lock = None  # H-CMP-3: initialized in _load_history
        self._paste_in_flight: bool = False  # DA-F C4: replaced _OverlayTokenGuard; see _token_guard.py deletion in H-IN-1
        self._paste_source: str | None = None  # H-IC-1: None | "middleclick" | "clipboard" — discriminates lock owner; cleared by _on_paste and _handle_paste_result

        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
        self._current_trigger: CompletionTrigger = CompletionTrigger(
            CompletionContext.NONE, "", 0,
        )
        from hermes_cli.tui.path_search import PathCandidate
        self._raw_candidates: list[PathCandidate] = []
        self._path_debounce_timer: "object | None" = None
        self._path_search_token: int = 0
        self._current_batch_key: str = ""
        self._current_search_cwd: "Path | None" = None  # CMO5-12: per-instance init
        self._overlay_commands_only: bool = False  # CMO5-12: per-instance init
        self._path_overlay_pending: bool = False  # CMO5-12: per-instance init
        self._draft_stash: str | None = None
        self._locked: bool = False
        self._pre_lock_disabled: bool = self.disabled  # CMO5-13/CMP-4: mirror disabled at construction time
        self._write_fail_warned: bool = False
        self._ghost_legend_shown: bool = False  # A12: one-per-session gate
        self._bash_hint_shown: bool = False
        self._dym_hint_pending: tuple[str, float] | None = None
        self._last_skill_hint_fragment: str | None = None  # L-IC-1: declared here to avoid lazy materialisation
        self._last_skill_hint_time: float = 0.0  # L-IC-1

    # --- Mode reactive (derived display state) ---
    _mode: reactive[InputMode] = reactive(InputMode.NORMAL)
    _rev_query: reactive[str] = reactive("")

    # --- ASSIST axis reactive (single write site: _resolve_assist) ---
    assist: reactive["AssistKind"] = reactive(AssistKind.NONE)

    # --- Error state reactive ---
    error_state: reactive[str | None] = reactive(None)

    # --- RSG-1: bidir ghost cache invalidation ---
    def watch_suggestion_prefix(self) -> None:
        self._line_cache.clear()
        self._prefix_lines_cache = None

    def watch_suggestion(self, _old: str, _new: str) -> None:
        """L-CMP-19: clear cache when suggestion changes."""
        self._line_cache.clear()
        self._suffix_lines_cache = None

    # --- RSG-1: bidirectional ghost render ---
    def render_line(self, y: int) -> Strip:
        """Render a single line; bidir ghost path when suggestion_prefix is set or in REV_SEARCH mode."""
        if not self.suggestion_prefix and self._mode is not InputMode.REV_SEARCH:
            return super().render_line(y)

        prefix = self.suggestion_prefix
        suffix = self.suggestion
        prefix_lines = prefix.split("\n") if prefix else [""]
        suffix_lines = suffix.split("\n") if suffix else [""]
        P = len(prefix_lines) - 1  # number of pure-prefix rows above the query row
        dim = self.get_component_rich_style("text-area--suggestion")

        scroll_x, scroll_y = self.scroll_offset
        absolute_y = scroll_y + y

        if absolute_y < P:
            # Pure prefix row
            raw = prefix_lines[absolute_y]
            seg = RichText(raw, style=dim)
            return Strip(seg.render(self.app.console), cell_len(raw)).apply_style(self.rich_style)

        if absolute_y == P:
            # Query row: dim prefix-last + real query + dim suffix-first
            # Let TextArea render the query row natively first, then prepend prefix.
            query_strip = super().render_line(y)
            prefix_last = prefix_lines[-1]
            if prefix_last:
                prefix_seg = RichText(prefix_last, style=dim)
                prefix_strip = Strip(prefix_seg.render(self.app.console), cell_len(prefix_last))
                query_strip = Strip.join([prefix_strip, query_strip])
            # Append suffix-first at the end of this row (if present and not already in suggestion)
            if suffix_lines and suffix_lines[0]:
                suf = suffix_lines[0]
                suf_seg = RichText(suf, style=dim)
                suf_strip = Strip(suf_seg.render(self.app.console), cell_len(suf))
                query_strip = Strip.join([query_strip, suf_strip])
            return query_strip.apply_style(self.rich_style)

        # Suffix rows below query
        suf_row = absolute_y - P  # index into suffix_lines
        if suf_row < len(suffix_lines):
            raw = suffix_lines[suf_row]
            seg = RichText(raw, style=dim)
            return Strip(seg.render(self.app.console), cell_len(raw)).apply_style(self.rich_style)

        return Strip.blank(self.size.width, self.rich_style)

    # il-super-chain-1-exempt: TextArea base on_mount would reset content; intentionally skipped
    def on_mount(self) -> None:
        self._load_history()
        self._sync_height_to_content()
        self._inject_bash_prefix_style()  # resolve skin color now that app is ready

    def on_resize(self, event: events.Resize) -> None:  # il-rz-1-exempt: sync_height must fire on every resize to keep input row-count correct
        self._sync_height_to_content()
        self._refresh_placeholder()  # CMP-1: recalculate width-conditional placeholder

    def on_click(self, event: Any) -> None:
        """Middle-click pastes primary selection (X11: xclip, Wayland: wl-paste)."""
        import sys
        if getattr(event, "button", 1) != 2:
            return
        event.stop()
        if sys.platform != "linux":
            return
        if self.disabled:
            return  # composer locked; ignore paste
        cmd = _primary_selection_cmd()
        if cmd is None:
            _log.debug("middle-click paste: no primary selection tool found (xclip/wl-paste)")
            return
        if self._paste_in_flight:  # DA-F C4: drop second click while subprocess is pending
            return
        self._paste_in_flight = True
        self._paste_source = "middleclick"  # M-IC-2: tag lock owner
        safe_run(
            self,
            cmd,
            timeout=1,
            on_success=lambda out, err, rc: self._handle_paste_result(out),
            on_error=lambda exc, stderr: self._handle_paste_result(""),
            on_timeout=lambda elapsed: self._handle_paste_result(""),
        )

    def _handle_paste_result(self, out: str) -> None:
        """Handle the output of the primary selection paste command."""
        # M-CMP-2: probe mount/disabled BEFORE mutating _paste_source for consistent lock state
        prev_source = self._paste_source
        if not self.is_mounted or self.disabled:
            return
        was_cancelled = prev_source != "middleclick"
        self._paste_source = None
        if was_cancelled:
            self._paste_in_flight = False
            _log.debug("middle-click paste result discarded: cancelled by overriding paste")
            return
        self.insert_text(out)
        self._paste_in_flight = False

    
    def _clear_assist_for_drop(self) -> None:
        """CMO3-5: clear ghost / overlay state before a drop wipes input text."""
        self._resolve_assist(AssistKind.NONE)

    def on_unmount(self) -> None:
        self._cancel_dym_timer()
        if self._path_debounce_timer is not None:
            self._path_debounce_timer.stop()
            self._path_debounce_timer = None
        self._path_search_token += 1  # invalidate any in-flight batches
        try:
            from hermes_cli.tui.path_search import PathSearchProvider
            provider = self.app.query_one(PathSearchProvider)
            provider.workers.cancel_group(provider, "path-search")
        except NoMatches:  # il-ex-1-exempt: expected provider removal before input during app shutdown
            # The provider can unmount before the input during app shutdown.
            pass
        except Exception:
            _log.warning("HermesInput.on_unmount: path-search cancellation failed", exc_info=True)
        # CMO5-7: chain super for ILSUPER-CHAIN-1 compliance
        _super_unmount = getattr(super(), "on_unmount", None)
        if callable(_super_unmount):
            _super_unmount()

    # --- Placeholder management ---

    def _interrupt_overlay_visible(self) -> bool:
        """Return True when the InterruptOverlay (id='interrupt-overlay') is visible.

        Uses the '--visible' CSS class as the signal, matching InterruptOverlay's
        own show/hide contract.  Safe to call pre-mount; NoMatches is expected
        before the overlay widget mounts.
        """
        try:
            overlay = self.app.query_one("#interrupt-overlay")
            return overlay.has_class("--visible")
        except Exception:  # il-ex-1-exempt: pre-mount DOM query; NoMatches expected before widget mounts
            return False

    def _refresh_placeholder(self) -> None:
        """Single source of truth for placeholder text.  # il-glyph-exempt: pre-DSR literal

        Priority (highest→lowest): interrupt-overlay > locked > picker > rev-search > bash > completion > error > idle.
        Width-conditional: under 60 cols uses short sigil-discovery form.
        Safe to call pre-mount; DOM/app access is guarded.
        """
        try:
            if self._interrupt_overlay_visible():
                self.placeholder = "Tab · Enter confirm · Esc dismiss"
                return
            if self.disabled:
                self.placeholder = "locked  ·  Esc to close"
                return
            if self.assist == AssistKind.PICKER:           # PICKER wins over rev-search, bash
                self.placeholder = "(skill)"
                return
            if self._rev_mode:
                query_display = self._rev_query or ""
                # CMP-9: show match counter alongside rev-search query
                rev_total = self._rev_total_matches
                rev_idx = self._rev_match_idx
                if rev_total > 0 and rev_idx >= 0:
                    idx_display = rev_total - rev_idx
                    self.placeholder = f"reverse-i-search: {query_display}_  ({idx_display}/{rev_total})"
                else:
                    self.placeholder = f"reverse-i-search: {query_display}_"
                return
            if self.has_class("--bash-mode"):              # BASH wins over completion
                self.placeholder = "! shell mode  ·  Enter runs  ·  Ctrl+C clear"
                return
            if self.assist == AssistKind.OVERLAY:          # COMPLETION overlay — explicit hint
                self.placeholder = "/cmd · $skill · Enter send · Esc cancel"
                return
            if self.error_state:
                snippet = self.error_state[:40] + ("…" if len(self.error_state) > 40 else "")
                # CMP-8: route full error text to toast when truncated
                if len(self.error_state) > 40:
                    try:
                        self.app._flash_hint(self.error_state, level="error", duration=5.0)
                    except Exception:  # il-ex-1-exempt: flash_hint unavailable in test harness, intentional_fire_and_forget
                        pass
                self.placeholder = f"⚠ {snippet}  ·  Esc to clear"  # il-glyph-exempt: pre-DSR literal
                return
            # CMP-1: width-conditional idle placeholder
            cols = self.app.size.width if self.app else 80
            if cols < 60:
                self.placeholder = "Type a message  ·  ? for help"
            else:
                self.placeholder = self._idle_placeholder
        except Exception:  # il-ex-1-exempt: pre-mount DOM/app access; placeholder update skipped, intentional_fire_and_forget
            pass

    def watch_error_state(self, value: str | None) -> None:
        self.set_class(bool(value), "--error")
        self._refresh_placeholder()

    def _set_input_locked(self, locked: bool) -> None:
        """Lock or unlock the composer.

        LOCK COUPLES TO `disabled` (corrected 2026-05-12; see composer-concept drift §2).
        `_set_input_locked(True)`: stashes `self.disabled` in `_pre_lock_disabled`, sets
        `self.disabled = True` and adds `--locked` CSS.
        `_compute_mode()` resolves `LOCKED` from `self.disabled`.
        `_set_input_locked(False)`: restores `self.disabled` to the pre-lock value.
        External `disabled` state IS preserved across lock cycles (CMP-4).
        """
        if not getattr(self, "is_mounted", False):
            _log.debug("lock request pre-mount, skipped: locked=%s", locked)
            return
        if locked and getattr(self, "_locked", False):
            return
        if not locked and not getattr(self, "_locked", False):
            return
        if locked:
            self._pre_lock_disabled = self.disabled  # CMP-4: stash external disabled state
            self.disabled = True
            self._locked = True
            self.add_class("--locked")
            # CMP-8/9/10/11: clear pending path overlay state on LOCKED entry so a
            # debounce that fires during stream doesn't open the overlay mid-stream.
            if getattr(self, "_path_overlay_pending", False):
                self._path_overlay_pending = False  # type: ignore[attr-defined]
            if getattr(self, "_path_debounce_timer", None) is not None:
                try:
                    self._path_debounce_timer.stop()  # type: ignore[attr-defined]
                except Exception:  # il-ex-1-exempt: timer already fired; stop is best-effort, intentional_fire_and_forget
                    pass
                self._path_debounce_timer = None  # type: ignore[attr-defined]
            if self.assist is AssistKind.OVERLAY:
                self._resolve_assist(AssistKind.NONE)
        else:
            self.disabled = self._pre_lock_disabled  # CMP-4: restore external disabled state
            self._locked = False
            self.remove_class("--locked")
        self._refresh_placeholder()
        try:
            self._mode = self._compute_mode()
        except AttributeError as exc:
            _log.debug("lock mode sync skipped: %s", exc, exc_info=True)

    def dismiss_completion_overlay(self) -> None:
        """Dismiss the completion overlay through the single-write-site."""
        if getattr(self, "assist", AssistKind.NONE) is AssistKind.OVERLAY:
            self._resolve_assist(AssistKind.NONE)

    def _dismiss_skill_picker(self) -> None:
        """Dismiss the mounted skill picker when present."""
        try:
            from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
            picker = self.app.query_one(SkillPickerOverlay)
            if picker.is_mounted:
                picker.dismiss_overlay()
            else:
                # The modal dismiss API ignores widgets whose mount is pending.
                self.call_after_refresh(picker.dismiss_overlay)
        except NoMatches:  # il-ex-1-exempt: picker not mounted; safe to skip
            pass

    def _resolve_assist_to_none(self) -> None:
        """CMO4-7: shared teardown helper for PICKER rollback path.

        Opening can fail before PICKER is published. Clean up the partial
        mount and force NONE cleanup even when the current state is NONE.
        """
        self._dismiss_skill_picker()
        self._current_batch_key = ""
        self._current_search_cwd = None
        self._resolve_assist(AssistKind.NONE, force=True)

    def _resolve_assist(self, target: AssistKind, suggestion: str = "", *, force: bool = False) -> None:
        """Single write site for self.assist."""
        current = self.assist
        if current == target and not force:
            # CMO5-11: always propagate suggestion change for GHOST→GHOST, including
            # empty-suggestion clears (e.g. ghost cleared mid-word).
            if target is AssistKind.GHOST and suggestion != self.suggestion:
                self.suggestion = suggestion
                try:
                    self.app.status_ghost_suggestion = bool(self.suggestion.strip())
                except Exception:  # il-ex-1-exempt: pre-mount race; logged
                    # Expected before mount (NoActiveAppError) or non-HermesApp pilots.
                    _log.debug("_resolve_assist: could not propagate ghost state to app", exc_info=True)
                # CMP-6: GHOST→GHOST with changed suggestion may represent a kind change
                # (path-hint vs subcommand-hint); re-sync legend so the bar reflects the
                # current suggestion context.
                try:
                    self._sync_legend_to_mode(self._mode)
                except Exception:  # il-ex-1-exempt: pre-mount race; legend sync not critical, intentional_fire_and_forget
                    pass
            return
        # --- Tear down current state ---
        # Forced rollback follows an opening attempt that already tore down current.
        if current is AssistKind.OVERLAY and not force:
            self._hide_completion_overlay()
        # PICKER teardown: _dismiss_skill_picker() handles GC and focus; no _path_overlay_pending reset needed.
        # Re-entry: calling _resolve_assist(PICKER) while already in PICKER is a no-op (picker already open).
        elif current is AssistKind.PICKER and not force:
            self._dismiss_skill_picker()
        elif current is AssistKind.GHOST:
            self.suggestion = ""
        # --- Build target state ---
        if target is AssistKind.NONE:
            self.suggestion = ""
            try:
                self.app.status_ghost_suggestion = False
            except Exception:  # il-ex-1-exempt: pre-mount race; logged
                # Expected before mount (NoActiveAppError) or non-HermesApp pilots.
                _log.debug("_resolve_assist: could not propagate ghost state to app", exc_info=True)
            # H-IC-2: clear pending flag so a debounced batch arriving after dismiss cannot
            # re-promote assist back to OVERLAY (mirrors what the OVERLAY branch already does).
            self._path_search_token += 1  # M-CMP-3: bump token FIRST
            self._path_overlay_pending = False  # invalidates any in-flight batch at the batch_key guard
        elif target is AssistKind.GHOST:
            self.suggestion = suggestion
            try:
                self.app.status_ghost_suggestion = bool(self.suggestion.strip())
            except Exception:  # il-ex-1-exempt: pre-mount race; logged
                # Expected before mount (NoActiveAppError) or non-HermesApp pilots.
                _log.debug("_resolve_assist: could not propagate ghost state to app", exc_info=True)
        elif target is AssistKind.OVERLAY:
            self.suggestion = ""
            try:
                self.app.status_ghost_suggestion = False
            except Exception:  # il-ex-1-exempt: pre-mount race; logged
                # Expected before mount (NoActiveAppError) or non-HermesApp pilots.
                _log.debug("_resolve_assist: could not propagate ghost state to app", exc_info=True)
            # CMO3-10: a slash/skill overlay supersedes any pending path promotion.
            if getattr(self, "_path_overlay_pending", False):
                self._path_search_token += 1  # M-CMP-3: bump token FIRST
                self._path_overlay_pending = False  # type: ignore[attr-defined]
            self._show_completion_overlay()
        elif target is AssistKind.PICKER:
            self.suggestion = ""
            try:
                self.app.status_ghost_suggestion = False
            except Exception:  # il-ex-1-exempt: pre-mount race; logged
                # Expected before mount (NoActiveAppError) or non-HermesApp pilots.
                _log.debug("_resolve_assist: could not propagate ghost state to app", exc_info=True)
            opened = self.app._open_skill_picker(
                seed_filter=self._current_trigger.fragment,
                trigger_source=SKILL_PICKER_TRIGGER_PREFIX,
            )
            if not opened:
                # The target is not published yet; clean up through the rollback helper.
                self._resolve_assist_to_none()
                # CO-4 / M-IN-6: _resolve_assist(NONE) inside _resolve_assist_to_none() resets
                # _path_overlay_pending and bumps _path_search_token atomically.
                # The redundant if-block was removed to prevent double-bumping _path_search_token.
                # CMO4-2: defer update_suggestion so outer _resolve_assist completes first;
                # prevents synchronous re-entry that causes NONE→GHOST→NONE watcher flicker.
                try:
                    self.call_after_refresh(self.update_suggestion)
                except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount or NoActiveAppError
                    _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
                return
        else:
            raise ValueError(f"Unknown assist kind: {target!r}")
        # --- Single write site ---
        self.assist = target

    # --- Draft stash ---

    def save_draft_stash(self) -> None:
        """Save current text as draft stash when at history_idx == -1 (live draft)."""
        if self._history_idx == -1:
            self._draft_stash = self.text

    def _sync_height_to_content(self) -> None:
        """Keep the input 1-3 rows tall based only on visible text rows."""
        try:
            width = int(getattr(getattr(self, "content_size", None), "width", 0) or 0)
        except Exception:  # il-ex-1-exempt: content_size.width not a valid int — use 0 fallback
            width = 0
        width = max(1, width)
        rows = 0
        for line in (self.text or "").split("\n"):
            line_width = max(1, cell_len(line))
            rows += max(1, (line_width + width - 1) // width)
        if not hasattr(self, "styles"):
            return
        limit = max(1, int(getattr(self, "_input_height_override", 3) or 3))
        self.styles.max_height = limit
        self.styles.height = max(1, min(limit, rows or 1))

    # --- Property bridges (old API → TextArea API) ---

    @property
    def value(self) -> str:
        return self.text

    @value.setter
    def value(self, v: str) -> None:
        self.load_text(v)

    @property
    def content(self) -> str:
        return self.text

    @content.setter
    def content(self, v: str) -> None:
        self.load_text(_sanitize_input_text(v))

    @property
    def cursor_pos(self) -> int:
        """Flat cursor offset compatible with old single-line API (codepoint units)."""
        row, col = self.cursor_location
        lines = self.text.split("\n")
        return sum(len(lines[i]) + 1 for i in range(row)) + col

    @property
    def grapheme_cursor_pos(self) -> int:
        """Flat cursor offset in grapheme units (for display consumers that need grapheme counts)."""
        row, col = self.cursor_location
        lines = self.text.split("\n")
        from hermes_cli.tui.widgets._grapheme import grapheme_len
        return sum(grapheme_len(lines[i]) + 1 for i in range(row)) + col

    @cursor_pos.setter
    def cursor_pos(self, pos: int) -> None:
        lines = self.text.split("\n")
        row = 0
        for line in lines:
            if pos <= len(line):
                self.move_cursor((row, pos))
                return
            pos -= len(line) + 1
            row += 1
        self.move_cursor((len(lines) - 1, len(lines[-1])))

    @property
    def cursor_position(self) -> int:
        """Alias for cursor_pos (app.py uses both names)."""
        return self.cursor_pos

    @cursor_position.setter
    def cursor_position(self, pos: int) -> None:
        self.cursor_pos = pos

    def _location_to_flat(self, loc: tuple[int, int]) -> int:
        """Convert (row, col) TextArea location to flat string offset."""
        row, col = loc
        lines = self.text.split("\n")
        return sum(len(lines[i]) + 1 for i in range(row)) + col

    def replace_flat(self, text: str, start: int, end: int) -> None:
        """Replace flat-offset range with text. Bridge for app.py file-drop code."""
        lines = self.text.split("\n")
        s_row, s_col = 0, start
        for i, line in enumerate(lines):
            if s_col <= len(line):
                s_row = i
                break
            s_col -= len(line) + 1
        else:
            s_row = len(lines) - 1
            s_col = len(lines[-1]) if lines else 0
        e_row, e_col = 0, end
        for i, line in enumerate(lines):
            if e_col <= len(line):
                e_row = i
                break
            e_col -= len(line) + 1
        else:
            e_row = len(lines) - 1
            e_col = len(lines[-1]) if lines else 0
        self.replace(text, (s_row, s_col), (e_row, e_col))

    # --- Key handling ---

    async def _on_key(self, event: events.Key) -> None:
        """Override to handle special keys before TextArea's default handling."""
        if self.disabled and event.is_printable:
            event.prevent_default()
            return

        if event.is_printable:
            from hermes_cli.tui.widgets import STARTUP_TTE_SKIP

            if not STARTUP_TTE_SKIP.is_set():
                STARTUP_TTE_SKIP.set()
            character = getattr(event, "character", None)
            if character and len(character) == 1:
                cli = getattr(self.app, "cli", None)
                if cli is not None:
                    cli._first_input_seen.set()

        key = event.key

        if key == "enter":
            event.prevent_default()
            raw = self.text.strip()
            if raw:
                try:
                    drop_match = detect_file_drop_text(raw)
                    if drop_match is not None and drop_match.path != self._drop_echo_path:
                        self._clear_assist_for_drop()  # CMO3-5: clear ghost before drop
                        self._handling_file_drop = True
                        try:
                            self.load_text("")
                            self.post_message(self.FilesDropped([drop_match.path]))
                        finally:
                            self._handling_file_drop = False
                        return
                except Exception:  # drop parse failed — fall through to submit
                    _log.warning("detect_file_drop_text failed; treating as plain submit", exc_info=True)
                    # No flash — background detect; user intent was submit
            # B-2: Enter accepts highlighted completion when overlay is visible
            if self._completion_overlay_active_for_navigation():
                try:
                    from hermes_cli.tui.completion_list import VirtualCompletionList
                    clist = self.screen.query_one(VirtualCompletionList)
                    is_exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
                    highlighted_is_typed = False
                    if is_exact_slash and 0 <= clist.highlighted < len(clist.items):
                        item = clist.items[clist.highlighted]
                        if hasattr(item, "command"):
                            highlighted_is_typed = item.command.strip() == raw.strip()
                    if clist.highlighted >= 0 and not highlighted_is_typed:
                        try:
                            self.action_accept_autocomplete()
                            return
                        except Exception:
                            _log.warning(
                                "action_accept_autocomplete failed; falling through to submit",
                                exc_info=True,
                            )
                            # Fall through to action_submit() below
                except Exception:  # il-ex-1-exempt: VirtualCompletionList absent — fallback to submit, intentional_fire_and_forget
                    pass
            self.action_submit()
            return

        if key == "shift+enter":
            event.prevent_default()
            self.insert("\n")
            return

        if key == "tab":
            event.prevent_default()
            self.action_accept_autocomplete()
            return

        if key == "escape":
            event.prevent_default()  # DA-F C6: stop() is redundant when prevent_default() halts propagation
            if self.error_state is not None:
                self.error_state = None
                event.stop()
                return
            if self._rev_mode:
                # Esc = ACCEPT (mirrors persistent hint "Esc accept · Ctrl+G abort").
                # On no-match, _exit_rev_mode restores the pre-search draft (CMP-2 path).
                self._exit_rev_search()
                event.stop()
                return
            # WID2-6: dismiss completion overlay before generic modal pipeline so
            # stale modals on the stack don't misroute the escape.
            if self._completion_overlay_active_for_navigation():
                self._resolve_assist(AssistKind.NONE)
                event.stop()
                return
            try:
                if self.app.dismiss_top_modal():
                    # prevent_default() does not stop bubbling; without stop() the
                    # app key handler sees the same Esc and enters browse mode.
                    event.stop()
                    return
            except Exception:  # il-ex-1-exempt: dismiss_top_modal absent in tests — proceed to next escape handler, intentional_fire_and_forget
                pass
            # Let Textual bubble the unhandled escape up to App.on_key naturally;
            # prevent_default() does NOT halt propagation, so forwarding manually
            # would cause double-dispatch (App.on_key fires once via Textual too).
            return

        # CMP-11: backspace at col 1 in bash mode exits shell mode
        if key == "backspace" and self.has_class("--bash-mode"):
            row, col = self.cursor_location
            if row == 0 and col == 1:
                event.prevent_default()
                # Remove the leading "!" to exit bash mode
                self.load_text(self.text[1:])
                self.move_cursor((0, 0))
                return

        if key == "pageup":
            if self._completion_overlay_active_for_navigation():
                event.prevent_default()
                self.action_completion_page_up()
                return

        if key == "pagedown":
            if self._completion_overlay_active_for_navigation():
                event.prevent_default()
                self.action_completion_page_down()
                return

        if key == "up":
            if self._rev_mode:
                event.prevent_default()
                self._rev_search_find(direction=-1)
                return
            # While browsing history, keep cycling even if loading a "/foo" entry
            # re-opened the slash picker — otherwise the picker hijacks Up.
            if (
                self._completion_overlay_slash_only()
                and self._history_idx != -1
            ):
                event.prevent_default()
                self.action_history_prev()
                return
            if self._completion_overlay_active_for_navigation():
                event.prevent_default()
                self._move_highlight(-1)
                return
            elif self.cursor_location[0] == 0:
                event.prevent_default()
                self.action_history_prev()
                return

        if key == "ctrl+shift+up":
            event.prevent_default()
            self._input_height_override = min(6, self._input_height_override + 1)
            self.styles.max_height = self._input_height_override
            self._sync_height_to_content()
            try:
                self.app._flash_hint(f"Input height: {self._input_height_override}", 1.5)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: app._flash_hint unavailable — height hint not shown, intentional_fire_and_forget
                pass
            return

        if key == "ctrl+shift+down":
            event.prevent_default()
            self._input_height_override = max(1, self._input_height_override - 1)
            self.styles.max_height = self._input_height_override
            self._sync_height_to_content()
            try:
                self.app._flash_hint(f"Input height: {self._input_height_override}", 1.5)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: app._flash_hint unavailable — height hint not shown, intentional_fire_and_forget
                pass
            return

        if key == "down":
            if self._rev_mode:
                event.prevent_default()
                self._rev_search_find(direction=+1)
                return
            if (
                self._completion_overlay_slash_only()
                and self._history_idx != -1
            ):
                event.prevent_default()
                self.action_history_next()
                return
            if self._completion_overlay_active_for_navigation():
                event.prevent_default()
                self._move_highlight(+1)
                return
            else:
                last_row = self.text.count("\n")
                if self.cursor_location[0] >= last_row:
                    event.prevent_default()
                    self.action_history_next()
                    return

        # Forward "c" to app.on_key when UsageOverlay is visible, so the
        # app-level copy handler can intercept it before TextArea inserts the char.
        if key == "c":
            try:
                from hermes_cli.tui.overlays import UsageOverlay as _UO
                _uov = self.app.query_one(_UO)
                if _uov.has_class("--visible"):
                    event.prevent_default()  # stop TextArea insertion; event bubbles to app.on_key naturally
                    return
            except Exception:  # il-ex-1-exempt: UsageOverlay absent — "c" processed normally by TextArea, intentional_fire_and_forget
                pass

        # Resolve edits before a later printable key reaches this widget queue.
        if key in _ARRIVAL_ORDER_KEYS and self.has_focus:
            self._restart_blink()
            if await self.app._check_bindings(key):
                # The stopped event bypasses services/keys.py's activity timestamp.
                self.app._last_keypress_time = time.monotonic()
                event.stop()
                event.prevent_default()
                return

        await super()._on_key(event)

    async def _on_paste(self, event: events.Paste) -> None:
        """Intercept terminal drag-and-drop before TextArea inserts raw path text."""
        # M-IC-2: flip source FIRST so any in-flight middle-click callback no-ops when it fires.
        self._paste_source = "clipboard"
        try:
            resolution = resolve_dropped_paths(event.text, multi_line=True)
        except Exception:  # il-ex-1-exempt: drag parse failed — fallback to plain text paste; logged above
            _log.warning("resolve_dropped_paths failed; treating as plain text paste", exc_info=True)
            resolution = None
        if resolution is not None and resolution.paths:
            self.post_message(
                self.FilesDropped(resolution.paths, resolution.remainder_text)
            )
            event._no_default_action = True  # DA-F C6: _no_default_action sufficient; stop() redundant
            return
        event._no_default_action = True
        if len(event.text) > 80:
            try:
                self.app.feedback.flash_paste(len(event.text))
            except Exception as exc:  # feedback service unavailable — paste hint not shown
                _log.debug("paste flash hint failed: %s", exc, exc_info=True)
            self.focus()
        await super()._on_paste(event)
        self._paste_source = None  # H-IC-1: clear discriminator after clipboard paste completes

    # --- TextArea change handler ---

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Sanitize text and update autocomplete on every content change."""
        self._sync_height_to_content()
        if self._sanitizing:
            return
        # If the user (or any external mutation) edited the text while we were
        # browsing history, drop the cached history index so the next arrow-up
        # starts at the most-recent entry again.
        if (
            not self._history_loading
            and self._history_idx != -1
            and not self._handling_file_drop
        ):
            hist = self._history
            idx = self._history_idx
            if not (0 <= idx < len(hist) and self.text == hist[idx]):
                self._history_idx = -1
        # Invalidate draft stash if user typed something different from it
        draft_stash = getattr(self, "_draft_stash", None)
        if draft_stash is not None and self._history_idx == -1:
            if self.text != draft_stash:
                self._draft_stash = None
        if not self._handling_file_drop:
            raw_text = self.text.strip()
            if not raw_text:
                self._drop_echo_path = None  # input cleared; the next drop of that path is new
            if raw_text and "\n" not in raw_text:
                stripped = raw_text
                if stripped and stripped[0] in ('"', "'") and len(stripped) >= 3:
                    stripped = stripped[1:-1]
                if len(stripped) > 1 and stripped.startswith(("/", "~", "file://")):
                    match = detect_file_drop_text(raw_text)
                    if match is not None and match.path != self._drop_echo_path:
                        self._handling_file_drop = True
                        try:
                            self._clear_assist_for_drop()  # CMO3-5: clear ghost before drop
                            self.post_message(self.FilesDropped([match.path]))
                            self.load_text("")
                        finally:
                            self._handling_file_drop = False
                        return
        raw = self.text
        sanitized = _sanitize_input_text(raw)
        if sanitized != raw:
            self._sanitizing = True
            try:
                cursor = self.cursor_location
                self.load_text(sanitized)
                row, col = cursor
                lines = sanitized.split("\n")
                if row >= len(lines):
                    row = max(0, len(lines) - 1)
                    col = len(lines[row]) if lines else 0
                else:
                    col = min(col, len(lines[row]))
                self.move_cursor((row, col), select=False)
            finally:
                self._sanitizing = False
            return


        # COMP-AUDIT-M1: reorder — compute mode BEFORE _update_autocomplete so that
        # _update_autocomplete reads the correct _mode (e.g. avoids opening SKILL picker
        # during a bash-mode toggle keystroke).
        # Toggle bash-passthrough mode indicator
        # CMP-11: require !<word-char> to avoid treating "!important" as shell mode
        from hermes_cli.tui.input._constants import _BASH_PREFIX_RE
        _is_bash = bool(_BASH_PREFIX_RE.match(self.value))  # M-CMP-1  # DA-F C1: cursor-local match via canonical constant
        if _is_bash != self.has_class("--bash-mode"):
            self.set_class(_is_bash, "--bash-mode")
            self._sync_bash_mode_ui(_is_bash)
        self._mode = self._compute_mode()
        self._cancel_dym_timer()  # CMP-7: cancel pending dym hint on every keystroke
        if not self._history_loading:  # H-CMP-4
            self._update_autocomplete()
        if not self._rev_mode and self.assist is not AssistKind.OVERLAY:
            self.update_suggestion()

    # --- Actions ---

    def action_submit(self) -> None:
        """Save to history, post Submitted, then clear the input."""
        self._submit(False)

    def action_submit_now(self) -> None:
        """Like Enter, but a running agent is interrupted before the message queues."""
        self._submit(True)

    def _submit(self, interrupt: bool) -> None:
        if self._rev_mode:
            self._exit_rev_mode(accept=True)
        text = self.text.strip()
        if self.disabled or not text:
            return
        self._save_to_history(text)
        self._resolve_assist(AssistKind.NONE)
        self.post_message(self.Submitted(text, interrupt=interrupt))
        self.load_text("")
        sync_height = getattr(self, "_sync_height_to_content", None)
        if callable(sync_height):
            sync_height()
        # CMO3-11: _history_idx = -1 moved into _save_to_history (before disk I/O);
        # redundant reset removed from here.
        self._suppress_autocomplete_once = False
        if self._input_height_override != 3:
            self._input_height_override = 3
            self.styles.max_height = 3
        self._last_slash_hint_fragment = ""

    def action_history_prev(self) -> None:
        if self._completion_overlay_slash_only():
            self._resolve_assist(AssistKind.NONE)
        elif self._completion_overlay_active_for_navigation():
            self._move_highlight(-1)
            return
        if self.disabled or not self._history:
            return
        # CO-1: set suppression AFTER the early-return guard so it is only set
        # when _history_load will actually execute (avoids poisoning on empty history).
        self._suppress_autocomplete_once = True
        if self._history_idx == -1:
            if self._draft_stash is None:
                self.save_draft_stash()
            self._history_idx = len(self._history) - 1
        elif self._history_idx > 0:
            self._history_idx -= 1
        else:
            return
        self._history_load(self._history[self._history_idx])

    def action_history_next(self) -> None:
        if self._completion_overlay_slash_only():
            self._resolve_assist(AssistKind.NONE)
            self._suppress_autocomplete_once = True
        elif self._completion_overlay_active_for_navigation():
            self._move_highlight(+1)
            return
        if self.disabled or self._history_idx == -1:
            return
        if self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            self._history_load(self._history[self._history_idx])
        else:
            self._history_idx = -1
            if self._draft_stash is not None:
                self._history_load(self._draft_stash)
                self._draft_stash = None
            else:
                self._history_load("")

    # --- Convenience ---

    def insert_text(self, text: str) -> None:
        """Insert text at cursor position (for paste support / external callers)."""
        text = _sanitize_input_text(text)
        if not text:
            return
        self.insert(text)

    def clear(self) -> None:
        """Clear the input content and reset undo history."""
        self.load_text("")

    # --- Input mode enum ---

    def _compute_mode(self) -> InputMode:
        """Derive display mode from source-of-truth flags. Priority: LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL."""
        if self.disabled:
            return InputMode.LOCKED
        if self._rev_mode:
            return InputMode.REV_SEARCH
        from ._constants import _BASH_PREFIX_RE
        if _BASH_PREFIX_RE.match(self.value):  # M-CMP-1  # L-IC-5: query regex directly, not CSS class
            return InputMode.BASH
        # AssistKind.PICKER intentionally falls through to NORMAL: PICKER is an ASSIST-axis
        # state, not a MODE-axis state. The skill picker overlay controls its own focus;
        # the input widget's mode is NORMAL underneath it.
        assist = getattr(self, "assist", AssistKind.NONE)
        if assist == AssistKind.OVERLAY:
            return InputMode.COMPLETION
        return InputMode.NORMAL

    def watch__mode(self, old: InputMode, new: InputMode) -> None:
        """Single source of truth for chevron glyph, chevron color, and InputLegendBar."""
        _log.debug("[MODE] %s -> %s", old.name, new.name)
        self._sync_chevron_to_mode(new)
        self._sync_legend_to_mode(new)

    def watch_assist(self, old: AssistKind, new: AssistKind) -> None:
        """Sync chevron and legend when ASSIST changes to/from PICKER."""
        if new == AssistKind.PICKER or old == AssistKind.PICKER:
            self._sync_picker_chevron(new == AssistKind.PICKER)
            self._sync_picker_legend(new == AssistKind.PICKER)
        self._refresh_placeholder()
        # L-IN-3: _compute_mode() returns NORMAL for all PICKER states; skip re-assignment
        # when both old and new are PICKER or NONE (no MODE-axis change).
        if not (
            (old in (AssistKind.PICKER, AssistKind.NONE))
            and (new in (AssistKind.PICKER, AssistKind.NONE))
        ):
            try:
                self._mode = self._compute_mode()
            except AttributeError as exc:
                _log.debug("assist watch mode sync skipped: %s", exc, exc_info=True)

    def _sync_picker_chevron(self, picker_active: bool) -> None:
        """Show picker glyph '$' when PICKER is active; restore mode chevron when not."""
        if picker_active:
            try:
                self.query_one("#input-chevron", Label).update(RichText("$ "))
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                # NoMatches or unmounted: chevron not yet rendered — best-effort update, safe to skip.
                pass
        else:
            self._sync_chevron_to_mode(self._mode)

    def _sync_picker_legend(self, picker_active: bool) -> None:
        """Show picker legend when PICKER is active; restore mode legend when not."""
        try:
            from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
            legend = self.app.query_one("#input-legend-bar", InputLegendBar)
            if picker_active:
                legend.show_legend("picker")
            else:
                self._sync_legend_to_mode(self._mode)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass  # legend bar may not be mounted yet
        except Exception as exc:
            _log.debug("picker legend sync failed: %s", exc, exc_info=True)

    def on_completion_overlay__auto_dismiss_bubble(
        self, ev: "object",
    ) -> None:
        """Handle auto-dismiss bubble from CompletionOverlay."""
        # CMO4-10: suppress bubble when a focus-capturing modal is on the stack —
        # resolve_assist(NONE) fights the modal's focus discipline.
        try:
            if self.app.has_focus_capturing_modal():
                ev.stop()  # type: ignore[attr-defined]
                return
        except Exception:  # il-ex-1-route: app pre-mount; fall through to normal handling
            _log.debug("has_focus_capturing_modal probe failed", exc_info=True)
        self._resolve_assist(AssistKind.NONE)
        try:
            ev.stop()  # type: ignore[attr-defined]
        except AttributeError:  # il-ex-1-exempt: CMO3-9; future Textual refactor may rename
            _log.debug("auto-dismiss bubble has no stop(); message propagates")

    def watch__rev_query(self, old: str, new: str) -> None:
        pass  # RSR-5: refresh handled by each write-site's own explicit _refresh_placeholder call

    def _sync_chevron_to_mode(self, mode: InputMode) -> None:
        glyph = _CHEVRON_GLYPHS[mode]
        var_name = _CHEVRON_VAR[mode]
        try:
            color_hex = self.app.get_css_variables().get(var_name, "")
            style = Style(color=color_hex) if color_hex else Style()
            self.query_one("#input-chevron", Label).update(RichText(glyph, style=style))
        except Exception:  # il-ex-1-exempt: CSS variables unavailable — chevron rendered without custom colour, intentional_fire_and_forget
            pass

    def _sync_legend_to_mode(self, mode: InputMode) -> None:
        """Single query; handles all modes including LOCKED (I9) and ghost preservation."""
        try:
            from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
            legend = self.app.query_one("#input-legend-bar", InputLegendBar)
            key = _LEGEND_KEY.get(mode)
            if key:
                legend.show_legend(key)
            else:
                # NORMAL: hide legend unless a ghost suggestion is active
                if not getattr(self, "suggestion", ""):
                    legend.hide_legend()
                # else: ghost legend is showing; leave it — update_suggestion owns it
        except NoMatches as exc:
            # NoMatches: legend bar may not be mounted yet during early compose.
            _log.debug("input legend unavailable during mode sync: %s", exc, exc_info=True)
        except Exception as exc:
            _log.debug("input legend sync failed: %s", exc, exc_info=True)

    # --- Bash mode UI sync ---

    def _sync_bash_mode_ui(self, is_bash: bool) -> None:
        """Chevron/legend owned by watch__mode. Placeholder via _refresh_placeholder()."""
        self._refresh_placeholder()
        try:
            from hermes_cli.tui.services import feedback as _fb
            if is_bash and not self._bash_hint_shown:
                self._bash_hint_shown = True
                self.app._flash_hint(
                    "shell mode  ·  Backspace at col 1 exits shell mode", 1.5,  # CMP-11: first-entry hint
                    key=_fb.HINT_KEY_BASH_MODE,
                )
            if not is_bash:
                self.app.feedback.cancel("hint-bar", key=_fb.HINT_KEY_BASH_MODE)
        except Exception as exc:  # app._flash_hint / feedback unavailable — hint sync skipped
            _log.debug("bash mode hint sync failed: %s", exc, exc_info=True)

    # --- Bash prefix highlight (colors the leading ! in shell mode) ---

    def _set_theme(self, theme: str) -> None:
        super()._set_theme(theme)
        self._inject_bash_prefix_style()

    def _inject_bash_prefix_style(self) -> None:
        """Inject bash-prefix syntax style into the current theme copy.

        Called after every _set_theme so the color tracks skin changes.
        """
        theme = getattr(self, "_theme", None)
        if theme is None:
            return
        from rich.style import Style as RichStyle
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS, _default_of
        color = _default_of(_CVARS["chevron-shell"])  # L-IC-3: single source of truth; no literal
        try:
            color = self.app.get_css_variables().get("chevron-shell", color)
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            pass  # app not yet mounted; fallback color is fine
        theme.syntax_styles["bash-prefix"] = RichStyle(color=color, bold=True)

    def _build_highlight_map(self) -> None:
        super()._build_highlight_map()
        if self.text.startswith("!") and getattr(self, "_theme", None) is not None:
            # byte offset 0–1: the '!' is ASCII so 1 byte = 1 char
            self._highlights[0].insert(0, (0, 1, "bash-prefix"))
            self._line_cache.clear()

    # --- Rev-search abort ---

    def action_abort_rev_search(self) -> None:
        """Ctrl+G: abort rev-search, restoring pre-search value."""
        if not self._rev_mode:
            return
        self._exit_rev_mode(accept=False)

    # --- Readline kill bindings ---

    def action_kill_line_start(self) -> None:
        """Ctrl+U: delete from cursor to start of current line."""
        cursor_row, cursor_col = self.cursor_location
        if cursor_col == 0:
            return
        self.delete(start=(cursor_row, 0), end=(cursor_row, cursor_col))

    def action_kill_line_end(self) -> None:
        """Ctrl+K: delete from cursor to end of current line."""
        row, col = self.cursor_location
        line = self.get_line(row)
        end_col = len(line.plain)
        if col >= end_col:
            return
        self.delete(start=(row, col), end=(row, end_col))

    def action_jump_turn_prev_from_composer(self) -> None:
        """Alt+Up: jump to the previous turn in the output pane."""
        if self.app.has_focus_capturing_modal():
            return  # CMO3-12: modal owns the keyboard
        self.app.action_jump_turn_prev()

    def action_jump_turn_next_from_composer(self) -> None:
        """Alt+Down: jump to the next turn in the output pane."""
        if self.app.has_focus_capturing_modal():
            return  # CMO3-12
        self.app.action_jump_turn_next()

    def action_undo(self) -> None:
        """Ctrl+Z: restore pre-drop state when a drop undo slot is pending (DD-PL-7)."""
        from hermes_cli.tui.services.watchers import WatchersService
        try:
            ws = self.app.query_one(WatchersService)
        except Exception:  # il-ex-1-exempt: WatchersService not mounted
            super().action_undo()
            return
        try:
            state = ws.pop_drop_undo_state()  # CMO3-6: atomic snapshot+clear
        except Exception:  # il-ex-1-exempt: service teardown race; fall through to TextArea undo
            _log.warning("action_undo: pop_drop_undo_state failed", exc_info=True)
            super().action_undo()
            return
        if state is not None:
            prior_text, prior_attached = state
            self.load_text(prior_text)
            try:
                self.app.attached_images.clear()
                self.app.attached_images.extend(prior_attached)
            except Exception as exc:
                _log.warning("action_undo: attached_images reversion failed: %s", exc, exc_info=True)
            return
        super().action_undo()


from hermes_cli.tui._mixin_check import assert_mixin_order  # noqa: E402
assert_mixin_order(
    HermesInput,
    "_HistoryMixin",
    "_AutocompleteMixin",
    "_PathCompletionMixin",
)
