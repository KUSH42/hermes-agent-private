"""ToolPanel — binary collapse, result wiring, keyboard.

Architecture: tui-tool-panel-spec-binary-collapse.md
"""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import logging

_log = logging.getLogger(__name__)

import collections
import threading
import time
from typing import TYPE_CHECKING, Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from ._actions import _ToolPanelActionsMixin, _ToolPanelKindMixin
from ._completion import _ToolPanelCompletionMixin
from ._footer import (
    BodyPane,
    FooterPane,
    _CollapsedActionStrip,
)
from hermes_cli.tui.tool_panel.layout_resolver import (
    ToolBlockLayoutResolver,
    LayoutDecision,
    DensityResult,
    DensityTier,
)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ResultKind
    from hermes_cli.tui.services.tools import ToolCallViewState
    from textual.events import Key, Click, MouseScrollUp, MouseScrollDown


# TBC-3: max entries in the slow-renderer tag cache; prevents unbounded growth over a
# long session with many distinct tool_call_ids.
_SLOW_RENDERER_CACHE_MAXSIZE: int = 64

# ER-3: thin Static subclasses for ERR-phase body; never enter the renderer pipeline.

class StderrTailWidget(Static):
    """Static display for last N stderr lines — clamp-bypassing."""

    DEFAULT_CSS = "StderrTailWidget { color: $text-muted; padding: 0 2; }"

    def __init__(self, lines: "tuple[str, ...]", **kwargs: Any) -> None:
        super().__init__("\n".join(lines), **kwargs)


class PayloadTailWidget(Static):
    """Fallback: tail of stdout payload when no stderr tail is available."""

    DEFAULT_CSS = "PayloadTailWidget { color: $text-muted; padding: 0 2; }"

    def __init__(self, payload: str, **kwargs: Any) -> None:
        super().__init__(payload, **kwargs)


class EmptyOutputWidget(Static):
    """Placeholder rendered when neither stderr nor payload is available."""

    DEFAULT_CSS = "EmptyOutputWidget { color: $text-muted 50%; padding: 0 2; }"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("(no output)", classes="--err-empty", **kwargs)


def pick_err_body_widget(view: "ToolCallViewState") -> Widget:
    """ER-3: select the body widget for an ERR row; never calls the renderer pipeline."""
    if getattr(view, "tool_name", None) in WEB_TOOL_NAMES:
        from rich.text import Text
        from hermes_cli.tui.web_result_model import literal_web_text
        raw = "\n".join(view.stderr_tail) if getattr(view, "stderr_tail", None) else getattr(view, "payload", "")
        if raw:
            return PayloadTailWidget(Text(literal_web_text(raw)))
    if getattr(view, "stderr_tail", None):
        return StderrTailWidget(view.stderr_tail)
    if getattr(view, "payload", None):
        return PayloadTailWidget(view.payload)
    return EmptyOutputWidget()


# LL-1: pure helper — testable without Textual machinery.
_LL1_FLASH_TEXT: dict["DensityTier", str] = {}  # populated lazily to avoid import cycle

# SLR-1: tier CSS class names — one active at a time, toggled in _apply_layout.
_TIER_CLASS_NAMES: dict["DensityTier", str] = {
    DensityTier.HERO:    "tool-panel--tier-hero",
    DensityTier.DEFAULT: "tool-panel--tier-default",
    DensityTier.COMPACT: "tool-panel--tier-compact",
    DensityTier.TRACE:   "tool-panel--tier-trace",
}


def set_axis(view: "Any", axis: str, value: Any) -> None:
    """Delegate to the canonical axis mutator.

    Kept as a module-level shim so tests can patch either this module or the
    services module and still intercept ToolPanel's density-axis writes.
    """
    from hermes_cli.tui.services.tools import set_axis as _set_axis

    _set_axis(view, axis, value)


