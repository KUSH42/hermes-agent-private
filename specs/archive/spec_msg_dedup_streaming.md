# MSG — Streaming Prose Duplication Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-09 HIGH-1 (screenshot duplication of prose lines)
**Test file:** `tests/tui/test_msg_dedup.py`
**Estimated tests:** ~14

---

## Summary

During a streaming reply, two consecutive content paragraphs were rendered **twice in a row** in `InlineProseLog` (audit screenshot 16:25:17 — "u really gonna make me…" and "ok enough scrolling…" each printed verbatim twice, with the second copy carrying the trailing emoji that the first copy was missing). This indicates that the inline-prose write path replays an already-painted line after a late state change (most likely emoji resolution or a partial reflow). This spec pins down the exact replay site, makes `write_inline()` and `_replay_inline_op()` idempotent against the visible RichLog content, and adds an invariant gate so the regression cannot recur.

---

## MSG-DEDUP-H1 — `write_inline` re-emits a line after emoji late-resolve

### Problem

`InlineProseLog.write_inline` (`hermes_cli/tui/widgets/prose.py:69`) records a `_WriteOp(kind="inline", content=line)` and then calls `super().write_with_source(text, plain)` which itself increments `_logical_count`. The bug surfaces when the same prose content is emitted twice to `write_inline` — the second copy carries the trailing emoji while the first was missing it. Two known triggers:

**Trigger A — reflow race during streaming:** `_do_reflow` (`prose.py:195`) clears `_inline_lines` and `_logical_count` then replays `_source_ops`. If a new `write_inline` arrives (from the streaming producer) between the clear and the replay completion, `_logical_count` is 0 again, so the new op lands at idx 0 and is replayed a second time at idx 0 by the replay loop, producing a duplicate.

**Trigger B — producer re-emit / block-buffer edge case:** The streaming producer can call `write_inline` with the same plain text for two different logical lines if an upstream delta is re-delivered or if the block buffer (`_block_buf`) transitions in a way that causes a line to be emitted twice (e.g., a setext-heading lookahead buffering the line then a subsequent `_flush_block_buf` at `response_flow.py:1675` also emitting it via `_write_prose_inline_emojis` at `response_flow.py:1263`). The observable symptom is two consecutive `write_inline` calls with identical plain text, resulting in two logical rows with identical content.

In both cases, `write_inline` at `prose.py:79-98` only ever appends. There is no dedup path; the check `_inline_source_appending` only suppresses the `wws` op recording, not the underlying `super().write()`. The result: `_logical_count` increments a second time for the same visual paragraph, and the user sees it twice.

### Fix

Two sub-fixes, one per trigger:

**Guard ordering in `write_inline`:** The three guards run in this order at the top of `write_inline` (`prose.py:69`):
1. M2 reflow-queue guard: `if self._reflowing and not self._replaying` → queue and return.
2. H1 Sub-fix A index-collision guard: `if line_index in self._inline_lines` → `_rewrite_inline` and return.
3. H1 Sub-fix B plain-text dedup guard: `if plain in self._inline_emit_seen and not self._replaying` → WARNING and return.
4. Normal append path.

**Sub-fix A — index-collision guard (Trigger A):** In `write_inline` (`prose.py:69`), check (guard 2) whether `line_index` (`= self._logical_count` at that point) is already in `self._inline_lines`. If yes (meaning `_logical_count` was reset by `_do_reflow` and is colliding with an already-stored index), route to `_rewrite_inline(line_index, line)` and return early. This handles the reflow race where `_logical_count` is reset to 0 mid-replay.

**Sub-fix B — plain-text dedup guard (Trigger B):** Add `_inline_emit_seen: dict[str, int]` mapping `plain_text → logical_line_index` of the first emit for that plain text (capped at 256 entries, evict the first/oldest key when full — `del _inline_emit_seen[next(iter(_inline_emit_seen))]`). In `write_inline`, before appending, check `if plain in self._inline_emit_seen and not self._replaying`. If true (duplicate seen outside of replay), log `_log.warning("write_inline: duplicate plain text emit at idx=%d, prior idx=%d — skipping append", line_index, self._inline_emit_seen[plain])` and return without appending. If not seen yet (or in replay), add `self._inline_emit_seen[plain] = line_index` after appending. During reflow replay, `_replaying == True`, so the guard condition is False and replay proceeds normally, re-registering each plain text.

