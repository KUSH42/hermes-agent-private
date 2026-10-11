"""Tool panel grouping — v2 CSS-class virtual grouping + v4 ToolGroup widget.

Architecture: tui-tool-panel-v2-spec.md §7 (CSS virtual grouping, always active).
             tui-tool-panel-v4-D-toolgroup.md (widget grouping, behind config flag).

Virtual grouping (v2 path, always on):
  CSS classes `group-id-{hex}` + `tool-panel--grouped` tagged on sibling ToolPanels.
  No DOM containers, no reparenting.

Widget grouping (v4 path, `display.tool_group_widget: true`):
  ToolGroup(Widget) wraps grouped panels with a GroupHeader + GroupBody.
  Async reparenting via @work(exclusive=False) on MessagePanel after initial mount.
  Reparenting is the one permitted place where ToolPanels are moved between containers
  (sub-spec D §3.2 invariant). Only fires for completed (non-streaming) panels.

Rules (first match wins):
  1. Diff attachment: patch/write_file/create_file ← diff
  2. Search + open: SEARCH ← FILE whose path ∈ result_paths
  3. Shell pipeline: consecutive SHELL panels within 250ms or chained
  3b. Search batch: consecutive SEARCH panels
  Rule 4 (same-path chain) DROPPED in v4 widget path (kept in v2 CSS path).
"""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.message import Message
from textual.widget import Widget

from hermes_cli.tui.constants import GLYPH_ERR, GLYPH_WARN
from hermes_cli.tui.resize_utils import THRESHOLD_TOOL_NARROW, crosses_threshold
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_blocks._exhaustive import assert_exhaustive

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

# Summary rule constants
RULE_DIFF_ATTACH = 1
RULE_SEARCH_OPEN = 2
RULE_SHELL_PIPE = 3
RULE_SEARCH_BATCH = 31  # "3b" in spec
RULE_SHELL_BATCH  = 32  # temporal cluster without pipeline operators
RULE_FILE_EDIT    = 4   # read followed by write on the same path

# Regex detecting shell pipeline/logic operators (|, ||, &&, ;) in command strings.
_PIPELINE_OPS_RE = re.compile(r"(?:&&|\|\||;|(?<!\|)\|(?!\|))")
_FILE_WRITE_TOOLS = frozenset({"patch", "write_file", "create_file", "edit_file", "str_replace_editor"})
_FILE_READ_TOOLS  = frozenset({"read_file", "view"})

# PG-3: heuristic regex for streaming error lines (advisory; overwritten at terminal)
_STREAMING_ERR_RE = re.compile(
    r"(?:^|\W)(Error|error|Traceback|FATAL|Exception)(?:\W|:|$)"
)  # TB3-20: re.search()-based; use search() not match() at call site


# ---------------------------------------------------------------------------
# Semantic label helpers (v3 Phase B — §5.7)
# ---------------------------------------------------------------------------


def group_semantic_label(members: list) -> str:
    """Derive a semantic label from member tool names (dedup + count).

    Examples:
      patch × 2
      patch+diff · input_widget.py
      search+patch+write
    """
    labels = sorted({getattr(m, "_tool_name", "") for m in members if getattr(m, "_tool_name", "")})
    if not labels:
        return f"{len(members)} tools"
    if len(labels) == 1:
        count = len(members)
        return f"{labels[0]} × {count}" if count > 1 else labels[0]
    joined = "+".join(labels[:3])
    return joined if len(labels) <= 3 else joined + "+…"


def group_path_hint(members: list) -> str | None:
    """Return a single common basename if all members share the same file path."""
    paths: list[str] = []
    for m in members:
        args = getattr(m, "_tool_args", None) or {}
        p = args.get("path") or args.get("file_path") or args.get("target")
        if p:
            paths.append(str(p))
    if not paths:
        return None
    basenames = {os.path.basename(p) for p in paths}
    if len(basenames) == 1:
        return basenames.pop()
    return None


# ---------------------------------------------------------------------------
# Config guards
# ---------------------------------------------------------------------------


def _grouping_enabled() -> bool:
    """Return False when HERMES_TOOL_GROUPING=0 or display.tool_grouping: false."""
    env = os.environ.get("HERMES_TOOL_GROUPING", "1").lower().strip()
    if env in ("0", "false", "no"):
        return False
    try:
        from hermes_cli.config import read_raw_config
        cfg = read_raw_config()
        return bool(cfg.get("display", {}).get("tool_grouping", True))
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        return True



# ---------------------------------------------------------------------------
# PG-4: ToolGroupState + helper
# ---------------------------------------------------------------------------


try:
    from enum import StrEnum as _StrEnum
except ImportError:  # il-ex-1-exempt: optional dependency; fallback behaviour is correct
    from enum import Enum as _StrEnum  # type: ignore[assignment]


class ToolGroupState(_StrEnum):
    PENDING   = "pending"
    RUNNING   = "running"
    DONE      = "done"
    ERR       = "err"
    CANCELLED = "cancelled"


_TERMINAL_GROUP_STATES = frozenset({
    ToolGroupState.DONE,
    ToolGroupState.ERR,
    ToolGroupState.CANCELLED,
})

# GHF-M1: group-state → (glyph, style) for outcome column.
_OUTCOME_GLYPH: dict[str, tuple[str, str]] = {
    "done":      ("✓", "green"),      # il-tok-1-exempt: semantic outcome colors, no SkinColors token defined  # il-glyph-exempt: pre-DSR literal
    "err":       (GLYPH_ERR, "bold red"), # il-tok-1-exempt: semantic outcome colors, no SkinColors token defined
    "cancelled": ("–", "dim"),
}


