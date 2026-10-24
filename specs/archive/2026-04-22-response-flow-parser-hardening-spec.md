# ResponseFlowEngine Parser Hardening

**Status:** IMPLEMENTED
**Priority:** P1  
**Depends on:** fix/mermaid-parser (implemented — cc3b75be)  
**Goal:** Fix five confirmed bugs in `ResponseFlowEngine` that break InlineCodeFence rendering and cause latent `NameError` at turn end.

---

## Problem

A code audit of `hermes_cli/tui/response_flow.py` (1258 lines) found five bugs:

| ID | Severity | Location | Description |
|----|----------|----------|-------------|
| P1 | Critical | `_write_prose()` line 480 | `_code_fence_buffer = []` placed in body of `_write_prose()`; resets on every prose write → InlineCodeFence never fires |
| P2 | Critical | `flush()` lines 920–921 | Uses `apply_block_line`/`apply_inline_markdown` without importing them → `NameError` when `_pending_source_line` is non-None at turn end |
| P3 | High | `_commit_prose_line()` line 1065 | Defined but never called; the prose path calls `_write_prose()` directly everywhere → InlineCodeFence detection is dead code |
| P4 | Low | `_mount_math_image()` line 1050 | Stray `_flush_code_fence_buffer()` call inside async math PNG callback; unrelated to math rendering |
| P5 | Minor | `_looks_like_source_line()` line 312 | `"=" in raw and "==" not in raw and len <= 8` false-positives on prose like "The answer is x = 5"; causes spurious `IN_SOURCE_LIKE` transitions |

Evidence for P1: `ReasoningFlowEngine.__init__` line 1228 correctly initialises `_code_fence_buffer = []` in `__init__`; `ResponseFlowEngine` missed it.  
Evidence for P2: `flush()` has no `from agent.rich_output import ...`; the import in `process_line()` is function-local. `_flush_block_buf()` (called later in flush) has its own import but that doesn't help the earlier block at line 920.  
Evidence for P3: `grep -n "_commit_prose_line"` returns only the definition; no call site.

---

## Goals

1. InlineCodeFence (`§5.11.2`) renders correctly when ≥2 consecutive numbered lines appear in prose output.
2. `flush()` completes without `NameError` when the last line of a turn looks like source code.
3. `_commit_prose_line()` is wired into the prose path (or removed if redundant).
4. `_mount_math_image()` no longer calls `_flush_code_fence_buffer()`.
5. `_looks_like_source_line()` `=`-heuristic tightened to reduce false positives.

---

## Non-Goals

- Replacing the regex state machine with a hybrid AST approach (separate future spec).
- Changing InlineCodeFence visual design.
- Touching `ReasoningFlowEngine` beyond what P1 already fixed.
- Fixing any bugs in `StreamingBlockBuffer` (upstream in `agent/rich_output.py`).

---

## Design

### P1 — Move `_code_fence_buffer` to `__init__`

Remove from `_write_prose()` body, add to `ResponseFlowEngine.__init__` after `_prose_callback`:

```python
self._code_fence_buffer: list[str] = []  # §5.11.2 InlineCodeFence buffer
```

### P2 — Add import to `flush()`

Add at top of `flush()` body (or inline before use):

```python
from agent.rich_output import apply_block_line, apply_inline_markdown
```

### P3 — Wire `_commit_prose_line()` into prose path

Phase 5 of `process_line()` currently calls:
```python
if not self._write_prose_inline_emojis(rich_text, plain):
    self._write_prose(rich_text, plain)
```

Replace `_write_prose(rich_text, plain)` with `_commit_prose_line(inline_ansi, plain)` so numbered lines accumulate in the buffer. `_write_prose_inline_emojis` bypasses `_commit_prose_line` but that path also needs to flush the buffer first:

```python
# Phase 5
if not self._write_prose_inline_emojis(rich_text, plain):
    self._commit_prose_line(inline_ansi, plain)
else:
    # Emoji path bypasses _commit_prose_line; flush any pending numbered-line buffer
    self._flush_code_fence_buffer()
```

Also: `_commit_prose_line` must use `_write_prose` internally (not `_prose_log.write_with_source` directly) so the prose callback fires. Update `_commit_prose_line`:

```python
def _commit_prose_line(self, inline_ansi: str, plain: str) -> None:
    if _NUMBERED_LINE_RE.match(plain):
        self._code_fence_buffer.append(plain)
    else:
        self._flush_code_fence_buffer()
        self._write_prose(Text.from_ansi(_normalize_ansi_for_render(inline_ansi)), plain)
```

Also add an explicit `_flush_code_fence_buffer()` call in `flush()` before `_render_footnote_section()`. `_flush_block_buf()` does NOT call it, so the buffer would stay populated if a numbered-line block ends exactly at turn end without a following prose line.

### P4 — Remove stray call in `_mount_math_image()`

Delete line 1050:
```python
self._flush_code_fence_buffer()  # ← remove
```

### P5 — Tighten `=`-heuristic

Current:
```python
if "=" in raw and "==" not in raw and len(stripped.split()) <= 8:
    return True
```

Replace with a narrower check that requires the `=` to look like an assignment (no spaces around it, or typical code patterns):

