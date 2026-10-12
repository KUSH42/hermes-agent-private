"""Key event dispatcher, input submission service extracted from _app_key_handler.py."""
from __future__ import annotations

import logging
import time as _time
from typing import Any, TYPE_CHECKING

from textual.css.query import NoMatches
from rich.text import Text

from hermes_cli.tui.browse_types import BrowseAnchorType
from hermes_cli.tui.app_constants import get_known_skills as _get_known_skills
from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.input.widget import HermesInput

_log = logging.getLogger(__name__)

# CMO4-9: sentinel distinguishes "no registry entry" from "entry with empty subs list".
# Module-level placement ensures a single identity for reliable `is` checks.
_NOT_REGISTERED = object()


def _is_known_slash_command(
    text: str, inp: "HermesInput"
) -> "tuple[bool, str | None]":
    """Validate a slash command token against the widget's live registry.

    Returns (is_valid, error_message_or_None).
    Reads from inp._slash_commands and inp._slash_subcommands so the
    submit gate stays in sync with the completion overlay.

    CMO5-3: all lookups normalised via _normalize_slash_key so the case
    policy matches the registry (which is also normalised on write).

    WIRE-UNK-B divergence: `inp._slash_commands` is the TUI surface oracle;
    `gateway_only` commands present in `COMMAND_REGISTRY` are deliberately
    absent here. The unknown-slash branch in dispatch_input_submitted uses
    `services/_slash_oracle.is_in_canonical_registry` to distinguish that
    case (WIRE-UNK-D unwired-hint) from a genuine typo (WIRE-UNK-C
    did-you-mean).
    """
    from hermes_cli.tui._composer_shared import _normalize_slash_key
    parts = text.split()
    if not parts:
        return False, None
    cmd = _normalize_slash_key(parts[0])  # CMO5-3: normalise via single helper
    known = getattr(inp, "_slash_commands", [])
    if cmd not in known:
        return False, f"Unknown command: {cmd}"
    subs = getattr(inp, "_slash_subcommands", {}).get(cmd, _NOT_REGISTERED)
    if subs is _NOT_REGISTERED:
        # No subcommand registry entry — free-form args allowed.
        return True, None
    if len(parts) > 1:
        first_sub = _normalize_slash_key(parts[1])  # CMO5-3: normalise subcommand too
        if first_sub not in subs:
            return False, f"Unknown subcommand: {first_sub}"
    return True, None


