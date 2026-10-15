# Nested Agent Tool Tree — Spec

**Branch**: `feat/nested-tool-tree`  
**Worktree**: `../worktrees/feat-nested-tool-tree`  
**Status**: SPEC  
**Date**: 2026-04-21  
**Source**: M1 from `tui-crush-deferred.md`, greatly expanded

---

## 1. Goal

When the agent spawns a sub-agent (via Task tool, Agent SDK, or any tool that itself triggers tool calls), render the full parent→child relationship as a visual tree. Child tool calls appear indented beneath their parent, in compact single-line mode by default, with the parent header showing a live aggregate status. Multi-level nesting (sub-agent spawning sub-sub-agent) is supported up to depth 3.

### Why this matters

- Sub-agent workflows are a primary use case for Hermes. Currently all tool calls appear as a flat list, making it impossible to see which tool calls belong to which sub-agent invocation.
- Without nesting, the `/tools` overlay Gantt is unreadable for multi-agent runs.
- Collapse semantics are ambiguous: collapsing a Task tool call should optionally collapse all its children.

### Improvements over original M1 sketch

| Original M1 | This spec |
|---|---|
| Single-level nesting only | Multi-level (depth ≤ 3) |
| Infer from timing/call stack | Explicit `parent_tool_use_id` from API + stack inference fallback |
| New ToolGroup container | New `SubAgentPanel` + `ChildPanel` + CSS-only tree connector |
| Vague collapse semantics | `CollapseState` enum: EXPANDED / COMPACT / COLLAPSED |
| No aggregate stats | Parent header shows child counts, error count, total elapsed |
| Tools overlay unchanged | Gantt with tree/timeline toggle |
| No browse integration | `SUBAGENT_ROOT` browse anchor type |

---

## 2. Message-Stream Layer

### 2.1 Stack inference

The Claude API does NOT currently send `parent_tool_use_id` in `tool_use` blocks. Two strategies are combined:

**Strategy A — Explicit** (future API or metadata): If `parent_tool_use_id` is present in the event, use it directly. Explicit wins over stack.

**Strategy B — Stack inference**: `_ToolRenderingMixin` maintains `_agent_stack: list[str]` — `tool_call_id`s of currently active AGENT-category tools, innermost last. Event-loop-only; no lock needed (all calls arrive via `call_from_thread`).

In `open_streaming_tool_block`:

```python
# 1. Inherit from stack if no explicit parent
if parent_tool_call_id is None and self._agent_stack:
    parent_tool_call_id = self._agent_stack[-1]
# 2. Push AFTER parent assignment so the tool doesn't become its own parent
if category is ToolCategory.AGENT:
    self._agent_stack.append(tool_call_id)
```

In **both** `close_streaming_tool_block` **and** `close_streaming_tool_block_with_diff`:

```python
if category is ToolCategory.AGENT and tool_call_id in self._agent_stack:
    self._agent_stack.remove(tool_call_id)  # .remove() not .pop() — order-safe
```

**Parallel agents**: Two simultaneous AGENT tools → children attributed to the innermost (`_agent_stack[-1]`). Known limitation; Strategy A resolves it when `parent_tool_use_id` is available.

### 2.2 Data model

Replace `_turn_tool_calls: list[dict]` with:

```python
from dataclasses import dataclass, field

@dataclass
class _ToolCallRecord:
    tool_call_id: str
    parent_tool_call_id: str | None
    label: str
    tool_name: str | None
    category: ToolCategory
    depth: int               # 0–3; hard-capped
    start_s: float
    dur_ms: int | None       # None while streaming
    is_error: bool
    error_kind: str | None
    mcp_server: str | None
    children: list[str] = field(default_factory=list)

self._turn_tool_calls: dict[str, _ToolCallRecord] = {}
```

Fields `args` and `primary_result` removed from old dict — neither had a write path in existing code.

`depth` computation:

```python
parent = self._turn_tool_calls.get(parent_tool_call_id)
depth = min((parent.depth + 1) if parent else 0, 3)
```

After creation, update parent's children list:

```python
if parent:
    parent.children.append(tool_call_id)
```

### 2.3 `current_turn_tool_calls()` API

```python
def current_turn_tool_calls(self) -> list[dict]:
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
```

All fields consumed by existing `ToolsScreen` code are preserved.

### 2.4 Depth limit

Hard cap: depth 3. Tools at depth > 3 are assigned depth 3 and mounted under the nearest depth-3 ancestor.

When a tool is capped (computed depth would be > 3), append a warning line to the AGENT ancestor at depth 3:

```python
# In open_streaming_tool_block, after depth computation:
if computed_depth > 3:
    depth = 3
    ancestor_panel = msg._subagent_panels.get(parent_tool_call_id)
    if ancestor_panel is not None:
        # Append warning to SubAgentBody via a Static widget
        ancestor_panel._body.mount(
            Static("… further nesting suppressed (depth limit reached)", classes="--depth-warning")
        )
    # If ancestor_panel is None (parent not an AGENT tool or not in _subagent_panels),
    # the warning is silently skipped. This is acceptable — depth capping is a rare edge case.
```

The `--depth-warning` CSS class uses `$text-muted` color and is defined in Phase E TCSS:
```css
.--depth-warning { color: $text-muted; padding-left: 4; }
```

---

## 3. Widget Architecture

