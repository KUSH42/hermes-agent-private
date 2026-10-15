# Renderer — Prose vs Code Fence Routing Hardening Spec

**Status:** IMPLEMENTED (2026-05-10)
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-10 HIGH-2
**Test file:** `tests/tui/test_prose_fence_routing.py`
**Estimated tests:** 14

---

## Summary

The response-flow parser currently accepts *heuristic* signals to upgrade prose into a numbered code block. Two heuristic paths exist:

1. **`IN_SOURCE_LIKE` state** — entered when `_looks_like_source_line()` fires on a prose line; causes arbitrary prose to render as code.
2. **`IN_INDENTED_CODE` state without blank-line guard** — entered on any 4-space-indented line, regardless of whether the preceding line is blank (CommonMark §4.4 requires the preceding line to be blank).

With streaming chunks the heuristic false-positives — chat prose lands in the code renderer, gets line numbers, loses word wrap, drops emoji shortcode expansion. This spec eliminates the heuristic paths: `IN_SOURCE_LIKE` is removed entirely; `IN_INDENTED_CODE` gains a preceding-blank-line gate; and any unclosed fence at message finalization is closed gracefully with a warning.

Both fixes operate within the existing **per-line streaming state machine** in `hermes_cli/tui/response_flow.py`. No buffer-assembly or post-hoc re-render is required.

---

## PFR-1 — Harden streaming state machine transitions

### Problem

`response_flow.py` maintains `ResponseFlowEngine._state: Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE", "IN_MATH"]`.

**Heuristic A — `IN_SOURCE_LIKE`:** `_dispatch_normal_state()` (~line 1196) sets `self._pending_source_line = raw` when `_looks_like_source_line(raw)` returns True. On the next matching line, the state transitions to `IN_SOURCE_LIKE` and a code block opens. There is no explicit fence marker — any two consecutive "source-ish" prose lines trigger the heuristic.

**Heuristic B — `IN_INDENTED_CODE` without blank-line gate:** `_dispatch_normal_state()` (~line 1171) transitions to `IN_INDENTED_CODE` when `is_indented_code(raw)` returns a match. `is_indented_code()` tests only `^(?: {4}|\t)(.*)$` (~line 83) — it does not verify that the preceding line is blank. CommonMark §4.4 requires the preceding line to be blank for an indented block to open.

### Fix

**Sub-fix A — Remove `IN_SOURCE_LIKE` entirely:**

1. In `_dispatch_normal_state()` (~line 1196), delete the block:
   ```python
   if self._clf.looks_like_source_line(raw):
       self._pending_source_line = raw
       return True
   ```
2. In `_dispatch_normal_state()` (~line 1094-1110), delete the `if self._pending_source_line is not None:` accumulator block that opens `IN_SOURCE_LIKE`.
3. In `_dispatch_non_normal_state()` (~line 1267-1277), delete the `if self._state == "IN_SOURCE_LIKE":` branch.
4. Remove `_pending_source_line: str | None` from all sites:
   - `__init__` declaration (~line 693)
   - `flush()` drain block (~line 1605-1607)
   - `_drain_pending_source()` entire method (~line 1867-1872); its only call-site is the footnote/citation branch of `process_line()` at ~line 1372 — remove that call too. The `_flush_code_fence_buffer()` and `_flush_block_buf()` calls in the same branch are unrelated and must remain.
5. Remove `"IN_SOURCE_LIKE"` from the `_state` Literal annotation (~line 679) and from every state guard tuple:
   - `~line 945`: `if self._state not in ("IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"):`
   - `~line 958`: `if self._state in ("IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"):`
   - `~line 1587`: `elif self._active_block is not None and self._state in ("IN_INDENTED_CODE", "IN_SOURCE_LIKE"):`
6. Audit remaining callers of `self._clf.looks_like_source_line`. After steps 1-3, one caller remains at ~line 1082 inside the code-intro-label guard (`and not self._clf.looks_like_source_line(raw)`) — this use is unrelated to `IN_SOURCE_LIKE` and must be kept. If that is the only remaining caller, both `_looks_like_source_line()` and the `_LineClassifier.looks_like_source_line` wrapper survive; do not remove them.

