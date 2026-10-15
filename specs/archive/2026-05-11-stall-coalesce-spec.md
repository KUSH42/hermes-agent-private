# Tool Block — Stalled-Sibling Coalesce Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** H2 (repeated stalled siblings not coalesced), M3 (duplicated timer in body), M4 (unlabeled `▶▶▶` agent-running triangles)
**Test file:** `tests/tui/test_tool_stall_coalesce.py`
**Estimated tests:** 13

---

## Summary

When the model fires a sequence of tool calls that all stall at the same step
(e.g. four `browser_*` calls all stuck at `connecting · 0B`), the panel
currently renders one full 3-row block per call. Screenshot 2 shows ~16 rows
of duplicate visual noise carrying one bit of information ("network is
down"). This spec adds **sibling coalescing**: when two or more consecutive
`StreamingToolBlock` instances under the same `ToolGroup` are simultaneously
at `StallLevel.SOFT` or higher *and* have received zero bytes, they collapse
into a single coalesced row: `4× stalled (browser_navigate, browser_scroll, …)`.

Also kills the duplicated timer in the body row (header already shows it),
and labels the `▶▶▶` agent-running animation in the footer TitledRule.

**Dependencies:**
- CO-1 depends on `StallLevel` enum from STALL-ESC-1 (adds `_stall_level`
  attribute to `StreamingToolBlock`) **and** STALL-ESC-2 (skeleton hide at
  DEAD). Land CO-1 only after both STALL-ESC-1 and STALL-ESC-2 are merged
  and stable.
- CO-2 and CO-3 have no upstream dependencies.

**Concept doc scope:** §perception-budgets already authorises spatial-channel
coalesce. This is implementation of an existing budget, not a new clause.

---

## STALL-CO-1 — Coalesce consecutive stalled zero-byte siblings

### Problem

`ToolGroup` (`hermes_cli/tui/tool_group.py`) mounts each `StreamingToolBlock`
as its own child via Textual's built-in widget tree. There is no mechanism to
visually merge consecutive children that share the same failure mode.

Note: `_stall_level` (`StallLevel` enum) and the coalescable threshold
(`StallLevel.SOFT`) are introduced by STALL-ESC-1. Both must be present
before this section can be implemented.

### Fix

Add `CoalescedStallChip` widget — a single-row child of `ToolGroup` that
replaces a run of stalled-zero-byte siblings:

```
⚠ 4× stalled  browser_navigate, browser_scroll, browser_snapshot, browser_scroll
```

`ToolGroup` gains `_sweep_coalesce_run()`. Call sites:

- **Post-completion:** called synchronously at the end of the `try` block in
  `_sweep_abandoned_children` (`tool_group.py:623`), before the method
  returns, so coalescing runs once the group reaches a terminal state.
- **In-progress stall:** when a child's `_stall_level` transitions to `SOFT`
  or higher (inside `StreamingToolBlock._maybe_update_stall_level()` added by
  STALL-ESC-1), post a message upward:

  ```python
  # StreamingToolBlock:
  class StallLevelChanged(Message): pass
  # inside _maybe_update_stall_level, when level >= SOFT:
  self.post_message(self.StallLevelChanged())

  # ToolGroup:
  def on_streaming_tool_block_stall_level_changed(self, _: StreamingToolBlock.StallLevelChanged) -> None:
      self._sweep_coalesce_run()
  ```

  This uses Textual's standard message bubbling; no new infrastructure is
  required.

There is no recurring widget tick in `ToolGroup`; do not use one.

Algorithm:

1. Scan `self._body.children` in mount order, skipping any
   `CoalescedStallChip` instances already present. (`self.children` on
   `ToolGroup` returns `[GroupHeader, GroupBody]`; the actual
   `StreamingToolBlock` children live under `self._body`.)
2. A child `StreamingToolBlock` is **coalescable** when:
   - `block._stall_level >= StallLevel.SOFT`  *(includes LIKELY and DEAD)*
   - `block._bytes_received == 0`
   - `block._completed is False`
3. Find runs of ≥ 2 consecutive coalescable children.
4. Replace each run with one `CoalescedStallChip` that holds back-references
   to the original blocks (for "expand" affordance).
5. If a coalesced child later receives a byte or completes, the chip splits
   back into its constituent blocks (rare path; first-class but acceptable).
   Deferral of the "re-expand" mechanism is acceptable for MVP — see
   §Affordance below for minimum bar.

### Behavior table

| Children                                        | Result                              |
|-------------------------------------------------|-------------------------------------|
| `[done, soft+0B, soft+0B, done]`                | `[done, chip(2×), done]`            |
| `[soft+0B, soft+50B, soft+0B]`                  | no coalesce (run broken by 50 B)    |
| `[soft+0B, StallLevel.NONE, soft+0B]`           | no coalesce (NONE = still warming)  |
| `[soft+0B × 5]`                                 | `[chip(5×)]`                        |
| `[dead+0B, dead+0B]`                            | `[chip(2×) — error styling]`        |
| `[soft+0B, likely+0B, soft+0B]`                 | `[chip(3×)]` — mixed levels ≥ SOFT + 0B coalesce together |

### Affordance

The chip is clickable (or has `Enter`) → expands to show the constituent
blocks. MVP minimum: "click chip → all back-ref blocks reappear, chip
removed". The chip stores back-refs in a list attribute (e.g.
`chip._original_blocks`). On click, iterate back-refs, re-mount each in
place, then remove the chip. Full "byte-arrival auto-dissolve" logic is
deferred: the `_sweep_coalesce_run` is called again when a byte arrives on
a back-ref block; the sweep detects the byte, restores the block, and
replaces the chip. No separate listener on hidden children is required.