def _recompute_group_state(
    children: list,
    *,
    current_state: "str | None" = None,
) -> str:
    """Derive group terminal state from child _view_state values.

    M-TB-1: only ERR is sticky. DONE/CANCELLED groups can re-derive if a child
    is retried (e.g. RUNNING after a previous terminal), so they no longer
    early-return here.
    """
    if current_state == ToolGroupState.ERR:
        return current_state

    raw_states = [
        getattr(getattr(c, "_view_state", None), "state", None)
        for c in children
    ]
    states = {s for s in raw_states if s is not None}
    if not states:
        return ToolGroupState.PENDING

    if ToolCallState.ERROR in states:
        return ToolGroupState.ERR

    # DA-C: REMOVED is terminal (concept §834); include alongside DONE/ERROR/CANCELLED.
    terminal = {
        ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED,
        ToolCallState.REMOVED,
    }
    if not states <= terminal:
        if any(s in (ToolCallState.STARTED, ToolCallState.STREAMING,
                     ToolCallState.COMPLETING) for s in states):
            return ToolGroupState.RUNNING
        # GENERATED is pre-started; treat as pending/not-yet-running.
        recognised_non_terminal = {
            ToolCallState.STARTED, ToolCallState.STREAMING,
            ToolCallState.COMPLETING, ToolCallState.GENERATED,
        }
        for s in states:
            if s not in terminal and s not in recognised_non_terminal:
                assert_exhaustive(s)  # type: ignore[arg-type]
        return ToolGroupState.PENDING

    # M-TB2-7: REMOVED is a preemption flavour; counts as CANCEL for group rollup
    # (concept §"ToolGroup / PlanSyncBroker"). A group with {DONE, REMOVED} resolves
    # to CANCELLED, not DONE.
    if ToolCallState.CANCELLED in states or ToolCallState.REMOVED in states:
        return ToolGroupState.CANCELLED
    return ToolGroupState.DONE


# ---------------------------------------------------------------------------
# GroupBody
# ---------------------------------------------------------------------------


class GroupBody(Widget):
    """Container for child ToolPanels. Indented 2 cells. Shown/hidden with group."""

    DEFAULT_CSS = """
    GroupBody {
        height: auto;
        padding-left: 2;
        layout: vertical;
    }
    """
    _content_type: str = "tool-group"


# ---------------------------------------------------------------------------
# GroupOverflowChip — shown when ToolGroup applies per-tier cap (M-8)
# ---------------------------------------------------------------------------

from textual.widgets import Static as _Static


class GroupOverflowChip(_Static):
    """M-8: focusable overflow chip shown when per-tier cap hides children.

    Displays '…+N more children · N_err errors · N_running running'.
    Enter key expands group to HERO tier to show all children.

    _is_overflow_chip = True sentinel used by IL-GROUP-CAP-1 gate.
    """

    DEFAULT_CSS = """
    GroupOverflowChip {
        height: 1;
        color: $text-muted;
        text-style: dim;
    }
    GroupOverflowChip:focus {
        background: $boost;
    }
    """

    _is_overflow_chip: bool = True
    can_focus: bool = True

    BINDINGS = [
        Binding("enter", "expand_to_hero", "expand group", show=False),
    ]

    def __init__(self, overflow_count: int, err_count: int = 0, running_count: int = 0, **kwargs: object) -> None:
        self._overflow_count = overflow_count
        self._err_count = err_count
        self._running_count = running_count
        text = self._build_text(overflow_count, err_count, running_count)
        super().__init__(text, **kwargs)

    @staticmethod
    def _build_text(overflow_count: int, err_count: int, running_count: int) -> str:
        parts = [f"…+{overflow_count} more children"]  # il-glyph-exempt: ellipsis is intentional
        if err_count > 0:
            parts.append(f"{err_count} errors")
        if running_count > 0:
            parts.append(f"{running_count} running")
        return " \xb7 ".join(parts)

    def render(self) -> "object":
        """Return Rich Text built from stored counts (works unmounted for tests)."""
        from rich.text import Text
        return Text(self._build_text(self._overflow_count, self._err_count, self._running_count))

    def action_expand_to_hero(self) -> None:
        """Expand owning ToolGroup to HERO tier so all children are visible."""
        try:
            group = self.parent.parent  # GroupOverflowChip → GroupBody → ToolGroup
            if hasattr(group, "expand_to_hero"):
                group.expand_to_hero()
        except Exception:  # il-ex-1-exempt: expansion is best-effort; group may be detached
            _log.debug("GroupOverflowChip.action_expand_to_hero failed", exc_info=True)


# ---------------------------------------------------------------------------
# GroupHeader
# ---------------------------------------------------------------------------


class GroupHeader(Widget):
    """Single-line group header: '  ┊ ▾/▸ {summary}  {+N -N}  {N.Ns}  {N ops}'"""  # il-glyph-exempt: pre-DSR literal

    DEFAULT_CSS = """
    GroupHeader {
        height: 1;
    }
    GroupHeader:focus {
        background: $boost;
    }
    """
    can_focus = False

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._summary_text = ""
        self._diff_add = 0
        self._diff_del = 0
        self._duration_ms = 0
        self._child_count = 0
        self._collapsed = False
        self._error_count: int = 0  # B2: child error count for header chip

    def update(
        self,
        summary_text: str,
        diff_add: int,
        diff_del: int,
        duration_ms: int,
        child_count: int,
        collapsed: bool,
        error_count: int = 0,
        terminal_at: "float | None" = None,
        group_state: str = "",
    ) -> None:
        self._summary_text = summary_text
        self._diff_add = diff_add
        self._diff_del = diff_del
        self._duration_ms = duration_ms
        self._child_count = child_count
        self._collapsed = collapsed
        self._error_count = error_count
        self._terminal_at = terminal_at
        self._group_state_str = group_state
        self.refresh()

    def render(self) -> Text:
        t = Text()
        t.append("  ┊ ", style="dim")
        toggle = "▸" if self._collapsed else "▾"  # il-glyph-exempt: pre-DSR literal
        t.append(toggle + " ", style="bold")

        # Summary text — truncate to terminal width budget
        term_w = self.size.width if self.size.width > 0 else 80
        tail_reserve = 30
        label_max = max(8, term_w - 9 - tail_reserve)
        summary = self._summary_text
        if len(summary) > label_max:
            summary = summary[: label_max - 1] + "…"
        t.append(summary)

        # Aggregate chips
        if self._diff_add:
            t.append(f"  +{self._diff_add}", style="green")   # il-tok-1-exempt: diff add/del semantic colors, no SkinColors token defined
        if self._diff_del:
            t.append(f"  -{self._diff_del}", style="red")     # il-tok-1-exempt: diff add/del semantic colors, no SkinColors token defined

        # Duration (v4 §2.2 rule)
        ms = self._duration_ms
        if ms >= 50:
            if ms < 5000:
                t.append(f"  {int(ms)}ms", style="dim")
            else:
                t.append(f"  {ms / 1000:.1f}s", style="dim")

        # B2: error count chip — shown before op count for prominence
        if self._error_count > 0:
            t.append(f"  {self._error_count} err", style="bold red")  # il-tok-1-exempt: error count semantic color, no SkinColors token defined

        # Op count — compact form at narrow widths
        if self._child_count > 1:
            if term_w >= 60:
                t.append(f"  {self._child_count} ops", style="dim")
            elif term_w >= 40:
                t.append(f"  ×{self._child_count}", style="dim")
            # below 40: omit (header already truncated hard)

        return t


