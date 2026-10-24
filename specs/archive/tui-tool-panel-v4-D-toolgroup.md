# Sub-spec D — ToolGroup Widget + Reparenting Spike

**Status:** Draft 1 — 2026-04-19
**Parent:** `tui-tool-panel-v4-spec.md`
**Blocks phases:** P5 (ToolGroup widget), behind `display.tool_group_widget` flag.
**Elaborates:** v4 §5 (entirely), §0.14, §0.15, §16.8, §16.9.
**Identifiers from sub-spec A:** uses `tool_call_id` / `panel_id` as defined in A §2.

> **This sub-spec sits closer to the reparenting failure mode than any other v4 sub-spec.**
> Every design decision below must survive the §0 post-mortem checklist.

---

## §0 v3 post-mortem — MANDATORY review criterion (verbatim from v4 §13.5)

> Attach this to every sub-spec review prompt and every phase-impl prompt.
> A sub-spec or PR that drifts toward any of these patterns must be **rejected, not patched**.
>
> **What v3 got wrong (why it was reverted):**
>
> 1. **ToolAccent left rail.** A permanent 2-cell colored rail to the left of every tool panel.
>    Looked noisy in dense turns, stole horizontal budget, duplicated information already in the
>    icon. v4 bans rails; category color lives in icon + optional MCP chip only.
> 2. **TurnPhase state machine.** A global reactive sequencing tool lifecycle across the turn
>    (PREPARING → TOOLS → RESPONDING → DONE). Produced cascading re-renders, scroll jank, and
>    coupling between unrelated widgets. v4 bans global phase reactives; every tool panel owns
>    its own lifecycle.
> 3. **ResultPill chrome.** A large pill widget under each tool summarizing the result with icon
>    + chip + actions — dominated the visual weight of the panel more than the actual output.
>    v4 keeps a single compact line (hero chip + actions row) and hides everything behind
>    focus/hover.
> 4. **Mandatory Header/Body/Footer three-widget tree.** Every tool always mounted three children
>    even when the body was 1 line. Inflated layout cost and broke snapshot parity. v4 mounts
>    optional widgets lazily on first use.
> 5. **Reparenting tool panels mid-turn.** v3's grouping moved panels between containers during
>    streaming. Produced layout thrash, focus loss, scroll jumps. v4 only permits reparenting in
>    one place (ToolGroup creation at the moment of grouping, never mid-stream), and only behind
>    a spike gate (§16.9).
> 6. **Big-bang landing.** v3 shipped all visual changes together; regressions were hard to
>    isolate. v4 ships one behavior change per phase behind an independent config flag.
>
> **Reviewer heuristic:** if a sub-spec proposes a new persistent chrome widget, a turn-level
> reactive, a cross-panel coupling, or a reparenting path that isn't §16.9 — reject it.

**This sub-spec's specific obligation:** reject any design that allows reparenting outside the
single allowed window described in §3.2. If the spike (§7) fails, the entire §3 reparenting
path is abandoned in favour of the v2 CSS-class fallback (§8.2); no partial middle ground.

---

## §1 Scope

### In scope

- `ToolGroup(Widget)` final API: compose tree, reactive state, mount/unmount semantics.
- `GroupHeader(Widget)` and `GroupBody(Widget)` internals.
- Grouping-trigger contract: exact moment reparenting is permitted.
- Parent-child mount ordering: ToolGroup replaces first-panel slot vs sibling mount.
- Snapshot parity approach: ≥2-member threshold (rationale in §2.5).
- Aggregate summary fields, update cadence (v4 §5.4).
- Browse mode behaviour — group-as-anchor vs member-as-anchor (v4 §5.5).
- CSS / TCSS additions, gutter budget (v4 §16.8).
- Spike experiment definition before P5 starts (v4 §16.9).
- Fallback path when reparenting fails (v4 §16.9).
- Migration from v2 CSS-class virtual grouping.

### Out of scope

- Result parsing (→ sub-spec C).
- Classification / ToolCategory (→ sub-spec B).
- Orchestrator event bus / `tool_call_id` minting (→ sub-spec A).
- `/tools` timeline overlay (→ sub-spec E).
- Rule 4 (same-path chain) — **dropped** per v4 §5.3. Not re-introduced here.

---

## §2 ToolGroup widget API

### 2.1 North-star mockups (v4 §0.14, §0.15)

**Expanded:**
```
  ┊ ▾ edited hermes_cli/tui/app.py               +24 -8   620ms   3 ops
  │ │
  │ │  ┊ 󰈙 src/tui/app.py                               8.1kb   12ms
  │ │  ┊ ✎ src/tui/app.py                        +24 -8         480ms
  │ │  ┊ ╰─ diff                                          +24 -8
  │ │  │   @@ -100,8 +100,24 @@
  │ │  │  … 32 lines …
```

**Collapsed:**
```
  ┊ ▸ edited hermes_cli/tui/app.py               +24 -8   620ms   3 ops
```

Key observations from mockups:
- Group gutter prefix: `│ │  ` (2+2+2 cells: indent + continuation + gap). Child panels'
  own `┊` follows immediately after. Total fixed prefix before child `┊`: 9 cells (matches v4 §16.8).
- Group header uses the same leading `┊` as child panels — rendered from `GroupHeader`, not
  from child `ToolPanel`.
- Toggle chevron `▸`/`▾` immediately after `┊ `.
- Collapsed state: single header line only; children `display: none`.
- Expanded state: blank continuation row + children.

### 2.2 Widget tree

```
ToolGroup(Widget)
    ├── GroupHeader(Widget)      # ┊ ▾/▸ {summary}   {agg chips}  {duration}  {N ops}
    └── GroupBody(Widget)        # indented container; display:none when collapsed
        ├── ToolPanel            # child 0 (reparented or never moved)
        ├── ToolPanel            # child 1
        └── ToolPanel            # child N
```

`GroupBody.display` toggled by `ToolGroup.collapsed` reactive.

### 2.3 `ToolGroup` dataclass-level API

```python
class ToolGroup(Widget):
    DEFAULT_CSS = "ToolGroup { height: auto; layout: vertical; }"
    _content_type: str = "tool-group"    # prevents MessagePanel type-gap spacer
    can_focus = True                     # group as a browse stop

    # Reactive — toggled by GroupHeader click or keyboard
    collapsed: reactive[bool] = reactive(False, layout=True)

    def __init__(
        self,
        group_id: str,               # uuid hex (matches v2 CSS class id for migration)
        summary_rule: int,           # 1=diff-attach 2=search-open 3=shell 3b=search-batch
        **kwargs: object,
    ) -> None: ...

    def compose(self) -> ComposeResult:
        yield GroupHeader(group_id=self._group_id)
        yield GroupBody()

    # Called once per newly completed child panel
    def recompute_aggregate(self) -> None: ...

    # Add a panel as a child (only called from _apply_group_widget, never externally)
    def _append_panel(self, panel: ToolPanel) -> None: ...

    # Browse API (§5)
    def focus_first_child(self) -> None: ...
    def focus_last_child(self) -> None: ...

    # Resize guard (§2.6)
    def on_resize(self, event: Resize) -> None: ...
```

### 2.4 `GroupHeader` API

```python
class GroupHeader(Widget):
    DEFAULT_CSS = """
    GroupHeader {
        height: 1;
        layout: horizontal;
    }
    """
    can_focus = False   # GroupHeader is not a separate browse stop

    # Updated by ToolGroup.recompute_aggregate()
    def update(
        self,
        summary_text: str,        # e.g. "edited hermes_cli/tui/app.py"
        diff_add: int,
        diff_del: int,
        duration_ms: int,
        child_count: int,
        collapsed: bool,
    ) -> None: ...
```

Renders as a single `Static` line — no child widgets. Rich `Text` composed internally.
No persistent chrome widgets. No separate pill, chip, or action row on the header row.

### 2.5 Snapshot parity — ≥2-member threshold

**Decision:** `ToolGroup` materialises only when it has ≥2 member panels.

**Rationale:**
- If a group materialises at member-1, then a single ToolPanel inside a ToolGroup renders
  differently from a standalone ToolPanel. That breaks v2 snapshot parity even before the
  second member arrives.
- With a threshold of 2: the first panel mounts normally as a standalone `ToolPanel`.
  Only when the second panel's grouping rule fires does reparenting occur (see §3).
  A group with 1 member never exists in the DOM.