### 3.1 Collapse state enum

```python
from enum import IntEnum

class CollapseState(IntEnum):
    EXPANDED  = 0   # body visible; each child in own state
    COMPACT   = 1   # body visible; all direct ChildPanel children forced compact
    COLLAPSED = 2   # body hidden
```

`COMPACT` propagates to direct `ChildPanel` children only. Nested `SubAgentPanel` children retain their own `collapse_state`.

### 3.2 `SubAgentBody` — named subclass

```python
from textual.containers import Vertical

class SubAgentBody(Vertical):
    """Named subclass so TCSS type selectors (SubAgentBody { ... }) match correctly."""
    pass
```

Using a plain `Vertical` with an ID would require `#subagent-body` selectors throughout. The named subclass keeps selectors readable and matches the `GroupBody` precedent in `tool_group.py`.

### 3.3 `SubAgentPanel` — full definition

File: `hermes_cli/tui/sub_agent_panel.py`

```
SubAgentPanel
├── SubAgentHeader  (height: 1)
└── SubAgentBody    (hidden until --has-children; hidden again when --collapsed)
    └── [ChildPanel | SubAgentPanel, ...]
```

```python
class SubAgentPanel(Widget):
    DEFAULT_CSS = """
    SubAgentPanel { height: auto; layout: vertical; }
    """
    can_focus = True   # required for space / ctrl+e / ctrl+x bindings to fire

    BINDINGS = [
        Binding("space",       "cycle_collapse",    show=False),
        Binding("ctrl+e",      "expand_all",        show=False),
        Binding("ctrl+shift+k","compact_all",       show=False),
        Binding("ctrl+x",      "collapse_subtree",  show=False),
    ]

    child_count:    reactive[int]          = reactive(0)
    error_count:    reactive[int]          = reactive(0)
    elapsed_ms:     reactive[int]          = reactive(0)   # wall-clock
    subtree_done:   reactive[bool]         = reactive(False)
    collapse_state: reactive[CollapseState] = reactive(CollapseState.EXPANDED)

    def __init__(self, depth: int = 0, **kwargs):
        super().__init__(**kwargs)
        self._depth: int = depth
        self._has_children: bool = False
        self._open_time: float = _time.monotonic()
        self._completed_child_count: int = 0
        self._initial_collapse: CollapseState = (
            CollapseState.COMPACT if depth >= 1 else CollapseState.EXPANDED
        )
        if depth >= 1:
            self.add_class(f"--depth-{depth}")

    def compose(self) -> ComposeResult:
        # Assign self._header before yielding. Watchers fire after on_mount (not between yields),
        # but the assignment ensures self._header is always set before on_mount runs.
        self._header = SubAgentHeader()
        yield self._header
        self._body = SubAgentBody(id="subagent-body")
        yield self._body

    def on_mount(self) -> None:
        # Set initial collapse after compose() so _body exists
        if self._initial_collapse != CollapseState.EXPANDED:
            self.collapse_state = self._initial_collapse
        if accessibility_mode():
            self._body.add_class("-accessible")

    # --- Reactive watchers ---

    def watch_child_count(self, v: int) -> None:
        self._header.update(v, self.error_count, self.elapsed_ms, self.subtree_done)

    def watch_error_count(self, v: int) -> None:
        self._header.update(self.child_count, v, self.elapsed_ms, self.subtree_done)

    def watch_elapsed_ms(self, v: int) -> None:
        self._header.update(self.child_count, self.error_count, v, self.subtree_done)

    def watch_subtree_done(self, v: bool) -> None:
        self._header.update(self.child_count, self.error_count, self.elapsed_ms, v)

    def watch_collapse_state(self, state: CollapseState) -> None:
        if not self.is_mounted:
            return
        if state == CollapseState.COLLAPSED:
            self.add_class("--collapsed")
        else:
            self.remove_class("--collapsed")
        # Guard: only show body when children exist; CSS handles the no-children case via --has-children
        self._body.display = (state != CollapseState.COLLAPSED) and self._has_children
        for child in self._body.children:
            if isinstance(child, ChildPanel):
                child.set_compact(state == CollapseState.COMPACT)
            # Nested SubAgentPanel children keep their own collapse_state

    # --- Child management ---

    def _header_widget(self, panel) -> SubAgentHeader | ToolHeader | None:
        """Return the header widget for a child panel (ChildPanel or SubAgentPanel)."""
        if isinstance(panel, ChildPanel):
            return panel._tool_header          # ToolHeader on inner block
        if isinstance(panel, SubAgentPanel):
            return panel._header               # SubAgentHeader reference
        return None

    def add_child_panel(self, panel: ChildPanel | SubAgentPanel) -> None:
        # Type is ChildPanel | SubAgentPanel (not plain ToolPanel) — compact/expand iterators
        # use isinstance(child, ChildPanel) and would silently skip a raw ToolPanel child.
        # Un-mark the previous last child
        if self._body.children:
            prev_last = self._body.children[-1]
            hdr = self._header_widget(prev_last)
            if hdr is not None:
                hdr._is_child_last = False
                # _set_gutter only on SubAgentHeader; ToolHeader uses hasattr check in _render_v4
                if isinstance(hdr, SubAgentHeader):
                    hdr._set_gutter(False)
                hdr.refresh()
        # Mark new child as last
        hdr = self._header_widget(panel)
        if hdr is not None:
            hdr._is_child_last = True
            if isinstance(hdr, SubAgentHeader):
                hdr._set_gutter(True)
            hdr.refresh()   # invalidate widget so _render_v4 picks up new _is_child_last
        self._body.mount(panel)
        if not self._has_children:
            self._has_children = True
            self.add_class("--has-children")
        self.child_count += 1

    def _notify_child_complete(
        self,
        tool_call_id: str,   # reserved for future per-child tracking
        is_error: bool,
        dur_ms: int | None,  # unused: wall-clock elapsed used instead (see elapsed_ms below)
    ) -> None:
        # Named with _ prefix to avoid Textual's on_<MessageName> handler routing convention
        if is_error:
            self.error_count += 1
        self._completed_child_count += 1
        self.elapsed_ms = int((_time.monotonic() - self._open_time) * 1000)
        if self._completed_child_count >= self.child_count > 0:
            self.subtree_done = True

    # An unprefixed name like notify_child_complete would match Textual's on_<X> handler routing
    # if a ChildComplete message were ever added (Textual auto-wires on_child_complete → ChildComplete).
    # The leading underscore prevents that accidental routing.

    # --- Actions ---

    def action_cycle_collapse(self) -> None:
        self.collapse_state = CollapseState((int(self.collapse_state) + 1) % 3)

    def action_expand_all(self) -> None:
        """Expand all direct ChildPanel children. Does not recurse into nested SubAgentPanels."""
        for child in self._body.children:
            if isinstance(child, ChildPanel):
                child.set_compact(False)

    def action_compact_all(self) -> None:
        """Compact all direct ChildPanel children. Does not recurse into nested SubAgentPanels."""
        for child in self._body.children:
            if isinstance(child, ChildPanel):
                child.set_compact(True)

    def action_collapse_subtree(self) -> None:
        self.collapse_state = CollapseState.COLLAPSED

    # --- Completion hook ---

    def set_result_summary_v4(self, summary: ResultSummaryV4) -> None:
        self.subtree_done = True
        if summary.is_error:
            self._header.set_error(summary.error_kind)

    set_result_summary = set_result_summary_v4
```

