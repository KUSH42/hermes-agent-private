"""plan_panel.py — PlanPanel widget (R1).

Bottom-docked, collapsible strip that surfaces the agent's current work queue.

Sections:
  _PlanPanelHeader  — title + collapse chevron
  _NowSection       — currently-executing tool + elapsed timer
  _NextSection      — pending tools (max 5 + "+N more")
  _BudgetSection    — turn cost/token display, click opens UsageOverlay

SK-2: plan-now-fg and plan-pending-fg are skinnable tokens declared in
COMPONENT_VAR_DEFAULTS and hermes.tcss; consumed via $plan-now-fg / $plan-pending-fg
in _NowSection.DEFAULT_CSS and _NextSection.DEFAULT_CSS.
"""
from __future__ import annotations

from hermes_cli.tui.animation import frame_interval

import logging
import inspect
import os
import time
from typing import TYPE_CHECKING, Any, ClassVar

_log = logging.getLogger(__name__)

from rich.text import Text as RichText
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from hermes_cli.tui.widgets.utils import _format_compact_tokens

if TYPE_CHECKING:
    from hermes_cli.tui.plan_types import PlannedCall

# ---------------------------------------------------------------------------
# Deterministic mode guard
# ---------------------------------------------------------------------------

_DETERMINISTIC = bool(os.environ.get("HERMES_DETERMINISTIC"))  # il-env-exempt: module-level constant; is_truthy_env not available at this import stage


def _accessibility_mode() -> bool:
    """True when HERMES_ACCESSIBILITY=1 env var is set."""
    return bool(os.environ.get("HERMES_ACCESSIBILITY"))  # il-env-exempt: pre-existing pattern; migrate to is_truthy_env() in a follow-up


# ---------------------------------------------------------------------------
# Glyph helpers (accessibility-aware)
# ---------------------------------------------------------------------------

def _glyph_running() -> str:
    return "*" if _accessibility_mode() else "●"  # il-glyph-exempt: pre-DSR literal


def _glyph_pending() -> str:
    return ">" if _accessibility_mode() else "▸"  # il-glyph-exempt: pre-DSR literal


def _glyph_done() -> str:
    return "[ok]" if _accessibility_mode() else "✓"  # il-glyph-exempt: pre-DSR literal


def _glyph_error() -> str:
    return "[X]" if _accessibility_mode() else "✗"  # il-glyph-exempt: pre-DSR literal


# ---------------------------------------------------------------------------
# Pure-function helper for testing (no widget needed)
# ---------------------------------------------------------------------------

def _format_plan_line(call: "PlannedCall", width: int = 60) -> str:
    """Format a single PlannedCall as a plain-text line.

    Pure function — safe to call from tests without mounting.
    """
    from hermes_cli.tui.plan_types import PlanState
    if call.state == PlanState.RUNNING:
        glyph = _glyph_running()
    elif call.state == PlanState.PENDING:
        glyph = _glyph_pending()
    elif call.state == PlanState.DONE:
        glyph = _glyph_done()
    elif call.state in (PlanState.ERROR, PlanState.CANCELLED, PlanState.SKIPPED):
        glyph = _glyph_error()
    else:
        glyph = "?"
    label = call.label[:width - 4] if len(call.label) > width - 4 else call.label
    return f"{glyph} {label}"


# ---------------------------------------------------------------------------
# _PlanEntry  (focusable plan line — P1-1)
# ---------------------------------------------------------------------------


class _PlanEntryChannelAdapter:
    """Minimal ChannelAdapter for _PlanEntry flash channel (WIRE-7).

    Per-entry flash hints appear as a transient suffix on the renderable
    text; restore reverts to the entry's original text.
    """

    def __init__(self, entry: "_PlanEntry") -> None:
        self._entry = entry

    @property
    def widget(self) -> "Any | None":
        return self._entry

    def apply(self, state: "Any") -> None:
        entry = self._entry
        if not getattr(entry, "is_mounted", False):
            from hermes_cli.tui.services.feedback import ChannelUnmountedError
            raise ChannelUnmountedError("_PlanEntry not mounted")
        base = entry._base_text or str(entry.renderable)
        entry._base_text = entry._base_text or str(entry.renderable)
        # Static.update through the widget's own update() so WID2-3 path still applies.
        entry.update(f"{base}  {state.message}")

    def restore(self) -> None:
        entry = self._entry
        if not getattr(entry, "is_mounted", False):
            return
        base = entry._base_text or ""
        if base:
            entry.update(base)


