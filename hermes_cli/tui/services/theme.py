"""Skin application, flash_hint, copy_with_hint service extracted from _app_theme.py."""
from __future__ import annotations

import time as _time
import logging
import threading
import weakref
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from textual.css.query import NoMatches

from .base import AppService
from .feedback import WARN as _WARN
from hermes_cli.tui.io_boundary import safe_run
from hermes_cli.tui import osc52 as _osc52
from hermes_cli.tui.osc52 import CopyResult
from hermes_cli.tui import theme_manager as _theme_manager
from hermes_cli.tui.theme_manager import SkinValidationError

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

logger = logging.getLogger(__name__)
_log = logger  # canonical alias per project convention

# NOTE: get_css_variables() is NOT migrated here. Textual calls it via
# super().get_css_variables() on App; it must remain on the mixin/App class.

# SKN-13: braille-spinner frame sets keyed by skin spinner.style value.
SPINNER_FRAMES: dict[str, tuple[str, ...]] = {
    "dots":   ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"),
    "bounce": ("⠁", "⠂", "⠄", "⠂"),
    "pulse":  ("·", "•", "●", "•"),  # il-glyph-exempt: spinner frame literals; this IS the registry source
}

# SKN3-STRUCT: registry of cache-invalidation callables.  Consumers that own a
# cache keyed against the *resolved* skin colour (vs. the raw $-ref reactive)
# register here so every interactive skin swap walks one list, not N call sites.
# SKN4-6: bound methods stored as WeakMethod so widgets don't leak across re-mounts.
_skin_consumers: list[weakref.WeakMethod | Callable[[], None]] = []
# TSF-6: guards concurrent append/remove/iteration of _skin_consumers from any thread.
_skin_consumers_lock: "threading.Lock" = threading.Lock()


def _is_dead(entry: "weakref.WeakMethod | Callable[[], None]") -> bool:
    """True only if *entry* is a WeakMethod whose referent has been GC'd."""
    return isinstance(entry, weakref.WeakMethod) and entry() is None


def _consumer_matches(
    entry: "weakref.WeakMethod | Callable[[], None]",
    cb: "Callable[[], None]",
) -> bool:
    """True when *entry* is alive AND its resolved callable equals *cb*.

    Uses equality (not identity) — bound methods compare equal when
    ``(method.__func__, method.__self__)`` match, even across separate
    attribute accesses that produce distinct bound-method objects.
    Dead WeakMethod entries always return False (they cannot match *cb*).
    """
    if isinstance(entry, weakref.WeakMethod):
        resolved = entry()
        if resolved is None:
            return False  # dead — do NOT treat as a match for cb
        return resolved == cb
    return entry == cb


def register_skin_consumer(cb: Callable[[], None]) -> None:
    """Register *cb* to be called on every `apply_skin` / `apply_named_skin`.

    Callable must be idempotent; it may be invoked even if the new skin is
    identical to the old.  Errors raised by *cb* are logged at WARNING and
    do not abort the refresh walk.

    SKN4-6: bound methods are stored as weakref.WeakMethod; module-level
    callables are stored strongly.  Dedup uses equality so bound-method
    duplicates are detected across separate attribute accesses.
    """
    # SKN4-6: use WeakMethod only for Python bound methods (inspect.ismethod or
    # callable with __func__); builtin methods (set.clear, lru_cache.cache_clear)
    # are not weakly referenceable via WeakMethod — store them strongly.
    import inspect
    ref: weakref.WeakMethod | Callable[[], None] = (
        weakref.WeakMethod(cb) if inspect.ismethod(cb) else cb
    )
    with _skin_consumers_lock:
        # Dedup: compare by equality — bound methods equal when (func, self) match
        for entry in _skin_consumers:
            if _consumer_matches(entry, cb):
                return
        _skin_consumers.append(ref)


def unregister_skin_consumer(cb: Callable[[], None]) -> None:
    """Remove *cb* if present; no-op and debug-logged otherwise.

    H-STA-1: uses equality (not identity) to match bound methods, and prunes
    dead WeakMethod entries as a side effect.
    """
    with _skin_consumers_lock:
        before = len(_skin_consumers)
        _skin_consumers[:] = [
            entry for entry in _skin_consumers
            if not _is_dead(entry) and not _consumer_matches(entry, cb)
        ]
        if len(_skin_consumers) == before:
            _log.debug("unregister_skin_consumer: no entry matched for %r", cb)