### 3.4 `SubAgentHeader` — full definition

```python
class SubAgentHeader(Widget):
    DEFAULT_CSS = "SubAgentHeader { height: 1; layout: horizontal; }"

    def compose(self) -> ComposeResult:
        # _gutter initialized with depth-0 text ("  ┃ ") directly in the Static constructor.
        # _set_gutter(bool) is called later by SubAgentPanel.add_child_panel for depth≥1 panels.
        # No explicit _set_gutter(None) call is needed — the Static constructor handles initialization.
        self._gutter = Static("  ┃ ", classes="--gutter")
        yield self._gutter
        self._label = Static("", classes="--label")
        yield self._label
        self._badges = Static("", classes="--badges")
        yield self._badges

    def update(
        self,
        child_count: int,
        error_count: int,
        elapsed_ms: int,
        done: bool,
    ) -> None:
        """Rerender badge line. Called from SubAgentPanel reactive watchers."""
        s = elapsed_ms / 1000
        if accessibility_mode():
            badge = f"calls:{child_count} err:{error_count} dur:{s:.1f}s"
        elif self.app and self.app.size.width < 80:
            badge = f"{child_count}c {error_count}e {elapsed_ms // 1000}.{(elapsed_ms % 1000) // 100}s"
        else:
            err_label = "error" if error_count == 1 else "errors"
            badge = f"{child_count} calls  {error_count} {err_label}  {s:.1f}s"
        self._badges.update(badge)
        # Color error/done badge
        if error_count > 0:
            self._badges.add_class("--has-errors")
            self._badges.remove_class("--done")
        elif done:
            self._badges.remove_class("--has-errors")
            self._badges.add_class("--done")   # $success color via TCSS
        else:
            self._badges.remove_class("--has-errors")
            self._badges.remove_class("--done")

    def on_click(self, event: events.Click) -> None:
        """Forward header clicks to parent SubAgentPanel.action_cycle_collapse."""
        if isinstance(self.parent, SubAgentPanel):
            self.parent.action_cycle_collapse()

    def set_error(self, error_kind: str | None) -> None:
        """Apply error styling (icon turns $error color, optional suffix)."""
        self._error_kind: str | None = error_kind
        self.add_class("--error")
        self.refresh()

    def _set_gutter(self, is_child_last: bool) -> None:
        """Update gutter prefix. Called only by SubAgentPanel.add_child_panel for depth≥1 panels.
        False = non-last child (├─). True = last child (└─).
        Depth-0 panels initialize self._gutter in compose() directly; _set_gutter is never called on them.
        """
        acc = accessibility_mode()
        if is_child_last:
            self._gutter.update("  └─ " if not acc else "  \\- ")
        else:
            self._gutter.update("  ├─ " if not acc else "  +- ")
```

`_is_child_last` is set on `SubAgentHeader` by `add_child_panel`, which uses `_header_widget` to obtain the header reference. After setting the attribute, `_set_gutter(False)` or `_set_gutter(True)` is called with the literal value (not a read-back of the attribute). `SubAgentHeader` at depth 0 has `_is_child_last` absent (never set); at depth ≥ 1 it is set by `add_child_panel`.


