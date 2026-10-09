"""HermesApp — Textual App subclass for the Hermes TUI.  # il-glyph-exempt: pre-DSR literal

Replaces the prompt_toolkit Application with a reactive, CSS-themed Textual
app. Thread → App communication uses two mechanisms:

A. ``call_from_thread(fn, *args)`` for scalar reactive mutations.
B. Bounded ``asyncio.Queue`` for high-throughput streaming output.

Module-level ``_hermes_app`` reference is set in ``cli.py:run()`` and cleared
in its ``finally`` block — replaces all ``hasattr(self, "_app")`` guards.
"""

from __future__ import annotations

import asyncio
import collections
import dataclasses
import enum
import logging
import math
import platform
import queue
import re
import threading
import weakref

from hermes_cli.tui.app_constants import KNOWN_SLASH_COMMANDS as _KNOWN_SLASH_COMMANDS
from hermes_cli.tui.env import is_truthy_env
from hermes_cli.tui.agent_phase import Phase as _Phase
from hermes_cli.tui._timer_handle import TimerHandle as _TimerHandle
# VOC-1: level constants for _flash_hint (values match feedback.py WARN=20, ERROR=30)
_FLASH_WARN: int = 20
_FLASH_ERROR: int = 30

# File-touching tool names — used by watch_spinner_label to extract active file
_FILE_TOOLS: frozenset[str] = frozenset({
    "read_file", "write_file", "edit_file", "create_file",
    "view", "str_replace_editor", "patch",
})

_SHELL_TOOLS: frozenset[str] = frozenset({
    "bash", "run_command", "execute_command", "shell", "run_bash",
})

_TWD_TOKEN_THRESHOLD: int = 80
_TWD_STALL_COUNT_THRESHOLD: int = 2

# TLW-1: guardrail banner text helpers
def _guardrail_title(w: "Any") -> str:
    if w.action in {"warn"}:
        return "Tool loop warning"
    return "Tool loop blocked"


def _guardrail_body(w: "Any") -> str:
    code = w.code
    name = w.tool_name
    count = w.count
    if code == "idempotent_no_progress_warning":
        return f"{name} returned same result {count} times — agent may be stuck"
    if code == "repeated_exact_failure_warning":
        return f"{name} failed {count} times with same args — agent may be stuck"
    if code == "same_tool_failure_warning":
        return f"{name} failed {count} times this turn — agent may be stuck"
    if code == "idempotent_no_progress_block":
        return f"{name} blocked after {count} identical results"
    if code == "same_tool_failure_halt":
        return f"{name} halted after {count} failures"
    # fallback
    return f"{name} guardrail triggered ({code}) after {count} occurrences"

_PATH_EXTRACT_RE = re.compile(
    r'["\']?(/[\w./\-]+|[\w./\-]+\.[\w]{1,6})["\']?'
)


def _looks_like_slash_command(text: str) -> bool:
    """Return True if text looks like a slash command, not a file path."""
    if not text or not text.startswith("/"):
        return False
    first_word = text.split()[0]
    return "/" not in first_word[1:]


import time as _time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rich.text import Text
from hermes_cli.tui.services.transcript import TranscriptService, producer_call_from_thread
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import Screen
from textual.widgets import Static, TextArea
from textual import events, work

from hermes_cli.file_drop import classify_dropped_file, format_link_token
from hermes_cli.tui.state import (
    ChoiceOverlayState,
    OverlayState,
    SecretOverlayState,
    UndoOverlayState,
)
# il-arc-3-exempt: pre-existing cross-subpkg import of widgets private names; scheduled for cleanup
from hermes_cli.tui.widgets import (
    CopyableRichLog,
    FPSCounter,
    HistorySearchOverlay,
    HintBar,
    KeymapOverlay,
    ImageBar,
    InlineImageBar,
    LiveLineWidget,
    MessagePanel,
    OutputPanel,
    PlainRule,
    ReasoningPanel,
    StartupBannerWidget,
    StatusBar,
    StreamingCodeBlock,
    TTEWidget,
    ThinkingWidget,
    TitledRule,
    UserMessagePanel,
    VoiceStatusBar,
    AssistantNameplate,
    TurnWarningBanner,
    _fps_hud_enabled,
    _safe_widget_call,
)

from hermes_cli.tui.overlays import (
    CommandsOverlay,
    ConfigOverlay, CronOverlay, CuratorOverlay, EffectsOverlay, GQuotaOverlay,
    HelpOverlay, PluginsOverlay, ToolsetsOverlay,
    SessionOverlay,
    UsageOverlay,
    WorkspaceOverlay,
    SessionResumedBanner as _SessionResumedBanner,  # ARC2-4: public name; keep alias for compat
)
from hermes_cli.tui.session_widgets import (
    SessionBar,
    _SessionNotification,
)
from hermes_cli.tui.workspace_tracker import (
    GitPoller,
    GitSnapshot,
    WorkspaceTracker,
    WorkspaceUpdated,
    analyze_complexity,
)
from hermes_cli.tool_icons import get_display_name
from hermes_cli.tui.tool_category import (
    MCPServerInfo,
    ToolSpec,
    register_mcp_server,
    register_tool,
)
from hermes_cli.tui.constants import GLYPH_CHEVRON, ICON_COPY
from hermes_cli.tui.animation import AnimationClock, _set_event_loop_thread, shimmer_text
from hermes_cli.tui.perf import (
    EventLoopLatencyProbe,
    FrameRateProbe,
    SuspicionDetector,
    WorkerWatcher,
)
from hermes_cli.tui.theme_manager import ThemeManager
from wcwidth import wcswidth


if TYPE_CHECKING:
    from hermes_cli.tui.input.widget import HermesInput
    from hermes_cli.tui.path_search import Candidate, PathCandidate
    from hermes_cli.tui.tool_blocks import ToolHeader
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4

logger = logging.getLogger(__name__)
_log = logger  # SVC3-1: alias so _log.<method> sites in this module don't NameError

import os as _os_mod

from hermes_cli.tui.app_utils import (
    _HELIX_DELAY_S,
    _HELIX_FRAME_COUNT,
    _HELIX_MIN_CELLS,
    _animations_enabled_check,
    _log_lag,
    _run_effect_sync,
)
from hermes_cli.tui.browse_types import (
    BrowseAnchor,
    BrowseAnchorType,
    _BROWSE_TYPE_GLYPH_WIDE as _BROWSE_TYPE_GLYPH,
    _is_in_reasoning,
)
from hermes_cli.tui._osc_writer import write_osc as _write_osc_canonical

# CSS file path — relative to this module
_CSS_PATH = Path(__file__).parent / "hermes.tcss"



class _HermesScreen(Screen):
    """Custom Screen that prevents focus stealing on right-click.

    Textual's default Screen._forward_event calls set_focus() on ANY
    MouseDown, including right-click (button=3).  This steals focus from
    the input bar and loses text selection before the context menu appears.
    Override: skip the focus change for right-click.
    """

    def _forward_event(self, event: events.Event) -> None:
        if (
            isinstance(event, events.MouseDown)
            and getattr(event, "button", None) == 3
            and not self.app.mouse_captured
        ):
            # Right-click: forward the event but skip Textual's focus-on-click.
            # Reproduce the non-focus parts of Screen._forward_event.
            if event.is_forwarded:
                return
            event._set_forwarded()
            try:
                widget, region = self.get_widget_at(event.x, event.y)
            except (NoMatches, RuntimeError, AttributeError):  # il-ex-1-exempt: right-click DOM miss; next click retries
                return
            event.style = self.get_style_at(event.screen_x, event.screen_y)
            if widget.loading:
                return
            if widget is self:
                event._set_forwarded()
                self.post_message(event)
            else:
                widget._forward_event(event._apply_offset(-region.x, -region.y))
            return
        super()._forward_event(event)


# ---------------------------------------------------------------------------
# MCP event messages (v4 sub-spec A §3)
# ---------------------------------------------------------------------------

from textual.message import Message as _TxtMessage


class MCPServerRegistered(_TxtMessage):
    """Posted when an MCP server connects and registers its tool list.

    Consumed by HermesApp._on_mcp_server_registered to update the tool registry.
    """
    def __init__(
        self,
        server: str,
        icon_nf: str | None,
        icon_ascii: str,
        tools: tuple[dict, ...],
    ) -> None:
        super().__init__()
        self.server = server
        self.icon_nf = icon_nf
        self.icon_ascii = icon_ascii
        self.tools: tuple[dict, ...] = tools


class MCPServerDisconnected(_TxtMessage):
    """Posted when an MCP server disconnects. Specs stay registered."""
    def __init__(self, server: str) -> None:
        super().__init__()
        self.server = server


# ---------------------------------------------------------------------------


# BrowseAnchorType, BrowseAnchor, _BROWSE_TYPE_GLYPH, _is_in_reasoning
# moved to _browse_types.py — imported above


