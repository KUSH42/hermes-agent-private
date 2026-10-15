# Tool-block v3.7 micro-drift fixups Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Tool-block drift report DRIFT-LOW-1, DRIFT-LOW-2
**Test file:** `tests/tui/test_tool_block_v37_drift.py`
**Estimated tests:** 3

---

## Summary

Two LOW-severity drifts between the v3.7 concept doc and code, both in the error-category surface. Both are value-correction fixes (concept doc says uppercase chip label; comment lists wrong exception). Neither adds new clauses or bumps the concept version — they correct existing clause conformance. Permitted under the concept-doc freeze as factual corrections to existing clauses.

---

## TBD-1 — `TIMEOUT` chip casing

### Problem

`hermes_cli/tui/services/error_taxonomy.py:17` (verified) defines `TIMEOUT = "timeout"` (lowercase value). `hermes_cli/tui/tool_blocks/_header.py:629` (verified) returns `cat.value` without case transformation. The rendered chip therefore shows `"timeout"`. Concept doc §"Error category taxonomy" table row says the TIMEOUT chip is uppercase `TIMEOUT`. All other POSIX-style categories already use uppercase values: `ENOENT`, `EACCES`, `ENOTDIR`, `EINVAL`, `ENETUNREACH`.

### Fix

Apply fix (a): change `error_taxonomy.py:17` from `TIMEOUT = "timeout"` to `TIMEOUT = "TIMEOUT"`.

Rationale: fix (a) keeps a single source of truth and matches the enum-value-is-display-label contract of every sibling category. Fix (b) (upper-casing at the render site in `_header.py:629`) would leave the stored value inconsistent with the concept.

**Co-dependent change (same commit):** `hermes_cli/tui/tool_blocks/_header.py:94` has `"timeout": "→ Retry"` in `_REMEDIATION_BY_CATEGORY`. This dict is keyed by `ErrorCategory.value` strings (see comment at line 91). Changing the enum value makes the existing `"timeout"` key a dead entry. Change it to `"TIMEOUT": "→ Retry"`.

**Sites that do NOT need updating:** `tool_result_parse.py` uses the string `"timeout"` as a separate `error_kind` token (lines 374, 377, 379, 383, 421, 433, 434, 507, 519, 521, 823, 826, 993, 1138) and in a `CHIP_META` lookup dict (line 1138). These are independent of `ErrorCategory.value` — `error_kind` is assigned directly from tool-call context strings, not from the enum. They must NOT be changed.

### Tests

**`test_timeout_chip_uppercase`**

Setup: construct a mock `ViewState` with `error_category = ErrorCategory.TIMEOUT`. Call `ToolHeader._error_category_text()` (or inspect `ErrorCategory.TIMEOUT.value` directly).

Assertions:
- `ErrorCategory.TIMEOUT.value == "TIMEOUT"` (enum value is uppercase)
- `ToolHeader._error_category_text()` returns `"TIMEOUT"` when `_view_state.error_category` is `ErrorCategory.TIMEOUT`

**`test_other_posix_chips_uppercase_unchanged`** (regression)

Verifies that the five previously-correct categories are unaffected by the enum change.

Assertions: for each of `ErrorCategory.ENOENT`, `ErrorCategory.EACCES`, `ErrorCategory.ENOTDIR`, `ErrorCategory.EINVAL`, `ErrorCategory.ENETUNREACH`, assert `.value == cat.name` (i.e., the value string equals the enum member name, confirming uppercase). The test must assert all five explicitly, not via a loop that could silently skip on import error.

---

## TBD-2 — `ENETUNREACH` remediation hint

### Problem

`hermes_cli/tui/tool_blocks/_header.py:92-101` (verified) — `_REMEDIATION_BY_CATEGORY` has no `"ENETUNREACH"` key. Line 100 (verified) reads:

```python
# "error" (UNKNOWN), "ENETUNREACH", "runtime" — no hint
```

Concept doc §"Error category taxonomy" table column says `[r]etry` for ENETUNREACH. `tool_result_parse.py:134` (verified) correctly maps `_EC.ENETUNREACH: frozenset({"retry"})` in `_RECOVERY_BY_CATEGORY`, confirming retry is the intended action. The collapsed-header chip therefore silently omits the remediation hint for ENETUNREACH.

### Fix

In `_header.py:92-101`:

1. Add `"ENETUNREACH": "→ Retry",  # il-glyph-exempt: pre-DSR literal` to `_REMEDIATION_BY_CATEGORY`. Insert after the existing `"ENOTDIR"` entry (the dict is not sorted; insert adjacent to sibling POSIX categories).
2. Update line 100 to remove `"ENETUNREACH"` from the "no hint" comment. The updated comment should read:
   ```python
   # "error" (UNKNOWN), "runtime" — no hint
   ```
   (Leave `"UNKNOWN"` and `"runtime"` in the comment; they legitimately have no hint.)

### Tests

**`test_enetunreach_has_remediation_hint`**

Setup: call `_REMEDIATION_BY_CATEGORY.get("ENETUNREACH")` directly (import from `hermes_cli.tui.tool_blocks._header`).

Assertions:
- The returned value is not `None`
- The returned value contains `"Retry"` (case-insensitive match acceptable; exact string is `"→ Retry"`)

---

## Implementation order

1. TBD-1 (`error_taxonomy.py:17` + `_header.py:94`) and TBD-2 (`_header.py:92-101`) are independent; either first, single commit acceptable.
2. Run `tests/tui/test_tool_block_v37_drift.py` and `tests/tui/test_invariants.py` before merging.

## Test file layout

```python
# tests/tui/test_tool_block_v37_drift.py
class TestTBD1:  # 2 tests
    def test_timeout_chip_uppercase(self): ...
    def test_other_posix_chips_uppercase_unchanged(self): ...

class TestTBD2:  # 1 test
    def test_enetunreach_has_remediation_hint(self): ...

# Total: 3
```

## Concept-doc freeze impact

Both fixes correct existing clause conformance (wrong value, missing dict entry) rather than adding new clauses or surfaces. This falls within the freeze-permitted class of factual corrections to existing clauses — not "typo fixes" in the literal sense, but value-correction fixes that bring the code in line with what the frozen clause already says. No version bump. No new clauses. Convergence clock continues from 2026-05-16.