### 3.5 Gutter prefix logic — `_is_child_last` three-state

Both `ToolHeader._render_v4` (for `ChildPanel`) and `SubAgentHeader._set_gutter` (for nested `SubAgentPanel`) use a three-way distinction:

| `hasattr(hdr, "_is_child_last")` | `hdr._is_child_last` | Prefix |
|---|---|---|
| False (absent) | — | `  ┃ ` (top-level / not a child) |
| True | False | `  ├─ ` (non-last child) |
| True | True | `  └─ ` (last child) |

`_render_v4` gutter section — replaces the existing `if self._is_child_diff` block:

```python
acc = accessibility_mode()
if hasattr(self, "_is_child_last"):
    # Child of a SubAgentPanel: show branch connector
    if self._is_child_last:
        gutter_text = Text("  └─ " if not acc else "  \\- ", style="dim")
    else:
        gutter_text = Text("  ├─ " if not acc else "  +- ", style="dim")
    gutter_w = 5   # "  └─ " is 5 cells wide
elif self._is_child_diff:
    # Existing diff-attach gutter (unchanged)
    gutter_text = Text("  ╰─", style="dim")
    gutter_w = 4
elif focused:
    color = self._focused_gutter_color   # existing attribute
    gutter_text = Text("  ┃", style=f"bold {color}")
    gutter_w = 3
else:
    gutter_text = Text("  ┊", style="dim")
    gutter_w = 3
t.append_text(gutter_text)
# gutter_w is used downstream in FIXED_PREFIX_W computation — all branches set it
```

`_is_child_last` takes precedence over `_is_child_diff` (child-of-agent overrides diff-attach gutter). These states are mutually exclusive in practice — a diff block is never mounted as a child of a `SubAgentPanel`.

`gutter_text` is always a `rich.text.Text` object (not a plain string). `gutter_w` is always set before the downstream `FIXED_PREFIX_W` computation. Both invariants hold in all four branches above.

`_is_child_last` is never set in `ToolHeader.__init__` — it is absent by default. `SubAgentPanel.add_child_panel` sets it via `hdr._is_child_last = True/False`.

### 3.6 `ChildPanel` — full definition

File: `hermes_cli/tui/child_panel.py`

```python
class ChildPanel(ToolPanel):
    BINDINGS = [Binding("space", "toggle_compact", show=False, priority=True)]
    # priority=True overrides ToolPanel's space → action_toggle_l0_restore

    def __init__(self, block, tool_name="", depth=1, parent_subagent=None, **kwargs):
        super().__init__(block, tool_name=tool_name, **kwargs)  # forward widget kwargs (id, classes, etc.)
        self._compact_mode: bool = True
        self._depth: int = depth
        self._parent_subagent: SubAgentPanel | None = parent_subagent
        self._start_time: float = _time.monotonic()
        self.add_class("--compact")
        if depth >= 1:
            self.add_class(f"--depth-{depth}")

    @property
    def _tool_header(self) -> ToolHeader:
        """The inner ToolHeader widget — used by SubAgentPanel.add_child_panel.
        `block` is a StreamingToolBlock; `._header` is the ToolHeader set in ToolBlock.__init__."""
        return self._block._header

    def set_compact(self, value: bool) -> None:
        if value == self._compact_mode:
            return
        self._compact_mode = value
        if value:
            self.add_class("--compact")
        else:
            self.remove_class("--compact")

    def action_toggle_compact(self) -> None:
        self.set_compact(not self._compact_mode)

    def watch_collapsed(self, value: bool) -> None:
        pass  # compact driven by --compact CSS class; collapsed reactive is a no-op here

    def set_result_summary(self, summary: ResultSummaryV4) -> None:
        super().set_result_summary(summary)
        # ResultSummaryV4 has no duration_ms field (slots=True; missing attr → AttributeError)
        # Compute duration from wall-clock instead
        dur_ms = int((_time.monotonic() - self._start_time) * 1000)
        if self._parent_subagent is not None:
            self._parent_subagent._notify_child_complete(
                getattr(self._block, "_tool_call_id", ""),
                summary.is_error,
                dur_ms,
            )
        if summary.is_error and self._compact_mode:
            self.set_compact(False)   # auto-expand errored child

    def set_result_summary_v4(self, summary: ResultSummaryV4) -> None:
        self.set_result_summary(summary)
```

### 3.7 Mount points and ordering

`MessagePanel` gains in `__init__`:

```python
self._subagent_panels: dict[str, SubAgentPanel] = {}
self._pending_children: dict[str, list] = {}
self._flush_scheduled: set[str] = set()
```

`_mount_nonprose_block(widget, parent_tool_call_id: str | None = None)`:

```python
def _mount_nonprose_block(self, widget, parent_tool_call_id=None):
    if parent_tool_call_id is not None:
        parent = self._subagent_panels.get(parent_tool_call_id)
        if parent is not None:
            # Child of a SubAgentPanel: mount inside it; skip _maybe_start_group
            parent.add_child_panel(widget)
            return
        # Race: child arrives before parent is mounted — buffer
        self._pending_children.setdefault(parent_tool_call_id, []).append(widget)
        if parent_tool_call_id not in self._flush_scheduled:
            self._flush_scheduled.add(parent_tool_call_id)
            self.call_after_refresh(self._flush_pending_children, parent_tool_call_id)
        return
    # --- Top-level path (parent_tool_call_id is None) ---
    # Mount at normal position using existing logic, then run grouping rules
    self._mount_at_normal_position(widget)   # existing mount-before-tool_pending logic
    self._maybe_start_group(widget)          # existing ToolGroup semantic grouping
```