def refresh_skin_consumers() -> None:
    """Walk _skin_consumers, swallow per-callback errors at WARNING.

    Must be called on the Textual event loop thread. Raises RuntimeError if
    called from a background thread (G-5: prevents off-loop consumer callbacks).

    Producers that own caches keyed on resolved skin colour should register via
    register_skin_consumer; this helper is the single replay point.

    SKN4-6 / M-STA-2: dereferences WeakMethod entries; prunes dead entries
    in-place before dispatching so the registry stays bounded.
    
    Re-entrancy: callbacks MUST NOT assume that register_skin_consumer(other_cb)
    called from inside their body will fire `other_cb` on this refresh cycle;
    it will fire on the next call. Snapshot is taken under the lock and released
    before dispatch.
    """
    import threading as _threading
    if _threading.current_thread() is not _threading.main_thread():
        raise RuntimeError(
            "refresh_skin_consumers must run on the Textual event loop thread"
        )
    with _skin_consumers_lock:
        # M-STA-2: prune dead WeakMethod entries while snapshotting
        live = [e for e in _skin_consumers if not _is_dead(e)]
        _skin_consumers[:] = live
        snapshot = list(live)
    for entry in snapshot:
        cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
        if cb is None:
            continue  # DA-I AC#6: race — entry became dead after snapshot; skip silently (safe to skip)
        try:
            cb()
        except Exception:
            logger.warning("skin consumer %r failed; removing from registry", cb, exc_info=True)
            with _skin_consumers_lock:
                try:
                    _skin_consumers.remove(entry)
                except ValueError:  # il-ex-1-exempt: entry already removed by a concurrent prune call; safe to skip
                    pass


