"""ToolTail and StreamingToolBlock widgets."""
from __future__ import annotations

import logging
import os
import time
from collections import deque
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from textual.timer import Timer

import re

logger = logging.getLogger(__name__)

# MC-2: canonical live-tail chip text (concept §Microcopy contract + line 185).
_MORE_ROWS_CHIP = "↓ {n} more-rows"

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.message import Message
from textual.widgets import Button, Static

from hermes_cli.tui.body_renderers import RendererKind, RENDERER_KIND_CYCLE
from hermes_cli.tui.widgets import CopyableRichLog, HintBar, KindOverrideChanged
from hermes_cli.tui.ansi import strip_ansi as _strip_ansi
from hermes_cli.tui.stall_level import (  # noqa: F401
    StallLevel, STALL_SOFT_THRESHOLD_S, MOTION_FREEZE_THRESHOLD_S, _stall_level_for,
    MotionState, compute_motion_state,
)


from ._shared import (
    _VISIBLE_CAP,
    _OB_WARN_THRESHOLD,
    _LINE_BYTE_CAP,
    _PAGE_SIZE,
    _SPINNER_FRAMES,
    _linkify_text,
    _first_link,
    _build_args_row_text,
    _secondary_args_text,
    _format_duration_v4,
    _MEDIA_LINE_RE,
    _extract_image_path,
    ImageMounted,
    OmissionBar,
    ToolHeaderStats,
    format_truncation,
)
from ._block import ToolBlock, COLLAPSE_THRESHOLD
from ._exhaustive import assert_exhaustive
from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin

_FLUSH_MAX_RETRIES = 32

# TB-H1: module-level map from RendererKind (widget-local enum) to ResultKind
# (service-layer enum) for set_user_kind_override.  PLAIN→TEXT (plain fallback).
# Populated lazily on first use to avoid circular imports at module load time.
_RENDERER_KIND_TO_RESULT_KIND: "dict" = {}


def _ensure_renderer_kind_map() -> None:
    """Populate _RENDERER_KIND_TO_RESULT_KIND on first call."""
    global _RENDERER_KIND_TO_RESULT_KIND
    if not _RENDERER_KIND_TO_RESULT_KIND:
        from hermes_cli.tui.body_renderers import RendererKind as _RK
        from hermes_cli.tui.tool_payload import ResultKind as _ResK
        _RENDERER_KIND_TO_RESULT_KIND = {
            _RK.DIFF:  _ResK.DIFF,
            _RK.CODE:  _ResK.CODE,
            _RK.PLAIN: _ResK.TEXT,
            _RK.JSON:  _ResK.JSON,   # TB3-13: expanded mapping
            _RK.TABLE: _ResK.TABLE,  # TB3-13
            _RK.LOG:   _ResK.LOG,    # TB3-13
        }


def _coerce_to_renderer_kind(value: "Any") -> "RendererKind | None":
    """TB4-5: coerce view.user_kind_override to RendererKind, or None.

    user_kind_override is typed RendererKind | None on the axis bus but test
    stubs may inject ClassificationResult values. Tolerate both.
    """
    if value is None:
        return None
    if isinstance(value, RendererKind):
        return value
    rk_value = getattr(getattr(value, "kind", None), "value", None)
    if rk_value is not None:
        for rk in RendererKind:
            if rk.value == rk_value:
                return rk
    return None


# SK-1: pre-first-chunk skeleton row constants
# B3: delay configurable via env var; 0 disables skeleton entirely.
try:
    _SKELETON_DELAY_S: float = max(
        0.0,
        float(os.environ.get("HERMES_TOOL_SKELETON_DELAY_MS", "100")) / 1000.0,
    )
except ValueError:
    logger.warning(
        "HERMES_TOOL_SKELETON_DELAY_MS is not a valid number; using 100ms default",
        exc_info=True,
    )
    _SKELETON_DELAY_S = 0.1
# M-9: use named constant from constants.py (DSR-3 glyph table)
from hermes_cli.tui.constants import GLYPH_SKELETON as _SKELETON_GLYPH
# concept.md §perception-budgets: motion channel, streaming cadence row
_SKELETON_PULSE_S = 0.4


# ---------------------------------------------------------------------------
# ToolTail — scroll-lock badge shown when auto-scroll is disengaged
# ---------------------------------------------------------------------------

from hermes_cli.tui.animation import FrameRefreshMixin, frame_interval