`_maybe_start_group` is called only in the top-level branch. Children arriving via `parent_tool_call_id` (both the parent-found path and the buffered path) never reach `_maybe_start_group`.

`_flush_pending_children(parent_tool_call_id)`:

```python
def _flush_pending_children(self, parent_tool_call_id: str) -> None:
    self._flush_scheduled.discard(parent_tool_call_id)
    # discard() re-arms scheduling: a new child arriving after this flush
    # will find parent_tool_call_id absent from _flush_scheduled and schedule
    # a fresh call_after_refresh. Without discard (using remove()), a KeyError
    # would fire; without clearing at all, the guard would block the next flush.
    children = self._pending_children.pop(parent_tool_call_id, [])
    parent = self._subagent_panels.get(parent_tool_call_id)
    if parent is None:
        # Parent AGENT tool was never created; mount orphaned children flat
        for child in children:
            self._mount_nonprose_block(child, parent_tool_call_id=None)
        return
    for child in children:
        parent.add_child_panel(child)
```

**Registration**: in `_ToolRenderingMixin.open_streaming_tool_block`, after creating `SubAgentPanel`:

```python
panel = SubAgentPanel(depth=depth, ...)
msg._subagent_panels[tool_call_id] = panel   # register BEFORE _mount_nonprose_block
msg._mount_nonprose_block(panel, parent_tool_call_id=parent_tool_call_id)
```

Registration before `_mount_nonprose_block` ensures the panel is findable if a sibling child arrives in the same event-loop tick.

### 3.8 AGENT tool with 0 children

`SubAgentPanel` always created for AGENT-category tools at open time. Without `--has-children`, aggregate chrome (badges, body) is hidden by CSS. If the tool closes with 0 children, the panel renders identically to a `ToolPanel`. No DOM swap.

### 3.9 Completion hook for `SubAgentPanel`

`_active_streaming_blocks[tool_call_id]` → `StreamingToolBlock`. `getattr(block, "_tool_panel", None)` → `SubAgentPanel`. `close_streaming_tool_block` calls `panel.set_result_summary_v4(summary)` → marks `subtree_done = True`, applies error styling.

**Ordering**: the `_agent_stack.remove(tool_call_id)` call (Phase A) happens **before** `panel.set_result_summary_v4(summary)`. This ensures that any completion-triggered activity (e.g., parent receiving `subtree_done`) does not see the now-closed tool still on the stack.

---

## 4. Compact Mode

### 4.1 CSS body hiding

```css
ChildPanel.--compact ToolBodyContainer { display: none; }
```

`ChildPanel.watch_collapsed` is a no-op. Other `ToolPanel` methods that read `self.collapsed` continue to work — the reactive is still settable; it simply has no visual effect in `ChildPanel` (CSS class governs display instead).

### 4.2 Streaming in compact mode

Body hidden by CSS; `_render_body()` still buffers lines in `_all_plain`/`_all_rich`. On expand, the log is already populated.

### 4.3 Error escalation

`ChildPanel.set_result_summary` detects `is_error=True` → calls `self.set_compact(False)` (auto-expands) and `parent._notify_child_complete(..., is_error=True, ...)`. Error badge: `$error` color when > 0, `$success` when 0 and `subtree_done=True`.

---

## 5. Visual Design

### 5.1 Gutter prefixes

Full three-state table (applies to both `ToolHeader` in `ChildPanel` and `SubAgentHeader` in nested `SubAgentPanel`):

| `hasattr(hdr, "_is_child_last")` | `hdr._is_child_last` | Normal | Accessible |
|---|---|---|---|
| False (top-level) | — | `  ┃ ` / `  ┊ ` (focus) | `  | ` |
| True | False (non-last) | `  ├─ ` | `  +- ` |
| True | True (last) | `  └─ ` | `  \- ` |

`_is_child_last` is absent on all headers by default. `SubAgentPanel.add_child_panel` sets it and calls `_set_gutter` / triggers `refresh()`.

### 5.2 Indent via CSS

```css
SubAgentPanel.--depth-1 { padding-left: 2; }
SubAgentPanel.--depth-2 { padding-left: 4; }
SubAgentPanel.--depth-3 { padding-left: 6; }
```

Depth-0 has no depth class.

`SubAgentBody` provides the vertical `│` tree connector via `border-left: tall $text-muted`. `apply_skin()` updates this automatically through Textual's CSS variable machinery.

### 5.3 Narrow terminal (< 80 cols)

- Child labels: truncate after 20 chars
- Aggregate badges: `4c 1e 2.3s` format (see `SubAgentHeader.update`)

### 5.4 Accessibility mode

`HERMES_NO_UNICODE` / `HERMES_ACCESSIBLE`:
- Gutter prefixes: see table §5.1 "Accessible" column
- Aggregate badges: `calls:4 err:1 dur:2.3s`
- `SubAgentBody` gains `-accessible` class in `SubAgentPanel.on_mount()` → triggers TCSS accessibility rule (removes border-left, adds padding-left)

---

## 6. Interaction Model