```python
# Assignment-like only when the assignee is at line start:
# `x=1`, `foo_bar = value`, `KEY=val` — not "the value is x = 5"
if re.match(r'^\s*\w+\s*=\s*\S', raw) and "==" not in raw and len(stripped.split()) <= 6:
    return True
```

Using `re.match` (anchored to line start) means only lines where an identifier immediately leads into `=` trigger. Prose like "the value is x = 5" starts with prose words, so `\w+` would match "the" but `\s*=` expects `=` next, not " value" — no match.

---

## Design Decisions

**D1 — Wire `_commit_prose_line` rather than remove it**: the method is correct; only the call site was wrong. Removing it would mean inlining the numbered-line buffering logic into the already-complex `process_line()` body.

**D2 — Flush only in emoji-path else branch**: `_commit_prose_line` handles flushing internally when a non-numbered line arrives. A pre-flush before the emoji conditional would fire between every two numbered lines (because StreamingBlockBuffer introduces a one-line delay, making them arrive one at a time). Moving the flush to the else branch means it only fires when the emoji path is taken, which is correct: emoji lines are non-numbered, so the buffer should be drained before writing them.

**D3 — Tighten `=`-heuristic rather than remove it**: the heuristic catches real patterns like `KEY=val` shell assignments. A pure removal would regress unfenced shell snippet detection.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/response_flow.py` — P1/P2/P3/P4/P5 fixes

**Test files:**
- `tests/tui/test_response_flow_parser.py` — new file, all parser-hardening tests

---

## Implementation Plan

**Step 1 — P1: Move `_code_fence_buffer` to `__init__`**  
In `ResponseFlowEngine.__init__`, add `self._code_fence_buffer: list[str] = []` after `_prose_callback` initialization. Remove the same line from `_write_prose()` body.

**Step 2 — P2: Add import to `flush()`**  
Add `from agent.rich_output import apply_block_line, apply_inline_markdown` at the top of `flush()` body (before first use).

**Step 3 — P3: Wire `_commit_prose_line()` into prose path**  
Update Phase 5 of `process_line()` as described in Design. Update `_commit_prose_line()` to call `_write_prose()` internally. Verify `flush()` already calls `_flush_code_fence_buffer()` (via `_flush_block_buf` → it does not; add explicit call before `_render_footnote_section()`).

**Step 4 — P4: Remove stray `_flush_code_fence_buffer()` from `_mount_math_image()`**  
Delete the call at line 1050.

**Step 5 — P5: Tighten `=`-heuristic in `_looks_like_source_line()`**  
Replace with narrower regex as specified in Design.

**Step 6 — Tests**  
Write `tests/tui/test_response_flow_parser.py` covering all issues (see Test Plan).

---

## Test Plan

| Step | Tests | Focus |
|------|-------|-------|
| 1 (P1) | 3 | `_code_fence_buffer` starts as `[]`; `_write_prose()` does NOT reset it; buffer survives two consecutive prose writes |
| 2 (P2) | 2 | `flush()` completes without error when `_pending_source_line` is set; correct prose written to log |
| 3 (P3) | 6 | Single numbered line → plain prose; two numbered lines → InlineCodeFence mounted; three numbered lines → InlineCodeFence; numbered lines followed by prose → fence flushed before prose written; emoji path flushes buffer first; `flush()` flushes open buffer |
| 4 (P4) | 1 | `_mount_math_image()` does not call `_flush_code_fence_buffer()` |
| 5 (P5) | 5 | `x=1` → source; `KEY=val` → source; `foo = bar()` → source; `"the value is x = 5"` → NOT source (starts with prose word "the"); `"the cost was set to low"` → NOT source (starts with "the") |

**Total: 17 tests**

Integration scenario: feed a sequence of lines `["Some prose", "  1 | def foo():", "  2 |     pass", "More prose"]` into a real `ResponseFlowEngine` mock; verify InlineCodeFence is mounted and prose lines appear in `_prose_log`.

---

## Error Conditions

| Scenario | Handling |
|----------|----------|
| `_mount_nonprose_block()` raises during InlineCodeFence mount | Already handled in `_flush_code_fence_buffer()` — falls back to plain prose writes |
| `_pending_source_line` set at flush with `apply_block_line` returning `None` | `None` check exists at line 916; safe |
| `_code_fence_buffer` has 1 line at flush | `_flush_code_fence_buffer()` writes it as plain prose (existing logic) |

---

## Backward Compatibility

All fixes are bug corrections. No behavior changes for callers. `InlineCodeFence` was previously unreachable; making it reachable is a net-new feature restore, not a breaking change.

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| P5 heuristic change breaks source detection for real snippets | Low | Medium | 5 targeted tests covering both true and false positive cases; revert if regressions appear |
| `_commit_prose_line` wiring changes prose ordering | Low | Low | Integration scenario test validates ordering |
| `flush()` import addition has no effect (Python caches) | None | None | Import is explicit binding in local scope; guaranteed to work |

---

## Interaction with Other Specs

**Depends in:**
- `fix/mermaid-parser` (commit cc3b75be) — implemented `_try_render_mermaid_async()`, `_on_mermaid_rendered()`, and `_complete_skin_vars` storage in `StreamingCodeBlock`. P4 (removing stray `_flush_code_fence_buffer()` from `_mount_math_image()`) is adjacent to the same async image-mount path fixed in that commit.

**Depends out:**
- None — no downstream spec currently relies on InlineCodeFence behavior.
