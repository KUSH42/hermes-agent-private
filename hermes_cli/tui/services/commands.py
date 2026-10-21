"""Slash command dispatch, undo/rollback, anim commands service extracted from _app_commands.py."""
from __future__ import annotations

import asyncio
import io
import logging
import queue
import re
import time as _time
from typing import TYPE_CHECKING, Any, Callable

from rich.console import Console as _RichConsole
from textual.css.query import NoMatches

from hermes_cli.tui.state import UndoOverlayState

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

from .base import AppService
from .feedback import WARN as _WARN
from ._thread_utils import safe_call_from_thread

_log = logging.getLogger(__name__)

# WIRE-SKL-4: install-worker output sentinels.
# NB: spec described `[bold red]…:` / `[bold green]Installed:` markers, but Rich
# Console with force_terminal=False strips markup when rendering to a StringIO
# (verified locally). The plain rendered prefixes are still unambiguous against
# the do_install (hermes_cli/skills_hub.py:432-650) emission set: only success
# uses "Installed:"; failure paths use "Error:", "Installation blocked:",
# "Cannot install from URL:", "Invalid --name:". We scan the plain buffer.
_INSTALL_SUCCESS_MARKER = "Installed:"
# MED-2: yellow "already installed" path emits no Installed: sentinel and no
# failure prefix.
_INSTALL_ALREADY_MARKER = "already installed"
# Capture first failure-prefixed line for failure detail.
_INSTALL_FAILURE_LINE_RE = re.compile(
    r"^(?P<kind>Error|Installation blocked|Cannot install from URL|Invalid --name):"
)