**Sub-fix B — Add blank-line gate to `IN_INDENTED_CODE`:**

Add `self._prev_raw: str = ""` to `ResponseFlowEngine.__init__`. Set `self._prev_raw = raw` at the **start** of `process_line()` (~line 1348), immediately after the `if self._detached: return` guard. Placement at the start (not end) is required because `process_line()` has multiple early-return paths (footnote/citation handlers, non-normal state dispatch) that would bypass an end-of-body assignment and leave `_prev_raw` stale for the next line.

In `_dispatch_normal_state()`, change the indented-code transition (~line 1171):
```python
# Before:
indent_content = self._clf.is_indented_code(raw)
if indent_content is not None:
    ...
    self._state = "IN_INDENTED_CODE"

# After:
indent_content = self._clf.is_indented_code(raw)
if indent_content is not None and self._prev_raw.strip() == "":
    ...
    self._state = "IN_INDENTED_CODE"
```

### Behavior table

| Buffer content (per-line) | Old behavior | New behavior |
|---|---|---|
| Line 1: `"chat msg"` → Line 2: `"    indented continuation"` | `IN_INDENTED_CODE` opens | prose (no preceding blank line) |
| Line 1: `"chat msg"` → Line 2: `""` → Line 3: `"    code line"` | `IN_INDENTED_CODE` opens | `IN_INDENTED_CODE` opens (CommonMark §4.4 conformant) |
| Line 1: `` "```py" `` → Line 2: `"x = 1"` → Line 3: `` "```" `` | `IN_CODE` (fenced) | `IN_CODE` (fenced) — unchanged |
| Line 1: `"source-ish prose"` → Line 2: `"more source-ish"` | `IN_SOURCE_LIKE` opens | prose (state removed) |
| `"  starts with two spaces"` | prose (< 4 spaces) | prose — unchanged |
| `` "`inline code`"  `` | prose | prose — unchanged |

### Tests (8)

- `test_indented_continuation_without_blank_line_is_prose` — feed two lines: `"chat msg"` then `"    indented continuation"`; assert no code block opens (state stays NORMAL).
- `test_indented_block_after_blank_line_is_code` — feed `"chat msg"`, `""`, `"    code line"`; assert `IN_INDENTED_CODE` opens (CommonMark §4.4 conformance).
- `test_fenced_code_block_open_close` — backtick fence opens `IN_CODE`, matching close returns to NORMAL.
- `test_fenced_tilde_block_open_close` — tilde fence works equivalently.
- `test_fenced_close_requires_matching_length` — a 4-backtick close does not close a 3-backtick open.
- `test_two_space_indent_is_prose` — line with 2 leading spaces never opens `IN_INDENTED_CODE`.
- `test_inline_code_does_not_open_block` — `` `inline` `` stays NORMAL.
- `test_source_like_lines_are_prose` — feed `"import os"` then `"import sys"` (both match `_SOURCE_KEYWORD_RE` which previously triggered `IN_SOURCE_LIKE`); assert `engine._state == "NORMAL"` after both lines, `engine._active_block is None`, and `panel.mount.call_count == 0` (no code block widget mounted).

---

## PFR-2 — Close unclosed fence gracefully at message finalization

### Problem

If a fence opens (`IN_CODE`) but the matching close never arrives (model truncated, network drop, literal backticks in prose), the fence remains open at finalization and the active code block widget is left in an incomplete state. No warning is emitted.

### Fix

The finalization entry point is the existing `flush()` method (~line 1566) on `ResponseFlowEngine`. (Sub-fix A step 5 already removes `"IN_SOURCE_LIKE"` from the `elif` guard at ~line 1587 — the remaining `IN_INDENTED_CODE` handling there is correct and needs no further change.) `flush()` already handles an unclosed `IN_CODE` block at ~line 1584:

```python
if self._active_block is not None and self._state == "IN_CODE":
    self._active_block.flush()  # marks FLUSHED, stops spinner
    self._active_block = None
    self._state = "NORMAL"
    self._reset_fence_state()
```

