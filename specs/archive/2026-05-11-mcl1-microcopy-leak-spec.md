# Streaming — MCL-1 Microcopy Leak Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** A5 from `2026-05-11-screenshot-audit-report.md`
**Test file:** `tests/tui/test_microcopy_routing.py` (new)
**Estimated tests:** ~6

---

## Summary

Audit A5 shows the line `↓ scrolled` rendered as standalone prose immediately above the composer footer in screenshot 17-53-30. The audit hypothesises this is a tool-microcopy fragment that leaked into the response RichLog.

**Root-cause note (confirmed before implementing):** The only codebase producer of the string `"↓ scrolled"` is `OutputPanelScrollBadge.render()` in `widgets/output_panel.py:669` — a W-11 scroll-indicator widget. If the screenshot's "standalone prose" is actually the W-11 badge appearing at a low scroll position, the fix is a CSS/layout fix on W-11, not a microcopy router. MCL-1.A step 0 must rule this out first. If W-11 is the culprit, close this spec and open a separate W-11 layout spec. If a distinct, non-W-11 producer is confirmed, proceed with MCL-1.B/C below.

Assuming a non-W-11 producer is confirmed, this spec routes all tool-microcopy through a single chokepoint that:
1. Identifies the **current write target** (active tool block) at the moment of emission.
2. If the target's tool block has already been committed/closed, drops the microcopy (do not write to prose log).
3. If the target is still open, writes to the tool block's footer slot via `block.set_microcopy(text)`.

---

## MCL-1.A — Identify all microcopy producers

### Problem

There is no single chokepoint for "tool-block microcopy." Different producers write to different places:

- Stall escalation (`services/stall_level.py` + `streaming_microcopy.py`) — writes to active tool block footer.
- Scroll/snapshot progress chips — currently write to response log directly (suspected; confirm during impl).
- Coalesced stall chips — write via `CoalescedStallChip` widget.

### Fix

**Step 0 — confirm root cause.** Before writing any code:

```
grep -rn "↓ scrolled" hermes_cli/tui/
```

Expected: only `widgets/output_panel.py:669`. If a second site is found, that is the leaking producer; document its file and line. If only W-11 is found, investigate whether the screenshot's artifact is a W-11 layout/CSS bug and redirect accordingly.

**Producer definition:** A "producer" is any code that writes microcopy text from within a StreamingToolBlock execution context (i.e., triggered by a tool call), excluding:
- `_update_microcopy` in `_streaming.py` (already correctly isolated — see MCL-1.C note).
- Any write to the prose log that is intentionally unscoped (belongs there by design).
Producers without access to `tool_call_id` (no tool-call scope) are not candidates for migration; they belong in prose log.

**Step 1 — producer survey.** Grep for the scroll/progress token family and any direct-log writes from tool contexts:

```
grep -rn "'↓ \|'↑ \|'→ \|paged\|scrolled\|set_microcopy\|_log\.write" hermes_cli/tui/ | grep -v __pycache__
```

Likely candidates:
- `hermes_cli/tui/services/tools.py`
- `hermes_cli/tui/services/feedback.py`
- `hermes_cli/tui/body_renderers/browser_*.py`
- `hermes_cli/tui/streaming_microcopy.py`

**Output artifact:** Add a comment block at the top of the new `hermes_cli/tui/services/tool_microcopy.py` (created in MCL-1.B) listing every confirmed producer site as `# PRODUCER: file:line — description`. Completeness criterion: running the grep above returns zero results outside the documented locations.

### Tests (0)

No tests for discovery.

---

## MCL-1.B — Microcopy router with active-target awareness

### Problem

Once producers are identified, each currently calls something like `self._log.write(microcopy_text)` directly. Without active-tool-block awareness, microcopy from a tool whose block has already been finalised gets written into prose.

### New public API on `StreamingToolBlock`

Add one thin public method to `hermes_cli/tui/tool_blocks/_streaming.py`:

```python
def set_microcopy(self, text: str) -> None:
    """Public single-point write for tool-scoped footer microcopy."""
    self._body.set_microcopy(text)
```

`ToolBodyContainer.set_microcopy` already exists at `_header.py:967`; this is just a stable public surface on the block itself. Callers must not reach through `block._body` directly.

### Helper: `_find_tool_block`

**Location:** `hermes_cli/tui/services/tool_microcopy.py` (new file).

**Signature:**
```python
def _find_tool_block(app: "App", tool_call_id: str) -> "StreamingToolBlock | None":
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
    for block in app.query(StreamingToolBlock):
        if block._tool_call_id == tool_call_id:
            return block
    return None
```

**Algorithm:** DOM traversal via `app.query(StreamingToolBlock)`; matches on `block._tool_call_id`. Returns first match or `None`. `_tool_call_id` is set in `StreamingToolBlock.__init__` at `_streaming.py:153`.

### Router helper

**Location:** `hermes_cli/tui/services/tool_microcopy.py` (same new file).

**Imports required:**
```python
import logging
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from textual.app import App
_log = logging.getLogger(__name__)
```

**Implementation:**
```python
def emit_tool_microcopy(
    app: "App", *, tool_call_id: str, text: str, channel: str = "footer"
) -> None:
    """Single chokepoint for tool-scoped microcopy.
    Drops the message if the referenced tool block is no longer open.
    """
    block = _find_tool_block(app, tool_call_id)
    if block is None:
        _log.debug("tool microcopy dropped: block %s not found", tool_call_id)
        return
    # Block is done when _completed, _broken, or _abandoned (all bool flags on StreamingToolBlock).
    if block._completed or block._broken or block._abandoned:
        _log.debug("tool microcopy dropped: block %s closed (completed=%s broken=%s abandoned=%s)",
                   tool_call_id, block._completed, block._broken, block._abandoned)
        return
    if channel == "footer":
        block.set_microcopy(text)
    else:
        # "inline" and any future channels are reserved; drop with log.
        _log.debug("tool microcopy dropped: unknown channel %r for block %s", channel, tool_call_id)
```