class _PlanEntry(Static, can_focus=True):
    """Focusable plan entry line that links to its ToolPanel."""

    DEFAULT_CSS = """
    _PlanEntry {
        height: 1;
    }
    _PlanEntry:focus {
        background: $accent 10%;
    }
    _PlanEntry:hover {
        background: $accent 6%;
    }
    """

    BINDINGS: ClassVar[list[Any]] = [
        Binding("c", "cancel",   "Cancel",   show=False),
        Binding("x", "dismiss",  "Dismiss",  show=False),
        Binding("p", "promote",  "Promote",  show=False),
        Binding("d", "detail",   "Detail",   show=False),
    ]

    def __init__(
        self,
        text: str,
        tool_call_id: str | None = None,
        detail_text: str = "",
        **kwargs: object,
    ) -> None:
        super().__init__(text, **kwargs)
        self._tool_call_id = tool_call_id
        # WIRE-7-DETAIL: init-time snapshot of expand-line; static.
        self._detail_text: str = detail_text
        # Set on first expand only — used to restore on collapse.
        self._collapsed_text: str | None = None
        self._expanded: bool = False
        # Tracks the "base" entry text so flash restore reverts cleanly.
        self._base_text: str = text

    def update(self, text: str) -> None:  # type: ignore[override]
        """Mutate text in place (WID2-3: avoids async remove+mount race)."""
        super().update(text)

    # il-super-chain-1-exempt: Static has no on_mount; channel registration only
    def on_mount(self) -> None:
        if not self._tool_call_id:
            return
        try:
            self.app.feedback.register_channel(
                self._channel_name(),
                _PlanEntryChannelAdapter(self),
            )
        except Exception:  # il-ex-1-exempt: flash is decorative; fallback is silent if registration fails
            _log.debug("_PlanEntry.on_mount: register_channel failed", exc_info=True)

    # il-super-chain-1-exempt: Static has no on_unmount; channel deregistration only
    def on_unmount(self) -> None:
        if not self._tool_call_id:
            return
        try:
            self.app.feedback.deregister_channel(self._channel_name())
        except Exception:  # il-ex-1-exempt: deregister failure during teardown is non-fatal; channel may already be gone
            _log.debug("_PlanEntry.on_unmount: deregister_channel failed", exc_info=True)

    def _channel_name(self) -> str:
        return f"plan-entry::{self._tool_call_id}"

    def _flash(self, message: str, *, tone: str = "info", duration: float = 1.5) -> None:
        """Best-effort flash through the registered channel."""
        if not self._tool_call_id:
            return
        try:
            self.app.feedback.flash(
                self._channel_name(),
                message,
                duration=duration,
                tone=tone,
            )
        except Exception:  # il-ex-1-exempt: flash is decorative; missing channel is silent fallback (no user-visible regression)
            _log.debug("_PlanEntry._flash failed", exc_info=True)

    def on_click(self) -> None:
        self._jump()

    def on_key(self, event: events.Key) -> None:
        # 'c'/'x'/'p'/'d' route via BINDINGS → action_* methods; do not duplicate here.
        if event.key == "enter" and self._tool_call_id:
            self._jump()
            event.stop()
        elif event.key == "escape":
            event.stop()  # WID2-13 + TDB-I I-12: unconditional — must not leak to modal layer
            try:
                self.app.query_one("#input-area").focus()
            except Exception:
                _log.warning("_PlanEntry escape: could not focus #input-area", exc_info=True)

    def _jump(self) -> None:
        if not self._tool_call_id:
            return
        try:
            svc = getattr(self.app, "_svc_browse", None)
            if svc is not None:
                result = svc.scroll_to_tool(self._tool_call_id)
                if inspect.isawaitable(result):
                    self.app.run_worker(result,group='history-plan-jump',exclusive=True)
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_PlanEntry._jump: scroll_to_tool failed", exc_info=True)  # scroll_to_tool failed; panel remains at current position

    # ------------------------------------------------------------------
    # WIRE-7 mutation actions (cancel / dismiss / promote / detail)
    # ------------------------------------------------------------------

    def _broker(self) -> "Any | None":
        """Return the PlanSyncBroker, or None if the service chain is unavailable."""
        try:
            return self.app._svc_tools._plan_broker
        except Exception:  # il-ex-1-exempt: service chain absent in headless tests; broker None is safe fallback (action becomes no-op)
            _log.debug("_PlanEntry._broker: lookup failed", exc_info=True)
            return None

    def action_cancel(self) -> None:
        """`c` key: cancel via PlanSyncBroker.request_cancel."""
        if not self._tool_call_id:
            return
        broker = self._broker()
        if broker is None:
            return
        try:
            result = broker.request_cancel(self._tool_call_id)
        except Exception:
            _log.warning("_PlanEntry.action_cancel: broker raised", exc_info=True)
            self._flash("⚠ cancel failed", tone="warn")  # il-glyph-exempt: pre-DSR literal
            return
        if result:
            self._flash("✕ cancelled", tone="info")  # il-glyph-exempt: pre-DSR literal
        else:
            # HIGH-3: already-complete race; not an error.
            self._flash("already complete", tone="info", duration=0.5)

    def action_dismiss(self) -> None:
        """`x` key: dismiss via broker (UI-only, TODO TUI-WIRE-7)."""
        if not self._tool_call_id:
            return
        broker = self._broker()
        if broker is None:
            return
        broker.request_dismiss(self._tool_call_id)
        self._flash(
            "⚠ dismiss: not yet wired (TODO TUI-WIRE-7)", tone="warn",  # il-glyph-exempt: pre-DSR literal
        )

    def action_promote(self) -> None:
        """`p` key: promote via broker (UI-only, TODO TUI-WIRE-7)."""
        if not self._tool_call_id:
            return
        broker = self._broker()
        if broker is None:
            return
        try:
            pending = broker.planned_calls_pending()
        except Exception:  # il-ex-1-exempt: stub broker without pending helper falls through to single-item check; safe to ignore
            _log.debug("_PlanEntry.action_promote: planned_calls_pending failed", exc_info=True)
            pending = []
        if len(pending) <= 1:
            self._flash("nothing to promote", tone="info", duration=0.5)
            return
        broker.request_promote(self._tool_call_id)
        self._flash(
            "⚠ promote: not yet wired (TODO TUI-WIRE-7)", tone="warn",  # il-glyph-exempt: pre-DSR literal
        )

    def action_detail(self) -> None:
        """`d` key: toggle in-place expanded view of detail_text."""
        if not self._detail_text:
            self._flash("no detail available", tone="info", duration=0.5)
            return
        if not self._expanded:
            # First-expand-time snapshot of the renderable (MED-3 semantics).
            self._collapsed_text = str(self.renderable)
            self.update(f"{self._collapsed_text}\n{self._detail_text}")
            try:
                self.styles.height = 2
            except Exception:  # il-ex-1-exempt: styles.height write may fail in stubbed widgets; expand text still visible via update()
                _log.debug("_PlanEntry.action_detail: styles.height=2 failed", exc_info=True)
            self._expanded = True
            self._base_text = f"{self._collapsed_text}\n{self._detail_text}"
        else:
            base = self._collapsed_text if self._collapsed_text is not None else ""
            self.update(base)
            try:
                self.styles.height = 1
            except Exception:  # il-ex-1-exempt: styles.height write may fail in stubbed widgets; collapse text still applied via update()
                _log.debug("_PlanEntry.action_detail: styles.height=1 failed", exc_info=True)
            self._expanded = False
            self._base_text = base