### 6.1 Keyboard

| Key | Scope | Action |
|---|---|---|
| `space` | `SubAgentPanel` focused | `action_cycle_collapse` — EXPANDED → COMPACT → COLLAPSED |
| `space` | `ChildPanel` focused | `action_toggle_compact` — toggle individual (priority=True) |
| `ctrl+e` | `SubAgentPanel` | `action_expand_all` — expand all direct ChildPanel children |
| `ctrl+shift+k` | `SubAgentPanel` | `action_compact_all` — compact all direct ChildPanel children |
| `ctrl+x` | `SubAgentPanel` | `action_collapse_subtree` — set COLLAPSED |

`ctrl+c` is NOT used (intercepted app-level). `ctrl+e`, `ctrl+shift+k`, `ctrl+x` verified unused in all existing `BINDINGS`.

`ctrl+shift+k` sends xterm sequence `\x1b[75;6u` (kitty protocol) or `\x1b[K` (VT100 erase-to-end-of-line — NOT `shift+k`). Textual 8.x uses the kitty keyboard protocol when the terminal supports it (`TERM=xterm-kitty`, `TERM=xterm-256color` with XTGETTCAP). Standard Linux `xterm` without kitty protocol does NOT reliably deliver `ctrl+shift+k`. Mitigation: the `action_compact_all` action is also reachable via context menu (§6.4) and does not require a direct key binding to be functional. If a future audit finds `ctrl+shift+k` unreliable in CI, replace with `ctrl+k`.

### 6.2 Browse navigate

`alt+[` / `alt+]` are NOT used — unreliable escape sequences on Linux/macOS.

Replacement: `ctrl+alt+up` / `ctrl+alt+down` (xterm sequences `\x1b[1;7A` / `\x1b[1;7B`):

```python
Binding("ctrl+alt+up",   "jump_subagent_prev", "Prev agent", show=False),
Binding("ctrl+alt+down", "jump_subagent_next", "Next agent", show=False),
```

Shown in `HelpOverlay`, not in footer.

### 6.3 Mouse

| Event | Target | Action |
|---|---|---|
| Click header | `SubAgentHeader` | `action_cycle_collapse` |
| Click header | `ChildPanel ToolHeader` | `action_toggle_compact` |
| Right-click | `SubAgentHeader` | Context menu (§6.4) |
| Right-click | `ChildPanel` | Existing `ToolPanel` context menu |

### 6.4 Context menu — `SubAgentPanel`

```
 ┌─ Task: run-tests ──────────────────┐
 │  Expand direct children  Ctrl+E    │
 │  Compact direct children Ctrl+⇧K   │
 │  Collapse subtree        Ctrl+X    │
 │  ────────────────────────────────  │
 │  Copy all output                   │
 │  Copy tool call IDs                │
 └────────────────────────────────────┘
```

---

## 7. Browse Mode Integration

### 7.1 New anchor type

```python
class BrowseAnchorType(Enum):
    ...
    SUBAGENT_ROOT = "subagent_root"
```

```python
_BROWSE_TYPE_GLYPH = {
    ...,
    "subagent_root": "🤖",   # accessible fallback: "A"
}
```

### 7.2 `_rebuild_browse_anchors` update

1. Emit `SUBAGENT_ROOT` for each depth-0 `SubAgentPanel`.
2. When `collapse_state == CollapseState.COLLAPSED`, skip walking `SubAgentBody` (analogous to existing `ToolGroup.collapsed` skip).
3. `COMPACT` or `EXPANDED`: children emit `TOOL_BLOCK` anchors normally.

### 7.3 Navigation

```python
def action_jump_subagent_prev(self) -> None:
    self._jump_anchor(-1, BrowseAnchorType.SUBAGENT_ROOT)

def action_jump_subagent_next(self) -> None:
    self._jump_anchor(+1, BrowseAnchorType.SUBAGENT_ROOT)
```

---

## 8. `/tools` Overlay Integration

### 8.1 Tree view

`ToolsScreen` gains `self._tree_view: bool = True`.

`_rebuild(records)` in tree mode:

1. `by_id = {r["tool_call_id"]: r for r in records}`
2. Roots: `[r for r in records if r["parent_tool_call_id"] is None]`
3. DFS: emit root row, recurse into `by_id[child_id]` for each `child_id` in `r["children"]`
4. Depth-1 rows: `├─` or `└─` prefix (non-last / last sibling) + 2-space indent + `$text-muted`, label ≤ 20 chars
5. Depth-2 rows: `├─` or `└─` prefix + 4-space indent + `$text-disabled`, label ≤ 16 chars

   The DFS emitter tracks whether each child is the last in its parent's `children` list; `└─` is used for the last child, `├─` for all others — identical to the widget gutter logic in §3.5.

Timeline mode: existing flat chronological ordering (unchanged).

```python
BINDINGS = [
    ...,
    Binding("t", "toggle_view", "Tree/Timeline", show=True),
]
```

Footer Static updated to include `[t] tree/timeline`.

---

## 9. Implementation Phases

### Phase A — Data model + inference (no UI)

**Files**: `hermes_cli/tui/_app_tool_rendering.py`