class ToolTail(Static):
    """Single-line badge: '↓ N more-rows' — right-aligned, dim.

    Hidden (``display: none``) when auto-scroll is active or the tool has
    completed.  Clicking it re-engages auto-scroll.
    """

    DEFAULT_CSS = """
    ToolTail {
        height: 1;
        display: none;
        text-align: right;
        color: $text-muted;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._new_line_count = 0

    def update_count(self, n: int) -> None:
        self._new_line_count = n
        if n > 0:
            self.update(_MORE_ROWS_CHIP.format(n=n))
            self.display = True
            self.add_class("--visible")
        else:
            self.display = False
            self.remove_class("--visible")

    def dismiss(self) -> None:
        self._new_line_count = 0
        self.display = False
        self.remove_class("--visible")


# ---------------------------------------------------------------------------
# StreamingToolBlock — live output during tool execution
# ---------------------------------------------------------------------------


class StreamingToolBlock(FrameRefreshMixin, ManagedTimerMixin, ToolBlock):
    """ToolBlock with IDLE → STREAMING → COMPLETED lifecycle.  # il-glyph-exempt: pre-DSR literal

    LL-4: `t` cycles renderer kind; `Shift+T` reverts to auto.
    LL-5: adoption flash on GENERATED→STARTED transition.
    """

    BINDINGS = [
        Binding("t", "cycle_kind", "Cycle renderer kind"),
        Binding("T", "kind_revert", "Revert to auto kind"),
    ]

    # ------------------------------------------------------------------
    # docstring continued (not a second docstring — just a comment block)
    # Lines arrive via ``append_line()`` (called from the event loop via
    # ``call_from_thread``).  A 60 fps flush timer drains the pending-line
    # buffer into the RichLog.  Back-pressure is handled by:
    #
    # * **Render throttle** — the flush timer batches all lines that arrived
    #   between ticks into a single render pass.
    # * **Visible cap** — at most ``_VISIBLE_CAP`` (200) lines are written to
    #   the RichLog.  Additional lines are tracked only in plain-text storage.
    # * **Byte cap** — lines longer than ``_LINE_BYTE_CAP`` (2000 chars) are
    #   truncated before rendering and before plain-text storage.

    DEFAULT_CSS = "StreamingToolBlock { height: auto; }"

    class StallLevelChanged(Message):
        """Posted on every _stall_level transition (DA-C: NONE↔SOFT↔LIKELY↔DEAD).

        Carries prev_level and new_level so consumers do not need to compare
        against a cached value.
        """

        def __init__(self, prev_level: "StallLevel", new_level: "StallLevel") -> None:
            super().__init__()
            self.prev_level = prev_level
            self.new_level = new_level

    def __init__(self, label: str, tool_name: str | None = None, tool_input: "dict | None" = None,
                 is_first_in_turn: bool = False, tool_call_id: str | None = None,
                 **kwargs: Any) -> None:
        super().__init__(label=label, lines=[], plain_lines=[], tool_name=tool_name, **kwargs)
        self._stream_label = label
        self._tool_input = tool_input
        self._is_first_in_turn: bool = is_first_in_turn
        self._tool_call_id: str | None = tool_call_id
        self._pending: list[tuple[Text, str]] = []
        self._flush_retry: int = 0
        self._broken: bool = False
        self._all_plain: list[str] = []
        self._all_rich: list[Text] = []
        self._visible_start: int = 0
        self._visible_count: int = 0
        self._total_received: int = 0
        self._omission_bar_top: OmissionBar | None = None
        self._omission_bar_bottom: OmissionBar | None = None
        self._omission_bar_top_mounted: bool = False
        self._omission_bar_bottom_mounted: bool = False
        self._completed: bool = False
        self._abandoned: bool = False  # STALL-GC-H1: set by ToolGroup._sweep_abandoned_children
        self._is_unmounted: bool = False  # PERF-4: guard timer resurrection after unmount
        self._render_timer: "Timer | None" = None  # PERF-4: pre-init; on_mount overwrites with live handle
        self._tail = ToolTail()
        self._bytes_received: int = 0
        self._last_line_time: float = 0.0
        self._flush_slow: bool = False
        self._microcopy_widget: "Static | None" = None
        self._rate_samples: deque[tuple[float, int]] = deque(maxlen=60)
        self._last_http_status: str | None = None
        self._follow_tail: bool = False
        self._follow_tail_dirty: bool = False
        self._cached_body_log: "CopyableRichLog | None" = None
        self._shimmer_phase: float = 0.0
        self._microcopy_shown: bool = False
        self._secondary_args_snapshot: str = ""
        self._history_capped: bool = False
        self._truncated_line_count: int = 0
        self._should_strip_cwd: bool = False
        self._detected_cwd: str | None = None
        # PG-3: streaming error line count; reset to 0 in complete()
        self._line_err_count: int = 0
        # L-ST-3: batch StreamingLineAppended to reduce message volume at high line rates.
        # Counter accumulates lines/errors; flushed at 0.1s intervals.
        self._line_msg_pending: int = 0
        self._line_msg_err_pending: int = 0
        self._line_msg_timer: "Timer | None" = None
        # LL-5: adoption flash — True on GENERATED entry, False on terminal states.
        self._was_generated: bool = False
        self._remove_adopted_timer: "Timer | None" = None
        # FS-3: settled state — arms 600ms after terminal phase; suppresses incidental flashes
        self._settled: bool = False
        self._settled_timer: "Timer | None" = None
        # SK-1: skeleton row — single-use; never re-armed once dismissed.
        # Init in __init__ so _dismiss_skeleton()/complete() are safe on a
        # block whose on_mount never ran (unit tests).
        self._skeleton_widget: "Static | None" = None
        self._skeleton_timer: "Timer | None" = None
        self._skeleton_pulse_timer: "Timer | None" = None
        self._skeleton_dim: bool = True
        # STALL-ESC-1: tiered stall state
        self._stall_level: StallLevel = StallLevel.NONE
        self._stall_frozen: bool = False
        # APV-C-2: approval-pending flag; suppresses stall escalation while overlay is open.
        self._awaiting_approval: bool = False
        # AUD8-SKL H-SKL-2: set by _swap_renderer to guard late-arriving chunks
        # after Phase-C renderer has been mounted.
        self._renderer_swapped: bool = False
        # M-TB-12: True only when this block set _pulse_paused for stall purposes.
        self._block_owns_stall_pause: bool = False
        # H-TB-1: tracks last state seen by set_block_state for terminal-transition detection.
        self._last_set_state: "Any | None" = None
        self._body._omission_parent_block = self

    def compose(self) -> ComposeResult:
        if not self._header_lifted:
            yield self._header
        yield self._body
        yield self._tail

    def on_mount(self) -> None:
        self._is_unmounted = False  # TB3-1: clear unmount sentinel so density-cycle remounts re-arm timers.
        self._header._has_affordances = False
        self._stream_started_at = time.monotonic()
        self._last_line_time = self._stream_started_at
        self._header._duration = "0.0s"
        self._header._duration_seconds = 0.0
        self._render_timer = self._register_timer(frame_interval(self, 1 / 60, self._flush_pending, kind='projection', visible=lambda: bool(self._pending)))
        self._duration_timer = self._register_timer(frame_interval(self, 1 / 20, self._tick_duration, kind='status'))
        # L-ST-3: batch StreamingLineAppended posts at 0.1s intervals.
        self._line_msg_timer = self._register_timer(frame_interval(self, 0.1, self._flush_line_messages, kind='projection', visible=lambda: self._line_msg_pending > 0))
        try:
            config = getattr(getattr(self.app, "cli", None), "config", {})
            display_cfg = config.get("display", {}) if isinstance(config, dict) else {}
            self._visible_cap: int = int(display_cfg.get("tool_visible_cap", _VISIBLE_CAP))
            self._line_byte_cap: int = int(display_cfg.get("tool_line_byte_cap", _LINE_BYTE_CAP))
        except Exception:  # il-ex-1-exempt: config unavailable on test mount; safe default used
            logger.warning("Invalid streaming tool caps; using defaults", exc_info=True)
            self._visible_cap = _VISIBLE_CAP
            self._line_byte_cap = _LINE_BYTE_CAP
        try:
            self._microcopy_widget = self._body.query_one(".--microcopy", Static)
        except Exception:  # il-ex-1-exempt: microcopy widget not yet mounted; None is documented contract
            logger.debug("tool_blocks._streaming:277: swallowed", exc_info=True)
            self._microcopy_widget = None
        try:
            self._cached_body_log = self._body.query_one(CopyableRichLog)
        except Exception:  # il-ex-1-exempt: body log widget not yet mounted; cached ref simply absent; intentional_fire_and_forget
            pass
        if self._omission_bar_top is not None:
            self._omission_bar_top.display = False
        if self._omission_bar_bottom is not None:
            self._omission_bar_bottom.display = False
        # Compose pre-mounts bars and sets _omission_bar_bottom_mounted = True.
        self._header._pulse_start()
        self._header._streaming_phase = True
        try:
            from hermes_cli.tui.tool_category import spec_for as _spec_for
            _spec = _spec_for(self._tool_name or "")
            _sec = _secondary_args_text(_spec.category, self._tool_input)
            if _sec:
                self._body.update_secondary_args(_sec)
                self._secondary_args_snapshot = _sec
        except Exception:  # il-ex-1-exempt: spec_for/secondary_args_text optional; header still renders; intentional_fire_and_forget
            pass
        if self._is_first_in_turn:
            try:
                from hermes_cli.tui.tool_panel._core import ToolPanel  # STR2-5: walk-up import
                panel = self.parent
                while panel is not None and not isinstance(panel, ToolPanel):
                    panel = panel.parent
                if panel is not None:
                    panel.add_class("first-in-turn")
            except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
                pass
        # SK-1: arm pre-first-chunk skeleton timer. Registered with
        # ManagedTimerMixin so unmount/_stop_all_managed cancel it.
        # B3: skip timer entirely when delay is 0 (env var HERMES_TOOL_SKELETON_DELAY_MS=0).
        if _SKELETON_DELAY_S > 0.0:
            self._skeleton_timer = self._register_timer(
                self.set_timer(_SKELETON_DELAY_S, self._maybe_mount_skeleton)
            )

    # ------------------------------------------------------------------
    # Streaming API
    # ------------------------------------------------------------------

    _HTTP_STATUS_LINE_RE = re.compile(r'^HTTP/\S+\s+(\d+\s+.+)$')

    _MAX_HISTORY_LINES: int = 10_000
    _EVICT_CHUNK: int = 500

    def append_line(self, raw: str) -> None:
        # AUD8-SKL H-SKL-2: drop late-arriving chunks after renderer swap to prevent bleed.
        if self._renderer_swapped:
            return
        if self._broken:
            logger.debug("dropping line on broken block (call_id=%s)", self._tool_call_id)
            return
        if self._completed:
            return
        # STR5-8: if a late chunk arrives after DEAD freeze, clear the freeze and
        # restart the render timer so the final flush reaches the display.
        if self._stall_frozen:
            self._stall_frozen = False
            if not self._is_unmounted:
                self._render_timer = self._replace_timer(
                    self._render_timer,
                    frame_interval(self, 1 / 60, self._flush_pending, kind='projection', visible=lambda: bool(self._pending)),
                )
        # SK-1 / FH-2: skeleton dismissal is handled in _flush_pending after the first
        # successful write, so content and dismissal land in the same compositor tick.
        line_byte_cap = getattr(self, "_line_byte_cap", _LINE_BYTE_CAP)
        if len(raw) > line_byte_cap:
            over = len(raw) - line_byte_cap
            raw = raw[:line_byte_cap] + f"… (+{over} chars)"
            self._truncated_line_count += 1
        if self._should_strip_cwd:
            from hermes_cli.tui.cwd_strip import strip_cwd
            cleaned, cwd = strip_cwd(raw)
            if cwd is not None:
                self._detected_cwd = cwd
            if not cleaned.strip():
                return
            raw = cleaned
        plain = _strip_ansi(raw)
        self._total_received += 1
        self._bytes_received += len(raw)
        now = time.monotonic()
        self._last_line_time = now
        rich = _linkify_text(plain, Text.from_ansi(raw))
        self._pending.append((rich, plain))
        self._all_plain.append(plain)
        self._all_rich.append(rich)
        if len(self._all_plain) >= self._MAX_HISTORY_LINES:
            del self._all_plain[:self._EVICT_CHUNK]
            del self._all_rich[:self._EVICT_CHUNK]
            self._visible_start = max(0, self._visible_start - self._EVICT_CHUNK)
            self._history_capped = True
        total = len(self._all_plain)
        if self._follow_tail and total > getattr(self, "_visible_cap", _VISIBLE_CAP):
            self._follow_tail_dirty = True
        self._rate_samples.append((now, len(raw)))
        m = self._HTTP_STATUS_LINE_RE.match(plain.strip())
        if m:
            self._last_http_status = m.group(1).strip()
        if self._flush_slow:
            self._flush_slow = False
            if not self._is_unmounted:  # PERF-4: don't resurrect timer after unmount
                self._render_timer = self._replace_timer(  # TB3-19: deregister old entry
                    self._render_timer,
                    frame_interval(self, 1 / 60, self._flush_pending, kind='projection', visible=lambda: bool(self._pending)),
                )
            elif self._render_timer is not None:
                self._render_timer.stop()
                self._render_timer = None
        # PG-3: notify ToolGroup ancestor for live error-count tracking.
        # L-ST-3: check error regex here (block side) so batched message carries count.
        # Accumulate in counters; _flush_line_messages timer posts in 0.1s batches.
        from hermes_cli.tui.tool_group import _STREAMING_ERR_RE as _ERR_RE  # noqa: PLC0415  # lazy: avoid top-level circular import
        if _ERR_RE.search(plain):  # TB3-20: search not match
            self._line_msg_err_pending += 1
        self._line_msg_pending += 1
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.visibility_changed()

    def _flush_line_messages(self) -> None:
        """L-ST-3: post a single batched StreamingLineAppended if any lines are pending.

        Called by the 0.1s timer; reduces message volume for high-rate tools
        (shell, file) that previously posted one message per line.
        """
        if self._line_msg_pending <= 0:
            return
        from hermes_cli.tui.tool_group import ToolGroup as _TG  # noqa: PLC0415
        self.post_message(_TG.StreamingLineAppended(
            count=self._line_msg_pending,
            err_count=self._line_msg_err_pending,
        ))
        self._line_msg_pending = 0
        self._line_msg_err_pending = 0

    # ------------------------------------------------------------------
    # SK-1: pre-first-chunk skeleton row
    # ------------------------------------------------------------------

    def _maybe_mount_skeleton(self) -> None:
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        if self._stall_level == StallLevel.DEAD:
            # Unreachable in production (skeleton fires at 100ms, DEAD only at 90s+).
            # Guard exists for tests that set HERMES_TOOL_SKELETON_DELAY_MS > 90000.
            return
        self._skeleton_timer = None
        if (
            self._total_received > 0
            or self._completed
            or self._is_unmounted
            or not self.is_attached
        ):
            return
        icon = self._best_kind_icon()
        text = Text()
        text.append(f"{icon} ", style="dim")
        text.append(_SKELETON_GLYPH, style="dim")
        self._skeleton_widget = Static(
            text, classes="tool-skeleton tool-skeleton--dim"
        )
        # Anchor above ToolTail so the skeleton sits between body and tail.
        self.mount(self._skeleton_widget, before=self._tail)
        _motion = getattr(getattr(self, "app", None), "motion", None)
        _allow_pulse = (_motion.should_animate(_Ch.PULSE, _Ti.EXPRESSIVE)
                        if _motion is not None else True)
        if _allow_pulse:
            if _motion is not None:
                # L-TB-6: channel key is feedback.HINT_KEY_TOOL_SKELETON ("tool-skeleton")
                _motion.register(_Ch.PULSE)
            self._skeleton_pulse_timer = self._register_timer(
                frame_interval(self, _SKELETON_PULSE_S, self._toggle_skeleton_pulse)
            )

    def _best_kind_icon(self) -> str:
        header_icon = getattr(self._header, "_tool_icon", "") or ""
        if header_icon:
            return header_icon
        return "▸"  # il-glyph-exempt: pre-DSR literal

    def has_partial_visible_lines(self) -> bool:
        return self._visible_count < len(self._all_plain)

    def _toggle_skeleton_pulse(self) -> None:
        if self._skeleton_widget is None or not self._skeleton_widget.is_mounted:
            return
        self._skeleton_dim = not self._skeleton_dim
        if self._skeleton_dim:
            self._skeleton_widget.add_class("tool-skeleton--dim")
        else:
            self._skeleton_widget.remove_class("tool-skeleton--dim")

    def _dismiss_skeleton(self) -> None:
        _motion = getattr(getattr(self, "app", None), "motion", None)
        if _motion is not None:
            from hermes_cli.tui.services.motion import Channel as _Ch
            _motion.unregister(_Ch.PULSE)
        # getattr defaults — tests construct partially-initialized blocks via __new__
        # TB5-8: always call _deregister_timer regardless of None check — one-shot timers
        # that already fired leave a stale registry entry if we gate on non-None.
        # _deregister_timer is idempotent (returns early only if timer is None, so we read
        # and pass the attr value; if it fired and the slot was already cleared, this is a no-op).
        self._deregister_timer(getattr(self, "_skeleton_timer", None))
        self._skeleton_timer = None
        self._deregister_timer(getattr(self, "_skeleton_pulse_timer", None))
        self._skeleton_pulse_timer = None
        widget = getattr(self, "_skeleton_widget", None)
        if widget is not None:
            if widget.is_mounted:
                widget.remove()
            self._skeleton_widget = None

    def inject_diff(self, diff_lines: list[str], header_stats: "ToolHeaderStats | None") -> None:
        for raw in diff_lines:
            self.append_line(raw)
        if header_stats is not None:
            self._header._stats = header_stats
        self._header.add_class("--diff-header")

    def on_unmount(self) -> None:
        _motion = getattr(getattr(self, "app", None), "motion", None)
        if _motion is not None:
            from hermes_cli.tui.services.motion import Channel as _Ch
            _motion.unregister(_Ch.PULSE)
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.cancel_projection(("microcopy", id(self)))
        self._is_unmounted = True  # PERF-4: block timer resurrection at both reassign sites
        if self._remove_adopted_timer is not None:
            self._remove_adopted_timer.stop()
            self._remove_adopted_timer = None
        # FS-3: stop settled timer; not via ManagedTimerMixin (must survive complete())
        if self._settled_timer is not None:
            self._settled_timer.stop()
            self._settled_timer = None
        # LL-4: clear kind chip directly — post_message unavailable after message loop closes
        try:
            self.app.query_one(HintBar).clear_kind_override()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass
        except Exception:
            logger.debug("clear_kind_override on unmount failed", exc_info=True)
        super().on_unmount()  # ManagedTimerMixin.on_unmount → _stop_all_managed

    def complete(self, duration: str = "", is_error: bool = False, is_replaced: bool = False) -> None:
        """Complete streaming, finalise header, clear microcopy.

        duration: caller-provided display string; non-empty value takes
        precedence over monotonic elapsed. Pass empty string to auto-compute
        from _stream_started_at.
        """
        # TB5-13: is_replaced=True means this block is being discarded by mount_static.
        # Run cleanup (timers, state) but skip flash and media path.
        if self._completed:
            logger.debug("complete() called twice on tool_call_id=%s; ignoring",
                       getattr(self, "_tool_call_id", "?"))
            return
        self._completed = True
        self._follow_tail = False
        self._line_err_count = 0  # PG-3: reset; on_tool_panel_completed reconciles group counter
        # TB5-5: _stop_all_managed MUST precede _dismiss_skeleton — _stop_all_managed marks
        # entries stopped=True so on_unmount skips them (no double-stop), while
        # _dismiss_skeleton may post messages that re-enter managed-timer iteration.
        # _stop_all_managed must precede any code that posts messages or schedules timers.
        self._stop_all_managed()
        # SK-1: drop skeleton row after stopping timers.
        self._dismiss_skeleton()
        # TB4-6: null timer refs so any post-complete _replace_timer is a no-op, not a resurrection.
        self._render_timer = None
        self._duration_timer = None
        assert self._render_timer is None  # L-TB-2: null-timer guard must hold after complete()
        self._header._pulse_stop()
        self._header._streaming_phase = False
        self._header.set_error(is_error)
        self._flush_pending()
        self._tail.dismiss()
        self._header._is_complete = True
        started = getattr(self, "_stream_started_at", None)
        if started is not None:
            elapsed_ms = (time.monotonic() - started) * 1000.0
            self._header._elapsed_ms = elapsed_ms
            if duration:
                # M-ST-10: caller-provided duration takes precedence over monotonic elapsed.
                self._header._duration = duration
                self._header._duration_seconds = elapsed_ms / 1000  # keep seconds accurate
            else:
                self._header._duration = _format_duration_v4(elapsed_ms)
                self._header._duration_seconds = elapsed_ms / 1000
        else:
            self._header._duration = duration
            self._header._duration_seconds = 0.0  # no start time recorded
        self._header._line_count = self._total_received
        self._header._truncated_line_count = self._truncated_line_count  # B5: sync for header tail badge
        if self._total_received > COLLAPSE_THRESHOLD:
            self._header._has_affordances = True
        self._header.refresh()
        self._clear_microcopy_on_complete()
        if self._secondary_args_snapshot:
            self._body.update_secondary_args(self._secondary_args_snapshot)
        if not is_error and self._total_received == 0:
            self._header.add_class("result-empty")
            self.add_class("--compact-success")
        if getattr(self, '_detected_cwd', None):
            from rich.text import Text as _RichText
            try:
                from hermes_cli.tui.widgets import CopyableRichLog as _CRL
                log = self._body.query_one(_CRL)
                log.write(_RichText(f"  cwd: {self._detected_cwd}", style="dim"))
            except Exception:  # il-ex-1-exempt: block may be completed before mount; cwd label is decorative; intentional_fire_and_forget
                pass
        # TB5-13: skip flash and media path when block is being discarded by mount_static.
        if not is_replaced:
            if is_error:
                self._header.flash_error()
            else:
                self._header.flash_success()
            self._try_mount_media()
            try:
                from hermes_cli.tui.tool_category import spec_for as _spec_for
                _spec = _spec_for(self._tool_name or "")
                _args_text = _build_args_row_text(_spec, self._tool_input)
                if _args_text:
                    self._body.set_args_row(_args_text)
            except Exception:  # il-ex-1-exempt: spec_for unavailable; args row is optional decoration; intentional_fire_and_forget
                pass

    def _mark_abandoned(self) -> None:
        """Reclassify this block as abandoned after group-terminal grace expires.

        Called by ToolGroup._sweep_abandoned_children (STALL-GC-H2). Idempotent.
        """
        if self._abandoned:
            return
        self._abandoned = True
        # Stop the pulse timer completely (mirrors complete() at line 430).
        self._header._pulse_stop()
        self._header.set_stall_level(None)
        # Microcopy: muted "no result" with optional category suffix.
        # NB: direct _body.set_microcopy writes inside _mark_abandoned and
        # _update_microcopy are INTENTIONAL. Both methods are internal to this
        # class and run in contexts where routing through emit_tool_microcopy
        # would silently drop the write (_abandoned is already True here, so the
        # chokepoint guard fires). ILMSG-2 codifies the full allowlist.
        try:
            from hermes_cli.tui.tool_category import spec_for
            spec = spec_for(self._tool_name or "")
            cat = spec.category.value  # e.g. "search", "web", "unknown"
            if cat and cat != "unknown":
                self._body.set_microcopy(f"no result · {cat}")
            else:
                self._body.set_microcopy("no result")
        except Exception:  # il-ex-1-exempt: spec_for optional; "no result" is a safe fallback
            logger.debug("tool_blocks._streaming:587: swallowed", exc_info=True)
            self._body.set_microcopy("no result")
        self._microcopy_shown = True

    def set_microcopy(self, text: str) -> None:
        """Public single-point write for tool-scoped footer microcopy."""
        self._body.set_microcopy(text)

    def _clear_microcopy_on_complete(self) -> None:
        self._body.clear_microcopy()

    def _try_mount_media(self) -> bool:
        mounted = False

        # Scan in reverse for last image match — avoids joining all_plain into one string
        image_path: "str | None" = None
        for line in reversed(self._all_plain):
            m = _MEDIA_LINE_RE.search(line)
            if m:
                image_path = _extract_image_path(m.group(0))
                if image_path:
                    break
        if image_path is not None:
            try:
                from hermes_cli.tui.widgets import InlineImage
                self._body.mount(InlineImage(image=image_path, max_rows=24))
                self.post_message(ImageMounted(image_path))
                mounted = True
            except Exception:
                logger.debug("InlineImage mount failed for path=%s", image_path, exc_info=True)

        try:
            from hermes_cli.tui.media_player import (
                _AUDIO_EXT_RE, _VIDEO_EXT_RE, _YOUTUBE_RE, _inline_media_config,
            )
            from hermes_cli.tui.widgets import InlineMediaWidget
            cfg = _inline_media_config()
            if cfg.enabled:
                seen: set[str] = set()
                for line in self._all_plain:
                    for url in _AUDIO_EXT_RE.findall(line):
                        if url not in seen:
                            seen.add(url)
                            self.mount(InlineMediaWidget(url=url, kind="audio"))
                            mounted = True
                    for url in _VIDEO_EXT_RE.findall(line):
                        if url not in seen:
                            seen.add(url)
                            self.mount(InlineMediaWidget(url=url, kind="video"))
                            mounted = True
                    for url in _YOUTUBE_RE.findall(line):
                        if url not in seen:
                            seen.add(url)
                            self.mount(InlineMediaWidget(url=url, kind="youtube"))
                            mounted = True
        except Exception:
            logger.debug("media_player mount failed", exc_info=True)

        return mounted

    # ------------------------------------------------------------------
    # Internal timers
    # ------------------------------------------------------------------

    def _tick_duration(self) -> None:
        if self._completed:
            return
        if not self.is_mounted:  # TB4-10: don't write to detached widgets
            return
        started = getattr(self, "_stream_started_at", None)
        if started is None:
            return
        elapsed_ms = (time.monotonic() - started) * 1000.0
        self._header._elapsed_ms = elapsed_ms
        self._header._duration = _format_duration_v4(elapsed_ms)
        self._header._duration_seconds = elapsed_ms / 1000
        from ..animation import frame_refresh
        frame_refresh(self._header)
        clock = getattr(self.app, '_anim_clock', None)
        if clock is None:
            self._update_microcopy()
        else:
            def update():
                self._update_microcopy()
                return False
            clock.wake_projection(('microcopy', id(self)), update)

    def _bytes_per_second(self) -> float | None:
        now = time.monotonic()
        cutoff = now - 2.0
        recent = [(t, b) for t, b in self._rate_samples if t >= cutoff]
        if len(recent) < 2:
            return None
        return sum(b for _, b in recent) / 2.0

    def _update_microcopy(self) -> None:
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        # MCL-1.C AUDIT: already correctly routed via _completed guard; no migration needed.
        if self._completed:
            return
        # STR2-12: also gate on _abandoned (mirrors _completed guard; abandoned blocks
        # should not receive microcopy updates after _mark_abandoned runs).
        if self._abandoned:
            return
        started = getattr(self, "_stream_started_at", None)
        if started is None:
            return
        elapsed_s = time.monotonic() - started
        if elapsed_s < 0.5:
            return
        try:
            from hermes_cli.tui.tool_category import spec_for
            from hermes_cli.tui.streaming_microcopy import StreamingState, microcopy_line
        except Exception:  # il-ex-1-exempt: optional import; microcopy silently suppressed
            logger.debug("tool_blocks._streaming:692: swallowed", exc_info=True)
            return
        spec = spec_for(self._tool_name or "")
        state = StreamingState(
            lines_received=self._total_received,
            bytes_received=self._bytes_received,
            elapsed_s=elapsed_s,
            last_status=self._last_http_status,
            rate_bps=self._bytes_per_second(),
        )
        _motion = getattr(getattr(self, "app", None), "motion", None)
        reduced_motion = (not _motion.should_animate(_Ch.SHIMMER, _Ti.EXPRESSIVE)
                          if _motion is not None
                          else getattr(getattr(self, "app", None), "_reduced_motion", False))
        try:
            from hermes_cli.tui.tool_category import ToolCategory as _TC
            if spec.category == _TC.AGENT:
                self._shimmer_phase = (self._shimmer_phase + 0.05) % 2.0
        except Exception:  # il-ex-1-exempt: ToolCategory import optional; shimmer phase best-effort; intentional_fire_and_forget
            pass
        # 1. Compute stall level (STALL-ESC-1)
        elapsed_since_line = (
            (time.monotonic() - self._last_line_time)
            if (not self._completed and not self._abandoned and self._last_line_time > 0.0)
            else 0.0
        )
        # APV-C-2: suppress stall escalation while awaiting user approval input.
        if self._awaiting_approval:
            stall_level = StallLevel.NONE
        else:
            stall_level = _stall_level_for(elapsed_since_line)

        # 2. Store on instance so _maybe_mount_skeleton can read it.
        prev_level = self._stall_level
        self._stall_level = stall_level
        if prev_level != stall_level:
            # DA-C: fire on every level change, not just NONE→SOFT edge.
            self.post_message(self.StallLevelChanged(prev_level=prev_level, new_level=stall_level))

        # 2b. One-shot freeze at DEAD: write microcopy once then return early.
        if stall_level == StallLevel.DEAD:
            if self._stall_frozen:
                return
            self._stall_frozen = True

        # 3. Dismiss skeleton if DEAD and mounted.
        if stall_level == StallLevel.DEAD and self._skeleton_widget is not None:
            self._dismiss_skeleton()

        # TB-M5: §455 motion-freeze at 1.5s (earlier than SOFT microcopy at 5s)
        motion_state = compute_motion_state(elapsed_since_line)

        # 4. CL-4 / TB-M5: freeze pulse on MotionState.FROZEN (≥1.5s); resume on new chunk.
        # TBV-2: route stall level to ToolHeader.set_stall_level() so tier glyph updates.
        if motion_state == MotionState.FROZEN and not self._header._pulse_paused:
            self._header._pulse_paused = True
            self._block_owns_stall_pause = True
            self._header.set_stall_level(self._stall_level)
        elif motion_state == MotionState.ACTIVE and self._block_owns_stall_pause:
            # M-TB-12: only clear stall level when we were the ones who set it.
            self._header._pulse_paused = False
            self._block_owns_stall_pause = False
            self._header.set_stall_level(None)

        # 5. Stop render timer at DEAD.
        if stall_level == StallLevel.DEAD and self._render_timer is not None:
            self._render_timer.stop()
            self._render_timer = None

        # SCT-1: route stall warning through SkinColors so theme overrides apply.
        try:
            from hermes_cli.tui.body_renderers import SkinColors
            colors = SkinColors.from_app(self.app) if self.app is not None else None
        except Exception:
            logger.debug("streaming microcopy: SkinColors.from_app failed", exc_info=True)
            colors = None
        # STR5-5: pass terminal width so _trim_segments_for_width uses actual size, not 120 default
        _app_size = getattr(getattr(self, "app", None), "size", None)
        _terminal_width = _app_size.width if _app_size is not None else 120
        text = microcopy_line(
            spec, state,
            reduced_motion=reduced_motion,
            shimmer_phase=self._shimmer_phase,
            stall_level=stall_level,
            colors=colors,
            width=_terminal_width,
        )
        if text:
            # il-arc-3-exempt: pre-existing cross-subpkg import of services private names; scheduled for cleanup
            from hermes_cli.tui.services.tool_microcopy import should_emit_microcopy, _guardrail_active_for
            if should_emit_microcopy(
                text,
                guardrail_banner_active=_guardrail_active_for(self.app, self._tool_call_id),
            ):
                self._body.set_microcopy(text)
                self._microcopy_shown = True

    def _flush_pending(self) -> None:
        # AUD8-SKL H-SKL-2: drop pending buffer after renderer swap to prevent bleed.
        if self._renderer_swapped:
            return
        if not self._flush_slow and not self._completed:
            now = time.monotonic()
            if now - self._last_line_time > 2.0:
                self._flush_slow = True
                if not self._is_unmounted:  # PERF-4: don't resurrect timer after unmount
                    self._render_timer = self._replace_timer(  # TB3-19: deregister old entry
                        self._render_timer,
                        frame_interval(self, 1 / 10, self._flush_pending, kind='projection', visible=lambda: bool(self._pending)),
                    )
                elif self._render_timer is not None:
                    self._render_timer.stop()
                    self._render_timer = None

        if not self._pending:
            return
        batch = self._pending
        self._pending = []

        log = self._cached_body_log
        if log is None:
            try:
                log = self._body.query_one(CopyableRichLog)
                self._cached_body_log = log
                self._flush_retry = 0
            except NoMatches:
                self._flush_retry += 1
                if self._flush_retry >= _FLUSH_MAX_RETRIES:
                    logger.exception(
                        "body log never appeared after %d retries; marking block broken",
                        self._flush_retry,
                    )
                    self._broken = True
                    self._pending.clear()
                    return
                # Body log not yet mounted — re-prepend batch and retry next tick.
                # Bounded by _FLUSH_MAX_RETRIES; loud log on exhaustion above.
                logger.debug(
                    "body log not mounted; retry %d/%d", self._flush_retry, _FLUSH_MAX_RETRIES
                )
                # Textual timer fires on the event loop (single-thread) — re-prepend is safe;
                # no concurrent reader can observe the partial state.
                self._pending = batch + self._pending
                return

        lines_written = 0
        visible_cap = getattr(self, "_visible_cap", _VISIBLE_CAP)
        for rich, plain in batch:
            if self._visible_count < visible_cap:
                log.write_with_source(rich, plain, link=_first_link(plain))
                self._visible_count += 1
                lines_written += 1

        # FH-2: dismiss skeleton after first successful write — content and dismissal
        # land in the same flush tick so the compositor paints them together.
        if lines_written and (self._skeleton_widget is not None or self._skeleton_timer is not None):
            self._dismiss_skeleton()

        if self._omission_bar_bottom_mounted or self._omission_bar_top_mounted:
            self._refresh_omission_bars()

        if lines_written:
            try:
                scrolled_up = getattr(self.app.query_one("#output-panel"), "_user_scrolled_up", False)
            except Exception:  # il-ex-1-exempt: panel may not be mounted; scrolled_up defaults to False
                logger.debug("tool_blocks._streaming:843: swallowed", exc_info=True)
                scrolled_up = False
            if scrolled_up:
                new_total = self._tail._new_line_count + lines_written
                try:
                    self._tail.update_count(new_total)
                except Exception:  # il-ex-1-exempt: tail widget may not be mounted; chip update best-effort; intentional_fire_and_forget
                    pass

        if self._follow_tail_dirty:
            self._follow_tail_dirty = False
            total = len(self._all_plain)
            visible_cap = getattr(self, "_visible_cap", _VISIBLE_CAP)
            if total > visible_cap:
                self.rerender_window(total - visible_cap, total)

    # ------------------------------------------------------------------
    # OmissionBar callbacks
    # ------------------------------------------------------------------

    def rerender_window(self, start: int, end: int) -> None:
        if self._broken:
            return
        log = self._cached_body_log
        if log is None:
            try:
                log = self._body.query_one(CopyableRichLog)
                self._cached_body_log = log
            except NoMatches:  # il-ex-1-exempt: swallow
                return
        log.clear()
        for rich_line, plain in zip(self._all_rich[start:end], self._all_plain[start:end]):
            log.write_with_source(rich_line, plain, link=_first_link(plain))
        self._visible_start = start
        self._visible_count = end - start
        self._refresh_omission_bars()

    def reveal_lines(self, start: int, end: int) -> None:
        if self._broken:
            return
        try:
            log = self._body.query_one(CopyableRichLog)
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        for rich_line, plain in zip(self._all_rich[start:end], self._all_plain[start:end]):
            log.write_with_source(rich_line, plain, link=_first_link(plain))
        self._visible_count += end - start
        self._refresh_omission_bars()

    def collapse_to(self, new_end: int) -> None:
        if self._broken:
            return
        try:
            log = self._body.query_one(CopyableRichLog)
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        log.clear()
        for rich_line, plain in zip(self._all_rich[:new_end], self._all_plain[:new_end]):
            log.write_with_source(rich_line, plain, link=_first_link(plain))
        self._visible_start = 0
        self._visible_count = new_end
        self._refresh_omission_bars()

    def _refresh_omission_bars(self) -> None:
        total = len(self._all_plain)
        visible_start = self._visible_start
        visible_end = visible_start + self._visible_count
        visible_cap = getattr(self, "_visible_cap", _VISIBLE_CAP)

        cap_msg: str | None = None
        if self._history_capped:
            # VOC-2: history cap — show format_truncation for the truncated portion if any
            if self._truncated_line_count > 0:
                cap_msg = "history capped — " + format_truncation(10_000, 10_000 + self._truncated_line_count)
            else:
                cap_msg = "history capped at 10k lines"
        elif total > visible_cap:
            cap_msg = format_truncation(visible_cap, total)
            if self._truncated_line_count > 0:
                cap_msg += f" · {self._truncated_line_count} line-truncated"
        elif self._truncated_line_count > 0:
            try:
                from hermes_cli.tui.streaming_microcopy import _human_size
                line_cap_str = _human_size(getattr(self, "_line_byte_cap", _LINE_BYTE_CAP))
            except Exception:  # il-ex-1-exempt: noqa: bare-except
                logger.debug("tool_blocks._streaming:927: swallowed", exc_info=True)
                line_cap_str = f"{getattr(self, '_line_byte_cap', _LINE_BYTE_CAP)}b"
            cap_msg = format_truncation(total - self._truncated_line_count, total) + f" ({line_cap_str}/line cap)"

        # FH-8: transient cap warnings drop after the 600 ms settled quiesce window.
        if self._settled:
            cap_msg = None

        if self._omission_bar_top_mounted and self._omission_bar_top is not None:
            show_top = visible_start > 0
            if self._omission_bar_top.display != show_top:
                self._omission_bar_top.display = show_top
            self._omission_bar_top.set_counts(
                visible_start=visible_start,
                visible_end=visible_end,
                total=total,
                above=visible_start,
                cap_msg=cap_msg,
                visible_cap=visible_cap,  # H1
            )

        if self._omission_bar_bottom_mounted and self._omission_bar_bottom is not None:
            show_bottom = (visible_end < total) or bool(cap_msg)
            if self._omission_bar_bottom.display != show_bottom:
                self._omission_bar_bottom.display = show_bottom
            self._omission_bar_bottom.set_counts(
                visible_start=visible_start,
                visible_end=visible_end,
                total=total,
                below=total - visible_end,
                cap_msg=cap_msg,
                visible_cap=visible_cap,  # H1
            )

    # ------------------------------------------------------------------
    # LL-5: adoption state — GENERATED → STARTED flash + CSS class
    # ------------------------------------------------------------------

    def set_awaiting_approval(self, value: bool) -> None:
        """APV-C-2: Set approval-pending flag. Suppresses stall escalation when True."""
        self._awaiting_approval = value

    def set_denied(self) -> None:
        """APV-DM-1: Clear approval-pending flag on denial (denied state handled by renderer)."""
        self._awaiting_approval = False

    def _clear_stall_chrome(self) -> None:
        """H-TB-1: Clear stall indicator and body microcopy on first terminal transition."""
        self._stall_level = StallLevel.NONE
        try:
            self._header.set_stall_level(StallLevel.NONE)
        except Exception:
            logger.debug("_clear_stall_chrome: header.set_stall_level failed", exc_info=True)
        try:
            if self._body is not None:
                self._body.clear_microcopy()
        except Exception:
            logger.debug("_clear_stall_chrome: clear_microcopy failed", exc_info=True)
        renderer = getattr(self._body, "_renderer", None)
        if renderer is not None and hasattr(renderer, "clear_streaming_caption"):
            try:
                renderer.clear_streaming_caption()
            except Exception:
                logger.debug("_clear_stall_chrome: clear_streaming_caption failed", exc_info=True)

    def set_block_state(self, new_state: "Any") -> None:
        """Notify the block of a state transition for lifecycle legibility.

        Called by external service/code when the tool-call state changes.
        Handles LL-5 adoption flash and _was_generated tracking.
        """
        from hermes_cli.tui.services.tools import ToolCallState

        # H-TB-1: clear stall chrome on first non-terminal → terminal transition.
        _terminal = frozenset({
            ToolCallState.DONE, ToolCallState.ERROR,
            ToolCallState.CANCELLED, ToolCallState.REMOVED,
        })
        if new_state in _terminal and (
            self._last_set_state is None or self._last_set_state not in _terminal
        ):
            self._clear_stall_chrome()
        self._last_set_state = new_state

        if new_state == ToolCallState.GENERATED:
            self._was_generated = True
            self._clear_settled()  # FS-3: retry path resets settled

        elif new_state == ToolCallState.STARTED:
            self._clear_settled()  # FS-3: retry path resets settled
            if self._was_generated:
                if self.is_attached:
                    try:
                        from hermes_cli.tui.services import feedback as _fb
                        self.app.feedback.flash(
                            "hint-bar", "started",
                            duration=1.2,
                            priority=_fb.LOW,
                            key=_fb.HINT_KEY_DENSITY_CHANGE,
                        )
                    except Exception:
                        logger.debug("adoption flash failed", exc_info=True)
                try:
                    self.add_class("adopted")
                except Exception:
                    logger.warning("failed to add adopted class", exc_info=True)
                self._remove_adopted_timer = self.set_timer(0.6, self._remove_adopted)  # il-timer-exempt: stored in handle; _remove_adopted has is_mounted guard

        elif new_state == ToolCallState.REMOVED:
            # DA-C + TDB-E E-4: REMOVED is terminal AND the block is about to be archived;
            # skip the settled timer entirely. _was_generated cleared so adoption flash does not fire.
            self._was_generated = False
            return

        elif new_state in (ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED):
            self._was_generated = False
            self._arm_settled_timer()  # FS-3: begin 600ms quiescence countdown

        elif new_state == ToolCallState.STREAMING:
            # Active streaming; no state change needed here.
            pass

        elif new_state == ToolCallState.COMPLETING:
            # COMPLETING is a transitional phase; no settled timer yet.
            pass

        else:
            assert_exhaustive(new_state)  # type: ignore[arg-type]

    def _remove_adopted(self) -> None:
        if not self.is_mounted:  # guard: timer may fire in unmount window
            self._remove_adopted_timer = None
            return
        try:
            self.remove_class("adopted")
        except Exception:
            logger.warning("failed to remove adopted class", exc_info=True)
        self._remove_adopted_timer = None

    # ------------------------------------------------------------------
    # FS-3: settled state helpers
    # ------------------------------------------------------------------

    def _arm_settled_timer(self) -> None:
        """Start 600ms quiescence timer; replaces any in-flight timer.

        Clears _settled first — a retry/re-arm on an already-settled block must reset
        the flag so flashes fire again during the new quiescence window.
        Do NOT register via ManagedTimerMixin — complete() calls _stop_all_managed()
        which would cancel the settled timer before it fires.
        """
        if not self.is_mounted:
            return  # TDB-E E-4: do not arm timer on detached widget
        self._settled = False
        self._cancel_settled_timer()
        self._settled_timer = self.set_timer(0.6, self._on_settled_timer)  # il-timer-exempt: intentionally NOT registered — complete() calls _stop_all_managed which would cancel prematurely

    def _cancel_settled_timer(self) -> None:
        if self._settled_timer is not None:
            self._settled_timer.stop()
            self._settled_timer = None

    def _on_settled_timer(self) -> None:
        if not self.is_mounted:
            return  # TDB-E E-4: widget may have been removed during 600ms delay
        self._settled = True
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.visibility_changed()
        self._settled_timer = None
        # FH-8: re-evaluate omission bars now that _settled flipped so any
        # in-flight cap warning is suppressed at the 600 ms boundary.
        if getattr(self, "_omission_bar_top_mounted", False) or getattr(self, "_omission_bar_bottom_mounted", False):
            self._refresh_omission_bars()

    def _clear_settled(self) -> None:
        """Reset settled on non-terminal transition (retry path)."""
        self._settled = False
        self._cancel_settled_timer()
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.visibility_changed()

    def is_settled(self) -> bool:
        """SettledAware protocol implementation (FB-M3).  # il-glyph-exempt: pre-DSR literal

        Structural conformance only — do not add SettledAware to the base list
        (would force a circular import: tool_blocks → services/feedback).
        """
        return bool(self._settled)

    @property
    def is_stalled_zero_byte(self) -> bool:
        return (
            not self._completed
            and not self._abandoned
            and not self._is_unmounted  # PERF-4: mirror guard used in _update_microcopy
            and self._bytes_received == 0
            and self._last_line_time > 0.0  # set in on_mount (:210); 0.0 before mount
            and time.monotonic() - self._last_line_time > MOTION_FREEZE_THRESHOLD_S  # H-3: 1.5s per concept §455
        )

    # ------------------------------------------------------------------
    # LL-4: renderer kind override cycling via `t` / `Shift+T`
    # ------------------------------------------------------------------

    def _do_cycle_kind(self) -> None:
        """Cycle through RendererKind values: DIFF → CODE → PLAIN → JSON → TABLE → LOG → DIFF.  # il-glyph-exempt: pre-DSR literal

        TB3-13 expanded the cycle from 3 to 6 kinds. Press `t` repeatedly to
        advance; `Shift+T` reverts to the auto-classified kind. The HintBar
        shows the current override; no extra microcopy is needed because the
        six-step cycle is documented in the binding table.
        """
        # TB5-6: guard against deferred calls arriving after mount_static replaced this block.
        if getattr(self, "_replaced", False):
            return
        # TB-H1: wire cycle to view-state so KO-2 override path fires.
        panel = getattr(self, "parent", None)
        panel = getattr(panel, "parent", None) if panel is not None else None
        view = getattr(panel, "_view_state", None) if panel is not None else None

        # TB4-5: read current override from view (single source of truth).
        # TB5-1: use canonical RENDERER_KIND_CYCLE (not list(RendererKind)).
        kinds = list(RENDERER_KIND_CYCLE)
        current_kind = view.user_kind_override if view is not None else None
        current_rk = _coerce_to_renderer_kind(current_kind)
        if current_rk is None:
            next_kind = kinds[0]
        else:
            idx = kinds.index(current_rk) if current_rk in kinds else -1
            next_kind = kinds[(idx + 1) % len(kinds)]

        if view is None:
            # No view state (e.g. unit test without parent); update chip only.
            if getattr(self, "is_attached", False):
                self.post_message(KindOverrideChanged(
                    override=next_kind,
                    cycle_callback=self._do_cycle_kind,
                ))
            return

        # Write through to view state via service helper.
        _ensure_renderer_kind_map()
        result_kind = _RENDERER_KIND_TO_RESULT_KIND.get(next_kind)
        from hermes_cli.tui.services.tools import set_user_kind_override
        set_user_kind_override(view, result_kind)

        # Guard: do not swap mid-stream. The override is already persisted to view-state;
        # the COMPLETING-phase swap will pick it up.
        from hermes_cli.tui.services.tools import ToolCallState
        if view is not None and view.state in (ToolCallState.STARTED, ToolCallState.STREAMING):
            if getattr(self, "is_attached", False):
                self.post_message(KindOverrideChanged(
                    override=next_kind,
                    cycle_callback=self._do_cycle_kind,
                ))
            return

        # Trigger renderer swap so body re-renders immediately.
        if panel is not None and hasattr(panel, "_maybe_swap_renderer"):
            # Build a ToolPayload from current block content (same pattern as
            # _auto_renderer_kind) so pick_renderer receives a real payload.
            # view.kind is ClassificationResult | None; _maybe_swap_renderer
            # handles None by routing to FallbackRenderer.
            try:
                from hermes_cli.tui.tool_payload import ToolPayload as _TP
                # il-arc-3-exempt: pre-existing cross-subpkg import of body_renderers private names; scheduled for cleanup
                from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS as _EMPTY
                _output_raw = self.copy_content()
                _tp_payload = _TP(
                    tool_name=self._tool_name,
                    category=panel._category,                  # TB3-2: read from panel, not self
                    args=panel._tool_args or {},               # TB3-2: read from panel, not self
                    input_display=None,
                    output_raw=_output_raw,
                    line_count=panel._body_line_count(),       # TB3-2: read from panel, not self
                )
                _cls_result = view.kind if view.kind is not None else _EMPTY
                panel._maybe_swap_renderer(_cls_result, _tp_payload)
            except Exception:
                logger.exception("_do_cycle_kind: _maybe_swap_renderer failed")

        if getattr(self, "is_attached", False):
            self.post_message(KindOverrideChanged(
                override=next_kind,
                cycle_callback=self._do_cycle_kind,
            ))

    def _auto_renderer_kind(self) -> RendererKind:
        """Return the renderer kind the classifier would choose without an override."""
        try:
            from hermes_cli.tui.body_renderers import pick_renderer
            from hermes_cli.tui.tool_payload import ToolPayload
            from hermes_cli.tui.services.tools import ToolCallState
            from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

            # Parent-walk to panel — mirrors existing pattern at _streaming.py:246.
            panel = getattr(self, "parent", None)
            panel = getattr(panel, "parent", None) if panel is not None else None
            view = getattr(panel, "_view_state", None) if panel is not None else None
            if view is None or view.kind is None:
                return RendererKind.PLAIN

            # Build ad-hoc ToolPayload — copy of _actions.py:1175-1182 construction.
            # NOTE: do NOT use view.payload — that is the raw stderr fallback str
            # (services/tools.py:120), not a ToolPayload.
            # TB3-2: read category/args/line_count from panel, not self (block lacks them).
            output_raw = self.copy_content()
            payload = ToolPayload(
                tool_name=self._tool_name,
                category=panel._category,
                args=panel._tool_args or {},
                input_display=None,
                output_raw=output_raw,
                line_count=panel._body_line_count(),
            )

            renderer_cls = pick_renderer(
                view.kind, payload,
                phase=view.state, density=view.density,
                user_kind_override=None,
            )
            # renderer_cls.kind is ResultKind (body_renderers/base.py:19), not RendererKind.
            # DA-C: Convert by .value match. RendererKind has DIFF/CODE/PLAIN/JSON/TABLE/LOG
            # (TB3-13 expansion), so TABLE/JSON/LOG now map correctly; only TEXT/SEARCH/EMPTY
            # (no RendererKind peer) fold to PLAIN via the fallback return.
            result_value = renderer_cls.kind.value
            for rk in RendererKind:
                if rk.value == result_value:
                    return rk
        except Exception:
            logger.debug("_auto_renderer_kind failed", exc_info=True)
        return RendererKind.PLAIN

    def action_cycle_kind(self) -> None:
        """TB3-3: Textual-resolved alias for the `t` binding (see BINDINGS).

        Handles STREAMING phase; post-streaming phases bubble to _ToolPanelKindMixin.
        """
        self._do_cycle_kind()

    def action_kind_revert(self) -> None:
        """TB3-3: Textual-resolved alias for the `T` binding.

        Clears the widget-local kind override and updates view state.
        """
        self._do_kind_revert()

    def _do_kind_revert(self) -> None:
        """Clear the kind override and notify via view state.

        TB4-3: post-stream paths trigger a renderer swap so the body
        re-renders. Mid-stream paths (STARTED/STREAMING) leave the swap to
        the COMPLETING-phase classifier, mirroring _do_cycle_kind.
        TB4-5: self._kind_override removed; view is single source of truth.
        """
        # TB5-6: guard against deferred calls arriving after mount_static replaced this block.
        if getattr(self, "_replaced", False):
            return
        panel = getattr(self, "parent", None)
        panel = getattr(panel, "parent", None) if panel is not None else None
        view = getattr(panel, "_view_state", None) if panel is not None else None
        if view is not None:
            from hermes_cli.tui.services.tools import set_user_kind_override
            set_user_kind_override(view, None)

        # Post-stream: trigger renderer swap so body re-renders immediately.
        from hermes_cli.tui.services.tools import ToolCallState
        if (
            view is not None
            and view.state not in (ToolCallState.STARTED, ToolCallState.STREAMING)
            and panel is not None
            and hasattr(panel, "_maybe_swap_renderer")
        ):
            try:
                from hermes_cli.tui.tool_payload import ToolPayload as _TP
                # il-arc-3-exempt: pre-existing cross-subpkg import; scheduled for cleanup
                from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS as _EMPTY
                _tp = _TP(
                    tool_name=self._tool_name,
                    category=panel._category,
                    args=panel._tool_args or {},
                    input_display=None,
                    output_raw=self.copy_content(),
                    line_count=panel._body_line_count(),
                )
                # TB5-12: always re-render even when view.kind is None (= default).
                # Use _EMPTY so pick_renderer routes to the default renderer class.
                _cls = view.kind if view.kind is not None else _EMPTY
                panel._maybe_swap_renderer(_cls, _tp)
            except Exception:
                logger.exception("_do_kind_revert: _maybe_swap_renderer failed")

        if getattr(self, "is_attached", False):
            self.post_message(KindOverrideChanged(
                override=None,
                cycle_callback=self._do_cycle_kind,
            ))

    # ------------------------------------------------------------------
    # Override copy_content / refresh_skin
    # ------------------------------------------------------------------

    def copy_content(self) -> str:
        """Return the plain-text content of the body.

        TB4-9: when history eviction has fired (_history_capped=True), the
        returned string is the TAIL of the stream, not the full output. Callers
        that need full content should check _history_capped.
        """
        rendered = getattr(self, "_rendered_plain_text", "")
        if rendered:
            return rendered
        body = "\n".join(self._all_plain)
        if getattr(self, "_history_capped", False):
            body = f"… (history capped at {self._MAX_HISTORY_LINES} lines)\n{body}"
        return body

    def replace_body_widget(self, widget, *, plain_text: str = "") -> None:
        # Regression guard: stop live timers before body replacement.
        # complete() already handles this in the normal completion flow.
        if not self._completed:
            # L4: use mixin — marks entries stopped=True so on_unmount skips them
            self._stop_all_managed()
        super().replace_body_widget(widget, plain_text=plain_text)

    def refresh_skin(self) -> None:
        """Refresh header cosmetics only — skip body re-render."""
        self._header._refresh_gutter_color()
        self._header._refresh_tool_icon()
        self._header.refresh()
        for bar in (self._omission_bar_top, self._omission_bar_bottom):
            if bar is not None and bar.is_mounted:
                try:
                    btn = bar.query_one(".--ob-cap", Button)
                    btn.label = OmissionBar._reset_label()
                except NoMatches:
                    logger.debug("omission bar reset button not found during skin refresh", exc_info=True)
                except AttributeError as exc:
                    logger.warning("omission bar API drift in refresh_skin: %s", exc, exc_info=True)

