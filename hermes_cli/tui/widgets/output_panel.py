"""OutputPanel, OutputPanelScrollBadge, and ScrollState."""
from __future__ import annotations

import logging
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.containers import ScrollableContainer
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from hermes_cli.config import DEFAULT_CONFIG
from ._events import OUTPUT_PANEL_WIDTH_READY
from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin

_log = logging.getLogger(__name__)

# LP-COL-1: canonical body indent constant — mirrors $body-indent in hermes.tcss.
# Every top-level OutputPanel surface (UserMessagePanel, ToolPanel BodyPane,
# ReasoningPanel, CopyableBlock) must land its first text column at this offset.
BODY_INDENT_COLUMNS: int = 2

if TYPE_CHECKING:
    from .turn_warning_banner import TurnWarningBanner


# ---------------------------------------------------------------------------
# ScrollState — W-11 tri-state scroll position enum
# ---------------------------------------------------------------------------


class ScrollState(StrEnum):
    """W-11: three-state scroll position enum for OutputPanel."""
    PINNED = "pinned"      # at live edge; auto-scroll active
    ANCHORED = "anchored"  # user scrolled up; pending-count badge shown
    JUMPED = "jumped"      # programmatic browse jump; jump-hint badge shown


# ---------------------------------------------------------------------------
# OutputPanel — scrollable output container
# ---------------------------------------------------------------------------