### Channel routing

- `"footer"` (default): writes to the tool block's footer microcopy slot via `block.set_microcopy(text)` → `ToolBodyContainer.set_microcopy`.
- `"inline"` and any other values: reserved; dropped with debug log in this implementation. Full inline routing is deferred.
- Producers must only pass `channel="footer"` or omit the argument.

### Behavior table

| Producer state                    | Block found? | Block closed?                       | Action                          |
|-----------------------------------|--------------|--------------------------------------|---------------------------------|
| stall escalation tick             | yes          | no (`_completed=False` etc.)        | write to footer                 |
| scroll progress chip              | yes          | no                                   | write to footer                 |
| any microcopy                     | yes          | yes (`_completed`, `_broken`, `_abandoned`) | drop + debug log        |
| any microcopy                     | no           | n/a                                  | drop + debug log                |
| two producers fire same tick      | yes          | no                                   | last-write-wins (no queuing)    |
| producer fires during GENERATED   | yes          | no (block exists, not yet closed)   | write to footer (treated same as OPEN) |
| producer has no `tool_call_id`    | n/a          | n/a                                  | do not migrate; belongs in prose log |

### Tests (4)

- `test_emit_microcopy_writes_to_open_block_footer` — open tool block with known `_tool_call_id`; mock `block.set_microcopy` (the new public method); call `emit_tool_microcopy`; assert `block.set_microcopy` was called once with the expected text; assert no write to the app-level prose `RichLog` (`app.response_log`, not the block body log).
- `test_emit_microcopy_dropped_when_block_closed` — create block; set `block._completed = True`; mock `block.set_microcopy`; call `emit_tool_microcopy`; assert `block.set_microcopy` not called; assert `caplog` records drop at DEBUG.
- `test_emit_microcopy_dropped_when_block_missing` — call `emit_tool_microcopy` with unknown `tool_call_id`; assert silent drop with DEBUG log entry.
- `test_emit_microcopy_unknown_channel_drops` — call with `channel="inline"`; assert `block.set_microcopy` not called; assert DEBUG log entry contains `"unknown channel"`.

---

## MCL-1.C — Producer migration

### Problem

Each producer from MCL-1.A is currently writing directly. They must all be migrated to `emit_tool_microcopy`.

### Fix

For each producer found in MCL-1.A, replace the direct write with:
```python
from hermes_cli.tui.services.tool_microcopy import emit_tool_microcopy
emit_tool_microcopy(self.app, tool_call_id=..., text=...)
```

The `tool_call_id` must be available in producer context. If a producer emits microcopy without a tool-call scope, it belongs in prose log (not this helper); do not force-fit it.

List each migrated producer explicitly in the impl PR description with before/after line references.

**Stall escalation note:** `_update_microcopy` in `_streaming.py:592` already guards with `if self._completed: return` (line 593) and writes via `self._body.set_microcopy(text)` (line 678). This path is already correctly isolated. It does not need migration. Add a code comment at line 592:
```python
# MCL-1.C AUDIT: already correctly routed via _completed guard; no migration needed.
```

**Caller audit:** Check all callers of `ToolBodyContainer.set_microcopy` and `ToolHeader.set_microcopy` for any that originate outside the owning block. Any external caller is a migration candidate.

### Tests (2)

- `test_browser_scroll_progress_uses_microcopy_router` — **PRECONDITION: MCL-1.A step 0 must confirm a non-W-11 producer emits the microcopy.** If W-11 is the only producer, skip this test and open a W-11 layout spec instead. Otherwise: mock `block.set_microcopy` on a browser_scroll `StreamingToolBlock`; trigger the confirmed microcopy producer (found in MCL-1.A); assert `block.set_microcopy` was called with the expected text; assert app-level prose `RichLog` (`app.response_log`) content unchanged.
- `test_no_orphan_microcopy_after_block_close` — create a tool block; complete it (`block._completed = True`); mock `block.set_microcopy`; fire `emit_tool_microcopy` with the same `tool_call_id`; assert `block.set_microcopy` not called and app-level prose `RichLog` (`app.response_log`) unchanged.

---

## Implementation order

1. **MCL-1.A step 0** — confirm root cause (W-11 vs. actual leak). If W-11: stop, open W-11 spec.
2. **MCL-1.A step 1** — producer survey; write producer comment block in `tool_microcopy.py`.
3. **MCL-1.B** — add `StreamingToolBlock.set_microcopy`, create `services/tool_microcopy.py` with `_find_tool_block` + `emit_tool_microcopy`; no producer behavior change yet.
4. **MCL-1.C** — migrate producers one by one; each migration is a small, separately testable commit.

---

## Invariant gates

No existing IL gate covers the microcopy router helper. MCL-1.B adds no new gate. MCL-1.C producer migrations are verified by the two targeted tests above and by import-checking the migrated modules. If a migrated producer is in `services/tools.py` or `services/feedback.py`, re-run `test_tool_call_state_machine.py` and `test_invariants.py` after migration.

---

## Out of scope

- Reworking the response log to filter out microcopy at write time (defensive; not needed if MCL-1.C migrates all producers).
- Promoting `"inline"` channel from reserved to functional (deferred; revisit if a second channel becomes needed).
- Stall-escalation refactor — already correctly routed; audited and confirmed in MCL-1.C, no migration needed.
- W-11 `OutputPanelScrollBadge` layout — separate spec if MCL-1.A step 0 shows W-11 is the bug.