- Alternative (no threshold, but group at 1 member renders identically): rejected because
  it requires a zero-indent GroupHeader silently wrapping every grouped-by-rule panel, which
  adds DOM complexity and a fragile identity contract.

**Consequence:** from the user's perspective, the group appears atomically when the second
panel mounts — acceptable flicker budget because it happens between tool calls, not mid-stream.

### 2.5a Undo/retry on group members — RESOLVED (user decision 2026-04-19)

**Rule: undo on any member of a group is atomic at the group level.**

- SPEC-C Turn-Undo targeting any member of a `ToolGroup` undoes the **entire group** — all
  members at once — and removes the `ToolGroup` widget in a single DOM operation. The
  group is unmounted; no member survives.
- Retry is symmetric: retrying any grouped member re-dispatches every member of the group.
  Because every retry gets a new `tool_call_id` (sub-spec A §7.4), the re-dispatched
  panels are *new* panels; grouping rules re-evaluate from scratch on mount. Retry does
  not attempt to re-populate the old group in place.
- Consequence: a 1-member `ToolGroup` **never exists in the DOM**. The threshold-≥2
  invariant (§2.5) and "single source of truth" reparenting rule (§3.5) both hold without
  exception. No second reparenting path.

**Rationale:** a grouped series represents a single logical operation to the user
("edited 3 files", "searched then opened"). Undoing half of it produces an incoherent
intermediate state. Atomic-group undo matches git-squash-style semantics and is simpler
than per-member undo; UI never needs to handle partial groups. This is an intentional
scope constraint, not a compromise — documented prominently in SPEC-C integration.

**SPEC-C integration requirement:** the undo confirmation overlay must detect when the
target is a grouped panel and update its message: `"Undo 3 grouped tool calls?"` instead
of `"Undo 1 tool call?"`. **T26 test covers this** (not T22 — T22 is the browse-Enter test
in §10; the atomic-undo test is T26, added in §10).

> **Review (sonnet iter-1):** T22 collision — §2.5a originally referenced "T22" for the
> atomic-undo SPEC-C test, but T22 in the §10 test table is already assigned to the browse
> `Enter`-on-collapsed-group test. Renumbered here to T26 (appended to §10 table below) to
> eliminate the collision. FIXED-INLINE.

### 2.6 Resize guard (v4 §16.8)

```
on_resize:
    if terminal_width < 80:
        force collapsed = True
        # Do NOT store this as user_collapsed; resume user state on next resize
    else if terminal_width >= 80 and not user_has_explicitly_collapsed:
        restore last explicit collapsed state (default: False)
```

`user_collapsed: bool = False` tracks explicit user action; resize-driven state is transient.
Children are never destroyed on resize; only `GroupBody.display` changes.

**Review note (opus 2026-04-19):** focus safety on auto-collapse is unspecified. If a
child `ToolPanel` (or a widget inside it) holds focus when `on_resize` forces
`collapsed=True` via `--narrow`, and `GroupBody.display=none` hides the focus owner,
Textual will either emit a focus-loss warning or silently strand focus in the void. Same
risk on user-driven collapse (§5.4 / T17). **Required:** before toggling `collapsed=True`
(both user- and resize-driven paths), call `self.focus()` to re-parent focus onto the
`ToolGroup` itself if any descendant currently has focus. Add a test:
T17b "child has focus → user collapses → ToolGroup.has_focus = True, no stranded focus".
Flagged for inline addition in P5 impl; not edited into the widget pseudocode here
because the fix cuts across §5.2/§5.4 as well.

---

## §3 Grouping trigger contract

### 3.1 Call site

`_maybe_start_group` (currently in `tool_group.py`) is called from
`MessagePanel._mount_nonprose_block` **before** `new_panel` is added to the DOM:

```python
# widgets.py MessagePanel._mount_nonprose_block (existing, line ~1323)
try:
    from hermes_cli.tui.tool_group import _maybe_start_group
    _maybe_start_group(self, block)   # block = new ToolPanel (not yet mounted)
except Exception:
    pass
# ... then: self.mount(block, before=self._response_block) or append
```

This call site is the **sole permitted trigger** for group creation. No other path may
initiate reparenting.

### 3.2 The one permitted reparenting window

> **Invariant:** reparenting only occurs at the exact moment `_maybe_start_group` runs,
> which is before `new_panel` is mounted. At that moment, `new_panel` is not yet in the
> DOM. `existing_panel` may be mounted but **must not be streaming** (see §3.4).

Sequence:

```
1.  new_panel created (not yet mounted)
2.  _maybe_start_group(message_panel, new_panel) fires
3a. No rule match → return; caller mounts new_panel normally (no reparenting, v2 path)
3b. Rule match AND existing_panel already in a ToolGroup:
       group._append_panel(new_panel)
       caller does NOT re-mount new_panel (group owns mount)
3c. Rule match AND no group yet:
       group = ToolGroup(group_id=..., summary_rule=R)
       await message_panel.mount(group, before=existing_panel)   # step A
       await existing_panel.remove()                              # step B
       await group._body.mount(existing_panel)                    # step C
       await group._body.mount(new_panel)                         # step D (new_panel first mount)
       group.recompute_aggregate()
```

Steps A→D must be awaited in sequence inside `_apply_group_widget`; they are NOT atomic in a single render frame. `Widget.mount()` and `Widget.remove()` return awaitables in Textual 8.x — calling them without `await` does not guarantee DOM mutations complete before the next step runs (see §3.3 for full rationale). `new_panel` is mounted exactly once (step D); it was never in `message_panel.children`.

> **Author fix (2026-04-19 iter-3 D):** Added `await` to all four DOM mutation calls in the 3c pseudocode. Changed stale "synchronous within a single Textual event-loop iteration" claim to the correct constraint. The iter-1 review note below remains for historical context.