class ThemeService(AppService):
    """
    Skin application, hint flash, clipboard copy helpers.
    Migrated from _ThemeMixin in _app_theme.py.

    Methods:
      apply_skin           — apply skin dict or Path
      _apply_override_dict — apply override dict live
      refresh_slash_commands
      get_selected_text    — selection helper (was _get_selected_text)
      populate_slash_commands  — was _populate_slash_commands
      flash_hint           — was _flash_hint
      set_status_error
      copy_text_with_hint  — was _copy_text_with_hint
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        # SVC5-2: tracked handle for set_status_error auto-clear timer
        self._auto_clear_token: "object | None" = None
        # SKN3-STRUCT: first-construction hook to register module-level caches.
        # Producers can't register at import time (services/theme.py imports them).
        from hermes_cli.tui import animation as _animation
        _animation._register_animation_skin_consumers()

    def teardown(self) -> None:
        tok = self._auto_clear_token
        if tok is not None:
            try:
                tok.stop()
            except Exception:  # il-ex-1-exempt: expected — auto-clear timer already expired or cancelled; safe to skip
                _log.debug("ThemeService.teardown: auto_clear_token.stop failed", exc_info=True)
            self._auto_clear_token = None
        try:
            self.app._theme_manager.stop_hot_reload()
        except Exception:  # il-ex-1-exempt: theme_manager absent in test stubs or already torn down; safe to skip
            pass

    # --- Theme / skin system ---

    def apply_skin(self, skin_vars: "dict[str, str] | Path") -> None:
        """Apply a skin as CSS variable overrides. Safe to call via call_from_thread."""
        app = self.app
        if isinstance(skin_vars, dict):
            app._theme_manager.load_dict(skin_vars)
        else:
            app._theme_manager.load([skin_vars])
        self._refresh_runtime_skin_consumers()

    def apply_named_skin(self, name: str) -> bool:
        """Apply a registered skin name and refresh all live skin consumers."""
        ok = self.app._theme_manager.load_skin(name)
        if ok:
            self._refresh_runtime_skin_consumers()
        return ok

    def _refresh_runtime_skin_consumers(self) -> None:
        """Schedule a deferred skin refresh; returns immediately (SVC-13).

        DA-I M5: invalidate the get_css_variables() cache now, before the
        deferred refresh fires, so any synchronous callers between here and the
        refresh see a fresh result.
        """
        _app = self.app
        if _app is not None:
            _app._css_variables_cache = None
        self.app.call_after_refresh(self._do_refresh_runtime_skin_consumers)

    def _do_refresh_runtime_skin_consumers(self) -> None:
        """Refresh runtime/animation state after a skin change.

        L-4: Consumer walk is owned by `refresh_skin_consumers`; this method
        only refreshes runtime/animation state. Call sites that need the
        consumer walk should call refresh_skin_consumers() first (or rely on
        apply() → refresh_skin_consumers() dispatching it).
        """
        from hermes_cli.tui.widgets.status_bar import clear_hint_cache as _clear_hint_cache
        from hermes_cli.tui.widgets import StatusBar, StreamingCodeBlock
        from hermes_cli.tui.tool_blocks import ToolBlock
        app = self.app
        # HB2-M2: use _clear_hint_cache() so FIFO eviction logic is consistent
        _clear_hint_cache()
        try:
            sb = app.query_one(StatusBar)
            sb._idle_tips_cache = None
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        try:
            from hermes_cli.tui.completion_list import VirtualCompletionList
            app.query_one(VirtualCompletionList).refresh_theme()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.warning("Completion list theme refresh failed", exc_info=True)
        try:
            from hermes_cli.tui.preview_panel import PreviewPanel
            app.query_one(PreviewPanel).refresh_theme()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.warning("Preview panel theme refresh failed", exc_info=True)
        for block in app.query(ToolBlock):
            try:
                block.refresh_skin()
            except Exception:
                logger.warning("ToolBlock theme refresh failed", exc_info=True)
        css = app.get_css_variables()
        for block in app.query(StreamingCodeBlock):
            try:
                block.refresh_skin(css)
            except Exception:
                logger.warning("StreamingCodeBlock theme refresh failed", exc_info=True)
        from hermes_cli.tui.widgets.message_panel import MessagePanel, ReasoningPanel
        for mp in app.query(MessagePanel):
            if mp._response_engine is not None:
                try:
                    mp._response_engine.refresh_skin(css)
                except Exception:
                    logger.warning("ResponseFlowEngine skin refresh failed", exc_info=True)
        for rp in app.query(ReasoningPanel):
            if rp._reasoning_engine is not None:
                try:
                    rp._reasoning_engine.refresh_skin(css)
                except Exception:
                    logger.warning("ReasoningFlowEngine skin refresh failed", exc_info=True)
        from hermes_cli.tui.widgets.thinking import ThinkingWidget
        for tw in app.query(ThinkingWidget):
            try:
                tw._refresh_colors()
            except Exception:
                logger.warning("ThinkingWidget skin refresh failed", exc_info=True)
        try:
            from textual.css.query import NoMatches as _NoMatches
            overlay = self.app.query_one("DrawbrailleOverlay")
            overlay._orchestrator.reset_sdf_failure()
        except _NoMatches:  # il-ex-1-exempt: overlay not mounted at startup; expected
            pass  # overlay not mounted — expected at startup
        self._refresh_branding()

    def _refresh_branding(self) -> None:
        """Push skin branding fields (agent_name, prompt_symbol, startup banner) to live widgets."""
        app = self.app
        try:
            from hermes_cli.skin_engine import get_active_skin
            skin = get_active_skin()
        except Exception:
            logger.debug("_refresh_branding: get_active_skin failed", exc_info=True)
            return

        # 1. Nameplate agent name + skin colors
        try:
            from hermes_cli.tui.widgets import AssistantNameplate
            np = app.query_one(AssistantNameplate)
            new_name = skin.get_branding("agent_name", "Hermes")
            np.set_name(new_name)
            np.refresh_skin_colors()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.debug("_refresh_branding: nameplate update failed", exc_info=True)

        # 2. Input chevron glyph (NORMAL mode only; other modes have fixed glyphs)
        try:
            from hermes_cli.tui.input.widget import HermesInput
            from hermes_cli.tui.input._mode import InputMode
            hi = app.query_one(HermesInput)
            new_glyph = skin.get_branding("prompt_symbol", "❯ ")  # il-glyph-exempt: pre-DSR literal
            from hermes_cli.tui.input import widget as _input_widget
            _input_widget._CHEVRON_GLYPHS[InputMode.NORMAL] = new_glyph
            if hi._mode == InputMode.NORMAL:
                hi._sync_chevron_to_mode(InputMode.NORMAL)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.debug("_refresh_branding: chevron update failed", exc_info=True)

        # 3. Startup banner — replace with new skin's logo + hero art
        try:
            from hermes_cli.tui.widgets import StartupBannerWidget
            from hermes_cli.banner import (
                resolve_banner_logo_assets,
                resolve_banner_hero_assets,
                render_banner_logo_text,
                render_banner_hero_text,
            )
            from rich.text import Text as _Text
            from rich.columns import Columns as _Columns
            from rich.console import Console as _Console
            from io import StringIO as _StringIO

            markup_logo, _ = resolve_banner_logo_assets()
            markup_hero, _ = resolve_banner_hero_assets()
            logo_text = render_banner_logo_text(markup_logo)
            hero_text = render_banner_hero_text(markup_hero)

            # Compose logo above hero into a single Rich Text block
            combined = _Text()
            combined.append_text(logo_text)
            combined.append("\n")
            combined.append_text(hero_text)

            bw = app.query_one(StartupBannerWidget)
            if bw.display:
                bw.set_frame(combined)
            else:
                # Widget still hidden (TTE hasn't started): pre-load content
                # silently so there's no flash of static art before animation.
                bw.write_static_content(combined)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.debug("_refresh_branding: startup banner update failed", exc_info=True)

        # 4. Spinner style — apply skin's preferred frame set to app._spinner_frames
        try:
            style = skin.get_spinner_style() if hasattr(skin, "get_spinner_style") else None
            frames = SPINNER_FRAMES.get(style or "dots", SPINNER_FRAMES["dots"])
            app._spinner_frames = frames
            # SKN5-14: reset spinner index via SpinnerService (single owner for app._spinner_idx)
            svc = getattr(app, "_svc_spinner", None)
            if svc is not None:
                svc.reset_frame_index()
            else:
                app._spinner_idx = 0
        except Exception:
            logger.debug("_refresh_branding: spinner style update failed", exc_info=True)

    def _apply_override_dict(self, overrides: "dict") -> bool:
        """Apply an override dict live without reloading the skin from disk.

        SKN5-4: wrap in try/except and return True on success, False on error.
        Errors are logged at WARNING level; callers can inspect the return value.
        SKN5-9: structural validation — atomic check → validate → mutate → walk.
        L-6: validate_skin_payload runs before any mutation so bad hex values
        are rejected without touching _css_vars state.
        L-3: SkinValidationError (user-input failure) is swallowed + warns;
        any other exception re-raises (fail-loud per CLAUDE.md Rule 12).
        """
        tm = getattr(self.app, "_theme_manager", None)
        if tm is None:
            return False
        if not isinstance(overrides, dict):
            _log.warning("_apply_override_dict: overrides must be a dict, got %s", type(overrides).__name__)
            return False
        for section in ("vars", "component_vars"):
            section_val = overrides.get(section, {})
            if section_val and not isinstance(section_val, dict):
                _log.warning(
                    "_apply_override_dict: overrides[%r] must be a dict, got %s",
                    section, type(section_val).__name__,
                )
                return False
        # L-6: validate before mutating; bypass_load() callers skip load()'s validation
        try:
            _theme_manager.validate_skin_payload(
                {"vars": overrides.get("vars", {}),
                 "component_vars": overrides.get("component_vars", {})},
                source="override",
                warn_missing=False,
            )
        except SkinValidationError as exc:  # il-ex-1-exempt: typed user-input failure; logged in handler body via _log.warning
            _log.warning("skin override rejected: %s", exc)
            return False
        try:
            tm._apply_overrides(overrides)
            if not tm.apply():
                _log.warning("[THEME] apply() failed in _apply_override_dict; CSS not refreshed")
            self._refresh_runtime_skin_consumers()
            return True
        except SkinValidationError as exc:  # il-ex-1-exempt: typed user-input failure; logged in handler body via _log.warning
            # L-3: user-input failure — swallow and warn; state unchanged
            _log.warning("_apply_override_dict: apply failed: skin validation: %s", exc)
            return False
        except Exception:
            # L-3: programmer error — log full traceback and re-raise
            _log.exception("_apply_override_dict: apply failed: unexpected error")
            raise

    def refresh_slash_commands(self, extra: "list[str] | None" = None) -> None:
        """Update the slash command list after plugins are loaded."""
        self.populate_slash_commands(extra)
        app = self.app
        try:
            from hermes_cli.tui.overlays import HelpOverlay as _HO
            app.query_one(_HO)._refresh_commands_cache()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass  # overlay not mounted yet — expected during early startup
        except Exception:
            _log.warning("services.theme: refresh failed unexpectedly", exc_info=True)

    # --- Clipboard / selection helpers ---

    def get_selected_text(self) -> "str | None":
        """Return selected text from the screen, or None."""
        try:
            result = self.app.screen.get_selected_text()
            return result if result else None
        except Exception:  # il-ex-1-exempt: swallow
            return None

    # --- Slash command wiring ---

    def populate_slash_commands(self, extra: "list[str] | None" = None) -> None:
        """Feed the canonical command list from COMMAND_REGISTRY into HermesInput."""
        app = self.app
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from hermes_cli.commands import COMMAND_REGISTRY, SUBCOMMANDS, SUBCOMMAND_DESCRIPTIONS
            names: list[str] = []
            for cmd in COMMAND_REGISTRY:
                if cmd.gateway_only:
                    continue
                names.append(f"/{cmd.name}")
                for alias in getattr(cmd, "aliases", []):
                    names.append(f"/{alias}")
            descs: dict[str, str] = {}
            args_hints: dict[str, str] = {}
            keybind_hints: dict[str, str] = {}
            for cmd in COMMAND_REGISTRY:
                if cmd.gateway_only:
                    continue
                cmd_desc = getattr(cmd, "description", "") or ""
                cmd_args = getattr(cmd, "args_hint", "") or ""
                cmd_keybind = getattr(cmd, "keybind_hint", "") or ""
                descs[f"/{cmd.name}"] = cmd_desc
                args_hints[f"/{cmd.name}"] = cmd_args
                keybind_hints[f"/{cmd.name}"] = cmd_keybind
                for alias in getattr(cmd, "aliases", []):
                    descs[f"/{alias}"] = cmd_desc
                    args_hints[f"/{alias}"] = cmd_args
                    keybind_hints[f"/{alias}"] = cmd_keybind
            if extra:
                names.extend(extra)
            try:
                inp = app.query_one(_HI)
                inp.set_slash_commands(names)
                inp.set_slash_descriptions(descs)
                inp.set_slash_args_hints(args_hints)
                inp.set_slash_keybind_hints(keybind_hints)
                inp.set_slash_subcommands(dict(SUBCOMMANDS))
                inp.set_slash_subcommand_descriptions(dict(SUBCOMMAND_DESCRIPTIONS))
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
        except Exception:
            _log.warning("populate_slash_commands failed; slash autocomplete may be empty", exc_info=True)

    # --- Skill wiring ---

    def populate_skills(self) -> None:
        """Scan installed skills and push SkillCandidate list to HermesInput + KNOWN_SKILLS."""
        app = self.app
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            inp = app.query_one(_HI)
        except NoMatches:  # il-ex-1-exempt: swallow
            # NoMatches is expected in headless/gateway mode where HermesInput
            # is not mounted. populate_skills is a no-op in that case.
            logger.debug("populate_skills: HermesInput not mounted, skipping")
            return
        try:
            from agent.skill_commands import get_skill_commands
            from hermes_cli.tui.types import SkillCandidate
            from hermes_cli.tui.app_constants import refresh_known_skills
            skill_cmds = get_skill_commands()
            candidates = []
            for cmd_key, info in skill_cmds.items():
                bare_name = cmd_key.lstrip("/")
                try:
                    candidate = SkillCandidate.from_skill_info(bare_name, info)
                    candidates.append(candidate)
                except Exception:
                    logger.debug("populate_skills: failed to build candidate for %s", cmd_key, exc_info=True)
            inp.set_skills(candidates)
            refresh_known_skills(c.name for c in candidates)
        except Exception:
            logger.debug("populate_skills: failed", exc_info=True)

    # --- Copy/paste feedback ---

    def flash_hint(self, text: str, duration: float = 1.5) -> None:
        """Flash *text* in the HintBar for *duration* seconds, then restore."""
        self.app.feedback.flash("hint-bar", text, duration=duration)

    def set_status_error(self, msg: str, auto_clear_s: float = 0.0) -> None:
        """Persistent StatusBar error. Thread-safety: must be called from the event loop."""
        app = self.app
        app.status_error = msg
        flash_duration = auto_clear_s if 0 < auto_clear_s <= 2.5 else 2.5
        # VOC-1: level=_WARN adds ⚠ prefix; no literal glyph in msg
        self.app._flash_hint(msg, flash_duration, level=_WARN)
        if auto_clear_s > 0:
            # SVC5-2: cancel any existing auto-clear before scheduling a new one
            if self._auto_clear_token is not None:
                try:
                    self._auto_clear_token.stop()
                except Exception:  # il-ex-1-exempt: timer may already be stopped; safe to ignore, intentional_fire_and_forget
                    pass
            self._auto_clear_token = app._track_timer(
                auto_clear_s,
                lambda: setattr(app, "status_error", ""),
                name="theme.status_error_autoclear",
            )

    def copy_text_with_hint(self, text: str) -> None:
        """Copy *text* to clipboard via all available channels and flash a truthful outcome hint."""
        app = self.app
        app._clipboard = text
        sync_outcomes: list[CopyResult] = []

        # --- Channel 1: OSC 52 (serialised via app._write_osc — SVC5-5) ---
        sync_outcomes.append(app._write_osc(text))

        # --- Channel 2: Textual copy_to_clipboard (synchronous, pyperclip) ---
        if app._clipboard_available:
            input_bytes = len(text.encode("utf-8"))
            try:
                app.copy_to_clipboard(text)
                # copy_to_clipboard has no return value; success inferred from absence of exception.
                sync_outcomes.append(CopyResult(True, input_bytes, input_bytes, False))
            except Exception:
                _log.warning("textual copy_to_clipboard failed", exc_info=True)
                sync_outcomes.append(CopyResult(False, 0, input_bytes, False))

        # --- Channel 3: xclip fallback (async subprocess) ---
        elif app._xclip_cmd:
            char_count = len(text)
            input_bytes = len(text.encode("utf-8"))

            def _on_xclip_success(*_: object) -> None:
                outcomes = sync_outcomes + [
                    CopyResult(True, input_bytes, input_bytes, False)
                ]
                self._dispatch_copy_feedback(outcomes, char_count)

            def _on_xclip_error(exc: object, _stderr: str) -> None:
                _log.warning("xclip copy failed: %s", exc)
                outcomes = sync_outcomes + [
                    CopyResult(False, 0, input_bytes, False)
                ]
                self._dispatch_copy_feedback(outcomes, char_count)

            safe_run(
                app,
                app._xclip_cmd,
                timeout=2,
                input_bytes=text.encode(),
                capture=False,
                on_success=_on_xclip_success,
                on_error=_on_xclip_error,
            )
            return  # feedback dispatched in callbacks; do not fall through

        else:
            self.set_status_error("no clipboard — install xclip or xsel", auto_clear_s=0)
            return

        self._dispatch_copy_feedback(sync_outcomes, len(text))

    def _dispatch_copy_feedback(
        self, outcomes: "list[CopyResult]", char_count: int
    ) -> None:
        """Flash a truthful hint based on the aggregated channel outcomes."""
        if not any(o.success for o in outcomes):
            self.set_status_error("copy failed — see log", auto_clear_s=2.5)
            return
        truncated = any(o.success and o.truncated for o in outcomes)
        if truncated:
            worst = min(o.truncation_ratio for o in outcomes if o.success and o.truncated)
            self.app._flash_hint(
                f"⎘  {int(char_count * worst)}/{char_count} chars copied (truncated to terminal cap)",
                1.2,
                key="copy-truncated",
                priority=2,
            )
        else:
            self.app._flash_hint(
                f"⎘  {char_count} chars copied",
                1.2,
                key="copy-ok",
                priority=1,
            )