class CommandsService(AppService):
    """
    Slash command dispatch, animation config, and undo/retry/rollback sequences.
    Migrated from _CommandsMixin in _app_commands.py.

    Methods:
      handle_tui_command      — was _handle_tui_command
      handle_clear_tui        — was _handle_clear_tui (async, called via @work adapter)
      has_rollback_checkpoint — was _has_rollback_checkpoint
      open_tools_overlay      — was _open_tools_overlay
      handle_layout_command   — was _handle_layout_command
      open_anim_config        — was _open_anim_config
      persist_anim_config     — was _persist_anim_config
      update_anim_hint        — was _update_anim_hint
      handle_anim_command     — was _handle_anim_command
      try_auto_title          — was _try_auto_title
      toggle_drawbraille_overlay — was _toggle_drawbraille_overlay
      initiate_undo           — was _initiate_undo
      run_undo_sequence       — was _run_undo_sequence (async, called via @work adapter)
      initiate_retry          — was _initiate_retry
      initiate_rollback       — was _initiate_rollback
      run_rollback_sequence   — was _run_rollback_sequence (async, called via @work adapter)
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        # THR2-7: track preview-revert timers so teardown() can cancel them
        self._revert_timers: list[Any] = []

    def teardown(self) -> None:
        """Cancel any active revert timers on service teardown."""
        # Callbacks guard with `if getattr(app, "_unmounting", False): return` at
        # L546 so they won't call .remove() after teardown begins; safe to iterate.
        for _t in self._revert_timers:
            try:
                _t.stop()
            except Exception:  # il-ex-1-exempt: best-effort Exception from timer stop; timer already expired or cancelled, teardown continues safely
                pass
        self._revert_timers = []

    def _confirm_destructive(self, command: str, detail: str, proceed: Callable[[], None]) -> None:
        """Confirm before destruction unless config, empty history, or missing UI bypasses it."""
        from cli import load_cli_config, save_config_value
        from hermes_cli.config import DEFAULT_CONFIG
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        from hermes_cli.tui.overlays import InterruptKind, InterruptOverlay
        # il-arc-3-exempt: SC-2 uses the overlay-owned queue limit to prevent prompt eviction; do not copy it.
        from hermes_cli.tui.overlays.interrupt import _MAX_QUEUE_DEPTH
        from hermes_cli.tui.overlays._adapters import make_slash_confirm_payload

        app = self.app
        required = True
        try:
            cfg = load_cli_config()
            if not isinstance(cfg, dict) or not isinstance(cfg.get("approvals", {}), dict):
                raise TypeError("approvals config must be a mapping")
            required = bool(cfg.get("approvals", {}).get(
                "destructive_slash_confirm", DEFAULT_CONFIG["approvals"]["destructive_slash_confirm"]
            ))
        except Exception:
            _log.warning("Could not read destructive slash confirmation config", exc_info=True)
        if not required or not app.query(MessagePanel):
            proceed()
            return
        try:
            ov = app.query_one(InterruptOverlay)
        except NoMatches:
            _log.warning("Destructive slash confirmation overlay is missing", exc_info=True)
            proceed()
            return
        if ov.current_kind == InterruptKind.SLASH_CONFIRM or any(
            payload.kind == InterruptKind.SLASH_CONFIRM for payload in ov._queue
        ):
            app._flash_hint("A confirmation is already open", 2.0)
            return
        if len(ov._queue) >= _MAX_QUEUE_DEPTH:
            app._flash_hint("Too many pending prompts", 2.0)
            return

        def on_resolve(value: str) -> None:
            if value in ("once", "always"):
                if value == "always" and not save_config_value("approvals.destructive_slash_confirm", False):
                    app._flash_hint("Could not save the opt-out; proceeding once", 3.0, level=_WARN)
                proceed()
            else:
                app._flash_hint(f"/{command} cancelled", 2.0)

        ov.present(make_slash_confirm_payload(command, detail, on_resolve), replace=False)

    def handle_tui_command(self, text: str) -> bool:
        """Intercept TUI-specific slash commands before agent sees them.

        Returns True if handled here; False to forward to agent.
        """
        from hermes_cli.tui._composer_shared import _normalize_slash_key
        app = self.app
        # B7 (Spec 38) / CMO5-3: normalise the entire command line so
        # /Undo, /UNDO and /undo all match the same dispatch entry. The first
        # token (the command keyword) is lowercased; trailing args are kept as-is
        # so paths and other case-sensitive payloads are not mangled.
        _raw = text.strip()
        if _raw.startswith("/"):
            from hermes_cli.tui.services._slash_parse import parse_slash_command as _psc
            _cmd, _args = _psc(_raw, flash_fn=app._flash_hint)
            head = _normalize_slash_key(f"/{_cmd}") if _cmd else _raw
            stripped = head if not _args else f"{head} {' '.join(_args)}"
        else:
            stripped = _raw
        if stripped == "/undo":
            self.initiate_undo()
            return True
        if stripped == "/retry":
            self.initiate_retry()
            return True
        if re.match(r"^/rollback(?:\s+\d+)?$", stripped):
            self.initiate_rollback(stripped)
            return True
        if stripped == "/density":
            app.action_toggle_density()
            return True
        if stripped == "/density auto-mini":
            app.action_enable_auto_mini()
            return True
        if stripped in ("/density full", "/density compact"):
            app._disable_auto_mini()
            if stripped == "/density full":
                app.compact = False
                app._compact_manual = None
                app._flash_hint("Full density", 1.5)
            else:
                app.compact = True
                app._compact_manual = True
                app._flash_hint("Compact ON", 1.5)
            return True
        if stripped.startswith("/anim"):
            self.handle_anim_command(stripped)
            return True
        if stripped == "/workspace":
            app.action_toggle_workspace()
            return True
        if stripped == "/sessions":
            app.action_open_sessions()
            return True
        # WIRE-13b: /gquota — Google Code Assist quota overlay
        if stripped == "/gquota":
            from hermes_cli.tui.overlays import GQuotaOverlay as _GQO
            try:
                app.query_one(_GQO).open_overlay()
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/gquota: GQuotaOverlay not mounted")
            return True
        if stripped.startswith("/gquota "):
            app._flash_hint("/gquota takes no arguments", 1.5)
            return True
        # WIRE-6: /curator overlay + delegated mutations
        if stripped == "/curator" or stripped.startswith("/curator "):
            parts = stripped.split(None, 2)
            sub = parts[1].lower() if len(parts) >= 2 else ""
            rest = parts[2] if len(parts) >= 3 else ""
            self._handle_curator(sub, rest)
            return True
        # WIRE-5: /kanban overlay (list + show) + delegated mutations
        if stripped == "/kanban" or stripped.startswith("/kanban "):
            self._handle_kanban(stripped)
            return True
        if stripped == "/tools":
            self.open_tools_overlay()
            return True

        # WIRE-4: /cron — overlay + per-job slash dispatch + delegated add/edit
        if stripped == "/cron" or stripped.startswith("/cron "):
            if self._handle_cron(stripped):
                return True

        # WIRE-11-SLASH-ENTRY: /paste opens PastePreviewModal unconditionally.
        if stripped == "/paste":
            def _on_clipboard_text(text: str) -> None:
                if not text:
                    app._flash_hint("clipboard empty", 1.5)
                    return
                app._svc_context._paste_text_into_input(text, force_preview=True)
            app._svc_clipboard.read_text(_on_clipboard_text)
            return True

        # WIRE-12-SLASH-ENTRY: /errors opens ErrorDetailModal (or flashes if empty).
        if stripped == "/errors":
            history = list(getattr(app, "_flash_history", []) or [])
            if not history:
                app._flash_hint("no errors recorded", 1.5)
                return True
            from hermes_cli.tui.overlays.error_detail import ErrorDetailModal
            app.push_screen(ErrorDetailModal(history))
            return True

        # --- WIRE-SKL-1/2/3/4: /skills slash entry ---
        if stripped == "/skills" or stripped.startswith("/skills "):
            # MED-1: lower-case the subcommand token; preserve args case verbatim
            parts = stripped.split(None, 2)
            sub = parts[1].lower() if len(parts) >= 2 else ""
            # MED-1 (pass 2): `rest` retains original case so "search Auth"
            # filters by "Auth"; only parts[1] is lowercased.
            rest = parts[2] if len(parts) >= 3 else ""
            if sub == "" or sub == "browse":
                app._open_skill_picker(seed_filter="", trigger_source="slash")
                return True
            if sub == "search":
                query = rest.strip()
                if not query:
                    app._flash_hint("Usage: /skills search <query>", 2.0, level=_WARN)
                    return True
                app._open_skill_picker(seed_filter=query, trigger_source="slash")
                return True
            if sub == "inspect":
                name = rest.strip()
                if name.startswith("$"):  # MED-6: strip optional leading $
                    name = name[1:].strip()
                if not name:
                    app._flash_hint("Usage: /skills inspect <name>", 2.0, level=_WARN)
                    return True
                app._open_skill_picker(seed_filter=name, trigger_source="slash", focus_name=name)
                return True
            if sub == "install":
                name = rest.strip()
                if name.startswith("$"):  # MED-6: strip optional leading $
                    name = name[1:].strip()
                if not name:
                    app._flash_hint("Usage: /skills install <name>", 2.0, level=_WARN)
                    return True
                app._flash_hint(f"Installing skill: {name}…", 2.0)
                # MED-4: exclusive=True on group skills_install serialises rapid
                # repeat invocations (HubLockFile is registry state, not a mutex).
                app.run_worker(
                    lambda: self._install_skill_worker(name),  # il-w1: forwards to worker method that wraps do_install in try/except and marshals errors via flash
                    thread=True,
                    group="skills_install",
                    exclusive=True,
                )
                return True
            # Unknown subcommand falls through to flash; no agent-forward.
            app._flash_hint(f"Unknown /skills subcommand: {sub}", 2.0, level=_WARN)
            return True

        # WIRE-2: /mcp opens MCPPickerOverlay; subcommands flash hint
        if stripped == "/mcp":
            self.open_mcp_picker()
            return True
        if stripped.startswith("/mcp "):
            args = stripped[len("/mcp "):].strip().split()
            self.handle_mcp_subcommand(args)
            return True

        # WIRE-2: /reload-mcp + alias /reload_mcp dispatch to cli._reload_mcp
        if stripped in ("/reload-mcp", "/reload_mcp"):
            self.handle_reload_mcp()
            return True

        if stripped.split(maxsplit=1)[0] in ("/markdown", "/md"):
            self.handle_markdown_command(stripped.partition(" ")[2].strip())
            return True

        if stripped.startswith("/layout"):
            args = stripped[len("/layout"):].strip()
            self.handle_layout_command(args)
            return True

        # --- Overlay commands ---
        from hermes_cli.tui.overlays import (
            CommandsOverlay, ConfigOverlay, HelpOverlay, UsageOverlay,
        )

        if stripped == "/help":
            # WIRE-9 MED-3: no-op if already visible — preserves filter state.
            try:
                overlay = app.query_one(HelpOverlay)
                if overlay.has_class("--visible"):
                    return True
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query
                pass
            app.ctx.dismiss_all_info_overlays()
            try:
                app.query_one(HelpOverlay).show_overlay()
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return True

        if stripped == "/usage":
            agent = getattr(app.cli, "agent", None)
            if agent is None:
                app._flash_hint("No active agent — send a message first", 2.0, level=_WARN)
                return True
            app.ctx.dismiss_all_info_overlays()
            try:
                overlay = app.query_one(UsageOverlay)
                overlay.refresh_data(agent)
                overlay.show_overlay()  # registers in the modal stack so Esc dismisses
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return True

        if stripped == "/commands":
            app.ctx.dismiss_all_info_overlays()
            try:
                app.query_one(CommandsOverlay).show_overlay()
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return True

        _cmd_parts = stripped.split()
        # SS-10: /model <args> inline switch — must check before _TAB_FOR_CMD
        # Pass the full args string so --provider flags are preserved.
        if len(_cmd_parts) >= 2 and _cmd_parts[0] == "/model":
            full_args = stripped[len("/model "):].strip()
            # For "same model, no provider change" early-exit, only compare base model name
            model_part = full_args.split("--")[0].strip()
            current = str(getattr(app, "active_model", None) or getattr(app, "status_model", "") or "")
            if model_part == current and "--provider" not in full_args:
                app._flash_hint(f"[dim]Already on {model_part}; no change.[/dim]", 2.0)
                return True
            return False  # let CLI pipeline execute the switch and flash its own result

        _TAB_FOR_CMD = {
            "/model":     "model",
            "/verbose":   "verbose",
            "/yolo":      "yolo",
            "/reasoning": "reasoning",
            "/effort":    "reasoning",
            "/skin":      "skin",
            "/syntax":    "syntax",
        }
        if stripped in _TAB_FOR_CMD:
            app.ctx.dismiss_all_info_overlays()
            try:
                overlay = app.query_one(ConfigOverlay)
                # refresh_data sets _last_cli before show_overlay calls _refresh_active_tab
                overlay.refresh_data(app.cli)
                overlay.show_overlay(tab=_TAB_FOR_CMD[stripped])
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return True

        # --- Flash + animation commands ---

        if stripped == "/dismiss":
            from hermes_cli.banner import write_banner_ack, _session_update_behind
            if _session_update_behind > 0:
                write_banner_ack(_session_update_behind)
                app._flash_hint("✓  Update banner dismissed", 2.0)  # il-glyph-exempt: pre-DSR literal
            else:
                app._flash_hint("ℹ  No update banner is active", 2.0)  # il-glyph-exempt: pre-DSR literal
            return True

        if stripped == "/clear":
            def proceed_clear() -> None:
                if not app._clear_animation_in_progress:
                    app._clear_animation_in_progress = True
                    try:
                        app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
                    except Exception:
                        _log.warning("handle_clear_command: failed to schedule worker; resetting guard", exc_info=True)
                        app._clear_animation_in_progress = False
            self._confirm_destructive(
                "clear", "Clears the screen and starts a new session. The conversation is lost.", proceed_clear
            )
            return True

        cmd_parts = stripped.split()
        if cmd_parts and cmd_parts[0] == "/schedule":
            if len(cmd_parts) < 2:
                app._flash_hint(
                    "ℹ  Tell the agent what to schedule, e.g. /schedule check logs every hour",  # il-glyph-exempt: pre-DSR literal
                    3.0,
                )
                return True
            app._flash_hint("📅  Scheduling request sent to agent…", 2.0)
            return False

        from hermes_cli.commands import resolve_command
        command_def = resolve_command(cmd_parts[0]) if cmd_parts else None
        if command_def is not None and command_def.name == "new":
            def proceed_new() -> None:
                if not hasattr(app.cli, "_pending_input"):
                    _log.warning("/new unavailable: CLI has no pending input queue")
                    app._flash_hint("/new unavailable", 2.0)
                    return
                app.cli._pending_input.put(text)
                app._flash_hint("✨  New session started", 2.0)
            self._confirm_destructive(
                cmd_parts[0].lstrip("/"),
                "Starts a new session. The current conversation is lost.", proceed_new,
            )
            return True

        # WIRE-1A-TITLE: /title persists to SessionDB + updates statusbar
        if cmd_parts and cmd_parts[0] == "/title":
            if len(cmd_parts) <= 1:
                app._flash_hint("Usage: /title <name>", 2.0, level=_WARN)
                return True
            new_title = " ".join(cmd_parts[1:]).strip()
            if not new_title:
                app._flash_hint("Usage: /title <name>", 2.0, level=_WARN)
                return True
            svc_sessions = getattr(app, "_svc_sessions", None)
            session_id = svc_sessions.get_active_session_id() if svc_sessions is not None else None
            if not session_id:
                app._flash_hint("No active session to title", 2.0, level=_WARN)
                return True
            self._dispatch_title_worker(session_id, new_title)
            return True

        # WIRE-1A-WHOAMI: /whoami and /profile flash active profile summary
        if stripped in ("/whoami", "/profile"):
            self._handle_whoami()
            return True

        # WIRE-1A-AGENTS: /agents (alias /tasks) flash bash count + placeholder
        if stripped in ("/agents", "/tasks"):
            svc_bash = getattr(app, "_svc_bash", None)
            bash_running = 1 if bool(getattr(svc_bash, "is_running", False)) else 0
            app._flash_hint(
                f"Bash: {bash_running} active  •  Sub-agents / queue: not tracked "
                f"in TUI yet (see logs for agent activity).",
                4.0,
            )
            return True

        # WIRE-1A-INSIGHTS: /insights [days] — worker thread DB read, flash summary
        if stripped == "/insights" or stripped.startswith("/insights "):
            parts = stripped.split()
            try:
                days = int(parts[1]) if len(parts) > 1 else 7
            except ValueError:  # il-ex-1-exempt: swallow ValueError from non-integer days arg; usage hint flashed, command returns early without scheduling worker
                app._flash_hint("Usage: /insights [days]", 2.0, level=_WARN)
                return True
            self._dispatch_insights_worker(days)
            return True

        # WIRE-1A-HISTORY: /history opens HistorySearchOverlay (toggle)
        if stripped == "/history":
            app.action_open_history_search()
            return True

        # WIRE-1A-SAVE: /save flashes pointer to /rollback + /snapshot (no in-TUI save backend)
        if stripped == "/save":
            app._flash_hint(
                "Sessions auto-save every turn. Use /rollback for filesystem checkpoints "
                "or /snapshot to snapshot config/state.",
                4.0,
            )
            return True

        # WIRE-1A-HANDOFF: /handoff warns gateway-only
        if stripped == "/handoff" or stripped.startswith("/handoff "):
            app._flash_hint(
                "Handoff is CLI-only — exit TUI and run `hermes /handoff <platform>`.",
                4.0,
                level=_WARN,
            )
            return True

        # WIRE-1A-BRANCH: /branch (alias /fork) opens new-session overlay
        if stripped in ("/branch", "/fork") or stripped.startswith(("/branch ", "/fork ")):
            parts = stripped.split(maxsplit=1)
            arg = parts[1].strip() if len(parts) > 1 else ""
            svc_sessions = getattr(app, "_svc_sessions", None)
            if svc_sessions is not None:
                svc_sessions.open_new_session_overlay()
            if arg:
                # MED-4: surface that the arg was dropped; overlay does not accept prefill in WIRE-1A scope
                app._flash_hint(
                    f"Branch name '{arg}' ignored — type it in the overlay",
                    3.0, level=_WARN,
                )
            else:
                app._flash_hint(
                    "Opening new-session overlay — pick branch + base", 2.0,
                )
            return True

        if cmd_parts and cmd_parts[0] == "/stop":
            app._flash_hint("⏹  Stopping processes…", 1.5)
            return False

        # WIRE-1C-VOICE: flash acknowledgement; CLI pipeline is single writer
        # for app.voice_mode (do not mutate the reactive here — would race the
        # watcher). Returns False to forward to CLI dispatch.
        if cmd_parts and cmd_parts[0] == "/voice":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            if sub == "on":
                app._flash_hint("Voice mode ON", 1.5)
            elif sub == "off":
                app._flash_hint("Voice mode OFF", 1.5)
            elif sub == "status":
                app._flash_hint(f"Voice: {'on' if app.voice_mode else 'off'}", 2.0)
            elif sub == "tts":
                app._flash_hint("Toggling TTS…", 1.5)
            elif sub == "":
                app._flash_hint(f"Voice → {'off' if app.voice_mode else 'on'}", 1.5)  # il-glyph-exempt: pre-DSR literal
            return False

        # WIRE-1C-GOAL: ack flash; CLI pipeline owns the agent state.
        if cmd_parts and cmd_parts[0] == "/goal":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            rest = " ".join(cmd_parts[1:]).strip()
            if sub in ("pause", "resume", "clear", "status"):
                app._flash_hint(f"Goal: {sub}", 2.0)
            elif rest:
                app._flash_hint(f"Goal set: {rest[:40]}", 2.5)
            else:
                app._flash_hint("Usage: /goal <text | pause | resume | clear | status>", 2.0, level=_WARN)
            return False

        # WIRE-1C-SUBGOAL: ack flash; CLI pipeline owns subgoal stack.
        if cmd_parts and cmd_parts[0] == "/subgoal":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            if sub == "clear":
                app._flash_hint("Subgoals cleared", 2.0)
            elif sub == "remove" and len(cmd_parts) >= 3:
                app._flash_hint(f"Removing subgoal {cmd_parts[2]}", 2.0)
            elif len(cmd_parts) > 1:
                app._flash_hint(f"Subgoal added: {' '.join(cmd_parts[1:])[:40]}", 2.5)
            else:
                app._flash_hint("Usage: /subgoal <text | remove N | clear>", 2.0, level=_WARN)
            return False

        # WIRE-1C-TOPIC: ack flash; CLI pipeline reads/writes topic.
        if cmd_parts and cmd_parts[0] == "/topic":
            if len(cmd_parts) > 1:
                app._flash_hint(f"Topic: {' '.join(cmd_parts[1:])[:40]}", 2.5)
            else:
                app._flash_hint("Showing topic…", 1.5)
            return False

        # WIRE-1C-STEER: ack flash; agent injects after next tool call.
        if cmd_parts and cmd_parts[0] == "/steer":
            if len(cmd_parts) > 1:
                app._flash_hint("Steering queued — will inject after next tool call", 2.5)
            else:
                app._flash_hint("Usage: /steer <prompt>", 2.0, level=_WARN)
            return False

        # WIRE-1C-BG: /background + /bg + /btw aliases (MED-NORM-1: literal
        # alias dispatch, no canonicalisation).
        if cmd_parts and cmd_parts[0] in ("/background", "/bg", "/btw"):
            if len(cmd_parts) > 1:
                app._flash_hint("Backgrounding prompt…", 2.0)
            else:
                app._flash_hint("Usage: /background <prompt>", 2.0, level=_WARN)
            return False

        # WIRE-1C-BG: /queue + /q aliases.
        if cmd_parts and cmd_parts[0] in ("/queue", "/q"):
            if len(cmd_parts) > 1:
                app._flash_hint("Queued for next turn", 2.0)
            else:
                app._flash_hint("Usage: /queue <prompt>", 2.0, level=_WARN)
            return False

        # WIRE-1C-PERSONALITY: ack flash; CLI pipeline owns persona load.
        if cmd_parts and cmd_parts[0] == "/personality":
            if len(cmd_parts) > 1:
                app._flash_hint(f"Personality: {cmd_parts[1]}", 2.0)
            else:
                app._flash_hint("Usage: /personality <name>", 2.0, level=_WARN)
            return False

        # WIRE-1C-CODEX: /codex-runtime ack flash; CLI pipeline applies it.
        # No-arg path is "status" per codex_runtime_switch.py parse_args("").
        if cmd_parts and cmd_parts[0] == "/codex-runtime":
            if len(cmd_parts) > 1:
                app._flash_hint(f"Codex runtime: {cmd_parts[1]}", 2.0)
            else:
                app._flash_hint("Codex runtime: status", 1.5)
            return False

        # WIRE-1C-STATUSBAR: /statusbar + /sb ack flash.
        if cmd_parts and cmd_parts[0] in ("/statusbar", "/sb"):
            app._flash_hint("Status bar toggled", 1.5)
            return False

        # WIRE-1C-BUSY: /busy ack flash; CLI pipeline owns busy-mode policy.
        if cmd_parts and cmd_parts[0] == "/busy":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            if sub in ("queue", "steer", "interrupt", "status"):
                app._flash_hint(f"Busy-mode: {sub}", 2.0)
            else:
                app._flash_hint("Usage: /busy [queue|steer|interrupt|status]", 2.0, level=_WARN)
            return False

        # WIRE-1C-INDICATOR: /indicator ack flash.
        if cmd_parts and cmd_parts[0] == "/indicator":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            if sub in ("kaomoji", "emoji", "unicode", "ascii"):
                app._flash_hint(f"Indicator: {sub}", 2.0)
            else:
                app._flash_hint("Usage: /indicator [kaomoji|emoji|unicode|ascii]", 2.0, level=_WARN)
            return False

        # WIRE-1C-FOOTER: /footer ack flash.
        if cmd_parts and cmd_parts[0] == "/footer":
            sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
            if sub in ("on", "off", "status"):
                app._flash_hint(f"Footer: {sub}", 2.0)
            else:
                app._flash_hint("Usage: /footer [on|off|status]", 2.0, level=_WARN)
            return False

        # WIRE-1C-EFFECTS: /effects + /easteregg list/named flashes are
        # handled by the WIRE-13/14/15 three-branch block below (already
        # merged at line ~625) — that block owns the no-arg overlay-open path
        # plus the list/named flash paths from this spec. Not duplicated
        # here. Rule-7: WIRE-15 overlay-open semantics retained (more useful
        # UX than the spec's bare usage flash); flash semantics match this
        # spec exactly. See commit body.

        # WIRE-1B-REDRAW: TUI-native repaint; do NOT call cli._force_full_redraw
        # (would push raw escapes through StdoutProxy that Textual swallows).
        if stripped == "/redraw":
            try:
                app.refresh(repaint=True, layout=True)
            except Exception:
                _log.exception("handle_tui_command: /redraw raised")
                app._flash_hint("/redraw failed — see log for details", 2.5, level=_WARN)
            else:
                app._flash_hint("✓ UI redrawn", 1.5)  # il-glyph-exempt: pre-DSR literal
            return True

        # WIRE-1B-SNAPSHOT: dispatch /snapshot + /snap alias (normalised to /snapshot).
        if stripped == "/snapshot" or stripped == "/snap" or stripped.startswith("/snapshot ") or stripped.startswith("/snap "):
            try:
                # Preserve the leading slash to match the classic-CLI cmd_original
                # convention; normalise /snap → /snapshot for the canonical-word parser.
                if stripped == "/snap" or stripped.startswith("/snap "):
                    cmd_original = stripped.replace("/snap", "/snapshot", 1)
                else:
                    cmd_original = stripped
                app.cli._handle_snapshot_command(cmd_original)
            except Exception:
                _log.exception("handle_tui_command: /snapshot raised")
                app._flash_hint("/snapshot failed — see log for details", 2.5, level=_WARN)
            return True

        # WIRE-1B-RELOAD: reload .env vars via hermes_cli.config.reload_env.
        if stripped == "/reload":
            try:
                from hermes_cli.config import reload_env
                count = reload_env()
            except Exception:
                _log.exception("handle_tui_command: /reload raised")
                app._flash_hint("/reload failed — see log for details", 2.5, level=_WARN)
            else:
                app._flash_hint(f"✓ Reloaded .env ({count} var(s))", 2.0)  # il-glyph-exempt: pre-DSR literal
            return True

        # WIRE-1B-RELOAD-SKILLS: long-running skill rescan in worker thread.
        if stripped == "/reload-skills":
            def _do_reload_skills() -> None:
                try:
                    from textual.worker import get_current_worker
                    worker = get_current_worker()
                    app.cli._reload_skills()
                except Exception:
                    _log.exception("handle_tui_command: /reload-skills worker raised")
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "/reload-skills failed — see log for details",
                        2.5, level=_WARN,
                    )
                else:
                    if not worker.is_cancelled:
                        safe_call_from_thread(app, app._flash_hint, "✓ Skills reloaded", 2.0)  # il-glyph-exempt: pre-DSR literal
            app.run_worker(  # il-w1: worker body wraps top-level logic in try/except and marshals errors via safe_call_from_thread
                _do_reload_skills, thread=True, group="reload-skills", exclusive=True,
            )
            app._flash_hint("Reloading skills…", 1.5)
            return True

        # WIRE-1B-COMPRESS: long-running synchronous LLM round-trip → worker thread.
        if stripped == "/compress" or stripped.startswith("/compress "):
            cmd_for_compress = stripped  # leading slash preserved; handler splits on ws
            def _do_compress() -> None:
                try:
                    from textual.worker import get_current_worker
                    worker = get_current_worker()
                    app.cli._manual_compress(cmd_for_compress)
                except Exception:
                    _log.exception("handle_tui_command: /compress worker raised")
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "/compress failed — see log for details",
                        2.5, level=_WARN,
                    )
                else:
                    if not worker.is_cancelled:
                        safe_call_from_thread(app, app._flash_hint, "✓ Context compressed", 2.0)  # il-glyph-exempt: pre-DSR literal
            app.run_worker(  # il-w1: worker body wraps top-level logic in try/except and marshals errors via safe_call_from_thread
                _do_compress, thread=True, group="compress", exclusive=True,
            )
            app._flash_hint("Compressing context…", 1.5)
            return True

        # WIRE-1B-IMAGE: attach an image file via the AttachmentBar pipeline.
        if stripped == "/image" or stripped.startswith("/image "):
            try:
                app.cli._handle_image_command(stripped)
            except Exception:
                _log.exception("handle_tui_command: /image raised")
                app._flash_hint("/image failed — see log for details", 2.5, level=_WARN)
            else:
                app._flash_hint("✓ Image attached", 1.5)  # il-glyph-exempt: pre-DSR literal
            return True

        # WIRE-1B-COPY: copy an assistant turn to the system clipboard.
        if stripped == "/copy" or stripped.startswith("/copy "):
            try:
                app.cli._handle_copy_command(stripped)
            except Exception:
                _log.exception("handle_tui_command: /copy raised")
                app._flash_hint("/copy failed — see log for details", 2.5, level=_WARN)
            else:
                app._flash_hint("✓ Copied to clipboard", 1.5)  # il-glyph-exempt: pre-DSR literal
            return True

        # WIRE-1B-PASTE: SKIPPED — /paste is already owned by WIRE-11
        # (PastePreviewModal at line ~169). Surfaced as a Rule-7 conflict; the
        # spec was reviewed against HEAD 9883fc2c9 (pre-WIRE-11) where /paste
        # was unwired. Spec semantics (clipboard image attach via
        # _handle_paste_command) and WIRE-11 semantics (text paste preview)
        # are incompatible. Image-paste is reachable via /image and via
        # WIRE-11's clipboard-image fallback path; no regression introduced.

        # WIRE-1B-DEBUG: upload support bundle (long-running, network-bound).
        if stripped == "/debug":
            def _do_debug() -> None:
                try:
                    app.cli._handle_debug_command()
                except Exception:
                    _log.exception("handle_tui_command: /debug worker raised")
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "/debug failed — see log for details",
                        2.5, level=_WARN,
                    )
                # Asymmetry vs reload-skills/compress: no success flash — the
                # CLI handler prints the shareable URL via StdoutProxy and a
                # generic "done" flash would draw attention away from it.
            app.run_worker(  # il-w1: worker body wraps top-level logic in try/except and marshals errors via safe_call_from_thread
                _do_debug, thread=True, group="debug", exclusive=True,
            )
            app._flash_hint("Uploading debug bundle…", 2.0)
            return True

        # WIRE-1B-FAST: toggle / status for OpenAI Priority / Anthropic Fast mode.
        if stripped == "/fast" or stripped.startswith("/fast "):
            try:
                app.cli._handle_fast_command(stripped)
            except Exception:
                _log.exception("handle_tui_command: /fast raised")
                app._flash_hint("/fast failed — see log for details", 2.5, level=_WARN)
            return True

        # WIRE-13/14/15: settings / plugins / toolsets / effects + easteregg alias.
        if cmd_parts and cmd_parts[0] == "/config":
            from hermes_cli.tui.overlays import ConfigOverlay as _CO
            try:
                overlay = app.query_one(_CO)
                overlay.show_overlay(tab="settings")
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/config: ConfigOverlay not mounted")
            return True
        if cmd_parts and cmd_parts[0] == "/plugins":
            from hermes_cli.tui.overlays import PluginsOverlay as _PO
            try:
                app.query_one(_PO).show_overlay()
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/plugins: PluginsOverlay not mounted")
            return True
        if cmd_parts and cmd_parts[0] == "/toolsets":
            from hermes_cli.tui.overlays import ToolsetsOverlay as _TSO
            try:
                app.query_one(_TSO).show_overlay()
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/toolsets: ToolsetsOverlay not mounted")
            return True
        if cmd_parts and cmd_parts[0] in ("/effects", "/easteregg"):
            # WIRE-15 owns the no-arg branch; WIRE-1C-EFFECTS owns list/named flashes.
            # Ships full three-branch block per spec HIGH-4 fallback (WIRE-1C not yet merged).
            if len(cmd_parts) > 1 and cmd_parts[1].lower() == "list":
                app._flash_hint("Listing effects…", 1.5)
            elif len(cmd_parts) > 1:
                app._flash_hint(f"Effect: {cmd_parts[1]}", 2.0)
            else:
                from hermes_cli.tui.overlays import EffectsOverlay as _EO
                try:
                    app.query_one(_EO).show_overlay()
                except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                    _log.debug("/effects: EffectsOverlay not mounted")
            return True

        # WIRE-UNK-A: unknown-slash UX is owned by the caller site
        # (services/keys.py:dispatch_input_submitted), which has the cmd
        # name, the widget oracle, and the duration policy. handle_tui_command
        # is purely a TUI-dispatch chokepoint — no flash here on no-match.
        return False

    async def handle_clear_tui(self) -> None:
        """Async body for /clear fade-out animation + session reset.

        The @work adapter on the mixin keeps group='clear' and thread=False.
        """
        app = self.app
        from hermes_cli.tui.widgets import MessagePanel, OutputPanel
        try:
            panels = list(app.query(MessagePanel))
            for p in panels:
                p.styles.animate("opacity", value=0.0, duration=0.3)
            await asyncio.sleep(0.35)
            try:
                gate = getattr(app.cli, "_tool_readiness", None)  # il-gal-exempt: HermesCLI owns readiness outside tui
                if gate is not None:
                    gate.cancel_wait()
                await asyncio.to_thread(app.cli.new_session, silent=True)
            except Exception:
                _log.exception("Clear session reset failed")
                for p in panels:
                    p.styles.animate("opacity", value=1.0, duration=0.0)
                app._flash_hint("Session reset failed. See log for details.", 5.0)
                from hermes_cli.tui.input.widget import HermesInput as _HI
                try:
                    app.query_one(_HI).focus()
                except NoMatches:  # il-ex-1-exempt: composer absent during teardown; reset failure is already logged
                    # The composer can be absent during teardown.
                    pass
                return
            if hasattr(app.cli, "_push_tui_status"):
                app.cli._push_tui_status()
            try:
                op = app.query_one(OutputPanel)
                from textual.widgets import Static as _Static
                op.mount(_Static(
                    "[dim]New session started — type a message to begin[/dim]",
                    classes="--empty-state-hint",
                ))
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            from hermes_cli.tui.widgets.inline_media import InlineImageBar as _IIB
            try:
                app.query_one(_IIB).clear()
            except NoMatches:  # il-ex-1-exempt: swallow
                # InlineImageBar not mounted — correct when image bar is disabled
                pass
            app._flash_hint("✨  Fresh start!", 2.0)
            # W-7 / AT-Z3: restore focus to compose after /clear
            from hermes_cli.tui.input.widget import HermesInput as _HI
            try:
                app.query_one(_HI).focus()
            except NoMatches:  # il-ex-1-exempt: widget not mounted
                pass
        finally:
            app._clear_animation_in_progress = False

    def _install_skill_worker(self, name: str) -> None:
        """WIRE-SKL-4: install a skill via ``hermes_cli.skills_hub.do_install``.

        Runs in a worker thread (network + filesystem). Captures Rich output
        into an in-memory buffer; success is signalled by a ``[bold green]Installed:``
        sentinel in the buffer (do_install returns None on both success and routine
        failure — HIGH-1). Marshals a flash back onto the event loop via
        safe_call_from_thread (IL-CFT-1) and triggers a skill rescan on success.
        """
        app = self.app
        buf = io.StringIO()
        capture = _RichConsole(file=buf, record=True, force_terminal=False)
        crashed_exc: Exception | None = None
        try:
            from hermes_cli.skills_hub import do_install
            do_install(name, console=capture, skip_confirm=True)
        except ImportError:
            # il-ex-1-exempt: optional package — hermes_cli.skills_hub is not always installed in dev envs; flash and exit
            safe_call_from_thread(
                app, app._flash_hint, "Install failed: skills hub unavailable",
                3.0, level=_WARN,
            )
            return
        except Exception as exc:
            _log.exception("WIRE-SKL-4: install worker crashed for %r", name)
            crashed_exc = exc

        output = buf.getvalue()
        success = (_INSTALL_SUCCESS_MARKER in output) and (crashed_exc is None)
        if success:
            safe_call_from_thread(
                app, app._flash_hint, f"Installed {name}", 3.0,
            )
            # Refresh the skill list so the picker picks up the new install.
            try:
                from agent.skill_commands import scan_skill_commands
                scan_skill_commands()
            except Exception:
                _log.warning("WIRE-SKL-4: post-install rescan failed", exc_info=True)
            return

        # MED-2: already-installed-without-force path. Treat as success-with-warning.
        if _INSTALL_ALREADY_MARKER in output and crashed_exc is None:
            safe_call_from_thread(
                app, app._flash_hint,
                f"Skill {name} is already installed (use --force to reinstall)",
                3.0, level=_WARN,
            )
            return

        # Failure path: prefer first red-marker line, then first non-empty,
        # then exception text.
        detail = ""
        for line in output.splitlines():
            stripped_line = line.strip()
            if _INSTALL_FAILURE_LINE_RE.search(stripped_line):
                detail = stripped_line
                break
        if not detail:
            detail = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
        if not detail and crashed_exc is not None:
            detail = str(crashed_exc)
        if not detail:
            detail = "unknown error"
        safe_call_from_thread(
            app, app._flash_hint, f"Install failed: {detail}", 3.0, level=_WARN,
        )

    # --- WIRE-1A: status/info slash helpers ---

    def _handle_whoami(self) -> None:
        """WIRE-1A-WHOAMI: flash active profile + home + model summary.

        Guards `get_active_profile_name()` because it reads
        ``active_profile`` pointer file and may raise OSError, ValueError,
        or a profiles-module ConfigError. Logs with full traceback and
        surfaces a WARN flash — slash command is non-critical UX.
        """
        app = self.app
        try:
            from hermes_cli.profiles import get_active_profile_name
            profile = get_active_profile_name() or "default"
        except Exception as exc:  # il-ex-1-exempt: get_active_profile_name reads the active_profile pointer file and can raise OSError/ValueError/ConfigError; we log with traceback and flash WARN because slash command is non-critical UX
            _log.warning(
                "/whoami: get_active_profile_name failed: %s", exc, exc_info=True
            )
            app._flash_hint(
                "Profile info unavailable — see log", 3.0, level=_WARN,
            )
            return
        try:
            from hermes_constants import display_hermes_home
            home = display_hermes_home()
        except Exception:  # il-ex-1-exempt: display_hermes_home reads HERMES_HOME env + tilde-expansion path resolution and may raise OSError; we log and fall back to placeholder home string because slash command is non-critical UX
            _log.warning("/whoami: display_hermes_home failed", exc_info=True)
            home = "?"
        model = str(
            getattr(app, "active_model", None)
            or getattr(app, "status_model", "")
            or "—"
        )
        app._flash_hint(
            f"Profile: {profile}  •  Home: {home}  •  Model: {model}",
            4.0,
        )

    def _dispatch_insights_worker(self, days: int) -> None:
        """WIRE-1A-INSIGHTS: schedule InsightsEngine.generate on a worker thread."""
        app = self.app

        def _worker() -> None:
            try:
                # MED-3: reuse app.cli._session_db when available so /insights
                # and /title share one connection; only construct fresh when None.
                owns_db = False
                db = getattr(getattr(app, "cli", None), "_session_db", None)
                if db is None:
                    from hermes_state import SessionDB
                    db = SessionDB()
                    owns_db = True
                from agent.insights import InsightsEngine
                try:
                    report = InsightsEngine(db).generate(days=days)
                finally:
                    if owns_db:
                        db.close()
            except Exception:  # il-ex-1-exempt: InsightsEngine.generate may raise OperationalError from sqlite, KeyError from malformed schema rows, or RuntimeError from corrupt manifest; logged with traceback and flashed WARN because slash command is non-critical UX
                _log.warning("/insights: generate failed", exc_info=True)
                safe_call_from_thread(
                    app, app._flash_hint,
                    "Insights unavailable — see log", 3.0, level=_WARN,
                )
                return
            # InsightsEngine.generate() puts headline counts under report["overview"]
            overview = report.get("overview") or {}
            sessions = int(overview.get("total_sessions") or 0)
            messages = int(overview.get("total_messages") or 0)
            tokens = int(overview.get("total_tokens") or 0)
            tool_calls = int(overview.get("total_tool_calls") or 0)
            empty = bool(report.get("empty"))
            if empty or sessions == 0:
                text = f"Last {days}d: no sessions recorded"
            else:
                text = (
                    f"Last {days}d: {sessions} sessions • {messages} messages "
                    f"• {tool_calls} tool calls • {tokens:,} tokens"
                )
            safe_call_from_thread(app, app._flash_hint, text, 5.0)

        app.run_worker(
            _worker,  # il-w1: worker wraps top-level logic in try/except that logs with exc_info=True and marshals errors via safe_call_from_thread
            thread=True,
            group="insights",
        )

    def _dispatch_title_worker(self, session_id: str, new_title: str) -> None:
        """WIRE-1A-TITLE: schedule SessionDB.set_session_title on a worker thread."""
        app = self.app

        def _apply_title_to_statusbar(t: str) -> None:
            # reactive write → triggers statusbar refresh via existing watcher
            app.session_label = t

        def _worker() -> None:
            try:
                db = getattr(getattr(app, "cli", None), "_session_db", None)
                if db is None:
                    # LOW-1: _session_db may not be present during very early startup;
                    # flash a recoverable hint instead of raising (raised exceptions in
                    # @work(thread=True) bodies are silently swallowed by the event loop).
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "Session DB not ready — try again in a moment",
                        2.5, level=_WARN, key="title",
                    )
                    return
                try:
                    ok = bool(db.set_session_title(session_id, new_title))
                except Exception:  # il-ex-1-exempt: set_session_title may raise sqlite OperationalError (DB locked) or IntegrityError (constraint violation); logged with traceback, flashed WARN because slash command is non-critical UX
                    _log.warning("/title: set_session_title failed", exc_info=True)
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "Title save failed — see log", 3.0, level=_WARN, key="title",
                    )
                    return
                if ok:
                    safe_call_from_thread(app, _apply_title_to_statusbar, new_title)
                    safe_call_from_thread(
                        app, app._flash_hint, f"Title: {new_title}", 2.0, key="title",
                    )
                else:
                    safe_call_from_thread(
                        app, app._flash_hint,
                        "Title save failed — db rejected", 3.0, level=_WARN, key="title",
                    )
            except Exception:  # il-ex-1-exempt: defensive outer guard — worker top-level body must not let exceptions escape into the event loop where they are silently swallowed
                _log.warning("/title: worker crashed unexpectedly", exc_info=True)

        app.run_worker(
            _worker,  # il-w1: worker wraps top-level logic in try/except that logs with exc_info=True and marshals errors via safe_call_from_thread
            thread=True,
            group="title",
        )

    def has_rollback_checkpoint(self) -> bool:
        """Return True if the agent has a filesystem checkpoint available."""
        try:
            return bool(getattr(self.app.cli.agent, "has_checkpoint", lambda: False)())
        except Exception:
            _log.debug("has_rollback_checkpoint: probe failed", exc_info=True)
            return False

    def open_tools_overlay(self) -> None:
        """Push ToolsScreen showing the current turn's tool call timeline."""
        app = self.app
        from hermes_cli.config import read_raw_config
        if not read_raw_config().get("display", {}).get("tools_overlay", True):
            app._flash_hint("/tools disabled in config", 2.0, level=_WARN)
            return
        app.ctx.dismiss_all_info_overlays()
        snapshot = app.tools.current_turn_tool_calls()
        if not snapshot:
            app._flash_hint("No tool calls in this turn", 2.0, level=_WARN)
            return
        from hermes_cli.tui.tools_overlay import ToolsScreen
        app.push_screen(ToolsScreen(snapshot))

    # --- WIRE-2: MCP overlay + reload ---

    def open_mcp_picker(self) -> None:
        """Open MCPPickerOverlay (or refresh if already open)."""
        app = self.app
        app.ctx.dismiss_all_info_overlays()
        opener = getattr(app, "_open_mcp_picker", None)
        if not callable(opener):
            app._flash_hint("MCP picker unavailable", 2.0, level=_WARN)
            return
        opener()

    def handle_mcp_subcommand(self, args: list) -> None:
        """Handle ``/mcp <sub>``. Only ``list`` opens overlay; rest flashes hint."""
        app = self.app
        if not args:
            self.open_mcp_picker()
            return
        sub = args[0].lower()
        if sub == "list":
            self.open_mcp_picker()
            return
        if sub in ("connect", "disconnect"):
            app._flash_hint(
                "Per-server connect/disconnect not implemented; use /reload-mcp",
                3.0,
                level=_WARN,
            )
            return
        app._flash_hint(
            "Usage: /mcp [list]  (use /reload-mcp to reload all)",
            2.5,
            level=_WARN,
        )

    def handle_reload_mcp(self) -> None:
        """Dispatch ``cli._reload_mcp()`` on a worker thread, then flash summary."""
        app = self.app
        cli = getattr(app, "cli", None)
        reload_fn = getattr(cli, "_reload_mcp", None) if cli is not None else None  # il-gal-exempt: cli is HermesCLI from hermes_cli/cli.py, owned outside tui
        if not callable(reload_fn):
            app._flash_hint("No active CLI session", 2.0, level=_WARN)
            return

        from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

        def _do_reload() -> None:
            try:
                if reload_fn() is False or getattr(app, "_unmounting", False):
                    return
                from tools import mcp_tool as _mt
                with _mt._lock:
                    new_count = len(_mt._servers)
                    tool_count = sum(
                        len(getattr(s, "_registered_tool_names", []))  # il-gal-exempt: MCP server instance attr from tools.mcp_tool, owned outside tui
                        for s in _mt._servers.values()
                    )
                msg = f"MCP reloaded: {new_count} server(s), {tool_count} tool(s)"
                _scft(app, app._flash_hint, msg, 2.0)
            except Exception:
                _log.warning("handle_reload_mcp: reload failed", exc_info=True)
                _scft(app, app._flash_hint, "MCP reload failed (see logs)", 3.0, _WARN)

        try:
            app.run_worker(_do_reload, thread=True, group="mcp-reload")
        except Exception:
            _log.warning("handle_reload_mcp: run_worker failed", exc_info=True)
            app._flash_hint("MCP reload could not start", 2.0, level=_WARN)

    # WIRE-6: /curator slash entries
    _CURATOR_SUBS = (
        "status", "run", "pause", "resume",
        "pin", "unpin", "restore",
        "archive", "prune", "backup", "rollback", "list-archived",
    )  # 12 — verified hermes_cli/curator.py:489-565
    _CURATOR_OPEN_OVERLAY_SUBS = ("", "status")
    _CURATOR_DELEGATE_NAMED = ("pin", "unpin", "restore")
    _CURATOR_DELEGATE_BARE = ("run", "pause", "resume")
    _CURATOR_CLI_ONLY = ("archive", "prune", "backup", "rollback", "list-archived")

    def _handle_curator(self, sub: str, rest: str) -> None:
        """Dispatch ``/curator [sub] [args]`` per WIRE-C-SLASH."""
        app = self.app
        from hermes_cli.tui.overlays import CuratorOverlay as _CO
        from hermes_cli.tui.overlays.curator import delegate_curator_async

        if sub in self._CURATOR_OPEN_OVERLAY_SUBS:
            try:
                app.query_one(_CO).open_overlay()
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/curator: CuratorOverlay not mounted")
            return

        if sub in self._CURATOR_DELEGATE_NAMED:
            name = rest.strip()
            if not name:
                app._flash_hint(f"Usage: /curator {sub} <name>", 2.0, level=_WARN)
                return
            # LOW-1: validate against cached snapshot before subprocess.
            try:
                overlay = app.query_one(_CO)
                snapshot = list(getattr(overlay, "_last_snapshot", []) or [])
            except NoMatches:  # il-ex-1-exempt: no overlay mounted yet — skip name-validation, delegate proceeds (CLI will reject unknown names)
                overlay = None
                snapshot = []
            if snapshot:
                known = {r.get("name") for r in snapshot}
                if name not in known:
                    app._flash_hint(f"curator {sub}: skill {name} not found", 2.5, level=_WARN)
                    return
            delegate_curator_async(app, [sub, name], overlay=overlay)
            return

        if sub in self._CURATOR_DELEGATE_BARE:
            extra = rest.split() if rest else []
            try:
                overlay = app.query_one(_CO)
            except NoMatches:  # il-ex-1-exempt: overlay not mounted; delegate still runs without refresh hook
                overlay = None
            delegate_curator_async(app, [sub, *extra], overlay=overlay)
            return

        if sub in self._CURATOR_CLI_ONLY:
            app._flash_hint(f"/curator {sub}: use CLI (hermes curator {sub})", 3.0, level=_WARN)
            return

        app._flash_hint(f"Unknown /curator subcommand: {sub}", 2.0, level=_WARN)

    # WIRE-4: /cron slash dispatch
    _CRON_JOB_VERBS = ("pause", "resume", "run", "remove")

    def _handle_cron(self, stripped: str) -> bool:
        """Dispatch ``/cron …`` per WIRE-CRON-SLASH-*.

        Returns True if the slash was handled (overlay shown, mutation
        queued, or hint flashed). Returns False if no recognised subcommand
        matched so the caller can fall through.
        """
        app = self.app
        from hermes_cli.tui.overlays import CronOverlay as _CO

        # /cron and /cron list → open overlay (mirrors open_tools_overlay).
        if stripped in ("/cron", "/cron list"):
            try:
                app.ctx.dismiss_all_info_overlays()
            except Exception:
                _log.debug("/cron: dismiss_all_info_overlays unavailable", exc_info=True)
            try:
                app.query_one(_CO).show_overlay()
            except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — silent skip
                _log.debug("/cron: CronOverlay not mounted")
            return True

        # /cron add / /cron create / /cron edit <name> → delegate to CLI.
        if stripped in ("/cron add", "/cron create") or stripped.startswith("/cron edit"):
            verb = "edit" if "edit" in stripped else "add"
            app._flash_hint(
                f"Use `hermes cron {verb}` from the shell — TUI form not implemented",
                3.0, level=_WARN,
            )
            return True

        # /cron <verb> <ref> → resolve + dispatch on a worker thread.
        m = re.match(r"^/cron\s+(pause|resume|run|remove)\s*(\S*)\s*$", stripped)
        if m:
            verb = m.group(1)
            ref = m.group(2)
            if not ref:
                app._flash_hint(f"Usage: /cron {verb} <name-or-id>", 2.0, level=_WARN)
                return True
            return self._handle_cron_job_slash(verb, ref)

        # Unknown /cron subcommand — flash and stop.
        app._flash_hint(f"Unknown /cron subcommand: {stripped[len('/cron '):]}", 2.0, level=_WARN)
        return True

    def _handle_cron_job_slash(self, verb: str, ref: str) -> bool:
        """Resolve <ref> and dispatch a single-job verb (pause/resume/run/remove).

        Synchronous path (no overlay required); mirrors cron.jobs public API.
        """
        app = self.app
        try:
            from cron.jobs import (
                resolve_job_ref,
                AmbiguousJobReference,
                pause_job as _pause_job,
                resume_job as _resume_job,
                trigger_job as _trigger_job,
                remove_job as _remove_job,
            )
        except ImportError:  # il-ex-1-exempt: cron module missing in dev env; degrade with a flash
            _log.debug("/cron: cron.jobs unavailable", exc_info=True)
            app._flash_hint("Cron subsystem unavailable", 2.0, level=_WARN)
            return True

        try:
            job = resolve_job_ref(ref)
        except AmbiguousJobReference:  # il-ex-1-exempt: user-facing ambiguity surfaced via WARN flash — no traceback needed for expected lookup failure
            app._flash_hint(f"Ambiguous name '{ref}' — use the job ID", 2.5, level=_WARN)
            return True
        except Exception as exc:
            _log.exception("/cron %s: resolve_job_ref failed", verb)
            app._flash_hint(f"Cron lookup failed: {exc}", 2.5, level=_WARN)
            return True

        if job is None:
            app._flash_hint(f"No cron job matching '{ref}'", 2.5, level=_WARN)
            return True

        job_id = str(job.get("id", "") or "")
        name = str(job.get("name") or job_id[:8])

        api_map = {
            "pause": _pause_job,
            "resume": _resume_job,
            "run": _trigger_job,
            "remove": _remove_job,
        }
        try:
            api_map[verb](job_id)
        except Exception as exc:
            _log.exception("/cron %s: api call failed for %r", verb, job_id)
            app._flash_hint(f"Cron {verb} failed: {exc}", 3.0, level=_WARN)
            return True

        if verb == "run":
            msg = f"Queued '{name}' for next scheduler tick"
        elif verb == "remove":
            msg = f"Removed '{name}'"
        elif verb == "pause":
            msg = f"Paused '{name}'"
        else:
            msg = f"Resumed '{name}'"
        app._flash_hint(msg, 2.0)

        # If the overlay is open, refresh it so the row state reflects reality.
        try:
            from hermes_cli.tui.overlays import CronOverlay as _CO
            overlay = app.query_one(_CO)
            if overlay.has_class("--visible"):
                overlay._load_jobs()  # il-w1: re-fires the @work-decorated loader on the open overlay so the row state matches the mutation we just performed
        except NoMatches:  # il-ex-1-exempt: overlay not mounted; flash already conveyed the outcome
            pass
        except Exception:
            _log.debug("/cron: overlay refresh after slash mutation failed", exc_info=True)
        return True

    # WIRE-5: /kanban slash entries.  Catalogue verified at hermes_cli/kanban.py
    # lines 226-787 (36 top-level sub.add_parser calls).  Aliases: ls→list,
    # diag→diagnostics.  ``boards`` is a leaf completion token; its nested
    # sub-actions (list/create/rm/switch/show/rename/set-workdir) delegate
    # back out to the CLI per LOW-2.
    _KANBAN_SUBS: tuple[str, ...] = (
        "init", "boards", "create", "swarm", "list", "show",
        "assign", "reclaim", "reassign", "diagnostics",
        "link", "unlink", "claim", "comment", "complete", "edit",
        "block", "schedule", "unblock", "archive", "tail", "dispatch",
        "daemon", "watch", "stats", "notify-subscribe", "notify-list",
        "notify-unsubscribe", "log", "runs", "heartbeat", "assignees",
        "context", "specify", "decompose", "gc",
    )  # 36 — verified hermes_cli/kanban.py:226-787 (top-level sub.add_parser only;
    # aliases `ls`/`diag` resolved in dispatch, not surfaced in completion catalogue)
    _KANBAN_ALIASES: dict[str, str] = {"ls": "list", "diag": "diagnostics"}

    _KANBAN_READ_SUBS = ("", "list")
    _KANBAN_SHOW_SUBS = ("show",)
    _KANBAN_COMMENT_SUBS = ("comment",)
    _KANBAN_MUTATION_SUBS = (
        "assign", "reclaim", "reassign", "claim", "complete", "edit",
        "block", "schedule", "unblock", "archive", "link", "unlink",
        "create",
    )
    _KANBAN_CLI_ONLY = (
        "daemon", "dispatch", "watch", "tail", "swarm",
    )

    def _handle_kanban(self, stripped: str) -> None:
        """Dispatch ``/kanban [sub] [args]`` per WIRE-K-* specs."""
        app = self.app
        from hermes_cli.tui.overlays import KanbanOverlay as _KO
        from hermes_cli.tui.overlays.kanban import (
            delegate_kanban_async, load_list_via_worker, load_show_via_worker,
        )

        cmd_parts = stripped.split()
        sub = cmd_parts[1].lower() if len(cmd_parts) >= 2 else ""
        rest_argv = cmd_parts[2:] if len(cmd_parts) >= 3 else []
        # Alias resolution: `ls`→`list`, `diag`→`diagnostics`.
        sub = self._KANBAN_ALIASES.get(sub, sub)

        try:
            overlay = app.query_one(_KO)
        except NoMatches:  # il-ex-1-exempt: overlay not mounted in this app instance — slash entry degrades to flash hint instead of crashing dispatcher
            _log.debug("/kanban: KanbanOverlay not mounted")
            app._flash_hint("/kanban: overlay not mounted", 2.0, level=_WARN)
            return

        if sub in self._KANBAN_READ_SUBS:
            # `/kanban` / `/kanban list [...]` / `/kanban ls [...]`
            load_list_via_worker(app, rest_argv, overlay)
            return

        if sub in self._KANBAN_SHOW_SUBS:
            if not rest_argv:
                app._flash_hint("Usage: /kanban show <id>", 2.0, level=_WARN)
                return
            task_id = rest_argv[0]
            load_show_via_worker(app, task_id, overlay)
            return

        if sub in self._KANBAN_COMMENT_SUBS:
            self._handle_kanban_comment(rest_argv, overlay)
            return

        if sub == "boards":
            # LOW-2: nested boards actions delegate to CLI; only `boards` (no
            # action) opens a flash hint.
            app._flash_hint(
                "/kanban boards: use CLI (hermes kanban boards …)",
                3.0, level=_WARN,
            )
            return

        if sub in self._KANBAN_MUTATION_SUBS:
            delegate_kanban_async(app, [sub, *rest_argv], overlay=overlay)
            return

        if sub in self._KANBAN_CLI_ONLY:
            app._flash_hint(
                f"/kanban {sub}: use CLI (hermes kanban {sub})",
                3.0, level=_WARN,
            )
            return

        if sub in self._KANBAN_SUBS:
            # All other catalogue subs (init, stats, diagnostics, notify-*,
            # log, runs, heartbeat, assignees, context, specify, decompose,
            # gc) — delegate to CLI as one-shot subprocess.
            delegate_kanban_async(app, [sub, *rest_argv], overlay=overlay)
            return

        # Unknown — flash with first-3 hint per spec WIRE-K-CATALOG.
        hint = ", ".join(self._KANBAN_SUBS[:3])
        app._flash_hint(
            f"unknown kanban sub: {sub}  (try: {hint}, …)",
            2.5, level=_WARN,
        )

    def _handle_kanban_comment(
        self, rest_argv: list[str], overlay: "object",
    ) -> None:
        """`/kanban comment <id> [text]` — text optional (would open prompt).

        Inline text → delegate directly. Missing text → flash usage hint
        (a full InputModal is deferred; the prompt overlay module the spec
        references — ``_text_prompt.py`` — does not exist yet and a one-shot
        modal would balloon scope beyond this wire).
        """
        app = self.app
        from hermes_cli.tui.overlays.kanban import delegate_kanban_async
        if not rest_argv:
            app._flash_hint("Usage: /kanban comment <id> <text>", 2.0, level=_WARN)
            return
        task_id = rest_argv[0]
        text_parts = rest_argv[1:]
        if not text_parts:
            # Spec WIRE-K-COMMENT: missing text would open InputModal.
            # Until _text_prompt.py exists, flash usage; user can re-run inline.
            app._flash_hint(
                f"Usage: /kanban comment {task_id} <text>",
                2.0, level=_WARN,
            )
            return
        text = " ".join(text_parts)
        delegate_kanban_async(app, ["comment", task_id, text], overlay=overlay)  # type: ignore[arg-type]

    def handle_markdown_command(self, args: str) -> None:
        """Handle /markdown [on|off] — toggle markdown styling of prose.

        ResponseFlowEngine reads ``app._markdown_enabled`` per line, so the
        change applies to the next line without a restart.
        """
        app = self.app
        current = bool(getattr(app, "_markdown_enabled", True))
        arg = args.lower()
        if arg not in ("", "on", "off"):
            app._flash_hint("Usage: /markdown [on|off]", 3.0)
            return
        if arg == "":
            app._flash_hint(f"Markdown is {'on' if current else 'off'}. Use /markdown on|off.", 3.0)
            return
        enabled = arg == "on"
        app._markdown_enabled = enabled
        try:
            from hermes_cli.config import read_raw_config, save_config
            cfg = read_raw_config()
            cfg.setdefault("display", {})["markdown"] = enabled
            save_config(cfg)
        except Exception:
            _log.warning("handle_markdown_command: save_config failed", exc_info=True)
        app._flash_hint(f"Markdown {'on' if enabled else 'off'}.", 2.0)

    def handle_layout_command(self, args: str) -> None:
        """Handle /layout subcommands."""
        app = self.app
        if not args:
            current = getattr(app, "_display_layout", "v1")
            app._flash_hint(f"Current layout: {current}. Use /layout v1 or /layout v2.", 3.0)
            return

        kv = dict(re.findall(r'(\w+)=(\d+)', args))

        handled_kv = False
        if "left" in kv:
            w = max(16, int(kv["left"]))
            if getattr(app, "_pane_manager", None):
                app._pane_manager.set_left_w(w)
                if app._pane_manager.enabled:
                    app._pane_manager._apply_layout(app)
            app._flash_hint(f"Left pane width → {w}", 2.0)  # il-glyph-exempt: pre-DSR literal
            handled_kv = True

        if "right" in kv:
            w = max(16, int(kv["right"]))
            if getattr(app, "_pane_manager", None):
                app._pane_manager.set_right_w(w)
                if app._pane_manager.enabled:
                    app._pane_manager._apply_layout(app)
            app._flash_hint(f"Right pane width → {w}", 2.0)  # il-glyph-exempt: pre-DSR literal
            handled_kv = True

        if handled_kv:
            return

        if args in ("v1", "v2"):
            try:
                from hermes_cli.config import read_raw_config, save_config
                cfg = read_raw_config()
                if "display" not in cfg:
                    cfg["display"] = {}
                cfg["display"]["layout"] = args
                save_config(cfg)
            except Exception:
                _log.warning("handle_layout_command: save_config failed", exc_info=True)
            app._flash_hint(f"Layout set to {args}. Restart to apply.", 4.0)
            return

        app._flash_hint("Usage: /layout v1|v2  or  /layout left=N right=M", 3.0)

    def open_anim_config(self) -> None:
        """Show the pre-mounted AnimConfigPanel overlay."""
        from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel as _ACP
        try:
            self.app.query_one(_ACP).show()
        except NoMatches:  # il-ex-1-exempt: swallow
            # Panel not mounted yet; user can retry with /anim config
            pass
        except Exception:
            _log.debug("open_anim_config: show() failed unexpectedly", exc_info=True)

    def persist_anim_config(self, cfg_dict: dict) -> None:
        """Merge partial animation config dict into YAML config file."""
        try:
            from hermes_cli.config import read_raw_config, save_config, get_config_path
            import logging as _logging
            config_path = get_config_path()
            if not config_path.exists():
                _logging.getLogger(__name__).warning("Config path does not exist: %s", config_path)
                return
            cfg = read_raw_config()
            existing = cfg.setdefault("display", {}).setdefault("drawbraille_overlay", {})
            existing.update(cfg_dict)
            save_config(cfg)
        except Exception as exc:  # il-ex-1-exempt: swallow Exception from config file I/O; warning logged, animation continues with previous persisted settings
            import logging as _logging
            _logging.getLogger(__name__).warning("Failed to persist anim config: %s", exc)

    def update_anim_hint(self) -> None:
        """Update _anim_hint reactive based on overlay visibility."""
        app = self.app
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
            ov = app.query_one(_DO)
            cfg = ov._cfg
            if ov.has_class("-visible") and cfg is not None and cfg.animation == "sdf_morph":
                app._anim_hint = f"sdf: {ov.contextual_text}"
            else:
                app._anim_hint = ""
        except NoMatches:  # il-ex-1-exempt: swallow
            # DrawbrailleOverlay not mounted; hint stays blank — correct behaviour
            app._anim_hint = ""
        except Exception:
            _log.debug("update_anim_hint: query failed", exc_info=True)
            app._anim_hint = ""

    def handle_anim_command(self, stripped: str) -> None:
        """Handle /anim subcommands."""
        app = self.app
        from hermes_cli.tui.drawbraille_overlay import (
            DrawbrailleOverlay as _DO, AnimConfigPanel as _ACP,
            _ENGINES, _PRESETS, _overlay_config, AnimGalleryOverlay as _AGA,
        )
        rest = stripped[len("/anim"):].strip()
        args = rest.split() if rest else []

        if not args:
            self.open_anim_config()
            return

        sub = args[0].lower()

        if sub == "status":
            motion = getattr(app, "motion", None)
            if motion is None:
                app._flash_hint("MotionService not available", 2.0)
                return
            rm_state = "on" if motion._reduced_motion else "off"
            active_names = ", ".join(sorted(str(ch) for ch in motion._active)) or "(none)"
            budget = motion._budget
            app._flash_hint(
                f"Motion: reduced={rm_state}  budget={budget}  active=[{active_names}]",
                4.0,
            )
            return

        if sub == "budget":
            motion = getattr(app, "motion", None)
            if motion is None or len(args) < 2:
                app._flash_hint("Usage: /anim budget <1..10>", 2.0)
                return
            try:
                n = int(args[1])
            except ValueError:  # il-ex-1-swallow: bad user input; flash usage hint
                app._flash_hint("Usage: /anim budget <1..10>", 2.0)
                return
            motion.set_budget(n)
            app._flash_hint(f"Animation budget set to {motion._budget}", 1.5)
            return

        if sub == "motion":
            target = args[1].lower() if len(args) > 1 else "toggle"
            if target not in ("on", "off", "toggle"):
                app._flash_hint("Usage: /anim motion [on|off|toggle]", 2.0)
                return
            # SKN5-7: read from motion._reduced_motion (single source of truth)
            # instead of app.has_class("reduced-motion") which can drift out of sync.
            _motion_for_read = getattr(app, "motion", None)
            current = _motion_for_read._reduced_motion if _motion_for_read is not None else app.has_class("reduced-motion")
            enable = (not current) if target == "toggle" else (target == "on")
            # SKN2-13: route through set_reduced_motion (single chokepoint for CSS class + message)
            motion = getattr(app, "motion", None)
            if motion is not None:
                motion.set_reduced_motion(enable)
            else:
                # Fallback when motion service unavailable (should not happen in production)
                if enable:
                    app.add_class("reduced-motion")
                else:
                    app.remove_class("reduced-motion")
            app._flash_hint(f"Reduced motion {'on' if enable else 'off'}", 1.5)
            return

        if sub == "config":
            self.open_anim_config()
            return

        if sub == "on":
            app._anim_force = "on"
            try:
                ov = app.query_one(_DO)
                cfg = _overlay_config()
                cfg.enabled = True
                ov.show(cfg)
            except NoMatches:  # il-ex-1-exempt: swallow
                # DrawbrailleOverlay not yet mounted; anim force flag already set — correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay call failed", sub, exc_info=True)
            return

        if sub == "off":
            app._anim_force = "off"
            try:
                ov = app.query_one(_DO)
                cfg = _overlay_config()
                ov.hide(cfg)
            except NoMatches:  # il-ex-1-exempt: swallow
                # DrawbrailleOverlay not yet mounted; anim force flag already set — correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay call failed", sub, exc_info=True)
            return

        if sub == "toggle":
            if app._anim_force is None:
                app._anim_force = "on"
            elif app._anim_force == "on":
                app._anim_force = "off"
            else:
                app._anim_force = None
            app._svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))
            return

        if sub == "list":
            keys = list(_ENGINES.keys()) + ["sdf_morph"]
            try:
                from hermes_cli.tui.widgets import OutputPanel
                panel = app.query_one(OutputPanel)
                msg = panel.current_message or panel.new_message()
                from rich.text import Text as _Text
                msg._log.write(_Text("Animations: " + ", ".join(keys)))
            except Exception:
                _log.debug("handle_anim_command list: OutputPanel write failed", exc_info=True)
                app._flash_hint(", ".join(keys), 5.0)
            return

        if sub == "sdf":
            sdf_text = " ".join(args[1:]) if len(args) > 1 else ""
            try:
                ov = app.query_one(_DO)
                cfg = _overlay_config()
                cfg.enabled = True
                cfg.animation = "sdf_morph"
                if sdf_text:
                    cfg.sdf_text = sdf_text
                ov.animation = "sdf_morph"
                ov.show(cfg)

                _sdf_handle: list[Any] = [None]  # CORE-32: capture handle for self-removal

                def _revert_sdf() -> None:
                    # SVC4-1: guard against revert firing mid-teardown
                    if getattr(app, "_unmounting", False):
                        return
                    # CORE-32: remove completed handle so list doesn't grow unbounded
                    try:
                        self._revert_timers.remove(_sdf_handle[0])
                    except ValueError:  # il-ex-1-exempt: ValueError — timer handle absent from list; idempotent removal, safe to skip without any action
                        pass
                    ov.animation = _overlay_config().animation
                    app._svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))

                # SVC4-1 / THR2-7: route through _track_timer so registered in app._app_timers
                _h = app._track_timer(10.0, _revert_sdf, name="commands.revert_sdf")
                _sdf_handle[0] = _h
                self._revert_timers.append(_h)
            except NoMatches:  # il-ex-1-exempt: swallow
                # Overlay not mounted; config already persisted — silent skip is correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
            return

        if sub == "preset":
            from hermes_cli.tui.drawbraille_overlay import (
                DrawbrailleOverlay, _overlay_config as _oc, _PRESETS,
            )
            import dataclasses as _dc
            preset_name = args[1].lower() if len(args) > 1 else ""
            if not preset_name:
                app._flash_hint(f"Presets: {', '.join(list(_PRESETS) + ['off'])}", 4.0)
                return
            if preset_name == "off":
                self.persist_anim_config({"enabled": False})
                return
            preset_dict = _PRESETS.get(preset_name)
            if preset_dict is None:
                app._flash_hint(f"Unknown preset — try: {', '.join(_PRESETS)}", 2.5)
                return
            current_cfg = _oc()
            merged = {**_dc.asdict(current_cfg), **preset_dict, "enabled": True}
            self.persist_anim_config(merged)
            try:
                ov = app.query_one(DrawbrailleOverlay)
                ov._do_hide()
                ov.show(_oc())
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return

        if sub in _PRESETS:
            import dataclasses as _dc
            preset_dict = _PRESETS[sub]
            current_cfg = _overlay_config()
            merged = {**_dc.asdict(current_cfg), **preset_dict, "enabled": True}
            self.persist_anim_config(merged)
            try:
                ov = app.query_one(_DO)
                ov._do_hide()
                ov.show(_overlay_config())
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return

        if sub == "speed":
            try:
                fps = max(5, min(60, int(args[1])))
            except (IndexError, ValueError):  # il-ex-1-exempt: swallow IndexError/ValueError from missing or non-integer speed arg; usage hint flashed, returns early
                app._flash_hint("Usage: /anim speed <5-60>", 2.0)
                return
            self.persist_anim_config({"fps": fps})
            try:
                ov = app.query_one(_DO)
                ov.fps = fps
            except NoMatches:  # il-ex-1-exempt: swallow
                # Overlay not mounted; config already persisted — silent skip is correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
            app._flash_hint(f"Animation FPS → {fps}", 2.0)  # il-glyph-exempt: pre-DSR literal
            return

        if sub == "ambient":
            ambient_sub = args[1].lower() if len(args) > 1 else ""
            if not ambient_sub:
                app._flash_hint("Usage: /anim ambient <engine>", 2.0)
                return
            clean_a = "".join(c for c in ambient_sub if c.isalpha())
            matched_a = next((k for k in list(_ENGINES.keys()) if clean_a in k.replace("_", "")), None)
            if matched_a is None:
                app._flash_hint(f"Unknown engine: {ambient_sub}", 2.0, level=_WARN)
                return
            self.persist_anim_config({"ambient_engine": matched_a, "ambient_enabled": True})
            try:
                ov = app.query_one(_DO)
                if ov._visibility_state == "ambient":
                    ov._orchestrator.set_ambient_engine(matched_a)
            except NoMatches:  # il-ex-1-exempt: swallow
                # Overlay not mounted; config already persisted — silent skip is correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
            app._flash_hint(f"Ambient → {matched_a}", 2.0)  # il-glyph-exempt: pre-DSR literal
            return

        if sub == "color":
            hex_val = args[1].lstrip("#").lower() if len(args) > 1 else ""
            if len(hex_val) != 6 or not all(c in "0123456789abcdef" for c in hex_val):
                app._flash_hint("Usage: /anim color <#rrggbb>", 2.0)
                return
            color = f"#{hex_val}"
            self.persist_anim_config({"color": color})
            try:
                ov = app.query_one(_DO)
                ov.color = color
            except NoMatches:  # il-ex-1-exempt: swallow
                # Overlay not mounted; config already persisted — silent skip is correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
            app._flash_hint(f"Color → {color}", 2.0)  # il-glyph-exempt: pre-DSR literal
            return

        if sub == "gradient":
            sub2 = args[1].lower() if len(args) > 1 else ""
            if sub2 == "off":
                self.persist_anim_config({"gradient": False})
                try:
                    app.query_one(_DO).gradient = False
                except NoMatches:  # il-ex-1-exempt: swallow
                    # Overlay not mounted; config already persisted — silent skip is correct
                    pass
                except Exception:
                    _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
                app._flash_hint("Gradient off", 1.5)
                return

            def _validate_hex(raw: str) -> "str | None":
                h = raw.lstrip("#").lower()
                return f"#{h}" if (len(h) == 6 and all(c in "0123456789abcdef" for c in h)) else None

            if sub2 in ("on", "") or sub2.startswith("#"):
                updates: dict = {"gradient": True}
                if sub2.startswith("#"):
                    color1 = _validate_hex(sub2)
                    if color1 is None:
                        app._flash_hint("Color must be 6-char hex e.g. #ff0000", 2.0)  # il-hex-1-exempt: user-facing message example literal — not used as a color
                        return
                    updates["color"] = color1
                if len(args) > 2 and args[2].startswith("#"):
                    color2 = _validate_hex(args[2])
                    if color2 is None:
                        app._flash_hint("Color2 must be 6-char hex e.g. #0000ff", 2.0)  # il-hex-1-exempt: user-facing message example literal — not used as a color
                        return
                    updates["color_secondary"] = color2
                self.persist_anim_config(updates)
                try:
                    ov = app.query_one(_DO)
                    ov.gradient = True
                    if "color" in updates:
                        ov.color = updates["color"]
                    if "color_secondary" in updates:
                        ov.color_b = updates["color_secondary"]
                except NoMatches:  # il-ex-1-exempt: swallow
                    # Overlay not mounted; config already persisted — silent skip is correct
                    pass
                except Exception:
                    _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
                app._flash_hint("Gradient on", 1.5)
                return
            app._flash_hint("Usage: /anim gradient [on|off|#color1 #color2]", 2.5)
            return

        if sub == "hue":
            val_str = args[1].lower() if len(args) > 1 else ""
            if val_str in ("off", "0"):
                hue_speed = 0.0
            else:
                try:
                    hue_speed = max(0.0, min(5.0, float(val_str or "0.3")))
                except ValueError:  # il-ex-1-exempt: swallow ValueError from non-float hue arg; usage hint flashed, command returns early
                    app._flash_hint("Usage: /anim hue <0-5 | off>", 2.0)
                    return
            self.persist_anim_config({"hue_shift_speed": hue_speed})
            try:
                app.query_one(_DO).hue_shift_speed = hue_speed
            except NoMatches:  # il-ex-1-exempt: swallow
                # DrawbrailleOverlay not mounted; preview skipped — correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay show failed", sub, exc_info=True)
            label = "off" if hue_speed == 0.0 else f"{hue_speed:.2f}"
            app._flash_hint(f"Hue shift → {label}", 1.5)  # il-glyph-exempt: pre-DSR literal
            return

        if sub == "size":
            valid = ["small", "medium", "large", "fill"]
            sz = args[1].lower() if len(args) > 1 else ""
            if sz not in valid:
                app._flash_hint(f"Usage: /anim size {' | '.join(valid)}", 2.0)
                return
            self.persist_anim_config({"size": sz})
            try:
                ov = app.query_one(_DO)
                ov.size_name = sz
            except NoMatches:  # il-ex-1-exempt: swallow
                # DrawbrailleOverlay not mounted; preview skipped — correct
                pass
            except Exception:
                _log.debug("handle_anim_command (%s): overlay show failed", sub, exc_info=True)
            app._flash_hint(f"Size → {sz}", 1.5)  # il-glyph-exempt: pre-DSR literal
            return

        all_keys = list(_ENGINES.keys())
        clean = "".join(c for c in sub if c.isalpha()).lower()
        matched = None
        for k in all_keys:
            if clean in k.replace("_", ""):
                matched = k
                break
        if matched is None:
            app._flash_hint(f"Unknown animation: {sub}", 2.0, level=_WARN)
            return

        try:
            ov = app.query_one(_DO)
            ov.animation = matched
            cfg = _overlay_config()
            cfg.enabled = True
            cfg.animation = matched
            ov.show(cfg)

            try:
                preview_dur = float(args[1]) if len(args) > 1 else 4.0
                preview_dur = max(1.0, min(120.0, preview_dur))
            except ValueError:  # il-ex-1-exempt: swallow ValueError from non-float preview duration arg; falls back to default 4.0 seconds preview
                preview_dur = 4.0

            _eng_handle: list[Any] = [None]  # CORE-32: capture handle for self-removal

            def _revert_engine() -> None:
                # SVC4-1: guard against revert firing mid-teardown
                if getattr(app, "_unmounting", False):
                    return
                # M-AS-12: guard against _svc_spinner being None if teardown order changes
                # before _unmounting is set. Without this, an AttributeError leaks out
                # of the timer callback.
                svc_spinner = getattr(app, "_svc_spinner", None)
                if svc_spinner is None:
                    return
                # CORE-32: remove completed handle so list doesn't grow unbounded
                try:
                    self._revert_timers.remove(_eng_handle[0])
                except ValueError:  # il-ex-1-exempt: ValueError — engine timer handle absent from list; idempotent removal, safe to skip without any action
                    pass
                svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))

            # SVC4-1 / THR2-7: route through _track_timer so registered in app._app_timers
            _h2 = app._track_timer(preview_dur, _revert_engine, name="commands.revert_engine")
            _eng_handle[0] = _h2
            self._revert_timers.append(_h2)
        except NoMatches:  # il-ex-1-exempt: swallow
            # DrawbrailleOverlay not mounted; preview skipped — correct
            pass
        except Exception:
            _log.debug("handle_anim_command (%s): overlay show failed", sub, exc_info=True)

    def try_auto_title(self) -> None:
        """Derive a session title from the first user message and save it (once per session)."""
        app = self.app
        db = getattr(app, "_session_db", None) or getattr(getattr(app, "cli", None), "_session_db", None)
        session_id = getattr(getattr(app, "cli", None), "session_id", None)
        if not db or not session_id:
            return
        history = getattr(getattr(app, "cli", None), "conversation_history", None) or []
        if not history:
            return
        first_user = next((m for m in history if m.get("role") == "user"), None)
        if not first_user:
            return
        content = (first_user.get("content") or "")
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text"
            )
        first_line = (content or "").split("\n", 1)[0]
        first_line = first_line.lstrip("# ").strip()
        if not first_line:
            return
        from hermes_cli.tui.widgets._grapheme import grapheme_truncate
        title = grapheme_truncate(first_line, 48, "…")

        _db, _sid, _title = db, session_id, title

        def _save_title_fn() -> None:
            try:
                updated = _db.set_title_if_unset(_sid, _title)
                if updated:
                    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                    _scft(app, setattr, app, "session_label", _title)
            except Exception:
                _log.debug("try_auto_title: db.set_title_if_unset failed", exc_info=True)

        app._auto_title_done = True  # set BEFORE worker dispatch so hook re-fire short-circuits
        try:
            app.run_worker(_save_title_fn, thread=True, group="auto_title", exclusive=True)
        except Exception:
            _log.debug("try_auto_title: run_worker failed", exc_info=True)
            # If dispatch failed, re-arm the flag so a later hook fire can retry
            app._auto_title_done = False

    def toggle_drawbraille_overlay(self) -> None:
        """Ctrl+Shift+A: dismiss overlay if visible, else show it."""
        app = self.app
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO, DrawbrailleOverlayCfg, _overlay_config
        try:
            overlay = app.query_one("#drawbraille-overlay", _DO)
        except NoMatches:  # il-ex-1-exempt: swallow
            # Overlay not mounted; toggle has no effect — correct
            return
        except Exception:
            _log.debug("toggle_drawbraille_overlay: query failed", exc_info=True)
            return
        if overlay.has_class("-visible"):
            overlay.remove_class("-visible")
            overlay._stop_anim()
        else:
            try:
                cfg = _overlay_config()
                cfg.enabled = True
            except Exception:  # il-ex-1-exempt: swallow Exception from _overlay_config; falls back to default DrawbrailleOverlayCfg(enabled=True) and calls overlay.show
                cfg = DrawbrailleOverlayCfg(enabled=True)
            overlay.show(cfg)

    # --- Undo / Retry / Rollback ---

    def initiate_undo(self) -> None:
        app = self.app
        from hermes_cli.tui.widgets import MessagePanel
        if app._undo_in_progress:
            app._flash_hint("Undo in progress", 1.5, level=_WARN)
            return
        if app.agent_running:
            app._flash_hint("Cannot undo while agent is running", 2.0, level=_WARN)
            return
        panels = list(app.query(MessagePanel))
        if not panels:
            app._flash_hint("Nothing to undo", 1.5, level=_WARN)
            return
        last_panel = panels[-1]
        user_text = getattr(last_panel, "_user_text", "")
        state = UndoOverlayState(
            deadline=_time.monotonic() + 10,
            response_queue=queue.Queue(maxsize=1),  # L-AL-4: maxsize=1 makes double-put detectable
            user_text=user_text[:80] + "…" if len(user_text) > 80 else user_text,
            has_checkpoint=self.has_rollback_checkpoint(),
        )
        app._pending_undo_panel = last_panel
        app._pending_rollback_n = 0
        app.undo_state = state

    async def run_undo_sequence(self, panel: Any) -> None:
        """Async body for the undo animation + agent.undo() sequence.

        The @work(thread=False) adapter on the mixin wraps this.
        """
        app = self.app
        try:
            app._undo_in_progress = True
            panel.styles.opacity = 0.3
            await asyncio.sleep(0.4)
            try:
                await asyncio.to_thread(app.cli.agent.undo)
            except (AttributeError, NotImplementedError):  # il-ex-1-exempt: swallow AttributeError/NotImplementedError from agent.undo; flash hint informs user, opacity restored, returns early
                app._flash_hint("Undo not supported by agent", 2.0, level=_WARN)
                panel.styles.opacity = 1.0
                return
            panel.remove()
            user_text = getattr(panel, "_user_text", "")
            if user_text:
                try:
                    from hermes_cli.tui.input.widget import HermesInput
                    hi = app.query_one(HermesInput)
                    hi.value = user_text
                    hi.cursor_position = len(user_text)
                except NoMatches:  # il-ex-1-exempt: swallow
                    pass
            app._flash_hint("↩  Undo done", 2.0)
        finally:
            app._undo_in_progress = False

    def initiate_retry(self) -> None:
        app = self.app
        from hermes_cli.tui.widgets import MessagePanel
        if app.agent_running:
            app._flash_hint("Cannot retry while agent is running", 2.0, level=_WARN)
            return
        panels = list(app.query(MessagePanel))
        if not panels:
            app._flash_hint("Nothing to retry", 1.5, level=_WARN)
            return
        last_user_text = getattr(panels[-1], "_user_text", "")
        if not last_user_text:
            app._flash_hint("No user message to retry", 1.5, level=_WARN)
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput
            hi = app.query_one(HermesInput)
            hi.value = last_user_text
            hi.cursor_position = len(last_user_text)
            hi.action_submit()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def initiate_rollback(self, text: str) -> None:
        app = self.app
        m = re.match(r"^/rollback(?:\s+(\d+))?$", text.strip())
        if not m:
            app._flash_hint("Usage: /rollback [N]", 2.0, level=_WARN)
            return
        n = int(m.group(1)) if m.group(1) else 0
        state = UndoOverlayState(
            deadline=_time.monotonic() + 15,
            response_queue=queue.Queue(maxsize=1),  # L-AL-4: maxsize=1 makes double-put detectable
            user_text=f"Filesystem rollback (checkpoint {n})",
            has_checkpoint=True,
        )
        app._pending_undo_panel = None
        app._pending_rollback_n = n
        app.undo_state = state

    async def run_rollback_sequence(self, n: int) -> None:
        """Async body for the rollback sequence.

        The @work(thread=False) adapter on the mixin wraps this.
        """
        app = self.app
        try:
            await asyncio.to_thread(app.cli.agent.rollback, n)
            app._flash_hint("↩  Rollback done", 2.0)
        except (AttributeError, NotImplementedError):  # il-ex-1-exempt: swallow AttributeError/NotImplementedError from agent.rollback; flash hint informs user, sequence exits cleanly
            app._flash_hint("Rollback not supported by agent", 2.0, level=_WARN)


# WIRE-5: register /kanban first-token catalog at module-load (one-shot).
from hermes_cli.tui.services._slash_parse import register_sub_catalog as _reg_subs
_reg_subs("/kanban", CommandsService._KANBAN_SUBS)
