"""InterruptOverlay — canonical interrupt fan-in for R3 Phase B.  # il-glyph-exempt: pre-DSR literal

Replaces 7 legacy interrupt widgets (ClarifyWidget, ApprovalWidget, SudoWidget,
SecretWidget, UndoConfirmOverlay, NewSessionOverlay, MergeConfirmOverlay)
with a single variant-dispatched pre-mounted overlay.

Spec: /home/xush/.hermes/2026-04-22-tui-v2-R3-overlay-consolidation-spec.md §2.2 / §4.2.

Design:
- Single pre-mounted ``InterruptOverlay`` with ``current_kind: InterruptKind | None``
  reactive. ``present(payload, replace=False)`` is the entry point. When another
  payload is active, new ones queue FIFO unless ``replace=True``.
- ``countdown_s is None`` → no countdown strip; the 2 session-flow kinds
  (NEW_SESSION / MERGE_CONFIRM) skip the tick path entirely.
- Urgency → border class mapping (``--urgency-info|warn|danger``).
- Variant rendering is dispatched to ``_render_<kind>()`` methods which mount
  kind-specific child widgets into the ``#interrupt-body`` container. Old
  per-variant state (diff panel, masked input, session form, merge buttons)
  is preserved verbatim in the variant renderers.

NEW_SESSION and MERGE_CONFIRM use ``countdown_s=None`` intentionally. These
are user-initiated flows (invoked by the user pressing a session button), not
agent-driven interrupts, so there is no agent-side timeout. SLASH_CONFIRM
is user-initiated and uses a countdown to cancel unattended destructive commands.
"""

from __future__ import annotations

import logging
import queue
import time as _time
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Input, Static

from hermes_cli.tui.animation import lerp_color
from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.widgets.renderers import CopyableRichLog

if TYPE_CHECKING:
    from hermes_cli.tui.state import (
        ChoiceOverlayState,
        SecretOverlayState,
        UndoOverlayState,
    )

_log = logging.getLogger(__name__)

# ── InterruptKind ────────────────────────────────────────────────────────────


class InterruptKind(str, Enum):
    """Variant discriminator for InterruptOverlay.

    Inherits ``str`` (StrEnum-equivalent for py<3.11 compat) — compared by
    string value so ``_AliasMeta`` can match on plain strings.
    """

    CLARIFY = "clarify"
    APPROVAL = "approval"
    SUDO = "sudo"
    SECRET = "secret"
    UNDO = "undo"
    NEW_SESSION = "new-session"
    MERGE_CONFIRM = "merge-confirm"
    SLASH_CONFIRM = "slash-confirm"


_COUNTDOWN_ALLOWED: frozenset["InterruptKind"] = frozenset({InterruptKind.CLARIFY, InterruptKind.SLASH_CONFIRM})

# ── Payload dataclasses ─────────────────────────────────────────────────────


@dataclass
class InterruptChoice:
    """A single selectable option in an interrupt."""

    id: str
    label: str
    is_primary: bool = False
    is_destructive: bool = False


@dataclass
class InputSpec:
    """Input field spec for SUDO / SECRET / NEW_SESSION kinds."""

    masked: bool = False
    placeholder: str = ""
    max_len: int = 0
    validator: Callable[[str], "str | None"] | None = None


@dataclass
class InterruptPayload:
    """Variant-dispatched payload for InterruptOverlay.present()."""

    kind: InterruptKind
    title: str = ""
    subtitle: str = ""
    countdown_s: float | None = None
    urgency: str = "info"  # "info" | "warn" | "danger"
    choices: list[InterruptChoice] = field(default_factory=list)
    selected: int = 0
    diff_text: str | None = None
    input_spec: InputSpec | None = None
    # Kind-specific extras
    user_text: str = ""           # UNDO echo
    has_checkpoint: bool = False  # UNDO
    session_id: str = ""          # MERGE_CONFIRM
    diff_stat: str = ""           # MERGE_CONFIRM
    # Callback. str="" means cancelled / timed out.
    on_resolve: Callable[[str], None] | None = None
    # Deadline epoch (set by present() if countdown_s is not None).
    deadline: float = 0.0
    # C-1: snapshot of remaining seconds when preempted; -1 = fresh (not preempted)
    _remaining_on_preempt: int = field(default=-1, init=False, repr=False)
    _focus_caller_on_first_show: "Widget | None" = field(default=None, init=False, repr=False)

    @property
    def remaining(self) -> int:
        if self.deadline <= 0:
            return 0
        return max(0, int(self.deadline - _time.monotonic()))

    @property
    def expired(self) -> bool:
        if self.deadline <= 0:
            return False
        return _time.monotonic() >= self.deadline


# ── InterruptOverlay ─────────────────────────────────────────────────────────


_URGENCY_CLASSES = {
    "info":   "--urgency-info",
    "warn":   "--urgency-warn",
    "danger": "--urgency-danger",
}

_MAX_QUEUE_DEPTH = 8


