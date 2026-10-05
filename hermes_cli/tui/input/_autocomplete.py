"""Autocomplete dispatch and accept/dismiss mixin for HermesInput."""
from __future__ import annotations

import logging
import time
from typing import Any

from textual.css.query import NoMatches

from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger, detect_context
from hermes_cli.tui.completion_list import VirtualCompletionList
from hermes_cli.tui.fuzzy import fuzzy_rank
from hermes_cli.tui.path_search import PathCandidate, SlashCandidate

from ._assist import AssistKind

_log = logging.getLogger(__name__)


class _AutocompleteMixin:
    """Mixin: autocomplete dispatch, slash/path completion, accept/dismiss."""

    # State initialised by HermesInput.__init__
    _current_trigger: Any
    _raw_candidates: list
    _slash_commands: list[str]
    _skills: list  # SkillCandidate list; always initialised in HermesInput.__init__
    _suppress_autocomplete_once: bool

    # --- Dispatch ---

    def _update_autocomplete(self) -> None:
        """Dispatch to the correct completion provider based on context."""
        from hermes_cli.tui.perf import measure

        with measure("input._update_autocomplete", budget_ms=4.0):
            if self._suppress_autocomplete_once:
                self._suppress_autocomplete_once = False
                return
            if getattr(self.app, "choice_overlay_active", False):  # type: ignore[attr-defined]
                self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
                return

            # DA-F criterion 1: route all detection through detect_context exclusively.
            # Slash-command completion is suppressed in BASH mode (detect_context handles this).
            from hermes_cli.tui.input._mode import InputMode
            _bash_mode = getattr(self, "_mode", None) is InputMode.BASH  # type: ignore[attr-defined]
            trigger = detect_context(self.value, self.cursor_position, bash_mode=_bash_mode)  # type: ignore[attr-defined]
            # Guard: prevents re-entry loop on unchanged trigger.
            if trigger == self._current_trigger:
                return
            self._current_trigger = trigger
            self._raw_candidates = []

            if trigger.context is CompletionContext.SKILL_INVOKE:
                self._show_skill_completions(trigger.fragment)
                return

            if trigger.context is CompletionContext.SLASH_COMMAND:
                self._show_slash_completions(trigger.fragment)
            elif trigger.context is CompletionContext.SLASH_SUBCOMMAND:
                self._show_subcommand_completions(trigger.parent_command, trigger.fragment)  # type: ignore[attr-defined]
            elif trigger.context in (
                CompletionContext.PATH_REF,
                CompletionContext.PLAIN_PATH_REF,
                CompletionContext.ABSOLUTE_PATH_REF,
            ):
                self._show_path_completions(trigger.fragment)  # type: ignore[attr-defined]
            else:
                if self._completion_overlay_active_for_navigation():  # type: ignore[attr-defined]
                    self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]

    def _show_slash_completions(self, fragment: str) -> None:
        from hermes_cli.tui._composer_shared import _normalize_slash_key
        descs  = getattr(self, "_slash_descriptions",  {})
        args_h = getattr(self, "_slash_args_hints",    {})
        keys_h = getattr(self, "_slash_keybind_hints", {})
        # B7 (Spec 38): normalise the fragment so /Undo matches /undo
        _norm_prefix = _normalize_slash_key("/" + fragment)
        items = [
            SlashCandidate(
                display=c,
                command=c,
                description=descs.get(c, ""),
                args_hint=args_h.get(c, ""),
                keybind_hint=keys_h.get(c, ""),
            )
            for c in self._slash_commands
            if _normalize_slash_key(c).startswith(_norm_prefix)
        ]
        from hermes_cli.tui.perf import measure

        with measure("slash_completions.fuzzy_rank", budget_ms=2.0, silent=True):
            ranked = fuzzy_rank(fragment, items, limit=len(items))
        if not ranked:
            hint = ""
            duration = 1.5
            if fragment:
                # M-IC-9: check rate-limit BEFORE building candidates + running fuzzy_rank so O(N)
                # work is skipped when the same fragment fires again within the 2 s window.
                now = time.monotonic()
                last_fragment = self._last_slash_hint_fragment  # type: ignore[attr-defined]  # declared in __init__
                last_time = self._last_slash_hint_time  # type: ignore[attr-defined]
                _rate_limited = last_fragment == fragment and now - last_time < 2.0
                if not _rate_limited:
                    if len(fragment) >= 2:
                        # candidates here are only used to find a command name for the hint message; description fields are unused
                        all_slash = [SlashCandidate(display=c, command=c) for c in self._slash_commands]
                        suggestions = fuzzy_rank(fragment, all_slash, limit=1)
                        if suggestions:
                            hint = f"Did you mean: {suggestions[0].command}?"
                            duration = 2.0
                        else:
                            hint = f"Unknown command: /{fragment}"
                            duration = 1.5
                    else:
                        hint = f"Unknown command: /{fragment}"
                        duration = 1.5
            if hint:
                self._last_slash_hint_fragment = fragment  # type: ignore[attr-defined]
                self._last_slash_hint_time = now  # type: ignore[attr-defined]
                # CMP-7: stash (hint, duration) and fire after 0.5s debounce
                self._dym_hint_pending = (hint, duration)  # type: ignore[attr-defined]
                # M-IC-4/5: bump generation so stale callbacks from earlier set_timer calls
                # no-op when they fire after the user kept typing. Field declared in __init__.
                self._dym_generation += 1  # type: ignore[attr-defined]
                _gen = self._dym_generation
                # Cancel any previous pending timer
                _prev_timer = getattr(self, "_dym_timer", None)
                if _prev_timer is not None:
                    try:
                        _prev_timer.stop()
                    except Exception:  # il-ex-1-exempt: timer already expired — safe to ignore, intentional_fire_and_forget
                        pass

                def _show_hint(gen: int = _gen) -> None:
                    # M-IC-4: discard if a newer timer was scheduled after us; field always present
                    if self._dym_generation != gen:  # type: ignore[attr-defined]
                        return
                    self._maybe_show_dym_hint()  # type: ignore[attr-defined]

                try:
                    self._dym_timer = self.set_timer(0.5, _show_hint)  # type: ignore[attr-defined]  # il-timer-exempt: one-shot DYM debounce; prior timer stopped on rebind; generation guard discards stale fires
                except Exception as exc:
                    # set_timer unavailable in test harness; fire immediately as fallback
                    _log.debug("dym debounce set_timer unavailable, firing immediately: %s", exc, exc_info=True)
                    _show_hint()
            self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
            return
        self._set_overlay_mode(slash_only=True)  # type: ignore[attr-defined]
        self._push_to_list(ranked)  # type: ignore[attr-defined]
        self._resolve_assist(AssistKind.OVERLAY)  # type: ignore[attr-defined]

    def _show_skill_completions(self, fragment: str) -> None:
        """Show inline CompletionOverlay with skill candidates matching *fragment*.

        _current_trigger is written by _update_autocomplete before this call;
        re-entry is suppressed by the outer trigger-equality guard.
        """
        from hermes_cli.tui._composer_shared import _normalize_slash_key
        _norm_prefix = _normalize_slash_key(fragment)
        items = [
            SlashCandidate(
                display=c.name,
                command="$" + c.name,
                description=c.description,
                source=c.source,
                trigger_hint=(c.trigger_phrases[0] if c.trigger_phrases else ""),
            )
            for c in self._skills
            if c.enabled and _normalize_slash_key(c.name).startswith(_norm_prefix)  # L-IN-1: use shared normalizer for consistent accent/case handling
        ]
        from hermes_cli.tui.perf import measure
        with measure("skill_completions.fuzzy_rank", budget_ms=2.0, silent=True):
            ranked = fuzzy_rank(fragment, items, limit=len(items))
        if not ranked:
            if fragment:
                now = time.monotonic()
                last_frag = self._last_skill_hint_fragment  # type: ignore[attr-defined]  # L-IC-1: declared in __init__
                last_time = self._last_skill_hint_time  # type: ignore[attr-defined]
                if not (last_frag == fragment and now - last_time < 2.0):
                    self._last_skill_hint_fragment = fragment  # type: ignore[attr-defined]
                    self._last_skill_hint_time = now  # type: ignore[attr-defined]
                    try:
                        self.app._flash_hint(f"Unknown skill: ${fragment}", 1.5)  # type: ignore[attr-defined]
                    except AttributeError as exc:
                        _log.debug("flash_hint unavailable: %s", exc, exc_info=True)
            self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
            return
        self._set_overlay_mode(slash_only=True)  # type: ignore[attr-defined]
        self._push_to_list(ranked)  # type: ignore[attr-defined]
        self._resolve_assist(AssistKind.OVERLAY)  # type: ignore[attr-defined]

    def _maybe_show_dym_hint(self) -> None:
        """CMP-7: fire the debounced did-you-mean hint (called after 0.5s idle)."""
        self._dym_timer = None  # type: ignore[attr-defined]
        pending = getattr(self, "_dym_hint_pending", None)
        if pending is None:
            return
        hint, duration = pending
        self._dym_hint_pending = None  # type: ignore[attr-defined]
        try:
            self.app._flash_hint(hint, duration)  # type: ignore[attr-defined]
        except AttributeError as exc:
            # AttributeError: test harness or early-mount context without _flash_hint.
            _log.debug("flash_hint unavailable: %s", exc, exc_info=True)

    def _cancel_dym_timer(self) -> None:
        """CMP-7: cancel pending did-you-mean hint timer on keystroke."""
        timer = getattr(self, "_dym_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:  # il-ex-1-exempt: timer already expired — safe to ignore, intentional_fire_and_forget
                pass
            self._dym_timer = None  # type: ignore[attr-defined]

    # --- Paging ---

    def action_completion_page_up(self) -> None:
        """PageUp: jump one page up in the completion list."""
        if not self._completion_overlay_active_for_navigation():  # type: ignore[attr-defined]
            return
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
            if not clist.items:
                return
            page = max(1, clist.size.height - 1)
            clist.highlighted = max(0, clist.highlighted - page)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def action_completion_page_down(self) -> None:
        """PageDown: jump one page down in the completion list."""
        if not self._completion_overlay_active_for_navigation():  # type: ignore[attr-defined]
            return
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
            if not clist.items:
                return
            page = max(1, clist.size.height - 1)
            clist.highlighted = min(len(clist.items) - 1, clist.highlighted + page)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    # --- Accept / dismiss ---

    def action_accept_autocomplete(self) -> None:
        """Tab: accept highlighted completion or ghost-text suggestion.

        When the completion overlay is not visible, Tab delegates to
        action_cursor_right() which accepts the ghost-text suggestion (if any).
        """
        if not self._completion_overlay_active_for_navigation():  # type: ignore[attr-defined]
            self.action_cursor_right()  # type: ignore[attr-defined]
            return
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        if not clist.items or clist.highlighted < 0:
            return

        c = clist.items[clist.highlighted]
        trig = self._current_trigger

        if isinstance(c, SlashCandidate):
            # COMP-AUDIT-M12: preserve any text after the cursor so editing the parent
            # slash command mid-text does not lose the suffix.
            # Slash/skill commands always start at column 0; before = "".
            assert trig.start == 1, f"slash accept: trig.start={trig.start}, expected 1"  # M-CMP-6
            after = self.value[self.cursor_position:]  # type: ignore[attr-defined]
            tail = " " if not after else ""
            new_value = c.command + tail + after
            new_cursor = len(c.command) + len(tail)
        elif isinstance(c, PathCandidate):
            insert_text = c.insert_text or c.display
            if trig.context in (
                CompletionContext.PLAIN_PATH_REF,
                CompletionContext.ABSOLUTE_PATH_REF,
            ):
                if trig.context is CompletionContext.PLAIN_PATH_REF and not c.insert_text:
                    prefix_end = self.value.index("/", trig.start) + 1  # type: ignore[attr-defined]
                    path_prefix = self.value[trig.start:prefix_end]  # type: ignore[attr-defined]
                    insert_text = f"{path_prefix}{c.display}"
                before = self.value[:trig.start]  # type: ignore[attr-defined]
                after = self.value[self.cursor_position:]  # type: ignore[attr-defined]
                tail = " " if not after else ""
                new_value = f"{before}{insert_text}{tail}{after}"
                new_cursor = len(before) + len(insert_text) + len(tail)
            else:
                before = self.value[: trig.start - 1]  # type: ignore[attr-defined]
                after = self.value[self.cursor_position:]  # type: ignore[attr-defined]
                tail = " " if not after else ""
                new_value = f"{before}@{insert_text}{tail}{after}"
                new_cursor = len(before) + 1 + len(insert_text) + len(tail)
        else:
            return

        # CMO4-14: guard value write with _history_loading so on_text_area_changed
        # short-circuits before the stash-invalidation block at widget.py:735-738.
        prev_loading = self._history_loading  # type: ignore[attr-defined]
        self._history_loading = True  # type: ignore[attr-defined]
        try:
            self.value = new_value  # type: ignore[attr-defined]
            self.cursor_position = new_cursor  # type: ignore[attr-defined]
        finally:
            self._history_loading = prev_loading  # type: ignore[attr-defined]
        self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]

    def _cursor_at_end(self) -> bool:
        """Return True if cursor is at the very end of the text."""
        text = self.text  # type: ignore[attr-defined]
        row, col = self.cursor_location  # type: ignore[attr-defined]
        lines = text.split("\n")
        return row == len(lines) - 1 and col == len(lines[-1])

    def action_cursor_right(self, select: bool = False) -> None:
        """→: accept ghost suggestion when cursor is at end of text; otherwise plain right.

        Forwards *select* to super so shift+right keeps growing the selection
        instead of collapsing it.
        """  # il-glyph-exempt: pre-DSR literal
        if not select and self._cursor_at_end():  # type: ignore[attr-defined]
            _has_ghost = self.suggestion or getattr(self, "suggestion_prefix", "")  # type: ignore[attr-defined]
            if getattr(self, "_rev_mode", False) and _has_ghost:  # RSG-6: → in rev-mode accepts full match
                self._exit_rev_mode(accept=True)  # type: ignore[attr-defined]
                return
            if self.suggestion:  # type: ignore[attr-defined]
                self.insert(self.suggestion)  # type: ignore[attr-defined]
                self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
                return
        super().action_cursor_right(select)

    def action_dismiss_autocomplete(self) -> None:
        """Dismiss completion overlay; routes through _resolve_assist (ILASSIST-1)."""
        self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
