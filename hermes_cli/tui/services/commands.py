"""Slash command dispatch, undo/rollback, anim commands service extracted from _app_commands.py."""
from __future__ import annotations

import asyncio
import io
import logging
import queue
import re
import time as _time
from typing import TYPE_CHECKING, Any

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
                overlay.add_class("--visible")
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
            if not app._clear_animation_in_progress:
                app._clear_animation_in_progress = True
                try:
                    app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
                except Exception:
                    _log.warning("handle_clear_command: failed to schedule worker; resetting guard", exc_info=True)
                    app._clear_animation_in_progress = False
                    return True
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

        if cmd_parts and cmd_parts[0] == "/new":
            app._flash_hint("✨  New session started", 2.0)
            return False

        if cmd_parts and cmd_parts[0] == "/title":
            if len(cmd_parts) > 1:
                app._flash_hint(f"✓  Title: {' '.join(cmd_parts[1:])}", 2.5)  # il-glyph-exempt: pre-DSR literal
            else:
                app._flash_hint("Usage: /title <name>", 2.0, level=_WARN)
            return False

        if cmd_parts and cmd_parts[0] == "/stop":
            app._flash_hint("⏹  Stopping processes…", 1.5)
            return False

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
            app.cli.new_session(silent=True)
            if hasattr(app.cli, "_push_tui_status"):
                app.cli._push_tui_status()
            try:
                op = app.query_one(OutputPanel)
                op.remove_children()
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
                reload_fn()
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
