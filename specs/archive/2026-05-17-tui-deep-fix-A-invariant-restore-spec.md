# Spec A — Invariant Restore + Error-Category Wiring

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** TB-1, TB-2, TB-30 (from `audit_2026_05_17_TUI_DEEP.md`)
**Test file:** `tests/tui/test_invariants.py` (existing) + `tests/tui/test_error_category_propagation.py` (new)
**Estimated tests:** ~18
**Owner paths touched:** `app.py`, `widgets/plan_panel.py`, `response_flow.py`, `services/tools.py`, `tool_result_parse.py`, `tool_blocks/_header.py`

---

## Summary

Three convergence-blocker fixes:

1. Restore green state of `tests/tui/test_invariants.py` — five RED gates currently fail (ILEX-3, ILSuperChain-1, ILRING-1, ILSTREAM-1/2). Per CLAUDE.md done-criterion (1) the tool-block 14-day convergence clock cannot start until green.
2. Delete the three permanently-skipped IL-7 tests (`TestIL7SetAxisOrdering`) whose axis was removed in Spec 38 A1 — the class has no valid invariant left to enforce and the test bodies contain only `pytest.skip(...)` calls. Per done-criterion (3) any skipped test on the owner paths blocks convergence.
3. Wire `classify_error` output into `ToolCallViewState.error_category` so the ER cell header stops rendering `"error"` (the literal `ErrorCategory.UNKNOWN.value`) for every failed tool call.

These three items are independent: (2) can be done alongside any of the others.

---

## TB-1 — Five invariant gates RED

### Problem

`pytest tests/tui/test_invariants.py` reports five failures. Each gate is described precisely below with its actual check semantics.

**ILEX-3** (`TestILEX3Gate`, `tests/tui/test_invariants.py:3690`)
- Gate checks: every function/lambda decorated with `@work(thread=True)` or passed to `run_worker(..., thread=True)` must have a top-level `try` block whose `except` handler contains `_log.exception`, `logger.exception`, or `raise` — OR the worker must be tagged `# il-w1: <rationale>` (≥8-char rationale) on the preceding line.
- The failing test is `test_ilex3_runs_against_real_codebase_and_passes()` (line 3733), which scans all files under `hermes_cli/tui/`. One or more `@work(thread=True)` workers are missing the required pattern.

**ILSuperChain-1** (`TestILSuperChain1`, `tests/tui/test_invariants.py:4634`)
- Gate checks: every `on_mount` and `on_unmount` method in any class subclassing `Widget`, `Screen`, `ModalScreen`, `App`, `Static`, `Vertical`, `Horizontal`, `Container`, `ScrollableContainer`, or `RichLog` must contain a `super()` call. Exemption: `# il-super-chain-1-exempt: <reason>` on the line immediately preceding the `def on_mount` / `def on_unmount` or the `class` statement.
- The failing test is `test_ilsuper_chain1_runs_against_real_codebase()` (line 4834).

**ILRING-1** (`TestILFLASH1.test_ilring_1_commit_chokepoints_update_dup_ring`, `tests/tui/test_invariants.py:4498`)
- Gate checks: each of `_commit_to_log` and `_commit_to_log_inline` in `response_flow.py` must contain one of `_dup_body_ring.append`, `_record_committed_prose`, or `_commit_with_ring` — OR the entire function must carry `# il-ring-exempt: <reason>`.

**ILSTREAM-1** (`TestILSTREAM1`, `tests/tui/test_invariants.py:5714`)
- Gate checks:
  - (A) Both `_commit_to_log` and `_commit_to_log_inline` each contain exactly one `self._commit_with_ring(...)` call.
  - (B) `self._last_prose_idx` is only mutated (Assign/AugAssign) inside the allowlist `{_commit_with_ring, _apply_write_to_log, _guard_cumulative_prefix, _reset_log_state, __init__, _init_fields}` or has `# il-stream-1-exempt` on the same or preceding line.

**ILSTREAM-2** (`TestILSTREAM2`, `tests/tui/test_invariants.py:5919`)
- Gate checks:
  - Every `_commit_to_log*` method must call `self._commit_with_ring(...)`.
  - Direct `self._dup_body_ring.append(...)` outside `_commit_with_ring` requires `# il-stream-2-exempt: <reason>` on the immediately preceding line.

### Fix