class OutputPanel(ManagedTimerMixin, ScrollableContainer):
    """Scrollable output area containing MessagePanels + live in-progress line.

    ``_user_scrolled_up`` is ``True`` when the user has manually scrolled away
    from the bottom.  When this flag is set, automatic ``scroll_end()`` calls
    from streaming output are suppressed so the user can read previous content
    without losing their position.  The flag is cleared when the scroll
    moves downward into the live bottom zone.
    """

    DEFAULT_CSS = """
    OutputPanel {
        height: 1fr;
        overflow-y: auto;
        overflow-x: hidden;
    }
    """

    # D6: panel must be focusable so its Space/Esc bindings reach it
    # when no descendant has focus.
    can_focus = True

    BOTTOM_TOLERANCE_ROWS = 2

    # W-11: tri-state scroll position reactive
    scroll_state: reactive[ScrollState] = reactive(ScrollState.PINNED)

    BINDINGS = [
        # D6: streaming-only — non-priority so a focused child (e.g.
        # CopyableRichLog) handles Space normally; Esc bubbles to the
        # panel only when no overlay/child claims it first.
        Binding("space", "pause_scroll", "pause-scroll", show=False),
        Binding("escape", "cancel_streaming", "cancel", show=False),
        # TBV-7: jump to first abandoned block when warning banner is visible
        Binding("w", "jump_to_abandoned", "jump to abandoned", show=False),
    ]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        from .utils import _boost_layout_caches
        _boost_layout_caches(self, box_model_maxsize=256, arrangement_maxsize=32)
        # W-11: _user_scrolled_up is now a property backed by scroll_state;
        # keep these two extra fields for anchored-badge tracking.
        self._updating_scroll_state: bool = False
        # True while the startup animation plays: auto-follow stays off so the banner stays at the top.
        self._startup_hold: bool = False
        self._last_scroll_origin: str | None = None
        self._anchored_pending_count: int = 0
        self._turn_raw_output: str = ""
        # RZ-OP-H2: cache last seen (w, h) to gate _resolve_layout on layout-relevant change.
        self._last_resize_geom: tuple[int, int] = (-1, -1)
        # VFD-D1: geom-keyed gate so underfill warning fires at most once per resize key.
        self._underfill_logged_for_geom: tuple[int, int] | None = None
        # TBV-7: track incomplete (abandoned) block IDs at turn boundary
        self._abandoned_block_ids: list[str] = []
        # STR-6: tracked reserve-clear timer so it can be cancelled on re-flush
        self._reserve_clear_timer: "object | None" = None
        self._user_scroll_token: object | None = None
        self._follow_generation = 0
        self._layout_scroll_active = False
        self.history_window = None
        self._history_window = None

    def attach_history_window(self, service):
        """Use archive residency only after durable history starts."""
        if self.history_window is None:
            from ..transcript.window import TranscriptWindowController
            self.history_window = TranscriptWindowController(self, service)
            self._history_window = self.history_window
        self.history_window.schedule()
        return self.history_window

    @property
    def _user_scrolled_up(self) -> bool:
        """W-11: True when not PINNED (ANCHORED or JUMPED)."""
        return self.scroll_state != ScrollState.PINNED

    @_user_scrolled_up.setter
    def _user_scrolled_up(self, v: bool) -> None:
        """W-11: writing True → ANCHORED; writing False → PINNED.  # il-glyph-exempt: pre-DSR literal

        JUMPED → PINNED is not allowed via a bool write; that transition
        must follow downward user movement to the live edge.
        M13: re-entrancy guard prevents watch_scroll_state from cycling back.
        """
        if self._updating_scroll_state:
            return  # M13: re-entrancy guard
        if not v and self.scroll_state == ScrollState.JUMPED:
            return  # JUMPED→PINNED requires downward user movement at the live edge
        self._updating_scroll_state = True
        try:
            self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
        finally:
            self._updating_scroll_state = False

    # D6 actions ----------------------------------------------------
    def action_pause_scroll(self) -> None:
        """D6: toggle _user_scrolled_up while streaming.

        Idle: no-op (Space behaviour for the panel itself is undefined;
        focused children handle their own Space).
        """
        if not getattr(self.app, "status_streaming", False):
            return
        if self.scroll_state == ScrollState.PINNED:
            self._follow_generation += 1
            self.app.animator.force_stop_animation(self, "scroll_y")
            self._user_scroll_token = None
            self.scroll_state = ScrollState.ANCHORED
        elif self.history_window is not None and not self.history_window.at_live_edge:
            self.run_worker(self._resume_live_follow(), group="resume-follow", exclusive=True)
        else:
            self._resume_follow_at_bottom()

    async def _resume_live_follow(self) -> None:
        """Restore the live history window before an explicit Space resume."""
        generation = self._follow_generation
        try:
            await self.history_window.return_to_live_edge()
            if generation == self._follow_generation:
                self.call_after_refresh(self._resume_follow_at_bottom)
        except Exception:
            _log.exception("OutputPanel live follow resume failed")

    def _resume_follow_at_bottom(self) -> None:
        if not self._at_live_edge():
            return
        self.scroll_end(animate=False, immediate=True)
        if self._in_bottom_zone():
            self.scroll_state = ScrollState.PINNED

    def action_cancel_streaming(self) -> None:
        """D6: route Esc to cli.agent.interrupt() during streaming."""
        if not getattr(self.app, "status_streaming", False):
            return
        # STR-18: cancel any pending reserve-clear timer so the thinking reserve
        # doesn't flash briefly after interrupt on rapid interrupt→new-turn cycles.
        if self._reserve_clear_timer is not None:
            try:
                self._reserve_clear_timer.stop()  # type: ignore[union-attr]
            except Exception:  # il-ex-1-exempt: timer already expired; safe to ignore, intentional_fire_and_forget
                pass
            self._reserve_clear_timer = None
        try:
            cli = getattr(self.app, "cli", None)
            agent = getattr(cli, "agent", None) if cli is not None else None
            if agent is not None and hasattr(agent, "interrupt"):
                agent.interrupt()
        except Exception:
            _log.exception("OutputPanel cancel_streaming: agent.interrupt() failed")

    # TBV-7: abandoned block tracking ----------------------------------------

    def _collect_abandoned_blocks(self) -> None:
        """Snapshot IDs of incomplete StreamingToolBlocks before a new turn begins."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        self._abandoned_block_ids = [
            w.id
            for w in self.query(StreamingToolBlock)
            if not w._completed and w.id is not None
        ]

    def action_jump_to_abandoned(self) -> None:
        """TBV-7: scroll to first abandoned (incomplete) block when banner is visible."""
        if not self._abandoned_block_ids:
            return
        target_id = self._abandoned_block_ids[0]
        try:
            target = self.query_one(f"#{target_id}")
            self.scroll_state = ScrollState.JUMPED
            self._last_scroll_origin = "jump_to_abandoned"
            self.screen.scroll_to_widget(target, animate=True)
        except Exception:  # il-ex-1-exempt: widget may have been evicted; no-op is correct
            _log.debug("action_jump_to_abandoned: widget #%s not found (evicted?)", target_id)

    # -----------------------------------------------------------------------

    def reset_turn_capture(self) -> None:
        """Clear the raw assistant text capture for the next turn."""
        self._turn_raw_output = ""

    def record_raw_output(self, text: str) -> None:
        """Append raw streamed assistant text for the current turn."""
        if text:
            self._turn_raw_output += text

    def watch_scroll_y(self, old_y: float, new_y: float) -> None:
        """Re-engage auto-scroll when the user scrolls back to the bottom.

        Calls ``super()`` to let the base ``Widget.watch_scroll_y`` update
        ``vertical_scrollbar.position`` (so the thumb tracks the viewport)
        *and* trigger ``_refresh_scroll()`` for the viewport repaint.
        ``scroll_y`` is a reactive with ``repaint=False`` — without
        ``_refresh_scroll()`` the display stays frozen until an unrelated
        event triggers a refresh.
        """
        super().watch_scroll_y(old_y, new_y)
        controller = self.history_window
        if (controller is not None and self._user_scroll_token is not None
                and not self._layout_scroll_active):
            controller.scroll_changed(old_y, new_y)
        if (self._user_scroll_token is not None and not self._layout_scroll_active
                and old_y != new_y
                and not (controller is not None and controller.authored_scroll)):
            self._last_scroll_origin = None
            if new_y < old_y:
                self._follow_generation += 1
                self.scroll_state = ScrollState.ANCHORED
            elif self._at_live_edge() and self._in_bottom_zone():
                self.scroll_state = ScrollState.PINNED
            else:
                self.scroll_state = ScrollState.ANCHORED
        self._update_active_file_offscreen()  # S1-B

    def _update_active_file_offscreen(self) -> None:
        """S1-B: update status_active_file_offscreen based on scroll position."""
        try:
            app = self.app
        except Exception:  # il-ex-1-exempt: swallow
            # widget absent or unmounted; return early is correct
            return
        active_file = getattr(app, "status_active_file", "")
        if not active_file:
            app.status_active_file_offscreen = False
            return
        # Conservative: if scrolled at all and a file is active, show breadcrumb
        app.status_active_file_offscreen = self.scroll_y > 0

    # Lines scrolled per mouse wheel tick.  1 is the OS default; 3 matches
    # most browser/editor defaults and reduces scroll fatigue on long outputs.
    _SCROLL_LINES: int = DEFAULT_CONFIG["terminal"]["scroll_lines"]

    def is_user_scrolled_up(self) -> bool:
        """Whether the user has manually scrolled away from the live edge."""
        return self._user_scrolled_up

    def _get_scroll_lines(self) -> int:
        return getattr(getattr(self, "app", None), "_scroll_lines", self._SCROLL_LINES)

    def _scroll_update(self, virtual_size: Any) -> None:
        """Layout clamping must preserve follow intent during user animation."""
        self._layout_scroll_active = True
        try:
            super()._scroll_update(virtual_size)
        finally:
            self._layout_scroll_active = False

    def watch_virtual_size(self) -> None:
        """Keep pinned content at the live bottom when child layout changes."""
        if self.is_mounted and self.scroll_state == ScrollState.PINNED:
            self.scroll_end_if_pinned()

    def set_startup_hold(self, hold: bool) -> None:
        """Keep the view at the top (True) or restore normal follow (False) around startup animation."""
        self._startup_hold = hold

    def _at_live_edge(self) -> bool:
        controller = self.history_window
        return controller is None or (controller.at_live_edge and not controller.authored_scroll)

    def _in_bottom_zone(self) -> bool:
        position = min(self.max_scroll_y, max(0, self.scroll_y))
        return self.max_scroll_y - position <= self.BOTTOM_TOLERANCE_ROWS

    def _scroll_by_user(self, y: float, *, animate: bool = True) -> None:
        """Keep user origin through animation; ineffective input preserves intent."""
        self._startup_hold = False
        target = min(self.max_scroll_y, max(0, y))
        if target == self.scroll_y:
            return
        token = object()
        self._user_scroll_token = token

        def complete() -> None:
            if self._user_scroll_token is token:
                self._user_scroll_token = None
                if self.scroll_state == ScrollState.PINNED:
                    self.scroll_end_if_pinned()

        # Textual stops an earlier automatic animation before user movement.
        super()._scroll_to(y=target, animate=animate, on_complete=complete)

    def _scroll_to(self, *args: Any, **kwargs: Any) -> bool:
        """Programmatic navigation must not inherit a user animation's origin."""
        self._user_scroll_token = None
        return super()._scroll_to(*args, **kwargs)

    def on_mouse_scroll_up(self, event: Any) -> None:
        self._scroll_by_user(self.scroll_y - self._get_scroll_lines(), animate=False)
        event.prevent_default()

    def on_mouse_scroll_down(self, event: Any) -> None:
        self._scroll_by_user(self.scroll_y + self._get_scroll_lines(), animate=False)
        event.prevent_default()

    def on_scroll_up(self, event: Any) -> None:
        self.action_page_up()
        event.stop()
        event.prevent_default()

    def on_scroll_down(self, event: Any) -> None:
        self.action_page_down()
        event.stop()
        event.prevent_default()

    def on_scroll_to(self, event: Any) -> None:
        if event.y is not None:
            self._scroll_by_user(event.y, animate=event.animate)
        event.stop()
        event.prevent_default()

    def action_scroll_up(self) -> None:
        self._scroll_by_user(self.scroll_y - 1)

    def action_scroll_down(self) -> None:
        self._scroll_by_user(self.scroll_y + 1)

    def action_page_up(self) -> None:
        self._scroll_by_user(self.scroll_y - self.scrollable_content_region.height)

    def action_page_down(self) -> None:
        self._scroll_by_user(self.scroll_y + self.scrollable_content_region.height)

    def action_scroll_home(self) -> None:
        self._scroll_by_user(0)

    def action_scroll_end(self) -> None:
        if self.history_window is not None:
            self.app.run_worker(self.app._svc_transcript.return_to_live(),group='history-live',exclusive=True)
        else:
            self._scroll_by_user(self.max_scroll_y)

    # il-super-chain-1-exempt: ScrollableContainer base has no custom lifecycle ops
    def on_mount(self) -> None:
        # Cache width for the startup banner daemon thread.
        try:
            w = self.size.width
        except Exception:
            _log.warning("OutputPanel.on_mount: size.width unavailable", exc_info=True)
            w = 0
        if w > 0:
            # Subtract 1 for the vertical scrollbar (scrollbar-size-vertical: 1 in TCSS).
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
        # else: on_resize will set it once Textual completes initial layout
        self._width_fallback_timer = self._register_timer(  # HYG4-5: lifecycle-tracked
            self.set_timer(2.0, self._force_width_ready_fallback)
        )

    def on_unmount(self) -> None:
        if self.history_window is not None:
            self.history_window.close()
        OUTPUT_PANEL_WIDTH_READY.clear()
        self._width_fallback_timer = None  # HYG5-12: ManagedTimerMixin.on_unmount stops it via _stop_all_managed
        super().on_unmount()  # ManagedTimerMixin._stop_all_managed -> chain

    def _force_width_ready_fallback(self) -> None:
        """RZ-OP-L3: 2s deadline fallback — sets OUTPUT_PANEL_WIDTH_READY if no resize delivered width>0."""
        if not self.is_mounted:  # HYG4-5: guard against unmount race
            return
        if OUTPUT_PANEL_WIDTH_READY.is_set():
            return
        _log.warning(
            "OutputPanel: WIDTH_READY fallback fired "
            "(no resize delivered width>0 within 2s)"
        )
        if not getattr(self.app, "_startup_output_panel_width", None):
            self.app._startup_output_panel_width = 79  # 80-col default minus scrollbar
        OUTPUT_PANEL_WIDTH_READY.set()

    # W-9/W-11: gated scroll_end -----------------------------------------------

    def _increment_anchored_pending_count(self, count: int = 1) -> None:
        """STR-2: increment the pending-content count and refresh badge.

        Called by ToolPanel.on_mount and MessagePanel.on_mount when the user is
        not at the bottom, so non-streaming arrivals are counted in the badge.
        """
        # STR2-10: snapshot scroll_state once to eliminate the PINNED race window
        # between the is-scrolled-up check and the increment+badge-update.
        state = self.scroll_state
        if state != ScrollState.PINNED:
            self._anchored_pending_count += count
            self._update_scroll_badge()

    def scroll_end_if_pinned(self, *, animate: bool = False) -> None:
        """Follow after layout only if intent, generation, and live edge still agree.

        Double-deferred: first call_after_refresh lets pending FooterPane
        display changes settle; second fires scroll_end with updated virtual_size.
        """
        if self.scroll_state == ScrollState.PINNED:
            generation = self._follow_generation

            def follow() -> None:
                if (generation == self._follow_generation
                        and not self._startup_hold
                        and self.scroll_state == ScrollState.PINNED
                        and self._user_scroll_token is None
                        and self._at_live_edge()):
                    self._user_scroll_token = None
                    self.scroll_end(animate=animate, immediate=True)

            def after_layout() -> None:
                self.call_after_refresh(follow)

            self.call_after_refresh(after_layout)
        else:
            self._anchored_pending_count += 1
            self._update_scroll_badge()

    # W-11: badge helpers -------------------------------------------------------

    def _update_scroll_badge(self) -> None:
        """Sync badge visibility and pending count display."""
        try:
            badge = self.query_one(OutputPanelScrollBadge)
        except NoMatches:  # il-ex-1-exempt: swallow
            return  # not yet mounted; expected during startup
        if self.scroll_state == ScrollState.PINNED:
            self._anchored_pending_count = 0
            badge.remove_class("--visible")
        elif self.scroll_state == ScrollState.ANCHORED and self._anchored_pending_count > 0:
            badge.add_class("--visible")
        elif self.scroll_state == ScrollState.JUMPED:
            badge.add_class("--visible")
        else:
            badge.remove_class("--visible")
        badge.refresh()

    def watch_scroll_state(self, old: ScrollState, new: ScrollState) -> None:
        """Update pending feedback once per follow-state transition."""
        if old != new and new != ScrollState.PINNED:
            self._follow_generation += 1
        self._update_scroll_badge()
        if old != ScrollState.PINNED and new == ScrollState.PINNED:
            from hermes_cli.tui.tool_blocks import ToolTail
            from hermes_cli.tui.tool_panel import ToolPanel
            for tail in self.query(ToolTail):
                tail.dismiss()
            for panel in self.query(ToolPanel):
                if getattr(panel, "_should_auto_collapse", False):
                    panel._apply_complete_auto_collapse()

    def compose(self):
        from .startup_banner import StartupBannerWidget
        from .renderers import LiveLineWidget
        from .thinking import ThinkingWidget
        # OUT-1: badge in compose so mount-order contract is stable and testable.
        # W-11 requires badge before LiveLineWidget/ThinkingWidget suffix.
        yield StartupBannerWidget(id="startup-banner")
        yield OutputPanelScrollBadge(id="output-scroll-badge")
        yield LiveLineWidget(id="live-line")
        yield ThinkingWidget(id="thinking")

    @property
    def live_line(self):
        from .renderers import LiveLineWidget
        return self.query_one(LiveLineWidget)

    @property
    def current_message(self):
        """Return the most recent MessagePanel, or None."""
        from .message_panel import MessagePanel
        panels = self.query(MessagePanel)
        return panels.last() if panels else None

    def _live_anchor(self) -> "Widget | None":
        """Return the first-present live-output member, or None if neither composed.

        Order: LiveLineWidget then ThinkingWidget. Returning the *first present*
        member means new mounts land before both, preserving the suffix invariant
        [LiveLineWidget, ThinkingWidget].
        """
        from .renderers import LiveLineWidget
        from .thinking import ThinkingWidget
        for cls in (LiveLineWidget, ThinkingWidget):
            try:
                return self.query_one(cls)
            except NoMatches:  # il-ex-1-exempt: swallow
                continue
        return None

    def mount_turn_warning_banner(self, banner: "TurnWarningBanner") -> bool:
        """Mount a turn-scoped warning banner as a child of the current MessagePanel.

        STR-10: mounting as MessagePanel child ensures the banner is automatically
        removed when MessagePanel is evicted on the next turn, preventing stacking.

        Returns True if mounted, False if skipped (no MessagePanel present yet or
        if the MessagePanel is evicted between query and mount).
        Caller is responsible for ensuring this is called from the event loop.
        """
        mp = self.current_message
        if mp is None:
            _log.debug("mount_turn_warning_banner: no current MessagePanel, skipping")
            return False
        try:
            mp.mount(banner)
            history = getattr(self.app, "_svc_transcript", None)
            if history is not None and history.enabled is True and history.ready:
                history.defer(history.capture_surface, "warning", banner._render_msg(), {"scope": "turn"})
        except Exception:
            _log.warning("mount_turn_warning_banner: mount failed (MessagePanel evicted?)", exc_info=True)
            return False
        return True

    def new_message(self, user_text: str = "", show_header: bool = True):
        """Create and mount a new MessagePanel for a new turn.

        The panel gets the ``--entering`` CSS class before mounting so the
        opacity: 0 rule in hermes.tcss applies on first paint.  The class
        is removed after the first render cycle so the CSS transition
        animates opacity back to 1 (fade-in effect).
        """
        from hermes_cli.tui.perf import measure
        from .message_panel import MessagePanel, UserMessagePanel
        # TBV-7: snapshot incomplete StreamingToolBlock IDs before starting new turn
        self._collect_abandoned_blocks()
        # H-ST4-3: clear pre-engine buffer before new message to prevent cross-turn leaks (FM-1)
        try:
            live = self.query_one("#live-line")
            live._pre_engine_lines.clear()
            live._pre_engine_warned = False
        except NoMatches:  # il-ex-1-exempt: live-line absent in test harnesses
            pass
        transcript = getattr(self.app, "_svc_transcript", None)
        if transcript is not None and transcript.enabled is True:
            panel = transcript.construct_shell("message", MessagePanel, user_text="", show_header=show_header)
        else:
            panel = MessagePanel(user_text=user_text, show_header=show_header)
        panel.add_class("--entering")
        # Bug-2 fix: mount AFTER the most recent UserMessagePanel so the user
        # echo always precedes the assistant response regardless of call_from_thread
        # scheduling order between echo_user_message and watch_agent_running(True).
        with measure("output_panel.mount_message", budget_ms=16.0):
            try:
                last_ump = self.query(UserMessagePanel).last()
                _log.debug(
                    "new_message: mounting MP after UMP (id=%s children_count=%d)",
                    getattr(last_ump, "id", None),
                    len(self.children),
                )
                self.mount(panel, after=last_ump)
            except NoMatches:  # il-ex-1-exempt: swallow
                # No UMP yet — fall back to before LiveLineWidget/ThinkingWidget.
                anchor = self._live_anchor()
                _log.debug(
                    "new_message: no UMP found, mounting MP before anchor=%s children_count=%d",
                    type(anchor).__name__ if anchor else "None",
                    len(self.children),
                )
                if anchor is not None:
                    self.mount(panel, before=anchor)
                elif self.children:
                    self.mount(panel, before=self.children[-1])
                else:
                    self.mount(panel)
        transcript = getattr(self.app, "_svc_transcript", None)
        if transcript is not None and transcript.enabled is True:
            transcript.defer(transcript.track_message, panel)
        # Remove --entering after the first render so the CSS opacity transition
        # plays: opacity 0 → 1 (fade-in).
        self.call_after_refresh(lambda: panel.remove_class("--entering"))
        return panel

    # Max turns to keep in OutputPanel.
    _MAX_TURNS: int = 20
    _EVICTION_THRESHOLD: int = 25

    def evict_old_turns(self) -> None:
        """Remove MessagePanel+UserMessagePanel pairs beyond ``_EVICTION_THRESHOLD``."""
        if self.history_window is not None:
            self.history_window.schedule()
            return
        from .message_panel import MessagePanel, UserMessagePanel
        turn_children: list[Widget] = []
        for child in self.children:
            if isinstance(child, (MessagePanel, UserMessagePanel)):
                turn_children.append(child)
        max_keep = self._MAX_TURNS * 2
        if len(turn_children) <= max_keep:
            return
        to_remove = turn_children[: len(turn_children) - max_keep]
        transcript = getattr(self.app, "_svc_transcript", None)
        for child in to_remove:
            if transcript is not None and transcript.enabled is True and not transcript.unloadable(child):
                continue
            engine = getattr(child, "_response_engine", None)
            if engine is not None:
                try:
                    engine.teardown()
                except Exception:
                    _log.debug("evict_old_turns: engine teardown failed for %r", child, exc_info=True)
            try:
                child.remove()
            except Exception:
                _log.debug("evict_old_turns: remove failed for %r", child, exc_info=True)

    def flush_live(self) -> None:
        """Commit any in-progress buffered line to current message's RichLog."""
        from .thinking import ThinkingWidget
        from .renderers import CopyableRichLog
        from .utils import _strip_ansi
        # Deactivate shimmer — covers the empty-response case where no chunk ever arrives
        try:
            tw = self.query_one(ThinkingWidget)
            tw.deactivate()
            # STR-6: D-4: cancel any pending reserve-clear timer, then register a new one
            # so rapid interrupt→new-turn sequences don't leave phantom rows.
            if self._reserve_clear_timer is not None:
                try:
                    self._reserve_clear_timer.stop()  # type: ignore[union-attr]
                except Exception:  # il-ex-1-exempt: timer already expired; safe to ignore, intentional_fire_and_forget
                    pass
                self._reserve_clear_timer = None
            # STR-6: reserve-clear timer is lifecycle-tracked so it stops on unmount
            _rc_handle = self.set_timer(0.20, lambda: _clear_thinking_reserve(tw))  # il-timer-exempt: wrapped in _register_timer on next line; _clear_thinking_reserve is exception-safe
            self._reserve_clear_timer = self._register_timer(_rc_handle)
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        live = self.live_line
        live.flush()  # drain _char_queue before reading _buf (no-op when typewriter disabled)

        # Change 1: route partial final buffer through engine (or direct write)
        if live._buf:
            msg = self.current_message
            if msg is None:
                msg = self.new_message()
            msg.show_response_rule()
            rl = msg.current_prose_log()
            engine = getattr(msg, "_response_engine", None)
            if engine is not None:
                engine.process_line(live._buf)
                engine._partial = ""  # prevent engine.flush() below from re-processing same partial
            else:
                # H-ST4-1: transient engine routes partial through chokepoint (I-1)
                from hermes_cli.tui.response_flow import ResponseFlowEngine
                transient_engine = ResponseFlowEngine(panel=msg)
                transient_engine.process_line(live._buf)
                transient_engine.flush()
            if rl._deferred_renders:
                self.call_after_refresh(msg.refresh, layout=True)
            live._buf = ""

        # Change 2: close any open code block (re-acquire msg independently)
        msg2 = self.current_message
        if msg2 is not None:
            engine2 = getattr(msg2, "_response_engine", None)
            if engine2 is not None:
                engine2.flush()  # closes open StreamingCodeBlock if mid-fence; flushes StreamingBlockBuffer

    def _iter_visible_blocks(self):
        """Yield mounted ToolPanel widgets that are currently visible (display != none)."""
        from hermes_cli.tui.tool_panel import ToolPanel
        for child in self.walk_children(ToolPanel, with_self=False):
            if getattr(child.styles, "display", "block") != "none":
                yield child

    def _compute_viewport_pressure(self) -> "tuple[float, int]":
        """Return (pressure, viewport_rows) per concept §Per-tier behavior contract.

        pressure = sum(visible_block.height) / max(1, screen.size.height)
        """
        try:
            viewport_rows = max(1, self.app.screen.size.height)
        except AttributeError:  # il-ex-1-exempt: swallow
            # screen is None before the app mounts (common in unit tests); 999
            # acts as "infinite viewport" so no pressure-induced tier change fires.
            _log.debug("_compute_viewport_pressure: screen not yet mounted, using sentinel")
            viewport_rows = 999
        rows_consumed = 0
        for block in self._iter_visible_blocks():
            rows_consumed += block.size.height if block.size else 0
        return rows_consumed / viewport_rows, viewport_rows

    def _resolve_pass(self, pressure: float, viewport_rows: int) -> None:
        """Resolve tier for every visible block given the supplied pressure snapshot.

        Constructs LayoutInputs per block (adding pressure, viewport_rows,
        is_offscreen), calls self._resolver.resolve(inputs), and applies the
        returned DensityTier to each ToolCallBlock widget.
        """
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs
        from hermes_cli.tui.services.tools import ToolCallState

        scroll_top = getattr(self, "scroll_y", 0)
        viewport_bottom = scroll_top + viewport_rows

        for block in self._iter_visible_blocks():
            resolver = getattr(block, "_resolver", None)
            if resolver is None:
                continue
            _vs = getattr(block, "_view_state", None) or (
                getattr(block, "_lookup_view_state", lambda: None)()
            )
            if _vs is None:
                continue
            phase = _vs.state
            _vs_kind = getattr(_vs, "kind", None)
            kind = _vs_kind.kind if _vs_kind is not None else None
            block_y = getattr(getattr(block, "region", None), "y", 0)
            block_h = block.size.height if block.size else 0
            is_offscreen = (block_y + block_h) < scroll_top or block_y > viewport_bottom
            _size = getattr(block, "size", None)
            width = _size.width if _size is not None else 0
            try:
                from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS
                threshold = _CATEGORY_DEFAULTS[block._category].default_collapsed_lines
            except Exception:  # il-ex-1-exempt: category unavailable pre-mount; use safe default
                threshold = 20
            inputs = LayoutInputs(
                phase=phase,
                is_error=bool(getattr(_vs, "is_error_for_ui", False)),
                has_focus=block.has_focus,
                user_scrolled_up=bool(getattr(self, "_user_scrolled_up", False)),
                user_override=bool(getattr(block, "_user_collapse_override", False)),
                user_override_tier=getattr(block, "_user_override_tier", None),
                body_line_count=block._body_line_count() if hasattr(block, "_body_line_count") else 0,
                threshold=threshold,
                kind=kind,
                parent_clamp=getattr(block, "_parent_clamp_tier", None),
                width=width,
                user_collapsed=bool(getattr(block, "_user_collapse_override", False)),
                has_footer_content=bool(
                    getattr(block, "_result_summary_v4", None) is not None
                ),
                is_streaming=(phase in (ToolCallState.STARTED, ToolCallState.STREAMING)),
                pressure=pressure,
                viewport_rows=viewport_rows,
                is_offscreen=is_offscreen,
            )
            resolver.resolve(inputs)

        # TB-MED-2: resolve group tier via same pressure axis
        from hermes_cli.tui.tool_group import ToolGroup as _TG
        for group in self.query(_TG):
            if not group.display:
                continue
            grp_y = getattr(getattr(group, "region", None), "y", 0)
            grp_h = group.size.height if group.size else 0
            grp_offscreen = (grp_y + grp_h) < scroll_top or grp_y > viewport_bottom
            group._resolve_group_tier(
                pressure=pressure,
                viewport_rows=viewport_rows,
                is_offscreen=grp_offscreen,
            )

    def _resolve_layout(self) -> None:
        """Two-pass fixed-point per concept lines 375–381.

        Pass 1: compute pressure, resolve each block, observe any band crossings.
        Pass 2: recompute pressure with pass-1 tiers; re-resolve only if any
        block crossed a band boundary in pass 1. Bounded at 2 passes — concept
        rule, not a heuristic.
        """
        # il-arc-3-exempt: pre-existing cross-subpkg import of tool_panel private names; scheduled for cleanup
        from hermes_cli.tui.tool_panel.layout_resolver import _pressure_band
        pressure, viewport_rows = self._compute_viewport_pressure()
        bands_pre = _pressure_band(pressure)
        self._resolve_pass(pressure, viewport_rows)
        pressure2, viewport_rows2 = self._compute_viewport_pressure()
        if _pressure_band(pressure2) == bands_pre:
            return
        self._resolve_pass(pressure2, viewport_rows2)

    def on_resize(self, event: "events.Resize") -> None:
        """Anchor scroll position on resize; Textual cascades resize to children automatically."""
        new_w = getattr(getattr(event, "size", None), "width", 0)
        new_h = getattr(getattr(event, "size", None), "height", 0)
        last_w, last_h = self._last_resize_geom
        if new_w != last_w or new_h != last_h:
            self._resolve_layout()
            self._last_resize_geom = (new_w, new_h)
            self._check_underfill()  # VFD-D1
        # Set startup banner width on first resize (size.width is 0 at on_mount in Textual 8.x).
        if not OUTPUT_PANEL_WIDTH_READY.is_set():
            try:
                w = self.size.width
            except Exception:
                _log.warning("OutputPanel.on_resize: size.width unavailable", exc_info=True)
                w = 0
            if w > 0:
                self.app._startup_output_panel_width = max(1, w - 1)
                OUTPUT_PANEL_WIDTH_READY.set()
        if self.history_window is not None:
            self.history_window.capture_anchor()
            self.history_window.schedule()
            return
        # R08/R09: scroll anchoring — preserve position after layout recalc.
        # During startup (before any messages), skip scroll_end: it would race
        # with the async banner-set and show the wrong position before the final
        # static frame is painted. scroll_end is called explicitly after the
        # banner is fully painted (TTE or static path).
        if not getattr(self, "_user_scrolled_up", False):
            from hermes_cli.tui.widgets.message_panel import MessagePanel
            if list(self.query(MessagePanel)):
                self.scroll_end_if_pinned(animate=False)
        else:
            vh = getattr(getattr(self, "virtual_size", None), "height", 0)
            sy = getattr(self, "scroll_y", 0)
            frac = (sy / vh) if vh > 0 else 0.0
            def _restore_frac(panel: "OutputPanel" = self, f: float = frac) -> None:
                new_vh = getattr(getattr(panel, "virtual_size", None), "height", 0)
                panel.scroll_y = int(f * new_vh)
            self.call_after_refresh(_restore_frac)


    def _check_underfill(self) -> None:
        """VFD-D1: emit a structured WARNING when the viewport is underfilled.

        Underfill = visible message widgets occupy <50% of the viewport height
        while there is at least one MessagePanel in the DOM and the scroll state
        is not PINNED (ANCHORED or JUMPED means content should fill the visible
        area or scroll naturally).

        The gate fires at most once per (width, height) resize key to prevent
        log spam during rapid window drags.
        """
        from hermes_cli.tui.widgets.message_panel import MessagePanel

        if self.scroll_state == ScrollState.PINNED:
            return

        panels = list(self.query(MessagePanel))
        if not panels:
            return  # No turns yet; nothing to diagnose.

        total_widget_height = sum(
            getattr(getattr(w, "region", None), "height", 0) for w in panels
        )
        viewport_h = max(getattr(self.size, "height", 0), 1)
        fill_ratio = total_widget_height / viewport_h

        if fill_ratio >= 0.5:
            return

        geom_key = self._last_resize_geom
        if geom_key == self._underfill_logged_for_geom:
            return  # Already logged for this geometry; suppress duplicate.

        _log.warning(
            "viewport underfill: fill_ratio=%.2f viewport_h=%d total_widget_h=%d "
            "message_panels=%d scroll_state=%s last_resize_geom=%r",
            fill_ratio, viewport_h, total_widget_height, len(panels),
            self.scroll_state, self._last_resize_geom,
        )
        for w in panels[-10:]:
            _log.warning(
                "  underfill widget: %s h=%d",
                type(w).__name__,
                getattr(getattr(w, "region", None), "height", 0),
            )
        self._underfill_logged_for_geom = geom_key


def _clear_thinking_reserve(tw) -> None:
    """D-4 helper: safely call clear_reserve() on a ThinkingWidget."""
    try:
        tw.clear_reserve()
    except Exception:
        # best-effort UI update; widget may have been unmounted between
        # the turn-completion signal and this call
        _log.debug("clear_thinking_reserve: tw.clear_reserve() failed", exc_info=True)


# ---------------------------------------------------------------------------
# OutputPanelScrollBadge — W-11 anchored/jumped badge
# ---------------------------------------------------------------------------


class OutputPanelScrollBadge(Static):
    """W-11: shows pending-event count or jump hint when output is not pinned."""

    def render(self) -> str:
        try:
            panel = self.app.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: swallow
            return ""
        if panel.scroll_state == ScrollState.ANCHORED and panel._anchored_pending_count > 0:
            return f"↓ {panel._anchored_pending_count} new"
        if panel.scroll_state == ScrollState.JUMPED:
            return "↑ jump · End to latest"
        return ""