1. `_ToolCallRecord` dataclass (§2.2)
2. `_agent_stack: list[str]` in `HermesApp.__init__`
3. Update `open_streaming_tool_block` (§2.1 + §2.2)
4. Update **both** `close_streaming_tool_block` and `close_streaming_tool_block_with_diff` to pop stack
5. Update `current_turn_tool_calls()` (§2.3)

**Tests** (`tests/tui/test_nested_data_model.py`): 9 tests

- `test_agent_stack_push_pop`
- `test_agent_stack_pop_via_with_diff`
- `test_child_assigned_to_parent`
- `test_explicit_parent_overrides_stack`
- `test_depth_computation_0_1_2`
- `test_depth_cap_at_3`
- `test_children_list_updated`
- `test_current_turn_tool_calls_shape`
- `test_current_turn_tool_calls_children_field`

### Phase B — `SubAgentPanel` + `SubAgentHeader` + `SubAgentBody`

**Files created**: `hermes_cli/tui/sub_agent_panel.py`

Implements §3.1–§3.5, §3.8–§3.9.

`SubAgentPanel.compose()` assigns both `self._header` and `self._body` before yielding:

```python
def compose(self) -> ComposeResult:
    self._header = SubAgentHeader()
    yield self._header
    self._body = SubAgentBody(id="subagent-body")
    yield self._body
```

`DEFAULT_CSS`:
- `SubAgentPanel`: `height: auto; layout: vertical`
- `SubAgentHeader`: `height: 1; layout: horizontal`

**Tests** (`tests/tui/test_sub_agent_panel.py`): 14 tests

- `test_subagent_panel_compose` — both header and body in DOM
- `test_collapse_state_cycling` — EXPANDED → COMPACT → COLLAPSED → EXPANDED
- `test_collapsed_hides_body` — `COLLAPSED` → `_body.display == False`
- `test_collapsed_css_class_added` — `--collapsed` added when COLLAPSED, removed on expand
- `test_compact_forces_children_compact` — COMPACT calls `set_compact(True)` on ChildPanel children
- `test_compact_skips_nested_subagent` — nested SubAgentPanel children NOT compacted
- `test_add_child_increments_count` — `child_count` increments after `add_child_panel`
- `test_has_children_class_added` — absent at init, present after first child
- `test_last_child_gutter_flag` — after 2 `MagicMock(spec=ChildPanel)` children (with `_tool_header=MagicMock()`): first has `_tool_header._is_child_last=False`, second has `True`; `spec=ChildPanel` required so `isinstance(mock, ChildPanel)` returns True inside `_header_widget`
- `test_prev_last_updated_on_new_child` — same `MagicMock(spec=ChildPanel)` setup; adding 3rd child updates second to `False`
- `test_error_count_increments` — `error_count` up on error child completion
- `test_completed_child_count_tracks_completions`
- `test_subtree_done_when_all_complete` — `subtree_done=True` when `_completed_child_count >= child_count`
- `test_set_result_summary_v4_marks_done`

### Phase C — `ChildPanel` + MessagePanel wiring

**Files created**: `hermes_cli/tui/child_panel.py`  
**Files changed**: `hermes_cli/tui/widgets/message_panel.py`, `hermes_cli/tui/_app_tool_rendering.py`

1. `ChildPanel` (§3.6): `watch_collapsed` no-op, `set_result_summary`, `set_compact`, `_tool_header` property
2. `MessagePanel.__init__`: add `_subagent_panels`, `_pending_children`, `_flush_scheduled`
3. `_mount_nonprose_block(widget, parent_tool_call_id=None)` (§3.7)
4. `_flush_pending_children` with flat-mount fallback (§3.7)
5. `_ToolRenderingMixin.open_streaming_tool_block`:
   - AGENT tools: create `SubAgentPanel`, register in `msg._subagent_panels[tool_call_id] = panel` BEFORE `_mount_nonprose_block`
   - Non-AGENT with parent: create `ChildPanel`
   - Pass `parent_tool_call_id` to `_mount_nonprose_block`

**Tests** (`tests/tui/test_child_panel.py`): 11 tests

- `test_child_panel_starts_compact`
- `test_toggle_compact_expands`
- `test_space_key_priority` — priority=True fires before ToolPanel binding
- `test_watch_collapsed_noop` — setting `collapsed` doesn't affect body visibility
- `test_parent_notified_on_complete`
- `test_error_auto_expands_child`
- `test_orphan_child_mounts_flat` — no parent → flat mount
- `test_buffer_flush_after_parent_mount`
- `test_flush_deduplication` — two children before parent → single `call_after_refresh`, both flushed
- `test_maybe_start_group_skipped` — child with parent_tool_call_id does NOT trigger grouping
- `test_subagent_panels_registration` — patches `_mount_nonprose_block` with a `side_effect` that asserts `tool_call_id in msg._subagent_panels` before proceeding with the real mount; verifies registration happens before the mount call

### Phase D — Browse anchors + `/tools` overlay

**Files**: `_browse_types.py`, `_app_browse.py`, `tools_overlay.py`, `app.py`

1. `SUBAGENT_ROOT` in `BrowseAnchorType` + glyph in `_BROWSE_TYPE_GLYPH`
2. `_rebuild_browse_anchors()` update (§7.2)
3. `action_jump_subagent_prev/next` + `ctrl+alt+up/down` bindings
4. `ToolsScreen` DFS tree view + `[t]` binding + footer text

**Tests** (`tests/tui/test_nested_browse_overlay.py`): 9 tests