# ---------------------------------------------------------------------------
# _NowSection
# ---------------------------------------------------------------------------

class _NowSection(Vertical):
    """Shows the currently-executing tool with an elapsed timer."""

    DEFAULT_CSS = """
    _NowSection {
        height: auto;
        width: 1fr;
        display: none;
        color: $plan-now-fg;
    }
    _NowSection.--visible { display: block; }
    """

    _elapsed_s: int = 0
    _timer_handle: Any = None
    _start_monotonic: float = 0.0
    _base_text: str = ""

    def compose(self) -> ComposeResult:
        yield _PlanEntry("", id="now-line")

    def show_call(self, call: "PlannedCall") -> None:
        """Update the Now line and (re)start the elapsed timer."""
        self._start_monotonic = call.started_at if call.started_at is not None else time.monotonic()
        self._elapsed_s = 0
        label = call.label[:50] if len(call.label) > 50 else call.label
        self._base_text = f"{_glyph_running()} {label}"
        elapsed = 0 if _DETERMINISTIC else int(time.monotonic() - self._start_monotonic)
        new_text = self._base_text if elapsed < 3 else f"{self._base_text}  [{elapsed}s]"
        detail = f"{call.tool_name} {call.args_preview}".strip()
        try:
            existing = self.query_one("#now-line", _PlanEntry)
            existing._tool_call_id = call.tool_call_id
            existing._detail_text = detail
            existing.update(new_text)
        except NoMatches:  # il-ex-1-swallow: no existing entry; create a new one
            entry = _PlanEntry(new_text, tool_call_id=call.tool_call_id, detail_text=detail, id="now-line")
            self.mount(entry)
        self._ensure_timer()

    def clear(self) -> None:
        """Clear the Now line and stop the timer."""
        self._base_text = ""
        try:
            self.query_one("#now-line", _PlanEntry).update("")
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        self._stop_timer()

    def _ensure_timer(self) -> None:
        if _DETERMINISTIC:
            return
        if self._timer_handle is None:
            self._timer_handle = frame_interval(self, 2.0, self._tick, kind='status')  # il-timer-exempt: stored in handle; stopped in _stop_timer

    def _stop_timer(self) -> None:
        if self._timer_handle is not None:
            try:
                self._timer_handle.stop()
            except Exception:  # il-ex-1-exempt: swallow
                _log.debug("_NowSection._stop_timer: timer stop failed", exc_info=True)  # timer stop failed; handle cleared below
            self._timer_handle = None

    # il-super-chain-1-exempt: Widget has no on_unmount; bogus super call removed (cf. cfc277eaf for ReasoningPanel)
    def on_unmount(self) -> None:
        self._stop_timer()

    def _tick(self) -> None:
        if _DETERMINISTIC:
            return
        elapsed = int(time.monotonic() - self._start_monotonic)
        self._elapsed_s = elapsed
        self._update_now_line(elapsed)

    def _refresh_display(self, call: "PlannedCall") -> None:
        label = call.label[:50] if len(call.label) > 50 else call.label
        glyph = _glyph_running()
        self._base_text = f"{glyph} {label}"
        elapsed = 0 if _DETERMINISTIC else int(time.monotonic() - self._start_monotonic)
        self._update_now_line(elapsed)

    def _update_now_line(self, elapsed: int) -> None:
        """Apply current elapsed to the Now line. Uses _base_text — never string-parses."""
        if elapsed >= 3:
            text = f"{self._base_text}  [{elapsed}s]"
        else:
            text = self._base_text
        try:
            self.query_one("#now-line", Static).update(text)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass


# ---------------------------------------------------------------------------
# _NextSection
# ---------------------------------------------------------------------------

class _NextSection(Vertical):
    """Shows pending tools (up to 5 + overflow indicator)."""

    DEFAULT_CSS = """
    _NextSection {
        height: auto;
        width: 1fr;
        display: none;
        color: $plan-pending-fg;
        opacity: 0.8;
    }
    _NextSection.--visible { display: block; }
    """

    _MAX_VISIBLE = 5

    def compose(self) -> ComposeResult:
        yield Static("", id="next-header")

    def update_calls(self, calls: "list[PlannedCall]") -> None:
        """Rebuild the next section content."""
        from hermes_cli.tui.plan_types import PlanState
        pending = [c for c in calls if c.state == PlanState.PENDING]
        container = self
        # Remove all children except the header
        for child in list(container.children):
            if child.id != "next-header":
                child.remove()

        if not pending:
            try:
                self.query_one("#next-header", Static).update("")
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
            return

        try:
            self.query_one("#next-header", Static).update("Next:")
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

        limit = self._MAX_VISIBLE
        visible = pending[:limit]
        overflow = len(pending) - limit

        new_children: list[Widget] = []
        for call in visible:
            indent = "  " * call.depth
            glyph = _glyph_pending()
            label = call.label[:50] if len(call.label) > 50 else call.label
            new_children.append(_PlanEntry(
                f"  {indent}{glyph} {label}",
                tool_call_id=call.tool_call_id,
                detail_text=f"{call.tool_name} {call.args_preview}".strip(),
                classes="plan-pending-line",
            ))

        if overflow > 0:
            more = Static(f"  … +{overflow} more", classes="plan-more-line", id="next-more")
            new_children.append(more)

        if new_children:
            container.mount(*new_children)


# ---------------------------------------------------------------------------
# _BudgetSection
# ---------------------------------------------------------------------------