# ---------------------------------------------------------------------------
# CoalescedStallChip (STALL-CO-1)
# ---------------------------------------------------------------------------


class CoalescedStallChip(Widget):
    """Single-row replacement for a run of stalled-zero-byte siblings.  # il-glyph-exempt: pre-DSR literal

    Renders: ⚠ N× stalled  tool_a, tool_b, …
    Click or Enter expands back to the original panels.
    """

    DEFAULT_CSS = """
    CoalescedStallChip {
        height: 1;
        color: $warning;
    }
    CoalescedStallChip.--dead {
        color: $error;
    }
    """
    can_focus = True

    def __init__(self, panels: list, *, dead: bool = False, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._original_panels = panels
        self._dead = dead

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_mount(self) -> None:
        if self._dead:
            self.add_class("--dead")

    def render(self) -> Text:
        n = len(self._original_panels)
        names = ", ".join(
            getattr(getattr(p, "_block", None), "_tool_name", "?") or "?"
            for p in self._original_panels
        )
        label = "no response" if self._dead else "stalled"
        glyph = GLYPH_ERR if self._dead else GLYPH_WARN
        t = Text()
        t.append(f"{glyph} {n}× {label}  ", style="bold")
        t.append(names, style="dim")
        return t

    def on_click(self) -> None:
        self._expand()

    def on_key(self, event: object) -> None:
        key = getattr(event, "key", None)
        if key == "enter":
            self._expand()

    def _expand(self) -> None:
        parent = self.parent
        if parent is None:
            return
        for panel in self._original_panels:
            try:
                parent.mount(panel, before=self)
            except Exception:  # il-ex-1-exempt: mount may fail if panel already attached
                _log.debug("CoalescedStallChip._expand: failed to re-mount panel", exc_info=True)
        self.remove()


# ---------------------------------------------------------------------------
# ToolGroup
# ---------------------------------------------------------------------------


class ToolGroup(Widget):
    """Real widget wrapping grouped ToolPanels (v4 §5, sub-spec D).

    Compose tree:
        ToolGroup
        ├── GroupHeader     (single-line toggle + aggregate chips)
        └── GroupBody       (indented container for ToolPanel children)

    Default: `display.tool_group_widget = false` — not created unless opted in.
    """

    DEFAULT_CSS = """
    ToolGroup {
        height: auto;
        layout: vertical;
    }
    ToolGroup.--collapsed GroupBody {
        display: none;
    }
    ToolGroup.--narrow GroupBody {
        display: none;
    }
    ToolGroup:focus > GroupHeader {
        background: $boost;
    }
    """

    _content_type: str = "tool-group"
    can_focus = True

    # PG-3: message posted by StreamingToolBlock per batch of appended lines.
    # L-ST-3: batched at 0.1s intervals rather than per-line to reduce message volume.
    # err_count carries lines that matched _STREAMING_ERR_RE (check moved to block side).
    class StreamingLineAppended(Message):
        def __init__(self, count: int = 1, err_count: int = 0) -> None:
            super().__init__()
            self.count = count
            self.err_count = err_count

    # PG-3: message posted by DiffRenderer with incremental diff stats
    class DiffStatUpdate(Message):
        def __init__(self, add: int, del_: int) -> None:
            super().__init__()
            self.add = add
            self.del_ = del_

    collapsed: reactive[bool] = reactive(False, layout=True)

    BINDINGS = [
        Binding("enter", "toggle_collapse", "toggle group", show=False),
        Binding("shift+enter", "peek_focused", "peek focused", show=False),
    ]

    def __init__(
        self,
        group_id: str,
        summary_rule: int,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._group_id = group_id
        self._summary_rule = summary_rule
        self._user_collapsed = False
        self._header: GroupHeader | None = None
        self._body: GroupBody | None = None
        self._last_resize_w: int = 0
        # PG-3: incremental aggregate counters
        self._streaming_err_count: int = 0  # sum across currently-streaming children
        self._terminal_err_count: int = 0   # count of children that completed as ERROR
        self._running_diff_add: int = 0
        self._running_diff_del: int = 0
        self._last_header_kwargs: dict = {}
        # PG-4: group-level terminal state
        self._group_state: ToolGroupState = ToolGroupState.PENDING
        # GHF-H1: monotonic timestamp of first transition into terminal state
        self._group_terminal_at: float | None = None
        # STALL-GC: True once _sweep_abandoned_children has run
        self._group_swept: bool = False
        # THR2-8: handle for the 2s sweep timer (cancelled on unmount via explicit stop)
        self._sweep_timer: object | None = None
        # TB-MED-2: group density tier (pressure-resolved); _user_hero locks HERO
        from hermes_cli.tui.tool_panel.density import DensityTier as _DT
        from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver as _R
        self._group_tier = _DT.DEFAULT
        self._user_hero: bool = False
        self._resolver = _R()

    def compose(self) -> ComposeResult:
        header = GroupHeader()
        body = GroupBody()
        self._header = header
        self._body = body
        yield header
        yield body

    def watch_collapsed(self, value: bool) -> None:
        if not self.is_mounted:
            return
        if value:
            self.add_class("--collapsed")
        else:
            self.remove_class("--collapsed")

        # Focus safety: if a descendant has focus, move focus to ToolGroup
        try:
            focused = self.app.focused
            if focused is not None and focused is not self:
                for ancestor in focused.ancestors:
                    if ancestor is self:
                        self.focus()
                        break
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

        # Sync header toggle glyph
        if self._header is not None:
            self._header._collapsed = value
            self._header.refresh()

        # Rebuild browse anchors so hidden children are skipped
        try:
            self.app._svc_browse.rebuild_browse_anchors()
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

    def on_click(self, event: object) -> None:
        """Toggle collapsed on left-click on GroupHeader only.

        Clicks on child ToolPanel body content bubble up uninvited; guard
        against them by checking the originating widget.
        """
        if getattr(event, "button", 1) != 1:
            return
        if not isinstance(getattr(event, "widget", None), GroupHeader):
            return
        self._user_hero = False  # clear HERO lock on explicit collapse/expand
        self._user_collapsed = not self.collapsed
        self.collapsed = self._user_collapsed
        if hasattr(event, "stop"):
            event.stop()

    def action_toggle_collapse(self) -> None:
        """Toggle group collapse via keyboard (parity with on_click)."""
        self._user_hero = False  # clear HERO lock on explicit collapse/expand
        self._user_collapsed = not self.collapsed
        self.collapsed = self._user_collapsed

    def on_descendant_focus(self, event: object) -> None:
        """Prevent focus from entering a collapsed group's body."""
        widget = getattr(event, "widget", None)
        if self.collapsed and widget is not self:
            self.focus()
            if hasattr(event, "stop"):
                event.stop()

    def on_resize(self, event: object) -> None:
        width = getattr(getattr(event, "size", None), "width", 80)
        if crosses_threshold(self._last_resize_w, width, THRESHOLD_TOOL_NARROW):
            self.set_class(width < THRESHOLD_TOOL_NARROW, "--narrow")
        self._last_resize_w = width

    def focus_first_child(self) -> None:
        if self._body is not None:
            children = list(self._body.children)
            if children:
                children[0].focus()

    def focus_last_child(self) -> None:
        if self._body is not None:
            children = list(self._body.children)
            if children:
                children[-1].focus()

    def action_peek_focused(self) -> None:
        """Expand only the focused child panel; collapse all others."""
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        if self._body is None:
            return
        panels = [c for c in self._body.children if isinstance(c, _TP)]
        if not panels:
            return
        # Expand group if collapsed
        if self.collapsed:
            self.collapsed = False
        focused = [
            p for p in panels
            if p.has_focus or any(c.has_focus for c in p.walk_children())
        ]
        if not focused:
            focused = panels[:1]  # fallback: expand first
        for p in panels:
            p.collapsed = (p not in focused)

    def recompute_aggregate(self) -> None:
        """Recompute header from children's result data (v4 §4.3)."""
        from hermes_cli.tui.tool_panel import ToolPanel as _TP

        if self._header is None or self._body is None:
            return

        children = [c for c in self._body.children if isinstance(c, _TP)]
        if len(children) > 100:
            # DA-C: raised from 20 → 100 (concept budget).  Below the cap use
            # _recompute_lite for a fast header-label-only update so the user
            # sees movement without a full DOM walk.
            _log.debug("toolgroup: skip full recompute, %d children > 100 bound", len(children))
            self._recompute_lite(children)
            return

        diff_add = 0
        diff_del = 0
        error_count = 0  # E4: track child error count for group header styling
        earliest: float | None = None
        latest: float | None = None

        for panel in children:
            # v2 result summary badges
            rs = getattr(panel, "_result_summary", None)
            if rs is not None:
                for badge in getattr(rs, "stat_badges", []):
                    if badge.startswith("+"):
                        try:
                            diff_add += int(badge[1:])
                        except ValueError:  # il-ex-1-exempt: optional parse; fallback behaviour is correct
                            pass
                    elif badge.startswith("-"):
                        try:
                            diff_del += int(badge[1:])
                        except ValueError:  # il-ex-1-exempt: optional parse; fallback behaviour is correct
                            pass
            # v4 chips + error count
            rs_v4 = getattr(panel, "_result_summary_v4", None)
            if rs_v4 is not None:
                from hermes_cli.tui.tool_result_parse import Chip
                # E4: accumulate error count
                if getattr(rs_v4, "is_error", False):
                    error_count += 1
                for chip in getattr(rs_v4, "chips", ()):
                    if chip.kind == "diff+":
                        try:
                            diff_add += int(chip.text.lstrip("+"))
                        except (ValueError, AttributeError):  # il-ex-1-exempt: optional attribute; fallback behaviour is correct
                            pass
                    elif chip.kind == "diff-":
                        try:
                            diff_del += int(chip.text.lstrip("-"))
                        except (ValueError, AttributeError):  # il-ex-1-exempt: optional attribute; fallback behaviour is correct
                            pass

            t0 = getattr(panel, "_start_time", None)
            t1 = getattr(panel, "_completed_at", None)
            if t0 is not None:
                if earliest is None or t0 < earliest:
                    earliest = t0
            if t1 is not None:
                if latest is None or t1 > latest:
                    latest = t1

        # Wall-clock duration
        if earliest is not None and latest is not None:
            duration_ms = int((latest - earliest) * 1000)
        elif earliest is not None:
            duration_ms = int((time.monotonic() - earliest) * 1000)
        else:
            duration_ms = 0

        summary_text = _build_summary_text(self._summary_rule, children)

        # E4: toggle CSS class on group header to indicate child errors
        try:
            self._header.set_class(error_count > 0, "--group-has-error")
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

        # PG-3: authoritative terminal values replace running diff totals
        self._running_diff_add = 0
        self._running_diff_del = 0

        kwargs = dict(
            summary_text=summary_text,
            diff_add=diff_add,
            diff_del=diff_del,
            duration_ms=duration_ms,
            child_count=len(children),
            collapsed=self.collapsed,
            error_count=error_count + self._terminal_err_count,  # B2 + PG-3
            terminal_at=self._group_terminal_at,
            group_state=self._group_state.value,
        )
        # PG-3: save for _refresh_header_counts partial updates
        self._last_header_kwargs = dict(kwargs)
        self._header.update(**kwargs)

        # M-8: apply per-tier overflow caps after header update
        try:
            self._apply_overflow_cap()
        except Exception:  # il-ex-1-exempt: overflow cap is cosmetic; failure is safe to ignore
            _log.debug("_apply_overflow_cap failed in recompute_aggregate", exc_info=True)

    def _recompute_lite(self, children: "list") -> None:
        """DA-C: header-label-only update for groups exceeding the full-recompute cap.

        Runs when child count >100 so the user still sees a running/done label
        without the cost of a full DOM walk and diff accumulation.
        """
        if self._header is None:
            return
        new_state = _recompute_group_state(children, current_state=self._group_state)
        if new_state != self._group_state:
            self._group_state = new_state
        # Only update the group_state field; leave all other header fields unchanged.
        merged = dict(self._last_header_kwargs)
        merged["group_state"] = self._group_state.value
        self._last_header_kwargs = merged
        try:
            self._header.update(**merged)
        except Exception:  # il-ex-1-exempt: header update is best-effort in lite path
            _log.debug("_recompute_lite header update failed", exc_info=True)

    def _apply_overflow_cap(self) -> None:
        """M-8: apply per-tier child count cap; mount overflow chip if needed.

        Cap table (concept §Group overflow rule):
          HERO=∞, DEFAULT=12, COMPACT=4, TRACE=0
        ERR children are always-mounted regardless of cap.
        """
        from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.services.tools import ToolCallState

        if self._body is None:
            return

        # Remove any existing overflow chip first
        for child in list(self._body.children):
            if getattr(child, "_is_overflow_chip", False):
                try:
                    child.remove()
                except Exception:  # il-ex-1-exempt: best-effort chip removal
                    pass

        # Determine cap from current density tier
        tier = self._group_tier
        if tier == DensityTier.HERO:
            cap = None  # HERO = unbounded
        elif tier == DensityTier.DEFAULT:
            cap = THRESHOLDS["GROUP_CAP_DEFAULT"]
        elif tier == DensityTier.COMPACT:
            cap = THRESHOLDS["GROUP_CAP_COMPACT"]
        else:  # TRACE
            cap = THRESHOLDS["GROUP_CAP_TRACE"]

        if cap is None:
            # HERO: show all children
            for child in self._body.children:
                child.styles.display = "block"
            return

        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        all_panels = [c for c in self._body.children if isinstance(c, _TP)]

        # ERR children are always promoted past the cap
        err_panels = [
            p for p in all_panels
            if getattr(getattr(p, "_view_state", None), "state", None) == ToolCallState.ERROR
            or getattr(p, "_is_error", lambda: False)()
        ]
        non_err_panels = [p for p in all_panels if p not in err_panels]

        visible_non_err = max(0, cap - len(err_panels))
        shown = set(err_panels) | set(non_err_panels[:visible_non_err])
        hidden = [p for p in non_err_panels[visible_non_err:]]

        for panel in all_panels:
            panel.styles.display = "block" if panel in shown else "none"

        if hidden:
            overflow_count = len(hidden)
            running_count = sum(
                1 for p in hidden
                if getattr(getattr(p, "_view_state", None), "state", None) in (
                    ToolCallState.STARTED, ToolCallState.STREAMING
                )
            )
            chip = GroupOverflowChip(
                overflow_count=overflow_count,
                err_count=0,  # hidden ERR count (0 — ERRs are always promoted)
                running_count=running_count,
            )
            try:
                self._body.mount(chip)
            except Exception:  # il-ex-1-exempt: chip mount failure is cosmetic
                _log.debug("GroupOverflowChip mount failed", exc_info=True)

    def _resolve_group_tier(
        self, *, pressure: float, viewport_rows: int, is_offscreen: bool,
    ) -> None:
        """Resolve group tier from viewport pressure; no-op when HERO is user-locked.

        kind=None makes HERO ineligible for auto-resolve.
        """
        if self._user_hero:
            return
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs, THRESHOLDS
        phase = {
            ToolGroupState.PENDING: ToolCallState.STARTED,
            ToolGroupState.RUNNING: ToolCallState.STREAMING,
            ToolGroupState.ERR: ToolCallState.ERROR,
        }.get(self._group_state, ToolCallState.DONE)
        inputs = LayoutInputs(
            phase=phase,
            is_error=(self._group_state == ToolGroupState.ERR),
            has_focus=bool(getattr(self, "has_focus", False)),
            user_scrolled_up=False,
            user_override=False,
            user_override_tier=None,
            body_line_count=len(self._body.children) if self._body is not None else 0,
            threshold=THRESHOLDS["GROUP_CAP_DEFAULT"],
            kind=None,
            parent_clamp=None,
            width=getattr(getattr(self, "size", None), "width", 0),
            user_collapsed=bool(getattr(self, "collapsed", False)),
            has_footer_content=False,
            is_streaming=(phase in (ToolCallState.STARTED, ToolCallState.STREAMING)),
            pressure=pressure,
            viewport_rows=viewport_rows,
            is_offscreen=is_offscreen,
        )
        new_tier = self._resolver.resolve(inputs)
        if new_tier != self._group_tier:
            self._group_tier = new_tier
            self._apply_overflow_cap()

    def expand_to_hero(self) -> None:
        """M-8: expand this group to HERO tier and re-apply overflow cap.

        Called by GroupOverflowChip when user presses Enter on the chip.
        Sets density=HERO on the view state so all children become visible.
        """
        try:
            from hermes_cli.tui.tool_panel.density import DensityTier
            self._user_hero = True
            self._group_tier = DensityTier.HERO
            self._apply_overflow_cap()
        except Exception:  # il-ex-1-exempt: expansion is best-effort; group may be detached
            _log.debug("ToolGroup.expand_to_hero failed", exc_info=True)

    def _refresh_header_counts(self) -> None:
        """PG-3: partial header update with live streaming counters."""
        if not self._last_header_kwargs or self._header is None:
            return
        merged = {
            **self._last_header_kwargs,
            "error_count": self._streaming_err_count + self._terminal_err_count,
            "diff_add": self._running_diff_add,
            "diff_del": self._running_diff_del,
        }
        self._header.update(**merged)

    def on_tool_group_streaming_line_appended(
        self, event: "ToolGroup.StreamingLineAppended"
    ) -> None:
        """PG-3: update streaming error count from batched message.

        L-ST-3: error lines matched _STREAMING_ERR_RE on the block side before
        batching; err_count carries the accumulated count for this batch.
        """
        event.stop()
        if event.err_count > 0:
            block = event.control
            current = getattr(block, "_line_err_count", 0)
            try:
                block._line_err_count = current + event.err_count
            except AttributeError:  # il-ex-1-exempt: read-only on some block types; best-effort
                pass
            self._streaming_err_count += event.err_count
            self._refresh_header_counts()

    def on_tool_group_diff_stat_update(
        self, event: "ToolGroup.DiffStatUpdate"
    ) -> None:
        """PG-3: accumulate incremental diff stats from DiffRenderer."""
        event.stop()
        self._running_diff_add += event.add
        self._running_diff_del += event.del_
        self._refresh_header_counts()

    def on_tool_panel_completed(self, event: object) -> None:
        """Re-aggregate when any child ToolPanel completes (PG-3 + PG-4)."""
        try:
            from hermes_cli.tui.tool_panel import ToolPanel as _TP
            if not isinstance(event, _TP.Completed):
                return
            event.stop()
            # PG-3: reconcile streaming error count for this child
            panel = event.control
            block = getattr(panel, "_block", None)
            child_errs = getattr(block, "_line_err_count", 0)
            self._streaming_err_count = max(0, self._streaming_err_count - child_errs)
            vs = getattr(panel, "_view_state", None)
            if vs is not None and vs.state == ToolCallState.ERROR:
                self._terminal_err_count += 1
            # Build children list once for both recompute and group-state
            children = (
                [c for c in self._body.children if isinstance(c, _TP)]
                if self._body is not None else []
            )
            # PG-4: compute new group state BEFORE recompute_aggregate so terminal_at
            # is captured when recompute_aggregate calls _header.update
            self._group_state = _recompute_group_state(children, current_state=self._group_state)
            # GHF-H1 + STALL-GC-H1/H2: capture terminal timestamp; schedule abandonment sweep
            if self._group_state in _TERMINAL_GROUP_STATES and self._group_terminal_at is None:
                self._group_terminal_at = time.monotonic()
                # THR2-8: store handle so ManagedTimerMixin (or explicit stop) can cancel
                self._sweep_timer = self.set_timer(2.0, self._sweep_abandoned_children)  # il-timer-exempt: stored in handle; THR2-8 documents explicit stop path
            self.recompute_aggregate()
            # Reflect terminal group state on the ToolGroup widget via CSS classes
            try:
                self.set_class(self._group_state == ToolGroupState.DONE, "--group-done")
                self.set_class(self._group_state == ToolGroupState.ERR, "--group-error")
            except NoMatches:  # il-ex-1-exempt: widget not fully mounted; CSS class is decorative
                _log.debug("set_class skipped: ToolGroup not fully mounted (state=%s)", self._group_state)
        except Exception:
            _log.exception("toolgroup: on_tool_panel_completed failed")

    def _sweep_abandoned_children(self) -> None:
        """Fire 2s after group-terminal: mark non-completed children as abandoned (STALL-GC-H2)."""
        # THR2-8: bail early if widget was unmounted before timer fired
        if not self.is_mounted:
            return
        if self._group_swept:
            return
        self._group_swept = True
        try:
            from hermes_cli.tui.tool_panel import ToolPanel as _TP
            if self._body is None:
                return
            for child in list(self._body.children):
                if not isinstance(child, _TP):
                    continue
                block = getattr(child, "_block", None)
                if block is None:
                    continue
                if getattr(block, "_completed", True):
                    continue  # already completed normally
                block._mark_abandoned()
        except Exception:
            _log.exception(
                "ToolGroup._sweep_abandoned_children failed (group_id=%s)", self._group_id
            )
        self._sweep_coalesce_run()

    # il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
    def on_unmount(self) -> None:
        """THR2-8: stop the sweep timer if it hasn't fired yet."""
        if self._sweep_timer is not None:
            try:
                self._sweep_timer.stop()
            except Exception:  # il-ex-1-exempt: best-effort timer cancel
                pass
            self._sweep_timer = None

    def on_streaming_tool_block_stall_level_changed(self, _: object) -> None:
        """STALL-CO-1: bubble from StreamingToolBlock → coalesce stalled siblings."""  # il-glyph-exempt: pre-DSR literal
        self._sweep_coalesce_run()

    def _sweep_coalesce_run(self) -> None:
        """Replace runs of ≥2 consecutive stalled-zero-byte children with a CoalescedStallChip."""
        if self._body is None:
            return
        try:
            from hermes_cli.tui.tool_panel import ToolPanel as _TP
            from hermes_cli.tui.stall_level import StallLevel as _SL
        except Exception:  # il-ex-1-exempt: optional import; coalesce silently suppressed
            return
        try:
            self._do_sweep_coalesce(_TP, _SL)
        except Exception:
            _log.exception("ToolGroup._sweep_coalesce_run failed (group_id=%s)", self._group_id)

    def _do_sweep_coalesce(self, _TP: type, _SL: type) -> None:
        if self._body is None:
            return
        children = list(self._body.children)

        def _coalescable(child: object) -> bool:
            if not isinstance(child, _TP):
                return False
            block = getattr(child, "_block", None)
            if block is None:
                return False
            return (
                getattr(block, "_stall_level", _SL.NONE) >= _SL.SOFT
                and getattr(block, "_bytes_received", 1) == 0
                and not getattr(block, "_completed", True)
            )

        def _is_dead_run(panels: list) -> bool:
            from hermes_cli.tui.stall_level import StallLevel
            return all(
                getattr(getattr(p, "_block", None), "_stall_level", StallLevel.NONE) >= StallLevel.DEAD
                for p in panels
            )

        i = 0
        while i < len(children):
            child = children[i]
            # Skip existing chips
            if isinstance(child, CoalescedStallChip):
                i += 1
                continue
            if not _coalescable(child):
                i += 1
                continue
            # Extend the run
            run_start = i
            run = [child]
            j = i + 1
            while j < len(children):
                c = children[j]
                if isinstance(c, CoalescedStallChip):
                    break
                if _coalescable(c):
                    run.append(c)
                    j += 1
                else:
                    break
            if len(run) < 2:
                i += 1
                continue
            # Replace run with chip
            dead = _is_dead_run(run)
            chip = CoalescedStallChip(run, dead=dead)
            first = run[0]
            for panel in run:
                panel.remove()
            self._body.mount(chip, after=children[run_start - 1] if run_start > 0 else None)
            # Recompute children list since DOM changed
            children = list(self._body.children)
            i = children.index(chip) + 1


# ---------------------------------------------------------------------------
# Group helpers
# ---------------------------------------------------------------------------


def _get_group_id(panel: Widget) -> str | None:
    for cls in panel.classes:
        if cls.startswith("group-id-"):
            return cls[9:]
    return None


def _is_category(panel: Widget, *cats: object) -> bool:
    cat = getattr(panel, "_category", None)
    return cat in cats


def _get_header_label(panel: Widget) -> str:
    try:
        from hermes_cli.tui.tool_blocks import ToolHeader as _TH
        header = next(iter(panel.query(_TH)), None)
        if header is not None:
            return str(getattr(header, "_label", ""))
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        pass
    return ""


def _share_dir_prefix(path_a: str, path_b: str, depth: int = 2) -> bool:
    if not path_a or not path_b:
        return False
    dir_a = path_a.rstrip("/").split("/")[:-1]
    dir_b = path_b.rstrip("/").split("/")[:-1]
    if len(dir_a) < depth or len(dir_b) < depth:
        return False
    return sum(1 for a, b in zip(dir_a, dir_b) if a == b) >= depth


def _find_diff_targets(siblings: list[Widget], window_s: float) -> list[Widget]:
    """Return all write panels within the attach window sharing the same target path."""
    now = time.monotonic()
    anchor_path: str | None = None
    out: list[Widget] = []
    for panel in reversed(siblings):
        tool_name = getattr(panel, "_tool_name", "") or ""
        if tool_name not in _FILE_WRITE_TOOLS:
            continue
        completed = getattr(panel, "_completed_at", None)
        if completed is not None and (now - completed) >= window_s:
            break
        panel_path = _get_header_label(panel) or ""
        if anchor_path is None:
            anchor_path = panel_path
        if panel_path == anchor_path:
            out.append(panel)
    return out


def _find_diff_target(siblings: list[Widget]) -> Widget | None:
    diff_tools = {"patch", "write_file", "create_file"}
    now = time.monotonic()
    try:
        from hermes_cli.config import read_raw_config
        attach_window = float(read_raw_config().get("display", {}).get("diff_attach_window_s", 15.0))
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        attach_window = 15.0
    for panel in reversed(siblings):
        tool_name = getattr(panel, "_tool_name", "")
        if tool_name in diff_tools:
            completed = getattr(panel, "_completed_at", None)
            if completed is None or (now - completed) < attach_window:
                return panel
    return None


def _is_diff_panel(panel: Widget) -> bool:
    block = getattr(panel, "_block", None)
    if block is not None:
        return getattr(block, "_label", "") == "diff"
    try:
        from hermes_cli.tui.tool_blocks import ToolBlock as _TB
        blk = next(iter(panel.query(_TB)), None)
        return blk is not None and getattr(blk, "_label", "") == "diff"
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        return False


def _is_streaming(panel: Widget) -> bool:
    """Return True if the panel's inner block is still streaming."""
    block = getattr(panel, "_block", None)
    if block is None:
        return False
    return bool(getattr(block, "_streaming", False) or
                getattr(block, "_completed", None) is False)


def _get_tool_group(panel: Widget) -> "ToolGroup | None":
    """Return the ToolGroup containing panel, or None."""
    parent = getattr(panel, "parent", None)
    if isinstance(parent, GroupBody):
        grandparent = getattr(parent, "parent", None)
        if isinstance(grandparent, ToolGroup):
            return grandparent
    return None


def _get_effective_tp_siblings(message_panel: Widget) -> list[Widget]:
    """All ToolPanels in message_panel including those inside ToolGroups."""
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    result: list[Widget] = []
    for child in message_panel.children:
        if isinstance(child, _TP):
            result.append(child)
        elif isinstance(child, ToolGroup) and child._body is not None:
            for grandchild in child._body.children:
                if isinstance(grandchild, _TP):
                    result.append(grandchild)
    return result


def _build_summary_text(rule: int, children: list[Widget]) -> str:
    if rule == RULE_DIFF_ATTACH:
        for panel in children:
            label = _get_header_label(panel)
            if label and label != "diff":
                return f"edited {label}"
        return "edited"
    elif rule == RULE_SEARCH_OPEN:
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        for panel in children:
            tool_name = getattr(panel, "_tool_name", "") or ""
            if classify_tool(tool_name) == ToolCategory.FILE:
                label = _get_header_label(panel)
                if label:
                    return f"searched and opened {os.path.basename(label)}"
        return "searched and opened"
    elif rule == RULE_SHELL_PIPE:
        if children:
            cmd = _get_header_label(children[0])
            if cmd:
                return f"shell pipeline · {cmd[:40]}"
        return "shell pipeline"
    elif rule == RULE_SHELL_BATCH:
        n = len(children)
        first = (_get_header_label(children[0]) or "")[:24] if children else ""
        last  = (_get_header_label(children[-1]) or "")[:24] if children else ""
        if n > 2 and first and last:
            return f"{n} shell calls · {first} … {last}"
        elif first and last and first != last:
            return f"shell · {first} · {last}"
        return f"{n} shell calls"
    elif rule == RULE_FILE_EDIT:
        label = _get_header_label(children[-1]) if children else None
        basename = os.path.basename(label) if label else ""
        return f"edited {basename}" if basename else "edited file"
    elif rule == RULE_SEARCH_BATCH:
        return f"searched · {len(children)} patterns"
    return "grouped"


# ---------------------------------------------------------------------------
# Widget grouping helpers below
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Rule evaluation
# ---------------------------------------------------------------------------


def _find_rule_match(
    message_panel: Widget,
    new_panel: Widget,
) -> tuple[Widget, int] | None:
    """Evaluate grouping rules 1-3b. Returns (existing_panel, rule) or None.

    Rules 1-3b from v2, with Rule 4 dropped for the widget path (kept in CSS path).
    existing_panel may be inside a ToolGroup already (detected by caller).
    """
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    from hermes_cli.tui.tool_category import ToolCategory

    if not isinstance(new_panel, _TP):
        return None

    # Effective siblings: ToolPanels in message_panel or inside its ToolGroups
    siblings = _get_effective_tp_siblings(message_panel)
    # Filter out new_panel itself (may already be in message_panel after initial mount)
    siblings = [s for s in siblings if s is not new_panel]
    if not siblings:
        return None

    prev = siblings[-1]

    # Rule 4: File-edit pairing (read followed by write on same path)
    # Evaluated before Rule 1 so a subsequent patch doesn't diff-attach to the
    # write instead of forming a proper read→write→patch trio under Rule 1.
    prev_name = getattr(prev, "_tool_name", "") or ""
    new_name  = getattr(new_panel, "_tool_name", "") or ""
    if prev_name in _FILE_READ_TOOLS and new_name in _FILE_WRITE_TOOLS:
        prev_path = _get_header_label(prev)
        new_path  = _get_header_label(new_panel)
        if prev_path and new_path and prev_path == new_path:
            prev_start = getattr(prev, "_start_time", None)
            new_start  = getattr(new_panel, "_start_time", None)
            try:
                from hermes_cli.config import read_raw_config
                attach_window = float(
                    read_raw_config().get("display", {}).get("diff_attach_window_s", 15.0)
                )
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                attach_window = 15.0
            gap = (
                abs(new_start - prev_start)
                if prev_start is not None and new_start is not None
                else 0.0
            )
            if gap <= attach_window:
                return prev, RULE_FILE_EDIT

    # Rule 1: Diff attachment
    if _is_diff_panel(new_panel):
        target = _find_diff_target(siblings)
        if target is not None:
            return target, RULE_DIFF_ATTACH

    # Rule 2: Search + open
    if (
        _is_category(new_panel, ToolCategory.FILE)
        and _is_category(prev, ToolCategory.SEARCH)
    ):
        new_path = _get_header_label(new_panel)
        prev_paths: list[str] = getattr(prev, "_result_paths", [])
        if new_path and prev_paths and any(
            new_path.endswith(p) or p.endswith(new_path) for p in prev_paths
        ):
            return prev, RULE_SEARCH_OPEN

    # Rule 3: Shell pipeline / batch
    if (
        _is_category(new_panel, ToolCategory.SHELL)
        and _is_category(prev, ToolCategory.SHELL)
    ):
        prev_cmd = _get_header_label(prev) or ""
        new_cmd  = _get_header_label(new_panel) or ""
        has_operator = bool(
            _PIPELINE_OPS_RE.search(prev_cmd) or _PIPELINE_OPS_RE.search(new_cmd)
        )
        prev_start = getattr(prev, "_start_time", None)
        new_start = getattr(new_panel, "_start_time", None)
        try:
            from hermes_cli.config import read_raw_config
            pipeline_ms = int(read_raw_config().get("display", {}).get("shell_pipeline_ms", 500))
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pipeline_ms = 500
        within_window = (
            prev_start is not None
            and new_start is not None
            and abs(new_start - prev_start) < pipeline_ms / 1000.0
        )
        wide_window = (
            prev_start is not None
            and new_start is not None
            and abs(new_start - prev_start) < pipeline_ms * 4 / 1000.0
        )
        if has_operator and (within_window or wide_window):
            return prev, RULE_SHELL_PIPE
        if within_window:
            return prev, RULE_SHELL_BATCH

    # Rule 3b: Search batch
    if (
        _is_category(new_panel, ToolCategory.SEARCH)
        and _is_category(prev, ToolCategory.SEARCH)
    ):
        return prev, RULE_SEARCH_BATCH

    return None



# ---------------------------------------------------------------------------
# Widget grouping — async reparenting helpers
# ---------------------------------------------------------------------------


async def _do_apply_group_widget(
    message_panel: Widget,
    existing_panel: Widget,
    new_panel: Widget,
    summary_rule: int,
) -> "ToolGroup":
    """Create ToolGroup, reparent existing_panel, mount new_panel (steps A-D).

    Called from MessagePanel._group_reparent_worker only.
    Both panels must still be in message_panel (or existing in a ToolGroup body)
    when this runs; caller must check before calling.

    Steps (sub-spec D §3.2 path 3c):
      A: mount ToolGroup before existing_panel in message_panel
      B: remove existing_panel from its current parent
      C: mount existing_panel into group body
      D: remove new_panel from message_panel, mount into group body
    """
    group_id = uuid.uuid4().hex[:8]
    group = ToolGroup(group_id=group_id, summary_rule=summary_rule)

    # Step A: mount ToolGroup before existing_panel's current position
    existing_parent = existing_panel.parent
    if existing_parent is message_panel:
        await message_panel.mount(group, before=existing_panel)
    elif isinstance(existing_parent, GroupBody):
        # Existing is already in a group — mount new_panel into that group
        tg = _get_tool_group(existing_panel)
        if tg is not None:
            if new_panel.parent is message_panel:
                await new_panel.remove()
            await tg._body.mount(new_panel)
            tg.recompute_aggregate()
            return tg
        # Fallback: mount group in message_panel
        await message_panel.mount(group)
    else:
        await message_panel.mount(group)

    # Step B: remove existing_panel from current parent
    await existing_panel.remove()

    # Step C: mount existing_panel into group body
    await group._body.mount(existing_panel)

    # Step D: remove new_panel from message_panel, mount into group body
    if new_panel.parent is message_panel:
        await new_panel.remove()
    await group._body.mount(new_panel)

    group.recompute_aggregate()

    # Rebuild browse anchors
    try:
        group.app._svc_browse.rebuild_browse_anchors()
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        pass

    return group


async def _do_append_to_group(
    group: "ToolGroup",
    new_panel: Widget,
    message_panel: Widget,
) -> None:
    """Append new_panel to an existing ToolGroup (§3.2 path 3b)."""
    if new_panel.parent is message_panel:
        await new_panel.remove()
    if group._body is not None:
        await group._body.mount(new_panel)
    group.recompute_aggregate()
    if group.collapsed:
        group.collapsed = False  # reveal the new panel
        if group._header is not None:
            group._header.add_class("--group-appended")
            group.set_timer(0.6, lambda: group._header.remove_class("--group-appended"))  # il-timer-exempt: one-shot lambda; remove_class is idempotent
    try:
        group.app._svc_browse.rebuild_browse_anchors()
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        pass


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def _maybe_start_group(message_panel: Widget, new_panel: Widget) -> None:
    """Sync entry point: evaluate grouping rules and schedule async reparent if matched."""
    if not _grouping_enabled():
        return
    match = _find_rule_match(message_panel, new_panel)
    if match is None:
        return
    existing_panel, rule = match
    existing_group = _get_tool_group(existing_panel)
    if existing_group is not None:
        message_panel.app.call_after_refresh(
            lambda: message_panel.run_worker(
                _do_append_to_group(existing_group, new_panel, message_panel),
                exclusive=False,
            )
        )
    else:
        message_panel.app.call_after_refresh(
            lambda: message_panel.run_worker(
                _do_apply_group_widget(message_panel, existing_panel, new_panel, rule),
                exclusive=False,
            )
        )