**New method — `_rewrite_inline` (for Sub-fix A):** Add `InlineProseLog._rewrite_inline(line_index: int, line: list)` (`prose.py`, new method after `write_inline`) that:
- Replaces `self._inline_lines[line_index]` and `self._inline_paint[line_index]` in place.
- Patches the corresponding row in `self._lines` (RichLog's internal `list[Strip]`, accessed directly since no public mutation API exists; verify attribute name against installed Textual version before merging).
- Updates the matching `_source_ops` entry in-place by scanning for the `i`-th `"inline"` op (i.e. the op at position `line_index` counting only inline ops) and replacing its `content` field.
- Does **not** increment `_logical_count` or call `super().write_with_source()`.
- Calls `self.refresh()`.

**State reset on `_do_reflow`:** `InlineProseLog._do_reflow` (`prose.py:195`) must also clear `_inline_emit_seen` before the replay so the replay can re-register each plain text from scratch.

### Behavior table

| Event | `_replaying` | Trigger | Action |
|---|---|---|---|
| First emit of new line | False | — | Append path: `write_inline` stores inline, increments `_logical_count` |
| Re-emit: idx collision (reflow race) | False | A | `_rewrite_inline` patches in place; no `_logical_count` change |
| Re-emit: same plain text, new idx | False | B | Skipped; WARNING logged; `_logical_count` unchanged |
| Re-emit: same plain text, new idx | True | reflow replay | Allowed (replay); plain text re-registered in `_inline_emit_seen` |
| Normal replay op | True | `_do_reflow` | Append path — `_inline_emit_seen` was cleared before replay |

### Tests (8)

- `test_write_inline_appends_new_line` — call `write_inline(line)` on a fresh log; assert `_logical_count == 1` and `len(log._inline_lines) == 1`.
- `test_rewrite_inline_patches_in_place` — call `write_inline(line_v1)`, manually set `log._logical_count = 0` (simulating reflow reset), call `write_inline(line_v2)` again; assert `_logical_count` remains `1`, `log._inline_lines[0] is line_v2`, `len(log._source_ops) == 1`.
- `test_duplicate_plain_text_skipped` — call `write_inline(line_a)`, then `write_inline(line_b)` where `line_a` and `line_b` share the same plain text; assert `_logical_count == 1` (second write skipped) and a WARNING was logged containing `"duplicate plain text"`.
- `test_duplicate_plain_text_allowed_during_replay` — set `log._replaying = True`, call `write_inline(line)` twice with same plain; assert `_logical_count == 2` (replay bypass active).
- `test_reflow_clears_emit_seen` — write 3 lines, call `_do_reflow()` stub (clear inline state + set `_replaying=True`, replay ops); assert `_inline_emit_seen` was cleared before replay, and all 3 lines re-registered.
- `test_source_ops_idempotent_under_rewrite` — after a `_rewrite_inline(0, line_v2)`, assert `len(log._source_ops) == 1` and `log._source_ops[0].content is line_v2`.
- `test_visible_rows_match_source_ops` — write 5 distinct-plain inline lines; assert `len([op for op in log._source_ops if op.kind == "inline"])` equals `log._logical_count` equals `5`.
- `test_emit_seen_cap` — write 300 distinct-plain inline lines (exceeds 256-entry cap); assert `len(log._inline_emit_seen) <= 256`.

---

## MSG-DEDUP-M1 — Invariant gate for replay-vs-emit symmetry

### Problem

There is no automated gate enforcing "every visible inline row corresponds to exactly one `_source_ops` entry." Without it, future refactors of the emoji / fenced / footnote flush paths can re-introduce duplication unnoticed.

### Fix

Add `tests/tui/test_invariants.py::IL-MSG-1` (new test class at the end of the existing file):

> Given any sequence of `write_inline()` calls (fuzzed up to N=50 with random emoji injection and resolution timing), the final `log._logical_count` equals the count of `_WriteOp(kind="inline", ...)` entries in `log._source_ops`, and every plain-text value in `log._inline_emit_seen.values()` appears at most once per index.

This gate is added to the PR checklist for every PR touching the six owner paths (`tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`) plus `widgets/prose.py` and `widgets/renderers.py`.

### Tests (3)

- `test_invariant_il_msg_1_basic` — call `write_inline` 10 times with distinct plain texts; assert `log._logical_count == 10` and `len([op for op in log._source_ops if op.kind == "inline"]) == 10`.
- `test_invariant_il_msg_1_dedup_guard` — call `write_inline(line)` 5 times then attempt 5 duplicate plain-text re-emits (same plain, `_replaying=False`); assert `log._logical_count == 5`, `len([op for op in log._source_ops if op.kind == "inline"]) == 5`, and 5 WARNING log entries were emitted.
- `test_invariant_il_msg_1_reflow_idempotent` — call `write_inline` 5 times, clear inline state (set `_inline_lines={}`, `_logical_count=0`, `_inline_emit_seen={}`, `_replaying=True`), replay all 5 `_source_ops`; assert `log._logical_count == 5` and `_source_ops` has exactly 5 `"inline"` entries after replay.

---

## MSG-DEDUP-M2 — Concurrent-write guard during `_do_reflow`

### Problem

`InlineProseLog._do_reflow` (`prose.py:195`) clears `_inline_lines`, `_inline_paint`, `_logical_visual_rows`, and `_logical_count`, then delegates to `CopyableRichLog._do_reflow` (`renderers.py:383`) which replays all ops. `CopyableRichLog._do_reflow` already guards against active streaming (`_streaming_active` check at `renderers.py:393`) and defers until `set_streaming(False)`. However, the guard only blocks reflow start — it does not prevent a write op from arriving during the replay loop itself if the event loop yields between op replays (e.g., an async `call_later` from a worker delivering a new `write_inline` call while replay is mid-loop).

If such a write arrives mid-replay, it sees a partially-cleared `_inline_lines` dict and routes through the append path, producing a duplicate that will be replayed again when the loop reaches that op.

### Fix

- Add `self._reflowing: bool = False` to `InlineProseLog.__init__` (`prose.py:42`), alongside the existing inline state fields.
- In `InlineProseLog._do_reflow` (`prose.py:195`), set `self._reflowing = True` immediately before clearing state and `self._reflowing = False` in a `finally` block after the `super()._do_reflow()` call returns.
- In `InlineProseLog.write_inline` (`prose.py:69`), at the top of the method (before any state mutation), add:
  ```python
  if self._reflowing and not self._replaying:
      self._pending_during_reflow.append(_WriteOp(kind="inline", content=line))
      if len(self._pending_during_reflow) > self._SOURCE_OPS_CAP // 4:
          _log.warning("write_inline: pending_during_reflow queue overflow (%d); dropping oldest", len(self._pending_during_reflow))
          del self._pending_during_reflow[0]
      return
  ```
- Add `self._pending_during_reflow: list[_WriteOp] = []` to `InlineProseLog.__init__`.
- At the end of `_do_reflow` (after `finally` restores `_reflowing = False`), drain `_pending_during_reflow` by calling `write_inline(op.content)` for each queued op in order, then clear the queue.

Note: `self._replaying` (from `CopyableRichLog`, `renderers.py:129`) is already `True` during the replay loop, so the guard `not self._replaying` correctly distinguishes replay-driven calls from new producer calls.

### Tests (3)

- `test_reflow_drops_concurrent_writes_into_queue` — monkeypatch `_reflowing = True` and call `write_inline(line)`; assert `len(log._pending_during_reflow) == 1` and `len(log._inline_lines) == 0` (write did not append).
- `test_reflow_drains_queue_after_replay` — write 2 lines; manually set `log._reflowing = True` and `log._replaying = False`, then call `write_inline(line_c)` (goes to pending queue); then set `log._reflowing = False` and `log._replaying = True` and replay the 2 stored ops; then call drain logic (set `_replaying = False` and call `write_inline(op.content)` for each pending op); assert `log._logical_count == 3` and `len(log._pending_during_reflow) == 0`.
- `test_reflow_queue_cap_warns` — enqueue `_SOURCE_OPS_CAP // 4 + 1` ops while `_reflowing == True`; assert a WARNING was emitted containing `"overflow"` and `len(log._pending_during_reflow) == _SOURCE_OPS_CAP // 4`.

---

## Implementation order

1. **MSG-DEDUP-H1** first — establishes the rewrite-in-place primitive that the rest depends on.
2. **MSG-DEDUP-M2** next — closes the reflow race.
3. **MSG-DEDUP-M1** last — the invariant gate. Land it last so it can use the primitives the previous two introduced.

---

## Test file layout

```python
# tests/tui/test_msg_dedup.py

# --- MSG-DEDUP-H1 (8 tests) ---
class TestWriteInlineAppend: ...         # 1 test  (test_write_inline_appends_new_line)
class TestRewriteInlineSubfixA: ...      # 2 tests (test_rewrite_inline_patches_in_place,
                                         #          test_source_ops_idempotent_under_rewrite)
class TestPlainTextDedup: ...            # 3 tests (test_duplicate_plain_text_skipped,
                                         #          test_duplicate_plain_text_allowed_during_replay,
                                         #          test_reflow_clears_emit_seen)
class TestSourceOpsInvariant: ...        # 2 tests (test_visible_rows_match_source_ops,
                                         #          test_emit_seen_cap)

# --- MSG-DEDUP-M2 (3 tests) ---
class TestReflowGuard: ...               # 3 tests (test_reflow_drops_concurrent_writes_into_queue,
                                         #          test_reflow_drains_queue_after_replay,
                                         #          test_reflow_queue_cap_warns)

# Total in test_msg_dedup.py: 11 tests

# --- MSG-DEDUP-M1 (3 tests) — added to tests/tui/test_invariants.py ---
# class TestInvariantILMSG1: ...        # 3 tests (test_invariant_il_msg_1_basic,
                                        #          test_invariant_il_msg_1_dedup_guard,
                                        #          test_invariant_il_msg_1_reflow_idempotent)
```

All tests use `types.SimpleNamespace`, direct attribute injection, and `unittest.mock.patch` for targeted mocks. No full app runs — `InlineProseLog` is constructed directly with `InlineProseLog(markup=False, highlight=False, wrap=True)` and its DOM-dependent methods are stubbed. Tests that call `_do_reflow` set `_replaying` directly to avoid the `call_after_refresh` event-loop dependency.