class KeyDispatchService(AppService):
    """Key event dispatcher and input submission logic extracted from _KeyHandlerMixin."""

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)

    def _get_interrupt_overlay(self):
        """Return the canonical InterruptOverlay instance, or None if not mounted."""
        from hermes_cli.tui.overlays import InterruptOverlay
        try:
            return self.app.query_one(InterruptOverlay)
        except NoMatches:  # il-ex-1-exempt: swallow
            return None
        except Exception:
            _log.debug("_get_interrupt_overlay: query failed", exc_info=True)
            return None

    # B-1 carve-out (concept v0.7 FA-1): global-layer on_key dispatcher peer of input/widget.py:_on_key. Inline event.key reads are intentional.
    def dispatch_key(self, event: Any) -> None:
        """Global key handler for overlay navigation, copy, and interrupt."""
        from hermes_cli.tui.widgets import (
            CopyableRichLog, OutputPanel,
            HistorySearchOverlay, HintBar, ThinkingWidget,
        )
        from hermes_cli.tui.overlays import ApprovalWidget, ClarifyWidget
        from hermes_cli.tui.overlays import (
            ConfigOverlay, HelpOverlay, UsageOverlay, CommandsOverlay,
            WorkspaceOverlay, SessionOverlay,
        )

        # F4: track last keypress time so _maybe_notify can skip notifying
        # when the user is actively watching the TUI.
        self.app._last_keypress_time = _time.monotonic()
        key = event.key

        # --- ctrl+t → toggle status_verbose (S0-A) ---
        if key == "ctrl+t":
            event.prevent_default()
            self.app.status_verbose = not self.app.status_verbose
            return

        # --- ctrl+p → path/file picker (@-completion) ---
        if key == "ctrl+p":
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                inp = self.app.query_one(_HI)
                inp.focus()
                inp.insert_text("@")
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            event.prevent_default()
            return

        # --- Alt+$ → open skill picker (agent mode only; suppressed in BASH mode) ---
        # Use event.character == "$" for terminal-agnostic detection: the chord
        # may be encoded as alt+4 (Shift implicit), alt+dollar_sign, or alt+$.
        if getattr(event, "character", None) == "$" and key.startswith("alt+"):
            from hermes_cli.tui.input._mode import InputMode
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                inp = self.app.query_one(_HI)
                # FIXME: reads private inp._mode; expose as inp.mode property when refactoring HermesInput
                if inp._mode is InputMode.BASH:
                    # BASH mode: Alt+$ has no meaning; do NOT stop the event
                    # so that Textual's Input widget can ignore it naturally.
                    return
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            event.stop()  # swallow — $ must NOT land in the input buffer
            self.app._open_skill_picker(seed_filter="", trigger_source="chord")
            return


        # --- Alt+1–9 → switch parallel session by index ---
        if key.startswith("alt+") and key[4:].isdigit() and len(key) == 5:
            n = int(key[4:]) - 1
            if n >= 0 and self.app._sessions_enabled:
                self.app._svc_sessions.switch_to_session_by_index(n)
                event.prevent_default()
                return

        # --- undo overlay key dispatch ---
        if self.app.undo_state is not None:
            if event.key in ("y", "enter"):
                pending_panel = self.app._pending_undo_panel
                pending_n = self.app._pending_rollback_n
                self.app.undo_state = None
                self.app._pending_undo_panel = None
                if pending_panel is not None:
                    self.app.run_worker(self.app._svc_commands.run_undo_sequence(pending_panel), thread=False)
                else:
                    self.app.run_worker(self.app._svc_commands.run_rollback_sequence(pending_n), thread=False)
                event.prevent_default()
                return
            if event.key in ("n", "escape"):
                self.app.undo_state = None
                self.app._pending_undo_panel = None
                event.prevent_default()
                return

        # --- E5: Shift+X: dismiss all error banners (only when input not focused) ---
        if key == "X":
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                inp = self.app.query_one(_HI)
                if not inp.has_focus:
                    self.app.action_dismiss_all_error_banners()
                    event.prevent_default()
                    return
            except (NoMatches, RuntimeError):  # il-ex-1-exempt: focus_probe; NoMatches=widget absent, RuntimeError=pre-mount has_focus
                _log.debug("dispatch_key: focus probe failed", exc_info=True)

        # --- w: toggle workspace overlay (only when input not focused) ---
        if key == "w":
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                inp = self.app.query_one(_HI)
                if inp.has_focus:
                    return  # let w type normally into input
                _log.warning(
                    "key 'w' intercepted: inp.has_focus=False focused=%r disabled=%r "
                    "can_focus=%r modal_stack=%r",
                    self.app.focused,
                    inp.disabled,
                    inp.can_focus,
                    self.app._modal_stack,
                )
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            self.app.action_toggle_workspace()
            event.prevent_default()
            return

        # --- ctrl+c: copy / cancel overlay / clear / exit ---
        if key == "ctrl+c":
            selected = self.app.theming.get_selected_text()
            if selected:
                self.app._svc_theme.copy_text_with_hint(selected)
                event.prevent_default()
                return

            # Bash mode: SIGINT running command, or clear input
            try:
                inp = self.app.query_one("#input-area")
            except NoMatches:  # il-ex-1-exempt: swallow
                inp = None
            if inp is not None and inp.has_class("--bash-mode"):
                if self.app._svc_bash.is_running:
                    self.app._svc_bash.kill()
                    self.app._flash_hint("Command interrupted", 1.5)
                    event.prevent_default()
                    return
                else:
                    inp.clear()
                    event.prevent_default()
                    return

            # Kill bash command before trying overlay-cancel or agent-interrupt
            if self.app._svc_bash.is_running:
                self.app._svc_bash.kill()
                self.app._flash_hint("Command interrupted", 1.5)
                event.prevent_default()
                return

            # Route through overlay so dismiss values are adapter-controlled (F-1)
            ov = self._get_interrupt_overlay()
            if ov is not None and ov.has_class("--visible"):
                payload = getattr(ov, "_current_payload", None)
                kind = getattr(payload, "kind", None)
                kind_value = getattr(kind, "value", kind)
                value = "" if kind_value == "approval" else "__cancel__"
                ov.dismiss_current(value)
                event.prevent_default()
                return

            if not self.app.agent_running:
                try:
                    inp = self.app.query_one("#input-area")
                    if hasattr(inp, "content") and inp.content:
                        inp.clear()
                    else:
                        self.app.exit()
                except NoMatches:  # il-ex-1-exempt: swallow
                    self.app.exit()
            event.prevent_default()
            return

        # --- ctrl+shift+c: dedicated agent interrupt ---
        if key == "ctrl+shift+c":
            if self.app.agent_running and hasattr(self.app.cli, "agent") and self.app.cli.agent:
                now = _time.monotonic()
                last = getattr(self.app, "_last_interrupt_time", 0.0)
                if now - last < 2.0:
                    self.app.exit()
                    event.prevent_default()
                    return
                self.app._last_interrupt_time = now
                self.app._interrupt_source = "ctrl+shift+c"
                self.app.cli.agent.interrupt()
                try:
                    _out = self.app.query_one(OutputPanel)
                    _out.flush_live()
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass
                try:
                    panel = self.app.query_one(OutputPanel)
                    msg = panel.current_message
                    if msg is not None:
                        rl = msg.response_log
                        rl.write(
                            Text.from_markup("[bold red]⚡ Interrupting...[/bold red]")
                        )
                        if rl._deferred_renders:
                            self.app.call_after_refresh(msg.refresh, layout=True)
                except NoMatches:  # il-ex-1-exempt: swallow
                    self.app.log.warning("interrupt feedback: OutputPanel not available")
                except Exception as exc:  # il-ex-1-exempt: self.app.log.warning with exc_info=True logged above
                    self.app.log.warning("interrupt feedback failed: %s", exc, exc_info=True)
                event.prevent_default()
                return

        # --- escape: cancel overlay, interrupt agent, browse mode, or enter browse ---
        if key == "escape":
            if self.app.dismiss_top_modal():
                event.prevent_default()
                return

            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                from hermes_cli.tui.input._assist import AssistKind
                _inp = self.app.query_one(_HI)
                if _inp.assist is AssistKind.OVERLAY:
                    _inp._resolve_assist(AssistKind.NONE)
                    event.prevent_default()
                    return
            except NoMatches:  # il-ex-1-exempt: swallow
                pass

            # R2 pane layout: Esc returns focus to input when a side pane is active.
            # Runs AFTER overlay dismissal so overlay Esc is not intercepted here.
            _pm = getattr(self.app, "_pane_manager", None)
            if _pm is not None and _pm.enabled:
                from hermes_cli.tui.pane_manager import PaneId
                if _pm._focused_pane != PaneId.CENTER:
                    try:
                        from hermes_cli.tui.input.widget import HermesInput as _HI
                        self.app.query_one(_HI).focus()
                        _pm.focus_pane(PaneId.CENTER)
                        event.prevent_default()
                        return
                    except NoMatches:  # il-ex-1-exempt: swallow
                        # Widget not found — skip navigation (expected mid-animation)
                        pass
                    except Exception:
                        _log.debug("dispatch_key (%s): navigation call failed", key, exc_info=True)

            if self.app.browse_mode:
                self.app.browse_mode = False
                event.prevent_default()
                return

            # Route through overlay so dismiss values are adapter-controlled (F-1/F-3)
            # InterruptOverlay.BINDINGS escape(priority=True) handles Escape when the
            # overlay has focus; this block catches Escape when overlay is visible but
            # unfocused (e.g. after Tab moves to the diff panel).
            ov = self._get_interrupt_overlay()
            if ov is not None and ov.has_class("--visible"):
                ov.dismiss_current("__cancel__")
                event.prevent_default()
                return

            if self.app.agent_running and hasattr(self.app.cli, "agent") and self.app.cli.agent:
                self.app._interrupt_source = "esc"
                self.app.cli.agent.interrupt()
                try:
                    _out = self.app.query_one(OutputPanel)
                    _out.flush_live()
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass
                try:
                    panel = self.app.query_one(OutputPanel)
                    msg = panel.current_message
                    if msg is not None:
                        rl = msg.response_log
                        rl.write(
                            Text.from_markup("[bold red]⚡ Interrupting...[/bold red]")
                        )
                        if rl._deferred_renders:
                            self.app.call_after_refresh(msg.refresh, layout=True)
                except NoMatches:  # il-ex-1-exempt: swallow
                    self.app.log.warning("interrupt feedback: OutputPanel not available")
                except Exception as exc:  # il-ex-1-exempt: self.app.log.warning with exc_info=True logged above
                    self.app.log.warning("interrupt feedback failed: %s", exc, exc_info=True)
                event.prevent_default()
                return

            no_overlay = all(
                getattr(self.app, a) is None
                for a in ("approval_state", "clarify_state", "sudo_state", "secret_state")
            )
            if no_overlay and not self.app.agent_running:
                _inp_value = ""
                try:
                    _inp = self.app.query_one("#input-area")
                    _inp_value = getattr(_inp, "value", "") or ""
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass
                if not _inp_value:
                    self.app.browse_mode = True
                    event.prevent_default()
                    return

        # --- c: copy usage stats when UsageOverlay is visible ---
        if key == "c":
            try:
                _uov = self.app.query_one(UsageOverlay)
                if _uov.has_class("--visible"):
                    _uov._do_copy()
                    event.prevent_default()
                    return
            except NoMatches:  # il-ex-1-exempt: swallow
                pass

        # --- J/K: focus next/prev ToolPanel (Phase 3 panel nav) ---
        if key == "J":
            self.app._svc_browse.focus_tool_panel(+1)
            event.prevent_default()
            return
        elif key == "K":
            self.app._svc_browse.focus_tool_panel(-1)
            event.prevent_default()
            return

        # --- D1: Ctrl+Shift+Arrow — cycle overlay through 9 named grid positions ---
        if key in ("ctrl+shift+up", "ctrl+shift+down", "ctrl+shift+left", "ctrl+shift+right"):
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO, _POS_TO_RC, _POS_GRID, AnimConfigPanel as _ACP
                ov = self.app.query_one(_DO)
                if not ov.has_class("-visible") or isinstance(self.app.screen, _ACP):
                    pass
                else:
                    col, row = _POS_TO_RC.get(ov.position, (1, 1))
                    if key == "ctrl+shift+right":
                        col = (col + 1) % 3
                    elif key == "ctrl+shift+left":
                        col = (col - 1) % 3
                    elif key == "ctrl+shift+down":
                        row = (row + 1) % 3
                    elif key == "ctrl+shift+up":
                        row = (row - 1) % 3
                    new_pos = _POS_GRID[row][col]
                    ov.position = new_pos
                    self.app._svc_commands.persist_anim_config({"position": new_pos})
                    self.app._flash_hint(f"Overlay → {new_pos}", 1.5)  # il-glyph-exempt: pre-DSR literal
            except Exception:  # il-ex-1-exempt: persistence
                _log.debug("dispatch_key: overlay position persist failed", exc_info=True)
            event.stop()
            return

        # --- Browse mode key handling ---
        if self.app.browse_mode:
            from hermes_cli.tui.tool_blocks import ToolHeader as _TH
            headers = list(self.app.query(_TH))
            total = max(1, len(headers))

            if key == "tab":
                self.app.browse_index = (self.app.browse_index + 1) % total
                event.prevent_default()
                return
            elif key == "shift+tab":
                self.app.browse_index = (self.app.browse_index - 1) % total
                event.prevent_default()
                return
            elif key == "enter":
                focused = self.app.focused
                if focused is not None:
                    try:
                        from hermes_cli.tui.tool_group import ToolGroup as _TG
                        if isinstance(focused, _TG):
                            focused.collapsed = not focused.collapsed
                            if not focused.collapsed:
                                focused.focus_first_child()
                            event.prevent_default()
                            return
                    except NoMatches:  # il-ex-1-exempt: swallow
                        # Widget not found — skip navigation (expected mid-animation)
                        pass
                    except Exception:
                        _log.debug("dispatch_key (%s): navigation call failed", key, exc_info=True)
                if headers:
                    idx = self.app.browse_index % len(headers)
                    parent = headers[idx].parent
                    if hasattr(parent, "toggle"):
                        parent.toggle()
                event.prevent_default()
                return
            elif key == "c":
                if headers:
                    idx = self.app.browse_index % len(headers)
                    h = headers[idx]
                    parent = h.parent
                    if hasattr(parent, "copy_content"):
                        self.app.ctx.copy_code_block(parent)
                    h.flash_copy()
                event.prevent_default()
                return
            elif key == "a":
                from hermes_cli.tui.tool_panel import ToolPanel as _TP
                for panel in self.app.query(_TP):
                    if panel.collapsed:
                        panel.action_toggle_collapse()
                event.prevent_default()
                return
            elif key == "A":
                from hermes_cli.tui.tool_panel import ToolPanel as _TP
                for panel in self.app.query(_TP):
                    if not panel.collapsed:
                        panel.action_toggle_collapse()
                event.prevent_default()
                return
            elif key == "escape":
                focused = self.app.focused
                if focused is not None:
                    try:
                        from hermes_cli.tui.tool_group import ToolGroup as _TG, GroupBody as _GB
                        parent = getattr(focused, "parent", None)
                        if isinstance(parent, _GB):
                            grandparent = getattr(parent, "parent", None)
                            if isinstance(grandparent, _TG):
                                grandparent.focus()
                                event.prevent_default()
                                return
                    except NoMatches:  # il-ex-1-exempt: swallow
                        # Widget not found — skip navigation (expected mid-animation)
                        pass
                    except Exception:
                        _log.debug("dispatch_key (%s): navigation call failed", key, exc_info=True)
                self.app.browse_mode = False
                event.prevent_default()
                return
            elif key == "]":
                self.app._svc_browse.jump_anchor(+1)
                event.prevent_default()
                return
            elif key == "[":
                self.app._svc_browse.jump_anchor(-1)
                event.prevent_default()
                return
            elif key == "}":
                self.app._svc_browse.jump_anchor(+1, BrowseAnchorType.CODE_BLOCK)
                event.prevent_default()
                return
            elif key == "{":
                self.app._svc_browse.jump_anchor(-1, BrowseAnchorType.CODE_BLOCK)
                event.prevent_default()
                return
            elif key == "alt+down":
                self.app.action_jump_turn_next()
                event.prevent_default()
                return
            elif key == "alt+up":
                self.app.action_jump_turn_prev()
                event.prevent_default()
                return
            elif key == "m":
                self.app._svc_browse.jump_anchor(+1, BrowseAnchorType.MEDIA)
                event.prevent_default()
                return
            elif key == "M":
                self.app._svc_browse.jump_anchor(-1, BrowseAnchorType.MEDIA)
                event.prevent_default()
                return
            elif key in ("backslash", "pipe"):
                self.app.call_later(self.app.action_toggle_minimap)
                event.prevent_default()
                return
            elif key == "T":
                self.app._svc_commands.open_tools_overlay()
                event.prevent_default()
                return
            elif event.character is not None:
                self.app.browse_mode = False
                try:
                    inp = self.app.query_one("#input-area")
                    if hasattr(inp, "insert_text"):
                        inp.insert_text(event.character)
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass
                event.prevent_default()
                return

        # --- F9: toggle PlanPanel collapsed state ---
        if key == "f9":
            self.app.plan_panel_collapsed = not self.app.plan_panel_collapsed
            event.prevent_default()
            return

        # Overlay key handling — route through InterruptOverlay for clarify /
        # approval (the 2 kinds that present choice rows).
        from hermes_cli.tui.overlays import InterruptKind, InterruptOverlay
        try:
            io = self.app.query_one(InterruptOverlay)
        except NoMatches:  # il-ex-1-exempt: swallow
            io = None
        if io is not None and io._current_payload is not None \
                and io._current_payload.kind in (InterruptKind.CLARIFY, InterruptKind.APPROVAL):
            payload = io._current_payload
            # Approval diff-panel scroll + Tab focus cycling.
            if payload.kind == InterruptKind.APPROVAL:
                try:
                    diff_log = io.query_one(
                        "CopyableRichLog#approval-diff", CopyableRichLog
                    )
                    if diff_log.display and diff_log.has_focus:
                        if key == "up":
                            diff_log.scroll_up()
                            event.stop()
                            return
                        if key == "down":
                            diff_log.scroll_down()
                            event.stop()
                            return
                    if key == "tab" and diff_log.display:
                        if diff_log.has_focus:
                            io.focus()
                        else:
                            diff_log.focus()
                        event.stop()
                        return
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass

            if key == "up":
                io.select_choice(-1)
                event.prevent_default()
                return
            if key == "down":
                io.select_choice(1)
                event.prevent_default()
                return
            if key == "enter":
                io.confirm_choice()
                event.prevent_default()
                return

    def dispatch_input_submitted(self, event: Any) -> None:
        """Handle input submission from HermesInput.

        When agent is running: Enter queues the message without interrupting
        (except /steer, which interrupts then queues).  A send-now submit
        (``event.interrupt`` is True: Ctrl+Enter or Ctrl+S) interrupts first,
        then queues the message.
        """
        if not self.app._svc_transcript.permit_input(event.value):
            return
        # One-shot: flush any deferred startup postamble before first real turn.
        try:
            cli = self.app.cli
            if getattr(cli, "_postamble_pending", False):
                cli._postamble_pending = False
                cli._show_banner_postamble()
        except Exception:
            _log.debug("dispatch_input_submitted: postamble flush failed", exc_info=True)

        from hermes_cli.tui.widgets import ThinkingWidget
        text = event.value

        # --- bash passthrough: "!cmd" prefix ---
        # CMO5-5: bash early-return must happen BEFORE ASSIST-clear so that
        # bash-mode text is never mishandled as a slash command teardown.
        if isinstance(text, str) and text.lstrip().startswith("!"):
            if self.app.agent_running:
                self.app._flash_hint("Agent running — finish or interrupt first", 2.5)
                return
            if self.app._svc_bash.is_running:
                self.app._flash_hint("Command running — Ctrl+C to kill", 2.5)
                return
            cmd = text.lstrip()[1:].strip()
            if not cmd:
                self.app._flash_hint("Empty bash command", 2.0)
                return
            self.app._svc_bash.run(cmd)
            return

        # Unconditionally clear ASSIST state on every submit path (CC-12).
        # CMO5-5: placed AFTER bash early-return so bash-mode bypass is clean.
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from hermes_cli.tui.input._assist import AssistKind
            _inp = self.app.query_one(_HI)
            _inp._resolve_assist(AssistKind.NONE)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

        if isinstance(text, str) and self.app._svc_commands.handle_tui_command(text):
            return

        if isinstance(text, str) and text.startswith("/"):
            try:
                from hermes_cli.tui.input.widget import HermesInput as _HI
                inp = self.app.query_one(_HI)
            except Exception:  # il-ex-1-exempt: transient_dom; inp=None degrades gracefully during startup race
                _log.debug("dispatch_input_submitted: slash-cmd input query failed", exc_info=True)
                inp = None
            is_valid, err_msg = _is_known_slash_command(text, inp) if inp is not None else (True, None)
            if not is_valid:
                # WIRE-UNK-D: registered-but-unwired distinction takes precedence
                # over did-you-mean. Fires only on this typed-dispatch path; scrim
                # invocations bypass dispatch_input_submitted by design.
                from hermes_cli.tui.services._slash_oracle import is_in_canonical_registry
                from hermes_cli.tui.services._slash_suggest import suggest_for_prefix
                token = text.split()[0]
                bare = token.lstrip("/")
                if is_in_canonical_registry(bare):
                    self.app._flash_hint(
                        f"{token} is registered but not yet wired in this TUI surface",
                        3.0,
                    )
                    return
                # WIRE-UNK-C: did-you-mean fallback for genuine typos.
                hint = suggest_for_prefix(text, inp)
                suffix = f" — did you mean: {hint}?" if hint else "  (F1 for help)"
                self.app._flash_hint(f"{err_msg}{suffix}", 3.0)
                return

        if isinstance(text, str) and text.startswith("$"):
            name = text.lstrip("$").split()[0].lower() if len(text) > 1 else ""
            if not name or name not in _get_known_skills():
                from hermes_cli.tui.services._slash_suggest import suggest_for_prefix
                try:
                    from hermes_cli.tui.input.widget import HermesInput as _HI2
                    _inp_for_suggest = self.app.query_one(_HI2)
                except Exception:  # il-ex-1-exempt: transient_dom; inp may be unavailable during startup race
                    _log.debug("dispatch_input_submitted: skill suggest input query failed", exc_info=True)
                    _inp_for_suggest = None
                hint = suggest_for_prefix(text, _inp_for_suggest)
                suffix = f" — did you mean: {hint}?" if hint else "  (type $ to open picker)"
                self.app._flash_hint(f"Unknown skill: ${name}{suffix}", 3.0)
                return

        images = list(self.app.attached_images)
        if images:
            self.app._svc_watchers.clear_attached_images()
            payload = (text, images)
        else:
            payload = text

        if self.app.agent_running and text:
            _cmd = text.lstrip("/").split()[0].lower() if text.startswith("/") else ""
            if getattr(event, "interrupt", False) is not True and _cmd != "steer":
                if hasattr(self.app.cli, "_pending_input"):
                    if not text.startswith("/"):
                        self.app._flash_hint("Queued — Ctrl+Enter or Ctrl+S to send now", 2.0)
                    self.app.cli._pending_input.put(payload)
                return
            try:
                self.app.query_one(ThinkingWidget).activate()
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            if hasattr(self.app.cli, "agent") and self.app.cli.agent:
                self.app._interrupt_source = "resubmit"
                self.app.cli.agent.interrupt()
            if hasattr(self.app.cli, "_pending_input"):
                self.app.cli._pending_input.put(payload)
            return

        # Slash commands go to process_command (not chat()), so they don't go
        # through the agent turn lifecycle — no flush_live, no deactivate.
        # Activating ThinkingWidget for them causes it to get permanently stuck.
        _is_slash = isinstance(text, str) and text.startswith("/")
        if not _is_slash:
            try:
                self.app.query_one(ThinkingWidget).activate()
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
        # Reset per-turn plan/budget state before starting a new agent turn.
        if not _is_slash and hasattr(self.app, "cli") and self.app.cli is not None:
            try:
                self.app.cli._reset_turn_state()
            except Exception:
                _log.debug("dispatch_input_submitted: _reset_turn_state failed", exc_info=True)
        if hasattr(self.app, "cli") and self.app.cli is not None:
            if hasattr(self.app.cli, "_pending_input"):
                self.app.cli._pending_input.put(payload)