class _BudgetSection(Horizontal):
    """Shows turn cost and token counts. Click opens UsageOverlay."""

    DEFAULT_CSS = """
    _BudgetSection {
        height: 1;
        width: 1fr;
        display: none;
    }
    _BudgetSection.--visible { display: block; }
    _BudgetSection:hover {
        background: $accent 8%;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="budget-line")

    def update_budget(self, cost_usd: float, tokens_in: int, tokens_out: int) -> None:
        """Refresh the budget display."""
        cost_str = f"${cost_usd:.2f}" if cost_usd > 0 else "$0.00"
        in_k = f"{tokens_in / 1000:.1f}k" if tokens_in >= 1000 else str(tokens_in)
        out_k = f"{tokens_out / 1000:.1f}k" if tokens_out >= 1000 else str(tokens_out)
        text = f"{cost_str} · {in_k}↑ {out_k}↓"
        try:
            self.query_one("#budget-line", Static).update(text)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def on_click(self) -> None:
        """Open UsageOverlay on click."""
        try:
            app = self.app
            if app.has_focus_capturing_modal():  # WID2-15: suppress click when modal is active
                return
            from hermes_cli.tui.overlays import UsageOverlay
            ov = app.query_one(UsageOverlay)
            if hasattr(ov, "show_overlay"):
                ov.show_overlay()
            else:
                ov.add_class("--visible")
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_BudgetSection.on_click: UsageOverlay query failed", exc_info=True)  # UsageOverlay absent; best-effort — no crash on click


# ---------------------------------------------------------------------------
# _ChipSegment  (P1-2)
# ---------------------------------------------------------------------------

class _ChipSegment(Static, can_focus=False):
    """One clickable chip segment inside the collapsed plan header."""

    DEFAULT_CSS = """
    _ChipSegment {
        height: 1;
        width: auto;
        padding: 0 1;
    }
    _ChipSegment:hover {
        background: $accent 10%;
        color: $text;
    }
    """

    def __init__(self, text: str, action: str = "", **kwargs: object) -> None:
        super().__init__(text, **kwargs)
        self._chip_action = action  # "jump_running", "jump_first_error", "usage"

    def on_click(self) -> None:
        if self._chip_action == "jump_running":
            self._jump_running()
        elif self._chip_action == "jump_first_error":
            self._jump_first_error()
        elif self._chip_action == "usage":
            self._open_usage()

    def _jump_running(self) -> None:
        try:
            calls = getattr(self.app, "planned_calls", [])
            from hermes_cli.tui.plan_types import PlanState
            running = next((c for c in calls if c.state == PlanState.RUNNING), None)
            if running:
                result = self.app._svc_browse.scroll_to_tool(running.tool_call_id)
                if inspect.isawaitable(result):
                    self.app.run_worker(result,group='history-plan-jump',exclusive=True)
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_ChipSegment._jump_running: scroll_to_tool failed", exc_info=True)  # scroll_to_tool failed; best-effort chip click

    def _jump_first_error(self) -> None:
        try:
            calls = getattr(self.app, "planned_calls", [])
            from hermes_cli.tui.plan_types import PlanState
            err = next((c for c in calls if c.state == PlanState.ERROR), None)
            if err:
                result = self.app._svc_browse.scroll_to_tool(err.tool_call_id)
                if inspect.isawaitable(result):
                    self.app.run_worker(result,group='history-plan-jump',exclusive=True)
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_ChipSegment._jump_first_error: scroll_to_tool failed", exc_info=True)  # scroll_to_tool failed; best-effort chip click

    def _open_usage(self) -> None:
        try:
            from hermes_cli.tui.overlays import UsageOverlay
            ov = self.app.query_one(UsageOverlay)
            if hasattr(ov, "show_overlay"):
                ov.show_overlay()
            else:
                ov.add_class("--visible")
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_ChipSegment._open_usage: UsageOverlay query failed", exc_info=True)  # UsageOverlay absent; best-effort — no crash on open


# ---------------------------------------------------------------------------
# _PlanPanelHeader
# ---------------------------------------------------------------------------

class _PlanPanelHeader(Horizontal):
    """Title bar with collapse/expand chevron and segmented chip (P1-2/P1-3)."""

    DEFAULT_CSS = """
    _PlanPanelHeader {
        height: 1;
        width: 1fr;
    }
    _PlanPanelHeader:hover {
        background: $accent 5%;
    }
    _PlanPanelHeader #plan-f9-badge {
        dock: right;
        width: auto;
        color: $text-muted 50%;
        padding: 0 1;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="plan-header-label")        # expanded: full label
        yield Static("", id="plan-chip-title")           # collapsed: "Plan ▸ "
        # chip segments (hidden when expanded)
        yield _ChipSegment("", id="chip-running",  action="jump_running")
        yield _ChipSegment("", id="chip-done",     action="")            # no action
        yield _ChipSegment("", id="chip-errors",   action="jump_first_error")
        yield _ChipSegment("", id="chip-cost",     action="usage")
        yield Static("[F9]", id="plan-f9-badge")         # P1-3

    def update_header(self, collapsed: bool, running: int, pending: int,
                      done: int, errors: int = 0, cost_usd: float = 0.0,
                      next_tool_name: str = "", tokens_in: int = 0,
                      tokens_out: int = 0) -> None:
        """Refresh the header line."""
        chevron = "▸" if collapsed else "▾"  # il-glyph-exempt: pre-DSR literal
        if collapsed:
            self._show_chip(chevron, running, pending, done, errors, cost_usd, next_tool_name,
                            tokens_in=tokens_in, tokens_out=tokens_out)
        else:
            self._show_full(chevron)

    def _show_full(self, chevron: str) -> None:
        try:
            self.query_one("#plan-header-label", Static).update(f"Plan {chevron}")
            self.query_one("#plan-header-label").display = True
            for seg_id in ("plan-chip-title", "chip-running", "chip-done",
                           "chip-errors", "chip-cost"):
                self.query_one(f"#{seg_id}").display = False
            self.query_one("#plan-f9-badge").display = True
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def _show_chip(self, chevron: str, running: int, pending: int,
                   done: int, errors: int, cost_usd: float,
                   next_tool_name: str = "", tokens_in: int = 0,
                   tokens_out: int = 0) -> None:
        # A5: show next tool name + pending count; drop running/done counts
        try:
            self.query_one("#plan-header-label").display = False

            title_text = f"Plan {chevron}  "
            if next_tool_name:
                title_text += f"next: {next_tool_name}"
            elif pending == 0 and (running > 0 or done > 0):
                title_text += "all done"
            else:
                title_text += "—"
            if pending > 0:
                title_text += f"  {pending}⏵"
            self.query_one("#plan-chip-title", Static).update(title_text)
            self.query_one("#plan-chip-title").display = True

            # running and done segments hidden (A5: dropped from chip)
            r_seg = self.query_one("#chip-running", _ChipSegment)
            r_seg.display = False

            d_seg = self.query_one("#chip-done", _ChipSegment)
            d_seg.display = False

            e_seg = self.query_one("#chip-errors", _ChipSegment)
            e_seg.display = errors > 0
            if errors:
                e_seg.update(RichText.from_markup(f"[bold red]{errors}✗[/bold red]"))  # il-glyph-exempt: pre-DSR literal

            c_seg = self.query_one("#chip-cost", _ChipSegment)
            budget_non_zero = cost_usd > 0 or tokens_in > 0 or tokens_out > 0
            c_seg.display = budget_non_zero
            if cost_usd > 0:
                c_seg.update(f"${cost_usd:.2f}")
            else:
                c_seg.update(f"{_format_compact_tokens(tokens_in)}↑ {_format_compact_tokens(tokens_out)}↓")

            self.query_one("#plan-f9-badge").display = True
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def on_click(self) -> None:
        """Toggle collapse via the app reactive."""
        try:
            app = self.app
            app.plan_panel_collapsed = not app.plan_panel_collapsed
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("_PlanPanelHeader.on_click: collapse toggle failed", exc_info=True)  # reactive write failed; collapse state unchanged


