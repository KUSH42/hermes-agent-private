"""Tool block mounting, streaming, reasoning, plan-call tracking service extracted from _app_tool_rendering.py."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import asyncio
import logging
import re
import threading
import time as _time
from dataclasses import dataclass, field as _field
from enum import Enum
import concurrent.futures
from collections import deque
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, Callable, Literal

from textual.css.query import NoMatches

from hermes_cli.tool_icons import get_display_name
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.env import is_truthy_env as _is_truthy_env
from .base import AppService
from hermes_cli.tui.services.error_taxonomy import classify_error as _classify_error, ErrorCategory

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

logger = logging.getLogger(__name__)

# SC-4: singleton executor for classifier timeout
_CLASSIFIER_TIMEOUT_S: float = 0.050
_CLASSIFIER_EXECUTOR: concurrent.futures.ThreadPoolExecutor = (
    concurrent.futures.ThreadPoolExecutor(
        max_workers=6,  # TB-9: bumped from 4 to absorb pool starvation from slow payloads
        thread_name_prefix="hermes-classifier",
    )
)
_pool_starvation_count: int = 0
# M-ST-11: gauge for in-flight classifier tasks; non-zero means the pool is saturated.
# Use `_pool_inflight_count` to detect saturation (cancel is entry-only; in-flight
# classifiers run to completion regardless of cancel_event).
_pool_inflight_count: int = 0
# M-ST-1: lock for _pool_inflight_count increment/decrement across worker threads.
_pool_inflight_lock = threading.Lock()


def _classify_with_cancel(payload: object, cancel_event: threading.Event) -> "ClassificationResult":
    """classify_content wrapper that polls cancel_event and returns TEXT early if set.

    M-ST-9: cancel_event is propagated into _classify_uncached via thread-local so
    mid-classify deadline checks can also honour it.  Cancel is still best-effort —
    it fires at the three deadline-check points inside _classify_uncached.
    """
    from hermes_cli.tui.content_classifier import (
        classify_content, ClassificationResult, _classify_thread_local,
    )
    from hermes_cli.tui.tool_payload import ResultKind
    if cancel_event.is_set():
        return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
    _classify_thread_local.cancel_event = cancel_event
    try:
        return classify_content(payload)
    finally:
        _classify_thread_local.cancel_event = None


def _classify_with_timeout(payload: "Any") -> "Any":
    """Submit classify_content to bounded executor; fall back to TEXT on timeout.

    M-ST-11: _pool_inflight_count tracks in-flight tasks. Cancel is entry-only;
    in-flight classifiers run to completion. Use `_pool_inflight_count` to detect
    pool saturation.
    """
    global _pool_starvation_count, _pool_inflight_count
    cancel_event = threading.Event()
    with _pool_inflight_lock:
        _pool_inflight_count += 1
    try:
        fut = _CLASSIFIER_EXECUTOR.submit(_classify_with_cancel, payload, cancel_event)
        try:
            return fut.result(timeout=_CLASSIFIER_TIMEOUT_S)
        except concurrent.futures.TimeoutError:  # il-ex-1-exempt: timeout is expected; fall back to TEXT
            cancel_event.set()
            _pool_starvation_count += 1
            logger.warning(
                "classifier exceeded 50ms budget; falling back to TEXT (starvation_count=%d)",
                _pool_starvation_count,
            )
            from hermes_cli.tui.content_classifier import ClassificationResult
            from hermes_cli.tui.tool_payload import ResultKind
            return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
    finally:
        with _pool_inflight_lock:
            _pool_inflight_count -= 1


# ---------------------------------------------------------------------------
# SM-01: Tool-call unified state machine model
# ---------------------------------------------------------------------------

class ToolCallState(str, Enum):
    """Lifecycle states for a single tool call."""
    GENERATED  = "generated"   # model is still generating tool args
    STARTED    = "started"     # tool handler has started
    STREAMING  = "streaming"   # output body is receiving lines
    COMPLETING = "completing"  # result parsing / diff merge in progress
    DONE       = "done"
    ERROR      = "error"
    CANCELLED  = "cancelled"
    REMOVED    = "removed"


_TERMINAL_STATES = frozenset({
    ToolCallState.DONE,
    ToolCallState.ERROR,
    ToolCallState.CANCELLED,
    ToolCallState.REMOVED,
})

_RUNNING_STATES = frozenset({ToolCallState.STARTED, ToolCallState.STREAMING, ToolCallState.COMPLETING})

# F-1: phases in which output lines are accepted (STARTED transitions to STREAMING on
# first line; STREAMING accepts subsequent lines). Any other phase rejects the line.
_STREAMING_PERMITTED_PHASES = frozenset({
    ToolCallState.STARTED,
    ToolCallState.STREAMING,
})

# TLW-1: strip guardrail marker lines from body display (channel rule).
_GUARDRAIL_LINE_RE = re.compile(r"^\[Tool loop (?:warning|hard stop): [^\]]+\]\s*$")

# L-TB-4: observability counter; bump on every guardrail-line suppression.
_guardrail_drop_count: int = 0

# H-TB-3: session-level cap on history dict to prevent unbounded growth.
_HISTORY_MAX_IDS: int = 256

# TBM-4: thread-local recursion guard for _set_view_state.
_set_view_state_local = threading.local()

# AXIS-V2-5: axis field set + optional strict guard (off by default; enable with HERMES_AXIS_BUS_STRICT=1).
_AXIS_FIELDS: frozenset = frozenset({"state", "density", "kind", "user_kind_override", "error_category"})
_AXIS_STRICT: bool = _is_truthy_env("HERMES_AXIS_BUS_STRICT")


@dataclass
class ToolCallViewState:
    """Per-tool-call view state owned by ToolRenderingService."""
    tool_call_id: "str | None"
    gen_index: "int | None"
    tool_name: str
    label: str
    args: "dict[str, Any]"
    state: ToolCallState
    block: "Any | None"
    panel: "Any | None"
    parent_tool_call_id: "str | None"
    category: str
    depth: int
    start_s: float
    started_at: float = _field(default_factory=_time.monotonic)
    gen_created_at: "float | None" = None
    dur_ms: "int | None" = None
    is_error: bool = False
    error_kind: "str | None" = None
    children: "list[str]" = _field(default_factory=list)
    # AXIS-2: KIND axis
    kind: "Any | None" = None
    user_kind_override: "Any | None" = None
    # TB-6: user collapse override — survives remount when stored on view-state
    user_collapse_override: bool = False
    # AXIS-2: DENSITY axis
    density: DensityTier = _field(default=DensityTier.DEFAULT)
    # AXIS-3: per-instance watcher list
    _watchers: "list" = _field(default_factory=list, repr=False, compare=False)
    completing_started_at: "float | None" = None
    density_reason: "Literal['auto', 'user', 'error_override', 'initial'] | None" = None
    exit_code: "int | None" = None
    error_category: "ErrorCategory | None" = None
    stderr_tail: "tuple[str, ...]" = ()
    payload: str = ""
    failed_renderer_classes: "set" = _field(default_factory=set)
    # M-7: retry counter; incremented ONLY by action_retry (user-initiated); never by preemption
    retry_count: int = 0
    # H-TB-1: link to the prior view archived on per-tool retry (None for first attempt)
    retry_of: "ToolCallViewState | None" = _field(default=None, repr=False, compare=False)
    archive_entry_id: "str | None" = None
    arguments_source_id: "str | None" = None
    retry_of_entry_id: "str | None" = None
    # APV-C-1: True while the TUI approval overlay is waiting for user input.
    awaiting_user_input: bool = False
    # APV-OP-1: True when the bound renderer is a FileRenderer (has proposed content to preview).
    previewable_renderer: bool = False
    # APV-DM-1: True once the user has denied this tool call. NOT in _AXIS_FIELDS.
    denied: bool = False
    # Attempt token the view was started with (None for producers outside the executor).
    # Late output/completion events carry the same token; a mismatch means a stale attempt.
    attempt: "str | None" = None
    # GPR-3: unique generation-event sequence (ingress sequence, or a negative local
    # value for direct calls). None for views that did not start as a generation.
    generation_sequence: "int | None" = None

    def __post_init__(self) -> None:
        # AXIS-V2-5: seed _in_set_axis so the __setattr__ guard is live after init.
        # object.__setattr__ bypasses our override — safe to call directly here.
        object.__setattr__(self, "_in_set_axis", False)

    def __setattr__(self, name: str, value: "Any") -> None:
        # AXIS-V2-5: reject direct axis-field writes outside set_axis/_set_view_state when
        # HERMES_AXIS_BUS_STRICT=1.
        # Init-time safety: __post_init__ seeds _in_set_axis via object.__setattr__ (which
        # bypasses this override). During dataclass __init__ field assignments, _in_set_axis
        # is not yet in __dict__, so the guard skips. After __post_init__, guard is live.
        if (
            _AXIS_STRICT
            and name in _AXIS_FIELDS
            and not self.__dict__.get("_in_set_axis", True)
        ):
            raise RuntimeError(
                f"ToolCallViewState.{name} written outside set_axis/_set_view_state "
                f"(HERMES_AXIS_BUS_STRICT=1). Concept §Concurrency invariants."
            )
        super().__setattr__(name, value)

    @property
    def is_error_for_ui(self) -> bool:
        if self.state == ToolCallState.ERROR:
            return True
        if self.state == ToolCallState.CANCELLED:
            return False
        return self.exit_code not in (None, 0)

    def progress_summary(self) -> "tuple[int, int] | None":
        """APV-C-4: Return (completed, total) progress or None.

        Returns None while awaiting user input (approval overlay is blocking).
        Conservative default — future callers may wire this to result data.
        """
        if self.awaiting_user_input:
            return None
        return None


# ---------------------------------------------------------------------------
# AXIS-3: Observer hook
# ---------------------------------------------------------------------------

AxisName = Literal["state", "kind", "density", "user_kind_override", "error_category"]
_AxisWatcher = Callable[["ToolCallViewState", AxisName, Any, Any], None]


def add_axis_watcher(view: "ToolCallViewState", watcher: "_AxisWatcher") -> None:
    """Register a watcher. Called as watcher(view, axis, old, new) after each set_axis."""
    view._watchers.append(watcher)


def remove_axis_watcher(view: "ToolCallViewState", watcher: "_AxisWatcher") -> None:
    try:
        view._watchers.remove(watcher)
    except ValueError:  # il-ex-1-exempt: watcher already removed; safe to ignore
        pass


def set_axis(view: "ToolCallViewState", axis: "AxisName", value: Any) -> None:
    """Single mutation entry point that fires watchers."""
    old = getattr(view, axis)
    if old == value:
        return
    view._in_set_axis = True
    try:
        setattr(view, axis, value)
    finally:
        view._in_set_axis = False
    if not hasattr(view, "_failed_watchers"):
        object.__setattr__(view, "_failed_watchers", set())
    for w in list(view._watchers):
        if w in view._failed_watchers:
            continue
        try:
            w(view, axis, old, value)
        except Exception:
            # M-TB-2: evict misbehaving watcher after first failure to prevent noise.
            logger.warning("axis watcher failed (axis=%s); evicting watcher", axis, exc_info=True)
            view._failed_watchers.add(w)
            try:
                view._watchers.remove(w)
            except ValueError:  # il-ex-1-exempt: watcher already removed; safe to skip
                pass


def _copy_user_overrides(
    src: "ToolCallViewState | None", dst: "ToolCallViewState"
) -> None:
    """Re-apply user overrides from a prior view (preemption or gen_view adoption).

    M-TB-4: user_kind_override and user_collapse_override must survive retry/preemption.
    """
    if src is None:
        return
    prior_kind = getattr(src, "user_kind_override", None)
    prior_collapse = getattr(src, "user_collapse_override", False)
    if prior_kind is not None:
        set_axis(dst, "user_kind_override", prior_kind)
    if prior_collapse:  # bool, no None state — False means no override
        dst.user_collapse_override = prior_collapse  # not in _AXIS_FIELDS


def set_user_kind_override(
    view: "ToolCallViewState",
    value: "Any",
) -> None:
    # Header refresh is driven by the axis watcher in attach_stream_axis_watcher;
    # this setter only mutates the axis field.
    set_axis(view, "user_kind_override", value)


def generation_widget_signature(name: str) -> "tuple[str, str]":
    """GPR-3: single owner of generation widget compatibility.

    Returns (block class name, top-level panel class name) for a tool name.
    Generation creation, service adoption, and ingress admission use this helper.
    """
    if name == "execute_code":
        block = "ExecuteCodeBlock"
    elif name in ("write_file", "create_file"):
        block = "WriteFileBlock"
    else:
        block = "StreamingToolBlock"
    from hermes_cli.tui.tool_category import classify_tool, ToolCategory
    panel = "SubAgentPanel" if classify_tool(name or "") == ToolCategory.AGENT else "ToolPanel"
    return block, panel


def select_generation_candidate(
    by_index: "Any",
    name_queues: "Any",
    tool_name: str,
    gen_index: "int | None" = None,
    generated_name: "str | None" = None,
    is_retry: bool = False,
    *, exact_only: bool = False,
) -> "tuple[tuple[int, Any] | None, tuple[int, Any] | None]":
    """GPR-3: single owner of generation selection; pure, mutates no input.

    ``by_index`` maps a slot index to a record with ``tool_name``, ``state``, and
    ``generation_sequence``; ``name_queues`` maps a generated name to slot indices
    in FIFO order. Returns ``(selected, discard)``; each is an identity
    ``(index, generation_sequence)`` or None. A compatible candidate is selected;
    an incompatible one is returned for discard. The caller removes indexes.
    """
    if is_retry:
        return None, None

    def decide(index: int, record: "Any") -> "tuple[tuple[int, Any] | None, tuple[int, Any] | None]":
        identity = (index, getattr(record, "generation_sequence", None))
        if generation_widget_signature(record.tool_name) == generation_widget_signature(tool_name):
            return identity, None
        return None, identity

    if gen_index is not None:
        record = by_index.get(gen_index)
        names = (tool_name,) if generated_name is None else (tool_name, generated_name)
        if record is not None and record.tool_name in names and record.state == ToolCallState.GENERATED:
            return decide(gen_index, record)
        # L-TB2-2: an indexed view with a different name blocks the fallbacks.
        if record is not None and record.tool_name != tool_name:
            return None, None
    if exact_only:
        return None, None
    # Name FIFO, then the dictionary walk; generated_name never joins these fallbacks.
    for index in name_queues.get(tool_name, ()):
        record = by_index.get(index)
        if record is not None and record.state == ToolCallState.GENERATED:
            return decide(index, record)
    for index, record in by_index.items():
        if record.tool_name == tool_name and record.state == ToolCallState.GENERATED:
            return decide(index, record)
    return None, None


@dataclass
class _ToolCallRecord:
    tool_call_id: str
    parent_tool_call_id: str | None
    label: str
    tool_name: str | None
    category: str
    depth: int
    start_s: float
    dur_ms: int | None
    is_error: bool
    error_kind: str | None
    mcp_server: str | None
    children: list = _field(default_factory=list)


def _compose_skill_label(tool_name: str, args: dict | None) -> str | None:
    """Return composed panel label for Skill tool calls, else None.

    Uses get_display_name as the base so MCP labels keep the server:tool format.
    """
    from hermes_cli.tui.tool_category import is_skill_tool, spec_for
    if not is_skill_tool(tool_name):
        return None
    base = get_display_name(tool_name)
    # "skill" is the canonical arg key Claude Code sends; fall back to primary_arg from spec.
    _args = args or {}
    skill = _args.get("skill") or _args.get(spec_for(tool_name).primary_arg or "name")
    if skill:
        return f"{base} · {skill}"
    logger.debug("_compose_skill_label: no skill kwarg in args for %s; label will be base only", tool_name)
    return base


def _build_subagent_v4_summary(
    kwargs: dict,
    *,
    duration_key: str,            # "duration" for tool_complete; "duration_seconds" for complete
    is_error_from_status: bool,   # True for SANR-5 (derive is_error from status string)
) -> "Any":
    """Spec C helper — build a minimal ResultSummaryV4 from event kwargs.

    Uses the real ResultSummaryV4 dataclass (`tool_result_parse.py:89`) so the
    full downstream code path (ToolPanel.set_result_summary,
    ChildPanel._notify_child_complete, error glyph rendering) works without
    AttributeErrors on missing fields.

    Two call sites differ on kwarg names: `subagent.tool_complete` forwards
    the child's `tool.completed` kwargs (`duration` seconds; `is_error`,
    `error_kind`), while `subagent.complete` uses `duration_seconds` and
    `status` (`delegate_tool.py:1760`).

    The `dur_ms` field is computed for ChildPanel._notify_child_complete
    (which takes it as a positional int arg via `getattr(...)`-style read);
    it is NOT a ResultSummaryV4 field. We expose it as a sidecar attribute
    on a SimpleNamespace wrapper so callers that need both can read both.
    """
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4
    raw_dur = kwargs.get(duration_key) or 0.0
    try:
        dur_ms = int(float(raw_dur) * 1000)
    except (TypeError, ValueError):  # il-ex-1-exempt: malformed duration → 0 ms fallback is correct
        dur_ms = 0
    if is_error_from_status:
        status = kwargs.get("status")
        is_error = status in ("failed", "error", "timeout")
        error_kind = status if is_error else None
    else:
        is_error = bool(kwargs.get("is_error", False))
        error_kind = kwargs.get("error_kind")
    rs = ResultSummaryV4(
        primary=None,
        exit_code=None,
        chips=(),
        stderr_tail="",
        actions=(),
        artifacts=(),
        is_error=is_error,
        error_kind=error_kind,
    )
    # dur_ms is read by ChildPanel.set_result_summary via getattr(summary,
    # ..., None); attach as a sidecar attribute. The dataclass is frozen+
    # slotted so we cannot setattr on it — return a wrapper that delegates
    # attribute access to the real summary plus exposes dur_ms.
    return _SubAgentSummaryWrapper(rs, dur_ms)


class _SubAgentSummaryWrapper:
    """Wrap a frozen ResultSummaryV4 + dur_ms sidecar so getattr finds both."""
    __slots__ = ("_rs", "dur_ms")

    def __init__(self, rs: "Any", dur_ms: int) -> None:
        self._rs = rs
        self.dur_ms = dur_ms

    def __getattr__(self, name: str) -> "Any":
        return getattr(self._rs, name)


def tool_completion_metadata(is_error, duration_ms, summary, *, kind=None,
                             paged_output=False, user_kind_override=None,
                             user_collapse_override=None):
    """Own completion capture fields independently of widget delivery."""
    return {
        "phase": (ToolCallState.ERROR if is_error else ToolCallState.DONE).name,
        "kind": kind, "duration_ms": duration_ms,
        "outcome": "error" if is_error else "success",
        "exit_code": getattr(summary, "exit_code", None),
        "paged_output": paged_output,
        "user_kind_override": user_kind_override,
        "user_collapse_override": user_collapse_override,
    }


class ToolRenderingService(AppService):
    """Tool block mounting, streaming, reasoning, plan-call tracking."""

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self.last_agent_activity_at: float | None = None
        self._streaming_map: dict = {}
        self._turn_tool_calls: dict = {}
        self._subagent_panels: dict = {}
        self._nested_child_panels_by_tool_call_id: dict = {}
        # SM-01: unified tool-call state machine indexes
        self._tool_views_by_id: dict = {}
        self._tool_views_by_gen_index: dict = {}
        # L-TB-3: secondary index by tool_name → deque of gen_index. Drained FIFO in _pop_pending_gen_for.
        self._pending_gen_by_name: "dict[str, deque[int]]" = {}
        self._tool_views_history_by_id: dict = {}
        self._pending_gen_arg_deltas: dict = {}
        # GPR-3: direct (non-ingress) generations count down from -1 so they never
        # collide with positive ingress event sequences.
        self._local_generation_sequence: int = 0
        # L-R2: tool_call_ids with a runtime retry in flight; attempt token -> bound view.
        self._retry_inflight: "set[str]" = set()
        self._pending_retry: "dict[str, ToolCallViewState]" = {}
        # PG-1/PG-2: plan sync broker
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        self._plan_broker: "Any | None" = PlanSyncBroker(self)
        # THR2-10: holders of _state_lock MUST NOT call back into _set_view_state.
        # The lock is NOT reentrant. Watcher callbacks fired from inside the lock
        # must not trigger further state transitions — doing so causes deadlock.
        self._state_lock = threading.Lock()

    @property
    def _open_tool_count(self) -> int:
        """Open calls: one per entry in app._active_streaming_blocks (the owner)."""
        return len(self.app._active_streaming_blocks)

    # ------------------------------------------------------------------
    # PG-1: single choke-point for view state changes
    # ------------------------------------------------------------------

    def _set_view_state(self, view: "ToolCallViewState", new: "ToolCallState") -> None:
        """Single choke-point for all view state changes.  Thread-safe via Lock.

        Main-thread only. Workers must marshal via `safe_call_from_thread`.
        All current callers (on_view_state via _plan_broker, start_tool_call,
        append_tool_output) run on the event loop; this guard enforces that
        contract explicitly.

        TBM-4: watchers must not call _set_view_state re-entrantly.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("_set_view_state requires main thread")
        depth = getattr(_set_view_state_local, "depth", 0)
        if depth >= 1:
            logger.error(
                "_set_view_state: recursive entry for view=%s; current_state=%s; rejected_new=%s",
                view.tool_call_id, view.state, new, exc_info=True,
            )
            return
        _set_view_state_local.depth = depth + 1
        try:
            # M-TB-3: hold lock only for the state write; release before calling broker
            # to prevent deadlock if a broker method re-enters _set_view_state.
            with self._state_lock:
                old = view.state
                if old == new:
                    return
                # A1 (Spec 38): streaming_kind_hint axis fully removed across production; see Spec 38 §A1.
                set_axis(view, "state", new)
            # Broker is event-loop-only; serial execution is guaranteed without the lock.
            if self._plan_broker is not None:
                self._plan_broker.on_view_state(view, old, new)
            # Forward to block settled-state machinery (LL-5 adoption flash, _arm_settled_timer).
            block = getattr(view, "block", None)
            if block is not None and hasattr(block, "set_block_state"):
                try:
                    block.set_block_state(new)
                except Exception:
                    logger.warning(
                        "set_block_state failed for view %s -> %s",
                        view.tool_call_id, new, exc_info=True,
                    )
        finally:
            _set_view_state_local.depth = depth

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_output_panel(self) -> "Any | None":
        """Return OutputPanel, cached after first successful lookup."""
        cached = getattr(self.app, "_cached_output_panel", None)
        if cached is not None and cached.is_mounted:
            return cached
        from hermes_cli.tui.widgets import OutputPanel
        try:
            panel = self.app.query_one(OutputPanel)
            self.app._cached_output_panel = panel
            return panel
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return None

    # ------------------------------------------------------------------
    # Reasoning
    # ------------------------------------------------------------------

    def current_message_panel(self) -> "Any | None":
        """Return the current MessagePanel, or None."""
        output = self._get_output_panel()
        if output is None:
            return None
        return output.current_message

    def _capture_history(self, method: str, *args) -> None:
        service = getattr(self.app, "_svc_transcript", None)
        if service is not None and service.enabled is True and service.ready:
            ingress = getattr(self.app, '_stream_ingress', None)
            if ingress is not None and ingress.applying and method == 'tool_complete':
                view = self._tool_views_by_id.get(args[0])
                if view is not None and view.archive_entry_id is not None:
                    metadata = args[3]
                    service.defer(service.update_overrides, view.archive_entry_id,
                        metadata['user_kind_override'], metadata['user_collapse_override'],
                        {'kind': metadata['kind'], 'paged_output': metadata['paged_output']})
                return
            service.defer(getattr(service, method), *args)

    def _note_agent_activity(self) -> None:
        """Record model or tool activity for the thinking state tick."""
        self.last_agent_activity_at = _time.monotonic()

    @property
    def tool_running(self) -> bool:
        """True while a live tool has started without reaching a terminal state."""
        return any(view.state in _RUNNING_STATES for view in self._tool_views_by_id.values())

    def open_reasoning(self, title: str = "Reasoning") -> None:
        """Open the reasoning panel. Safe to call from any thread via call_from_thread."""
        self._note_agent_activity()
        self._capture_history("reasoning", "open", title)
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            return
        msg = self.current_message_panel()
        if msg is not None:
            msg.open_thinking_block(title)
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
            self.app.query_one(_DO).signal("reasoning")
        except Exception:  # il-ex-1-exempt: overlay absent during startup; signal is optional; intentional_fire_and_forget
            pass

    def append_reasoning(self, delta: str) -> None:
        """Append reasoning delta. Safe to call from any thread via call_from_thread."""
        self._note_agent_activity()
        self._capture_history("reasoning", "append", delta)
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            return
        msg = self.current_message_panel()
        if msg is not None:
            msg.append_thinking(delta)

    def close_reasoning(self) -> None:
        """Close the reasoning panel. Safe to call from any thread via call_from_thread."""
        self._capture_history("reasoning", "close", "")
        msg = self.current_message_panel()
        if msg is not None:
            msg.close_thinking_block()
        if self.app.agent_running:
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
                self.app.query_one(_DO).signal("thinking")
            except Exception:  # il-ex-1-exempt: overlay absent during startup; signal is optional; intentional_fire_and_forget
                pass

    # ------------------------------------------------------------------
    # Subagent event routing (Spec B stub — Spec C fills in the body)
    # ------------------------------------------------------------------

    def handle_subagent_event(
        self,
        event_type: str,
        tool_name: "str | None",
        preview: "str | None",
        args: "dict | None",
        kwargs: dict,
    ) -> None:
        """Entry point for subagent.* events relayed from delegate_tool.

        Dispatches to per-event handlers (Spec C SANR-1..5). Each handler
        is wrapped in try/except + ``logger.exception`` per CLAUDE.md
        fail-loud rule; one event handler failing must not crash the
        event-loop tick or block subsequent events.

        Exceptions are swallowed after logging (see ``exc_info=True`` in
        except block) because subagent events are advisory; a failure must
        not abort the turn.
        """
        try:
            if event_type == "subagent.start":
                self._on_subagent_start(kwargs)
                return
            if event_type == "subagent.tool":
                self._on_subagent_tool(tool_name, preview, args, kwargs)
                return
            if event_type == "subagent.tool_complete":
                self._on_subagent_tool_complete(kwargs)
                return
            if event_type == "subagent.reasoning_open":
                self._on_subagent_reasoning_open(kwargs)
                return
            if event_type == "subagent.reasoning_delta":
                self._on_subagent_reasoning_delta(kwargs, preview)
                return
            if event_type == "subagent.reasoning_close":
                self._on_subagent_reasoning_close(kwargs)
                return
            if event_type == "subagent.complete":
                self._on_subagent_complete(kwargs)
                return
            # subagent.thinking, subagent.progress, subagent_progress,
            # subagent.spawn_requested — not rendered by Spec C; legacy
            # consumers (gateway) handle them. Silent drop.
        except Exception:
            logger.exception("subagent event %s handler failed", event_type)

    # ------------------------------------------------------------------
    # Spec C SANR-1..5 helpers
    # ------------------------------------------------------------------

    def _lookup_ready_panel(self, kwargs: dict) -> "Any | None":
        """Return the SubAgentPanel for this subagent_id only if it is fully
        mounted and its body container is ready to accept children. Returns
        None otherwise (race-guard: drop the event).

        Single sanctioned access point from event-handler bodies — never
        call ``self._subagent_panels.get(...)`` inline from handlers.
        SANR-1's ``_on_subagent_start`` is the sole exception (it owns
        the index entry and does not look up).
        """
        panel = self._subagent_panels.get(kwargs.get("subagent_id"))
        if panel is None:
            return None
        if not panel.is_mounted:
            return None
        if getattr(panel, "_body", None) is None:
            return None
        return panel

    def _close_open_reasoning_region(self, panel: "Any") -> None:
        """Defensively finalise a reasoning region before mounting a sibling.

        Called from non-reasoning handlers (tool, tool_complete, complete)
        so a finalize side-effect (advisory only — see SANR-3) always runs
        before any new body content lands below it.
        """
        region = getattr(panel, "_reasoning_region", None)
        if region is not None and not region._finalized:
            region.finalize()

    def _on_subagent_start(self, kwargs: dict) -> None:
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        parent_tool_call_id = kwargs.get("tool_call_id")
        subagent_id = kwargs.get("subagent_id")
        if not parent_tool_call_id or not subagent_id:
            return  # No identity → cannot route subsequent events.

        block = self.app._active_streaming_blocks.get(parent_tool_call_id)
        if block is None:
            # Fallback: mount free-standing under current_message's response
            # block. MessagePanel composes _response_rule + _response_block
            # (message_panel.py:325-327); _response_block hosts nested panels.
            msg = self.current_message_panel()
            if msg is None:
                return
            host = getattr(msg, "_response_block", None) or msg
        else:
            panel = getattr(block, "_tool_panel", None)
            body_pane = getattr(panel, "_body_pane", None) if panel is not None else None
            host = body_pane if body_pane is not None else self.current_message_panel()
            if host is None:
                return

        sap = SubAgentPanel(depth=int(kwargs.get("depth", 0) or 0))
        host.mount(sap)
        self._subagent_panels[subagent_id] = sap
        self._capture_history("nested_start", subagent_id, parent_tool_call_id)

    def _on_subagent_tool(self, tool_name: "str | None", preview: "str | None",
                          args: "dict | None", kwargs: dict) -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            return
        child_tool_call_id = kwargs.get("tool_call_id")
        if not child_tool_call_id:
            return

        self._close_open_reasoning_region(panel)

        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        from hermes_cli.tui.tool_panel._child import ChildPanel

        # Depth: kwargs["depth"] carries the SubAgentPanel's depth (from
        # delegate_tool _identity_kwargs). ChildPanel sits one level below.
        child_depth = min(int(kwargs.get("depth", 0) or 0) + 1, 3)
        block = StreamingToolBlock(
            label=tool_name or "tool",
            tool_name=tool_name,
            tool_input=args if isinstance(args, dict) else None,
            tool_call_id=child_tool_call_id,
        )
        child = ChildPanel(
            block,
            tool_name=tool_name or "",
            depth=child_depth,
            parent_subagent=panel,
        )
        panel.add_child_panel(child)  # handles gutter glyphs ├─ / └─
        self._nested_child_panels_by_tool_call_id[child_tool_call_id] = child
        self._capture_history("tool_start", child_tool_call_id, None, tool_name or "tool", args or {},
                              kwargs.get("subagent_id"), child)

    def _on_subagent_tool_complete(self, kwargs: dict) -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            return
        child_tool_call_id = kwargs.get("tool_call_id")
        if not child_tool_call_id:
            return
        self._close_open_reasoning_region(panel)
        child = self._nested_child_panels_by_tool_call_id.pop(child_tool_call_id, None)
        if child is None:
            return
        summary = _build_subagent_v4_summary(
            kwargs, duration_key="duration", is_error_from_status=False,
        )
        # set_result_summary_v4 dispatches to ChildPanel.set_result_summary
        # which itself calls _parent_subagent._notify_child_complete
        # (_child.py:107-112). Do NOT call _notify_child_complete here —
        # would double-count.
        self._capture_history("tool_complete", child_tool_call_id, None, kwargs.get("output") or "",
                              {"phase": "ERROR" if summary.is_error else "DONE"})
        child.set_result_summary_v4(summary)

    def _on_subagent_reasoning_open(self, kwargs: dict) -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            return
        region = getattr(panel, "_reasoning_region", None)
        if region is not None and region.is_mounted:
            return  # already open; idempotent
        from hermes_cli.tui.sub_agent_reasoning import SubAgentReasoningRegion
        region = SubAgentReasoningRegion()
        self._capture_history("reasoning", "open", "Reasoning", kwargs.get("subagent_id"))
        panel._reasoning_region = region
        # Mount at the top of the body so reasoning visually precedes nested calls.
        first = panel._body.children[0] if panel._body.children else None
        if first is not None:
            panel._body.mount(region, before=first)
        else:
            panel._body.mount(region)

    def _on_subagent_reasoning_delta(self, kwargs: dict, preview: "str | None") -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            return
        region = getattr(panel, "_reasoning_region", None)
        if region is None:
            return  # delta without prior open — drop
        self._capture_history("reasoning", "append", preview or "", kwargs.get("subagent_id"))
        region.append(preview or "")

    def _on_subagent_reasoning_close(self, kwargs: dict) -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            return
        region = getattr(panel, "_reasoning_region", None)
        if region is None:
            return
        self._capture_history("reasoning", "close", "", kwargs.get("subagent_id"))
        region.finalize()
        # Region stays mounted — close marks end-of-span, not removal.

    def _on_subagent_complete(self, kwargs: dict) -> None:
        panel = self._lookup_ready_panel(kwargs)
        if panel is None:
            # Still clear the index even if panel went away
            self._subagent_panels.pop(kwargs.get("subagent_id"), None)
            return

        self._close_open_reasoning_region(panel)

        # SANR-4: mount response region for successful completions only.
        summary_text = kwargs.get("summary") or ""
        status = kwargs.get("status")
        if summary_text and status == "completed":
            self._capture_history("nested_response", kwargs.get("subagent_id"), summary_text)
            from hermes_cli.tui.sub_agent_reasoning import SubAgentResponseRegion
            history = getattr(self.app, "_svc_transcript", None)
            if history is None or history.enabled is not True:
                panel._body.mount(SubAgentResponseRegion(summary_text))

        # SANR-5: finalise the panel. set_result_summary_v4 flips
        # subtree_done = True (sub_agent_panel.py:287).
        rs = _build_subagent_v4_summary(
            kwargs, duration_key="duration_seconds", is_error_from_status=True,
        )
        panel.set_result_summary_v4(rs)
        self._subagent_panels.pop(kwargs.get("subagent_id"), None)

    # ------------------------------------------------------------------
    # ToolBlock mounting
    # ------------------------------------------------------------------

    def mount_tool_block(
        self,
        label: str,
        lines: list[str],
        plain_lines: list[str],
        rerender_fn: Any = None,
        header_stats: Any = None,
        tool_name: "str | None" = None,
        parent_id: "str | None" = None,
        is_error: bool = False,
    ) -> "Widget | None":
        """Mount a ToolBlock into OutputPanel before the live-output duo."""
        if not lines:
            return None
        output = self._get_output_panel()
        if output is None:
            return None
        msg = output.current_message or output.new_message()
        result = msg.mount_tool_block(
            label,
            lines,
            plain_lines,
            tool_name=tool_name,
            rerender_fn=rerender_fn,
            header_stats=header_stats,
            parent_id=parent_id,
            is_error=is_error,
        )
        msg.refresh(layout=True)
        self.app._browse_total += 1
        if not output._user_scrolled_up:
            output.scroll_end_if_pinned(animate=False)
        return result

    # ------------------------------------------------------------------
    # Plan helpers
    # ------------------------------------------------------------------

    def has_plan_entry_for(self, tool_call_id: str) -> bool:
        """Return True if tool_call_id is present in the current planned_calls batch."""
        return any(c.tool_call_id == tool_call_id for c in self.app.planned_calls)

    # ------------------------------------------------------------------
    # StreamingToolBlock lifecycle
    # ------------------------------------------------------------------

    def open_gen_block(self, tool_name: str) -> "Any | None":
        """Open a StreamingToolBlock at gen_start time. Event-loop only."""
        output = self._get_output_panel()
        if output is None:
            return None
        msg = output.current_message or output.new_message()
        _lbl = _compose_skill_label(tool_name, None)
        block = msg.open_streaming_tool_block(
            label=_lbl if _lbl is not None else get_display_name(tool_name),
            tool_name=tool_name,
        )
        self.app._browse_total += 1
        if not output._user_scrolled_up:
            output.scroll_end_if_pinned(animate=False)
        return block

    def open_execute_code_block(self, idx: int) -> "Any | None":
        """Open an ExecuteCodeBlock at gen_start time. Event-loop only."""
        output = self._get_output_panel()
        if output is None:
            return None
        try:
            from hermes_cli.tui.execute_code_block import ExecuteCodeBlock
            from hermes_cli.tui.tool_panel import ToolPanel as _ToolPanel
            msg = output.current_message or output.new_message()
            from ..transcript.live import reserve_shell
            history = getattr(self.app, "_svc_transcript", None)
            lease = reserve_shell(history, "tool") if history is not None and history.enabled is True else None
            block = ExecuteCodeBlock(initial_label="python")
            panel = lease.construct(_ToolPanel, block, tool_name="execute_code") if lease else _ToolPanel(block, tool_name="execute_code")
            msg._mount_nonprose_block(panel)
            self.app._browse_total += 1
            if not output._user_scrolled_up:
                output.scroll_end_if_pinned(animate=False)
            return block
        except Exception as e:
            logger.warning("open_execute_code_block failed for idx=%d", idx, exc_info=True)
            return None

    def open_write_file_block(self, idx: int, path: str) -> "Any | None":
        """Open a WriteFileBlock at gen_start time. Event-loop only."""
        output = self._get_output_panel()
        if output is None:
            return None
        try:
            from hermes_cli.tui.write_file_block import WriteFileBlock
            from hermes_cli.tui.tool_panel import ToolPanel as _ToolPanel
            msg = output.current_message or output.new_message()
            from ..transcript.live import reserve_shell
            history = getattr(self.app, "_svc_transcript", None)
            lease = reserve_shell(history, "write") if history is not None and history.enabled is True else None
            block = WriteFileBlock(path=path)
            panel = lease.construct(_ToolPanel, block, tool_name="write_file") if lease else _ToolPanel(block, tool_name="write_file")
            msg._mount_nonprose_block(panel)
            msg._last_file_tool_block = block
            self.app._browse_total += 1
            if not output._user_scrolled_up:
                output.scroll_end_if_pinned(animate=False)
            return block
        except Exception as e:
            logger.warning("open_write_file_block failed idx=%d", idx, exc_info=True)
            return None

    def open_streaming_tool_block(
        self,
        tool_call_id: str,
        label: str,
        tool_name: "str | None" = None,
    ) -> None:
        """Mount a StreamingToolBlock into OutputPanel before the live-output duo."""
        output = self._get_output_panel()
        if output is None:
            return
        try:
            msg = output.current_message or output.new_message()
            base_panel_id = f"tool-{tool_call_id}"
            try:
                self.app.query_one(f"#{base_panel_id}")
                panel_id: "str | None" = None
            except Exception:  # il-ex-1-exempt: NoMatches expected when panel not yet mounted; fallback to base_panel_id
                logger.debug("services.tools:744: swallowed", exc_info=True)
                panel_id = base_panel_id
            _turn_count = getattr(self.app, "_current_turn_tool_count", 0) + 1
            self.app._current_turn_tool_count = _turn_count
            _is_first = (_turn_count == 1)

            # GPR-4: top-level calls have no parent.
            parent_tool_call_id = None

            from hermes_cli.tui.tool_category import classify_tool
            try:
                cat = classify_tool(tool_name or "").value
            except Exception:  # il-ex-1-exempt: classify_tool unavailable; fallback to "unknown" is correct
                logger.debug("services.tools:760: swallowed", exc_info=True)
                cat = "unknown"

            depth = 0

            now = _time.monotonic()
            if self.app._turn_start_monotonic is None:
                self.app._turn_start_monotonic = now
            rec = _ToolCallRecord(
                tool_call_id=tool_call_id,
                parent_tool_call_id=parent_tool_call_id,
                label=label,
                tool_name=tool_name,
                category=cat,
                depth=depth,
                start_s=round(now - self.app._turn_start_monotonic, 4),
                dur_ms=None,
                is_error=False,
                error_kind=None,
                mcp_server=None,
            )
            self._turn_tool_calls[tool_call_id] = rec

            block = msg.open_streaming_tool_block(
                label=label, tool_name=tool_name, panel_id=panel_id,
                is_first_in_turn=_is_first,
                tool_call_id=tool_call_id,
            )
            self.app._active_streaming_blocks[tool_call_id] = block
            self.app._active_tool_name = tool_name or ""
            try:
                panel = getattr(block, "_tool_panel", None)
                if panel is not None:
                    panel.add_class("--streaming")
                    # L-RAIL-1: gate accent rail on plan presence
                    panel._plan_tool_call_id = tool_call_id
                    if self.has_plan_entry_for(tool_call_id):
                        try:
                            panel.add_class("tool-panel--accent")
                        except Exception:
                            logger.debug(
                                "L-RAIL-1: add_class(tool-panel--accent) failed for %r",
                                tool_call_id,
                                exc_info=True,
                            )
            except Exception:  # il-ex-1-exempt: best-effort class addition; panel may not be attached; intentional_fire_and_forget
                pass
            # A1: set TOOL_EXEC phase
            from hermes_cli.tui.agent_phase import Phase as _Phase
            self.app.status_phase = _Phase.TOOL_EXEC
            try:
                from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
                self.app.query_one(_DO).signal("tool")
            except Exception:  # il-ex-1-exempt: overlay absent during startup; signal is optional; intentional_fire_and_forget
                pass
            self.app._svc_commands.update_anim_hint()
            msg.refresh(layout=True)
            self.app._browse_total += 1
            if not output._user_scrolled_up:
                output.scroll_end_if_pinned(animate=False)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def append_streaming_line(self, tool_call_id: str, line: str) -> None:
        """Append a line to the named streaming block. Event-loop only."""
        block = self.app._active_streaming_blocks.get(tool_call_id)
        if block is None:
            return
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            controller = getattr(self.app._output_panel, "history_window", None)
            if controller is not None:
                controller.schedule()
                return
        prev_bytes = block._bytes_received
        block.append_line(line)
        if prev_bytes == 0 and block._bytes_received > 0:
            self.app._dismiss_turn_warning_banner(byte_arrival=True)
        panel = self._get_output_panel()
        if panel is not None and not panel._user_scrolled_up:
            panel.scroll_end_if_pinned(animate=False)

    def close_streaming_tool_block(
        self,
        tool_call_id: str,
        duration: str,
        is_error: bool = False,
        summary: "Any | None" = None,
        result_lines: "list[str] | None" = None,
        completed_output_raw: "str | None" = None,
    ) -> None:
        """Transition streaming block to COMPLETED state. Event-loop only."""
        block = self._release_active_block(tool_call_id)
        if block is None:
            return
        prev_bytes = block._bytes_received
        if result_lines and not getattr(block, "_history_paged_output", False):
            for _line in result_lines:
                block.append_line(_line)
        if prev_bytes == 0 and block._bytes_received > 0:
            self.app._dismiss_turn_warning_banner(byte_arrival=True)
        # H-TB2-3: cache the untruncated joined payload for the classifier in _completion.py.
        # Per-line _LINE_BYTE_CAP=2000 in _all_plain truncates single-blob results and
        # breaks JSON/SEARCH/diff classification. Stash the raw join on the block so
        # _update_kind_from_classifier can use it.
        try:
            _content_lines = getattr(block, "_content_lines", None)
            if getattr(block, "_history_paged_output", False):
                block._renderer_output_raw = ""
            elif getattr(block, "_history_payload_reservation", None) is not None:
                # Archive completion already reserved and installed the bounded full payload.
                pass
            elif completed_output_raw is not None:
                block._renderer_output_raw = completed_output_raw
            elif block._tool_name in WEB_TOOL_NAMES:
                # Capped display lines cannot establish a complete web envelope.
                block._renderer_output_raw = None
            elif isinstance(_content_lines, list):
                block._renderer_output_raw = "\n".join(_content_lines)
            elif result_lines:
                block._renderer_output_raw = "\n".join(result_lines)
        except Exception:  # il-ex-1-exempt: best-effort cache; classifier falls back to _all_plain; safe to skip
            logger.debug("close_streaming_tool_block: _renderer_output_raw cache failed", exc_info=True)
        block.complete(duration, is_error=is_error)
        # APV-F-2: close any open thinking block so reasoning content after
        # this tool boundary opens a fresh ReasoningPanel instead of
        # appending to the prior one via MessagePanel.append_thinking's
        # auto-attach branch (widgets/message_panel.py:596).
        msg = self.current_message_panel()
        if msg is not None and msg.has_open_thinking_block():
            msg.close_thinking_block()
        if summary is not None:
            panel = getattr(block, "_tool_panel", None)
            if panel is not None:
                panel.set_result_summary_v4(summary)
        self.app._svc_commands.update_anim_hint()
        rec = self._turn_tool_calls.get(tool_call_id)
        if rec is not None:
            try:
                ds = str(duration)
                if ds.endswith("ms"):
                    rec.dur_ms = int(float(ds[:-2]))
                elif ds.endswith("s"):
                    rec.dur_ms = int(float(ds[:-1]) * 1000)
            except Exception:  # il-ex-1-exempt: malformed duration string; dur_ms stays at current value; intentional_fire_and_forget
                pass
            rec.is_error = is_error
        panel = self._get_output_panel()
        if panel is not None and not panel._user_scrolled_up:
            panel.scroll_end_if_pinned(animate=False)
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
            ov = self.app.query_one(DrawbrailleOverlay)
            ov.signal("error" if is_error else "thinking")
        except Exception:  # il-ex-1-exempt: overlay absent; signal is optional; intentional_fire_and_forget
            pass

    def close_streaming_tool_block_with_diff(
        self,
        tool_call_id: str,
        duration: str,
        is_error: bool,
        diff_lines: list[str],
        header_stats: object,
        summary: "Any | None" = None,
    ) -> None:
        """Inject diff into a streaming block's body then complete it. Event-loop only."""
        block = self._release_active_block(tool_call_id)
        if block is None:
            return
        prev_bytes = block._bytes_received
        if not getattr(block, "_history_paged_output", False):
            block.inject_diff(diff_lines, header_stats)
        if prev_bytes == 0 and block._bytes_received > 0:
            self.app._dismiss_turn_warning_banner(byte_arrival=True)
        # H-TB2-3: cache the untruncated joined payload for the classifier in _completion.py.
        # Per-line _LINE_BYTE_CAP=2000 in _all_plain truncates single-blob results and
        # breaks JSON/SEARCH/diff classification. Stash the raw join on the block so
        # _update_kind_from_classifier can use it.
        try:
            _content_lines = getattr(block, "_content_lines", None)
            if getattr(block, "_history_paged_output", False):
                block._renderer_output_raw = ""
            elif getattr(block, "_history_payload_reservation", None) is not None:
                # Archive completion already reserved and installed the bounded full payload.
                pass
            elif isinstance(_content_lines, list):
                block._renderer_output_raw = "\n".join(_content_lines)
            elif diff_lines:
                block._renderer_output_raw = "\n".join(diff_lines)
        except Exception:  # il-ex-1-exempt: best-effort cache; classifier falls back to _all_plain; safe to skip
            logger.debug("close_streaming_tool_block_with_diff: _renderer_output_raw cache failed", exc_info=True)
        block.complete(duration, is_error=is_error)
        if summary is not None:
            panel = getattr(block, "_tool_panel", None)
            if panel is not None:
                panel.set_result_summary_v4(summary)
        rec = self._turn_tool_calls.get(tool_call_id)
        if rec is not None:
            try:
                ds = str(duration)
                if ds.endswith("ms"):
                    rec.dur_ms = int(float(ds[:-2]))
                elif ds.endswith("s"):
                    rec.dur_ms = int(float(ds[:-1]) * 1000)
            except Exception:  # il-ex-1-exempt: malformed duration string; dur_ms stays at current value; intentional_fire_and_forget
                pass
            rec.is_error = is_error
        panel = self._get_output_panel()
        if panel is not None and not panel._user_scrolled_up:
            panel.scroll_end_if_pinned(animate=False)
        try:
            from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
            ov = self.app.query_one(DrawbrailleOverlay)
            ov.signal("error" if is_error else "thinking")
        except Exception:  # il-ex-1-exempt: overlay absent; signal is optional; intentional_fire_and_forget
            pass

    # ------------------------------------------------------------------
    # PlanPanel mutations — event-loop only
    # ------------------------------------------------------------------

    def set_plan_batch(self, batch: "list[tuple[str, str, str, dict]]") -> None:
        """Seed planned_calls from a new tool batch."""
        from hermes_cli.tui.plan_types import PlannedCall, PlanState
        current: list = list(getattr(self.app, "planned_calls", []))
        kept = [c for c in current if c.state in (PlanState.DONE, PlanState.ERROR, PlanState.CANCELLED, PlanState.SKIPPED)]
        new_entries = []
        for tool_call_id, tool_name, label, args in batch:
            try:
                import json as _json
                raw = _json.dumps(args, ensure_ascii=False)
                preview = raw[:60] + ("…" if len(raw) > 60 else "")
            except Exception:  # il-ex-1-exempt: args serialization failure; preview stays empty
                logger.debug("services.tools:995: swallowed", exc_info=True)
                preview = ""
            try:
                from hermes_cli.tui.tool_category import classify_tool
                cat = classify_tool(tool_name).value
            except Exception:  # il-ex-1-exempt: classify_tool unavailable; fallback to "unknown" is correct
                logger.debug("services.tools:1000: swallowed", exc_info=True)
                cat = "unknown"
            new_entries.append(PlannedCall(
                tool_call_id=tool_call_id,
                tool_name=tool_name,
                label=label,
                category=cat,
                args_preview=preview,
                state=PlanState.PENDING,
                started_at=None,
                ended_at=None,
                parent_tool_call_id=None,
                depth=0,
            ))
        self.app.planned_calls = kept + new_entries

    def mark_plan_running(self, tool_call_id: str) -> None:
        """Transition a PENDING PlannedCall to RUNNING. Event-loop only."""
        from hermes_cli.tui.plan_types import PlanState
        items = list(getattr(self.app, "planned_calls", []))
        found = False
        for i, call in enumerate(items):
            if call.tool_call_id == tool_call_id and call.state == PlanState.PENDING:
                items[i] = call.as_running()
                found = True
                break
        if not found:
            logger.debug("mark_plan_running: tool_call_id %s not in plan rows", tool_call_id)
        self.app.planned_calls = items

    def mark_plan_done(self, tool_call_id: str, is_error: bool, dur_ms: int) -> None:
        """Transition a RUNNING or PENDING PlannedCall to DONE or ERROR. Event-loop only."""
        from hermes_cli.tui.plan_types import PlanState
        items = list(getattr(self.app, "planned_calls", []))
        found = False
        for i, call in enumerate(items):
            if call.tool_call_id == tool_call_id and call.state in (PlanState.RUNNING, PlanState.PENDING):
                items[i] = call.as_done(is_error=is_error)
                found = True
                break
        if not found:
            logger.debug("mark_plan_done: tool_call_id %s not in plan rows", tool_call_id)
        self.app.planned_calls = items

    def mark_plan_cancelled(self, tool_call_id: str) -> None:
        """Transition a PENDING or RUNNING PlannedCall to CANCELLED. Event-loop only."""
        from hermes_cli.tui.plan_types import PlanState
        items = list(getattr(self.app, "planned_calls", []))
        found = False
        for i, call in enumerate(items):
            if call.tool_call_id == tool_call_id and call.state in (PlanState.PENDING, PlanState.RUNNING):
                items[i] = call.as_cancelled()
                found = True
                break
        if not found:
            logger.debug("mark_plan_cancelled: tool_call_id %s not in plan rows", tool_call_id)
        self.app.planned_calls = items

    def current_turn_tool_calls(self) -> list[dict]:
        """Return a list of per-turn tool call records (P7 /tools overlay).

        Thread-safe: builds a fresh list of dicts from _ToolCallRecord values.
        """
        return [
            {
                "tool_call_id": r.tool_call_id,
                "parent_tool_call_id": r.parent_tool_call_id,
                "name": r.tool_name or r.label,
                "category": r.category,
                "depth": r.depth,
                "children": list(r.children),
                "start_s": r.start_s,
                "dur_ms": r.dur_ms,
                "is_error": r.is_error,
                "error_kind": r.error_kind,
                "mcp_server": r.mcp_server,
            }
            for r in self._turn_tool_calls.values()
        ]

    def get_reasoning_panel(self) -> "Any | None":
        """Return the active ReasoningPanel, or None."""
        msg = self.current_message_panel()
        if msg is None:
            return None
        return getattr(msg, "_reasoning_panel", None)

    # ------------------------------------------------------------------
    # SM-01..SM-06: Unified tool-call state machine
    # ------------------------------------------------------------------

    def _panel_for_block(self, block: "Any") -> "Any | None":
        """Return the ToolPanel for a block — check _tool_panel attr first, then parent."""
        panel = getattr(block, "_tool_panel", None)
        if panel is not None:
            return panel
        # Lazy imports avoid a circular import with tool_panel.
        from hermes_cli.tui.tool_panel import ToolPanel
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        parent = getattr(block, "parent", None)
        while parent is not None:
            if isinstance(parent, ToolPanel):  # also matches ChildPanel
                return parent
            if isinstance(parent, SubAgentPanel):
                return None
            parent = getattr(parent, "parent", None)
        return None

    def _bind_block_view(self, block: "Any", view: "ToolCallViewState") -> None:
        """Record the concrete view on its block for ToolPanel.on_mount (L-R1)."""
        if block is None:
            return
        current = getattr(block, "_tool_call_view_state", None)
        if current is None or current is view:
            block._tool_call_view_state = view
        else:
            logger.warning(
                "L-R1: block already bound to another view; keeping it (call %s)",
                view.tool_call_id,
            )

    def _associate_tool_panel(self, view: "ToolCallViewState", panel: "Any | None" = None) -> None:
        """Single association operation between a view and its ToolPanel (L-R1)."""
        from hermes_cli.tui.tool_panel import ToolPanel
        if panel is None and view.block is not None:
            panel = self._panel_for_block(view.block)
        if not isinstance(panel, ToolPanel):
            return  # no mounted panel yet, or SubAgentPanel: leave existing behaviour
        bound = getattr(panel, "_view_state", None)
        if bound is not None and bound is not view:
            logger.warning("L-R1: panel already bound to another view (call %s)", view.tool_call_id)
            return
        if view.panel is not None and view.panel is not panel:
            logger.warning("L-R1: view already bound to another panel (call %s)", view.tool_call_id)
            return
        view.panel = panel
        panel._view_state = view
        if view.tool_call_id:
            panel._plan_tool_call_id = view.tool_call_id
        try:
            panel.set_tool_args(dict(view.args))
        except Exception:
            logger.warning("L-R1: set_tool_args failed for %s", view.tool_call_id, exc_info=True)
        panel._attach_axis_watcher(view)
        panel._replay_pending_layout(view)
        panel._sync_footer_streaming(view)
        self._refresh_previewable(view)

    def _refresh_previewable(self, view: "ToolCallViewState") -> None:
        """L-A1: sole writer of view.previewable_renderer.

        True only while the view awaits approval and its panel's BodyPane has a
        previewable renderer installed. TUI thread only.
        """
        installed = None
        pane = getattr(getattr(view, "panel", None), "_body_pane", None)
        if pane is not None:
            installed = getattr(pane, "installed_renderer", None)
        view.previewable_renderer = bool(
            getattr(view, "awaiting_user_input", False)
            and installed is not None
            and getattr(type(installed), "previewable", False)
        )

    def on_installed_renderer_changed(self, body_pane: "Any") -> None:
        """L-A1: BodyPane calls this after it changes installed_renderer."""
        for view in self._tool_views_by_id.values():
            if getattr(getattr(view, "panel", None), "_body_pane", None) is body_pane:
                self._refresh_previewable(view)
                return

    def append_tool_output(self, tool_call_id: str, line: str, *, attempt: "str | None" = None) -> None:
        """Append a line to a streaming block; transition STARTED→STREAMING on first call."""  # il-glyph-exempt: pre-DSR literal
        # TLW-1: strip guardrail marker lines unconditionally — banner is canonical surface.
        if _GUARDRAIL_LINE_RE.match(line):
            global _guardrail_drop_count
            _guardrail_drop_count += 1
            logger.debug("guardrail line suppressed (#%d): %r", _guardrail_drop_count, line[:80])
            return
        view = self._tool_views_by_id.get(tool_call_id)
        # H-ST-2: orphan tool_call_id — no registered view; drop the line rather than
        # falling through to append_streaming_line on an untracked block.
        if view is None:
            logger.debug("append_tool_output orphan: %s; dropping line", tool_call_id)
            return
        if attempt != view.attempt:
            logger.debug("append_tool_output: stale attempt for %s; dropped", tool_call_id)
            return
        if view.state in _TERMINAL_STATES:
            logger.debug("append_tool_output: late chunk on terminal view %s state=%s; dropped",
                         tool_call_id, view.state)
            return
        # F-1: reject lines arriving in non-streaming phases (GENERATED, PENDING, COMPLETING).
        # Concept PHASE: STREAMING may only be entered from STARTED.
        if view is not None and view.state not in _STREAMING_PERMITTED_PHASES:
            logger.warning(
                "append_tool_output: line arrived in unexpected state %s for %s; dropping",
                view.state, tool_call_id,
            )
            return
        if view is not None and view.state == ToolCallState.STARTED:
            self._set_view_state(view, ToolCallState.STREAMING)
        self._capture_history("tool_append", tool_call_id, attempt, line)
        self.append_streaming_line(tool_call_id, line)

    def _make_view_category(self, tool_name: str) -> str:
        try:
            from hermes_cli.tui.tool_category import classify_tool
            return classify_tool(tool_name).value
        except Exception:  # il-ex-1-exempt: classify_tool unavailable at startup; fallback to "unknown" is correct
            logger.debug("services.tools:1108: swallowed", exc_info=True)
            return "unknown"

    def _compute_parent_depth(self, tool_call_id: str) -> "tuple[str | None, int]":
        # GPR-4: parallel top-level calls render flat; subagent children arrive
        # through handle_subagent_event, not through the top-level start path.
        return None, 0

    def _wire_args(self, view: "ToolCallViewState", args: "dict[str, Any]") -> None:
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            from ..transcript.policy import canonical_json_slices
            from ..transcript.resources import utf8_size, CapacityError
            size = 0
            for part in canonical_json_slices(args, history.policy.source_chunk_bytes):
                size += utf8_size(part)
                if size > history.policy.specialized_payload_bytes:
                    break
            old = getattr(view, "_history_arguments_reservation", None)
            if old is not None:
                old.release()
            try:
                if size > history.policy.specialized_payload_bytes:
                    raise CapacityError("Arguments use an archived source")
                view._history_arguments_reservation = history.ledger.reserve("tool-arguments", size * 4)
            except CapacityError:
                logger.debug("History fallback preserves the current view", exc_info=True)
                # Full arguments are captured by tool_start; the UI keeps a locator.
                view._history_arguments_reservation = None
                args = {}
        args_copy = dict(args)
        view.args = args_copy
        if view.block is not None and hasattr(view.block, "_tool_input"):
            view.block._tool_input = args_copy
        if view.panel is not None:
            try:
                view.panel.set_tool_args(args_copy)
            except Exception:  # il-ex-1-exempt: best-effort panel update; panel may not be fully mounted; intentional_fire_and_forget
                pass

    def _unindex_generation(self, gen_index: int, view: "ToolCallViewState") -> None:
        """Remove an adopted generation view from the slot index and its name queue."""
        if self._tool_views_by_gen_index.get(gen_index) is view:
            del self._tool_views_by_gen_index[gen_index]
        queue = getattr(self, "_pending_gen_by_name", {}).get(view.tool_name)
        if queue is not None and gen_index in queue:
            queue.remove(gen_index)

    def _discard_generation(self, gen_index: int, view: "ToolCallViewState", *, removal_done=None) -> None:
        """GPR-1: remove a GENERATED view whose call never started. It has no archive entry.

        No PHASE transition: GENERATED has no legal exit except STARTED.
        """
        if self._tool_views_by_gen_index.get(gen_index) is view:
            del self._tool_views_by_gen_index[gen_index]
        queue = getattr(self, "_pending_gen_by_name", {}).get(view.tool_name)
        if queue is not None and gen_index in queue:
            queue.remove(gen_index)
            if not queue:
                del self._pending_gen_by_name[view.tool_name]
        widget = view.panel or getattr(view.block, "_tool_panel", None) or view.block
        if widget is None:
            if removal_done is not None and not removal_done.done():
                removal_done.set_result(None)
            return

        async def remove_generation() -> None:
            from ..transcript.live import detach_live_shell, release_live_shell
            try:
                acknowledgement = getattr(widget, "_history_mount_ack", None)
                if acknowledgement is not None:
                    await acknowledgement
                if widget.is_attached:
                    await detach_live_shell(widget)
                else:
                    release_live_shell(widget)
                generation = getattr(view.block, "_history_generation_reservation", None)
                if generation is not None:
                    generation.release()
                    view.block._history_generation_reservation = None
            except Exception as error:
                # Keep charges when cleanup fails; the subtree can still own capacity.
                logger.exception("Discarding unstarted generation %d failed", gen_index)
                if removal_done is not None and not removal_done.done():
                    removal_done.set_exception(error)
                return
            if removal_done is not None and not removal_done.done():
                removal_done.set_result(None)

        self.app.run_worker(remove_generation(), exclusive=False)
        self.app._browse_total = max(0, self.app._browse_total - 1)

    def _pop_pending_gen_for(
        self, tool_name: str, gen_index: int | None = None,
        generated_name: "str | None" = None,
        *, exact_only: bool = False,
    ) -> "ToolCallViewState | None":
        """Select and unindex the GENERATED view a start adopts (GPR-3 shared selector).

        An incompatible candidate is discarded through GPR-1 and None is returned.
        """
        by_index = self._tool_views_by_gen_index
        selected, discard = select_generation_candidate(
            by_index, getattr(self, "_pending_gen_by_name", {}), tool_name,
            gen_index=gen_index, generated_name=generated_name, exact_only=exact_only,
        )
        if discard is not None:
            view = by_index.get(discard[0])
            if view is not None:
                self._discard_generation(discard[0], view)
            return None
        if selected is None:
            return None
        view = by_index[selected[0]]
        self._unindex_generation(selected[0], view)
        return view

    def _adopt_selected_generation(
        self, identity: "tuple[Any, ...]", tool_name: str,
    ) -> "ToolCallViewState":
        """GPR-3: adopt exactly the GENERATED view an admission decision selected.

        No fallback search: a missing, non-GENERATED, or incompatible view raises,
        and ingress records the projection failure.
        """
        sequence = identity[-1]
        for index, view in self._tool_views_by_gen_index.items():
            if view.generation_sequence == sequence:
                break
        else:
            raise RuntimeError(f"Selected generation {identity!r} is not indexed")
        if view.state != ToolCallState.GENERATED:
            raise RuntimeError(f"Selected generation {identity!r} is {view.state.value}")
        if generation_widget_signature(view.tool_name) != generation_widget_signature(tool_name):
            raise RuntimeError(f"Selected generation {identity!r} is incompatible with {tool_name!r}")
        self._unindex_generation(index, view)
        return view

    def _discard_selected_generation(self, identity) -> None:
        """ORD-3: discard only the rejected, still-GENERATED admission identity."""
        key, sequence = identity
        index = key[-2]
        view = self._tool_views_by_gen_index.get(index)
        if (view is not None and view.state == ToolCallState.GENERATED
                and view.generation_sequence == sequence and view.tool_name == key[-1]):
            self._discard_generation(index, view)

    def _rename_adopted_generation(
        self, gen_view: "ToolCallViewState", tool_name: str, label: str,
    ) -> None:
        """GPR-3: give a compatible adopted generation its repaired name."""
        gen_view.tool_name = tool_name
        gen_view.label = label
        block = gen_view.block
        if block is None:
            return
        block._tool_name = tool_name
        block._label = label
        header = getattr(block, "_header", None)
        if header is not None:
            header._label = label
            header._tool_name = tool_name
            header._refresh_tool_icon()
            header.refresh()
        panel = getattr(block, "_tool_panel", None)
        from hermes_cli.tui.tool_panel import ToolPanel
        # SubAgentPanel keeps its own header rendering and has no category state.
        if isinstance(panel, ToolPanel):
            from hermes_cli.tui.tool_category import classify_tool, ToolCategory
            panel.remove_class(f"category-{panel._category.value}")
            panel._tool_name = tool_name
            panel._category = classify_tool(tool_name)
            panel.add_class(f"category-{panel._category.value}")
            if hasattr(block, "_should_strip_cwd"):
                block._should_strip_cwd = panel._category == ToolCategory.SHELL

    def open_tool_generation(
        self, gen_index: int, tool_name: str, *,
        new_response: bool = False,
        generation_sequence: "int | None" = None,
    ) -> None:
        """Open a gen-phase block and register a GENERATED view. Event-loop only.

        ``new_response`` (owned by the CLI, GPR-2) discards every GENERATED view
        left from an earlier API response. A GENERATED view at the same slot is
        always discarded (GPR-1).
        """
        if new_response:
            for gi, prior in list(self._tool_views_by_gen_index.items()):
                if prior.state == ToolCallState.GENERATED:
                    self._discard_generation(gi, prior)
        prior = self._tool_views_by_gen_index.get(gen_index)
        if prior is not None and prior.state == ToolCallState.GENERATED:
            self._discard_generation(gen_index, prior)
        if generation_sequence is None:
            # getattr: hand-built service fixtures skip __init__.
            self._local_generation_sequence = getattr(self, "_local_generation_sequence", 0) - 1
            generation_sequence = self._local_generation_sequence

        block_class, _panel_class = generation_widget_signature(tool_name)
        if block_class == "ExecuteCodeBlock":
            block = self.open_execute_code_block(gen_index)
        elif block_class == "WriteFileBlock":
            block = self.open_write_file_block(gen_index, "")
        else:
            block = self.open_gen_block(tool_name)

        now = _time.monotonic()
        turn_start = getattr(self.app, "_turn_start_monotonic", now) or now
        view = ToolCallViewState(
            tool_call_id=None,
            gen_index=gen_index,
            tool_name=tool_name,
            label=(_compose_skill_label(tool_name, None) or get_display_name(tool_name)),
            args={},
            state=ToolCallState.GENERATED,
            block=block,
            panel=getattr(block, "_tool_panel", None) if block else None,
            parent_tool_call_id=None,
            category=self._make_view_category(tool_name),
            depth=0,
            start_s=round(now - turn_start, 4),
            generation_sequence=generation_sequence,
        )
        self._tool_views_by_gen_index[gen_index] = view
        self._bind_block_view(block, view)
        self._associate_tool_panel(view)
        # L-TB-3: register on name-keyed secondary index for O(1) FIFO fallback.
        if not hasattr(self, "_pending_gen_by_name"):
            self._pending_gen_by_name = {}
        self._pending_gen_by_name.setdefault(tool_name, deque()).append(gen_index)

        # Drain any deltas buffered before this generation opened
        pending = self._pending_gen_arg_deltas.pop(gen_index, [])
        for delta, accumulated in pending:
            if block is not None:
                self._feed_generation_delta(block, tool_name, delta, accumulated)

    def _feed_generation_delta(self, block, tool_name, delta, accumulated):
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            from ..transcript.resources import utf8_size, CapacityError
            if getattr(block, "_history_generation_paged", False):
                return
            size = getattr(block, "_history_generation_bytes", 0) + utf8_size(delta)
            if size > history.policy.specialized_payload_bytes:
                block._history_generation_paged = True
                return
            charge = getattr(block, "_history_generation_reservation", None)
            try:
                if charge is None:
                    charge = history.ledger.reserve("generation-preview", 0)
                    block._history_generation_reservation = charge
                charge.resize(size * 4)
            except CapacityError:
                logger.debug("History fallback preserves the current view", exc_info=True)
                # Full arguments use a durable source when the tool starts.
                block._history_generation_paged = True
                return
            block._history_generation_bytes = size
        if hasattr(block, "feed_delta"):
            block.feed_delta(delta)
        if tool_name == "write_file" and hasattr(block, "update_progress"):
            from ..transcript.resources import utf8_size
            written = accumulated if isinstance(accumulated, int) else utf8_size(accumulated)
            block.update_progress(written, written)

    def append_generation_args_delta(
        self, gen_index: int, tool_name: str, delta: str, accumulated: str
    ) -> None:
        """Feed a mounted preview; complete arguments reconstruct omitted previews."""
        view = self._tool_views_by_gen_index.get(gen_index)
        if view is None:
            history = getattr(self.app, "_svc_transcript", None)
            if history is not None and history.enabled is True:
                return  # Preview loss is safe; tool_start captures complete arguments.
            # Missing generation views omit previews; final start reconstructs arguments.
            return
        block = view.block
        if block is not None:
            self._feed_generation_delta(block, tool_name, delta, accumulated)

    def _create_write_fallback(
        self, tool_call_id: str, tool_name: str, args: "dict[str, Any]"
    ) -> "tuple[Any, Any]":
        """Create WriteFileBlock + ToolPanel fallback when no gen block exists."""
        path = args.get("path", "")
        output = self._get_output_panel()
        try:
            from hermes_cli.tui.write_file_block import WriteFileBlock
            from hermes_cli.tui.tool_panel import ToolPanel as _ToolPanel
            from ..transcript.live import reserve_shell
            history = getattr(self.app, "_svc_transcript", None)
            lease = reserve_shell(history, "write") if history is not None and history.enabled is True else None
            block = WriteFileBlock(path=path)
            panel = lease.construct(_ToolPanel, block, tool_name=tool_name) if lease else _ToolPanel(block, tool_name=tool_name)
            panel._plan_tool_call_id = tool_call_id
            # L-RAIL-1: gate accent rail on plan presence
            if self.has_plan_entry_for(tool_call_id):
                try:
                    panel.add_class("tool-panel--accent")
                except Exception:
                    logger.debug(
                        "L-RAIL-1: add_class(tool-panel--accent) failed for %r",
                        tool_call_id,
                        exc_info=True,
                    )
            if output is not None:
                msg = output.current_message or output.new_message()
                msg._mount_nonprose_block(panel)
            self.app._active_streaming_blocks[tool_call_id] = block
            from hermes_cli.tui.agent_phase import Phase as _Phase
            self.app.status_phase = _Phase.TOOL_EXEC
            return block, panel
        except Exception:  # il-ex-1-exempt: failure surfaced via logger.warning above
            logger.warning("_create_write_fallback failed for %s", tool_call_id, exc_info=True)
            return None, None

    def start_tool_call(
        self, tool_call_id: str, tool_name: str, args: "dict[str, Any]",
        gen_index: int | None = None,
        *,
        attempt: "str | None" = None,
        generated_name: "str | None" = None,
        is_retry: bool = False,
        selected_generation: "Any" = ...,
        exact_only: bool = False,
    ) -> None:
        """Adopt a GENERATED view or open a new block; transition to STARTED. Event-loop only.

        ``generated_name`` is the pre-repair name the generation used (GPR-3).
        ``is_retry`` is the CLI's saved retry decision (GPR-2); the service keeps
        its own retry-state calculation. ``selected_generation`` is an admission
        decision: Ellipsis means none was supplied (use the shared selector),
        None means fresh construction, and an identity adopts exactly that view.
        """
        existing = self._tool_views_by_id.get(tool_call_id)
        # Late duplicate start: its token already belongs to the live view or a history view.
        if attempt is not None:
            known = ([existing] if existing is not None else []) + self.history_by_id(tool_call_id)
            if any(v.attempt == attempt for v in known):
                logger.debug("start_tool_call: late duplicate start for %s; dropped", tool_call_id)
                return
        self._note_agent_activity()
        # Preemption: existing live view for same id → archive it
        if existing is not None:
            # M-TB-7: flash is now in _terminalize_tool_view (REMOVED branch) — single source.
            self._terminalize_tool_view(
                tool_call_id,
                terminal_state=ToolCallState.REMOVED,
                is_error=False,
                view=existing,
            )
            # M-ST-6: single flash ("↩ replaced") already communicates preemption to the
            # user; the second "preempted" flash (WARN priority) immediately overwrites it
            # before the user can read it. Removed the redundant second flash.

        label = _compose_skill_label(tool_name, args) or get_display_name(tool_name)
        parent_id, depth = self._compute_parent_depth(tool_call_id)
        category = self._make_view_category(tool_name)

        now = _time.monotonic()
        turn_start = getattr(self.app, "_turn_start_monotonic", now) or now
        start_s = round(now - turn_start, 4)

        # L-R2: a retry never adopts a pending GENERATED view. The service's own
        # retry state stays authoritative over the CLI's ``is_retry`` keyword.
        is_retry = attempt is not None and attempt in self._pending_retry
        if is_retry or selected_generation is None:
            gen_view = None
        elif selected_generation is ...:
            gen_view = self._pop_pending_gen_for(
                tool_name, gen_index=gen_index, generated_name=generated_name,
                exact_only=exact_only)
        else:
            gen_view = self._adopt_selected_generation(selected_generation, tool_name)

        if gen_view is not None and gen_view.tool_name != tool_name:
            self._rename_adopted_generation(gen_view, tool_name, label)

        if gen_view is not None:
            # Adopt gen view: assign id, clear gen_index, update metadata.
            # Populate parent_tool_call_id BEFORE state write so broker callback
            # sees the correct id when on_view_state fires (AXIS-V2-2).
            gen_view.tool_call_id = tool_call_id
            gen_view.gen_index = None  # H7: cleared on adoption
            gen_view.parent_tool_call_id = parent_id
            gen_view.depth = depth
            gen_view.category = category
            gen_view.start_s = start_s

            block = gen_view.block
            self.app._active_streaming_blocks[tool_call_id] = block

            if tool_name in ("write_file", "create_file", "str_replace_editor"):
                path = args.get("path", "")
                if block is not None and hasattr(block, "set_final_path"):
                    block.set_final_path(path)

            from hermes_cli.tui.agent_phase import Phase as _Phase
            self.app.status_phase = _Phase.TOOL_EXEC

            # Register in turn records for current_turn_tool_calls()
            rec = _ToolCallRecord(
                tool_call_id=tool_call_id,
                parent_tool_call_id=parent_id,
                label=label,
                tool_name=tool_name,
                category=category,
                depth=depth,
                start_s=start_s,
                dur_ms=None,
                is_error=False,
                error_kind=None,
                mcp_server=None,
            )
            self._turn_tool_calls[tool_call_id] = rec

            view = gen_view
        else:
            # No gen block — create block now
            if tool_name in ("write_file", "create_file", "str_replace_editor"):
                block, panel = self._create_write_fallback(tool_call_id, tool_name, args)
            else:
                self.open_streaming_tool_block(tool_call_id, label, tool_name=tool_name)
                block = self.app._active_streaming_blocks.get(tool_call_id)
                panel = getattr(block, "_tool_panel", None) if block else None

            view = ToolCallViewState(
                tool_call_id=tool_call_id,
                gen_index=None,
                tool_name=tool_name,
                label=label,
                args={},
                state=ToolCallState.STARTED,
                block=block,
                panel=panel,
                parent_tool_call_id=parent_id,
                category=category,
                depth=depth,
                start_s=start_s,
            )

        # M-TB-4: propagate user overrides from the preempted/prior view to the new view.
        _copy_user_overrides(existing, view)

        # Wire args (copies into view.args, block._tool_input, panel.set_tool_args)
        self._wire_args(view, args)

        # Propagate plan id to panel if present
        if view.panel is not None and hasattr(view.panel, "_plan_tool_call_id"):
            view.panel._plan_tool_call_id = tool_call_id

        view.attempt = attempt
        if is_retry:
            stored = self._pending_retry.pop(attempt)
            view.retry_of = stored
            view.retry_count = stored.retry_count + 1
        self._tool_views_by_id[tool_call_id] = view
        self._bind_block_view(view.block, view)
        # A fresh write panel has not mounted its block back-reference yet.
        self._associate_tool_panel(view, view.panel)
        # PG-1: route through _set_view_state so broker fires mark_plan_running
        self._set_view_state(view, ToolCallState.STARTED)
        self._capture_history("tool_start", tool_call_id, attempt, tool_name, args, parent_id, view.panel or view.block)

    def complete_tool_call(
        self,
        tool_call_id: str,
        tool_name: str,
        args: "dict[str, Any]",
        raw_result: str,
        *,
        is_error: bool,
        summary: "Any | None",
        diff_lines: "list[str] | None" = None,
        header_stats: "Any | None" = None,
        result_lines: "list[str] | None" = None,
        duration: "str | None" = None,
        attempt: "str | None" = None,
    ) -> None:
        """Transition a tool call to DONE/ERROR; close its block. Event-loop only."""
        view = self._tool_views_by_id.get(tool_call_id)
        if view is None and self.history_by_id(tool_call_id):
            # Late completion for an archived attempt: no live view, no plan mutation (concept rule 4).
            logger.debug("complete_tool_call: late event for archived %s; dropped", tool_call_id)
            return
        if view is not None and attempt != view.attempt:
            logger.debug("complete_tool_call: stale attempt for %s; dropped", tool_call_id)
            return
        if view is None:
            logger.warning("complete_tool_call: no view for %s; recording dur=0 on plan",
                         tool_call_id)
            self.mark_plan_done(tool_call_id, is_error=is_error, dur_ms=0)
            return

        self._note_agent_activity()
        # APV-C-5: clear approval-pending state on result arrival.
        if getattr(view, "awaiting_user_input", False):
            view.awaiting_user_input = False
            self._refresh_previewable(view)
            block = view.block
            if block is not None and hasattr(block, "set_awaiting_approval"):
                block.set_awaiting_approval(False)

        # Compute duration from block start time
        block = self.app._active_streaming_blocks.get(tool_call_id)
        dur_ms = 0
        if block is not None:
            started_at = getattr(block, "_stream_started_at", None)
            if started_at is not None:
                try:
                    dur_ms = max(0, int((_time.monotonic() - float(started_at)) * 1000))
                except Exception:  # il-ex-1-exempt: malformed start timestamp; dur_ms=0 fallback is correct; intentional_fire_and_forget
                    pass
        dur_str = duration or f"{dur_ms}ms"

        terminal_state = ToolCallState.ERROR if is_error else ToolCallState.DONE

        # H-2: enter COMPLETING before classifier/body close so KIND resolution
        # is gated by PHASE per concept §"Coupling table"; _TERMINAL_STATES
        # excludes COMPLETING so _set_view_state won't guard against this write.
        self._set_view_state(view, ToolCallState.COMPLETING)

        history = getattr(self.app, "_svc_transcript", None)
        original_summary = summary
        if history is not None and history.enabled is True:
            from ..transcript.live import bounded_summary
            summary = bounded_summary(summary, history.policy)
        if history is not None and history.enabled is True and block is not None:
            from ..transcript.resources import utf8_size, CapacityError
            size = utf8_size(raw_result)
            ingress = getattr(self.app, '_stream_ingress', None)
            captured = history._entries.get(view.archive_entry_id, {}) if ingress is not None and ingress.applying else {}
            paged = size > history.policy.specialized_payload_bytes or bool(captured.get('metadata', {}).get('paged_output'))
            if not paged:
                try:
                    # Full-payload rendering can retain source, classifier, and render copies.
                    block._history_payload_reservation = history.ledger.reserve("specialized-renderer", size * 4)
                    block._renderer_output_raw = raw_result
                except CapacityError:
                    logger.debug("History fallback preserves the current view", exc_info=True)
                    paged = True
            block._history_paged_output = paged
            if paged:
                for name in ("_content_lines", "_all_plain", "_plain_lines", "_all_rich"):
                    values = getattr(block, name, None)
                    if isinstance(values, list):
                        values.clear()
                block._renderer_output_raw = ""

        if diff_lines is not None:
            self.close_streaming_tool_block_with_diff(
                tool_call_id, dur_str, is_error, diff_lines, header_stats, summary=summary
            )
        else:
            self.close_streaming_tool_block(
                tool_call_id, dur_str, is_error=is_error, summary=summary,
                result_lines=result_lines,
                completed_output_raw=raw_result if tool_name == "read_file" or tool_name in WEB_TOOL_NAMES else None,
            )

        # TB-H3: mirror stderr evidence onto view before ERROR transition so
        # pick_err_body_widget sees real data when _apply_layout fires.
        if is_error and summary is not None:
            raw_tail: str = getattr(summary, "stderr_tail", "") or ""
            if raw_tail:
                if history is not None and history.enabled is True:
                    raw_tail = raw_tail[-history.policy.source_chunk_bytes // 4:]
                view.stderr_tail = tuple(raw_tail.splitlines())
                view.payload = raw_tail
            # If raw_tail is empty, view.stderr_tail stays () and view.payload stays "".
            # pick_err_body_widget will return EmptyOutputWidget() — correct per concept fallback.
            _category = _classify_error(raw_tail or None, getattr(summary, "exit_code", None))
            set_axis(view, "error_category", _category)

        self._capture_history("tool_complete", tool_call_id, attempt, raw_result,
            tool_completion_metadata(is_error, dur_ms, summary,
                kind=getattr(getattr(view.kind, "kind", view.kind), "value", None),
                paged_output=bool(getattr(block, "_history_paged_output", False)),
                user_kind_override=getattr(view.user_kind_override, "value", view.user_kind_override),
                user_collapse_override=view.user_collapse_override),
            diff_lines if diff_lines is not None else result_lines,
            diff_lines is None and result_lines is None, getattr(original_summary, "stderr_tail", "") or "")
        self._terminalize_tool_view(
            tool_call_id,
            terminal_state=terminal_state,
            is_error=is_error,
            view=view,
            dur_ms=dur_ms,
        )

    def cancel_tool_call(
        self,
        tool_call_id: "str | None" = None,
        gen_index: "int | None" = None,
        *,
        generated_name: "str | None" = None,
    ) -> "asyncio.Future | None":
        """Cancel a GENERATED (by gen_index) or live (by tool_call_id) view.

        SLI-3: with ``generated_name``, only a GENERATED view with that original
        name is discarded. An absent, adopted, or differently named view is a no-op.
        """
        removal_done = None
        if gen_index is not None:
            gen_view = self._tool_views_by_gen_index.get(gen_index)
            generated = gen_view is not None and gen_view.state == ToolCallState.GENERATED
            if generated_name is None or (generated and gen_view.tool_name == generated_name):
                if generated:
                    if tool_call_id is None:
                        removal_done = asyncio.get_running_loop().create_future()
                    self._discard_generation(gen_index, gen_view, removal_done=removal_done)
                self._pending_gen_arg_deltas.pop(gen_index, None)  # M-ST-2: drain buffered deltas on cancel
        if tool_call_id is not None:
            view = self._tool_views_by_id.get(tool_call_id)
            if view is not None:
                # M-TB2-6: do NOT clobber view.kind on cancel; renderer routing falls back
                # to payload.category (streaming-tier path), matching what the user just saw.
                self._terminalize_tool_view(
                    tool_call_id,
                    terminal_state=ToolCallState.CANCELLED,
                    is_error=False,
                    view=view,
                )
        return removal_done

    def _release_active_block(self, tool_call_id: str) -> "Any | None":
        """Pop the call's active block and update the tool name and phase. Event-loop only.

        The popped entry is the open-call unit (_open_tool_count reads the
        map). Returns the popped block, or None.
        """
        block = self.app._active_streaming_blocks.pop(tool_call_id, None)
        if block is None:
            return None
        view = self._tool_views_by_id.get(tool_call_id)
        tool_name = view.tool_name if view is not None else getattr(block, "_tool_name", "")
        if self._open_tool_count == 0 or self.app._active_tool_name == tool_name:
            self.app._active_tool_name = ""
        if self._open_tool_count == 0:
            from hermes_cli.tui.agent_phase import Phase as _Phase
            if getattr(self.app, "agent_running", False):
                self.app.status_phase = _Phase.REASONING
            else:
                self.app.status_phase = _Phase.IDLE
        return block

    def _terminalize_tool_view(
        self,
        tool_call_id: str,
        *,
        terminal_state: "ToolCallState",
        is_error: bool,
        view: "ToolCallViewState",
        dur_ms: int = 0,
    ) -> None:
        """Move view to terminal state, archive to history.

        Plan-state updates fire via _set_view_state → broker.on_view_state;
        REMOVED/preemption paths go through broker's pass clause (no plan update).
        """
        # M-TB-7: FC-2 race-loser flash is the single source of truth here, not in callers.
        if terminal_state == ToolCallState.REMOVED:
            try:
                panel = getattr(view, "panel", None)
                if panel is not None and hasattr(self.app, "feedback"):
                    self.app.feedback.flash(
                        f"tool-header::{tool_call_id}",
                        "↩ replaced",  # il-glyph-exempt: pre-DSR literal
                        duration=0.35,
                        tone="err-enter",
                    )
            except Exception:  # il-ex-1-exempt: preemption flash is decorative; safe to skip; intentional_fire_and_forget
                pass
        # L-TB-4: assign dur_ms before _set_view_state so broker sees correct value.
        if dur_ms:
            view.dur_ms = dur_ms
        # PDD-3: cancel and preemption never reach a close method; release here.
        self._release_active_block(tool_call_id)
        # PG-1: route through _set_view_state so broker fires and hint clears
        self._capture_history("tool_terminal", tool_call_id, view.attempt, terminal_state.name)
        self._set_view_state(view, terminal_state)
        self._tool_views_by_id.pop(tool_call_id, None)

        hist = self._tool_views_history_by_id.setdefault(tool_call_id, [])
        hist.append(view)
        if len(hist) > 10:
            del hist[0]

    def live_by_id(self, tool_call_id: str) -> "ToolCallViewState | None":
        """Return the live (non-terminal) view for tool_call_id, or None."""
        return self._tool_views_by_id.get(tool_call_id)

    def history_by_id(self, tool_call_id: str) -> "list[ToolCallViewState]":
        """Return a copy of the terminal-state history list for tool_call_id."""
        return list(self._tool_views_history_by_id.get(tool_call_id, []))

    def restore_archived_attempt(self,descriptor,panel):
        """Restore only a requested same-capture failed runtime attempt."""
        from ..tool_category import spec_for
        history = self.app._svc_transcript
        metadata = descriptor['metadata']
        call_id = metadata.get('tool_call_id')
        if (descriptor['kind']!='tool' or descriptor['capture_id']!=history.capture_id
                or descriptor['session_id']!=history.store.session_id or metadata.get('phase')!='ERROR'
                or not call_id or not metadata.get('arguments_source_id')):
            return None
        known = next((view for view in self.history_by_id(call_id)
                      if view.archive_entry_id==descriptor['entry_id']),None)
        if known is not None:
            if known.attempt!=metadata.get('attempt'):
                return None
            known.panel = known.block = panel
            return known
        view = ToolCallViewState(tool_call_id=call_id,gen_index=None,tool_name=metadata.get('tool_name'),
            label=metadata.get('tool_name') or '',args={},state=ToolCallState.ERROR,block=panel,panel=panel,
            parent_tool_call_id=None,category=spec_for(metadata.get('tool_name') or '').category,
            depth=0,start_s=0,attempt=metadata.get('attempt'),archive_entry_id=descriptor['entry_id'],
            arguments_source_id=metadata['arguments_source_id'])
        self._tool_views_history_by_id.setdefault(call_id,[]).append(view)
        return view

    def release_history_views(self, nodes) -> None:
        """Keep durable attempt identity while dropping detached UI ownership."""
        for attempts in self._tool_views_history_by_id.values():
            for view in attempts:
                if any(view.block is node or view.panel is node for node in nodes):
                    generation = getattr(view.block, "_history_generation_reservation", None)
                    if generation is not None:
                        generation.release()
                    arguments = getattr(view, "_history_arguments_reservation", None)
                    if arguments is not None:
                        arguments.release()
                        view._history_arguments_reservation = None
                    reservation = getattr(view.block, "_history_payload_reservation", None)
                    if reservation is not None:
                        reservation.release()
                    view.block = view.panel = None
                    view.args = {}
                    view.payload = ""
                    view.stderr_tail = ()
                    view._watchers.clear()
                if view.retry_of is not None and view.retry_of.panel is None:
                    view.retry_of_entry_id = view.retry_of.archive_entry_id
                    view.retry_of = None
        # Passive entries use the archive after their UI shells detach.
        for call_id, attempts in tuple(self._tool_views_history_by_id.items()):
            retained = [view for view in attempts if view.panel is not None or view.block is not None]
            if retained:
                self._tool_views_history_by_id[call_id] = retained
            else:
                self._tool_views_history_by_id.pop(call_id, None)

    def _retry_flash(self, tool_call_id: str, text: str, tone: str = "error") -> None:
        """L-R2: flash retry feedback; the feedback service may be absent or shutting down."""
        from hermes_cli.tui.services.feedback import NORMAL
        try:
            self.app.feedback.flash(
                f"tool-retry::{tool_call_id}", text,
                duration=1.2, tone=tone, priority=NORMAL,
            )
        except Exception:
            logger.debug("_retry_flash: feedback unavailable", exc_info=True)

    def _cleanup_retry(self, tool_call_id: str, attempt: str) -> None:
        """L-R2: clear retry bookkeeping on the event loop."""
        self._retry_inflight.discard(tool_call_id)
        self._pending_retry.pop(attempt, None)

    def _retry_view_for(self, tool_call_id: str, attempt: str) -> "tuple[ToolCallViewState | None, bool]":
        """Return (view, is_live) for the retry attempt, searching live then history."""
        live = self.live_by_id(tool_call_id)
        if live is not None and live.attempt == attempt:
            return live, True
        for v in self.history_by_id(tool_call_id):
            if v.attempt == attempt:
                return v, False
        return None, False

    def _retry_failed(self, tool_call_id: str, attempt: str, view: "ToolCallViewState", exc_text: str) -> None:
        """L-R2 step 7a: worker raised. Event-loop only."""
        import json as _json
        self._retry_flash(tool_call_id, f"Retry failed: {exc_text}")
        new_view, is_live = self._retry_view_for(tool_call_id, attempt)
        if new_view is not None and is_live:
            failure_text = _json.dumps(
                {"error": f"Error executing tool '{view.tool_name}': {exc_text}"},
                ensure_ascii=False,
            )
            self.complete_tool_call(
                tool_call_id, view.tool_name, view.args, failure_text,
                is_error=True, summary=None, attempt=attempt,
            )

    def _retry_returned(self, tool_call_id: str, attempt: str) -> None:
        """L-R2 step 7b: agent.retry_tool returned. Event-loop only."""
        new_view, _ = self._retry_view_for(tool_call_id, attempt)
        if new_view is None:
            self._retry_flash(tool_call_id, "Retry failed to start")

    def retry_tool_call(self, tool_call_id: str, view: "ToolCallViewState") -> None:
        """L-R2: re-run the bound ERROR attempt on the agent; show a new attempt panel.

        Event-loop only. The result does not enter model history.
        """
        from agent.attempt_token import new_attempt_token
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread

        # 1. The bound view must be a retryable ERROR attempt still in history.
        if (
            view.tool_name is None
            or not any(v is view for v in self.history_by_id(tool_call_id))
            or view.state is not ToolCallState.ERROR
        ):
            self._retry_flash(tool_call_id, "per-tool retry unavailable")
            return
        cli = self.app.cli
        # 2. Never retry beside a running turn.
        if self.app.agent_running or cli._agent_running:
            self._retry_flash(tool_call_id, "Cannot retry while agent is running")
            return
        # 3. Agent must exist.
        agent = cli.agent
        if agent is None:
            self._retry_flash(tool_call_id, "agent unavailable")
            return
        # 4. One retry in flight per tool call.
        if tool_call_id in self._retry_inflight:
            self._retry_flash(tool_call_id, "retry already running")
            return
        self._retry_inflight.add(tool_call_id)
        attempt = None
        try:
            attempt = new_attempt_token()
            # 5-6. Record the bound view; capture thread-local callbacks; start the worker.
            self._pending_retry[attempt] = view
            ingress = getattr(self.app, '_stream_ingress', None)
            if ingress is not None:
                ingress.register_retry(attempt, view.archive_entry_id, view.parent_tool_call_id)
            approval_callback = cli._approval_callback
            sudo_password_callback = cli._sudo_password_callback
            name = view.tool_name
            args = dict(view.args)
            task_id = cli.session_id
            app = self.app

            def _worker() -> None:
                try:
                    history = getattr(app, "_svc_transcript", None)
                    if history is not None and history.enabled is True and view.arguments_source_id is not None:
                        from ..transcript.live import archived_arguments
                        with archived_arguments(history, view.arguments_source_id) as restored:
                            agent.retry_tool(name, restored, tool_call_id, attempt, task_id=task_id,
                                             approval_callback=approval_callback,
                                             sudo_password_callback=sudo_password_callback)
                    else:
                        agent.retry_tool(
                            name, args, tool_call_id, attempt, task_id=task_id,
                            approval_callback=approval_callback,
                            sudo_password_callback=sudo_password_callback,
                        )
                    safe_call_from_thread(app, self._retry_returned, tool_call_id, attempt)
                except Exception as exc:
                    logger.exception("retry_tool_call: worker failed for %s", tool_call_id)
                    safe_call_from_thread(app, self._retry_failed, tool_call_id, attempt, view, str(exc))
                finally:
                    safe_call_from_thread(app, self._cleanup_retry, tool_call_id, attempt)

            app.run_worker(_worker, thread=True)
        except Exception as exc:
            logger.exception("retry_tool_call: dispatch failed for %s", tool_call_id)
            self._retry_flash(tool_call_id, f"Retry failed: {exc}")
            self._cleanup_retry(tool_call_id, attempt)

    # --- APV-C-1: approval-pending state ---

    def live_awaiting_view(self) -> "ToolCallViewState | None":
        """APV-OP-1: return the first live view where awaiting_user_input=True, or None."""
        for view in self._tool_views_by_id.values():
            if getattr(view, "awaiting_user_input", False):
                return view
        return None

    def mark_awaiting_user_input(self, tool_id: "str | None", value: bool) -> None:
        """Set awaiting_user_input on the live view for tool_id, and propagate to block.

        APV-C-1: called from the TUI thread via call_from_thread when the write-approval
        overlay opens (value=True) or closes (value=False).
        No-op when tool_id is None or no live view is found.
        """
        if tool_id is None:
            return
        view = self._tool_views_by_id.get(tool_id)
        if view is None:
            logger.debug("mark_awaiting_user_input: no live view for %s", tool_id)
            return
        view.awaiting_user_input = value
        self._refresh_previewable(view)
        block = view.block
        if block is not None and hasattr(block, "set_awaiting_approval"):
            block.set_awaiting_approval(value)

    def mark_tool_denied(self, tool_id: "str | None") -> None:
        """APV-DM-1: set denied=True and clear awaiting_user_input atomically.

        Called on the deny path instead of mark_awaiting_user_input(id, False).
        No-op when tool_id is None or no live view is found.
        """
        if tool_id is None:
            return
        view = self._tool_views_by_id.get(tool_id)
        if view is None:
            logger.debug("mark_tool_denied: no live view for %s", tool_id)
            return
        view.denied = True
        view.awaiting_user_input = False
        self._refresh_previewable(view)
        block = view.block
        if block is not None and hasattr(block, "set_denied"):
            block.set_denied()

    # --- lifecycle hooks ---

    def wire_hooks(self, hooks: "AgentLifecycleHooks") -> None:
        """A-6: register this service's lifecycle hooks with the shared hooks registry."""
        hooks.register("on_turn_end_any", self.lc_drain_gen_queue, owner=self.app, priority=100, name="drain_gen_queue")
        # M-ST-3: priority=110 so this runs after lc_drain_gen_queue (100) — drain sees
        # the gen queue before per-turn state is wiped. Higher priority = runs later.
        hooks.register("on_turn_end_any", self.lc_clear_turn_state, owner=self.app, priority=110, name="clear_turn_state")

    def lc_drain_gen_queue(self, **_: object) -> None:
        """Lifecycle hook: drain _pending_gen_queue on turn end."""
        pending = getattr(self.app.cli, "_pending_gen_queue", None)
        if pending:
            for block in pending:
                try:
                    block.remove()
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore; intentional_fire_and_forget
                    pass
            pending.clear()
        # M-ST-2: also prune stale _pending_gen_arg_deltas for gen_indexes no longer live.
        stale_keys = [k for k in self._pending_gen_arg_deltas if k not in self._tool_views_by_gen_index]
        for k in stale_keys:
            self._pending_gen_arg_deltas.pop(k, None)

    def lc_clear_turn_state(self, **_: object) -> None:
        """Lifecycle hook: clear per-turn state on turn end.

        M-ST-3: _turn_tool_calls grows without bound across turns. _subagent_panels
        and _nested_child_panels_by_tool_call_id are pruned to live tool_call_ids only.
        """
        self._turn_tool_calls.clear()
        # Prune panels whose tool_call_id is no longer in _tool_views_by_id
        live = set(self._tool_views_by_id)
        self._subagent_panels = {k: v for k, v in self._subagent_panels.items() if k in live}
        self._nested_child_panels_by_tool_call_id = {
            k: v for k, v in self._nested_child_panels_by_tool_call_id.items() if k in live
        }
        # H-TB-3: prune stale GENERATED views that never advanced to STARTED.
        stale_gen = [
            (gi, v) for gi, v in list(self._tool_views_by_gen_index.items())
            if v.state == ToolCallState.GENERATED
        ]
        for gi, v in stale_gen:
            self._discard_generation(gi, v)  # GPR-1: also removes the unstarted panel
        # Rebuild name-deque to remove gen_indexes no longer present.
        live_gen = set(self._tool_views_by_gen_index)
        for name, q in list(self._pending_gen_by_name.items()):
            drained = [gi for gi in q if gi in live_gen]
            if drained:
                from collections import deque as _deque
                self._pending_gen_by_name[name] = _deque(drained)
            else:
                del self._pending_gen_by_name[name]
        # H-TB-3: cap history dict at _HISTORY_MAX_IDS (LRU eviction by insertion order).
        while len(self._tool_views_history_by_id) > _HISTORY_MAX_IDS:
            oldest = next(iter(self._tool_views_history_by_id))
            del self._tool_views_history_by_id[oldest]
        # L-TB-5: reset guardrail drop counter per turn for per-turn observability.
        global _guardrail_drop_count
        _guardrail_drop_count = 0


def wait_for_retry_clear(app: "Any", timeout: float = 30.0, poll: float = 0.1,
                         should_exit: "Callable[[], bool] | None" = None) -> bool:
    """L-R2: block the CLI thread until no runtime retry is in flight.

    Returns True if clear, False on timeout or shutdown. Flashes "Retry running, wait"
    once on the first poll that finds a retry in flight.
    """
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread
    deadline = _time.monotonic() + timeout
    flashed = False
    while not app.can_start_turn():
        if not getattr(app, "is_running", False) or (should_exit is not None and should_exit()):
            return False
        if not flashed:
            flashed = True
            ids = list(app._svc_tools._retry_inflight)
            if ids:
                safe_call_from_thread(app, app._svc_tools._retry_flash, ids[0], "Retry running, wait", tone="info")
        if _time.monotonic() >= deadline:
            return False
        _time.sleep(poll)
    return True