class InterruptOverlay(ModalOverlayMixin, Widget, can_focus=True):
    """Single pre-mounted overlay fan-in for all 7 interrupt kinds."""

    # Permanent widget — lives in the DOM across multiple interrupt activations.
    # Push/pop in _activate / _teardown_current instead of on_mount / on_unmount.
    _push_modal_on_mount: bool = False

    DEFAULT_CSS = """
    InterruptOverlay {
        layer: interrupt;
        dock: top;
        display: none;
        height: auto;
        max-height: 30;
        width: 1fr;
        max-width: 80;
        margin: 1 2;
        padding: 1 2;
        background: $surface;
        border: tall $primary 20%;
        border-title-align: left;
        border-title-color: $accent;
    }
    InterruptOverlay.--visible { display: block; }
    InterruptOverlay.--urgency-info { border: tall $primary 20%; }
    InterruptOverlay.--urgency-warn { border: tall $warning 40%; }
    InterruptOverlay.--urgency-danger { border: tall $error 60%; }
    InterruptOverlay.--flash-replace { border: tall $warning 80%; }

    InterruptOverlay #interrupt-body { height: auto; }
    InterruptOverlay #interrupt-countdown { height: 1; color: $text-muted; }

    InterruptOverlay #approval-diff {
        height: auto;
        max-height: 16;
        overflow-y: auto;
        border: tall $primary 15%;
        padding: 0 1;
    }
    InterruptOverlay #approval-diff.--hidden { display: none; }
    InterruptOverlay #approval-diff:focus {
        border: tall $accent 80%;
    }
    InterruptOverlay #approval-diff-hint {
        height: 1;
        color: $text-muted;
        display: none;
    }
    InterruptOverlay.--diff-hint-visible #approval-diff-hint {
        display: block;
    }

    InterruptOverlay #ns-error { color: $error; height: 1; }
    InterruptOverlay #ns-base-row, InterruptOverlay #ns-buttons,
    InterruptOverlay #merge-strategy-row, InterruptOverlay #merge-buttons { height: 3; }
    InterruptOverlay #merge-body { height: auto; max-height: 12; overflow-y: auto; }

    InterruptOverlay.--approval-active {
        width: 100%;
        height: 100%;
        dock: left;
        background: $background 50%;
        align: center middle;
        padding: 0;
        margin: 0;
        max-width: 10000;
    }

    InterruptOverlay.--approval-active #interrupt-body {
        width: 70;
        background: $surface;
        border: tall $accent;
        padding: 1 2;
        height: auto;
        max-height: 30;
    }
    """

    BINDINGS = [
        # DA-E H8: explicitly include dismiss_modal so ModalOverlayMixin Esc behaviour is not
        # load-order dependent (mixin BINDINGS are invisible to subclasses per Textual MRO rules).
        Binding("escape", "dismiss_modal", "Cancel", priority=True, show=False),
        Binding("escape", "dismiss", "Cancel", priority=True, show=False),
        Binding("ctrl+shift+escape", "drain_queue", "Dismiss all", priority=True, show=False),
        # APV-OP-1: open proposed content preview when approval overlay is active.
        Binding("o", "open_proposed", "Open proposed", show=True),
    ]

    current_kind: reactive["InterruptKind | None"] = reactive(None, repaint=False)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # FIFO queue of pending payloads.
        self._queue: list[InterruptPayload] = []
        self._current_payload: InterruptPayload | None = None
        self._countdown_timer: Any = None
        self._dismiss_timer: Any = None
        # Track peek state for sudo/secret variants.
        self._unmasked: bool = False
        # Selected index for CLARIFY / APPROVAL / UNDO. Mirrors payload.selected.
        # Merge flow strategy selection.
        self._merge_strategy: str = "squash"
        self._ns_base: str = "current"
        # G-1: block inflight Enter after same-kind replace
        self._enter_blocked_until: float = 0.0
        # A-2: double-Enter guard for destructive approval choices
        self._confirm_destructive_id: str | None = None
        self._confirm_destructive_timer: Any = None
        # DA-E M7: re-entrancy guard for dismiss_current / _tick_countdown expiry
        self._resolving: bool = False
        # APV-A-5: guard against _teardown_current racing _activate
        self._activate_in_flight: bool = False

    def compose(self) -> ComposeResult:
        # Single body container; variant renderers mount children into it.
        yield Vertical(id="interrupt-body")
        yield Static("", id="interrupt-countdown")

    # ── Public API ──────────────────────────────────────────────────────────

    def present(
        self,
        payload: "InterruptPayload",
        *,
        replace: bool = False,
        preempt: bool = False,
    ) -> None:
        """Show a payload, queueing if another is already visible.

        - ``replace=False`` (default): if an interrupt is already current,
          append to the FIFO queue.
        - ``replace=True``: swap same-kind payload in place (§7.3 mid-flow
          mutation). If current kind differs, behaves like ``preempt=True``.
        - ``preempt=True``: push current to front of queue, activate new;
          current resumes when the new one resolves.
        """
        if self._current_payload is None:
            self._activate(payload)
            return
        if replace and self._current_payload.kind == payload.kind:
            self._teardown_current(resolve=False, value=None)
            # G-1: signal content change and eat inflight Enter
            payload.selected = 0
            self._enter_blocked_until = _time.monotonic() + 0.25
            # WID2-5: re-push synchronously so stack is never empty between teardown and activate
            try:
                self.app.push_modal(self)  # type: ignore[attr-defined]
                self._modal_registered = True  # H-OV-1A: flag tracks pre-push so _activate doesn't double-push
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                _log.debug("InterruptOverlay.present: pre-push for replace failed", exc_info=True)
            def _activate_then_flash() -> None:
                self._activate(payload)
                self._flash_replace_border()  # M-OV2-10: flash AFTER re-show so the border class is visible
            try:
                self.call_after_refresh(_activate_then_flash)
            except Exception:  # il-ex-1-exempt: call_after_refresh unavailable before widget mount; fallback to direct call is safe
                _activate_then_flash()
            return
        if replace or preempt:
            prior = self._current_payload
            # C-1: snapshot remaining so resume can rebase instead of using stale epoch
            prior._remaining_on_preempt = max(0, prior.remaining)
            prior.deadline = 0  # force re-deadline on activate
            # M-OV2-1: preserve original focus caller across preempt re-queue
            prior._focus_caller_on_first_show = getattr(prior, "_focus_caller_on_first_show", None) or self._focus_caller
            self._teardown_current(resolve=False, value=None)
            self._queue.insert(0, prior)
            # WID2-5: re-push synchronously so stack is never empty between teardown and activate
            try:
                self.app.push_modal(self)  # type: ignore[attr-defined]
                self._modal_registered = True  # H-OV-1A: flag tracks pre-push so _activate doesn't double-push
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                _log.debug("InterruptOverlay.present: pre-push for preempt failed", exc_info=True)
            try:
                self.call_after_refresh(self._activate, payload)
            except Exception:  # il-ex-1-exempt: Exception from call_after_refresh fallback to synchronous _activate(payload); overlay activation still completes
                self._activate(payload)
            return
        # C-3: cap queue depth to _MAX_QUEUE_DEPTH, drop oldest if over limit
        if len(self._queue) >= _MAX_QUEUE_DEPTH:
            dropped = self._queue.pop(0)
            if dropped.on_resolve is not None:
                try:
                    dropped.on_resolve("__cancel__")  # unblock awaiting caller
                except Exception:  # il-ex-1-exempt: on_resolve is caller-provided; log and continue
                    _log.exception("InterruptOverlay: on_resolve raised for dropped payload")
            _log.warning("InterruptOverlay queue cap hit; dropped %s", dropped.kind)
            # L-OV2-4: surface the drop to the user
            try:
                self.app._flash_hint(f"⚠ interrupt queue full; dropped {dropped.kind}", 3.0)  # il-glyph-exempt: pre-DSR literal
            except Exception:  # il-ex-1-exempt: best-effort; flash unavailable during teardown is OK
                _log.debug("InterruptOverlay: _flash_hint unavailable", exc_info=True)
        self._queue.append(payload)

    def dismiss_current(self, value: str | None = "") -> None:
        """Resolve the current payload (empty ⇒ cancel) and advance the queue."""
        # DA-E M7: re-entrancy guard — countdown expiry and user Enter can race
        if self._resolving:
            return
        self._resolving = True
        try:
            self._teardown_current(resolve=True, value=value)
        finally:
            self._resolving = False
        if self._queue:
            nxt = self._queue.pop(0)
            # Defer activation to let the AwaitRemove for teardown complete;
            # otherwise remounting same-id children raises DuplicateIds.
            try:
                self.call_after_refresh(self._activate, nxt)
            except Exception:  # il-ex-1-exempt: Exception from call_after_refresh fallback to synchronous _activate(nxt); queued payload activation still completes
                self._activate(nxt)

    def action_dismiss(self) -> None:  # BINDINGS
        self.dismiss_current("__cancel__")

    def action_dismiss_modal(self) -> None:  # WID2-10: ModalOverlayMixin Esc binding
        self.dismiss_current("__cancel__")

    def dismiss_overlay(self) -> None:
        """Override — permanent widget; hide via teardown, not remove().

        ModalOverlayMixin.dismiss_overlay() calls self.remove() which is wrong
        for a permanent pre-mounted widget.  Route through _teardown_current so
        pop_modal and focus restore happen correctly.  Maps to cancel semantics.
        """
        if getattr(self, "_current_payload", None) is not None:
            self.dismiss_current("__cancel__")
        else:
            # No active payload — pop only if we actually registered the slot.
            # H-OV-2: _modal_registered is authoritative; don't rely on _modal_stack introspection.
            try:
                self.remove_class("--modal")  # il-m1: legacy fallback path; pop_modal below is the chokepoint
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
            if self._modal_registered:
                try:
                    self.app.pop_modal(self)  # type: ignore[attr-defined]
                    self._modal_registered = False
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                    _log.debug("InterruptOverlay.dismiss_overlay: pop_modal failed", exc_info=True)
                # M-OV2-5: no payload but slot was registered — still owe a focus restore
                target = self._restore_focus_to()
                if target is not None:
                    try:
                        if target.is_mounted:
                            target.focus()
                    except Exception:  # il-ex-1-exempt: best-effort focus restore on edge dismiss path
                        _log.debug("InterruptOverlay.dismiss_overlay: focus restore failed", exc_info=True)
            else:
                _log.debug(
                    "InterruptOverlay.dismiss_overlay: no payload and not registered — unexpected route"
                )

    def hide_if_kind(self, kind: "InterruptKind") -> None:
        """Tear down without resolving (used when external state becomes None).

        If ``current_kind`` matches, hide the overlay without invoking the
        payload's ``on_resolve`` (caller already resolved). Advances the
        FIFO queue if entries are waiting.
        """
        if self._current_payload is None:
            return
        if self._current_payload.kind != kind:
            return
        self._teardown_current(resolve=False, value=None)
        if self._queue:
            nxt = self._queue.pop(0)
            try:
                self.call_after_refresh(self._activate, nxt)
            except Exception:  # il-ex-1-exempt: Exception from call_after_refresh fallback to synchronous _activate(nxt); queued payload activation still completes
                self._activate(nxt)

    # ── Activation / teardown ───────────────────────────────────────────────

    def _activate(self, payload: "InterruptPayload") -> None:
        # APV-A-1: structured entry log so we can confirm _activate ran and with what state
        _log.info(
            "InterruptOverlay._activate: enter kind=%s urgency=%s title=%r mounted=%s display=%s",
            payload.kind, payload.urgency, (payload.title or "")[:60], self.is_mounted, self.display,
        )
        # APV-A-5: in-flight guard — prevent _teardown_current re-entry during this call
        self._activate_in_flight = True
        try:
            self._activate_body(payload)
        finally:
            self._activate_in_flight = False

    def _activate_body(self, payload: "InterruptPayload") -> None:
        """Inner body of _activate — separated so APV-A-5 try/finally stays clean."""
        self._current_payload = payload
        if payload.countdown_s is not None and payload.countdown_s > 0:
            if payload.deadline <= 0:
                # C-1: use preempted remaining, not stale full countdown_s
                if payload._remaining_on_preempt >= 0:
                    effective = max(1, payload._remaining_on_preempt)
                else:
                    effective = float(payload.countdown_s)
                payload.deadline = _time.monotonic() + effective
                payload._remaining_on_preempt = -1  # reset sentinel

        # Reset selection / strategy defaults per-kind.
        self._unmasked = False
        self._merge_strategy = "squash"
        self._ns_base = "current"

        # OVL-1: capture caller BEFORE any visibility mutation so app.focused still
        # reflects the pre-overlay state. add_class/display=True can trigger
        # Textual's focus-arbitration pass, making the overlay the focused widget.
        try:
            self._capture_focus_caller()
        except Exception:
            _log.warning("InterruptOverlay._activate: _capture_focus_caller failed", exc_info=True)

        # M-OV2-1: restore the original focus caller if this payload is being resumed after preempt
        preserved = getattr(payload, "_focus_caller_on_first_show", None)
        if preserved is not None:
            try:
                if preserved.is_mounted:
                    self._focus_caller = preserved
            except Exception:  # il-ex-1-exempt: caller widget may be detached — fall back to fresh capture
                _log.debug("InterruptOverlay._activate: preserved focus caller stale", exc_info=True)

        self.current_kind = payload.kind

        # Border title reactives — only safe when mounted.
        if self.is_mounted:
            try:
                self.border_title = payload.title or ""
                # C-2: show queue depth in subtitle
                depth = len(self._queue)
                if depth > 0:
                    self.border_subtitle = f"+{depth} queued"
                else:
                    self.border_subtitle = payload.subtitle or ""
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass

        # APV-A-4: render children BEFORE flipping display so Textual sizes the
        # overlay against a non-empty body (height: auto on an empty Vertical = 0px).
        # CMO5-10: wrap _render_current so a render exception leaves overlay in a
        # clean state (not visible-but-broken). On failure: teardown + pop modal.
        try:
            self._render_current()
        except Exception:
            _log.exception("InterruptOverlay._activate: _render_current raised — tearing down")
            try:
                self._teardown_current(resolve=False, value=None)
            except Exception:  # il-ex-1-exempt: teardown is best-effort after render failure
                _log.debug("InterruptOverlay._activate: _teardown_current after render failure also raised", exc_info=True)
            try:
                self.app.pop_modal(self)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: intentional_fire_and_forget; pop_modal best-effort on render-failure path — overlay already being torn down, stack integrity handled by _teardown_current above
                pass
            return

        # Visibility + border urgency — flipped AFTER _render_current so body has content.
        self.add_class("--visible")
        self.display = True
        for urg_cls in _URGENCY_CLASSES.values():
            self.remove_class(urg_cls)
        self.add_class(_URGENCY_CLASSES.get(payload.urgency, "--urgency-info"))

        # H-APV-1: full-screen scrim for approval prompts so content to the right is masked.
        if payload.kind == InterruptKind.APPROVAL:
            self.add_class("--approval-active")

        # CMO4-11 / MOD-R3: push onto the modal stack AFTER rendering and display flip.
        # H-OV-1B: skip push if pre-push (replace/preempt path) already registered the slot.
        if not self._modal_registered:
            try:
                self.app.push_modal(self)  # type: ignore[attr-defined]
                self._modal_registered = True  # DA-E H6: guard so _teardown_current pops exactly once
            except Exception:
                _log.warning("InterruptOverlay._activate: push_modal failed", exc_info=True)

        # APV-A-1: structured exit log confirming success
        _log.info(
            "InterruptOverlay._activate: exit kind=%s display=%s class_visible=%s modal_registered=%s",
            payload.kind, self.display, self.has_class("--visible"), self._modal_registered,
        )

        # Grab focus so the user can immediately act on the prompt, even if
        # another overlay (AnimConfigPanel, workspace, etc.) previously held
        # focus. InterruptOverlay sits on the dedicated `interrupt` CSS layer
        # above `overlay`, so it visually paints on top too.
        # M-OV-3: guard deferred focus — if overlay is torn down before the refresh
        # fires (rapid present+dismiss), self.focus() must not run on an unmounted widget.
        def _safe_focus() -> None:
            if self.is_mounted and self.display and self._current_payload is payload:
                try:
                    if payload.kind in (InterruptKind.SUDO, InterruptKind.SECRET):
                        prefix = "sudo" if payload.kind == InterruptKind.SUDO else "secret"
                        self.query_one(f"#{prefix}-input", Input).focus()
                    else:
                        self.focus()
                except Exception:  # il-ex-1-exempt: non-critical deferred focus call; safe to ignore when overlay already unmounted
                    _log.debug("InterruptOverlay._activate: deferred focus failed", exc_info=True)
        try:
            self.call_after_refresh(_safe_focus)
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore; _safe_focus guards is_mounted before calling focus
            _safe_focus()

        # Start countdown timer if applicable (CLARIFY and SLASH_CONFIRM; other kinds never auto-dismiss).
        self._stop_countdown_timer()
        if (
            payload.countdown_s is not None
            and payload.countdown_s > 0
            and payload.kind in _COUNTDOWN_ALLOWED
        ):
            try:
                self._countdown_timer = self.set_interval(  # il-timer-exempt: stored in handle; stopped in _clear_countdown/_deactivate
                    1.0, self._tick_countdown
                )
            except Exception:  # il-ex-1-exempt: Exception from set_interval sets _countdown_timer=None; expected when timer setup races teardown; countdown display skipped, overlay still functional
                self._countdown_timer = None
            self._refresh_countdown_display()
        else:
            try:
                self.query_one("#interrupt-countdown", Static).update("")
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass

    def _teardown_current(
        self, *, resolve: bool, value: str | None
    ) -> None:
        """Resolve and tear down the current payload."""
        # APV-A-5: refuse re-entry while _activate is still in the call stack
        if getattr(self, "_activate_in_flight", False):
            _log.warning("InterruptOverlay._teardown_current: ignored — _activate in flight")
            return
        payload = self._current_payload
        self._stop_countdown_timer()
        self._stop_dismiss_timer()
        if payload is not None and resolve and payload.on_resolve is not None:
            try:
                payload.on_resolve(value if value is not None else "")
            except Exception:  # il-ex-1-exempt: teardown; re-raise would crash overlay — log and continue
                _log.exception(
                    "InterruptOverlay: on_resolve(%r) raised — callback registered by caller may leave state inconsistent",
                    payload.kind,
                )
        # Clear body children.
        try:
            body = self.query_one("#interrupt-body", Vertical)
            for child in list(body.children):
                try:
                    child.remove()
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            self.query_one("#interrupt-countdown", Static).update("")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        self._current_payload = None
        self._clear_destructive_confirm()   # sees _current_payload=None → skips refresh
        self._enter_blocked_until = 0.0     # prevent block bleeding to next payload
        self.current_kind = None
        self.border_title = ""
        self.border_subtitle = ""
        self.remove_class("--visible", "--diff-hint-visible", "--approval-active")
        for urg_cls in _URGENCY_CLASSES.values():
            self.remove_class(urg_cls)

        # MOD-R3: capture restore_target before clearing _focus_caller so that a
        # subsequent _activate() starts with a clean slate.  Manual restore avoids
        # _restore_focus_to() which reads _focus_caller (already None at that point).
        restore_target = self._focus_caller
        self._focus_caller = None

        self.display = False

        if self._modal_registered:  # DA-E H6: pop at most once; clears before focus restore
            self._modal_registered = False
            try:
                self.app.pop_modal(self)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                _log.debug("InterruptOverlay._teardown_current: pop_modal failed", exc_info=True)
        if restore_target is not None:
            try:
                if restore_target.is_mounted:
                    restore_target.focus()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                _log.debug(
                    "InterruptOverlay._teardown_current: focus restore to %r failed",
                    restore_target,
                    exc_info=True,
                )

    # ── Countdown ──────────────────────────────────────────────────────────

    def _stop_countdown_timer(self) -> None:
        t = self._countdown_timer
        if t is not None:
            try:
                t.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
        self._countdown_timer = None

    def _stop_dismiss_timer(self) -> None:
        t = self._dismiss_timer
        if t is not None:
            try:
                t.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
        self._dismiss_timer = None

    def _tick_countdown(self) -> None:
        # THR2-15: bail early if overlay unmounted while timer was pending
        if not self.is_mounted:
            self._stop_countdown_timer()
            return
        payload = self._current_payload
        if payload is None or payload.countdown_s is None:
            self._stop_countdown_timer()
            return
        if payload.kind not in _COUNTDOWN_ALLOWED:
            self._stop_countdown_timer()
            return
        # E-1: escalate border urgency when ≤3s remaining
        remaining = payload.remaining
        if remaining <= 3 and not self.has_class("--urgency-danger"):
            self.add_class("--urgency-danger")
        self._refresh_countdown_display()
        if payload.expired:
            # Timeout ⇒ cancel. DA-E M7: dismiss_current checks _resolving; safe to call directly.
            self.dismiss_current("")

    def _refresh_countdown_display(self) -> None:
        payload = self._current_payload
        if payload is None or payload.countdown_s is None:
            return
        try:
            w = self.query_one("#interrupt-countdown", Static)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        total = max(1, int(payload.countdown_s or 1))
        remaining = payload.remaining
        bar_width = max(10, getattr(self.content_size, "width", 40) or 40)
        colors = self.app.get_css_variables()
        w.update(self._build_countdown_strip(remaining, total, bar_width, colors))

    @staticmethod
    def _build_countdown_strip(remaining: int, total: int, width: int, colors: dict[str, str] | None = None) -> Text:
        import os as _os
        from rich.style import Style
        no_unicode = _os.environ.get("HERMES_NO_UNICODE", "")
        if colors is None:
            colors = {}

        _ctx   = colors.get("status-context-color", "#5f87d7")   # il-tok-1-exempt: CVARS default fallback
        _warn  = colors.get("status-warn-color",    "#FFA726")   # il-tok-1-exempt: CVARS default fallback
        _err   = colors.get("status-error-color",   "#ef5350")   # il-tok-1-exempt: CVARS default fallback
        _dim = colors.get("shimmer-dim",
                  colors.get("running-indicator-dim-color", "#6e6e6e"))  # il-hex-1-exempt: CSS var fallback default CVARS default fallback

        if remaining > 5:
            bar_color = _ctx
        elif remaining > 1:
            t = (5.0 - remaining) / 4.0
            bar_color = lerp_color(_ctx, _warn, t)
        else:
            bar_color = _err

        label = f"{remaining:>2}s"
        label_width = len(label) + 1
        bar_width = max(8, width - label_width)

        result = Text()
        if not no_unicode:
            if remaining <= 1:
                result.append("⚠⚠ ", Style(color=_err, bold=True))  # il-glyph-exempt: pre-DSR literal
            elif remaining <= 3:
                result.append("⚠ ", Style(color=_warn, bold=True))  # il-glyph-exempt: pre-DSR literal

        ratio = min(1.0, remaining / max(1, total))
        filled = int(bar_width * ratio)
        meniscus = min(3, filled)
        heavy = max(0, filled - meniscus)
        empty = max(0, bar_width - filled)
        if heavy:
            result.append("▓" * heavy, Style(color=bar_color))
        if meniscus:
            result.append("▒" * meniscus, Style(color=bar_color))
        if empty:
            result.append("░" * empty, Style(color=_dim))
        result.append(f" {label}", Style(color=_dim))
        return result

    # ── Variant rendering ───────────────────────────────────────────────────

    def _render_current(self) -> None:
        payload = self._current_payload
        if payload is None:
            return
        try:
            body = self.query_one("#interrupt-body", Vertical)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        kind = payload.kind
        renderer = {
            InterruptKind.CLARIFY: self._render_clarify,
            InterruptKind.APPROVAL: self._render_approval,
            InterruptKind.SLASH_CONFIRM: self._render_slash_confirm,
            InterruptKind.SUDO: self._render_sudo,
            InterruptKind.SECRET: self._render_secret,
            InterruptKind.UNDO: self._render_undo,
            InterruptKind.NEW_SESSION: self._render_new_session,
            InterruptKind.MERGE_CONFIRM: self._render_merge_confirm,
        }.get(kind)
        if renderer is not None:
            if body.children:
                async def _replace_body() -> None:
                    try:
                        if self._current_payload is not payload:
                            return
                        # Removal is asynchronous; reused IDs must wait for it.
                        await body.remove_children()
                        if self._current_payload is payload:
                            renderer(body, payload)
                    except Exception:
                        _log.exception("InterruptOverlay: replacement body render failed")
                self.call_next(_replace_body)
            else:
                renderer(body, payload)

    def _render_choice_row(self, payload: "InterruptPayload") -> str:
        parts: list[str] = []
        for i, c in enumerate(payload.choices):
            label = c.label or c.id
            if i == payload.selected:
                parts.append(f"[bold #FFD700]\\[ {label} ←][/bold #FFD700]")  # il-tok-1-exempt: Rich markup literal; not a skin token bypass
            else:
                parts.append(f"[dim]\\[ {label} ][/dim]")
        return "     " + "  ".join(parts)

    def _refresh_choice_static(self, sel_id: str) -> None:
        payload = self._current_payload
        if payload is None:
            return
        try:
            st = self.query_one(f"#{sel_id}", Static)
            st.update(self._render_choice_row(payload))
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    # ── CLARIFY ─────────────────────────────────────────────────────────────

    def _render_clarify(self, body: Vertical, payload: "InterruptPayload") -> None:
        body.mount(Static(f"[dim]?[/dim]  {payload.title}", id="clarify-question"))
        body.mount(Static(self._render_choice_row(payload), id="clarify-choices"))

    # ── APPROVAL ────────────────────────────────────────────────────────────

    def _render_slash_confirm(self, body: Vertical, payload: "InterruptPayload") -> None:
        body.mount(Static(payload.title, id="slash-confirm-question"))
        body.mount(Static(payload.subtitle, id="slash-confirm-detail"))
        body.mount(Static(self._render_choice_row(payload), id="slash-confirm-choices"))

    def _render_approval(self, body: Vertical, payload: "InterruptPayload") -> None:
        body.mount(Static(f"[dim]![/dim]  {payload.title}", id="approval-question"))
        diff_log = CopyableRichLog(
            id="approval-diff", highlight=False, max_lines=40, wrap=False
        )
        body.mount(diff_log)
        body.mount(Static("  [Tab] scroll diff · [Enter] confirm selection", id="approval-diff-hint"))
        # Defer render; diff_log needs to be mounted first.
        self.call_after_refresh(self._populate_approval_diff)
        body.mount(Static(self._render_choice_row(payload), id="approval-choices"))

    def _populate_approval_diff(self) -> None:
        payload = self._current_payload
        if payload is None:
            return
        try:
            diff_log = self.query_one("#approval-diff", CopyableRichLog)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        if not payload.diff_text:
            diff_log.display = False
            return
        diff_log.display = True
        diff_log.clear()
        try:
            from hermes_cli.tui.body_renderers.diff import DiffRenderer
            from hermes_cli.tui.tool_payload import (
                ClassificationResult,
                ResultKind,
                ToolPayload,
            )
            tp = ToolPayload(
                tool_name="diff",
                category=None,
                args={},
                input_display=None,
                output_raw=payload.diff_text,
            )
            cls_r = ClassificationResult(kind=ResultKind.DIFF, confidence=1.0)
            renderable = DiffRenderer(tp, cls_r).build()
            if renderable is not None:
                diff_log.write(renderable)
        except Exception:  # il-ex-1-exempt: DiffRenderer.build failure; fallback to plain-text line-by-line write into diff_log — diff still visible to user
            # Fallback to plain text.
            for line in (payload.diff_text or "").splitlines():
                diff_log.write(line)
        # B-1: show scroll hint when diff is long
        total_lines = len((payload.diff_text or "").splitlines())
        if total_lines > 16:
            diff_log.add_class("--scrollable")
            # Show hint via overlay class (no CSS sibling combinator in Textual 8.x)
            self.add_class("--diff-hint-visible")

    # ── SUDO / SECRET ───────────────────────────────────────────────────────

    def _render_sudo(self, body: Vertical, payload: "InterruptPayload") -> None:
        self._render_masked_input(body, payload, prefix="sudo", marker="#")

    def _render_secret(self, body: Vertical, payload: "InterruptPayload") -> None:
        self._render_masked_input(body, payload, prefix="secret", marker="*")

    def _render_masked_input(
        self, body: Vertical, payload: "InterruptPayload", *, prefix: str, marker: str
    ) -> None:
        spec = payload.input_spec or InputSpec(masked=True, placeholder="enter value…")
        body.mount(Static(f"[dim]{marker}[/dim]  {payload.title}", id=f"{prefix}-prompt"))
        inp = Input(
            password=bool(spec.masked),
            placeholder=spec.placeholder or "enter value…",
            id=f"{prefix}-input",
        )
        body.mount(inp)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        payload = self._current_payload
        if payload is None:
            return
        if payload.kind not in (InterruptKind.SUDO, InterruptKind.SECRET):
            return
        value = event.value
        # Validator errors: cancel/keep; let resolver caller decide.
        spec = payload.input_spec
        if spec is not None and spec.validator is not None:
            err = spec.validator(value)
            if err:
                # Show error via countdown strip slot and keep overlay open.
                try:
                    self.query_one("#interrupt-countdown", Static).update(
                        f"[red]{err}[/red]"
                    )
                except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                    pass
                return
        self.dismiss_current(value)

    def on_key(self, event: Any) -> None:
        # Intentionally no event.prevent_default() on unmatched keys:
        # the interrupt overlay is transparent — unrecognised keys bubble to the app.
        payload = self._current_payload
        if payload is None:
            return
        # Masked-input peek (Alt+P) — sudo / secret only.
        if payload.kind in (InterruptKind.SUDO, InterruptKind.SECRET):
            if event.key == "alt+p":
                prefix = "sudo" if payload.kind == InterruptKind.SUDO else "secret"
                try:
                    inp = self.query_one(f"#{prefix}-input", Input)
                    self._unmasked = not self._unmasked
                    inp.password = not self._unmasked
                    if self._unmasked:
                        self.add_class("--unmasked")
                    else:
                        self.remove_class("--unmasked")
                except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                    pass
                event.prevent_default()
                return

        # L-A2: `o` is reserved for preview in APPROVAL. It never answers once;
        # the explicit `once` choice (Up/Down/Enter) still allows.
        if payload.kind == InterruptKind.APPROVAL and event.key == "o":
            self.action_open_proposed()
            event.prevent_default()
            return

        # F-2: single-char accelerators for choice-driven kinds
        # CMO3-20: two-pass — exact id wins; first-char only when unambiguous.
        if payload.kind in (
            InterruptKind.UNDO, InterruptKind.CLARIFY, InterruptKind.APPROVAL
        ) and len(event.key) == 1 and event.key.isalpha():
            # Pass 1: exact id match
            for choice in payload.choices:
                if event.key == choice.id:
                    self.dismiss_current(choice.id)
                    event.prevent_default()
                    return
            # Pass 2: first-char match only when no other choice shares the same first char
            candidates = [c for c in payload.choices if c.id[:1] == event.key]
            if len(candidates) == 1:
                self.dismiss_current(candidates[0].id)
                event.prevent_default()
                return
            # Multiple candidates share the first letter → require explicit selection
            if len(candidates) > 1:
                _log.debug(
                    "InterruptOverlay: ambiguous accelerator %r matches %d choices; key dropped",
                    event.key, len(candidates),
                )

    def on_blur(self, event: Any) -> None:  # type: ignore[override]
        payload = self._current_payload
        if payload is None:
            return
        if payload.kind in (InterruptKind.SUDO, InterruptKind.SECRET):
            prefix = "sudo" if payload.kind == InterruptKind.SUDO else "secret"
            try:
                self.query_one(f"#{prefix}-input", Input).password = True
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            self.remove_class("--unmasked")
            self._unmasked = False

    # ── UNDO ────────────────────────────────────────────────────────────────

    def _render_undo(self, body: Vertical, payload: "InterruptPayload") -> None:
        body.mount(Static("[dim]<[/dim]  Undo last turn?", id="undo-header"))
        echo_raw = payload.user_text or ""
        echo = echo_raw[:80] + "…" if len(echo_raw) > 80 else echo_raw
        body.mount(
            Static(
                "     This will remove the assistant's last response and re-queue:\n"
                f'     [dim italic]"{echo}"[/dim italic]',
                id="undo-user-text",
            )
        )
        cp_text = (
            "     [dim]+ filesystem checkpoint revert[/dim]"
            if payload.has_checkpoint else ""
        )
        body.mount(Static(cp_text, id="undo-has-checkpoint"))
        body.mount(
            Static(
                "     [bold]\\[y][/bold] Undo and retry    [bold]\\[n][/bold] Cancel"
                "\n     [dim]Press y/n or use Arrow + Enter[/dim]",
                id="undo-choices",
            )
        )

    # ── NEW_SESSION ─────────────────────────────────────────────────────────

    def _render_new_session(self, body: Vertical, payload: "InterruptPayload") -> None:
        body.mount(Static("[bold]New Session[/bold]", id="ns-title"))
        body.mount(Static("Branch name:", id="ns-branch-label"))
        spec = payload.input_spec or InputSpec(placeholder="feat/my-feature")
        body.mount(
            Input(placeholder=spec.placeholder or "feat/my-feature", id="ns-branch-input")
        )
        body.mount(Static("Base:", id="ns-base-label"))
        base_row = Horizontal(id="ns-base-row")
        body.mount(base_row)
        base_row.mount(
            Button("● current branch", id="ns-base-current", classes="--selected-base")  # il-glyph-exempt: pre-DSR literal
        )
        base_row.mount(Button("○ main", id="ns-base-main"))  # il-glyph-exempt: pre-DSR literal
        body.mount(Static("", id="ns-error"))
        btns = Horizontal(id="ns-buttons")
        body.mount(btns)
        btns.mount(Button("[ Create ]", id="ns-create", variant="primary"))
        btns.mount(Button("[ Cancel ]", id="ns-cancel"))

    # ── MERGE_CONFIRM ───────────────────────────────────────────────────────

    def _render_merge_confirm(
        self, body: Vertical, payload: "InterruptPayload"
    ) -> None:
        body.mount(
            Static(
                f"[bold]Merge session:[/bold] {payload.session_id}",
                id="merge-title",
            )
        )
        body.mount(Static(payload.diff_stat or "(no diff)", id="merge-body"))
        strat = Horizontal(id="merge-strategy-row")
        body.mount(strat)
        strat.mount(Button("Merge commit", id="mg-merge"))
        strat.mount(
            Button("● Squash", id="mg-squash", classes="--selected-strategy")  # il-glyph-exempt: pre-DSR literal
        )
        strat.mount(Button("Rebase", id="mg-rebase"))
        btns = Horizontal(id="merge-buttons")
        body.mount(btns)
        btns.mount(
            Button("[ Merge + close session ]", id="mg-confirm", variant="primary")
        )
        btns.mount(Button("[ Merge only ]", id="mg-merge-only"))
        btns.mount(Button("[ Cancel ]", id="mg-cancel"))

    # ── Button routing (NEW_SESSION / MERGE_CONFIRM) ────────────────────────

    def on_button_pressed(self, event: Button.Pressed) -> None:
        payload = self._current_payload
        if payload is None:
            return
        btn_id = event.button.id or ""
        if payload.kind == InterruptKind.NEW_SESSION:
            if btn_id == "ns-cancel":
                event.stop()
                self.dismiss_current("")
            elif btn_id == "ns-base-current":
                event.stop()
                self._ns_base = "current"
                self._refresh_base_row()
            elif btn_id == "ns-base-main":
                event.stop()
                self._ns_base = "main"
                self._refresh_base_row()
            elif btn_id == "ns-create":
                event.stop()
                self._do_new_session_create()
        elif payload.kind == InterruptKind.MERGE_CONFIRM:
            if btn_id == "mg-cancel":
                event.stop()
                self.dismiss_current("")
            elif btn_id in ("mg-merge", "mg-squash", "mg-rebase"):
                event.stop()
                self._merge_strategy = btn_id[len("mg-"):]
                self._refresh_strategy_row()
            elif btn_id == "mg-confirm":
                event.stop()
                self._run_merge(payload, close_on_success=True)
            elif btn_id == "mg-merge-only":
                event.stop()
                self._run_merge(payload, close_on_success=False)

    def _set_error(self, msg: str) -> None:
        """Session-flow error display (used by async _create_new_session)."""
        try:
            self.query_one("#ns-error", Static).update(msg)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def _flash_replace_border(self) -> None:
        """Briefly add --flash-replace class so the border pulses on same-kind swap."""
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = getattr(getattr(self, "app", None), "motion", None)
        if _motion is not None and not _motion.should_animate(_Ch.PULSE, _Ti.EXPRESSIVE):
            return
        self.add_class("--flash-replace")
        try:
            self.set_timer(0.3, lambda: self.remove_class("--flash-replace"))  # il-timer-exempt: one-shot lambda; remove_class is idempotent
        except Exception:  # il-ex-1-exempt: safe to skip; set_timer raised, --flash-replace removed immediately so border does not stay highlighted
            self.remove_class("--flash-replace")

    def _refresh_base_row(self) -> None:
        """Update NEW_SESSION base buttons to reflect self._ns_base."""
        for btn_id, value in (("ns-base-current", "current"), ("ns-base-main", "main")):
            try:
                btn = self.query_one(f"#{btn_id}", Button)
                is_sel = (self._ns_base == value)
                label = ("● " if is_sel else "○ ") + ("current branch" if value == "current" else "main")  # il-glyph-exempt: pre-DSR literal
                btn.label = label
                if is_sel:
                    btn.add_class("--selected-base")
                else:
                    btn.remove_class("--selected-base")
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass

    def _refresh_strategy_row(self) -> None:
        """Update MERGE_CONFIRM strategy buttons to reflect self._merge_strategy."""
        strategy_map = {
            "mg-merge":  "merge",
            "mg-squash": "squash",
            "mg-rebase": "rebase",
        }
        label_map = {"merge": "Merge commit", "squash": "Squash", "rebase": "Rebase"}
        for btn_id, value in strategy_map.items():
            try:
                btn = self.query_one(f"#{btn_id}", Button)
                is_sel = (self._merge_strategy == value)
                btn.label = ("● " if is_sel else "○ ") + label_map[value]  # il-glyph-exempt: pre-DSR literal
                if is_sel:
                    btn.add_class("--selected-strategy")
                else:
                    btn.remove_class("--selected-strategy")
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass

    def _clear_destructive_confirm(self) -> None:
        self._confirm_destructive_id = None
        if self._confirm_destructive_timer is not None:
            try:
                self._confirm_destructive_timer.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
        self._confirm_destructive_timer = None
        # Restore countdown strip (will re-render on next tick)
        if self._current_payload is not None:
            self._refresh_countdown_display()

    def action_drain_queue(self) -> None:
        """Resolve all queued payloads with their timeout_value and hide the overlay."""
        while self._queue:
            queued = self._queue.pop(0)
            if queued.on_resolve is not None:
                try:
                    queued.on_resolve("")  # "" = timeout_value (safest: deny for approval)
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
        self.dismiss_current("__cancel__")  # resolve the active one too

    def action_open_proposed(self) -> None:
        """APV-OP-1: open proposed-content preview for the current awaiting tool block."""
        if self.current_kind != InterruptKind.APPROVAL:
            return
        svc = getattr(getattr(self, "app", None), "_svc_tools", None)  # il-gal-exempt: _svc_tools assigned in app.py HermesApp.__init__, not within hermes_cli/tui/
        if svc is None:
            _log.debug("action_open_proposed: _svc_tools not available")
            return
        view = None
        try:
            view = svc.live_awaiting_view()
        except Exception:  # il-ex-1-exempt: live_awaiting_view is best-effort; preview is non-critical
            _log.debug("action_open_proposed: live_awaiting_view raised", exc_info=True)
        if view is None or not getattr(view, "previewable_renderer", False):
            self.app._flash_hint("No preview for this approval")  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
            self.app.push_screen(ProposedPreviewModal(view))  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: push_screen failure; preview is non-critical, approval flow unaffected
            _log.warning("action_open_proposed: push_screen raised", exc_info=True)

    def _do_new_session_create(self) -> None:
        try:
            branch = self.query_one("#ns-branch-input", Input).value.strip()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            branch = ""
        if not branch:
            self._set_error("Branch name required.")
            return
        try:
            self.app._svc_sessions.create_new_session(branch, self._ns_base, self)  # type: ignore[attr-defined]
        except Exception as exc:  # il-ex-1-exempt: Exception from create_new_session surfaced to user via _set_error; overlay stays open for retry
            self._set_error(str(exc))

    def _run_merge(
        self, payload: "InterruptPayload", *, close_on_success: bool
    ) -> None:
        try:
            self.app._svc_sessions.run_merge(  # type: ignore[attr-defined]
                payload.session_id,
                self._merge_strategy,
                close_on_success=close_on_success,
                overlay=self,
            )
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
            pass

    # ── Choice navigation (used by _app_key_handler) ────────────────────────

    def select_choice(self, delta: int) -> None:
        """Move choice selection by delta (-1 up, +1 down). No-op if no choices."""
        payload = self._current_payload
        if payload is None or not payload.choices:
            return
        new_sel = max(0, min(len(payload.choices) - 1, payload.selected + delta))
        if new_sel == payload.selected:
            return
        payload.selected = new_sel
        # Mirror selection to linked legacy state (backward-compat for tests
        # that assert on ChoiceOverlayState.selected after arrow keys).
        linked = getattr(payload, "_linked_state", None)
        if linked is not None:
            try:
                linked.selected = new_sel
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
        sel_id = {
            InterruptKind.CLARIFY: "clarify-choices",
            InterruptKind.APPROVAL: "approval-choices",
            InterruptKind.SLASH_CONFIRM: "slash-confirm-choices",
            InterruptKind.UNDO: "undo-choices",
        }.get(payload.kind)
        if sel_id is not None:
            self._refresh_choice_static(sel_id)

    def confirm_choice(self) -> None:
        """Resolve the currently-selected choice."""
        # G-1: ignore inflight Enter that was queued before a replace
        if _time.monotonic() < self._enter_blocked_until:
            return
        payload = self._current_payload
        if payload is None or not payload.choices:
            self.dismiss_current("")
            return
        chosen = payload.choices[payload.selected]
        # A-2: double-Enter guard for destructive choices
        if chosen.id in {"always", "session"} and payload.kind == InterruptKind.APPROVAL:
            if self._confirm_destructive_id != chosen.id:
                self._confirm_destructive_id = chosen.id
                if self._confirm_destructive_timer is not None:
                    try:
                        self._confirm_destructive_timer.stop()
                    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                        pass
                self._confirm_destructive_timer = self.set_timer(  # il-timer-exempt: stored in handle; stopped before re-arming
                    1.5, self._clear_destructive_confirm
                )
                # Show confirmation prompt in countdown strip
                try:
                    self.query_one("#interrupt-countdown", Static).update(
                        f"[bold yellow]⚠ Press Enter again to confirm '{chosen.id}'[/bold yellow]"  # il-glyph-exempt: pre-DSR literal
                    )
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
                return
        self._clear_destructive_confirm()
        self.dismiss_current(chosen.id)


# ── Alias registration ─────────────────────────────────────────────────────

# Register the alias names into InterruptOverlay's _css_type_names so
# `query_one(ClarifyWidget)` etc. resolve to the canonical instance.
from hermes_cli.tui.overlays._aliases import register_interrupt_aliases  # noqa: E402

register_interrupt_aliases(InterruptOverlay)


__all__ = [
    "InterruptChoice",
    "InterruptKind",
    "InterruptOverlay",
    "InterruptPayload",
    "InputSpec",
]