> **Review (sonnet iter-1) — `mount()` / `remove()` are async in Textual 8.x:** Textual's
> `Widget.mount()` and `Widget.remove()` return awaitables; they schedule DOM mutations
> asynchronously. Calling them without `await` (as implied by "synchronous within a single
> event-loop iteration") does NOT guarantee the DOM is updated before the next line runs.
> The consequence: step B (`existing_panel.remove()`) may not have completed when step C
> (`group._body.mount(existing_panel)`) fires — potentially remounting a widget that is
> still mid-removal, producing a MountError or duplicate-parent state.
>
> **Required fix:** `_apply_group_widget` must be an `async def` function; callers must
> `await` it. `_mount_nonprose_block` must therefore also be async (or use
> `self.call_after_refresh(...)` to defer). Alternatively, if Textual 8.2.3 provides a
> synchronous `_detach` + `_attach` internal path, that must be verified in the spike
> (§7, step 3). Spec must clarify: are steps A→D truly synchronous (and if so cite the
> Textual API that guarantees it), or must the call site be `async`? This affects the
> spike pass criterion for step 3. NEEDS-AUTHOR — spike must test this explicitly.

### 3.3 _apply_group_widget signature

```python
async def _apply_group_widget(
    message_panel: Widget,
    existing_panel: ToolPanel,
    new_panel: ToolPanel,
    summary_rule: int,
) -> ToolGroup:
    """Mount ToolGroup, reparent existing_panel, add new_panel.

    MUST be async: Textual 8.x Widget.mount() and Widget.remove() are awaitables.
    Each DOM mutation step below must be awaited; they cannot be batched into a
    single synchronous frame. The caller (_maybe_start_group_widget) must be
    `async def` and must `await _apply_group_widget(...)`.

    Only called from _maybe_start_group. Returns the group.
    Pre-condition (checked by caller): existing_panel is not streaming.
    Internal assertion is defence-in-depth only — not a runtime path. Fallback
    (§8.3) catches only unexpected mount/DOM exceptions, not the streaming-skip.
    """
```

**Async propagation rule:** because `_apply_group_widget` is `async`, its caller `_maybe_start_group_widget` must also be `async def`. `MessagePanel._mount_nonprose_block` (the call site in `widgets.py`) must `await _maybe_start_group_widget(...)`. **`_mount_nonprose_block` is NOT yet `async def` in the live codebase** (`hermes_cli/tui/widgets.py:1309` is a plain `def _mount_nonprose_block(self, block: Widget) -> None`). P5 must change its signature to `async def` and `await _maybe_start_group_widget(...)` inside it. All call sites (~8 total across `widgets.py`, `response_flow.py`, and `app.py`) must become `await self._mount_nonprose_block(...)` or `await msg._mount_nonprose_block(...)`. **This is the highest-impact async change in P5** — update all call sites in a single atomic commit; a partial async-ification will produce "coroutine never awaited" warnings and silent grouping failures. If the ripple is unacceptable, the alternative is to keep `_mount_nonprose_block` synchronous and schedule the async group path via `self.call_after_refresh(_maybe_start_group_widget_wrapper)` — but this defers group creation by one frame (after `new_panel` is already mounted), which violates the §3.1 "called before `new_panel` is added to the DOM" contract. The `async def` path is therefore required.

> **Review (sonnet iter-2) — FIXED-INLINE:** Original text claimed `_mount_nonprose_block` was already `async def`. Verified false against live `hermes_cli/tui/widgets.py:1309`. Corrected above.

**Atomicity note:** Textual 8.x `mount()` / `remove()` schedule DOM mutations on the event loop. Two awaited calls in sequence are *not* atomic in the sense of a single render frame — Textual may repaint between them. This is acceptable: the worst visible artifact is a single frame where `existing_panel` has been removed but `ToolGroup` is not yet mounted. At 60fps this is 16ms; imperceptible in practice. The spike (§7) must confirm this is acceptable (step 3 "verify atomicity" is now re-framed as "verify single-frame gap is imperceptible"). If it is perceptible (low-fps terminal), batch via `_batch_update` if available in Textual 8.2.3 — verify in spike.

### 3.4 Streaming guard — hard rule

```
if getattr(existing_panel, '_block', None) is not None:
    stb = existing_panel._block
    if getattr(stb, '_streaming', False):
        raise RuntimeError("reparenting streaming panel blocked")
```

Consequence: if the grouping rule fires but `existing_panel` is still streaming, the group
is **not created for this pair**. `new_panel` mounts standalone. The rule may match again
on the next `new_panel` if `existing_panel` has completed by then (re-check on each
`_mount_nonprose_block` call). No retry loop; each call is independent.

**Review note (opus 2026-04-19):** §3.3 docstring says `_apply_group_widget` "Raises
RuntimeError if existing_panel is_streaming=True (§3.4 safety)". That contradicts the
flow in §3.2 step 3b/3c (no raise path) and the §8.3 fallback (which only catches runtime
mount errors, not the deliberate streaming-skip). Clarify: the streaming check MUST run
inside `_maybe_start_group` BEFORE calling `_apply_group_widget`; `_apply_group_widget`
itself is assert-only (defence-in-depth, never expected to fire). The skip path is a
silent return from `_maybe_start_group`, not an exception propagated through §8.3. This
keeps the fallback deterministic and silent per v4 §16.9. **Fix inline:** reword §3.3
docstring — see §3.3-clarif below.

### 3.5 What is NOT permitted

| Prohibited action | Why |
|---|---|
| Reparenting while `existing_panel._streaming = True` | scroll thrash, focus loss |
| Reparenting triggered by a `ToolComplete` event | mid-stream, not at mount moment |
| Reparenting triggered by a timer or reactive watcher | async, unpredictable |
| Moving a panel from one ToolGroup to another | never needed by rules 1–3b |
| Creating a ToolGroup with 1 member | §2.5 threshold |
| Any reparenting outside `_apply_group_widget` | single source of truth |

---

## §4 Aggregate summary

### 4.1 Fields

| Field | Computation | Type |
|---|---|---|
| `summary_text` | rule-specific string (§4.2) | `str` |
| `diff_add` | `sum(p._result_summary.diff_add for p in children if p._result_summary)` | `int` |
| `diff_del` | `sum(p._result_summary.diff_del for p in children if p._result_summary)` | `int` |
| `duration_ms` | `max(p._completed_at) - min(p._start_time)` × 1000, wall-clock | `int` |
| `child_count` | `len(GroupBody.children)` | `int` |
| `collapsed` | `ToolGroup.collapsed` reactive | `bool` |

`diff_add` / `diff_del` sourced from `ResultSummary.stat_badges` (v2 existing). If a child
has no result yet, its contribution is 0 (not omitted — group updates incrementally).

### 4.2 Summary text per rule

| Rule | Text template |
|---|---|
| 1 — diff attach | `edited {diff_target_path}` |
| 2 — search+open | `searched and opened {filename}` |
| 3 — shell pipeline | `shell pipeline · {first_cmd_truncated_40}` |
| 3b — search batch | `searched · {N} patterns` |

Path sources: `existing_panel._tool_args.get("path")` for FILE panels; diff target via
`_find_diff_target` walkback (v2 logic reused).

### 4.3 Update cadence

`recompute_aggregate()` is called:

1. Once at `_apply_group_widget` / `group._append_panel` — initial render (children may be
   incomplete).
2. Once per `ToolPanel.Completed` message bubbling to `ToolGroup` — re-aggregate when any
   child completes.

**Total calls per group lifecycle:** `M + C` where M = number of mounts (≥2) and C =
number of completions (≤M). Worst case = 2×M ≈ O(N) per group. **Not** O(N²) because each
call iterates children once → total work = O(N²) per group but in practice N is small
(rule 3b caps at ~10 panels in observed usage). **Bound:** if `child_count > 20` at any
`recompute_aggregate` call, log DEBUG and skip re-aggregation for that call (header shows
stale numbers; acceptable degradation). Add test T13b for this bound.

No timer-driven re-aggregation. No reactive watch on child fields. Aggregate is a snapshot,
not a live binding.

```python
def on_child_message(self, event: Message) -> None:
    # Catches the ToolPanel's internal completion event bubbled to ToolGroup.
    # Only reacts to a single named message type — no cross-panel coupling.
    if isinstance(event, ToolPanel.Completed):
        event.stop()
        self.recompute_aggregate()
```

`ToolPanel.Completed` is a new zero-payload message posted by `ToolPanel.set_result_summary`.
It replaces the current direct `_apply_complete_auto_level` call with a message post so
ToolGroup can observe it without coupling. When not inside a ToolGroup, the message bubbles
to MessagePanel and is silently ignored.

### 4.4 Duration display rules (inherits v4 §2.2)

- Group header duration: uses the same `duration_min_ms` = 50ms threshold.
- While any child is still streaming: group duration shows `N.Ns` ticking at 10Hz (same as
  individual panel streaming duration; ToolGroup subscribes to `on_child_message` for tick
  events when `tool_panel_v4 = true`).
- On all children complete: final `duration_ms` frozen.

**Review note (opus 2026-04-19) — CONTRADICTION with §4.3.** §4.3 says "No timer-driven
re-aggregation". §4.4 says "ticking at 10Hz". Reconcile: 10Hz tick is a **display-only**
refresh of the duration text inside `GroupHeader`; it does NOT recompute aggregate chips,
child_count, or summary_text. Implementation: `GroupHeader` owns a `_duration_timer` that
calls `self.refresh()` (not `ToolGroup.recompute_aggregate`). Duration value is derived at
render time from `time.monotonic() - self._earliest_start` when any child is streaming.
This respects §4.3 ban on timer-driven re-aggregation while honouring §4.4 tick. **Fix
inline:** note added here; pseudocode fix deferred to P5 impl.

---

## §5 Browse mode behaviour (v4 §5.5)

### 5.1 Browse anchor type

`ToolGroup` registers a `BrowseAnchor(kind=TOOL_BLOCK)` — the same kind as a standalone
`ToolPanel`. From the browse navigation perspective, a group occupies **one stop**, identical
to a single panel.

### 5.2 Navigation

| Key | Action |
|---|---|
| `]` / `[` (TOOL_BLOCK) | Jump group-by-group (group = one stop). Identical to standalone panel jump. |
| `Enter` on focused group | Descend into first child (`focus_first_child()`). Group header loses focus. |
| `Esc` while inside children | Re-focus the parent `ToolGroup`. Children lose focus. |
| `]` / `[` while inside children | Jump to next/prev child within the group. At boundary: exit to next/prev group (same as standalone panels). |

Rationale: groups do NOT add an extra browse depth level; `Enter` is a convenience for
accessing child details but children remain reachable directly as sequential `]`/`[` stops.

### 5.3 Group as anchor vs member as anchor — RESOLVED (user decision 2026-04-19)

**Resolution: Option B — context-conditional anchor registration.**

- `ToolGroup` always registers exactly **one** `BrowseAnchor`.
- Child `ToolPanel` members register a `BrowseAnchor` **only when their parent group is
  `collapsed = False`** (expanded). Collapsed groups contribute zero child anchors.
- Result: `]`/`[` hits "group, next-group, …" over collapsed groups (one stop each, matches
  v4 §5.5). Expanding a group via `Enter` rebuilds the anchor list and child anchors
  appear; `[`/`]` now lands on individual children. Collapsing rebuilds again, children
  disappear from the list.
- Matches the user's mental model of a tree view: collapsed group = atom; expanded group =
  parent + addressable children. No anchor-list thrash at steady state — rebuild only fires
  on expand/collapse edge (same cost as any other browse rebuild).

**Walker implementation requirement (T21):** `_rebuild_browse_anchors` in
`hermes_cli/tui/app.py:2146` currently picks up every `ToolHeader` in DOM order, including
grouped children. The walker must be guarded so a `ToolPanel` whose ancestor is a
`ToolGroup` with `collapsed=True` is **skipped**:

```python
def _is_hidden_group_child(widget) -> bool:
    for a in widget.ancestors:
        if isinstance(a, ToolGroup) and a.collapsed:
            return True
    return False
```

Called from the anchor builder before appending. Expand/collapse transitions in
`ToolGroup.watch_collapsed()` call `app._rebuild_browse_anchors()`. Cursor-preservation
rule: after rebuild, cursor stays on the group's own anchor (not on a disappeared child).
If the pre-collapse cursor was on a child, `_focus_anchor` retry path (app.py) snaps
upward to the group anchor — no "lost cursor" state.

**Initial-collapsed edge case — RESOLVED:**

`watch_collapsed` fires on transitions only, so a group born with `collapsed=True` never triggers a rebuild. Resolution: use the **synchronous guard-at-registration** path on `ToolPanel`, not `ToolGroup.on_mount` rebuild.

`ToolPanel.register_browse_anchor()` (called in `ToolPanel.on_mount`) must call `_is_hidden_group_child(self)` before registering:

```python
def register_browse_anchor(self) -> None:
    if _is_hidden_group_child(self):
        return   # group is collapsed; do not register until group is expanded
    # existing registration logic
    self.app._browse_anchors.append(BrowseAnchor(...))
```

This is synchronous, O(1) ancestry check (bounded by DOM depth), no app-level rebuild triggered on every group mount. The `watch_collapsed` rebuild path still handles *subsequent* collapse/expand transitions correctly.

**T21 extended:** test matrix must include:
- T21a (existing): user collapses group mid-session → children disappear from anchor list.
- T21b (new): group created with `collapsed=True` → children never appear in anchor list.
- T21c (new): group created collapsed, then user expands → children appear in anchor list after rebuild.

### 5.4 Collapsed group in browse

When `ToolGroup.collapsed = True`:
- `Enter` on focused group: **expands** group (sets `collapsed = False`), focuses first child.
- `]`/`[` skip the group's children (they are `display: none`) and land on the next browse stop.

### 5.4a Keyboard precedence — RESOLVED (user decision 2026-04-19)

| Key | Context | Action | Precedence rule |
|---|---|---|---|
| `]` `[` `{` `}` `Alt+↑` `Alt+↓` | browse mode | existing nav (walks anchor list per §5.3 Option B) | unchanged; no new binding |
| `Enter` | focused widget is `ToolGroup` (group header) | toggle `collapsed` | `ToolGroup` owns `Enter` *only when it is the focused widget*. All other focused widgets (StreamingCodeBlock, ToolHeader copy-on-enter) keep their existing handler. `on_key` branches on `isinstance(self.focused, ToolGroup)`. |
| `Enter` | focused widget is `ToolPanel` member inside expanded group | existing panel-toggle (v2 behavior) | no new handler — member Enter does **not** descend further. The tree is flat at member level. |
| `Esc` | focused widget is `ToolPanel` **and** `isinstance(widget.parent.parent, ToolGroup)` (member of group) | move focus to parent `ToolGroup` (does **not** exit browse) | first Esc pops to group; second Esc exits browse. Two-press contract. |
| `Esc` | focused widget is `ToolGroup` (collapsed or expanded at group level) | exit browse (existing `_browse_off`) | unchanged |
| `shift+A` `a` `A` `*` `-` `+` | OmissionBar focus + browse expand/collapse-all | existing handlers | no overlap with ToolGroup bindings — safe |

**Two-press escape documentation:** hint row (v4 §0.17-style) when the focused widget is a
group-member panel shows: `[esc] back to group  [esc esc] exit browse`. When focus is on
the group header itself, hint shows: `[enter] expand  [esc] exit browse`. Tested in T11
(`test_group_enter_toggles_collapse`) and new T11b (`test_double_escape_exits_browse`).

**Esc priority ordering — RESOLVED:**

Chosen approach: **app's browse `Esc` handler checks focused widget** before deciding to exit browse. No dynamic binding mutation on ToolPanel. Implementation in `HermesApp.on_key` browse-Esc block:

```python
# existing browse Esc block — augmented:
if key == "escape" and self.browse_mode:
    focused = self.focused
    # If a group-member panel has focus, first Esc pops to parent group
    if (focused is not None
            and isinstance(focused, ToolPanel)
            and isinstance(getattr(focused, "parent", None), GroupBody)):
        group = focused.parent.parent   # GroupBody.parent = ToolGroup
        if isinstance(group, ToolGroup):
            group.focus()               # pop to group; do NOT exit browse
            event.prevent_default()
            return
    # Normal path: exit browse
    self.browse_mode = False
    event.prevent_default()
    return
```

`GroupBody` is `focused.parent`; `ToolGroup` is `focused.parent.parent`. The check is O(1) — no walk. No `priority=True` binding mutation required on `ToolPanel`.

T11b (`test_double_escape_exits_browse`) must verify: first `Esc` = focus group, second `Esc` = exit browse. T11c (new) must verify that `Esc` while focus is on a `ToolGroup` itself exits browse directly (one press).

**Spike requirement (T06 addition):** "Focused group `Enter` toggles `collapsed`; focused
StreamingCodeBlock `Enter` still triggers copy; focused ToolPanel `Enter` still toggles
panel — no handler stealing." Binary pass/fail.

---

## §6 CSS / TCSS additions

### 6.1 Gutter budget (v4 §16.8)

**Review note (opus 2026-04-19) — aggregate-label overflow.** v4 §16.8 specifies a
"2-cell budget" for the group indent proper, but §6.1 below admits 9 cells of fixed
prefix before the child's header icon. That is within parent spec intent (2 cells extra
for the group visual, 7 cells were already the v2 ToolPanel prefix), but §4.2 Rule 1
summary text `"edited hermes_cli/tui/app.py"` + chips + duration + `"3 ops"` can easily
exceed a narrow terminal. At 80 cols: 9 (prefix) + ~40 (label) + ~20 (chips+dur+count) =
~69 cells — fits. At 60 cols (mobile tmux), it truncates. §2.6 resize guard collapses
groups under 80; §6.1 silent-truncates at the label level. Clarify:

  - Group `summary_text` truncates to `term_w - 9 (prefix) - 25 (aggregate tail reservation)`
    via v4 §2.1 `_render_path_label` truncation rules (reuse, don't reinvent).
  - Aggregate tail (`+N -N  N.Ns  N ops`) uses fixed 25-cell reservation. If tail
    overflows, drop `{N} ops` first (lowest information value), then duration.

**Not edited inline** — truncation rules belong to P5 impl detail. Add test T15b:
"summary_text with 120-char path truncates on 80-col terminal; no wrap".

```
Terminal ≥80 cols:
  GroupBody children prefix: "  │ │  ┊ " = 9 cells
    ├─ 2 cells: ToolGroup left indent (margin-left: 2)
    ├─ 2 cells: GroupBody continuation gutter "│ │" (rendered by GroupBody DEFAULT_CSS :before)
    ├─ 1 cell:  gap space
    └─ 4 cells: child ToolPanel's own "  ┊ " (existing v2 gutter, unchanged)

GroupHeader leading prefix: "  ┊ " (same 4-cell indent as standalone ToolPanel — no extra indent)
```

Total horizontal budget consumed by grouping: 5 additional cells (`│ │  ` inside GroupBody).

### 6.2 TCSS additions

```css
/* hermes.tcss additions — all new blocks */

ToolGroup {
    height: auto;
    layout: vertical;
    margin-bottom: 0;
}

GroupHeader {
    height: 1;
    color: $text;
}

GroupHeader:focus {
    background: $boost;
}

GroupHeader .group-header--toggle {
    color: $accent;
}

GroupHeader .group-header--summary {
    /* inherits terminal default — no persistent chrome color */
}

GroupHeader .group-header--chips {
    color: $success;          /* +N */
}

GroupHeader .group-header--chips-del {
    color: $error;            /* -N */
}

GroupHeader .group-header--duration {
    color: $text-muted;
}

GroupHeader .group-header--count {
    color: $text-muted;
}

GroupBody {
    height: auto;
    padding-left: 2;                  /* §6.1 indent budget */
    border-left: outer $panel-darken-2;  /* renders "│ │" visual as a left border */
    layout: vertical;
}

/* Collapsed: children hidden; GroupBody collapses to height 0 */
ToolGroup.--collapsed GroupBody {
    display: none;
}

/* Narrow terminal: auto-collapse */
ToolGroup.--narrow GroupBody {
    display: none;
}
```

`$panel-darken-2` is an existing TCSS variable (declared in hermes.tcss) — no new variable
declarations needed. `border-left: outer` in Textual renders as a single `│` glyph column,
matching the mockup's `│ │` visual (2-cell gutter at 2-cell padding = columns align).

**No new TCSS variables required.** This avoids the TCSS variable declaration gotcha
(reference: `reference_tcss_variable_gotcha.md`).

### 6.3 CSS classes added to ToolGroup

| Class | When applied |
|---|---|
| `--collapsed` | `collapsed` reactive = True |
| `--narrow` | `on_resize` width < 80, transient |
| `group-id-{hex}` | always (mirrors v2 CSS class for migration compatibility, §9) |

---

## §7 Spike plan (pre-P5 gate)

Per v4 §16.9: P5 does not start until the spike returns a green result within 2 working days.

### 7.1 Spike goal

Verify that Textual 8.2.3's `Widget.remove()` + `Widget.mount()` sequence is safe for a
`ToolPanel` that:
- Has been fully mounted (completed streaming, all children stable).
- Is removed from `MessagePanel` and remounted into `GroupBody`.
- During the operation: no focus, scroll position, or layout regression.

**Review note (opus 2026-04-19) — spike is pass/fail, not checklist.** The 12-step
table below is a checklist, not a falsifiable experiment. For the spike to be a real
gate, each step must include an **observable failure mode** and a measurable threshold
(e.g. step 5 "no scroll jump" → "scroll_y delta ≤ 1 line between pre- and post-reparent
snapshot"). Add a "Failure signal" column. Recommended additions:

| # | Failure signal                                                                          |
|---|-----------------------------------------------------------------------------------------|
| 3 | `MountError` raised, OR any Textual logger record at WARNING+ level in a 200ms window.  |
| 4 | Pixel-diff vs baseline > 5 cells off expected prefix — compare line 0 gutter.           |
| 5 | `app.screen.focus_chain` has no `ToolGroup`, OR `scroll_y` delta > 1 row.               |
| 6 | `app.focused` is not the first child's widget instance.                                 |
| 7 | `GroupBody.region.height` > 0.                                                          |
| 8 | `GroupBody.region.height` == 0, OR `len(GroupBody.children)` != initial count.          |
| 9 | `ToolGroup` does not carry `--narrow` CSS class.                                        |
| 10| `--narrow` persists, OR `collapsed` != user's prior state.                              |
| 11| `OutputPanel.scroll_y` before != after (±1 row tolerance).                              |
| 12| `len(message_panel.query(ToolGroup))` > 1.                                              |

Flagged; spike author should merge this column into §7.2 before running.

### 7.2 Spike experiment

**File:** `tests/tui/spike_toolgroup_reparent.py` (temporary; deleted after P5 gate).

**Steps:**

| # | Action | Pass criterion |
|---|---|---|
| 1 | Mount `MessagePanel` in a `Pilot` app. | App starts, no error. |
| 2 | Mount two completed `ToolPanel` instances (non-streaming). | Both render; screenshot baseline captured. |
| 3 | Create `ToolGroup`; call `existing_panel.remove()` then `group_body.mount(existing_panel)` then `group_body.mount(new_panel)`. | No `MountError`; no Textual warning in logs. |
| 4 | Screenshot after reparent. | Layout visually correct; gutter aligns with §6.1. |
| 5 | Focus `ToolGroup` via browse `]`. | `ToolGroup.has_focus` = True; no scroll jump. |
| 6 | Press `Enter`: focus first child. | First child `has_focus` = True; parent focus lost. |
| 7 | `GroupHeader` click: collapse. | `GroupBody.display = False`; height contracts. |
| 8 | `GroupHeader` click again: expand. | `GroupBody.display = True`; height restores; no duplicate children. |
| 9 | Resize to <80 cols. | Auto-collapses (`--narrow` class applied). |
| 10 | Resize back to ≥80 cols. | Restores previous state. |
| 11 | Scroll parent `MessagePanel` to end: `ToolGroup` visible. | No scroll jump during reparent. |
| 12 | Mount a third `ToolPanel` that matches the same group. | `_append_panel` adds to existing `ToolGroup`; no second group created. |

**Pass:** all 12 checks green in <2 working days.
**Fail:** any item that cannot be fixed in ≤2 working days triggers §8.2 fallback. No
partial "mostly green" state — spike is binary.

### 7.3 Spike owner

One Sonnet session, no user involvement until result is reported. If fail, report to user
before any P5 work begins.

---

## §8 Fallback paths

### 8.1 Streaming guard fallback (§3.4)

If `existing_panel._streaming = True` when grouping rule fires:
- Skip group creation for this pair.
- `new_panel` mounts standalone.
- No retry, no pending queue.
- Log at DEBUG: `"toolgroup: skip reparent, existing panel still streaming"`.

This is deterministic and does not thrash. The visual result: `new_panel` mounts adjacent
to `existing_panel` without a group header — acceptable; the v2 CSS-class grouping still
fires (§9.3), so they share the `group-id-` CSS class.

### 8.2 Spike-fail fallback (permanent v2 path)

If the §7 spike fails within the 2-day window:

- `_apply_group_widget` is **never written or landed**.
- `_maybe_start_group` retains its current v2 CSS-class-only logic.
- `display.tool_group_widget` remains unexposed in config (not even documented externally).
- §0.14 / §0.15 mockups are marked "non-binding / future" in the v4 spec.
- v4 ships without ToolGroup widget. All other phases are unaffected.
- This decision is irreversible within v4's scope; a v5 feature if revisited.

No "fallback widget that uses pure CSS": any alternative that materially changes the DOM
from v2 must pass its own spike. The spike is not optional.

**Review note (opus 2026-04-19) — determinism of fallback.** v4 §16.9 requires the
fallback be "deterministic and silent". §8.3 catches `Exception` broadly and calls
`_apply_group_css`. The concern: between the partial mount attempt and the fallback, the
user may see a brief frame with `ToolGroup` half-mounted (e.g. `group.mount(first_panel)`
succeeded but `group.mount(new_panel)` raised). The DOM is now in a corrupted state: a
`ToolGroup` contains only `existing_panel`, violating §2.5 (no 1-member groups).

**Required fix (inline below, applied to §8.3):** fallback must also **tear down** any
partially-mounted `ToolGroup` before calling `_apply_group_css`. Add
`group.remove()` + `message_panel.mount(existing_panel, before=...)` restoration to the
exception handler. Otherwise the next `_maybe_start_group` call walks into a corrupt DOM.

### 8.3 Mount error fallback (runtime)

If `_apply_group_widget` raises any exception at runtime (post-spike, in production):

```python
try:
    group = _apply_group_widget(message_panel, existing_panel, new_panel, rule)
except Exception as exc:
    logger.warning("toolgroup: reparent failed: %s", exc)
    # Step 1: tear down any partial ToolGroup to prevent corrupt DOM
    #         (violates §2.5 if a 1-member group survives).
    for stale_group in message_panel.query(ToolGroup):
        if existing_panel in stale_group.walk_children():
            # Restore existing_panel to message_panel in its prior position
            stale_group.remove()
            # existing_panel was already removed from message_panel in §3.2 step B;
            # remount it before any remaining panel that was after it.
            message_panel.mount(existing_panel, before=message_panel._response_block)
            break
    # Step 1b (detached panel): if existing_panel was removed (§3.2 step B) but
    # NOT yet mounted into any group (exception at step C or D), it is detached —
    # not in walk_children() of any group. Detect by checking parent.
    if existing_panel.parent is None:
        message_panel.mount(existing_panel, before=message_panel._response_block)
    # Step 2: apply v2 CSS class grouping (deterministic, silent).
    _apply_group_css(existing_panel, new_panel)
    # Caller will mount new_panel normally.
    return
```

> **Review (sonnet iter-1) — detached-panel gap:** The original §8.3 only searched
> `walk_children()` for `existing_panel`. If the exception occurred at step C (group body
> mount of `existing_panel`) — i.e., after step B (`remove()`) succeeded but before step C
> completed — `existing_panel.parent` is `None` (detached) and `walk_children()` returns
> nothing, so the teardown loop exits without restoring it. The `message_panel` has a
> permanent gap. Added "Step 1b" above to catch the detached case. FIXED-INLINE.

`_apply_group_css` is the extracted v2 `_apply_group` logic (CSS class mutation only).
The caller (`_mount_nonprose_block`) always mounts `new_panel` after `_maybe_start_group`
returns; the fallback relies on this contract.

---

## §9 Migration from v2 CSS-class virtual grouping

### 9.1 Current state (v2)

`_apply_group` in `tool_group.py`:
- Mints `group_id = uuid.uuid4().hex[:8]`.
- Tags `existing_panel.add_class(f"group-id-{group_id}")`.
- Tags `new_panel.add_class(f"group-id-{group_id}")`.
- No DOM changes, no visual grouping.

Tests that assert on `group-id-*` CSS class presence: preserved in v4.

### 9.2 v4 widget path (when `tool_group_widget = true`)

`_maybe_start_group` branches:

```python
if _group_widget_enabled():
    return _maybe_start_group_widget(message_panel, new_panel)
else:
    return _maybe_start_group_css(message_panel, new_panel)   # v2 path, renamed
```

`_maybe_start_group_widget` runs the same rules 1–3b (Rule 4 dropped per v4 §5.3), then
calls `_apply_group_widget` or `_apply_group_css` (§8.3).

### 9.3 Coexistence during transition

When `tool_group_widget = false` (default):
- v2 CSS classes applied as today.
- No `ToolGroup` widget created.
- `test_v2_parity` suite: unaffected.

When `tool_group_widget = true`:
- `ToolGroup` widget mounted for rule-matching pairs.
- v2 CSS classes **still applied** to `ToolPanel` members (for test compatibility and
  for CSS-rule-based styling that uses `group-id-*`).
- A `ToolPanel` inside a `ToolGroup` carries both `group-id-{hex}` and `tool-panel--grouped`
  classes, exactly as it would under v2.

**Review note (opus 2026-04-19) — mid-session flag toggle.** If `tool_group_widget` is
flipped (via config reload) mid-session, existing CSS-virtual groups in the scrollback
remain as CSS-only while new turns use widget groups. User sees inconsistent visuals in
the same session. **Mitigation:** `_group_widget_enabled()` is read once per
`_mount_nonprose_block` call (already implied by §9.5) — NOT cached globally. Scrollback
inconsistency is acceptable-but-documented: add to v4 §10 config table note:
"changing at runtime affects only new tool calls; existing groups keep their rendering".
No inline spec edit needed here; flagged for v4 §10 documentation update.

### 9.4 Rule 4 (same-path chain) removal

Rule 4 is **dropped** per v4 §5.3. The v2 `_share_dir_prefix` check is removed from
`_maybe_start_group` when the widget path is active. It is retained in the CSS-fallback
path (`_maybe_start_group_css`) unchanged — this preserves exact v2 CSS behaviour when
`tool_group_widget = false`.

### 9.5 `_group_widget_enabled` check

```python
def _group_widget_enabled() -> bool:
    try:
        from hermes_cli.config import read_raw_config
        return bool(read_raw_config().get("display", {}).get("tool_group_widget", False))
    except Exception:
        return False
```

Default `False` — v4 §5.6 / v4 §10 config table.

---

## §10 Testing outline (~25 tests)

**File:** `tests/tui/test_tool_group_widget.py`

### Group creation

| # | Test | Assertion |
|---|---|---|
| T01 | Rule 1 match: two panels (patch + diff) → ToolGroup created | DOM contains `ToolGroup`; `GroupBody` has 2 children |
| T02 | Rule 2 match: SEARCH + FILE → ToolGroup | Same |
| T03 | Rule 3 match: two SHELL panels within 250ms → ToolGroup | Same |
| T04 | Rule 3b match: two SEARCH panels → ToolGroup | Same |
| T05 | No rule match: FILE + SEARCH (wrong order) → no ToolGroup | DOM has standalone panels; no ToolGroup |
| T06 | Rule 4 (same-path) → **no** ToolGroup (rule dropped) | No ToolGroup; CSS class still applied by v2 path |
| T07 | Third panel matches existing group → `_append_panel`, not new group | Single ToolGroup with 3 children |

### Snapshot parity

| # | Test | Assertion |
|---|---|---|
| T08 | `tool_group_widget=false`: screenshot 2 grouped panels | Byte-identical to v2 baseline |
| T09 | Single ToolPanel (no rule match): screenshot | No ToolGroup in DOM; identical to v2 baseline |
| T10 | `tool_group_widget=true`, first panel alone: screenshot | No ToolGroup yet (threshold ≥2); identical to standalone panel |

### Streaming guard

| # | Test | Assertion |
|---|---|---|
| T11 | existing_panel streaming when rule fires → no reparenting | No ToolGroup; v2 CSS class applied; warning logged |
| T12 | existing_panel completes; next mount triggers rule again → ToolGroup created | ToolGroup present |

### Aggregate summary

| # | Test | Assertion |
|---|---|---|
| T13 | Two children complete: `recompute_aggregate` called twice | `GroupHeader` diff chips = sum |
| T14 | Rule 1 aggregate summary text = `"edited {path}"` | Header Static content |
| T15 | Rule 3b with 4 SEARCH panels: summary = `"searched · 4 patterns"` | |
| T16 | Duration = max_end − min_start, not sum | Verify with staggered start/end times |

### Collapse / expand

| # | Test | Assertion |
|---|---|---|
| T17 | GroupHeader click → `collapsed = True`, `GroupBody.display = False` | |
| T18 | Second click → `collapsed = False`, `GroupBody.display = True` | |
| T19 | Resize <80 cols → `--narrow` class added, GroupBody hidden | |
| T20 | Resize ≥80 cols after narrow → `--narrow` removed, prior state restored | |

### Browse mode

| # | Test | Assertion |
|---|---|---|
| T21a | `]` browse: group counts as 1 stop (expanded group) | Focus lands on ToolGroup, not first child |
| T21b | Group born with `collapsed=True` → `register_browse_anchor` skips all children | `_browse_anchors` contains ToolGroup anchor; zero child anchors present |
| T21c | Group born collapsed, user expands → `watch_collapsed` fires rebuild | Children appear in anchor list; ToolGroup anchor survives; cursor preserved |
| T22 | `Enter` on focused group (collapsed) → expands + focuses first child | |
| T23 | `Enter` on focused group (expanded) → focuses first child | |
| T24 | `Esc` while child focused → re-focuses parent ToolGroup | |
| T11b | Two `Esc` presses while child-member focused: first pops to group, second exits browse | Confirms two-press contract and priority ordering (§5.4a review note) |

### Fallback path

| # | Test | Assertion |
|---|---|---|
| T25 | `_apply_group_widget` raises RuntimeError → `_apply_group_css` called; new_panel mounts standalone | No uncaught exception; v2 CSS class present |
| T25b | Exception at step C (after step B remove, before step C mount) → `existing_panel.parent` is None → restored to message_panel | No orphaned panel; v2 CSS class applied (§8.3 Step 1b) |

### SPEC-C atomic undo

| # | Test | Assertion |
|---|---|---|
| T26 | SPEC-C undo targeting a member of a 3-panel ToolGroup → UndoConfirmOverlay shows "Undo 3 grouped tool calls?" → confirm → all 3 panels removed, ToolGroup unmounted | No 1-member ToolGroup survives; §2.5a invariant holds |

---

## Open questions

1. **`ToolPanel.Completed` message** — is it cleanest to add a `Completed` inner class to
   `ToolPanel` or to re-use an existing mechanism? `set_result_summary` already exists; a
   `self.post_message(ToolPanel.Completed())` call there is minimal. Confirm with P5 reviewer.

2. **GroupBody border-left vs manual gutter rendering** — Textual's `border-left: outer` renders
   exactly 1 cell. The mockup shows `│ │` (2 cells). Does `padding-left: 2` + `border-left: outer`
   correctly produce the 2+1 visual in Textual 8.2.3? Needs visual verification in spike (T04).

3. **Browse anchor registration order** — when a ToolGroup wraps existing panels, the `BrowseAnchor`
   for each child was registered at their original mount time, before the group existed. Do
   browse-anchor lists need to be rebuilt after reparenting? Check in spike with T21/T22.

4. **`ToolPanel.Completed` vs orchestrator `ToolComplete` event** — for groups that span
   multiple orchestrator calls, the aggregate re-trigger should fire on _TUI-side_ completion
   (after `set_result_summary`), not on the orchestrator event, to avoid cross-boundary coupling.
   Confirm this is the correct boundary in P5.

5. **Rule 1 path extraction** — `_find_diff_target` walkback currently reads
   `panel._tool_name`. Summary text for Rule 1 needs the actual file path from args
   (`panel._tool_args.get("path")`). If args are not yet finalized at grouping moment,
   summary text defaults to the tool name until `ToolPanel.Completed` fires (see §4.3 update
   cadence). Acceptable?

6. **Spike file lifetime** — `tests/tui/spike_toolgroup_reparent.py` should be deleted after
   the gate decision. Add a note in the P5 PR description to remove it.

---

## Review Log (opus, 2026-04-19)

### Issues found

1. **Dual-anchor contradicts v4 §5.5** — §5.3 registers both group and each child as
   `BrowseAnchor(TOOL_BLOCK)`; v4 §5.5 says one stop per group. N+1 stops per group will
   feel like clutter thrash and duplicates group navigation.
2. **Focus loss on collapse** — §2.6 resize-auto-collapse and §5.4 user-collapse hide
   children via `display:none` without re-parenting focus if a child is focused.
3. **§4.3 vs §4.4 contradiction** — §4.3 bans timer-driven re-aggregation; §4.4 says
   duration ticks at 10Hz. Needed reconciliation: display-only refresh vs aggregate
   recompute.
4. **Aggregate cadence wording** — "exactly twice per child lifecycle" misstates total
   call count. Actual: M+C (O(N) per group, O(N²) work). Added bound + T13b test.
5. **Streaming guard location ambiguity** — §3.3 docstring says `_apply_group_widget`
   raises on streaming; §3.2 flow shows no raise path; §8.3 only catches mount errors.
   Clarified: check lives in `_maybe_start_group`, not in `_apply_group_widget`.
6. **Group-of-2 loses one member (undo/retry)** — §2.5 threshold-≥2 rule has no inverse
   for SPEC-C undo. Would create 1-member group (UX wart) or require second reparenting
   path (violates §3.5).
7. **Mid-session flag toggle inconsistency** — scrollback mixes CSS-only and widget
   groups if `tool_group_widget` flipped mid-session. Documented acceptable trade-off.
8. **Aggregate-label overflow on narrow terminals** — §6.1 9-cell prefix + summary +
   chips can overflow sub-80-col terminals; no truncation rule specified.
9. **Fallback non-determinism** — §8.3 doesn't tear down partially-mounted `ToolGroup`
   on exception; next call would see corrupt DOM.
10. **Spike is checklist, not experiment** — §7.2 table lacks measurable failure signals.
11. **Keyboard collision: `Enter` / `Esc` semantics** — `Enter` currently drives browse
    focus-target; D re-purposes it to "descend into group". `Esc` currently exits browse;
    D re-purposes to "pop to parent group". Need precedence + documentation.
12. **`_rebuild_browse_anchors` walker** — existing walker (app.py:2146) matches
    `ToolHeader`; will pick up every grouped child automatically. Needs a guard in any
    implementation of issue-1 resolution.
13. **Reduced-motion / a11y** — no animations proposed in D (good), but also no explicit
    statement. Added implicit confirmation in review log.

### Fixes applied inline

- §2.5: added Review note on undo/retry dematerialization (escalated, requires decision).
- §2.6: added Review note on focus safety on auto-collapse (T17b test proposed).
- §3.3: reworded docstring to remove spurious RuntimeError path; moved streaming check
  to `_maybe_start_group`.
- §3.4: added Review note clarifying streaming guard location.
- §4.3: replaced "exactly twice" with M+C formula; added N>20 bound and T13b test.
- §4.4: added Review note reconciling with §4.3 (display-only refresh, not re-aggregate).
- §5.3: added Review note flagging contradiction with v4 §5.5 + three resolution options.
- §5.4: added keyboard-conflict audit (`Enter`, `Esc`, OmissionBar keys).
- §6.1: added truncation rule review note + T15b test proposal.
- §7.2: added "Failure signal" column with measurable thresholds.
- §8.3: rewrote fallback to tear down partial ToolGroup before CSS fallback.
- §9.3: added mid-session flag toggle note (documented, not blocking).

### Escalated — RESOLVED (user 2026-04-19)

- **Issue 1 (dual-anchor vs §5.5):** resolved to **Option B** — children register anchors
  only when parent group is expanded. See §5.3 (rewritten) + walker guard T21.
- **Issue 6 (undo/retry on group-of-2):** resolved as **atomic group-level undo** — any
  member undo dissolves the whole group; 1-member groups never exist in DOM. See §2.5a
  (new) + SPEC-C integration note + T22.
- **Issue 11 (`Enter`/`Esc` precedence):** resolved as **`ToolGroup` owns `Enter` only when
  focused widget `isinstance(ToolGroup)`**; two-press Esc documented in hint row. See §5.4a
  (new table) + T06 spike addition + T11b test.

### Non-issues (explicit)

- No animations proposed → reduced-motion fallback not required. Confirmed.
- v2 coexistence when flag is off: §9.3 is correct (CSS classes still applied).
- Snapshot parity at threshold ≥2: §2.5 rationale is sound; T10 covers the
  first-panel-alone case.
- §3.5 "What is NOT permitted" table is exhaustive and aligned with v3 post-mortem.

---

## Sonnet Review — Iter 1

### Issues found

1. **T22 collision — atomic-undo test number stolen by browse-Enter test.**
   §2.5a read "T22 test covers this" (atomic SPEC-C undo). §10 had T22 = "Enter on
   focused group (collapsed) → expands + focuses first child". Two different tests
   assigned the same number. Disposition: **FIXED-INLINE** — §2.5a renumbered to T26;
   T26 row added to §10 SPEC-C section.

2. **§5.3 initial-collapsed edge case: `watch_collapsed` never fires for groups born
   collapsed.** If a `ToolGroup` is created with `collapsed=True` (session restore,
   narrow terminal initial render), no reactive transition fires. Children that mount
   afterward call their own `register_browse_anchor()` and appear in the anchor list,
   breaking Option B's "collapsed = zero child anchors" contract.
   Disposition: **NEEDS-AUTHOR** — review note added to §5.3. Two fix options documented
   (ToolGroup.on_mount rebuild OR guard-at-registration in child). T21 extended to cover
   initial-collapsed case.

3. **§5.4a: Esc `priority` ordering — first-press Esc may exit browse instead of
   popping to group.** The app-level browse `Esc` handler has no `priority` specified
   (Textual default = 0). A widget-level `Binding` at default priority is typically
   lower-precedence than app-level. The two-press contract (first Esc pops to group,
   second exits browse) will silently break if the app handler fires first.
   Disposition: **NEEDS-AUTHOR** — review note added to §5.4a. Proposed fix: app's
   browse `Esc` handler checks `isinstance(focused.parent.parent, ToolGroup)` before
   deciding to exit; no dynamic binding mutation needed.

4. **§3.2 `mount()` / `remove()` are async in Textual 8.x — steps A→D cannot be
   "synchronous within a single event-loop iteration" without await.** Textual's
   `Widget.mount()` and `Widget.remove()` return awaitables; calling them without
   `await` schedules mutations but does not guarantee completion before the next
   statement. Step B's `remove()` may still be in-flight when step C's `mount()` runs.
   This is the single highest-severity issue in the spec — the entire §3 reparenting
   model depends on steps A→D being atomic.
   Disposition: **NEEDS-AUTHOR** — review note added to §3.2. `_apply_group_widget`
   must be `async def`; callers must `await` it; spike step 3 must verify atomicity.

5. **§8.3 detached-panel gap: `existing_panel` not found via `walk_children()` when
   exception occurs between step B (remove) and step C (mount-into-group).** After
   `remove()` completes, `existing_panel.parent` is `None`. It is not in any group's
   `walk_children()`. The original teardown loop exits silently; `message_panel` has a
   permanent gap. Next `_maybe_start_group` call sees a corrupt sibling list.
   Disposition: **FIXED-INLINE** — "Step 1b" added to §8.3 fallback handler: check
   `existing_panel.parent is None` after the loop and remount if detached. T25b added
   to §10 fallback section to cover this case.

### Summary

| # | Disposition | Location |
|---|---|---|
| 1 | FIXED-INLINE | §2.5a + §10 (T26 added, T22 collision removed) |
| 2 | NEEDS-AUTHOR | §5.3 (initial-collapsed edge case + T21 extension) |
| 3 | NEEDS-AUTHOR | §5.4a (Esc priority ordering) |
| 4 | NEEDS-AUTHOR | §3.2 (async mount/remove — spike must verify) |
| 5 | FIXED-INLINE | §8.3 (Step 1b) + §10 (T25b added) |

---

## Sonnet Review — Iter 2

### Verification results

1. **Guard-at-registration (§5.3)** — `_is_hidden_group_child` is defined in §5.3 and called in `ToolPanel.register_browse_anchor`. `register_browse_anchor` does not exist in the live codebase; it is a new method to be created in P5 (called from `ToolPanel.on_mount`). This is correct — P5 hasn't started. No issue.

2. **T21 extension** — §5.3 declares T21b and T21c as required separate tests ("test matrix must include"). The §10 table folds both cases into T21's description parenthetical rather than adding separate rows. This is a **gap**: T21b and T21c are specified in §5.3 but absent as distinct rows in the §10 test table. A P5 implementor reading only §10 would write a single T21 and miss the two edge cases. **Issue — see fix below.**

3. **Esc priority (§5.4a)** — `focused.parent` is `GroupBody` per the §2.2 widget tree (`ToolGroup → GroupBody → ToolPanel`), so `isinstance(focused.parent, GroupBody)` is correct and O(1). No issue.

4. **`async def _mount_nonprose_block` — claim is FALSE.** §3.3 states: "`_mount_nonprose_block` is already `async def` in the live codebase (mounts panels via `await self.mount(...)`), so no signature change is needed there." The live codebase at `hermes_cli/tui/widgets.py:1309` shows `def _mount_nonprose_block(self, block: Widget) -> None:` — it is **synchronous**. The existing call to `self.mount(...)` inside it is not awaited (Textual `mount()` works unawaited but without ordering guarantees). The spec's async propagation chain therefore contains a false assumption. P5 must also make `_mount_nonprose_block` `async def` and `await _maybe_start_group_widget(...)` — a non-trivial change with call-site ripple (widgets.py:1264, 1271, 1385, 1430; response_flow.py:737, 796; app.py:1962, 1983). **Issue — see fix below.**

5. **Atomicity note** — §3.3 explicitly says single-frame gap is acceptable and spike step 3 must verify. Present and correct. No issue.

6. **T26** — present in §10 under "SPEC-C atomic undo". No issue.

7. **Mid-stream reparenting between awaits** — §3.4 streaming guard prevents `_apply_group_widget` from being called on a streaming panel. After `await existing_panel.remove()`, the widget is detached; Textual drops messages from detached widgets, so a `ToolComplete` firing between the two awaits is harmless. The streaming guard + detached-widget message-drop together eliminate the race. The spec does not call this out explicitly, but the protection is structurally sound. No issue.

### Issues found

**Issue 1 — T21b / T21c absent from §10 test table**

§5.3 requires three separate tests: T21a (collapse mid-session), T21b (born-collapsed → never appear), T21c (born-collapsed → expand → appear). §10 only has T21 with a parenthetical. T21b and T21c must be separate rows so a P5 implementor cannot skip them.

*Fix applied inline below.*

**Issue 2 — `_mount_nonprose_block` is NOT already `async def`**

The spec's async propagation note in §3.3 claims no signature change is needed for `_mount_nonprose_block`. This is wrong. The live signature is `def _mount_nonprose_block(self, block: Widget) -> None`. P5 must:
- Change it to `async def _mount_nonprose_block(self, block: Widget) -> None`.
- `await _maybe_start_group_widget(...)` inside it.
- Update **all call sites** to `await self._mount_nonprose_block(...)` (widgets.py lines ~1264, 1271, 1385, 1430; response_flow.py lines ~737, 796; app.py lines ~1962, 1983).

Making a widely-called internal method async is a P5 risk that the spec currently hides. If the ripple is unacceptable, an alternative is to keep `_mount_nonprose_block` sync and have it schedule the group-widget path via `self.call_after_refresh(...)` — but then the group creation is deferred by one frame and `new_panel` would already be mounted. The spec must choose and document one path.

*Fix applied inline to §3.3 propagation note.*

### Fixes applied inline

**§10 — T21 split into T21a / T21b / T21c:**

Replace the single T21 row:
> `T21 | \`]\` browse: group counts as 1 stop | Focus lands on ToolGroup, not first child; also covers group *created* collapsed (initial-stated edge case per §5.3 review note)`

With three rows:
> `T21a | \`]\` browse: group counts as 1 stop | Focus lands on ToolGroup, not first child`
> `T21b | Group born with \`collapsed=True\` → \`register_browse_anchor\` skips all children | \`_browse_anchors\` contains ToolGroup anchor, zero child anchors`
> `T21c | Group born collapsed, user expands → \`watch_collapsed\` fires rebuild | Children appear in anchor list; ToolGroup anchor survives`

**§3.3 propagation note — corrected:**

The sentence "is already `async def` in the live codebase (mounts panels via `await self.mount(...)`), so no signature change is needed there" is replaced with:

> **`_mount_nonprose_block` is NOT yet `async def` in the live codebase** (`hermes_cli/tui/widgets.py:1309` is a plain `def`). P5 must change its signature to `async def` and `await _maybe_start_group_widget(...)` inside it. All call sites (~8 total across `widgets.py`, `response_flow.py`, and `app.py`) must become `await self._mount_nonprose_block(...)` or `await msg._mount_nonprose_block(...)`. **This is the highest-impact async change in P5** — update all call sites in a single atomic commit; a partial async-ification will produce "coroutine never awaited" warnings and silent grouping failures. If the ripple is unacceptable, the alternative is to keep `_mount_nonprose_block` synchronous and schedule the async group path via `self.call_after_refresh(_maybe_start_group_widget_wrapper)` — but this defers group creation by one frame (after `new_panel` is already mounted), which violates the §3.1 "called before `new_panel` is added to the DOM" contract. The `async def` path is therefore required, not optional.

### Summary

| # | Severity | Disposition |
|---|---|---|
| 1 | Medium — test coverage gap | FIXED-INLINE — §10 T21 split into T21a/T21b/T21c |
| 2 | High — false spec claim about live codebase async signature | FIXED-INLINE — §3.3 propagation note corrected |

All iter-1 NEEDS-AUTHOR items have been correctly resolved. **2 new issues found and fixed inline.**

GATE STATUS: **NOT PASSED** — 2 issues found; both fixed inline by this review. Re-confirm with author that §3.3 async-propagation note and §10 test rows match intent before marking gate passed. If author confirms, next iteration may declare GATE PASSED — iter 3.
