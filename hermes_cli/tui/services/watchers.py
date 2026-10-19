"""Reactive watcher logic, file-drop helpers service extracted from _app_watchers.py."""
from __future__ import annotations

import logging
import os as _os_mod
import threading
from pathlib import Path
from typing import Any, TYPE_CHECKING

from textual.css.query import NoMatches

from hermes_cli.file_drop import classify_dropped_file, format_link_token
from hermes_cli.tui.state import ChoiceOverlayState, SecretOverlayState, UndoOverlayState
from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)


class WatchersService(AppService):
    """Reactive watcher logic and file-drop helpers extracted from _WatchersMixin."""

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._phase_before_error: str = ""  # A1: phase saved before ERROR overlay
        self._compact_warn_flashed: bool = False  # A7-1: guard single warn flash per cycle
        self._last_drop_undo_state: tuple[str, list] | None = None  # CMO3-6: typed explicitly
        self._drop_undo_lock: threading.Lock = threading.Lock()  # CMO3-6: guards atomic pop
        # Workspace tracker state (migrated from HermesApp WS-3)
        self._workspace_tracker = None
        self._git_poller = None
        self._git_poll_h: object | None = None  # textual.timer.Timer
        self._git_poll_in_flight: bool = False
        self._git_poll_retrigger: bool = False

    def teardown(self) -> None:
        """Stop the git polling timer on shutdown (WS-3)."""
        if self._git_poll_h is not None:
            try:
                self._git_poll_h.stop()
            except Exception:  # il-ex-1-exempt: best-effort timer stop during teardown; safe to skip
                _log.debug("WatchersService.teardown: git_poll_h.stop failed", exc_info=True)
            self._git_poll_h = None

    # ------------------------------------------------------------------
    # Workspace tracker (WS-1/WS-2 migration from HermesApp)
    # ------------------------------------------------------------------

    def start_workspace_tracker(self) -> None:
        """Resolve repo root in a worker thread, then set tracker on the event loop.

        WS-1: moved from HermesApp._init_workspace_tracker. The write-back path
        still uses app._set_workspace_tracker via safe_call_from_thread — the
        service owns the worker thread but the app's event-loop method performs
        the final attribute assignment (including _last_git_snapshot).
        """
        try:
            from hermes_cli.tui.workspace_tracker import WorkspaceTracker, GitPoller
            try:
                import os as _os
                import subprocess as _sp
                try:
                    root = _sp.check_output(
                        ["git", "rev-parse", "--show-toplevel"],
                        stderr=_sp.DEVNULL,
                        timeout=5,
                    ).decode().strip()
                    is_git_repo = True
                except (_sp.CalledProcessError, _sp.TimeoutExpired, FileNotFoundError):  # il-ex-1-exempt: expected failure modes when git is absent or slow; safe to ignore
                    _log.debug(
                        "_init_workspace_tracker: git rev-parse failed; falling back to cwd",
                        exc_info=True,
                    )
                    root = _os.getcwd()
                    is_git_repo = False
                tracker = WorkspaceTracker(root, is_git_repo=is_git_repo)
                poller = GitPoller(root, is_git_repo=is_git_repo)
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(self.app, self.app._set_workspace_tracker, tracker, poller)
            except Exception:
                _log.warning(
                    "_init_workspace_tracker: tracker construction failed; falling back to non-git mode",
                    exc_info=True,
                )
                try:
                    import os as _os
                    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft2
                    from hermes_cli.tui.workspace_tracker import WorkspaceTracker, GitPoller
                    root = _os.getcwd()
                    fallback = WorkspaceTracker(root, is_git_repo=False)
                    _scft2(self.app, self.app._set_workspace_tracker, fallback, GitPoller(root, is_git_repo=False))
                    _scft2(self.app, self.app._flash_hint, "workspace tracker disabled (non-git mode)", 3.0)
                except Exception:
                    _log.exception("_init_workspace_tracker: fallback construction also failed")
        except Exception:
            _log.exception("start_workspace_tracker worker crashed")

    def _set_workspace_tracker(self, tracker: Any, poller: Any) -> None:
        from hermes_cli.tui.workspace_tracker import GitSnapshot
        self._workspace_tracker = tracker
        self._git_poller = poller
        if not poller.is_git_repo:
            # il-service-exempt: GitSnapshot is a plain state dataclass, not a lifecycle-managed service
            self.app._last_git_snapshot = GitSnapshot(
                branch="",
                dirty_count=0,
                entries=[],
                staged_count=0,
                untracked_count=0,
                modified_count=0,
                deleted_count=0,
                renamed_count=0,
                conflicted_count=0,
                is_git_repo=False,
            )

    def _trigger_git_poll(self) -> None:
        poller = getattr(self, "_git_poller", None)
        if poller is None or not getattr(poller, "is_git_repo", False):
            return
        if self._git_poll_in_flight:
            self._git_poll_retrigger = True
            return
        self._git_poll_in_flight = True
        self.app._run_git_poll()

    def _workspace_polling_desired(self) -> bool:
        from hermes_cli.tui.overlays import WorkspaceOverlay
        poller = getattr(self, "_git_poller", None)
        if poller is None or not getattr(poller, "is_git_repo", False):
            return False
        overlay_visible = False
        try:
            overlay_visible = self.app.query_one(WorkspaceOverlay).has_class("--visible")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        return overlay_visible or bool(self.app.agent_running)

    def _sync_workspace_polling_state(self) -> None:
        desired = self._workspace_polling_desired()
        if desired:
            if self._git_poll_h is None:
                self._git_poll_h = self.app.set_interval(5.0, self._trigger_git_poll)  # il-timer-exempt: app-level; stopped in _sync_workspace_polling_state when disabled
        else:
            if self._git_poll_h is not None:
                self._git_poll_h.stop()
                self._git_poll_h = None

    def _clear_git_poll_in_flight(self) -> None:
        """Event-loop: reset _git_poll_in_flight flag (TSF-5 marshal).

        Must run on the event loop so it is sequenced with _trigger_git_poll's
        read of the same flag at L116 — preventing double-fire on retrigger.
        """
        self._git_poll_in_flight = False
        if self._git_poll_retrigger:
            self._git_poll_retrigger = False
            self._trigger_git_poll()

    def _run_git_poll_body(self) -> None:
        """Worker body for git polling. Called from HermesApp._run_git_poll @work stub."""
        from hermes_cli.tui.workspace_tracker import WorkspaceUpdated
        import time as _t
        try:
            poller = getattr(self, "_git_poller", None)
            if poller is None:
                return
            _t0 = _t.perf_counter()
            snapshot = poller.poll()
            elapsed_ms = (_t.perf_counter() - _t0) * 1000.0
            self.app.post_message(WorkspaceUpdated(snapshot, poll_elapsed_ms=elapsed_ms))
        except Exception:
            _log.exception("git poll worker crashed")
        finally:
            # TSF-5: marshal flag reset to event loop to prevent race with
            # _trigger_git_poll reading _git_poll_in_flight at L116.
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft3
            _scft3(self.app, self._clear_git_poll_in_flight)

    def _analyze_complexity_body(self, path: str) -> None:
        """Worker body for complexity analysis. Called from HermesApp._analyze_complexity @work stub."""
        try:
            from hermes_cli.tui.workspace_tracker import analyze_complexity
            tracker = getattr(self, "_workspace_tracker", None)
            if tracker is None:
                return
            warning = analyze_complexity(path)
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            _scft(self.app, tracker.set_complexity, path, warning)
            _scft(self.app, self._refresh_workspace_overlay)
        except Exception:
            _log.exception("complexity analysis worker crashed")

    def _refresh_workspace_overlay(self) -> None:
        """Refresh WorkspaceOverlay content if visible. Must run on event loop."""
        from hermes_cli.tui.overlays import WorkspaceOverlay
        tracker = getattr(self, "_workspace_tracker", None)
        if tracker is None:
            return
        try:
            ov = self.app.query_one(WorkspaceOverlay)
            if ov.has_class("--visible"):
                ov.refresh_data(tracker, self.app._last_git_snapshot)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def toggle_workspace(self) -> None:
        """Show/hide WorkspaceOverlay. Body of HermesApp.action_toggle_workspace."""
        from hermes_cli.tui.overlays import WorkspaceOverlay
        try:
            ov = self.app.query_one(WorkspaceOverlay)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        if ov.has_class("--visible"):
            ov.action_dismiss()
        else:
            # Don't cover focus-trapping overlays like AnimConfigPanel —
            # stacking workspace on top strands the underlying modal and
            # pulls focus into unreachable territory.
            if self.app._focus_blocking_overlay_visible():
                return
            self.app._svc_context.dismiss_all_info_overlays()
            tracker = getattr(self, "_workspace_tracker", None)
            if tracker is not None:
                ov.refresh_data(tracker, self.app._last_git_snapshot)
            ov.show_overlay()
            self._sync_workspace_polling_state()
            self._trigger_git_poll()

    def pop_drop_undo_state(self) -> "tuple[str, list] | None":
        """Atomic snapshot+clear; called by action_undo. CMO3-6."""
        with self._drop_undo_lock:
            state = self._last_drop_undo_state
            self._last_drop_undo_state = None
            return state

    # ------------------------------------------------------------------
    # Input change watchers
    # ------------------------------------------------------------------

    def on_text_area_changed(self, event: Any) -> None:
        """Update hint phase when HermesInput (TextArea-based) content changes."""
        if getattr(event, "text_area", None) is not None:
            inp = event.text_area
            if getattr(inp, "id", None) == "input-area":
                if (
                    not getattr(self.app, "agent_running", False)
                    and not getattr(self.app, "command_running", False)
                    and not getattr(self.app, "browse_mode", False)
                    and not bool(getattr(self.app, "status_error", ""))
                    and not any(
                        getattr(self.app, attr) is not None
                        for attr in ("approval_state", "clarify_state", "sudo_state", "secret_state")
                    )
                ):
                    has_content = bool(getattr(inp, "value", ""))
                    self.app._svc_spinner.set_hint_phase("typing" if has_content else "idle")

    def on_input_changed(self, event: Any) -> None:
        """Update hint phase on input content change (typing phase detection)."""
        if getattr(event, "input", None) is not None:
            inp = event.input
            if getattr(inp, "id", None) == "input-area":
                if (
                    not getattr(self.app, "agent_running", False)
                    and not getattr(self.app, "command_running", False)
                    and not getattr(self.app, "browse_mode", False)
                    and not bool(getattr(self.app, "status_error", ""))
                    and not any(
                        getattr(self.app, attr) is not None
                        for attr in ("approval_state", "clarify_state", "sudo_state", "secret_state")
                    )
                ):
                    has_content = bool(getattr(inp, "value", ""))
                    self.app._svc_spinner.set_hint_phase("typing" if has_content else "idle")

    # ------------------------------------------------------------------
    # Size / compact watchers
    # ------------------------------------------------------------------

    def on_size(self, size: Any) -> None:
        """Hide bottom-bar widgets when terminal is too short (height < 12)."""
        from hermes_cli.tui.widgets import HintBar, ImageBar
        try:
            h = size.height
        except AttributeError:  # il-ex-1-exempt: optional attribute; fallback behaviour is correct
            return
        try:
            plain_rule = self.app.query_one("#input-rule-bottom")
            plain_rule.display = h >= 8
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            image_bar = self.app.query_one(ImageBar)
            if h < 10:
                image_bar.styles.display = "none"
            elif image_bar._static_content:
                image_bar.styles.display = "block"
        except (NoMatches, AttributeError):  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            hint_bar = self.app.query_one(HintBar)
            hint_bar.display = h >= 9
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def on_compact(self, value: bool) -> None:
        from hermes_cli.tui.tool_panel import ToolPanel
        from textual.widgets import Static

        # CSS class — requires _classes attr set by DOMNode.__init__
        if hasattr(self.app, "_classes"):
            if value:
                self.app.add_class("density-compact")
            else:
                self.app.remove_class("density-compact")

        # DOM operations require a running app
        try:
            chev = self.app.query_one("#input-chevron", Static)
            chev.update("❯" if value else "❯ ")  # il-glyph-exempt: pre-DSR literal
        except NoMatches:  # il-ex-1-exempt: widget not mounted yet; next compact fire will retry
            pass

        # A1: ToolHeaderBar deleted — sync --compact on ToolPanel directly
        try:
            for tp in self.app.query(ToolPanel):
                tp.set_class(value, "--compact")
        except NoMatches:  # il-ex-1-exempt: widget not mounted yet; next watcher fire repairs
            pass

        try:
            self.sync_compact_visibility()
        except NoMatches:  # il-ex-1-exempt: widget not mounted yet; next watcher fire repairs
            pass

    def sync_compact_visibility(self) -> None:
        from hermes_cli.tui.session_widgets import SessionBar
        compact = self.app.compact
        try:
            sbar = self.app.query_one(SessionBar)
            single = len(getattr(self.app, "_session_records_cache", [])) <= 1
            sbar.display = not (compact and single)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    # ------------------------------------------------------------------
    # Compaction progress watcher
    # ------------------------------------------------------------------

    def on_status_compaction_progress(self, value: float) -> None:
        from hermes_cli.tui.widgets import TitledRule
        if value == 0.0:
            self.app.hooks.fire("on_compact_complete")
        try:
            self.app.query_one("#input-rule", TitledRule).progress = value
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        _cli = getattr(self.app, "cli", None)
        _cfg = getattr(_cli, "_cfg", None) or {}
        _display = _cfg.get("display", {}) if isinstance(_cfg, dict) else {}
        _warn = float(_display.get("compact_warn_threshold", 0.85))
        _crit = float(_display.get("compact_badge_threshold", 0.95))
        if value >= _warn and not self._compact_warn_flashed:
            self._compact_warn_flashed = True
            try:
                self.app.feedback.flash(
                    "hint-bar",
                    f"Context {int(_warn * 100)}% full — /compact available",
                    duration=8.0,
                    priority=5,
                )
            except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — compact-warn flash; next progress tick retries
                pass
        elif value < _warn:
            self._compact_warn_flashed = False
        if value >= _crit and not getattr(self.app, "_compaction_warn_99", False):
            self.app._compaction_warn_99 = True
            try:
                self.app.feedback.flash(
                    "hint-bar",
                    f"Context {int(_crit * 100)}% full — /compact or clear conversation",
                    duration=8.0,
                    priority=8,
                )
            except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — compact-crit flash; next progress tick retries
                pass

    # ------------------------------------------------------------------
    # Voice watchers
    # ------------------------------------------------------------------

    def on_voice_mode(self, value: bool) -> None:
        from hermes_cli.tui.widgets import VoiceStatusBar
        try:
            self.app.query_one(VoiceStatusBar).set_class(value, "active")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        self.app._svc_spinner.set_hint_phase("voice" if value else self.app._svc_spinner.compute_hint_phase())

    def on_voice_recording(self, value: bool) -> None:
        from hermes_cli.tui.widgets import VoiceStatusBar
        try:
            bar = self.app.query_one(VoiceStatusBar)
            if value:
                bar.update_status("● REC")  # il-glyph-exempt: pre-DSR literal
            elif self.app.voice_mode:
                bar.update_status("🎤 Voice mode")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    # ------------------------------------------------------------------
    # Attached images
    # ------------------------------------------------------------------

    def on_attached_images(self, value: list) -> None:
        from hermes_cli.tui.widgets import ImageBar
        try:
            self.app.query_one(ImageBar).update_images(value)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def append_attached_images(self, images: list[Path]) -> None:
        """Keep TUI image state and CLI submit payload in sync."""
        if not images:
            return
        current = list(self.app.attached_images)
        current.extend(images)
        self.app.attached_images = current
        cli = getattr(self.app, "cli", None)
        if cli is not None and hasattr(cli, "_attached_images"):
            cli._attached_images.extend(images)

    def clear_attached_images(self) -> None:
        self.app.attached_images = []
        cli = getattr(self.app, "cli", None)
        if cli is not None and hasattr(cli, "_attached_images"):
            cli._attached_images.clear()

    # ------------------------------------------------------------------
    # Link token insertion
    # ------------------------------------------------------------------

    def _insert_plain_text(self, text: str) -> None:
        """Insert paste remainder at the input cursor without link formatting."""
        try:
            inp = self.app.query_one("#input-area")
        except NoMatches:
            _log.debug("Paste remainder has no mounted input", exc_info=True)
            return
        if hasattr(inp, "insert_text"):
            inp.insert_text(text)
        elif hasattr(inp, "value"):
            inp.value = f"{getattr(inp, 'value', '')}{text}"

    def insert_link_tokens(self, tokens: list[str]) -> None:
        if not tokens:
            return
        try:
            inp = self.app.query_one("#input-area")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        selection = getattr(inp, "selection", None)
        if hasattr(inp, "_location_to_flat") and selection is not None:
            start = end = inp.cursor_pos
            if not selection.is_empty:
                start = inp._location_to_flat(selection.start)
                end   = inp._location_to_flat(selection.end)
        else:
            start = end = getattr(inp, "cursor_position", 0)
            if selection is not None and not selection.is_empty:
                start, end = selection.start, selection.end

        before = inp.value[:start]
        after  = inp.value[end:]
        prefix = "" if not before or before[-1].isspace() else " "
        suffix = "" if not after  or after[0].isspace()  else " "
        payload = prefix + " ".join(tokens) + suffix
        if selection is not None and not selection.is_empty:
            if hasattr(inp, "replace_flat"):
                inp.replace_flat(payload, start, end)
            elif hasattr(inp, "replace"):
                inp.replace(payload, start, end)
        else:
            inp.insert_text(payload)

    # ------------------------------------------------------------------
    # File drop
    # ------------------------------------------------------------------

    @staticmethod
    def drop_path_display(path: Path, cwd: Path) -> str:
        """Format a dropped file path: relative if in cwd/child/parent, else absolute."""
        try:
            return path.relative_to(cwd).as_posix()
        except ValueError:  # il-ex-1-exempt: optional parse; fallback behaviour is correct
            pass
        try:
            rel = _os_mod.path.relpath(path, cwd)
        except ValueError:  # il-ex-1-exempt: optional parse; fallback behaviour is correct
            return path.as_posix()
        depth = 0
        r = rel
        while r.startswith(".."):
            depth += 1
            r = r[3:] if len(r) > 2 else ""
        if depth <= 1:
            return rel.replace(_os_mod.sep, "/")
        return path.as_posix()

    def handle_file_drop(self, paths: list[Path], remainder: str = "") -> None:
        """Route terminal drag-and-drop pasted paths into input bar."""
        try:
            self.handle_file_drop_inner(paths, remainder)
        except Exception:
            _log.exception("handle_file_drop_inner failed")
            self.app._flash_hint("file drop failed — see log for details", 2.0)

    def handle_file_drop_inner(self, paths: list[Path], remainder: str = "") -> None:
        if any(getattr(self.app, attr) is not None for attr in ("approval_state", "clarify_state", "sudo_state", "secret_state")):
            self.app._flash_hint("file drop unavailable while prompt is open", 1.5)
            return

        cwd = self.app.io.get_working_directory()
        cli = getattr(self.app, "cli", None)
        cfg = getattr(cli, "_cfg", None) or {}
        display = cfg.get("display", {}) if isinstance(cfg, dict) else {}
        allow_directory = bool(display.get("drop_directory_as_glob", False))
        link_tokens: list[str] = []
        link_paths: list[Path] = []
        image_paths: list[Path] = []
        rejected: list[str] = []

        for path in paths:
            dropped = classify_dropped_file(path, cwd, allow_directory=allow_directory)
            if dropped.kind == "image":
                image_paths.append(path)
            elif dropped.kind == "directory_glob":
                link_tokens.append(format_link_token(path, cwd) + "/**/*")
                link_paths.append(path)
            elif dropped.kind in ("linkable_text", "directory"):
                link_tokens.append(format_link_token(path, cwd))
                link_paths.append(path)
            elif dropped.kind == "unsupported_binary":
                rejected.append(dropped.reason or "unsupported file type")
            else:
                rejected.append(dropped.reason or dropped.kind)

        if image_paths:
            self.append_attached_images(image_paths)
        if link_tokens:
            self.insert_link_tokens(link_tokens)
            # The input re-detects a re-inserted absolute path as a typed drop;
            # mark it so the drop does not repeat on every change.
            try:
                self.app.query_one("#input-area")._drop_echo_path = link_paths[0]
            except NoMatches:  # il-ex-1-exempt: input not mounted; nothing was inserted, safe to skip
                pass

        if remainder:
            self._insert_plain_text(remainder)

        hint_parts: list[str] = []
        if link_tokens:
            noun = "file" if len(link_tokens) == 1 else "files"
            hint_parts.append(f"linked {len(link_tokens)} {noun}")
        if image_paths:
            noun = "image" if len(image_paths) == 1 else "images"
            hint_parts.append(f"attached {len(image_paths)} {noun}")
        if rejected:
            noun = "item" if len(rejected) == 1 else "items"
            hint_parts.append(f"dropped {len(rejected)} unsupported {noun}")

        if hint_parts:
            self.app._flash_hint(" · ".join(hint_parts), 1.2)

    # ------------------------------------------------------------------
    # Overlay state watchers
    # ------------------------------------------------------------------

    def _get_interrupt_overlay(self):
        """Return the canonical InterruptOverlay instance, or None if not mounted."""
        from hermes_cli.tui.overlays import InterruptOverlay
        try:
            return self.app.query_one(InterruptOverlay)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return None

    def _post_interrupt_focus(self) -> None:
        """Restore focus after any interrupt dismissal.  # il-glyph-exempt: pre-DSR literal

        Priority: input-area (if not agent-running) → app root.
        Called unconditionally from every on_*_state(None) branch.
        """
        try:
            if not self.app.agent_running and not getattr(self.app, "command_running", False):
                self.app.call_after_refresh(self.app.query_one("#input-area").focus)
            else:
                # Agent still running: return focus to screen (App.focus() doesn't exist
                # in Textual 8.x; screen.focus() is the correct call).
                self.app.call_after_refresh(self.app.screen.focus)
        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — post-interrupt focus restore; next user action restores focus
            pass

    def on_clarify_state(self, value: "ChoiceOverlayState | None") -> None:
        from hermes_cli.tui.overlays import InterruptKind
        from hermes_cli.tui.overlays._adapters import make_clarify_payload
        ov = self._get_interrupt_overlay()
        if ov is not None:
            if value is not None:
                ov.present(make_clarify_payload(self.app, value), replace=True)
                self.app._hide_completion_overlay_if_present()
                self.app._dismiss_floating_panels()
                self.app.call_after_refresh(ov.focus)
            else:
                ov.hide_if_kind(InterruptKind.CLARIFY)
                self._post_interrupt_focus()
        self.app._svc_spinner.set_hint_phase(self.app._svc_spinner.compute_hint_phase())

    def on_approval_state(self, value: "ChoiceOverlayState | None") -> None:
        from hermes_cli.tui.overlays import InterruptKind
        from hermes_cli.tui.overlays._adapters import make_approval_payload
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
            self.app.query_one(DrawbrailleOverlay).signal("waiting" if value is not None else "thinking")
        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — drawbraille overlay signal; visual hint only, no state effect
            pass
        ov = self._get_interrupt_overlay()
        if ov is not None:
            if value is not None:
                ov.present(make_approval_payload(self.app, value), replace=True)
                self.app._hide_completion_overlay_if_present()
                self.app._dismiss_floating_panels()
                self.app.call_after_refresh(ov.focus)
            else:
                ov.hide_if_kind(InterruptKind.APPROVAL)
                self._post_interrupt_focus()
        elif value is not None:
            # No overlay to show the prompt: deny now so the waiting thread does not
            # sit out its 60 s deadline.
            _log.error("on_approval_state: interrupt overlay absent; denying approval")
            try:
                value.response_queue.put("deny")
            except Exception:
                _log.warning("on_approval_state: deny put failed", exc_info=True)
        self.app._svc_spinner.set_hint_phase(self.app._svc_spinner.compute_hint_phase())

    def on_highlighted_candidate(self, c: Any) -> None:
        """Route highlighted candidate to PreviewPanel (PathCandidate only)."""
        try:
            from hermes_cli.tui.preview_panel import PreviewPanel as _PP
            from hermes_cli.tui.path_search import PathCandidate as _PC
            panel = self.app.query_one(_PP)
            panel.candidate = c if isinstance(c, _PC) else None
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
            comp = self.app.query_one(_CO)
            if c is None:
                comp.add_class("--no-preview")
            else:
                comp.remove_class("--no-preview")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def on_sudo_state(self, value: "SecretOverlayState | None") -> None:
        from hermes_cli.tui.overlays import InterruptKind
        from hermes_cli.tui.overlays._adapters import make_sudo_payload
        ov = self._get_interrupt_overlay()
        if ov is not None:
            if value is not None:
                ov.present(make_sudo_payload(self.app, value), replace=True)
                self.app._dismiss_floating_panels()
            else:
                ov.hide_if_kind(InterruptKind.SUDO)
                self._post_interrupt_focus()
        self.app._svc_spinner.set_hint_phase(self.app._svc_spinner.compute_hint_phase())

    def on_secret_state(self, value: "SecretOverlayState | None") -> None:
        from hermes_cli.tui.overlays import InterruptKind
        from hermes_cli.tui.overlays._adapters import make_secret_payload
        ov = self._get_interrupt_overlay()
        if ov is not None:
            if value is not None:
                ov.present(make_secret_payload(self.app, value), replace=True)
                self.app._dismiss_floating_panels()
            else:
                ov.hide_if_kind(InterruptKind.SECRET)
                self._post_interrupt_focus()
        self.app._svc_spinner.set_hint_phase(self.app._svc_spinner.compute_hint_phase())

    # ------------------------------------------------------------------
    # Status error watcher
    # ------------------------------------------------------------------

    def on_status_error(self, value: str) -> None:
        """Update TitledRule error state and hint phase when error changes."""
        from hermes_cli.tui.widgets import TitledRule
        try:
            self.app.query_one("#input-rule", TitledRule).set_error(bool(value))
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        self.app._svc_spinner.set_hint_phase(self.app._svc_spinner.compute_hint_phase())
        # A1: ERROR phase is orthogonal — save/restore previous phase
        from hermes_cli.tui.agent_phase import Phase as _Phase
        if value:
            if getattr(self.app, "status_phase", _Phase.IDLE) != _Phase.ERROR:
                self._phase_before_error = getattr(self.app, "status_phase", _Phase.IDLE)
            self.app.status_phase = _Phase.ERROR
            self.app.hooks.fire("on_error_set", error=value)
        else:
            self.app.status_phase = self._phase_before_error or _Phase.IDLE
            self._phase_before_error = ""
            self.app.hooks.fire("on_error_clear")
        # E-1: propagate error text to HermesInput error_state
        try:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one("#input-area", HermesInput)
            inp.error_state = value if value else None
        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — input error_state propagation; next status_error change retries
            pass
        # A3-2: route error message to HintBar for prominent left-side display
        try:
            if value:
                self.app.feedback.flash(
                    "hint-bar",
                    f"⚠ {value}",  # il-glyph-exempt: pre-DSR literal
                    duration=9999,
                    priority=10,
                )
            else:
                self.app.feedback.cancel("hint-bar")
        except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — hint-bar flash on error; next error change retries
            pass

    def auto_clear_status_error(self, expected: str) -> None:
        """Clear status_error if it still matches *expected*."""
        self.app._status_error_timer = None
        if self.app.status_error == expected:
            self.app.status_error = ""

    # ------------------------------------------------------------------
    # Undo state watcher
    # ------------------------------------------------------------------

    def on_undo_state(self, value: "UndoOverlayState | None") -> None:
        from hermes_cli.tui.overlays import InterruptKind
        from hermes_cli.tui.overlays._adapters import make_undo_payload
        ov = self._get_interrupt_overlay()
        if ov is not None:
            if value is not None:
                # Undo preempts any currently-visible interrupt; prior resumes
                # when undo resolves (queue-front insert).
                ov.present(make_undo_payload(self.app, value), preempt=True)
                self.app._dismiss_floating_panels()
            else:
                ov.hide_if_kind(InterruptKind.UNDO)
                self._post_interrupt_focus()
        try:
            inp = self.app.query_one("#input-area")
            if value is not None:
                inp.disabled = True
                try:
                    inp._set_input_locked(True)
                except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — input lock-on during undo overlay; disabled flag is primary signal
                    pass
            elif not self.app.agent_running and not self.app.command_running:
                inp.disabled = False
                try:
                    inp._set_input_locked(False)
                except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — input lock-off after undo dismissal; disabled flag is primary signal
                    pass
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        if value is None:
            self.app._pending_undo_panel = None