**Discovery step (mandatory first):** Run `pytest tests/tui/test_invariants.py::TestILEX3Gate::test_ilex3_runs_against_real_codebase_and_passes tests/tui/test_invariants.py::TestILSuperChain1::test_ilsuper_chain1_runs_against_real_codebase tests/tui/test_invariants.py::TestILFLASH1::test_ilring_1_commit_chokepoints_update_dup_ring tests/tui/test_invariants.py::TestILSTREAM1 tests/tui/test_invariants.py::TestILSTREAM2` and read the exact file:line from each assertion message. The fixes below are driven by those locations.

- **ILEX-3:** Find the worker(s) flagged by the gate. Add a top-level `try`/`except Exception` with `_log.exception(...)` handler around the worker body. If the worker genuinely cannot fail (e.g. a read-only query), add `# il-w1: <rationale>` (≥8 chars) on the line immediately preceding the `@work(thread=True)` decorator instead. Do not paper over real bugs with exempt tags.
- **ILSuperChain-1:** Find the class/method(s) flagged. Add `super().on_mount()` / `super().on_unmount()` at the start of the body. If super cannot be called (e.g., mixin with no lifecycle contract), add `# il-super-chain-1-exempt: <reason>` on the preceding line.
- **ILRING-1:** Find which of `_commit_to_log` / `_commit_to_log_inline` is missing the ring update. Add a `self._commit_with_ring(...)` call (preferred) or, if the function is intentionally ring-exempt, add `# il-ring-exempt: <reason>` on the line before the function definition.
- **ILSTREAM-1:** If part (A) fails: ensure each of `_commit_to_log` / `_commit_to_log_inline` calls `self._commit_with_ring(...)` exactly once. If part (B) fails: move the `self._last_prose_idx` assignment inside an allowlisted function or add `# il-stream-1-exempt` on the preceding line.
- **ILSTREAM-2:** For each flagged `_dup_body_ring.append(...)` outside `_commit_with_ring`, add `# il-stream-2-exempt: <reason>` on the immediately preceding line, or move the write inside `_commit_with_ring`.

### Tests (5)

These five gate tests exist in `test_invariants.py` and must transition from FAIL → PASS. No new tests required for this item.

---

## TB-30 — Three IL-7 tests permanently skipped

### Problem

`TestIL7SetAxisOrdering` (lines 832–849 of `test_invariants.py`) contains three methods, each consisting solely of a `pytest.skip(...)` call. The class docstring states: "Spec 38 A1 fully removed the streaming_kind_hint axis from production; this invariant no longer has anything to enforce." There is no test body — the skips are not scaffolding for future tests but permanent no-ops. Done-criterion (3) requires "no skipped or xfail-tagged tests on the owner paths' targeted-test list."

### Fix

Delete the entire `TestIL7SetAxisOrdering` class and its three methods from `tests/tui/test_invariants.py` (lines 832–849). Do not attempt to unskip or rewrite them — the axis they guarded no longer exists and there is nothing to test.

### Tests (3)

The three methods are removed. Their removal makes the skip count zero; no replacement tests are needed.

---

## TB-2 — `error_category` axis is declared but never written

### Problem

- `ToolCallViewState.error_category` is an axis field (`services/tools.py:141`) declared as `Any | None = None`.
- The ER cell header (`tool_blocks/_header.py:631–638`, method `_error_category_text`) reads `view_state.error_category`; if the value is not an `ErrorCategory` instance it falls through to `return ErrorCategory.UNKNOWN.value` which is the string `"error"`.
- `classify_error(stderr: str | None, exit_code: int | None) -> ErrorCategory` (`services/error_taxonomy.py:35`) is called only inside `inject_recovery_actions` (`tool_result_parse.py:163`), and the result is used only internally — never assigned to `view_state.error_category`.
- Result: every failed-tool ER header renders `"error"` (the `UNKNOWN` sentinel) regardless of the actual error category.

### Fix

In `services/tools.py`:

1. Add a module-level import (near other `error_taxonomy` imports or at the top of the imports block):
   ```python
   from hermes_cli.tui.services.error_taxonomy import classify_error as _classify_error
   ```

2. Inside the existing `if is_error and summary is not None:` block (lines 1423–1430), after `raw_tail` is computed (line 1424: `raw_tail: str = getattr(summary, "stderr_tail", "") or ""`), add:
   ```python
   _category = _classify_error(raw_tail or None, getattr(summary, "exit_code", None))
   set_axis(view, "error_category", _category)   # fires watcher fan-out
   ```
   Reference `raw_tail` (already computed) — do not re-join `summary.stderr_tail`.

Use `set_axis(view, "error_category", ...)` (the existing chokepoint at `services/tools.py:199`) — not a direct attribute write — so watcher fan-out fires.