- `test_subagent_root_anchor_emitted`
- `test_subagent_root_glyph_defined`
- `test_collapsed_panel_children_skipped`
- `test_ctrl_alt_bindings_present`
- `test_tools_overlay_tree_view_indent`
- `test_tools_overlay_dfs_ordering`
- `test_tools_overlay_timeline_toggle`
- `test_tools_overlay_footer_t_binding`
- `test_tools_overlay_children_field_used`

### Phase E — TCSS

**Files**: `hermes_cli/tui/hermes.tcss`

```css
/* === Nested Agent Tool Tree === */

SubAgentPanel { margin-bottom: 1; }
SubAgentHeader { /* height: 1 is in DEFAULT_CSS */ }

SubAgentPanel.--depth-1 { padding-left: 2; }
SubAgentPanel.--depth-2 { padding-left: 4; }
SubAgentPanel.--depth-3 { padding-left: 6; }

/* NOTE: the following two rules have equal specificity (0,1,1).
   CSS ordering is load-bearing: --collapsed MUST appear AFTER --has-children.
   Do not reorder. */
SubAgentBody {
    border-left: tall $text-muted;
    margin-left: 2;
    padding-left: 1;
    display: none;
}
SubAgentPanel.--has-children SubAgentBody { display: block; }
SubAgentPanel.--collapsed SubAgentBody    { display: none; }

/* Child compact: hide body */
ChildPanel.--compact ToolBodyContainer { display: none; }

/* Accessibility: replace border with padding */
SubAgentBody.-accessible {
    border-left: none;
    padding-left: 2;
}

/* Badges hidden until first child */
SubAgentHeader .--badges { display: none; }
SubAgentPanel.--has-children SubAgentHeader .--badges { display: block; }

/* Error/done badge coloring */
SubAgentHeader .--badges.--has-errors { color: $error; }
SubAgentPanel.--has-children SubAgentHeader .--badges.--done { color: $success; }

/* Focus styling: show highlight on header when SubAgentPanel itself is focused */
SubAgentPanel:focus SubAgentHeader { background: $boost; }
```

**Tests** (`tests/tui/test_nested_css.py`): 6 tests

- `test_depth_padding_classes`
- `test_no_children_body_hidden`
- `test_has_children_reveals_body`
- `test_collapsed_overrides_has_children` — both classes → display:none (CSS order verified)
- `test_child_compact_body_hidden`
- `test_accessible_border_replaced`

---

## 10. Error Handling

| Scenario | Behavior |
|---|---|
| Parent AGENT closes before children | Children see empty stack; mount flat |
| 0 children at close | Panel stays without `--has-children`; no DOM swap |
| Duplicate `tool_call_id` | Second open is no-op; warning logged |
| Depth > 3 | Capped at 3; ancestor gets warning line |
| Child before parent mounted | Buffered; flushed on `call_after_refresh` |
| Multiple children before parent | Single `call_after_refresh` per parent |
| Parent AGENT never created | `_flush_pending_children` mounts children flat. AGENT children among them are already registered in `_subagent_panels` (registration happens in `open_streaming_tool_block` before `_flush_pending_children` runs), so their own children are still found correctly. No drop, no leak. |
| AGENT closes via `with_diff` | Stack popped (both close paths updated Phase A) |
| Parallel AGENT tools | Children assigned to innermost stack entry; known limitation |

---

## 11. Test Summary

| File | Tests | Phase |
|---|---|---|
| `test_nested_data_model.py` | 9 | A |
| `test_sub_agent_panel.py` | 14 | B |
| `test_child_panel.py` | 11 | C |
| `test_nested_browse_overlay.py` | 9 | D |
| `test_nested_css.py` | 6 | E |
| **Total** | **49** | — |

---

## 12. Non-goals

- Mouse text selection within the tree (H1, deferred)
- Compact/responsive layout mode (M2, separate spec)
- Drag-to-reorder children
- Collapse state persisted across sessions
- `TreeConnector` DOM widget (CSS border-left used instead)

---

## 13. Resolved Questions

**Q: Three-state gutter from one boolean?**  
A: `hasattr(hdr, "_is_child_last")` detects child context; absent = top-level. See §3.5.

**Q: `SubAgentPanel`-as-child: does it get gutter management?**  
A: Yes. `_header_widget(panel)` returns `SubAgentHeader` for nested `SubAgentPanel` children. `_is_child_last` is set on `SubAgentHeader`; `_set_gutter` updates the prefix. See §3.3, §3.4.

**Q: What if the API sends explicit `parent_tool_use_id` in future?**  
A: Strategy A handles it — explicit wins over stack.

**Q: Grandchild agents (depth 2)?**  
A: AGENT at depth 1 creates its own `SubAgentPanel` (`--depth-1`), pushes stack, children mount inside at depth 2.

**Q: Does `apply_skin()` need manual refresh?**  
A: No — CSS variables update automatically via Textual's CSS variable machinery.

**Q: `ToolGroup` rules for children?**  
A: `_maybe_start_group` skipped when `parent_tool_call_id` is set and parent found (§3.7).

**Q: `_flush_pending_children` when parent never created?**  
A: Children mounted flat via recursive `_mount_nonprose_block(child, parent_tool_call_id=None)`. No drop, no memory leak — `_pending_children.pop` ensures cleanup.