class HermesApp(App):
    """Main Textual application for the Hermes Agent TUI.

    Holds all reactive state that drives widget updates. The agent thread
    (and other background threads) mutate these reactives via
    ``call_from_thread``, and Textual's watch system handles re-rendering.
    """

    call_from_thread = producer_call_from_thread
    CSS_PATH = "hermes.tcss"

    # Layer declaration — required before any widget uses ``layer: overlay``
    # in CSS.  Draw order: default → overlay.
    LAYERS = ("default", "overlay")

    def get_default_screen(self) -> Screen:
        """Use custom Screen that prevents focus stealing on right-click."""
        return _HermesScreen(id="_default")

    BINDINGS = [
        Binding("ctrl+f", "open_history_search", "History search", show=False, priority=True),
        Binding("f1", "show_help", "Keyboard shortcuts", show=False),
        Binding("f2", "show_usage", "Usage stats", show=False),  # C5: usage overlay shortcut
        Binding("f3", "show_commands", "Commands", show=False),
        Binding("f4", "toggle_workspace", "Workspace", show=False),
        Binding("f8", "toggle_fps_hud", "FPS HUD", show=False),
        Binding("f10", "show_errors", "Errors", show=False),  # WIRE-12-F-KEY-BINDING
        Binding("f12", "debug_hooks_snapshot", "Hooks debug", show=False),
        Binding("alt+up",   "jump_turn_prev", "Previous turn", show=False),
        Binding("alt+down", "jump_turn_next", "Next turn",     show=False),
        Binding("ctrl+shift+a", "open_anim_config", "Animation config", show=True, priority=True),
        Binding("ctrl+b", "toggle_browse_mode", "Browse", show=True, priority=True),
        Binding("ctrl+j", "open_sessions", show=False),
        Binding("ctrl+shift+h", "open_sessions", show=False),
        Binding("ctrl+w+n", "new_worktree_session", show=False),
        Binding("o", "focus_output", "Output", show=False),
        Binding("i", "focus_input_from_output", "Input", show=False),
        Binding("ctrl+alt+up",   "jump_subagent_prev", "Prev agent", show=False),
        Binding("ctrl+alt+down", "jump_subagent_next", "Next agent", show=False),
        # R2 pane layout bindings (no-ops when pane manager disabled / v1 mode)
        Binding("f5", "focus_left_pane", "Left pane", show=False),
        Binding("f6", "focus_center_pane", "Center pane", show=False),
        Binding("f7", "focus_right_pane", "Right pane", show=False),
        Binding("f9", "cycle_pane_forward", "Next pane", show=False),
        Binding("shift+f9", "cycle_pane_backward", "Prev pane", show=False),
        # KB-LP-H1/L1 — layout-agnostic primaries + alt-digit focus + named-key compat aliases.
        Binding("alt+comma", "collapse_left_pane", "Collapse left", show=False),
        Binding("alt+full_stop", "collapse_right_pane", "Collapse right", show=False),
        Binding("alt+m", "toggle_center_split", "Split center", show=False),
        Binding("alt+1", "focus_left_pane", show=False),
        Binding("alt+2", "focus_center_pane", show=False),
        Binding("alt+3", "focus_right_pane", show=False),
        Binding("ctrl+left_square_bracket", "collapse_left_pane", show=False),
        Binding("ctrl+right_square_bracket", "collapse_right_pane", show=False),
        Binding("alt+left_square_bracket", "collapse_left_pane", show=False),
        Binding("alt+right_square_bracket", "collapse_right_pane", show=False),
        Binding("ctrl+backslash", "toggle_center_split", show=False),
    ]

    _CHEVRON_PHASE_CLASSES: frozenset[str] = frozenset({
        "--phase-file", "--phase-stream", "--phase-shell",
        "--phase-done", "--phase-error",
    })

    # --- Reactive state (replaces flag + _invalidate() pattern) ---
    agent_running: reactive[bool] = reactive(False)
    command_running: reactive[bool] = reactive(False)
    voice_mode: reactive[bool] = reactive(False)
    voice_recording: reactive[bool] = reactive(False)

    # Overlay states — typed dataclasses, not raw dicts
    clarify_state: reactive[ChoiceOverlayState | None] = reactive(None)
    approval_state: reactive[ChoiceOverlayState | None] = reactive(None)
    sudo_state: reactive[SecretOverlayState | None] = reactive(None)
    secret_state: reactive[SecretOverlayState | None] = reactive(None)
    undo_state: reactive[UndoOverlayState | None] = reactive(None)

    # Status bar data — display-only, read directly by StatusBar (no watcher needed)
    status_model: reactive[str] = reactive("")
    status_reasoning_effort: reactive[str] = reactive("")
    status_context_tokens: reactive[int] = reactive(0)
    status_context_max: reactive[int] = reactive(0)

    # Compaction state — display-only (status_compaction_progress has a watcher; enabled does not)
    status_compaction_progress: reactive[float] = reactive(0.0)  # 0.0–1.0
    status_compaction_enabled: reactive[bool] = reactive(True)  # display-only

    # Tok/s throughput (last turn) — display-only
    status_tok_s: reactive[float] = reactive(0.0)

    # Browse mode — keyboard-driven navigation through ToolBlock widgets
    browse_mode: reactive[bool] = reactive(False)
    browse_index: reactive[int] = reactive(0)
    # Memoized count of mounted ToolHeaders — display-only, read by StatusBar.render()
    _browse_total: reactive[int] = reactive(0)
    # Unified anchor list hint shown in StatusBar during []/{}/ Alt+↑↓ navigation — display-only
    _browse_hint: reactive[str] = reactive("")

    # Completion overlay hint shown in StatusBar while overlay is visible — display-only
    _completion_hint: reactive[str] = reactive("")

    # Animation force state — overrides trigger-based show/hide logic
    # None = normal; "on" = always show; "off" = always hide
    _anim_force: "str | None" = None

    # Compact layout — True = density-compact CSS class active
    compact: reactive[bool] = reactive(False)
    _compact_manual: "bool | None" = None  # None = auto; True/False = user override

    # Animation hint for StatusBar — display-only
    _anim_hint: reactive[str] = reactive("")

    # Active tool name — set/cleared by _on_tool_start/_on_tool_complete (C1)
    _active_tool_name: str = ""

    # Detail level of currently focused ToolPanel in browse mode — display-only
    browse_detail_level: reactive[int] = reactive(0)


    # Output dropped flag — display-only; shown in StatusBar until next successful write
    status_output_dropped: reactive[bool] = reactive(False)

    # Output backpressure flag — display-only; set when queue reaches 75% capacity
    status_output_pressure: reactive[bool] = reactive(False)

    # D5: count of currently-streaming tool blocks (shows badge in StatusBar)
    _streaming_tool_count: reactive[int] = reactive(0, repaint=False)

    # Image attachments — reactive(list) uses factory form to avoid shared mutable default
    attached_images: reactive[list] = reactive(list)

    # --- PlanPanel (R1) ---
    # planned_calls: list of PlannedCall (frozen dataclass); factory form avoids shared mutable.
    # repaint=False — PlanPanel registers its own watch_planned_calls watcher.
    planned_calls: reactive[list] = reactive(list, repaint=False)
    turn_cost_usd: reactive[float] = reactive(0.0, repaint=False)
    turn_tokens_in: reactive[int] = reactive(0, repaint=False)
    turn_tokens_out: reactive[int] = reactive(0, repaint=False)
    plan_panel_collapsed: reactive[bool] = reactive(True)

    # Spinner label — text shown beside the spinner frame (e.g. "Calling tool…")
    spinner_label: reactive[str] = reactive("")

    # Active file path — display-only; drives the 📄 breadcrumb in StatusBar
    status_active_file: reactive[str] = reactive("")

    # Persistent error message shown in StatusBar until cleared.
    # repaint=False: StatusBar registers its own watch() in on_mount.
    status_error: reactive[str] = reactive("", repaint=False)

    # Highlighted completion candidate — drives PreviewPanel via watch_highlighted_candidate.
    # Uses reactive(None) (no type param) to avoid import cycle at class-definition time.
    highlighted_candidate: reactive = reactive(None)

    # FPS HUD visibility — toggled via Ctrl+\ or display.fps_hud config
    fps_hud_visible: reactive[bool] = reactive(False)

    # Context-window % meter (Feature A)
    context_pct: reactive[float] = reactive(0.0, repaint=False)

    # Yolo mode — mirrors HERMES_YOLO_MODE env var; toggled at runtime via /yolo
    yolo_mode: reactive[bool] = reactive(False, repaint=False)

    # Current session label — display-only; shown in StatusBar chip
    session_label: reactive[str] = reactive("")

    # S0-D/S0-E: True while assistant is actively streaming tokens
    status_streaming: reactive[bool] = reactive(False)

    # A1: coarse phase within an agent turn — widgets subscribe via cross-widget watch()
    status_phase: reactive[str] = reactive(_Phase.IDLE)

    # S0-A: verbose mode — show ctx_label in StatusBar alongside bar
    status_verbose: reactive[bool] = reactive(False)

    # S1-B: True when the active-file tool block has scrolled off the viewport
    status_active_file_offscreen: reactive[bool] = reactive(False)

    # S1-D: number of live parallel sessions (1 = single-session, hide label)
    session_count: reactive[int] = reactive(1)

    # hint_text is NOT on HermesApp — HintBar.hint is the single source of truth.

    def __init__(
        self,
        cli: Any,
        startup_fn=None,
        clipboard_available: bool = True,
        xclip_cmd: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.cli = cli
        self._startup_fn = startup_fn
        self._clipboard_available: bool = clipboard_available
        self._xclip_cmd: list[str] | None = xclip_cmd

        # Bounded queue: prevents unbounded memory growth when agent produces
        # faster than UI renders. 4096 chunks ≈ ~1MB of text at ~256 bytes/chunk.
        self._output_queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=4096)
        self._spinner_idx = 0
        self._shimmer_tick = 0  # monotonic; never wraps — decoupled from spinner frame count
        self._cached_input_area = None  # cached DOM ref — avoids per-tick query_one
        self._cached_spinner_overlay = None  # cached DOM ref — avoids per-tick query_one
        self._event_loop: asyncio.AbstractEventLoop | None = None
        self._io_dropped_chunks_this_turn: int = 0
        self._io_dropped_lock = threading.Lock()
        self._io_dropped_event = threading.Event()    # mirrors status_output_dropped
        self._io_pressure_event = threading.Event()   # mirrors status_output_pressure

        # ThemeManager handles skin loading, component vars, and hot reload.
        # Must be constructed after super().__init__() so App internals exist.
        # il-service-exempt: ThemeManager has its own lifecycle (start/stop_hot_reload); registered separately via _svc_theme
        self._theme_manager = ThemeManager(self)
        # Diagnostic probes — initialised in on_mount once the event loop runs.
        self._worker_watcher: WorkerWatcher | None = None
        self._event_loop_probe: EventLoopLatencyProbe | None = None
        self._frame_probe: FrameRateProbe | None = None
        self._spinner_perf_alarm: SuspicionDetector | None = None
        self._duration_perf_alarm: SuspicionDetector | None = None
        self._workspace_poll_perf_alarm: SuspicionDetector | None = None
        self._workspace_apply_perf_alarm: SuspicionDetector | None = None
        self._fps_hud_update_every: int = 1  # refined in on_mount once MAX_FPS is known

        # Spinner frames — read from module-level _COMMAND_SPINNER_FRAMES in cli.py
        self._spinner_frames: tuple[str, ...] = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
        self._helix_frame_cache: dict[int, tuple[str, ...]] = {}

        # Elapsed time for the current tool call — reset whenever spinner_label changes
        self._tool_start_time: float = 0.0

        # Whether to use HermesInput (step 5) or interim TextArea
        self._use_hermes_input = True
        # Lines scrolled per mouse wheel tick — overridden from config in cli.py
        self._scroll_lines: int = 3
        # C4: path search ignore set — None means use walker's built-in default
        self._path_search_ignore: "frozenset[str] | None" = None

        # Browse-mode visit counter — first 3 visits show full hint, then compact
        self._browse_uses: int = 0
        # Browse mode visual markers config (wired from cli.py)
        self._browse_markers_enabled: bool = True
        self._browse_reasoning_markers: bool = True
        self._browse_minimap_default: bool = True
        self._browse_streaming_flash: bool = True
        self._browse_turn_boundary_always: bool = True
        self._browse_minimap: bool = False
        self._browse_minimap_viewport_rect: bool = True
        # Widgets that have a _browse_badge set — tracked for cleanup.
        # DA-I M2: stored as WeakRef so unmounted widgets don't prevent GC.
        self._browse_badge_widgets: list[weakref.ref] = []
        # DA-I M5: memoised result of get_css_variables(); invalidated on skin change.
        self._css_variables_cache: dict | None = None  # il-growth-exempt: bounded singleton reset on every skin change

        from collections import deque as _deque
        self._flash_history = _deque(maxlen=20)  # WIRE-12 il-growth-exempt: bounded maxlen=20
        # Active StreamingToolBlocks keyed by tool_call_id
        self._active_streaming_blocks: dict[str, Any] = {}
        # TH-2: turn-scoped hallucination warning banner state
        self._turn_warning_banner: "TurnWarningBanner | None" = None
        self._banner_dismissed_this_turn: bool = False
        # TLW-1: guardrail warning banners (keyed by (code, tool_call_id))
        self._guardrail_banners: "dict[tuple[str, str], TurnWarningBanner]" = {}
        self._emitted_guardrail_keys: "set[tuple[str, str]]" = set()
        # P7 — per-turn tool call tracking: now owned by ToolRenderingService (_svc_tools)
        # _turn_tool_calls / _agent_stack remain here only until _svc_tools is constructed below.
        # After construction the compat property (defined at class level) delegates to the service.
        self._turn_start_monotonic: float | None = None
        self._response_metrics_active: bool = False
        self._response_wall_start_time: float | None = None
        self._response_segment_start_time: float | None = None
        self._response_token_window: collections.deque[tuple[float, int]] = collections.deque()

        # Undo/retry state
        self._undo_in_progress: bool = False
        self._last_user_input: str = ""
        # Panel/args to act on when undo/rollback overlay is confirmed
        self._pending_undo_panel: "MessagePanel | None" = None
        self._pending_rollback_n: int = 0
        # Animation feature flag — checked by all shimmer/pulse paths
        self._animations_enabled: bool = _animations_enabled_check()
        # F2: reduced-motion — disable shimmer/pulse; set from config or env var
        self._reduced_motion: bool = is_truthy_env("HERMES_REDUCED_MOTION")
        # Current hint phase — tracks what the user is doing
        self._hint_phase: str = "idle"
        # RX1 Phase C: _flash_hint_expires/_flash_hint_timer/_flash_hint_prior removed.
        # FeedbackService owns all flash timer state. E3 guard replaced by on_agent_idle().
        # Compaction warning state — reset when progress returns to 0
        self._compaction_warned: bool = False
        # Clear animation guard — prevents re-entry while fade is running
        self._clear_animation_in_progress: bool = False
        # InlineImageBar enabled state — set from cli.py before app launch
        self._inline_image_bar_enabled: bool = True
        # Active media player count — enforces max_concurrent limit (event-loop only)
        self._active_media_count: int = 0
        # Auto-title: fire once per session on first turn completion
        self._auto_title_done: bool = False
        # Session DB reference (wired from cli.py if available)
        self._session_db: object = None
        # Parallel worktree sessions
        self._own_session_id: str = ""          # set from --worktree-session-id CLI arg
        # il-service-exempt: lazy-set to a SessionManager instance in on_mount; not a constructable service at init time
        self._session_mgr: "object | None" = None
        self._notify_listener: "object | None" = None
        self._sessions_poll_timer: "object | None" = None
        self._session_records_cache: list = []
        self._session_active_id: str = ""
        self._sessions_enabled_override: bool | None = None  # set by tests
        # P1-7: one-shot "press o to open file" hint when path is clickable
        self._path_open_hint_shown: bool = False
        # Workspace overlay state
        self._last_git_snapshot: GitSnapshot | None = None
        self._workspace_hint_shown: bool = False
        # Note: _workspace_tracker, _git_poller, _git_poll_h, _git_poll_in_flight,
        # _git_poll_retrigger have moved to WatchersService (WS-3, 2026-05-17).
        # Resize debounce — coalesces rapid resize events before app-level work
        self._pending_resize: "object | None" = None
        self._resize_timer: "object | None" = None  # textual Timer
        # THR2-14: app-level timer registry — on_unmount stops all entries
        self._app_timers: "list[object]" = []
        # SVC3-4: unmount guard — set True in on_unmount; SessionIndex.write() checks this
        self._unmounting: bool = False
        # ILSERVICE-1: service registry — all services registered here; teardown iterates this
        self._service_registry: dict[str, Any] = {}
        self._lifecycle_hooks_wired: bool = False
        # Panel-ready gate: cli.py waits on this Event before starting chat() so
        # streaming only begins after the new MessagePanel and its engine are
        # mounted.  Eliminates the multi-line-chunk race where lines arrive on the
        # old panel before watch_agent_running(True) fires.
        self._panel_ready_event: "threading.Event | None" = None
        # F4: track last keypress time for desktop notify active-user gate
        self._last_keypress_time: float = 0.0

        # R2 pane layout — read from display.layout in cli config
        _display_cfg = (getattr(self.cli, "_cfg", None) or {}).get("display", {})
        self._display_layout: str = _display_cfg.get("layout", "v1")
        # Pre-construct OutputPanel so v2 can re-parent it into the center pane
        self._output_panel: OutputPanel = OutputPanel(id="output-panel")
        # PaneManager — owns layout mode, pane-width math, state persistence
        from hermes_cli.tui.pane_manager import PaneManager
        # il-service-exempt: PaneManager is a UI layout helper, not a teardown-managed service
        self._pane_manager = PaneManager(cfg=_display_cfg)

        # RX1: FeedbackService — centralised flash coordinator.
        # Constructed early so other services and widgets can register channels.
        from hermes_cli.tui.services.feedback import (
            AppScheduler,
            FeedbackService,
            HintBarAdapter,
        )
        # ILSERVICE-1: register_service is the sole assignment path for service-owning names
        self.register_service("feedback", FeedbackService(AppScheduler(self)))
        self.feedback.register_channel(
            "hint-bar",
            HintBarAdapter(self),
            lifecycle_aware=True,
        )

        # RX2: suspend-busy guard — prevents concurrent App.suspend() calls
        self._suspend_busy: bool = False
        # H-ST-4: asyncio lock serialises play_effects_async callers.
        self._suspend_lock: "asyncio.Lock" = asyncio.Lock()
        # Interrupt source tag — set by interrupt handler before agent_running→False
        self._interrupt_source: str | None = None

        # ── R4 services (plain objects; init order is load-bearing — see services/) ──
        from hermes_cli.tui.services import (
            LifecycleService, ThemeService, SpinnerService, IOService, ToolRenderingService,
            BrowseService, SessionsService, ContextMenuService, CommandsService,
            WatchersService, KeyDispatchService, BashService, MotionService,
        )
        from hermes_cli.tui.services.input_population import InputPopulationService
        from hermes_cli.tui.services.clipboard import TextualClipboardService
        # ILSERVICE-1: all service-owning names go through register_service
        self.register_service("_svc_theme",      ThemeService(self))
        self.register_service("_svc_input_population", InputPopulationService(self))
        self.register_service("_svc_spinner",    SpinnerService(self))
        self._svc_transcript: TranscriptService
        self.register_service("_svc_transcript", TranscriptService(self))
        self.register_service("_svc_io",         IOService(self))
        self.register_service("_svc_tools",      ToolRenderingService(self))
        self.register_service("_svc_browse",     BrowseService(self))
        self.register_service("_svc_sessions",   SessionsService(self))
        self.register_service("_svc_context",    ContextMenuService(self))
        self.register_service("_svc_commands",   CommandsService(self))
        # ARC2-6: LifecycleService owns AgentLifecycleHooks + all lc_* implementations.
        # self.hooks is a shortcut to _svc_lifecycle.hooks for call sites throughout app.py.
        self.register_service("_svc_lifecycle",  LifecycleService(self))
        self._svc_app_hooks  = self._svc_lifecycle  # backward-compat alias
        self.hooks           = self._svc_lifecycle.hooks
        # Public service aliases — callers use self.app.tools / .ctx / .theming / .io
        # Note: .theme is reserved by Textual's CSS theme reactive; use .theming instead.
        self.tools   = self._svc_tools
        self.ctx     = self._svc_context
        self.theming = self._svc_theme
        self.io      = self._svc_io
        # Spec 04 removed app.write_output/flush_output facades; tests still call them
        # directly on the app (160 sites). Re-expose as zero-cost bound delegates.
        self.write_output = self._svc_io.write_output
        self.flush_output = self._svc_io.flush_output
        self.register_service("_svc_bash",       BashService(self))
        self.register_service("_svc_watchers",   WatchersService(self))
        self.register_service("_svc_keys",       KeyDispatchService(self))
        self.register_service("_svc_motion",     MotionService(self))
        self.motion        = self._svc_motion
        self.register_service("_svc_clipboard",  TextualClipboardService(self))

        # MOD-R1: modal focus-arbiter stack — must be initialised in __init__,
        # never as a class attribute (class-level list would be shared across instances).
        self._modal_stack: list = []

    # --- Modal arbiter (MOD-R1) ---

    def push_modal(self, overlay: object) -> None:
        """Register an overlay in the focus-arbiter stack.

        Idempotent — pushing the same overlay twice is a no-op.
        Marks the previous top as ``--modal-suppressed`` so suppressed
        overlays can visually dim themselves.
        """
        # M-AS-2: enforce event-loop-only access; _modal_stack is a plain list
        # mutated without a lock, so a worker-thread mutation would silently
        # corrupt it.
        assert threading.current_thread() is threading.main_thread(), \
            "push_modal must be called on the event loop thread"
        if overlay in self._modal_stack:
            return  # idempotent
        if self._modal_stack:
            try:
                self._modal_stack[-1].add_class("--modal-suppressed")
            except Exception:
                logger.debug("push_modal: failed to mark predecessor suppressed", exc_info=True)
        self._modal_stack.append(overlay)
        # WID-5: collapse completion overlay so it does not show under a modal
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from hermes_cli.tui.input._assist import AssistKind
            inp = self.query_one(_HI)
            if inp.assist is not AssistKind.NONE:
                inp._resolve_assist(AssistKind.NONE)
        except Exception:  # il-ex-1-exempt: best-effort; HermesInput may not be mounted yet
            logger.debug("push_modal: could not collapse completion overlay", exc_info=True)

    def pop_modal(self, overlay: object) -> None:
        """Remove an overlay from the focus-arbiter stack.

        No-op if the overlay is not in the stack.  Un-suppresses the new
        top overlay if one remains after removal.
        """
        # M-AS-2: enforce event-loop-only access; see push_modal for rationale.
        assert threading.current_thread() is threading.main_thread(), \
            "pop_modal must be called on the event loop thread"
        try:
            self._modal_stack.remove(overlay)
        except ValueError:  # il-ex-1-swallow: expected ValueError when overlay already removed from modal stack; dismiss is idempotent, focus-chain not corrupted
            return
        try:
            overlay.remove_class("--modal-suppressed")  # M-AL-2: clear suppression on popped widget; it may be re-mounted later
        except Exception:  # il-ex-1-exempt: best-effort CSS class removal on popped overlay; widget may already be unmounted
            logger.debug("pop_modal: failed to clear suppression on popped overlay", exc_info=True)
        if self._modal_stack:
            try:
                self._modal_stack[-1].remove_class("--modal-suppressed")
            except Exception:  # il-ex-1-exempt: best-effort CSS class removal on predecessor overlay
                logger.debug("pop_modal: failed to clear predecessor suppression", exc_info=True)

    def top_modal(self) -> object | None:
        """Return the top-most overlay on the stack, or None if empty."""
        return self._modal_stack[-1] if self._modal_stack else None

    def is_modal_active(self) -> bool:
        """Return True if any overlay is registered in the stack."""
        return bool(self._modal_stack)

    def dismiss_top_modal(self) -> bool:
        """Dispatch Esc to the top focus-capturing modal. Returns True if dismissed."""
        top = self.top_modal()
        if top is None:
            return False
        try:
            top.dismiss_overlay()
        except Exception:  # il-ex-1-exempt: overlay may be in inconsistent state; fallback pop so a broken overlay can still be cleared
            logger.warning("dismiss_top_modal: dismiss_overlay raised for %r — forcing pop_modal", top, exc_info=True)
            self._force_pop_and_refocus(top)
            return False
        return True

    def _force_pop_and_refocus(self, top: object) -> None:
        """Best-effort cleanup after a botched dismiss_overlay call.

        Mirrors the behavior of the inline blocks at WID2-18/CMO3-7: try pop_modal,
        then try refocus HermesInput. Each step is independently best-effort.
        """
        try:
            self.pop_modal(top)  # WID2-18: fallback clear so stale entry is removed
        except Exception:  # il-ex-1-exempt: pop also failed; stack may be inconsistent, intentional_fire_and_forget
            logger.warning(
                "dismiss_top_modal: pop_modal fallback also failed for %r", top,
                exc_info=True,
            )
        # M-AL-10: if top already removed itself from the stack before raising,
        # pop_modal returns early without clearing predecessor suppression.
        # Ensure predecessor is un-suppressed regardless.
        if self._modal_stack:
            try:
                self._modal_stack[-1].remove_class("--modal-suppressed")
            except Exception:  # il-ex-1-exempt: best-effort suppression removal; widget may be unmounted
                pass
        # CMO3-7: best-effort focus restoration after a botched dismiss.
        try:
            from hermes_cli.tui.input.widget import HermesInput
            self.query_one(HermesInput).focus()
        except Exception:  # il-ex-1-exempt: HermesInput unmounted; user must click composer, intentional_fire_and_forget
            logger.debug("dismiss_top_modal: HermesInput refocus failed", exc_info=True)

    def has_focus_capturing_modal(self) -> bool:
        """Return True if any focus-capturing modal is on the stack.

        WorkspaceOverlay is a permanent config pane — it is NOT focus-capturing.
        MinSizeBackdrop covers the screen but has can_focus=False — NOT focus-capturing.
        All other overlay types are treated as focus-capturing.
        """
        from hermes_cli.tui.overlays.reference import WorkspaceOverlay  # local import — avoids cycle
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        _NON_FOCUS_CAPTURING = (WorkspaceOverlay, MinSizeBackdrop)
        return any(
            not isinstance(w, _NON_FOCUS_CAPTURING)
            for w in self._modal_stack
        )

    # --- Skill picker (MOD-R2) ---

    def _open_skill_picker(self, *, seed_filter: str = "", trigger_source: str = "", focus_name: str | None = None) -> bool:
        """Idempotently mount a SkillPickerOverlay.

        If one is already mounted, calls ``set_filter()`` and returns True.
        Otherwise mounts a new instance and returns True.  Returns False only
        on mount failure (logged at exception level).

        Blocked if a non-SkillPickerOverlay modal is at the top of the stack —
        the skill picker should not appear on top of an interrupt or config overlay.

        Note: SkillPickerOverlay is a Widget, not a Screen — use self.mount(),
        not push_screen().
        """
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        try:
            # CMO3-1: ignore non-focus-capturing entries (MinSizeBackdrop, WorkspaceOverlay)
            # when deciding whether the picker is blocked.
            from hermes_cli.tui.overlays.reference import WorkspaceOverlay
            from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
            _NON_BLOCKING = (WorkspaceOverlay, MinSizeBackdrop)
            for i, entry in enumerate(reversed(self._modal_stack)):
                if isinstance(entry, _NON_BLOCKING):
                    continue
                if isinstance(entry, SkillPickerOverlay):
                    # CMO4-5: ensure no focus-capturing modal sits below the picker.
                    # _modal_stack[:-1-i] gives all entries below this position.
                    for below in self._modal_stack[: -1 - i] if i < len(self._modal_stack) - 1 else []:
                        if isinstance(below, _NON_BLOCKING):
                            continue
                        if not isinstance(below, SkillPickerOverlay):
                            logger.debug(
                                "_open_skill_picker: blocked — focus-capturing modal below picker: %r", below
                            )
                            return False
                    # idempotent reuse path falls through to the query below
                    break
                logger.debug(
                    "_open_skill_picker: blocked — focus-capturing modal at top: %r", entry
                )
                return False
            results = self.query(SkillPickerOverlay)
            if len(results):
                picker = results.first()
                # CMO5-8: re-capture focus_caller on every reuse invocation so Esc
                # restore doesn't point at a stale widget from the previous open.
                try:
                    picker._capture_focus_caller()
                except Exception:
                    logger.debug("_open_skill_picker: _capture_focus_caller failed on reuse", exc_info=True)
                picker.set_filter(seed_filter)
                picker._focus_name = focus_name  # WIRE-SKL-3: reuse path
                picker._focus_named_row()
                return True
            self.mount(SkillPickerOverlay(seed_filter=seed_filter, trigger_source=trigger_source or "slash", focus_name=focus_name))
            return True
        except Exception:
            logger.exception("_open_skill_picker: mount failed")
            return False

    # --- MCP picker (WIRE-2) ---

    def _open_mcp_picker(self) -> bool:
        """Idempotently mount MCPPickerOverlay; refresh if already present."""
        from hermes_cli.tui.overlays.mcp_picker import MCPPickerOverlay
        try:
            results = self.query(MCPPickerOverlay)
            if len(results):
                picker = results.first()
                picker._refresh_rows()
                picker._refresh_detail()
                picker.show_overlay()
                return True
            overlay = MCPPickerOverlay()
            self.mount(overlay)
            overlay.show_overlay()
            return True
        except Exception:
            logger.exception("_open_mcp_picker: mount failed")
            return False

    # --- Compose ---

    def compose(self) -> ComposeResult:
        if self._display_layout == "v2":
            from hermes_cli.tui.widgets.pane_container import PaneContainer
            from hermes_cli.tui.widgets.split_target_stub import SplitTargetStub
            from hermes_cli.tui.pane_manager import PaneId
            with Horizontal(id="pane-row"):
                yield PaneContainer(pane_id=PaneId.LEFT, id="pane-left")
                yield PaneContainer(pane_id=PaneId.CENTER, id="pane-center")
                yield PaneContainer(pane_id=PaneId.RIGHT, id="pane-right")
            yield SplitTargetStub(id="split-target-stub")
        else:
            yield self._output_panel
        # PlanPanel: bottom-docked strip above StatusBar; shows tool work queue.
        from hermes_cli.tui.widgets.plan_panel import PlanPanel as _PP
        yield _PP(id="plan-panel")
        # TTEWidget uses layer: overlay + dock: top in its DEFAULT_CSS so it
        # floats over the banner area when active.  Banner content is already
        # in OutputPanel underneath; when effect ends the overlay hides and
        # the static caduceus is visible in-place.
        yield TTEWidget(id="tte-effect")
        from hermes_cli.tui.overlays import InterruptOverlay as _IO
        yield _IO(id="interrupt-overlay")
        yield AssistantNameplate(
            id="nameplate",
            name=getattr(self, "_nameplate_name", "Hermes"),
            effects_enabled=getattr(self, "_nameplate_effects", True),
            idle_effect=getattr(self, "_nameplate_idle_effect", "breathe"),
            morph_speed=getattr(self, "_nameplate_morph_speed", 1.0),
            glitch_enabled=getattr(self, "_nameplate_glitch", True),
        )
        yield HintBar(id="hint-bar")
        yield SessionBar(id="session-bar")
        yield _SessionNotification(id="session-notification")
        yield InlineImageBar(id="inline-image-bar")
        yield ImageBar(id="image-bar")
        yield TitledRule(id="input-rule", show_state=True)

        if self._use_hermes_input:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
            from hermes_cli.tui.path_search import PathSearchProvider as _PSP
            # CompletionOverlay must be composed BEFORE HermesInput so it sits
            # directly above the input in the natural layout flow (no dock/offset).
            yield _CO(id="completion-overlay")
            yield HistorySearchOverlay(id="history-search")
            yield KeymapOverlay(id="keymap-help")
            yield HelpOverlay(id="help-overlay")
            yield UsageOverlay(id="usage-overlay")
            yield CommandsOverlay(id="commands-overlay")
            yield WorkspaceOverlay(id="workspace-overlay")
            yield SessionOverlay(id="session-overlay"); yield GQuotaOverlay(id="gquota-overlay")  # WIRE-13b
            yield CuratorOverlay(id="curator-overlay")  # WIRE-6
            yield CronOverlay(id="cron-overlay")  # WIRE-4
            from hermes_cli.tui.overlays import KanbanOverlay as _KO
            yield _KO(id="kanban-overlay")  # WIRE-5
            yield ConfigOverlay(id="config-overlay"); yield PluginsOverlay(id="plugins-overlay"); yield ToolsetsOverlay(id="toolsets-overlay"); yield EffectsOverlay(id="effects-overlay")  # WIRE-14/15
            # C1: pre-mount ToolPanelHelpOverlay at screen level so layer: overlay
            # resolves against Screen (not a child ToolPanel).
            # Triggered by `?` inside focused ToolPanel — see tool_panel/_core.py:217.
            from hermes_cli.tui.overlays import ToolPanelHelpOverlay as _TPHO
            yield _TPHO(id="tool-panel-help-overlay")
            from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar as _ILB
            yield _ILB(id="input-legend-bar")
            with Horizontal(id="input-row"):
                yield Static("❯ ", id="input-chevron")  # il-glyph-exempt: pre-DSR literal
                yield _HI(id="input-area")
                yield Static("", id="spinner-overlay")
            # PathSearchProvider is invisible — position is irrelevant.
            yield _PSP(id="path-search-provider")
        else:
            yield TextArea(id="input-area")

        yield PlainRule(id="input-rule-bottom")
        yield VoiceStatusBar(id="voice-status")
        yield StatusBar(id="status-bar")
        # Drawbraille animation overlay — before FPSCounter so FPS HUD stays above.
        from hermes_cli.tui.drawbraille_overlay import (
            DrawbrailleOverlay as _DO,
            DrawbrailleScrim as _DS,
            AnimConfigPanel as _ACP,
            AnimGalleryOverlay as _AGA,
        )
        yield _DS(id="drawbraille-scrim")
        yield _DO(id="drawbraille-overlay")
        yield _ACP(id="anim-config-panel")
        yield _AGA(id="anim-gallery-overlay")
        # FPS HUD — overlay layer, docked top; display:none by default.
        # Must be before ContextMenu so ContextMenu stays topmost in overlay layer.
        yield FPSCounter(id="fps-counter")
        # ContextMenu must be last so it renders above all other widgets
        # within the overlay layer (DOM order = paint order within a layer).
        from hermes_cli.tui.context_menu import ContextMenu as _CM
        yield _CM(id="context-menu")

    # --- Lifecycle ---

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        self._event_loop = asyncio.get_running_loop()
        # il-service-exempt: diagnostic runtime probes — no lifecycle teardown via service registry
        self._worker_watcher = WorkerWatcher(self)
        # il-service-exempt: diagnostic probe — no teardown required
        self._event_loop_probe = EventLoopLatencyProbe()
        # il-service-exempt: perf alarm — lightweight; no teardown registration needed
        self._spinner_perf_alarm = SuspicionDetector(
            "spinner-tick",
            budget_ms=16.0,
            severe_ms=50.0,
            burst_window=5,
            burst_count=2,
            streak_count=2,
            cooldown_s=10.0,
        )
        # il-service-exempt: perf alarm — lightweight; no teardown registration needed
        self._duration_perf_alarm = SuspicionDetector(
            "duration-tick",
            budget_ms=16.0,
            severe_ms=50.0,
            burst_window=5,
            burst_count=2,
            streak_count=2,
            cooldown_s=10.0,
        )
        # il-service-exempt: perf alarm — lightweight; no teardown registration needed
        self._workspace_poll_perf_alarm = SuspicionDetector(
            "workspace-git-poll",
            budget_ms=250.0,
            severe_ms=1500.0,
            burst_window=4,
            burst_count=2,
            streak_count=2,
            cooldown_s=20.0,
        )
        # il-service-exempt: perf alarm — lightweight; no teardown registration needed
        self._workspace_apply_perf_alarm = SuspicionDetector(
            "workspace-apply",
            budget_ms=16.0,
            severe_ms=80.0,
            burst_window=5,
            burst_count=2,
            streak_count=2,
            cooldown_s=10.0,
        )
        self._theme_manager.start_hot_reload()
        from textual import constants as _tc
        _frame_interval = 1.0 / _tc.MAX_FPS  # matches Screen._update_timer cadence
        # window=MAX_FPS → 1 s of rolling history; log every MAX_FPS ticks → 1 log/s
        # il-service-exempt: frame rate diagnostic probe — no teardown via service registry
        self._frame_probe = FrameRateProbe(window=_tc.MAX_FPS, log_every=_tc.MAX_FPS)
        self._fps_hud_update_every = max(1, _tc.MAX_FPS // 4)  # update display at ~4 Hz
        self._consume_output()  # starts the @work consumer
        # il-service-exempt: AnimationClock is a shared tick utility, not a teardown-managed service
        self._anim_clock = AnimationClock()
        _set_event_loop_thread()  # H-AN-1: arm subscribe/unsubscribe thread-safety assertion in production
        self._anim_clock_h = self.set_interval(1 / 15, self._anim_clock.tick)  # il-timer-exempt: app-level; stored in handle, stopped in on_unmount
        # APP-L2: these four set_interval timers (spinner/fps/duration/metrics)
        # run at independent cadences and do not pause when the terminal loses
        # focus. Unifying them through AnimationClock subscribers would give
        # pause-on-blur and reduce wakeups but requires a subscriber API that
        # supports varied cadences. Deferred — left as discrete timers.
        self._spinner_h = self.set_interval(0.14, self._svc_spinner.tick_spinner)  # il-timer-exempt: app-level; handle stopped in on_unmount  # ~7Hz
        self._fps_h = self.set_interval(_frame_interval, self._svc_spinner.tick_fps)  # il-timer-exempt: app-level; handle stopped in on_unmount
        self._duration_h = self.set_interval(1.0, self._svc_spinner.tick_duration)  # il-timer-exempt: app-level; handle stopped in on_unmount
        self._metrics_h = self.set_interval(0.1, self._refresh_live_response_metrics)  # il-timer-exempt: app-level; handle stopped in on_unmount  # 10Hz
        # Restore FPS HUD state from config (runtime toggle overrides this)
        if _fps_hud_enabled():
            self.fps_hud_visible = True
        # CORE-21: defer focus so #input-area is guaranteed mounted on first refresh
        self.call_after_refresh(self._focus_input)
        if not self._clipboard_available and not self._xclip_cmd:
            try:
                self.query_one("#status-clipboard-warning").add_class("--active")
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
        if self._startup_fn is not None or self._svc_transcript.enabled:
            self._run_startup()
        import os as _os
        if _os.environ.get("HERMES_DENSITY", "").lower() == "compact":
            self._compact_manual = True
            self.compact = True  # triggers watch_compact → adds "density-compact"
        elif self._compact_manual is None:
            try:
                w, h = self.size.width, self.size.height
                if w > 0 and h > 0:
                    self.compact = w <= 120 or h <= 30
            except Exception:  # il-ex-1-exempt: safe to skip Exception reading terminal size; compact reactive stays None, auto-detect skipped this startup
                pass
        if is_truthy_env("HERMES_REDUCED_MOTION"):
            # SKN2-13: all reduced-motion state flows through set_reduced_motion (single chokepoint)
            self._svc_motion.set_reduced_motion(True)
        # G-1: also read tui.reduced_motion from config file
        try:
            from hermes_cli.config import read_raw_config
            if read_raw_config().get("tui", {}).get("reduced_motion"):
                # SKN2-13: single chokepoint — CSS class + ReducedMotionChanged posted inside
                self._svc_motion.set_reduced_motion(True)
        except Exception:  # il-ex-1-exempt: safe to skip Exception reading config reduced_motion; setting stays at env-var value, tui.reduced_motion key ignored
            pass
        # Wire slash commands from COMMAND_REGISTRY into the autocomplete engine
        if self._use_hermes_input:
            self._svc_input_population.populate_slash_commands()
        # Initialize hint bar to idle phase — shows key-badge hints immediately
        self._svc_spinner.set_hint_phase("idle")
        # Apply InlineImageBar enabled state from config
        try:
            self.query_one(InlineImageBar)._enabled = self._inline_image_bar_enabled
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        # Initialize workspace tracker in background thread (subprocess call)
        self.run_worker(lambda: self._svc_watchers.start_workspace_tracker(), thread=True)  # il-w1: best-effort startup init; errors logged inside start_workspace_tracker
        # Apply --no-turn-boundary class if config disables turn boundary rule
        if not self._browse_turn_boundary_always:
            self.add_class("--no-turn-boundary")
        # Yolo mode: sync reactive with env var state at startup
        self.yolo_mode = is_truthy_env("HERMES_YOLO_MODE")
        # Desktop notify: track turn start time
        self._turn_start_time: float = 0.0
        self._last_assistant_text: str = ""
        # Initialize parallel worktree sessions (feature-gated)
        self._svc_sessions.init_sessions()
        # R2 v2 pane layout wiring
        if self._display_layout == "v2":
            self.add_class("layout-v2")
            try:
                from hermes_cli.tui.widgets.plan_panel_stub import PlanPanelStub
                from hermes_cli.tui.widgets.context_panel_stub import ContextPanelStub
                pane_center = self.query_one("#pane-center")
                pane_left = self.query_one("#pane-left")
                pane_right = self.query_one("#pane-right")
                pane_center.set_content(self._output_panel)
                pane_right.set_content(PlanPanelStub())
                pane_left.set_content(ContextPanelStub())
            except ImportError:
                _log.warning("v2 layout: plan_panel_stub or context_panel_stub not importable", exc_info=True)
            except Exception:  # il-ex-1-exempt: safe to skip Exception on v2 pane layout setup; logged above, app continues without v2 panes mounted
                _log.debug("v2 layout setup failed; continuing without v2 panes", exc_info=True)
        # Restore pane layout blob from previous session (worktree sessions only)
        try:
            if (
                getattr(self, "_pane_manager", None) is not None
                and self._own_session_id
                and self._session_mgr is not None
            ):
                _layout_blob = self._session_mgr.load_layout_blob(self._own_session_id)
                if _layout_blob:
                    self._pane_manager.load_state(_layout_blob)
                    if self._pane_manager.enabled:
                        self._pane_manager._apply_layout(self)
                        if self._pane_manager._center_split:
                            self._pane_manager.apply_center_split(self)
        except Exception:  # il-ex-1-exempt: fallback to default split — Exception on pane layout blob deserialisation; malformed blob skipped, app continues with default layout
            pass
        # RX4: register lifecycle hooks then drain any events queued before is_running
        self._register_lifecycle_hooks()
        self.hooks.drain_deferred()

    _RESIZE_DEBOUNCE_S: float = 0.06  # 60 ms

    def on_resize(self, event: "events.Resize") -> None:
        """Debounce rapid resize events; flush once idle for 60 ms."""
        from hermes_cli.tui import kitty_graphics as _kg
        _kg._reset_cell_px_cache()
        if not self.is_mounted:
            return
        # APP-L3: refuse to arm a new resize timer if on_unmount already swept.
        # The existing sweep at on_unmount catches a single _resize_timer, but a
        # late resize event firing after that sweep would silently leak a fresh
        # timer past app shutdown.
        if getattr(self, "_unmounting", False):
            return
        self._pending_resize = event
        if self._resize_timer is not None:
            self._resize_timer.stop()
        self._resize_timer = self.set_timer(self._RESIZE_DEBOUNCE_S, self._flush_resize)  # il-timer-exempt: debounce; stopped in on_resize before re-arming

    def _maybe_reload_emoji(self, event: "events.Resize") -> None:
        """Re-normalize emoji images when the terminal cell pixel size changes."""
        registry = getattr(self, "_emoji_registry", None)
        if registry is None or registry.is_empty():
            return
        try:
            from hermes_cli.tui.emoji_registry import _cell_px
            cpw, cph = _cell_px()
        except Exception:  # il-ex-1-exempt: safe to skip Exception from _cell_px on resize; emoji reload skipped this event, next resize retries
            return
        cur = getattr(self, "_emoji_cell_px", None)
        if cur == (cpw, cph):
            return
        self._emoji_cell_px = (cpw, cph)
        def _emoji_reload_worker():
            try:
                if getattr(self, "_unmounting", False):  # M-AL-6: guard against teardown race
                    return None
                return registry.reload_normalized(cpw, cph)
            except Exception:
                logger.exception("worker body crashed: _emoji_reload_worker")
                return None
        # il-ex3: logger per existing module convention
        self.run_worker(_emoji_reload_worker, thread=True,
                        group="emoji-reload", exclusive=True)

    def _flush_resize(self) -> None:
        """Run app-level resize work after the debounce window expires."""
        if getattr(self, "_unmounting", False):  # M-AL-3: guard against debounce firing after teardown
            return
        event = self._pending_resize
        if event is None:
            return
        self._pending_resize = None
        # `event` local ref is harmless — event object is short-lived, GC'd after this frame
        self._resize_timer = None
        self._maybe_reload_emoji(event)
        try:
            w = event.size.width  # type: ignore[union-attr]
            h = event.size.height  # type: ignore[union-attr]
        except AttributeError:  # il-ex-1-exempt: optional attribute on resize event; fallback returns early, size update skipped this tick
            return
        self._apply_min_size_overlay(w, h)
        # Auto compact-mode detection (debounced here, not in watch_size)
        if self._compact_manual is None:
            should = w <= 120 or h <= 30
            if self.compact != should:
                self.compact = should
        # Hard floor: w < 30 forces compact regardless of manual override
        if w < 30 and not self.compact:
            self.compact = True
        # R2 pane layout — recalculate mode on every resize
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            changed = self._pane_manager.update_for_size(w, h)
            if changed:
                self._pane_manager._apply_layout(self)

    def _apply_min_size_overlay(self, w: int, h: int) -> None:
        """Mount or dismiss the MinSizeBackdrop based on current terminal dimensions."""
        if not self.screen_stack:
            return
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        from hermes_cli.tui.resize_utils import THRESHOLD_ULTRA_NARROW, THRESHOLD_MIN_HEIGHT
        from textual.app import ScreenStackError
        too_small = w < THRESHOLD_ULTRA_NARROW or h < THRESHOLD_MIN_HEIGHT
        try:
            existing = self.screen.query("MinSizeBackdrop")
        except ScreenStackError:  # il-ex-1-exempt: expected ScreenStackError when screen_stack empty; MinSizeBackdrop check skipped, detached from focus chain
            return
        if too_small and not existing:
            backdrop = MinSizeBackdrop(w, h)
            self.screen.mount(backdrop)   # M-OV-1: mount first so widget is in DOM before modal stack push
            self.push_modal(backdrop)
            backdrop._modal_registered = True  # H-OV2-1: pair push_modal with the flag so on_unmount pops
        elif too_small and existing:
            existing.first(MinSizeBackdrop).update_size(w, h)
        elif not too_small and existing:
            bd = existing.first(MinSizeBackdrop)
            bd.remove()  # ModalOverlayMixin.on_unmount handles pop_modal

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    async def on_unmount(self) -> None:
        from hermes_cli.tui.app_utils import shutdown_lag_logger, log_app_failure
        # APP-L3: gate any late resize timer arming before the sweep below.
        self._unmounting = True
        await self._svc_transcript.prepare_close()
        self._lifecycle_hooks_wired = False
        log_app_failure(self)
        shutdown_lag_logger()
        self._pending_resize = None
        from hermes_cli.tui.io_boundary import cancel_all
        cancel_all(self)
        self._theme_manager.stop_hot_reload()
        # ILSERVICE-1 / SVC-M1: invoke teardown/shutdown on every registered service.
        # shutdown_services() iterates _service_registry — no hardcoded names.
        self.shutdown_services()
        for _attr in ("_anim_clock_h", "_spinner_h", "_fps_h", "_duration_h",
                      "_resize_timer",
                      "_metrics_h", "_status_error_timer"):
            _h = getattr(self, _attr, None)
            if _h is not None:
                try:
                    _h.stop()
                except Exception:  # il-ex-1-exempt: safe to skip Exception on named-timer stop(); timer already stopped or handle invalid, teardown loop continues
                    pass
        # M-AN-7: mark animation clock disposed after stopping its timer
        if getattr(self, "_anim_clock", None) is not None:
            self._anim_clock._disposed = True
        # THR2-14 / SVC3-3: sweep any timers registered via _track_timer
        _timers = list(self._app_timers)
        self._app_timers.clear()
        for _h in _timers:
            try:
                _h.stop()
            except Exception:  # il-ex-1-swallow: timer already stopped during shutdown
                _log.debug("timer stop during cleanup raised", exc_info=True)
        # Safety-net: stop any lingering media players
        try:
            from hermes_cli.tui.widgets import InlineMediaWidget as _IMW
            for _w in self.query(_IMW):
                try:
                    if _w._poller:
                        _w._poller.stop()
                    if _w._ctrl:
                        _w._ctrl.stop()
                except Exception:  # il-ex-1-exempt: safe to skip Exception stopping media poller/ctrl; remaining players still swept in loop
                    pass
        except Exception:  # il-ex-1-exempt: safe to skip Exception querying InlineMediaWidget on unmount; teardown continues, TGP delete-all still runs
            pass
        # Safety-net delete-all: removes any TGP placements that leaked (e.g. crash path)
        try:
            import sys as _sys
            from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap, _get_renderer
            if get_caps() == GraphicsCap.TGP:
                # il-osc-exempt: teardown safe — app is shutting down, driver may be gone
                _sys.stdout.write(_get_renderer().delete_all_sequence())
                _sys.stdout.flush()
        except Exception:  # il-ex-1-exempt: safe to skip Exception writing TGP delete-all sequence on teardown; terminal driver may be gone, pane persist still runs
            pass
        # Persist pane layout blob for the current worktree session
        try:
            if (
                getattr(self, "_pane_manager", None) is not None
                and self._own_session_id
                and self._session_mgr is not None
            ):
                self._session_mgr.save_layout_blob(
                    self._own_session_id, self._pane_manager.dump_state()
                )
        except Exception:  # il-ex-1-exempt: safe to skip Exception on layout blob persist; OSError on session dir write, next session starts with default layout
            pass
        # L4: reset module-level threading.Event sentinels so successive app
        # constructions in tests start with fresh event state.
        try:
            from hermes_cli.tui.widgets._events import reset_all_events
            reset_all_events()
        except Exception:  # il-ex-1-exempt: safe to skip Exception from reset_all_events on teardown; ImportError or RuntimeError, event state already irrelevant at shutdown
            pass
        # Session switch: fire deferred exec (set by _svc_sessions.switch_to_session)
        _exec = getattr(self, "_pending_exec", None)
        if _exec is not None:
            self._pending_exec = None
            try:
                _exec()
            except OSError:
                import sys as _sys
                _log.exception("execvp failed during unmount; terminating")
                _sys.exit(1)

    def _focus_input(self) -> None:
        """CORE-21: deferred focus after first refresh — #input-area guaranteed mounted."""
        try:
            self.query_one("#input-area").focus()
        except NoMatches:  # il-ex-1-exempt: widget not yet mounted; warning is sufficient
            _log.warning("input-area not mounted at first refresh")

    # --- Startup worker ---

    # il-w1: None-guard precedes try; _startup_fn crash is caught and logged below
    @work(thread=True, group="startup")
    def _run_startup(self) -> None:
        """Run the caller-supplied startup function off the event loop."""
        try:
            if not self._svc_transcript.preflight():
                return
            if self._startup_fn is not None:
                self._startup_fn()
        except Exception:
            logger.exception("_startup_fn crashed")
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread
            safe_call_from_thread(
                self, self._flash_hint, "Startup error — check ~/.hermes/logs/hermes.log"
            )

    # --- Bash passthrough ---

    # il-w1: single delegation to _exec_sync; crash propagates through bash group error handler
    @work(thread=True, exclusive=True, group="bash")
    def _start_bash_worker(self, cmd: str, block: "Any") -> None:
        """Thread adapter for BashService. exclusive=True serialises within group.
        NOTE: exclusive cancels the Worker object only — does NOT kill the OS
        subprocess. The is_running guard in BashService.run() is the real gate."""
        self._svc_bash._exec_sync(cmd, block)

    def _mount_bash_block(self, cmd: str) -> "Any":
        """Mount a BashOutputBlock into OutputPanel before the ThinkingWidget sentinel."""
        from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock
        from hermes_cli.tui.widgets.thinking import ThinkingWidget
        block = self._svc_transcript.construct_shell("bash", BashOutputBlock, cmd) if self._svc_transcript.enabled else BashOutputBlock(cmd)
        output = self._output_panel
        output.mount(block, before=output.query_one(ThinkingWidget))
        return block

    # --- Workspace tracker ---

    # APP-M1: _init_workspace_tracker has been migrated to WatchersService.start_workspace_tracker()
    # (WS-1, 2026-05-17). The remaining @work stubs (_run_git_poll, _analyze_complexity) stay here
    # because Textual's @work decorator requires a DOMNode (App is a DOMNode; WatchersService is not).
    # The service owns the worker thread body and field state; the app stubs provide the @work
    # scheduling and group semantics. The write-back path uses app._set_workspace_tracker called
    # via safe_call_from_thread from the service worker.

    def _inc_active_media(self) -> None:
        """Increment _active_media_count (SVC3-17). Must only be called from the event loop."""
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("_active_media_count: event-loop only (SVC4-13)")
        self._active_media_count += 1

    def _dec_active_media(self) -> None:
        """Decrement _active_media_count (SVC3-17). Must only be called from the event loop."""
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("_active_media_count: event-loop only (SVC4-13)")
        self._active_media_count = max(0, self._active_media_count - 1)

    # ILSERVICE-1: service registry

    def register_service(self, name: str, instance: Any) -> None:
        """Register *instance* under *name* in the service registry and set as attribute.

        ILSERVICE-1: sole assignment path for all service-owning names.
        """
        self._service_registry[name] = instance
        setattr(self, name, instance)
        if self._lifecycle_hooks_wired and hasattr(instance, "wire_hooks"):
            instance.wire_hooks(self.hooks)

    def shutdown_services(self) -> None:
        """Iterate the service registry in TEARDOWN_ORDER and call shutdown()/teardown().

        CORE-14/23: explicit order ensures feedback is last so other services can
        flash during their own teardown without hitting a torn-down FeedbackService.
        """
        from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER
        # Build ordered list: TEARDOWN_ORDER first, then any remaining (unordered)
        ordered = list(TEARDOWN_ORDER)
        remaining = [n for n in self._service_registry if n not in set(TEARDOWN_ORDER)]
        for name in ordered + remaining:
            svc = self._service_registry.pop(name, None)
            if svc is None:
                if name in TEARDOWN_ORDER and name not in ("_svc_lifecycle",):
                    logger.warning("TEARDOWN_ORDER references unknown service %r", name)
                continue
            try:
                if hasattr(svc, "shutdown"):
                    svc.shutdown()
                elif hasattr(svc, "teardown"):
                    svc.teardown()
            except Exception:
                logger.warning("service shutdown failed", extra={"name": name}, exc_info=True)
            try:
                delattr(self, name)
            except AttributeError:  # il-ex-1-exempt: attribute already removed by service teardown; safe to skip
                pass

    # SVC5-5: serialised OSC 52 writer — delegates to osc52.write via canonical writer

    def _write_osc(self, text: str) -> "Any":
        """Write an OSC 52 clipboard-write sequence via the canonical write_osc serialiser.

        Routes through _osc_writer.write_osc (WriterThread) rather than acquiring
        _osc_lock + os.write. Returns a CopyResult.
        """
        import hermes_cli.tui.osc52 as _osc52_mod
        return _osc52_mod.write(text, app=self)

    def _track_timer(self, delay: float, callback: object, *, name: "str | None" = None) -> object:
        """Schedule a tracked timer. MUST be called from the event-loop thread.

        Canonical entry point for any timer owned by app-level state or by a
        service that does not have its own teardown discipline. Returns the
        Timer handle for callers that need to cancel it early.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("_track_timer must be called from the event loop thread")
        return _TimerHandle.one_shot(self, delay, callback, name=name or "tracked")

    def _set_workspace_tracker(self, tracker: WorkspaceTracker, poller: GitPoller) -> None:
        """Event-loop write-back called by WatchersService.start_workspace_tracker via safe_call_from_thread."""
        self._svc_watchers._set_workspace_tracker(tracker, poller)

    @work(thread=True, group="git-poll")
    def _run_git_poll(self) -> None:
        try:
            self._svc_watchers._run_git_poll_body()
        except Exception:
            logger.exception("_run_git_poll: git poll body crashed")

    @work(thread=True, group="complexity")
    def _analyze_complexity(self, path: str) -> None:
        try:
            self._svc_watchers._analyze_complexity_body(path)
        except Exception:
            logger.exception("_analyze_complexity: complexity analysis crashed")

    def on_workspace_updated(self, event: WorkspaceUpdated) -> None:
        if self._unmounting:
            return
        import time as _t

        # APP-L1: flag is already cleared by _run_git_poll's finally before this
        # event is dispatched. No second reset needed.
        self._last_git_snapshot = event.snapshot
        tracker = getattr(self._svc_watchers, "_workspace_tracker", None)
        if tracker is None:
            return
        if event.poll_elapsed_ms is not None and self._workspace_poll_perf_alarm is not None:
            self._workspace_poll_perf_alarm.observe(
                event.poll_elapsed_ms,
                detail=f"entries={len(event.snapshot.entries)}",
            )
        _t0 = _t.perf_counter()
        tracker.apply_snapshot(event.snapshot)
        ov_visible = False  # H-AL-2: sentinel before try to avoid 'ov' in locals() pattern
        try:
            ov = self.query_one(WorkspaceOverlay)
            if ov.has_class("--visible"):
                ov_visible = True
                ov.refresh_data(tracker, event.snapshot)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        apply_ms = (_t.perf_counter() - _t0) * 1000.0
        if self._workspace_apply_perf_alarm is not None:
            self._workspace_apply_perf_alarm.observe(
                apply_ms,
                detail=f"entries={len(event.snapshot.entries)} overlay_visible={ov_visible}",
            )
        if not self._workspace_hint_shown and tracker.entries():
            self._workspace_hint_shown = True
            self._flash_hint("w  workspace changes", 3.0)
        if self._svc_watchers._git_poll_retrigger and self._svc_watchers._workspace_polling_desired():
            self._svc_watchers._git_poll_retrigger = False
            self._svc_watchers._trigger_git_poll()
        else:
            self._svc_watchers._git_poll_retrigger = False

    # ---------------------------------------------------------------------------
    # MCP registry handlers (v4 P1 — sub-spec B §5.3)
    # ---------------------------------------------------------------------------

    def on_mcp_server_registered(self, msg: MCPServerRegistered) -> None:
        """Consume MCPServerRegistered: update tool registry."""
        kw: dict = {"icon_ascii": msg.icon_ascii}
        if msg.icon_nf:
            kw["icon_nf"] = msg.icon_nf
        try:
            register_mcp_server(msg.server, **kw)
        except ValueError:  # il-ex-1-exempt: optional parse of MCP server metadata; fallback returns early, server not registered, tools loop skipped
            logger.warning("register_mcp_server failed for %r", msg.server)
            return
        for tool_meta in msg.tools:
            try:
                register_tool(
                    ToolSpec.from_mcp_meta(tool_meta, server=msg.server),
                    overwrite=True,
                )
            except Exception:  # il-ex-1-exempt: safe to skip Exception on register_tool; malformed MCP tool spec skipped, remaining tools in loop still registered
                logger.debug("Failed to register MCP tool %r from %r", tool_meta.get("name"), msg.server)

    def on_mcp_server_disconnected(self, msg: MCPServerDisconnected) -> None:
        """Consume MCPServerDisconnected: specs stay — panels may still be on screen."""
        pass  # deliberate no-op; MCPServerRegistry entry stays for in-flight renders

    def action_toggle_workspace(self) -> None:
        self._svc_watchers.toggle_workspace()

    def _sync_workspace_polling_state(self) -> None:
        self._svc_watchers._sync_workspace_polling_state()

    def action_dismiss_all_error_banners(self) -> None:
        """E5: query all .error-banner widgets in the screen and remove each."""
        try:
            banners = list(self.screen.query(".error-banner"))
            for banner in banners:
                try:
                    banner.remove()
                except Exception:  # il-ex-1-exempt: safe to skip Exception on banner.remove(); widget already detached, remaining banners still removed in loop
                    pass
        except Exception:  # il-ex-1-exempt: safe to skip Exception on screen.query(".error-banner"); screen detached during dismiss, no banners to clear
            pass

    # --- InlineImageBar handlers ---

    def on_image_mounted(self, event: Any) -> None:
        """Bubble from StreamingToolBlock.ImageMounted → add thumbnail to InlineImageBar."""  # il-glyph-exempt: pre-DSR literal
        try:
            self.query_one(InlineImageBar).add_image(event.path)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    async def on_inline_image_bar_thumbnail_clicked(self, event: Any) -> None:
        """Scroll OutputPanel to the InlineImage matching the clicked thumbnail."""
        from hermes_cli.tui.widgets import InlineImage
        for widget in self.query(InlineImage):
            if getattr(widget, "_src_path", "") == event.path:
                try:
                    self.query_one(OutputPanel).scroll_to_widget(widget, animate=True)
                except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                    pass
                break

    def _mount_inline_media_widget(self, kind: str, url: str) -> None:
        """Mount inline media (image / youtube / video / audio) in output panel.

        Event-loop only. Image kind bypasses the media_player enabled-config gate
        (images are governed by display.inline_images / kitty_graphics caps).
        """
        from hermes_cli.tui.widgets import InlineImage, InlineMediaWidget
        output = self.query_one(OutputPanel)
        self._svc_transcript.capture_media(kind, url)
        anchor = output._live_anchor()
        if anchor is None:
            _log.debug("inline media mount: no live anchor available; skipping")
            return
        if kind == "image":
            try:
                output.mount(InlineImage(image=url, max_rows=24), before=anchor)
            except Exception:
                _log.warning("inline image mount failed: path=%s", url, exc_info=True)
            return
        from hermes_cli.tui.media_player import _inline_media_config
        cfg = _inline_media_config()
        if not cfg.enabled:
            return
        output.mount(InlineMediaWidget(url=url, kind=kind), before=anchor)

    # IO methods extracted → _app_io.py

    # Spinner + hint bar methods extracted → _app_spinner.py

    # --- User message echo ---

    def echo_user_message(self, text: str, images: int = 0, *, submitted_text: str | None = None, attachments=None) -> None:
        """Mount a UserMessagePanel showing the user's submitted message.

        Called from the agent thread via ``call_from_thread`` before
        ``agent_running`` is set to True (which creates the new MessagePanel).
        """
        # CORE-3: split query and render exceptions so neither silently drops the message
        try:
            panel = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: output panel not yet mounted; echo safely dropped
            _log.warning("echo_user_message: output panel not mounted; echo dropped")
            return
        try:
            # D4: remove empty-state hint (if present from /clear) before mounting user message
            for hint in panel.query(".--empty-state-hint"):
                try:
                    hint.remove()
                except Exception:  # il-ex-1-exempt: safe to skip Exception removing empty-state hint; widget already detached, UserMessagePanel still mounts below
                    pass
            ump = self._svc_transcript.construct_shell("user", UserMessagePanel, "", images=images) if self._svc_transcript.enabled else UserMessagePanel(text, images=images)
            self._svc_transcript.echo_user(submitted_text if submitted_text is not None else text, ump, attachments)
            logger.debug(
                "echo_user_message: mounting UMP (children_before=%d)", len(panel.children)
            )
            anchor = panel._live_anchor()
            if anchor is not None:
                panel.mount(ump, before=anchor)
            else:
                panel.mount(ump)
            # Always scroll to show the user's own message regardless of scroll
            # position — the user just submitted, they expect to see the exchange.
            # Re-engage auto-scroll for the upcoming assistant response.
            panel._user_scrolled_up = False
            self.call_after_refresh(panel.scroll_end, animate=False)
        except Exception:
            _log.exception("echo_user_message render failed")
            self.feedback.flash("hint-bar", "Message rendered to log only; see hermes.log")

    def _resolve_user_emoji(self, text: str, panel: "UserMessagePanel") -> None:
        """Mount custom emoji images for :name: tokens found in the user's message.

        Runs on the event-loop thread (called directly from echo_user_message).
        """
        # User echo is a lightweight transcript row, not rich response prose.
        # Mounting image widgets into it after first paint can perturb turn
        # layout and visually corrupt adjacent status lines. Keep raw :name:
        # text in the echo panel; custom emoji remain enabled in assistant
        # responses where the richer layout path is designed for it.
        return

    # Hint phase + drawbraille methods extracted → _app_spinner.py

    def watch_yolo_mode(self, old: bool, value: bool) -> None:
        """Update #input-chevron CSS class to reflect yolo state."""
        if self._unmounting:
            return
        try:
            chevron = self.query_one("#input-chevron", Static)
            if value:
                chevron.add_class("--yolo-active")
            else:
                chevron.remove_class("--yolo-active")
        except Exception:  # il-ex-1-exempt: safe to skip Exception querying #input-chevron; widget not yet mounted, class toggle skipped, flash still fires below
            pass
        # E5: flash confirmation — skip initial reactive fire (old == value at init)
        if old == value:
            return
        msg = "YOLO mode ON — auto-approving all tool calls" if value else "YOLO mode OFF"
        self._flash_hint(msg, 2.0)

    def can_start_turn(self) -> bool:
        """L-R2: False while a runtime tool retry shares the agent."""
        return not self._svc_tools._retry_inflight

    def watch_agent_running(self, value: bool) -> None:
        if self._unmounting:
            return
        # A1: coarse phase transition on turn start/end
        self.status_phase = _Phase.REASONING if value else _Phase.IDLE
        self._svc_spinner.drawbraille_show_hide(value)
        if value:
            # Signal thinking when agent starts
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
                self.query_one(_DO).signal("thinking")
            except Exception:  # il-ex-1-exempt: safe to skip Exception on DrawbrailleOverlay signal("thinking"); overlay detached or import failed, animation skipped
                pass
            self._svc_commands.update_anim_hint()
            self._svc_spinner.set_chevron_phase("--phase-stream")
            self._svc_spinner.set_hint_phase("stream")
            try:
                output = self.query_one(OutputPanel)
                output.reset_turn_capture()
                try:
                    from hermes_cli.tui.widgets.message_panel import ThinkingWidget as _TW
                    output.query_one(_TW).activate()
                except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                    pass
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            self._sync_workspace_polling_state()
            # RX4: lifecycle hooks for turn start
            self.hooks.fire("on_turn_start")
        else:
            # Signal complete when agent stops
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
                self.query_one(_DO).signal("complete")
            except Exception:  # il-ex-1-exempt: safe to skip Exception on DrawbrailleOverlay signal("complete") at turn end; overlay detached, animation skipped
                pass
            self._svc_commands.update_anim_hint()
            self._sync_workspace_polling_state()
            # Safety net: flush live buffer + stop all per-turn timers.
            # flush_output() is never called from cli.py so the None sentinel
            # that drives flush_live() via _consume_output never arrives.
            # flush_live() handles: (1) ThinkingWidget.deactivate(),
            # (2) LiveLineWidget.flush() → stops blink timer + resets
            #     _blink_visible, (3) commits any partial _buf to MessagePanel.
            try:
                output = self.query_one(OutputPanel)
                output.flush_live()
                # Evict old turns at idle to prevent compositor cache thrash
                # (Textual LRU maxsize=16 can't cope with 300+ children).
                output.evict_old_turns()
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            # H-AS-5: send abort sentinel so the consumer resets _first_chunk_in_turn.
            # Without this, an aborted turn (no normal None sentinel) leaves the flag
            # False, causing the next turn's on_streaming_start to never fire.
            self._svc_io._handle_turn_abort()
            # v2 heat injection: signal turn complete
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
                ov = self.query_one(DrawbrailleOverlay)
                ov.signal("complete")
            except Exception:  # il-ex-1-exempt: safe to skip Exception on DrawbrailleOverlay v2 heat signal("complete"); overlay absent or detached, animation optional
                pass
            # Rebuild unified browse anchor list now that all blocks are mounted
            if self.browse_mode:
                self._svc_browse.rebuild_browse_anchors()
            # Live-refresh history search index if overlay is open
            try:
                hs = self.query_one(HistorySearchOverlay)
                if hs.has_class("--visible"):
                    hs.post_message(HistorySearchOverlay.TurnCompleted())
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
            # RX4: fire lifecycle hooks for turn end
            self.hooks.fire("on_turn_end_any")
            if getattr(self, "status_error", ""):
                self.hooks.fire("on_turn_end_error")
            else:
                self.hooks.fire("on_turn_end_success")
            _interrupt_src = getattr(self, "_interrupt_source", None)
            if _interrupt_src is not None:
                self.hooks.fire("on_interrupt", source=_interrupt_src)
                self._interrupt_source = None

        # --- nameplate ---
        try:
            np = self.query_one("#nameplate", AssistantNameplate)
            if value:
                np.transition_to_active(label=self.spinner_label or "● thinking")  # il-glyph-exempt: pre-DSR literal
            else:
                np.transition_to_idle()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

        # --- undo safety guard ---
        if value and self.undo_state is not None:
            # Agent started while undo overlay was open — auto-cancel for safety
            self.undo_state = None
            self._pending_undo_panel = None
            self._flash_hint("Agent started, undo cancelled", 2.0, level=_FLASH_WARN)

        try:
            widget = self.query_one("#input-area")
            # Input stays enabled when agent is running — user can submit
            # to interrupt + send new message.  Only overlays disable input.
            if not value:
                if hasattr(widget, "spinner_text"):
                    widget.spinner_text = ""
                # Restore input visibility (safety guard) and clear spinner placeholder
                widget.display = True
                try:
                    self.query_one("#spinner-overlay", Static).display = False
                except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                    pass
                # Clear the HintBar spinner when the agent stops.
                # E3 fix: FeedbackService.on_agent_idle() leaves active flashes
                # untouched and only calls restore() when no flash is active.
                self.feedback.on_agent_idle()
                # GAP-17: restore focus so the user can type immediately without clicking
                self.call_after_refresh(widget.focus)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        # New turn starting — create a new MessagePanel with the last user input
        if value:
            try:
                output = self.query_one(OutputPanel)
                # Migrate any setext/table lookahead content buffered in the
                # previous panel's engine to the new panel.
                #
                # Race: the agent starts streaming before watch_agent_running(True)
                # fires on the event loop.  The first response line (e.g. "Wake up
                # Neo") may arrive via _commit_lines() while current_message is
                # still the old (startup/previous-turn) panel, causing it to be
                # held in that panel's _block_buf._pending.  When new_message()
                # creates the new panel, the old panel is never flushed again →
                # content disappears.
                #
                # Fix: steal _pending from the old engine and re-process it
                # through the new engine after new_message(), so the content
                # lands in the correct panel rather than being flushed to the
                # wrong one or lost.
                prev_msg = output.current_message
                stolen_pending: str | None = None
                stolen_partial: str | None = None
                if prev_msg is not None:
                    prev_engine = getattr(prev_msg, "_response_engine", None)
                    if prev_engine is not None:
                        try:
                            p = prev_engine._block_buf._pending
                            if p:  # non-None and non-empty string
                                prev_engine._block_buf._pending = None
                                stolen_pending = p
                            elif p is not None:
                                # empty string sentinel — just clear it
                                prev_engine._block_buf._pending = None
                        except Exception:  # il-ex-1-exempt: safe to skip Exception accessing prev_engine._block_buf._pending; attribute absent on engine variant, stolen_pending stays None
                            pass
                        try:
                            # Also steal any partial chunk (no \n yet) buffered by feed()
                            frag = prev_engine._partial
                            if frag:
                                prev_engine._partial = ""
                                stolen_partial = frag
                        except Exception:  # il-ex-1-exempt: safe to skip Exception accessing prev_engine._partial; attribute absent, stolen_partial stays None, no content lost
                            pass
                new_msg = output.new_message(user_text=self._last_user_input)
                # Engine isn't ready yet (on_mount fires next cycle); use
                # _carry_pending/_carry_partial so on_mount processes them once engine exists.
                if stolen_pending and new_msg is not None:
                    new_msg._carry_pending = stolen_pending
                if stolen_partial and new_msg is not None:
                    new_msg._carry_partial = stolen_partial
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass
        # Recompute hint phase when agent stops
        if not value:
            self._svc_spinner.set_hint_phase(self._svc_spinner.compute_hint_phase())

    def _osc_progress_update(self, running: bool) -> None:
        """Emit OSC 9;4 sequence when config flag is set."""
        try:
            from hermes_cli.tui.osc_progress import osc_progress_start, osc_progress_end
            cfg = getattr(self.cli, "_cfg", {}) if self.cli else {}
            if (cfg.get("display", {}) if isinstance(cfg, dict) else {}).get("osc_progress", True):
                if running:
                    osc_progress_start()
                else:
                    osc_progress_end()
        except Exception:  # il-ex-1-exempt: safe to skip Exception from osc_progress_start/end; OSC sequence write failed, progress indicator silently skipped
            pass

    # ── RX4: lifecycle hook registry + callbacks ──────────────────────────────

    def _register_lifecycle_hooks(self) -> None:
        """Register cleanup callbacks on agent lifecycle transitions (RX4).

        A-6: each service registers its own hooks via wire_hooks(); app.py only
        handles hooks that must reference app-level methods directly.
        """
        h = self.hooks
        # M-AL-4: drive from registry instead of hardcoded tuple — new services are covered automatically.
        for _svc in self._service_registry.values():
            if hasattr(_svc, "wire_hooks"):
                _svc.wire_hooks(h)
        # ── on_streaming_start / on_streaming_end (app-level; no service home) ──
        h.register("on_streaming_start", self._on_streaming_start, owner=self, priority=100, name="streaming_start")
        h.register("on_streaming_end", self._on_streaming_end, owner=self, priority=100, name="streaming_end")
        # M-AS-8: removed redundant on_turn_end_any safety registration.
        self._lifecycle_hooks_wired = True
        # The _TURN_ABORT_SENTINEL path added in AUD-C (H-AS-5) guarantees
        # on_streaming_end fires reliably even on aborted turns.

    # ------------------------------------------------------------------
    # TH-1/TH-2: hallucination-while-dead detection + banner lifecycle
    # ------------------------------------------------------------------

    def is_talking_while_dead(self) -> bool:
        if self.turn_tokens_out < _TWD_TOKEN_THRESHOLD:
            return False
        stalled = [
            b for b in self._active_streaming_blocks.values()
            if b.is_stalled_zero_byte  # type: ignore[union-attr]
        ]
        return len(stalled) >= _TWD_STALL_COUNT_THRESHOLD

    def watch_turn_tokens_out(self, value: int) -> None:
        if self._unmounting:
            return
        try:
            if (
                not self._banner_dismissed_this_turn
                and self._turn_warning_banner is None
                and self.is_talking_while_dead()
            ):
                self._show_turn_warning_banner()
            elif (
                self._turn_warning_banner is not None
                and not self.is_talking_while_dead()
            ):
                # Conditions resolved mid-turn. Does not set _banner_dismissed_this_turn
                # so the banner can re-appear if stall count rises to ≥2 again. Note: this
                # branch only fires when a subsequent LLM token triggers the watcher;
                # if no more tokens arrive, turn-end handler cleans up instead.
                self._dismiss_turn_warning_banner(byte_arrival=False)
        except Exception:
            _log.exception("watch_turn_tokens_out: banner check failed")

    def _show_turn_warning_banner(self) -> None:
        try:
            op = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        banner = TurnWarningBanner()
        if op.mount_turn_warning_banner(banner):
            self._turn_warning_banner = banner

    def _dismiss_turn_warning_banner(self, *, byte_arrival: bool = False) -> None:
        if byte_arrival:
            self._banner_dismissed_this_turn = True  # permanent debounce for this turn
        banner = self._turn_warning_banner
        if banner is None:
            return
        try:
            banner.remove()
        except Exception:
            logger.debug("turn warning banner already detached", exc_info=True)
        finally:
            self._turn_warning_banner = None

    # ------------------------------------------------------------------
    # TLW-1: guardrail-warning banner lifecycle
    # ------------------------------------------------------------------

    def show_guardrail_banner(self, warning: "Any") -> None:
        """Mount a TurnWarningBanner for a guardrail decision. Called via call_from_thread."""
        from hermes_cli.tui.guardrail_signal import ToolGuardrailWarning
        if not isinstance(warning, ToolGuardrailWarning):
            return
        key = (warning.code, warning.tool_call_id)
        if key in self._emitted_guardrail_keys:
            # Coalesce: update existing banner text
            existing = self._guardrail_banners.get(key)
            if existing is not None:
                body = _guardrail_body(warning)
                title = _guardrail_title(warning)
                existing.update(f"⚠ {title} — {body}")  # il-glyph-exempt: pre-DSR literal
            return
        try:
            op = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        title = _guardrail_title(warning)
        body = _guardrail_body(warning)
        banner = TurnWarningBanner(title=title, body=body)
        if op.mount_turn_warning_banner(banner):
            self._guardrail_banners[key] = banner
            self._emitted_guardrail_keys.add(key)

    def _on_streaming_start(self, **_: object) -> None:
        """S0-D: mark that assistant tokens are actively flowing."""
        self.status_streaming = True
        # The OS titlebar spinner is owned by the cli.py spinner thread
        # (display.title_spinner_style); Textual never emits OSC titles.

    def _on_streaming_end(self, **_: object) -> None:
        """S0-D: clear streaming flag when tokens stop (or turn ends)."""
        self.status_streaming = False

    def action_debug_hooks_snapshot(self) -> None:
        """Log lifecycle hook registrations for debugging (F12)."""
        snap = self.hooks.snapshot()
        lines = ["=== AgentLifecycleHooks snapshot ==="]
        for transition, names in sorted(snap.items()):
            lines.append(f"  {transition}: {', '.join(names)}")
        self.log.info("\n".join(lines))
        self._flash_hint("Hooks snapshot logged", 2.0)

    # ── End RX4 ───────────────────────────────────────────────────────────────

    def _maybe_notify(self) -> None:
        """Fire desktop notification when turn exceeds threshold."""
        try:
            cfg = getattr(self.cli, "_cfg", {}) if self.cli else {}
            display = (cfg.get("display", {}) if isinstance(cfg, dict) else {})
            if not display.get("desktop_notify", False):
                return
            import time as _time2
            elapsed = _time2.monotonic() - getattr(self, "_turn_start_time", 0.0)
            min_s = float(display.get("notify_min_seconds", 10.0))
            if elapsed < min_s:
                return
            # F4: skip notification when user is actively watching the TUI
            # (last keypress < 5 s ago means they are present)
            since_key = _time2.monotonic() - getattr(self, "_last_keypress_time", 0.0)
            if since_key < 5.0:
                return
            from hermes_cli.tui.desktop_notify import notify as _notify
            body = (getattr(self, "_last_assistant_text", "") or "").strip()
            if body:
                body = body.splitlines()[0][:120]
            else:
                body = "Task complete"
            _notify(
                "Hermes",
                body,
                caller=self,
                sound=bool(display.get("notify_sound", False)),
                sound_name=str(display.get("notify_sound_name", "Glass")),
            )
        except Exception:  # il-ex-1-exempt: safe to skip Exception from desktop notify; ImportError or OSError, notification silently dropped, turn continues
            pass

    def _refresh_live_response_metrics(self) -> None:
        """Refresh current message header while a streamed response is active."""
        if not self._response_metrics_active:
            return
        try:
            output = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        msg = output.current_message
        if msg is None:
            return
        wall_start = self._response_wall_start_time
        if wall_start is None:
            return
        now = _time.monotonic()
        elapsed = max(0.0, now - wall_start)
        window_s = 2.0
        while self._response_token_window and now - self._response_token_window[0][0] > window_s:
            self._response_token_window.popleft()
        live_tok_s: float | None = None
        if self._response_token_window:
            token_sum = sum(tokens for _, tokens in self._response_token_window)
            # Floor span at 0.2s to prevent initial spike from tiny windows
            span = max(now - self._response_token_window[0][0], 0.2)
            live_tok_s = token_sum / span
        msg.set_response_metrics(tok_s=live_tok_s, elapsed_s=elapsed, streaming=True)

    def mark_response_stream_started(self) -> None:
        """Start live response timing for current assistant turn."""
        if not self._response_metrics_active:
            self._response_metrics_active = True
            self._response_wall_start_time = _time.monotonic()
            self._response_token_window.clear()
            self.hooks.fire("on_streaming_start")
        if self._response_segment_start_time is None:
            self._response_segment_start_time = _time.monotonic()
        self._refresh_live_response_metrics()

    # Reasoning forwarders — cli.py calls these on the app instance directly
    # (predates the ToolRenderingService split). Restoring the forwarders is
    # cheaper than fixing all 7 cli.py callsites and matches the API contract
    # cli.py was written against.
    def open_reasoning(self, title: str = "Reasoning") -> None:
        self._svc_tools.open_reasoning(title)

    def append_reasoning(self, delta: str) -> None:
        self._svc_tools.append_reasoning(delta)

    def close_reasoning(self) -> None:
        self._svc_tools.close_reasoning()

    # Tool-call forwarders — same restoration pattern as the reasoning forwarders
    # above. cli.py calls these on the app instance (predates the
    # ToolRenderingService split); missing forwarders raise AttributeError inside
    # call_from_thread and silently drop tool/response/reasoning rendering for
    # the whole turn.
    def start_tool_call(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.start_tool_call(*args, **kwargs)

    def complete_tool_call(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.complete_tool_call(*args, **kwargs)


    def append_tool_output(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.append_tool_output(*args, **kwargs)

    def open_tool_generation(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.open_tool_generation(*args, **kwargs)

    def append_generation_args_delta(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.append_generation_args_delta(*args, **kwargs)

    def remove_streaming_tool_block(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.remove_streaming_tool_block(*args, **kwargs)

    def mark_tool_awaiting_approval(self, tool_id: "str | None", value: bool) -> None:
        """APV-C-1: Propagate approval-pending state to the named tool block."""
        self._svc_tools.mark_awaiting_user_input(tool_id, value)

    def mark_tool_denied(self, tool_id: "str | None") -> None:
        """APV-DM-1: Mark tool as denied; clears awaiting_user_input atomically."""
        self._svc_tools.mark_tool_denied(tool_id)

    def set_plan_batch(self, *args: Any, **kwargs: Any) -> None:
        self._svc_tools.set_plan_batch(*args, **kwargs)

    def mark_response_stream_delta(self, text: str) -> None:
        """Record streamed response text for rolling live tok/s."""
        if self._response_segment_start_time is None or not text:
            return
        from agent.model_metadata import estimate_tokens_rough
        est_tokens = estimate_tokens_rough(text)
        if est_tokens <= 0:
            return
        self._response_token_window.append((_time.monotonic(), est_tokens))
        # v2 heat injection: bump heat on each streaming token chunk
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
            ov = self.query_one(DrawbrailleOverlay)
            ov.signal("token")
        except Exception:  # il-ex-1-exempt: safe to skip Exception on DrawbrailleOverlay signal("token"); overlay detached or unavailable, heat animation skipped this chunk
            pass
        self._refresh_live_response_metrics()

    def pause_response_stream(self) -> None:
        """Pause live message timing while agent waits on tool execution."""
        self._response_segment_start_time = None
        # Don't clear token_window — preserves recent tok/s for display

    def finalize_response_metrics(self, tok_s: float, elapsed_s: float) -> None:
        """Freeze tok/s + elapsed on current assistant message header."""
        self.pause_response_stream()
        self._response_metrics_active = False
        self._response_wall_start_time = None
        self._response_token_window.clear()
        self.hooks.fire("on_streaming_end")
        try:
            output = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        msg = output.current_message
        if msg is None:
            return
        msg.set_response_metrics(tok_s=tok_s, elapsed_s=elapsed_s, streaming=False)

    def watch_spinner_label(self, value: str) -> None:
        """Reset per-tool elapsed timer and extract active file path."""
        if self._unmounting:
            return
        self._tool_start_time = _time.monotonic() if value else 0.0
        if value and isinstance(value, str):
            # Labels are already prefix-stripped by _build_hint_text.
            # Split on "(" (args form) and " · " (elapsed-time form) to isolate tool name.
            tool_name = value.split("(")[0].split(" · ")[0].strip()
            if tool_name in _FILE_TOOLS:
                m = _PATH_EXTRACT_RE.search(value)
                self.status_active_file = m.group(1) if m else ""
                self._svc_spinner.set_chevron_phase("--phase-file")
                self._svc_spinner.set_hint_phase("file")
            elif tool_name in _SHELL_TOOLS:
                self.status_active_file = ""
                self.status_active_file_offscreen = False  # S1-B
                self._svc_spinner.set_chevron_phase("--phase-shell")
                self._svc_spinner.set_hint_phase("stream")
            else:
                self.status_active_file = ""
                self.status_active_file_offscreen = False  # S1-B
                self._svc_spinner.set_chevron_phase("--phase-stream")
                self._svc_spinner.set_hint_phase("stream")
        else:
            self.status_active_file = ""
            self.status_active_file_offscreen = False  # S1-B
            if self.agent_running:
                self._svc_spinner.set_chevron_phase("--phase-stream")
        # nameplate: glitch + label update on non-empty spinner_label
        if value:
            try:
                np = self.query_one("#nameplate", AssistantNameplate)
                np.glitch()
                np.set_active_label(f"{GLYPH_CHEVRON} {value[:16]}")
            except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
                pass

    @property
    def choice_overlay_active(self) -> bool:
        """True when an interactive choice overlay (clarify/approval) is up.

        Used by HermesInput._update_autocomplete to suppress completion while
        the user is answering an approval prompt.
        """
        return self.clarify_state is not None or self.approval_state is not None

    def _hide_completion_overlay_if_present(self) -> None:
        """Hide the completion overlay when a choice overlay activates."""
        try:
            from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
            self.query_one(_CO).remove_class("--visible")
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def action_open_history_search(self) -> None:
        """Open (or close) the history search overlay."""
        from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
        try:
            if self.query_one(_CO).has_class("--visible"):
                return
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            hs = self.query_one(HistorySearchOverlay)
            if hs.has_class("--visible"):
                hs.action_dismiss()
            else:
                hs.open_search()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def action_show_commands(self) -> None:
        """F3: Show the slash commands reference overlay."""
        try:
            self.query_one(CommandsOverlay).show_overlay()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def action_show_errors(self) -> None:
        """WIRE-12: open ErrorDetailModal when last flash is ERROR."""
        from hermes_cli.tui._wire12_helpers import open_error_detail_if_error as _f
        _f(self)

    def action_show_toast(self, message: str, severity: str = "warning") -> None:
        """Surface a user-visible toast via the hint bar. Called via call_from_thread."""
        level = _FLASH_ERROR if severity == "error" else _FLASH_WARN
        self._flash_hint(message, 3.0, level=level)

    def action_show_help(self) -> None:
        """Toggle the canonical help overlay (HelpOverlay) — WIRE-9."""
        try:
            overlay = self.query_one(HelpOverlay)
            if overlay.has_class("--visible"):
                overlay.dismiss_overlay()
            else:
                # No dismiss_all_info_overlays() call — the --visible guard
                # above ensures HelpOverlay is closed at this point; HelpOverlay
                # is in the floating-panel dismissal set (_dismiss_floating_panels),
                # so calling dismiss_all_info_overlays() here would
                # dismiss-then-reshow racily. (spec MED-1 pass-3.)
                overlay.show_overlay()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def show_model_switch_result(self, new_model: str) -> None:
        """C3: Flash confirmation when model switch completes. Call via call_from_thread."""
        self._flash_hint(f"Model: {new_model}", 2.0)

    def action_show_usage(self) -> None:
        """C5: Show the usage/cost overlay (F2 key)."""
        # DA-E C1: use canonical dismiss path (was undefined _dismiss_all_info_overlays).
        # DA-E C2: route through overlay's show_overlay(), not raw add_class("--visible").
        self._svc_context.dismiss_all_info_overlays()
        try:
            ov = self.query_one(UsageOverlay)
            agent = getattr(self.cli, "agent", None) if self.cli else None
            if agent is None:
                agent = self.cli
            if agent is not None:
                ov.refresh_data(agent)
            ov.show_overlay()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def action_jump_turn_prev(self) -> None:
        """Jump to the previous TURN_START anchor. No-op while agent is running."""
        if self.agent_running:
            self._flash_hint("Navigation paused while agent is running", 1.5)
            return
        self._svc_browse.jump_anchor(-1, BrowseAnchorType.TURN_START)


    def action_jump_turn_next(self) -> None:
        """Jump to the next TURN_START anchor. No-op while agent is running."""
        if self.agent_running:
            self._flash_hint("Navigation paused while agent is running", 1.5)
            return
        self._svc_browse.jump_anchor(+1, BrowseAnchorType.TURN_START)


    def action_focus_output(self) -> None:
        """o: move focus to OutputPanel."""
        try:
            self.query_one(OutputPanel).focus()
        except Exception:  # il-ex-1-exempt: safe to skip Exception from OutputPanel focus; widget not yet mounted, focus action silently dropped
            pass

    def action_focus_input_from_output(self) -> None:
        """i: move focus back to HermesInput from output area.

        Blocked when a focus-capturing modal is active — redirecting focus to
        the input while an interrupt/skill-picker is covering it would confuse
        the user.  The modal's focus guard in HermesInput.on_focus would
        immediately bounce it back anyway, but we guard early for clarity.
        """
        if self.has_focus_capturing_modal():
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput
            self.query_one(HermesInput).focus()
        except Exception:  # il-ex-1-exempt: safe to skip Exception from HermesInput focus; widget not yet mounted, focus action silently dropped
            pass

    def action_toggle_density(self) -> None:
        """Toggle compact / normal density mode."""
        if self._compact_manual is None or not self.compact:
            self._compact_manual = True
            self.compact = True
            self._flash_hint("Compact ON  (/density to toggle)", 1.5)
        else:
            self._compact_manual = None  # restore auto
            w, h = self.size.width, self.size.height
            self.compact = w <= 120 or h <= 30
            self._flash_hint("Compact auto", 1.5)

    def action_enable_auto_mini(self) -> None:
        """E2: /density auto-mini — enable opt-in mini-mode (height:1 stub for trivial SHELL calls)."""
        try:
            cfg = getattr(self.cli, "_cfg", None) or {}
            if isinstance(cfg, dict):
                cfg.setdefault("display", {})["auto_mini_mode"] = True
        except Exception:  # il-ex-1-exempt: safe to skip Exception reading cli._cfg; AttributeError on None cli, auto_mini_mode flag not persisted but flash still fires
            pass
        self._flash_hint("Auto-mini ON  (this session only — /density full to disable)", 2.0)

    def _disable_auto_mini(self) -> None:
        """E2: Disable auto-mini mode (called by /density full or /density compact)."""
        try:
            cfg = getattr(self.cli, "_cfg", None) or {}
            if isinstance(cfg, dict):
                cfg.setdefault("display", {})["auto_mini_mode"] = False
            # Remove --minified from any existing panels
            from hermes_cli.tui.tool_panel import ToolPanel
            for panel in self.query(ToolPanel):
                panel.remove_class("--minified")
        except Exception:  # il-ex-1-exempt: safe to skip Exception disabling auto-mini; AttributeError on None cli or NoMatches on ToolPanel query, minified class left in place
            pass

    def _dismiss_floating_panels(self) -> None:
        """Dismiss HistorySearchOverlay and KeymapOverlay (P0-B stacking).

        Called whenever an agent-triggered overlay becomes active so that the
        reference/navigation panels do not compete for screen space.
        """
        try:
            hs = self.query_one(HistorySearchOverlay)
            if hs.has_class("--visible"):
                hs.action_dismiss()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            ko = self.query_one(KeymapOverlay)
            if ko.has_class("--visible"):
                ko.dismiss_overlay()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        try:
            ho = self.query_one(HelpOverlay)
            if ho.has_class("--visible"):
                ho.dismiss_overlay()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def handle_session_resume(self, session_id: str, session_title: str, turn_count: int) -> None:
        """Clear OutputPanel and show resumed-session banner. Event-loop only."""
        try:
            panel = self.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        # Keep the permanent suffix (scroll badge, #live-line, #thinking): printed
        # output (recap, status lines) and later turns need them.
        from hermes_cli.tui.widgets import LiveLineWidget, OutputPanelScrollBadge, ThinkingWidget
        keep = (OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget)
        for child in list(panel.children):
            if not isinstance(child, keep):
                child.remove()
        banner = _SessionResumedBanner(session_title or session_id[-8:], turn_count)
        panel.mount(banner, before=panel._live_anchor())
        self.session_label = session_title or session_id[-8:]
        self._auto_title_done = False
        # D3: reset browse anchor state so old indices do not point to removed widgets
        self._svc_browse.reset_for_session_resume()
        self._browse_total = 0
        try:
            from hermes_cli.tui.input.widget import HermesInput
            self.query_one(HermesInput).focus()
        except (NoMatches, ImportError):  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        # RX4: let services reset per-session state on resume
        self.hooks.fire("on_session_resume", session_id=session_id, turn_count=turn_count)

        # --- Input/size/compaction/voice/image/file-drop watchers: in _app_watchers.py ---

        # --- Reasoning panel helpers (called via call_from_thread) ---

    # --- Tool rendering: in _app_tool_rendering.py ---


    # --- Browse mode: in _app_browse.py ---

        # --- Theme / skin system ---

    # --- Theme/skin/slash/flash: in _app_theme.py ---

    # --- Context menu + clipboard: in _app_context_menu.py ---

    
    # --- TUI commands + anim + undo/retry: in _app_commands.py ---

    # --- Key handler + input submission: in _app_key_handler.py ---

    # --- R2 pane layout actions ---

    def action_focus_left_pane(self) -> None:
        """F5: focus left pane."""
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            from hermes_cli.tui.pane_manager import PaneId
            self._pane_manager.focus_pane_widget(PaneId.LEFT, self)

    def action_focus_center_pane(self) -> None:
        """F6: focus center pane."""
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            from hermes_cli.tui.pane_manager import PaneId
            self._pane_manager.focus_pane_widget(PaneId.CENTER, self)

    def action_focus_right_pane(self) -> None:
        """F7: focus right pane."""
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            from hermes_cli.tui.pane_manager import PaneId
            self._pane_manager.focus_pane_widget(PaneId.RIGHT, self)

    def action_cycle_pane_forward(self) -> None:
        """F9: cycle focus to next visible pane."""
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            next_pane = self._pane_manager.next_visible_pane(reverse=False)
            self._pane_manager.focus_pane_widget(next_pane, self)

    def action_cycle_pane_backward(self) -> None:
        """Shift+F9: cycle focus to previous visible pane."""
        if getattr(self, "_pane_manager", None) and self._pane_manager.enabled:
            prev_pane = self._pane_manager.next_visible_pane(reverse=True)
            self._pane_manager.focus_pane_widget(prev_pane, self)

    def action_collapse_left_pane(self) -> None:
        """Ctrl+[ / Alt+[: toggle left pane collapsed."""
        if not (getattr(self, "_pane_manager", None) and self._pane_manager.enabled):
            return
        self._pane_manager.toggle_left_collapsed()
        self._pane_manager._apply_layout(self)

    def action_collapse_right_pane(self) -> None:
        """Ctrl+] / Alt+]: toggle right pane collapsed."""
        if not (getattr(self, "_pane_manager", None) and self._pane_manager.enabled):
            return
        self._pane_manager.toggle_right_collapsed()
        self._pane_manager._apply_layout(self)

    def action_toggle_center_split(self) -> None:
        """Ctrl+\\: toggle center-pane split between output and stub."""
        if not (getattr(self, "_pane_manager", None) and self._pane_manager.enabled):
            return
        self._pane_manager.toggle_center_split()
        self._pane_manager.apply_center_split(self)

    # ── Adapter forwarders (R4 Phase 4 — mixin logic now in services/) ──────

    # --- from _app_io.py ---

    @work(exclusive=True)
    async def _consume_output(self) -> None:
        """Async worker — delegates body to IOService.consume_output."""
        await self._svc_io.consume_output()

    @work
    async def _play_effects(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
    ) -> None:
        """Suspend Textual, run a TTE animation, then resume."""
        await self._svc_io.play_effects_async(effect_name, text, params)

    # --- from _app_spinner.py ---

    def watch_fps_hud_visible(self, value: bool) -> None:
        if self._unmounting:
            return
        self._svc_spinner.on_fps_hud_visible(value)

    def action_toggle_fps_hud(self) -> None:
        self.fps_hud_visible = not self.fps_hud_visible

    # --- from _app_browse.py ---

    def watch_browse_mode(self, value: bool) -> None:
        if self._unmounting:
            return
        self._svc_browse.on_browse_mode(value)

    async def action_toggle_minimap(self) -> None:
        await self._svc_browse.action_toggle_minimap()

    def action_toggle_browse_mode(self) -> None:
        self.browse_mode = not self.browse_mode

    def watch_browse_index(self, value: int) -> None:
        if self._unmounting:
            return
        self._svc_browse.on_browse_index(value)

    def action_jump_subagent_prev(self) -> None:
        self._svc_browse.action_jump_subagent_prev()

    def action_jump_subagent_next(self) -> None:
        self._svc_browse.action_jump_subagent_next()

    # --- from _app_context_menu.py ---

    async def on_click(self, event: Any) -> None:
        return await self.ctx.handle_click(event)

    def on_path_search_provider_batch(self, message: Any) -> None:
        return self.ctx.on_path_search_provider_batch(message)

    def on_copyable_rich_log_link_clicked(self, event: Any) -> None:
        return self.ctx.on_copyable_rich_log_link_clicked(event)

    def on_tool_panel_path_focused(self, event: Any) -> None:
        return self.ctx.on_tool_panel_path_focused(event)

    def _focus_blocking_overlay_visible(self) -> bool:
        """True when an overlay is visible that traps input focus.

        Used to suppress stacking new info overlays (workspace, help, etc.)
        over modals like AnimConfigPanel that would be orphaned.
        """
        try:
            from hermes_cli.tui.drawbraille_overlay import (
                AnimConfigPanel as _ACP,
                AnimGalleryOverlay as _AGO,
            )
        except Exception:  # il-ex-1-exempt: safe to skip Exception importing AnimConfigPanel/AnimGalleryOverlay; ImportError treated as not visible, fallback returns False
            return False
        for cls in (_ACP, _AGO):
            try:
                w = self.query_one(cls)
            except Exception:  # il-ex-1-exempt: expected NoMatches when overlay not mounted; not visible, loop continues to next class
                continue
            if w.has_class("--visible"):
                return True
        return False

    # --- from _app_sessions.py ---

    @property
    def _sessions_enabled(self) -> bool:
        return self._svc_sessions._sessions_enabled

    @_sessions_enabled.setter
    def _sessions_enabled(self, value: bool) -> None:
        self._svc_sessions._sessions_enabled = value

    def action_new_worktree_session(self) -> None:
        """Ctrl+W N — open new session overlay."""
        return self._svc_sessions.new_worktree_session()

    def action_resume_session(self, session_id: str) -> None:
        """Resume a session by ID."""
        return self._svc_sessions.resume_session(session_id)

    def action_open_sessions(self) -> None:
        """Open the session browser overlay."""
        return self._svc_sessions.open_sessions()

    # --- from _app_theme.py ---

    def get_css_variables(self) -> "dict[str, str]":
        """Merge ThemeManager overrides into Textual's CSS variable resolution.

        DA-I M5: result is memoised; cache is invalidated in
        ThemeService._refresh_runtime_skin_consumers() on every skin change.
        """
        if getattr(self, "_css_variables_cache", None) is not None:
            return self._css_variables_cache
        base = super().get_css_variables()
        tm = getattr(self, "_theme_manager", None)
        if tm is not None:
            overrides = tm.css_variables
        else:
            from hermes_cli.tui.theme_manager import _defaults_as_strs, is_runtime_css_var
            # Exclude glyph variables: Nerd Font chars crash the CSS tokenizer.
            overrides = {k: v for k, v in _defaults_as_strs().items()
                         if not is_runtime_css_var(k)}
        result = {**base, **overrides}
        self._css_variables_cache = result
        return result

    def _flash_hint(
        self,
        text: str,
        duration: float = 1.5,
        *,
        level: int = 0,
        key: "str | None" = None,
        priority: int = 0,
        traceback: "str | None" = None,
    ) -> None:
        # VOC-1: level parameter maps to glyph prefix; INFO=0 (no prefix), WARN=20, ERROR=30
        _PREFIXES: dict[int, str] = {0: "", 20: "⚠ ", 30: "✗ "}  # il-glyph-exempt: VOC-1 toast level prefixes; intentional literals
        prefix = _PREFIXES.get(level, "")
        full_text = f"{prefix}{text}"
        from hermes_cli.tui._wire12_helpers import record_flash as _rf  # WIRE-12
        _rf(self._flash_history, text, level, traceback)
        kwargs: dict = {"duration": duration}
        if key is not None:
            kwargs["key"] = key
        if priority:
            kwargs["priority"] = priority
        self.feedback.flash("hint-bar", full_text, **kwargs)

    # --- from _app_commands.py ---

    def action_open_anim_config(self) -> None:
        self._svc_commands.open_anim_config()

    # --- from _app_watchers.py ---

    def on_text_area_changed(self, event: Any) -> None:
        self._svc_watchers.on_text_area_changed(event)

    def on_input_changed(self, event: Any) -> None:
        self._svc_watchers.on_input_changed(event)

    def watch_size(self, size: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_size(size)

    def watch_compact(self, value: bool) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_compact(value)

    def watch_status_output_dropped(self, val: bool) -> None:
        if self._unmounting:
            return
        if val:
            self._io_dropped_event.set()
        else:
            self._io_dropped_event.clear()

    def watch_status_output_pressure(self, val: bool) -> None:
        if self._unmounting:
            return
        if val:
            self._io_pressure_event.set()
        else:
            self._io_pressure_event.clear()

    def watch_status_compaction_progress(self, value: float) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_status_compaction_progress(value)

    def watch_voice_mode(self, value: bool) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_voice_mode(value)

    def watch_voice_recording(self, value: bool) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_voice_recording(value)

    def watch_attached_images(self, value: list) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_attached_images(value)

    def handle_file_drop(self, paths: "list[Path]") -> None:
        """Route terminal drag-and-drop pasted paths into input bar."""
        self._svc_watchers.handle_file_drop(paths)

    def watch_clarify_state(self, value: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_clarify_state(value)

    def watch_approval_state(self, value: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_approval_state(value)

    def watch_highlighted_candidate(self, c: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_highlighted_candidate(c)

    def watch_sudo_state(self, value: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_sudo_state(value)

    def watch_secret_state(self, value: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_secret_state(value)

    def watch_status_error(self, value: str) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_status_error(value)

    def watch_status_phase(self, old: str, new: str) -> None:
        if self._unmounting:
            return
        if old:
            self.remove_class(f"--phase-{old}")
        self.add_class(f"--phase-{new}")

    def watch_undo_state(self, value: Any) -> None:
        if self._unmounting:
            return
        self._svc_watchers.on_undo_state(value)

    # --- from _app_key_handler.py ---

    def on_key(self, event: Any) -> None:
        self._svc_keys.dispatch_key(event)

    def on_hermes_input_submitted(self, event: Any) -> None:
        self._svc_keys.dispatch_input_submitted(event)

    def on_hermes_input_files_dropped(self, event: Any) -> None:
        self._svc_watchers.handle_file_drop(event.paths)
