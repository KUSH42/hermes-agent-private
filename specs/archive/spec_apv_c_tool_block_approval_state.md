# Tool Block — Approval-Pending State Spec (APV-C)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-APV-3 (`stalled?` shown on approval-pending tools), H-APV-4 (header `0 lines written` while body shows full content), H-APV-2 body part (body renders proposed write content as if committed)
**Test file:** `tests/tui/test_tool_block_approval_state.py`
**Estimated tests:** ~16

---

## Summary

While a `Write` tool is blocked on user approval, the tool block in the screenshots shows three contradictory pieces of information at once: the body shows the full file content with a `writing · 387B / 387B` progress line (as if the write completed), the header shows `0 lines written ⚠ likely failed`, and a `stalled?` hint fires after a few seconds of inactivity. None of these are correct for an approval-pending tool. The tool is not stalled (it is waiting on the user), not failed (no result yet), and the body should not display content as committed (no bytes have been written to disk).

This spec adds an approval-pending sub-state to the tool block state machine (without changing the frozen concept doc's PHASE axis vocabulary — uses an orthogonal `awaiting_user_input: bool` flag), wires it through the header hint, stall detector, and body renderer so all three surfaces consistently render "awaiting approval" instead of fabricating progress, failure, or stall signals.

**Note on concept doc freeze:** The concept doc freeze (active through 2026-05-11) has now lifted (today is 2026-05-19). This spec deliberately uses a boolean sub-state `awaiting_user_input: bool` rather than a new `AWAITING_APPROVAL` PHASE value for two reasons: (a) this is narrower scope and can be reverted independently; (b) user approval is not a PHASE in the 3-axis frame sense — it is an external gate that can occur mid-RUNNING. If the user prefers to add a proper PHASE value instead, update the spec before implementing (requires a new clause in `docs/concept.md` + explicit user approval per CLAUDE.md).

---

## APV-C-1 — Add `awaiting_user_input: bool` to tool call state

### Problem

The tool block has no representation of "this tool is waiting on a user-input gate." `services/tools.py` tracks PHASE, KIND, error category — but no axis for "user-blocking." Without this, downstream renderers cannot distinguish "running and producing output" from "running but blocked on approval prompt."

### Fix

Add a single field to the tool call record (in whatever dataclass / dict in `services/tools.py` represents an in-flight tool):

```python
# services/tools.py — augment the in-flight record
awaiting_user_input: bool = False
```

Set it `True` when the approval callback enters its wait loop. Wire from `cli.py`'s approval callbacks via a new shim on the TUI app:

```python
# new on hermes_cli/tui/app.py
def mark_tool_awaiting_approval(self, tool_id: str | None, value: bool) -> None:
    self._svc_tools.mark_awaiting_user_input(tool_id, value)
```

`cli.py:12584` sets `tui.call_from_thread(setattr, tui, "approval_state", state)` → also call `tui.call_from_thread(tui.mark_tool_awaiting_approval, current_tool_id, True)`. Pair with `False` after resolve.

The `current_tool_id` lookup: `_write_approval_callback` is a bound method on the CLI object. The callback receives no tool_id from the caller. Concrete mechanism: add a `contextvars.ContextVar[str | None]` named `_current_tool_id_var` in `cli.py`, set it before invoking the tool and reset it after (using a `with _current_tool_id_var.set(tool_id): ...` context or `try/finally` with `.reset(token)`). `_write_approval_callback` reads `_current_tool_id_var.get(None)` to find the current tool_id. If the ContextVar returns None (no tool context), pass None to `mark_tool_awaiting_approval` which is a no-op.

### Tests (4)

- `test_apv_c_1_field_default_false` — new tool call starts with `awaiting_user_input=False`.
- `test_apv_c_1_mark_awaiting_sets_true` — call `mark_tool_awaiting_approval(tid, True)`; assert record updated.
- `test_apv_c_1_mark_awaiting_clears` — call `mark_tool_awaiting_approval(tid, False)`; assert cleared.
- `test_apv_c_1_no_tool_id_no_op` — pass `None` tool_id; no exception, no state change.

---

## APV-C-2 — Suppress stall hint when `awaiting_user_input`

### Problem

`stall_level.py` (and `streaming_microcopy.py`) fire `stalled?` / `likely failed` hints after N seconds of silence. They do not check whether the silence is intentional (user-blocking).

### Fix

In whichever function computes the stall hint:

```python
def compute_stall_hint(record) -> str | None:
    if record.awaiting_user_input:
        return None  # explicitly user-blocked; not stalled
    # existing stall logic
```

Also: replace any header rendering of `stalled?` / `likely failed` when `awaiting_user_input` with a positive message: `⏸ awaiting approval` (or similar — use the canonical Skin token, no inline color literals).

**Implementation note:** `StreamingToolBlock` has no back-reference to `ToolCallViewState` — the link is one-directional (`view.block`). Do NOT add a back-reference. Instead, add `set_awaiting_approval(value: bool) -> None` directly on `StreamingToolBlock` (parallel to the existing `set_stall_level` pattern). The method stores `self._awaiting_approval: bool` on the widget. The stall tick at `_streaming.py:783` checks `self._awaiting_approval` before calling `_stall_level_for`:

```python
if self._awaiting_approval:
    stall_level = StallLevel.NONE
else:
    stall_level = _stall_level_for(elapsed_since_line)
```

`ToolRenderingService.mark_awaiting_user_input(tool_id, value)` retrieves the record, then calls `record.block.set_awaiting_approval(value)` (block may be None if not yet mounted — guard with `if record.block is not None`).

### Tests (3)

- `test_apv_c_2_stall_suppressed_while_awaiting` — record with `awaiting_user_input=True` and elapsed > stall threshold; `compute_stall_hint` returns None.
- `test_apv_c_2_stall_fires_when_not_awaiting` — same elapsed, `awaiting_user_input=False`; stall hint fires.
- `test_apv_c_2_header_shows_awaiting_label` — header renderer, given an awaiting record, contains the canonical "awaiting approval" microcopy.

---

## APV-C-3 — Body renderer must not display unverified write content as committed

### Problem

The screenshot shows a `Write` tool body fully rendering the proposed file content and `writing · 387B / 387B` while the write is still pending approval. The body renderer is treating the `args.content` of the call as if it were the result. This is misleading — the bytes have not been written. If the user denies, the same body content remains visible above a "likely failed" header, producing the contradictory display seen in screenshot 2.

### Fix

In the write tool's body renderer (locate via `grep -rn "writing.*/" hermes_cli/tui/body_renderers/`):

1. When `record.awaiting_user_input is True`, render only a single line: `⏸ Awaiting approval — Esc to dismiss prompt` (or canonical microcopy). Do not display the proposed content.
2. When the write *completes* (result received, `success=True`), render the actual bytes-written count from the result, not the request args.
3. When the write is denied (result received, `success=False`, error mentions "denied"), render the body as empty + a `[dim]denied[/dim]` indicator. Do not show the proposed content; that is what the agent *wanted* to write, not what happened.

The proposed content is still useful to the user in some contexts (e.g., they want to see what was attempted). Offer it behind an explicit interaction: a `[o]` open hint that swaps the body to a "proposed content" view. Do not show it by default.

### Tests (5)

- `test_apv_c_3_awaiting_renders_placeholder` — record with `awaiting=True`; rendered body equals the placeholder line, no content lines.
- `test_apv_c_3_completed_renders_actual_bytes` — record completed, result has `bytes_written=387`; body shows `387B / 387B` from the result not args.
- `test_apv_c_3_denied_renders_denied_marker` — record completed with denied error; body shows denied marker, no proposed content.
- `test_apv_c_3_open_action_swaps_to_proposed_view` — invoke the `[o]` open action; body renderer now shows proposed content (sub-view).
- `test_apv_c_3_no_args_leak_to_default_view` — assert that for any phase except an explicit "show proposed" toggle, the body does not render `args.content`.

---

## APV-C-4 — Header counters and body must derive from the same state

### Problem

Header showed `0 lines written` while body showed all 9 lines of the poem. This means header reads from one source (perhaps the result, which doesn't exist yet) and body reads from another (the args). After APV-C-3, the body no longer reads args, but the header still computes `lines_written` from somewhere stale. Need a single authority.

### Fix

Add a method on the tool record:

```python
def progress_summary(self) -> tuple[int, int] | None:
    """(written, total) for the current view. None if not progress-bearing."""
    if self.awaiting_user_input or self.phase != Phase.RUNNING:
        return None
    if self.result is None:
        return (0, self.estimated_total or 0)
    return (self.result.bytes_written, self.result.total_bytes)
```

Both header and body call `progress_summary()`. Header renders `N/M written` only when result is present; otherwise renders the awaiting / no-progress phrase.

### Tests (2)

- `test_apv_c_4_progress_summary_awaiting_returns_none` — awaiting tool returns None.
- `test_apv_c_4_header_and_body_consistent` — given the same record, header text and body text agree on the progress state (both show "awaiting" or both show "387/387 written").

---

## APV-C-5 — Auto-dismiss stall detection on result arrival

### Problem

If a tool was marked stalled and then the result arrives, the `stalled?` hint may persist briefly. Confirm whether this regression exists; if so, clear the stall hint on result transition.

### Fix

The stall state lives on the `StreamingToolBlock` widget (`_stall_level: StallLevel`), not on `ToolCallViewState`. Clearing it on result arrival requires calling `block.set_stall_level(StallLevel.NONE)` (or passing `None` which ToolHeader.set_stall_level treats as "clear") via the widget reference in the service record. `ToolCallViewState` already holds a `block` field (the `StreamingToolBlock` widget reference); use that:

```python
# services/tools.py — on result arrival
if record.block is not None:
    record.block.call_after_refresh(record.block.set_stall_level, None)
record.awaiting_user_input = False  # belt-and-suspenders
```

`call_after_refresh` ensures the call lands on the main thread safely.

### Tests (2)

- `test_apv_c_5_result_clears_stall` — set stall hint, deliver result, assert hint cleared.
- `test_apv_c_5_result_clears_awaiting` — set awaiting, deliver result, assert cleared.

---

## Behavior table

| Phase | `awaiting_user_input` | Result | Header hint | Body content |
|---|---|---|---|---|
| RUNNING | False | None | `streaming` / blank | streaming output as it arrives |
| RUNNING | True | None | `⏸ awaiting approval` | placeholder line (`⏸ Awaiting approval`) |
| RUNNING | True | None, > stall threshold | `⏸ awaiting approval` (NOT `stalled?`) | placeholder |
| DONE (success) | False | `bytes=387` | `387B / 387B` | actual result content |
| DONE (denied) | False | error="denied" | `denied` | `[dim]denied[/dim]`, no proposed content |
| DONE (other error) | False | error=... | `failed` + reason | error microcopy |

---

## Implementation order

1. **APV-C-1** first — adds the field; everything else depends on it.
2. **APV-C-2** second — wire stall detector to read the field (small surface).
3. **APV-C-4** third — single source of progress truth (header + body alignment).
4. **APV-C-3** fourth — body renderer changes (largest behavior shift; do last so prior invariants hold).
5. **APV-C-5** last — result-arrival cleanup; small fence-post fix.

---

## Test file layout

```python
# tests/tui/test_tool_block_approval_state.py

class TestApvC1AwaitingField: ...         # 4 tests
class TestApvC2StallSuppression: ...      # 3 tests
class TestApvC3BodyRenderer: ...          # 5 tests
class TestApvC4ProgressUnification: ...   # 2 tests
class TestApvC5ResultClearance: ...       # 2 tests
# Total: 16 tests
```

Tests instantiate tool records directly + use targeted renderer harnesses (`tests/tui/test_tool_body_renderer_regression.py` patterns).

---

## Out-of-scope

- New PHASE value (deferred until concept freeze lifts on 2026-05-11).
- Permanent allowlist UX (`session` / `always` button affordances) — separate UX spec.
- Diff rendering inside the approval overlay (covered by APV-A test flow).