### Tests (7)

```
# Row: [done, soft+0B, soft+0B, done] → [done, chip(2×), done]
# Also covers: completed sibling (_completed=True) breaks the run
- test_coalesce_two_consecutive_stalled_siblings
- test_coalesce_chip_lists_tool_names_in_order

# Row: [soft+0B, soft+50B, soft+0B] → no coalesce (non-zero bytes break run)
- test_coalesce_breaks_on_streaming_sibling

# Row: [soft+0B, StallLevel.NONE, soft+0B] → no coalesce (below SOFT threshold)
- test_coalesce_breaks_on_none_stall_level

# Row: [dead+0B, dead+0B] → chip(2×) error styling
- test_dead_level_uses_error_styling

# Row: [soft+0B, likely+0B, soft+0B] → chip(3×)
- test_mixed_stall_levels_coalesce

# Rare path: byte arrives on a back-ref block → chip dissolves
- test_chip_splits_back_on_byte_arrival
```

---

## STALL-CO-2 — Remove duplicate timer from body microcopy

### Problem

Header line shows `nav 52.5s`. Body shows `connecting · 0B · 52.5s ⚠ stalled?`.
The trailing `52.5s` duplicates the header timer.

Reference: `docs/concept.md` §redundant-signals row C2 — temporal channel
should be carried by exactly one row when both header and body are visible.

### Fix

In `hermes_cli/tui/streaming_microcopy.py`, add `header_has_timer: bool = True`
to `_microcopy_text` and gate the elapsed append on `not header_has_timer`.

The current code at line ~106-108 reads:

```python
if elapsed_s > 2.0:
    t.append(f" {_SEP} ", style=_SEP_STYLE)
    t.append(_format_duration_v4(elapsed_s * 1000), style=_ELAPSED_STYLE)
```

Wrap that block:

```python
if elapsed_s > 2.0 and not header_has_timer:
    t.append(f" {_SEP} ", style=_SEP_STYLE)
    t.append(_format_duration_v4(elapsed_s * 1000), style=_ELAPSED_STYLE)
```