The only change required is to **add a `_log.warning` call** immediately before `self._active_block.flush()`:

```python
if self._active_block is not None and self._state == "IN_CODE":
    _log.warning(
        "unclosed code fence at message finalize; closing gracefully. "
        "fence_char=%r fence_depth=%d",
        self._fence_char,
        self._fence_depth,
    )
    self._active_block.flush()  # marks FLUSHED, stops spinner
    self._active_block = None
    self._state = "NORMAL"
    self._reset_fence_state()
```

No new method is required. Content already rendered inside the code block widget is preserved as-is (numbered lines). The block is closed via the existing `flush()` path so subsequent finalization steps proceed in NORMAL state.

`IN_INDENTED_CODE` at finalization is already handled correctly at ~line 1587 with `complete()` — no change required there.

### Tests (3)

- `test_unclosed_backtick_fence_closes_at_finalize` — feed `` "```py\nx = 1" `` without a closing fence, call `flush()`; assert `_state == "NORMAL"` and `_active_block is None`.
- `test_unclosed_fence_logs_warning` — same setup; `caplog` captures a `WARNING` record whose message contains both `"unclosed code fence"` and `"fence_char"` (matching the log format in the Fix section above).
- `test_closed_fence_not_affected_at_finalize` — properly closed fence arrives at `flush()` in NORMAL state; assert no WARNING is emitted.

---

## PFR-3 — Emoji shortcode expansion regression gate

### Problem

The screenshot prose contains `:tea:` rendered literally instead of 🍵. This is downstream of the fence false-positive in PFR-1: text was routed into the code renderer, which correctly does not expand shortcodes. PFR-1 fixes the routing. This section adds a regression gate to catch recurrence.

### Fix

No code change to `_write_prose_inline_emojis` is required — the function already expands shortcodes correctly when called. PFR-1 ensures prose takes the correct path. This section adds three tests that gate the behavior directly.

### Tests (3)

- `test_prose_emoji_shortcode_expanded` — `":tea:"` in prose line → rendered output contains `🍵`.
- `test_code_block_emoji_shortcode_literal` — `":tea:"` inside a fenced code block → rendered output contains literal `:tea:` (CommonMark behavior; shortcode must not expand in code blocks).
- `test_integration_indented_prose_with_shortcode` — feed line `"chat msg"` then `"    :tea: continuation"` (no blank line separator); assert prose path is taken and output contains `🍵` (not literal `:tea:`, not numbered-line rendering).

---

## Implementation order

1. **PFR-1 Sub-fix A first** — remove `IN_SOURCE_LIKE`. No dependencies.
2. **PFR-1 Sub-fix B second** — add blank-line gate to `IN_INDENTED_CODE`. Requires `_prev_raw` tracking added in the same pass.
3. **PFR-2 third** — add `_log.warning` to the existing `IN_CODE` branch of `flush()`. One-line change.
4. **PFR-3 last** — verify emoji regression gate passes after PFR-1 fixes routing.

---

## Test file layout

```python
# tests/tui/test_prose_fence_routing.py

class TestStrictFenceDetection:    # 8 tests (PFR-1)
class TestUnclosedFenceDemote:     # 3 tests (PFR-2)
class TestEmojiInProseFlow:        # 3 tests (PFR-3)
# Total: 14 tests
```

Reuse the `make_engine()` helper from `tests/tui/test_response_flow.py` — it returns `(engine, prose_log, panel)` where `engine` is a fully-wired `ResponseFlowEngine`, `prose_log` is a real `CopyableRichLog`, and `panel.mount` is a `MagicMock`. Call `engine.process_line(raw)` to feed lines and `engine.flush()` to trigger finalization. Assert `engine._state`, `engine._active_block`, and `panel.mount.call_count` directly.

---

## Dependency note

Run after Spec `2026-05-10-stream-cumulative-prefix-dedup-spec.md` lands. Without that fix, the false-fence trigger may still fire from cumulative-prefix garbage even with the new strict rules (because the buffer eventually contains a literal fence-looking sequence). With both specs in place, no streaming artifact can route prose into the code renderer.