def density_flash_text(
    last: "DensityResult | None",
    new_tier: "DensityTier",
    reason: str,
) -> str:
    """Return flash text for an auto tier change, or '' if suppressed.  # il-glyph-exempt: pre-DSR literal

    Suppression rules (first match wins):
      1. last is None → initial resolve, no flash
      2. last.tier == new_tier → same tier, no flash
      3. reason != "auto" → user/error_override/initial, no flash
      4. Otherwise → flash with tier-specific text
    """
    if last is None:
        return ""
    if last.tier == new_tier:
        return ""
    if reason != "auto":
        return ""
    _map = {
        DensityTier.HERO:    "★ hero view",
        DensityTier.COMPACT: "▤ compact view",  # il-glyph-exempt: pre-DSR literal
        DensityTier.TRACE:   "≡ trace view",  # il-glyph-exempt: pre-DSR literal
        DensityTier.DEFAULT: "default view",
    }
    return _map.get(new_tier, "")


class ToolPanel(_ToolPanelKindMixin, _ToolPanelActionsMixin, _ToolPanelCompletionMixin, Widget):
    """Unified tool-call display container — binary collapse.  # il-glyph-exempt: pre-DSR literal

    Completion event:
    ToolPanel.Completed is posted on set_result_summary so ToolGroup can
    re-aggregate without coupling.

    Compose tree:
        ToolPanel
        ├── BodyPane      (hosts the streaming/static block)
        ├── FooterPane    (shown when result has content and not collapsed)
        └── _hint_row     (focus hint, height=auto, empty when unfocused)
    collapsed reactive:
        False (default) → body + conditional footer visible
        True            → header only (body + footer hidden)
    """

    class Completed(Message):
        """Posted when the panel receives a result summary."""

    class PathFocused(Message):
        """Posted on first focus when block has a clickable path (OSC 8 hint)."""
        def __init__(self, panel: "ToolPanel") -> None:
            super().__init__()
            self.panel = panel

    DEFAULT_CSS = """
    ToolPanel { height: auto; layout: vertical; }
    ToolPanel FooterPane.has-actions > .action-row { display: none; }
    ToolPanel StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: none; }
    ToolPanel:focus StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }
    """
    # TBV-FF-H1: --browsed and --expanded CSS rules removed — those classes are never set
    # in Python code (dead rules).
    # TBV-FF-H2: ToolPanel:focus .action-row rule removed — subsumed by
    # ToolPanel:focus-within in hermes.tcss:921 (which is the sole surviving gate).
    _content_type: str = "tool"
    can_focus = True

    COMPONENT_CLASSES = {
        "tool-panel--accent",
        "tool-panel--error",
        "tool-panel--grouped",
        "tool-panel--focused",
    }

    BINDINGS = [
        Binding("enter", "toggle_collapse",  "Toggle",           show=False),
        Binding("c",     "copy_body",         "Copy output",      show=False),
        Binding("Y",     "copy_input",        "Copy input",       show=False),
        Binding("C",     "copy_ansi",        "Copy +color",      show=False),
        Binding("H",     "copy_html",        "Copy HTML",        show=False),
        Binding("I",     "copy_invocation",  "Copy invocation",  show=False),
        Binding("u",     "copy_urls",        "Copy URLs",        show=False),
        Binding("o",     "open_primary",     "Open",             show=False),
        Binding("e",     "copy_err",         "Copy stderr",      show=False),
        Binding("p",     "copy_paths",       "Copy paths",       show=False),
        Binding("+",     "expand_lines",     "Expand lines",     show=False),
        Binding("-",     "collapse_lines",   "Collapse lines",   show=False),
        Binding("*",     "expand_all_lines", "Expand all",       show=False),
        Binding("D",       "density_cycle",         "Density ↓",  show=False),
        Binding("shift+d", "density_cycle_reverse", "Density ↑",  show=False),
        Binding("r",     "retry",            "Retry",            show=False),
        Binding("t",     "cycle_kind",       "Render as",        show=False),
        Binding("T",     "kind_revert",      "Revert kind",      show=False),
        Binding("E",     "edit_cmd",         "Edit cmd",         show=False),
        Binding("a",     "edit_args",        "Edit args",        show=False),
        Binding("O",     "open_url",         "Open URL",         show=False),
        Binding("f",     "toggle_tail_follow", "tail", show=False),
        Binding("j",     "copy_json",             "Copy JSON", show=False),  # TB3-4: MCP result JSON copy; falls through to scroll_body_down when no copy_json action
        Binding("j",     "scroll_body_down",      "↓",    show=False),
        Binding("k",     "scroll_body_up",        "↑",    show=False),
        Binding("J",     "scroll_body_page_down", "↓↓",   show=False),
        Binding("K",     "scroll_body_page_up",   "↑↑",   show=False),
        Binding("<",     "scroll_body_top",        "Top",  show=False),
        Binding(">",     "scroll_body_bottom",     "End",  show=False),
        Binding("question_mark", "show_help",         "Help",    show=False),
        Binding("P",     "copy_full_path",   "Copy full path",   show=False),
        Binding("x",     "dismiss_error_banner", "Dismiss",      show=False),
        Binding("ctrl+space",    "show_context_menu", "Menu",    show=False),
    ]

    collapsed: reactive[bool] = reactive(False, layout=False)
    density: reactive[DensityTier] = reactive(DensityTier.DEFAULT, layout=False)

    @property
    def detail_level(self) -> int:
        return 0 if self.collapsed else 2

    @detail_level.setter
    def detail_level(self, value: int) -> None:
        self.collapsed = (value == 0)

    def __init__(self, block: Widget, tool_name: str | None = None, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._block = block
        self._tool_name = tool_name or ""
        from hermes_cli.tui.tool_category import classify_tool
        self._category = classify_tool(self._tool_name)

        self._auto_collapsed: bool = False
        self._user_collapse_override: bool = False
        self._should_auto_collapse: bool = False
        self._result_summary_v4: "ResultSummaryV4 | None" = None
        self._start_time: float = time.monotonic()
        self._completed_at: float | None = None
        self._header_remediation_hint: str | None = None
        self._result_paths: list[str] = []
        self._last_resize_w: int = 0
        self._saved_visible_start: int | None = None

        self._toggle_hint_shown_at: float = 0.0
        self._hint_visible: bool = False

        self._tool_args: dict | None = None

        self._plan_tool_call_id: str | None = None

        self._collapsed_strip: _CollapsedActionStrip | None = None
        self._body_pane: BodyPane | None = None
        self._footer_pane: FooterPane | None = None
        self._hint_row: Static | None = None

        self._discovery_shown: bool = False

        # Deferred renderer swap: set when _swap_renderer fires before compose().
        # Consumed in on_mount() once _body_pane is available.
        self._pending_renderer_swap: "tuple[type, Any, Any] | None" = None

        self._view_state: "ToolCallViewState | None" = None  # wired by service after mount
        # TBM-5: queue _apply_layout decisions that arrive before _view_state is wired,
        # so the axis-bus density write is replayed once the service attaches view-state.
        self._pending_layout_decisions: list[LayoutDecision] = []
        # TBC-3: per-block set of renderer classes that exceeded _SLOW_DEADLINE_S on first build.
        # Keyed by tool_call_id (or str(id(self)) as fallback). Evicted on block unmount.
        # Bounded to _SLOW_RENDERER_CACHE_MAXSIZE entries (FOOTER-SLOW-RENDERER-CACHE-GROWS).
        self._slow_renderer_classes_by_block: "collections.OrderedDict[str, set[type]]" = collections.OrderedDict()
        self._resolver = ToolBlockLayoutResolver()
        self._resolver.subscribe(self._on_tier_change)
        # LL-1: track last density result to suppress redundant flashes
        self._last_density_result: DensityResult | None = None
        self._user_override_tier: DensityTier | None = None
        self._parent_clamp_tier: "DensityTier | None" = None  # set by ChildPanel via subscription

        from hermes_cli.tui.tool_category import ToolCategory
        if self._category == ToolCategory.SHELL and hasattr(block, "_should_strip_cwd"):
            block._should_strip_cwd = True

    def compose(self) -> ComposeResult:
        self._collapsed_strip = _CollapsedActionStrip()
        self._body_pane = BodyPane(self._block, category=self._category)
        self._body_pane._history_render_owner = getattr(self, "_history_live_lease", None)
        self._footer_pane = FooterPane()
        self._hint_row = Static("", classes="--focus-hint")
        # Lift the header out of the block so it survives apply_density block replacement.
        header = getattr(self._block, "_header", None)
        if header is not None:
            self._block._header_lifted = True
            yield header
        yield self._collapsed_strip
        yield self._body_pane
        yield self._footer_pane
        yield self._hint_row

    def toggle(self) -> None:
        """Delegate browse-mode toggle to action_toggle_collapse."""
        self.action_toggle_collapse()

    def on_focus(self) -> None:
        _log.debug("TBV-FF-H1: ToolPanel %s gained focus", id(self))

    def on_blur(self) -> None:
        _log.debug("TBV-FF-H1: ToolPanel %s lost focus", id(self))

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        from hermes_cli.tui.perf import measure

        with measure("tool_panel_v3_mount_ms", budget_ms=8.0, silent=True):
            self._on_mount_impl()

    def _on_mount_impl(self) -> None:
        from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS

        self.add_class(f"category-{self._category.value}")
        # L-RAIL-1: accent rail is gated on plan presence; added by ToolRenderingService
        # at creation time (for sites that have tool_call_id) or by the reactive watcher
        # below (for late-arriving plan batches and sites without a tool_call_id).
        self.watch(self.app, "planned_calls", self._on_planned_calls_changed)

        header = getattr(self._block, "_header", None)
        if header is not None:
            header._panel = self

        if header is not None:
            # Use panel DOM id when available; fall back to object identity so panels
            # created without an explicit id (e.g. via mount_tool_block) still get a channel.
            _panel_key = self.id if self.id is not None else str(id(self))
            try:
                from hermes_cli.tui.services.feedback import ToolHeaderAdapter
                self.app.feedback.register_channel(
                    f"tool-header::{_panel_key}",
                    ToolHeaderAdapter(header),
                )
            except Exception:  # il-ex-1-exempt: FeedbackService not yet registered; header channel optional; intentional_fire_and_forget
                pass

        self.collapsed = False

        # Flush any renderer swap that arrived before compose() ran.
        if self._pending_renderer_swap is not None:
            renderer_cls, payload, cls_result = self._pending_renderer_swap
            try:
                self._swap_renderer(renderer_cls, payload, cls_result)
                self._pending_renderer_swap = None  # clear only on success
            except Exception:
                _log.exception(
                    "deferred _swap_renderer failed in on_mount; pending slot retained (swap was not applied)"
                )

        if self._result_summary_v4 is not None:
            self._apply_complete_auto_collapse()

        # L-R1: bind this panel to its own view (concrete binding wins over block attribute).
        try:
            vs = self._view_state or getattr(self._block, "_tool_call_view_state", None)
            if vs is not None:
                self.app._svc_tools._associate_tool_panel(vs, panel=self)
        except Exception:
            _log.warning("L-R1: on_mount association failed", exc_info=True)

        # STR-2: notify OutputPanel of new content arrival for badge counting.
        try:
            from textual.css.query import NoMatches
            from hermes_cli.tui.widgets.output_panel import OutputPanel
            op = self.app.query_one(OutputPanel)
            op._increment_anchored_pending_count()
        except Exception:  # il-ex-1-exempt: OutputPanel may not be mounted yet; best-effort badge update; intentional_fire_and_forget
            pass

    def _on_planned_calls_changed(self, planned_calls: list) -> None:
        """Reactive watcher: add accent rail when this panel's tool_call_id enters the plan.

        L-RAIL-1: handles (a) creation sites without tool_call_id at creation time, and
        (b) plan batches that arrive after mount for already-created panels.
        Uses _plan_tool_call_id (set by ToolRenderingService where known; absent otherwise).
        """
        tid = getattr(self, "_plan_tool_call_id", None)
        if tid and any(c.tool_call_id == tid for c in planned_calls):
            self.add_class("tool-panel--accent")

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_unmount(self) -> None:
        try:
            _panel_key = self.id if self.id is not None else str(id(self))
            self.app.feedback.deregister_channel(f"tool-header::{_panel_key}")
        except Exception:  # il-ex-1-exempt: FeedbackService unavailable on unmount; deregistration best-effort, safe; intentional_fire_and_forget
            pass
        # TBC-3: evict slow-renderer tag for this block to prevent stale entries
        # from accumulating across block reuse cycles.
        try:
            vs = self._view_state
            if vs is not None:
                tid = getattr(vs, "tool_call_id", None)
                if tid and tid in self._slow_renderer_classes_by_block:
                    del self._slow_renderer_classes_by_block[tid]
        except Exception:  # il-ex-1-exempt: best-effort eviction; safe to swallow; intentional_fire_and_forget
            pass
        # TB4-2: deregister axis watcher.
        if getattr(self, "_axis_watcher_registered", False):
            try:
                vs = self._view_state
                if vs is not None:
                    from hermes_cli.tui.services.tools import remove_axis_watcher
                    remove_axis_watcher(vs, self._on_view_axis_change)
            except Exception:  # il-ex-1-exempt: best-effort on unmount; intentional_fire_and_forget
                pass

    def _attach_axis_watcher(self, vs: "Any") -> None:
        """TB4-2: subscribe to view-state axis changes for err-body lock release and streaming flag."""
        if getattr(self, "_axis_watcher_registered", False):
            return
        try:
            from hermes_cli.tui.services.tools import add_axis_watcher
            add_axis_watcher(vs, self._on_view_axis_change)
            self._axis_watcher_registered = True
        except Exception:  # il-ex-1-exempt: best-effort; axis watcher is an enhancement; intentional_fire_and_forget
            pass

    def _sync_footer_streaming(self, view: "Any") -> None:
        """Own the footer streaming rule: true only for STARTED or STREAMING."""
        footer = self._footer_pane  # type: ignore[attr-defined]
        if footer is None:
            return
        from hermes_cli.tui.services.tools import ToolCallState
        footer._is_streaming = view.state in (ToolCallState.STARTED, ToolCallState.STREAMING)
        footer._refresh_visibility()

    def _on_view_axis_change(self, view: "Any", axis: str, old: "Any", new: "Any") -> None:
        """TB4-2 / TB4-14: react to view-state axis changes."""
        if axis != "state":
            return
        from hermes_cli.tui.services.tools import ToolCallState
        # TB4-14: set/clear _is_streaming on FooterPane.
        self._sync_footer_streaming(view)
        # TB4-2: ERROR → any other state must unlock the err-body pane.
        if old == ToolCallState.ERROR and new != ToolCallState.ERROR:
            body_pane = self._body_pane  # type: ignore[attr-defined]
            if body_pane is not None and getattr(body_pane, "_err_body_locked", False):
                body_pane._unlock_err_body()
                try:
                    last = self._last_density_result  # type: ignore[attr-defined]
                    from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
                    tier = last.tier if last is not None else DensityTier.DEFAULT
                    body_pane.apply_density(tier)
                except Exception:
                    _log.exception("TB4-2: re-apply_density after err-body unlock failed")

    def on_block_removed(self, message: "Any") -> None:
        """TB4-8: prune slow-renderer registry for the replaced block."""
        tc_id = getattr(message, "tool_call_id", None)
        if tc_id is not None:
            self._slow_renderer_classes_by_block.pop(tc_id, None)

    def watch_collapsed(self, old: bool, new: bool) -> None:
        if new:
            if hasattr(self._block, "_visible_start"):
                current = self._block._visible_start
                if self._saved_visible_start is None or current > 0:
                    self._saved_visible_start = current
        else:
            if (self._saved_visible_start is not None and
                    hasattr(self._block, "_visible_start") and
                    hasattr(self._block, "_all_plain")):
                try:
                    saved = int(self._saved_visible_start)
                    total = int(len(self._block._all_plain))
                    visible_cap = int(getattr(self._block, "_visible_cap", 200) or 200)
                    end = min(total, saved + visible_cap)
                    self._block.rerender_window(saved, end)
                except Exception:
                    _log.debug("rerender_window on uncollapse failed", exc_info=True)

        body_container = getattr(self._block, "_body", None)
        if body_container is not None:
            body_container.styles.display = "none" if new else "block"

        if old != new:
            try:
                self.remove_class(f"-l{old}")
                self.add_class(f"-l{new}")
            except AttributeError:  # il-ex-1-exempt: add/remove_class fails on partially initialized widget; CSS best-effort
                pass

        header = getattr(self._block, "_header", None)
        if header is not None:
            header.refresh()

        self._refresh_collapsed_strip()

    # ------------------------------------------------------------------
    # Density resolver callback and view-state mirror
    # ------------------------------------------------------------------

    def _lookup_view_state(self) -> "Any | None":
        """Return the ToolCallViewState for this panel's tool_call_id, or None."""
        tool_call_id = getattr(self, "_plan_tool_call_id", None)
        if tool_call_id is None:
            return None
        try:
            svc = self.app._svc_tools
            # Use the public helper rather than direct dict access.  This method is
            # only called from _apply_layout, which enforces the Textual message-thread
            # invariant (line 438-439), so no lock is needed — event-loop reads are
            # safe per the _state_lock contract in ToolsService.__init__.
            vs = svc.live_by_id(tool_call_id)
        except Exception:  # il-ex-1-exempt: _svc_tools not yet attached; view-state lookup returns None safely
            _log.debug("tool_panel._core:480: swallowed", exc_info=True)
            return None
        # TBM-5: when view-state is found for the first time, drain any
        # _apply_layout decisions that arrived before it was wired so the
        # axis bus catches up.
        if vs is not None and self._pending_layout_decisions:
            ToolPanel._replay_pending_layout(self, vs)
        # TB4-2: register axis watcher on first successful lookup.
        if vs is not None:
            self._attach_axis_watcher(vs)
        return vs

    def _on_tier_change(self, decision: LayoutDecision) -> None:
        """Resolver subscriber — receives full LayoutDecision; delegate directly."""
        self._apply_layout(decision)

    def _publish_layout_axis(self, vs: "Any", decision: LayoutDecision) -> None:
        """TBM-5: write density tier + density_reason to the view-state axis bus."""
        # LL-1/LL-3: write density_reason to view so header can read it.
        # Map "parent_clamp" → "user" for the 4-value density_reason type.
        # density_reason MUST be set before set_axis(density) so watchers see consistent pair.
        # Future: if density_reason gains a second consumer, promote to set_axis (Resolution A).
        dr = decision.reason
        if dr == "parent_clamp":
            dr = "user"
        vs.density_reason = dr  # type: ignore[assignment]
        set_axis(vs, "density", decision.tier)

    def _replay_pending_layout(self, vs: "Any") -> None:
        """TBM-5: replay any _apply_layout calls that fired before view-state was wired.

        Called by the service immediately after the first _view_state assignment.
        Only the axis-bus write is replayed; CSS-class mutation already fired
        at queue time.
        """
        while self._pending_layout_decisions:
            decision = self._pending_layout_decisions.pop(0)
            self._publish_layout_axis(vs, decision)

    def _retry_pending_layout(self) -> None:
        """TB5-4: called via call_after_refresh when _apply_layout found no view-state.

        If view-state is now available, drain pending decisions. Idempotent —
        safe to call multiple times; _replay_pending_layout empties the queue.
        """
        vs = self._view_state or self._lookup_view_state()
        if vs is not None and self._pending_layout_decisions:
            self._replay_pending_layout(vs)

    def _apply_layout(self, decision: LayoutDecision) -> None:
        """Apply a resolved LayoutDecision atomically (view-state axis first).

        Must run on the Textual message thread. Axis watchers fire synchronously
        before the Reactive watcher chain, so cross-subsystem readers always see
        the new tier when they are invoked.
        """
        try:
            app = self.app
            thread_id = getattr(app, "_thread_id", None)
        except Exception:  # il-ex-1-exempt: app not yet available pre-mount; thread_id check skipped
            _log.debug("tool_panel._core:539: swallowed", exc_info=True)
            app = None
            thread_id = None
        if thread_id is not None and threading.get_ident() != thread_id:
            raise RuntimeError("_apply_layout must run on Textual message thread")

        # 1. Axis-bus write FIRST — fires synchronous watchers.
        # TBM-5: when view-state is not yet wired, queue the decision so the
        # axis-bus write is replayed by _replay_pending_layout. CSS-class
        # mutation below still fires unconditionally.
        vs = self._view_state or self._lookup_view_state()
        if vs is None:
            self._pending_layout_decisions.append(decision)
            # TB5-4: schedule a replay attempt after the next refresh so that
            # if view-state arrives in the same tick we don't permanently drop
            # the density axis write.
            if self.is_attached:
                try:
                    self.call_after_refresh(self._retry_pending_layout)
                except Exception:
                    _log.debug("TB5-4: call_after_refresh(_retry_pending_layout) failed", exc_info=True)
        else:
            ToolPanel._publish_layout_axis(self, vs, decision)

        # SLR-1: toggle tier class for CSS margin contract; mutual exclusion.
        for _cls in _TIER_CLASS_NAMES.values():
            self.remove_class(_cls)
        self.add_class(_TIER_CLASS_NAMES[decision.tier])

        # TB-12: toggle ERR phase class for rhythm gap (concept §Multi-block rhythm).
        try:
            _vs_for_err = self._view_state or self._lookup_view_state()
            from hermes_cli.tui.services.tools import ToolCallState as _TCS
            _is_err_phase = (
                _vs_for_err is not None
                and _vs_for_err.state == _TCS.ERROR
            )
            self.set_class(_is_err_phase, "tool-panel--phase-err")
        except Exception:  # il-ex-1-exempt: ERR class is decorative rhythm aid; safe to skip; intentional_fire_and_forget
            pass

        # LL-1: flash on auto tier change.
        _reason = decision.reason if decision.reason != "parent_clamp" else "user"
        new_result = DensityResult(tier=decision.tier, reason=_reason)  # type: ignore[arg-type]
        flash_text = density_flash_text(self._last_density_result, decision.tier, decision.reason)
        self._last_density_result = new_result
        if flash_text and self.is_attached:
            try:
                from hermes_cli.tui.services import feedback as _fb
                self.app.feedback.flash(
                    "hint-bar",
                    flash_text,
                    duration=1.2,
                    priority=_fb.LOW,   # LOW = 0; yield to all diagnostic flashes
                    key=_fb.HINT_KEY_DENSITY_CHANGE,
                )
            except Exception:
                _log.debug("density flash failed", exc_info=True)

        # 2. Reactives — Textual schedules watcher dispatch after this returns.
        self.density = decision.tier
        self.collapsed = (decision.tier == DensityTier.COMPACT)
        self._auto_collapsed = (
            decision.tier == DensityTier.COMPACT and not self._user_collapse_override
        )
        history = getattr(self.app, "_svc_transcript", None)
        entries = getattr(self, "_history_entries", {})
        view = getattr(self, "_view_state", None)
        if history is not None and history.enabled is True and entries and view is not None:
            override = (getattr(view.user_kind_override, "value", view.user_kind_override),
                        bool(self._user_collapse_override))
            if override != getattr(self, "_history_recorded_override", None):
                self._history_recorded_override = override
                history.defer(history.update_overrides, next(iter(entries)), *override)

        # 3. Footer visibility — sole owner; watch_collapsed no longer toggles it.
        if self._footer_pane is not None:
            fp = self._footer_pane
            if decision.tier == DensityTier.COMPACT and fp._show_all_artifacts:
                fp._show_all_artifacts = False
                fp._rebuild_chips()
            self._footer_pane.set_density(decision.tier)
            self._footer_pane.display = decision.footer_visible

        # 4. Header tier mirror.
        header = getattr(self._block, "_header", None)
        if header is not None:
            header._density_tier = decision.tier
            header.refresh()

        # 5. Body pane density delegation.
        if self._body_pane is not None:
            _err_locked = getattr(self._body_pane, "_err_body_locked", False)
            if _err_locked:
                pass  # ER-3: ERR body mounted; never apply_density
            else:
                _vs = self._view_state or self._lookup_view_state()
                if _vs is not None:
                    from hermes_cli.tui.services.tools import ToolCallState
                    if _vs.state == ToolCallState.ERROR:
                        self._body_pane.mount_static(pick_err_body_widget(_vs))
                    else:
                        self._body_pane.apply_density(decision.tier)
                else:
                    self._body_pane.apply_density(decision.tier)

    # ------------------------------------------------------------------
    # KL-2 + KL-6: Keystroke / mouse recorder hooks
    # ------------------------------------------------------------------

    def _ks_context(self) -> "tuple[str, str, str | None]":
        """Return (block_id, phase, kind_val) for keystroke/mouse logging."""
        vs = self._view_state or self._lookup_view_state()
        if vs is not None:
            block_id = vs.tool_call_id or (
                f"gen-{vs.gen_index}" if vs.gen_index is not None else "unknown"
            )
            phase = vs.state.value
            kind_val = vs.kind.kind.value if vs.kind is not None else None
        else:
            block_id = "unknown"
            phase = "unknown"
            kind_val = None
        if block_id == "unknown":
            panel_id = self.id or ""
            if panel_id.startswith("tool-"):
                block_id = panel_id[len("tool-"):]
        return block_id, phase, kind_val

    def on_key(self, event: "Key") -> None:
        """KL-2: Keystroke recorder hook — fires before BINDINGS dispatch."""
        from ._keystroke_log import record, ENABLED
        if not ENABLED:
            return
        block_id, phase, kind_val = self._ks_context()
        record(
            key=event.key,
            block_id=block_id,
            phase=phase,
            kind=kind_val,
            density=getattr(self.density, "value", "default"),
            focused=self.has_focus,
        )

    def on_click(self, event: "Click") -> None:
        """KL-6a: Mouse click recorder."""
        from ._keystroke_log import record_mouse, ENABLED
        if not ENABLED:
            return
        block_id, phase, kind_val = self._ks_context()
        btn = event.button
        button = "left" if btn == 1 else "middle" if btn == 2 else "right" if btn == 3 else "unknown"
        record_mouse(
            button=button,
            x=event.x,
            y=event.y,
            widget=type(event.widget).__name__ if event.widget is not None else "unknown",
            block_id=block_id,
            phase=phase,
            kind=kind_val,
            density=getattr(self.density, "value", "default"),
            focused=self.has_focus,
        )

    def on_mouse_scroll_up(self, event: "MouseScrollUp") -> None:
        """KL-6b: Scroll-up recorder."""
        from ._keystroke_log import record_mouse, ENABLED
        if not ENABLED:
            return
        block_id, phase, kind_val = self._ks_context()
        record_mouse(
            button="scroll_up",
            x=event.x,
            y=event.y,
            widget=type(event.widget).__name__ if event.widget is not None else "unknown",
            block_id=block_id,
            phase=phase,
            kind=kind_val,
            density=getattr(self.density, "value", "default"),
            focused=self.has_focus,
        )

    def on_mouse_scroll_down(self, event: "MouseScrollDown") -> None:
        """KL-6c: Scroll-down recorder."""
        from ._keystroke_log import record_mouse, ENABLED
        if not ENABLED:
            return
        block_id, phase, kind_val = self._ks_context()
        record_mouse(
            button="scroll_down",
            x=event.x,
            y=event.y,
            widget=type(event.widget).__name__ if event.widget is not None else "unknown",
            block_id=block_id,
            phase=phase,
            kind=kind_val,
            density=getattr(self.density, "value", "default"),
            focused=self.has_focus,
        )


from hermes_cli.tui._mixin_check import assert_mixin_order  # noqa: E402
assert_mixin_order(
    ToolPanel,
    "_ToolPanelKindMixin",
    "_ToolPanelActionsMixin",
    "_ToolPanelCompletionMixin",
)