`inject_recovery_actions` already calls `classify_error` internally; it will re-classify independently. If double-classification is a performance concern, lift the `classify_error` call out of `inject_recovery_actions` and pass the pre-computed value in — but this is optional and a follow-up if needed.

### Behavior table

| Tool result | `error_category` before | `error_category` after |
|---|---|---|
| Success | `None` | `None` (unchanged) |
| `FileNotFoundError` | `None` → renders `"error"` | `ErrorCategory.ENOENT` → renders `"ENOENT"` |
| `NotADirectoryError` | `None` → renders `"error"` | `ErrorCategory.ENOTDIR` → renders `"ENOTDIR"` |
| `TimeoutError` | `None` → renders `"error"` | `ErrorCategory.TIMEOUT` → renders `"TIMEOUT"` |
| Permission denied | `None` → renders `"error"` | `ErrorCategory.EACCES` → renders `"EACCES"` |
| Unclassified | `None` → renders `"error"` | `ErrorCategory.UNKNOWN` → renders `"error"` (correct sentinel) |

### Tests (10) — new file `tests/tui/test_error_category_propagation.py`

- `test_error_category_set_on_enoent` — simulate FileNotFoundError tool result (stderr matches ENOENT pattern); assert `view_state.error_category == ErrorCategory.ENOENT`.
- `test_error_category_set_on_enotdir`
- `test_error_category_set_on_einval`
- `test_error_category_set_on_timeout`
- `test_error_category_set_on_eacces`
- `test_error_category_unset_on_success` — successful tool result (is_error=False) leaves `error_category` as `None`.
- `test_error_category_chip_renders_taxonomy_bucket` — render ER header with `error_category=ErrorCategory.ENOENT`; assert `_error_category_text()` returns `"ENOENT"` (not `"error"`).
- `test_error_category_chip_unknown_renders_error_sentinel` — `error_category=ErrorCategory.UNKNOWN`; assert `_error_category_text()` returns `"error"`.
- `test_axis_bus_watcher_fires_on_error_category_change` — assign via `set_axis(view, "error_category", ErrorCategory.ENOENT)`; assert subscribed watcher invoked once.
- `test_error_category_none_when_not_error` — simulate a tool invocation with `is_error=False`; mock `_classify_error`; assert mock was never called and `view_state.error_category` remains `None`.

---

## Implementation Plan

1. **TB-30 (class deletion):** Delete `TestIL7SetAxisOrdering` class (lines 832–849) from `tests/tui/test_invariants.py`.
2. **TB-2:** Add `classify_error` call + `set_axis(view, "error_category", ...)` to the failure block in `services/tools.py` (~line 1423–1430). Write `tests/tui/test_error_category_propagation.py` (10 tests).
3. **TB-1 discovery:** Run the five gate tests; read assertion messages for exact file:line of each violation.
4. **TB-1 fixes:** Apply the targeted fix for each gate per the Fix section above.
5. **Verification:** Run `pytest tests/tui/test_invariants.py tests/tui/test_error_category_propagation.py`; both files must be all-green with zero skips.

## Files Changed

**Modified:**
- `tests/tui/test_invariants.py` — delete `TestIL7SetAxisOrdering` class; 5 gates transition FAIL → PASS (no new test code required for TB-1)
- `hermes_cli/tui/services/tools.py` — add module-level `classify_error` import + `set_axis` call at failure block (~line 1423)
- One or more of the following, per gate-violation locations discovered at step 3: `hermes_cli/tui/app.py`, `hermes_cli/tui/response_flow.py`, `hermes_cli/tui/widgets/plan_panel.py` (and/or other Widget subclasses under `hermes_cli/tui/`)

**New:**
- `tests/tui/test_error_category_propagation.py` — 10 tests for TB-2

## Test file layout

```python
# tests/tui/test_invariants.py  (existing — modified)
#   - TestIL7SetAxisOrdering class deleted (lines 832-849)
#   - Five gates transition FAIL → PASS via production fixes

# tests/tui/test_error_category_propagation.py  (new)
class TestClassifyErrorPropagation: ...   # 6 tests (enoent/enotdir/einval/timeout/eacces/success)
class TestERHeaderChipRendering: ...       # 2 tests (taxonomy bucket + unknown sentinel)
class TestAxisBusFanout: ...               # 2 tests (watcher fires + classify_error not called on success)
# Total: 10 new + 5 existing gates flipped + 3 existing tests deleted = 18 in scope
```