# ---------------------------------------------------------------------------
# PlanPanel
# ---------------------------------------------------------------------------

class PlanPanel(Vertical):
    """Bottom-docked plan/action queue panel.

    Composed of three subsections: Now, Next, Budget.
    Collapses to a one-line chip via plan_panel_collapsed reactive.
    """

    DEFAULT_CSS = """
    PlanPanel {
        dock: bottom;
        height: auto;
        max-height: 12;
        width: 1fr;
        background: $surface;
        border-top: solid $panel-border;
        display: none;
    }
    PlanPanel.--active {
        display: block;
    }
    PlanPanel.--collapsed {
        height: 1;
        max-height: 1;
    }
    PlanPanel._now-section {
        display: block;
    }
    """

    _active_hide_timer: Any = None

    def compose(self) -> ComposeResult:
        yield _PlanPanelHeader()
        yield _NowSection()
        yield _NextSection()
        yield _BudgetSection()

    # il-super-chain-1-exempt: Vertical base has no lifecycle ops; watcher registration done here
    def on_mount(self) -> None:
        """Register watchers for app-level reactives."""
        app = self.app
        try:
            self.watch(app, "planned_calls", self._on_planned_calls_changed)
            self.watch(app, "turn_cost_usd", self._on_budget_changed)
            self.watch(app, "turn_tokens_in", self._on_budget_changed)
            self.watch(app, "turn_tokens_out", self._on_budget_changed)
            self.watch(app, "plan_panel_collapsed", self._on_collapse_changed)
            self._rebuild()
            self._on_collapse_changed(getattr(self.app, "plan_panel_collapsed", True))
        except Exception:
            _log.exception("PlanPanel.on_mount: watcher registration failed")
            try:
                self._show_panel_unavailable()
            except Exception:
                _log.exception("_show_panel_unavailable failed")

    def _show_panel_unavailable(self) -> None:
        """Hide normal panel sections and mount a placeholder on watcher failure."""
        try:
            for cls in (_PlanPanelHeader, _NowSection, _NextSection, _BudgetSection):
                for w in self.query(cls):
                    w.display = False
            self.mount(Static("panel unavailable", id="plan-unavailable"))
        except Exception:
            _log.exception("_show_panel_unavailable failed")

    # il-super-chain-1-exempt: Vertical→Container→Widget has no on_unmount; bogus super call removed
    def on_unmount(self) -> None:
        if self._active_hide_timer is not None:
            try:
                self._active_hide_timer.stop()
            except Exception:
                _log.debug("PlanPanel: active_hide_timer stop on unmount", exc_info=True)
            self._active_hide_timer = None

    def _on_planned_calls_changed(self, calls: list) -> None:
        self._rebuild()
        from hermes_cli.tui.plan_types import PlanState
        has_active = any(c.state in (PlanState.PENDING, PlanState.RUNNING) for c in calls)
        has_any = bool(calls)
        try:
            app = self.app
            if has_active:
                app.add_class("plan-active")
            else:
                app.remove_class("plan-active")
        except Exception:  # il-ex-1-exempt: CSS-only side effect; failure is non-fatal
            _log.debug("PlanPanel._do_show_active: app CSS class toggle failed", exc_info=True)  # app CSS class toggle failed; display continues with stale value
        # Debounced --active hide
        if has_any:
            # Show immediately; cancel any pending hide timer
            if self._active_hide_timer is not None:
                try:
                    self._active_hide_timer.stop()
                except Exception:  # il-ex-1-exempt: CSS-only side effect; failure is non-fatal
                    _log.debug("PlanPanel._do_show_active: timer stop failed", exc_info=True)  # timer stop failure; non-fatal, timer handle cleared below
                self._active_hide_timer = None
            try:
                self.add_class("--active")
            except Exception:  # il-ex-1-exempt: CSS-only side effect; failure is non-fatal
                _log.debug("PlanPanel._do_show_active: widget CSS class add failed", exc_info=True)  # widget CSS class add failed; display continues without --active class
        else:
            # Defer hide by 3s
            if self._active_hide_timer is None:
                self._active_hide_timer = self.set_timer(3.0, self._do_hide_active)  # il-timer-exempt: stored in handle; _do_hide_active clears it
        # Budget visibility
        self._refresh_budget_visibility(has_active, calls)

    def _do_hide_active(self) -> None:
        if not self.is_mounted:  # HYG4-4: guard against unmount race
            return
        self._active_hide_timer = None
        try:
            self.remove_class("--active")
            self.app.remove_class("plan-active")
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("PlanPanel._do_hide_active: class removal failed", exc_info=True)  # CSS class removal failed; widget may already be unmounted

    def _on_budget_changed(self, _=None) -> None:
        try:
            from hermes_cli.tui.plan_types import PlanState  # local import — avoids circular at module level
            cost_usd  = float(getattr(self.app, "turn_cost_usd",   0.0) or 0.0)
            tokens_in = int(  getattr(self.app, "turn_tokens_in",  0)   or 0)
            tokens_out= int(  getattr(self.app, "turn_tokens_out", 0)   or 0)
            budget = self.query_one(_BudgetSection)
            budget.update_budget(cost_usd, tokens_in, tokens_out)
            planned_calls = list(getattr(self.app, "planned_calls", []) or [])
            has_active = any(
                getattr(c, "state", None) == PlanState.RUNNING
                for c in planned_calls
            )
            calls = planned_calls
            self._rebuild_header()
            self._refresh_budget_visibility(has_active, calls)
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("PlanPanel._on_budget_changed: DOM update failed", exc_info=True)
            # DOM query (_BudgetSection, _ChipSegment) can fail during app teardown
            # or before compose(); any budget-refresh failure is non-fatal — stale
            # header is acceptable, a crash is not.

    def _on_collapse_changed(self, collapsed: bool) -> None:
        if not self.is_mounted:
            return  # watch() callbacks survive on_unmount; guard DOM mutations
        if collapsed:
            self.add_class("--collapsed")
        else:
            self.remove_class("--collapsed")
        self._rebuild_header()
        # Show/hide body sections via --visible class
        # Budget section visibility is managed exclusively by _refresh_budget_visibility
        for sec_cls in (_NowSection, _NextSection):
            try:
                sec = self.query_one(sec_cls)
                sec.set_class(not collapsed, "--visible")
            except NoMatches:  # il-ex-1-exempt: swallow
                pass

    def _rebuild(self) -> None:
        """Rebuild all subsections from current app state."""
        try:
            calls: list = getattr(self.app, "planned_calls", [])
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("PlanPanel._rebuild: planned_calls read failed", exc_info=True)
            # tool call list parse failed; empty list is safe fallback
            calls = []
        self._rebuild_header()
        self._rebuild_now(calls)
        self._rebuild_next(calls)

    def _rebuild_header(self) -> None:
        try:
            calls: list = getattr(self.app, "planned_calls", [])
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("PlanPanel._rebuild_header: planned_calls read failed", exc_info=True)
            # tool call list parse failed; empty list is safe fallback
            calls = []
        from hermes_cli.tui.plan_types import PlanState
        running = sum(1 for c in calls if c.state == PlanState.RUNNING)
        pending = sum(1 for c in calls if c.state == PlanState.PENDING)
        done = sum(1 for c in calls if c.state == PlanState.DONE)
        errors = sum(1 for c in calls if c.state == PlanState.ERROR)
        # A5: resolve next pending tool name for chip display
        next_tool_name = ""
        for c in calls:
            if c.state == PlanState.PENDING:
                next_tool_name = getattr(c, "tool_name", "") or ""
                break
        try:
            cost_usd: float = getattr(self.app, "turn_cost_usd", 0.0)
            tokens_in_h: int = int(getattr(self.app, "turn_tokens_in", 0) or 0)
            tokens_out_h: int = int(getattr(self.app, "turn_tokens_out", 0) or 0)
        except Exception:  # il-ex-1-exempt: swallow
            _log.debug("PlanPanel._rebuild_header: budget read failed", exc_info=True)
            # cost_usd calculation failed; 0.0 is safe display fallback
            cost_usd = 0.0
            tokens_in_h = 0
            tokens_out_h = 0
        try:
            header = self.query_one(_PlanPanelHeader)
            header.update_header(getattr(self.app, "plan_panel_collapsed", True), running, pending, done, errors, cost_usd,
                                 next_tool_name=next_tool_name,
                                 tokens_in=tokens_in_h, tokens_out=tokens_out_h)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def _rebuild_now(self, calls: list) -> None:
        from hermes_cli.tui.plan_types import PlanState
        running = [c for c in calls if c.state == PlanState.RUNNING]
        try:
            now_sec = self.query_one(_NowSection)
            if running:
                now_sec.show_call(running[0])
            else:
                now_sec.clear()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def _rebuild_next(self, calls: list) -> None:
        try:
            next_sec = self.query_one(_NextSection)
            next_sec.update_calls(calls)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def _refresh_budget_visibility(self, has_active: bool, calls: list) -> None:
        # A13: show budget when idle+expanded+non-zero; no timer race
        app = self.app
        cost_usd = getattr(app, "turn_cost_usd", 0.0)
        tokens_in = getattr(app, "turn_tokens_in", 0)
        tokens_out = getattr(app, "turn_tokens_out", 0)
        budget_non_zero = cost_usd > 0 or tokens_in > 0 or tokens_out > 0
        show = (
            not has_active
            and not getattr(self.app, "plan_panel_collapsed", True)
            and budget_non_zero
        )
        try:
            self.query_one(_BudgetSection).set_class(show, "--visible")
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