Keep the existing `_format_duration_v4` call; do not replace it with a raw
`f"{elapsed_s:.1f}s"` format string — that would produce different output.

`header_has_timer` defaults `True` because all current `StreamingToolBlock`
instances render their own header. Any caller that does not pass the parameter
continues to suppress the elapsed suffix (backwards-compatible).

### Tests (4)

- `test_body_omits_timer_when_header_has_one` — default path, elapsed not appended
- `test_body_includes_timer_for_headerless_tools` — `header_has_timer=False`, elapsed appended
- `test_stall_suffix_still_appended` — regression: dropping timer doesn't drop stall hint
- `test_header_has_timer_default_true_backwards_compatible` — callers that don't pass the param get `True` behaviour (elapsed omitted)

---

## STALL-CO-3 — Label the `▶▶▶` agent-running footer indicator

### Problem

The footer `TitledRule` (`hermes_cli/tui/widgets/renderers.py:1034-1039`,
`show_state=True` instance) renders three animated `▶` triangles in a
right-to-left pulse sweep when `agent_running=True`. There is no text label
nearby to explain what these triangles mean. A user unfamiliar with the
convention cannot tell whether they signal "streaming live", "processing", or
something else.

Note: `ToolTail` (`tool_blocks/_streaming.py:74`) is the *separate* scroll-
disengagement badge — it already shows `"↓ N more-rows"` and is not the
subject of this issue.

### Fix

Two options — recommend **(a)**:

**(a) Inline label:** prepend a short static label to the `state_suffix` Text
before the three animated triangles: `"live "`. The assembled suffix reads
`live ▶▶▶` (with the triangles still animated). Label is only present when
`agent_running=True` (same condition as the triangles).

**(b) Tooltip / status hint:** mouse-hover label. Doesn't help keyboard users.

Source: `hermes_cli/tui/widgets/renderers.py`, method that builds `state_suffix`
(line ~1028). Change:

```python
if agent_running:
    state_suffix = Text(" ")
    for phase_offset in (1 / 3, 2 / 3, 0.0):
        ...
```

to:

```python
if agent_running:
    state_suffix = Text(" live ")
    for phase_offset in (1 / 3, 2 / 3, 0.0):
        ...
```

Width impact: `" live "` is 6 columns. Verify the fill-width calculation
(line ~1061-1067) still produces non-negative fill after adding 5 extra chars
(`"live "` replaces the leading `" "` which is 1 char, net +5). If fill goes
negative on narrow terminals, cap at `max(0, fill)` (already done at line
~1067).

### Tests (2)

- `test_agent_running_label_present` — `agent_running=True` → rendered suffix contains `"live"`
- `test_agent_idle_label_absent` — `agent_running=False` → rendered suffix does not contain `"live"`

---

## Implementation order

1. **STALL-CO-2** first — pure microcopy change, no dependencies, ships independently.
2. **STALL-CO-3** next — small, isolated; can ship parallel to CO-2.
3. **STALL-CO-1** last — depends on `StallLevel` from STALL-ESC-1 (enum + `_stall_level`
   attribute) **and** STALL-ESC-2 (skeleton hide at DEAD threshold). Land only after
   both STALL-ESC-1 and STALL-ESC-2 are merged and stable.

---

## Test file layout

```python
# tests/tui/test_tool_stall_coalesce.py

class TestSiblingCoalesce: ...       # 7 tests (CO-1)
class TestBodyTimerDeduplication: ...# 4 tests (CO-2)
class TestAgentRunningLabel: ...     # 2 tests (CO-3)
# Total: 13 tests
```

CO-1 tests use a synthetic `ToolGroup` with stub `StreamingToolBlock` children
(no mount). CO-2 tests call `_microcopy_text` directly. CO-3 tests render a
`TitledRule` instance and inspect the built `state_suffix` text under both
`agent_running=True` and `agent_running=False`.
