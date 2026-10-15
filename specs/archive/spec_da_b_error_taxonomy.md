# Spec DA-B — Error taxonomy unification (v3.7 closure)

Status: **IMPLEMENTED**
Owner: tool blocks / services
Audit issues: C6, H27, M14

## Problem

Concept v3.7 closed the error taxonomy on a 10-category set (`ENOENT`, `EACCES`,
`ENOTDIR`, `EINVAL`, `ENETUNREACH`, `TIMEOUT`, `SIGNAL`, `USAGE`, `RUNTIME`,
`UNKNOWN`) defined in `services/error_taxonomy.py`. All member **names** are
uppercase; some members have lowercase `.value` strings (`SIGNAL.value="signal"`,
`USAGE.value="usage"`, `RUNTIME.value="runtime"`, `UNKNOWN.value="error"`). All
dict re-keying in this spec uses enum **instances** as keys, not `.value` strings.

Three consumer surfaces are broken:

- `tool_result_parse.py:1136-1144` — `_ERROR_DISPLAY` keyed on legacy lowercase
  shorthand `timeout/exit/signal/auth/network/parse`; never bridged through
  `classify_error`. Result: `ENOTDIR`, `EINVAL`, `ENETUNREACH`, `USAGE`,
  `RUNTIME` silently fall back to `"network"` at L1155/1169 → wrong icon and
  remediation in renderer.
- `tool_blocks/_header.py:91-102` — `_REMEDIATION_BY_CATEGORY` mixes uppercase
  enum values (`EACCES`, `TIMEOUT`, `EINVAL`, `ENOENT`, `ENOTDIR`, `ENETUNREACH`)
  with lowercase shorthands (`usage`, `signal`) — the lowercase keys never match
  the `ErrorCategory` enum values, so `USAGE` and `SIGNAL` categories produce no
  remediation text.
- `tool_result_parse.py:1196-1209` — `parse()` silently routes unknown category
  to `generic_result_v4`; logs at `_log.debug` only, invisible in production.

## Type migration prerequisite

`ToolComplete.error_kind` is currently typed as `str | None` (line ~207 in
`tool_result_parse.py`). Before AC#1 can be enforced, the field type must be
changed to `ErrorCategory | None`. This is a prerequisite step, not optional.

## Acceptance criteria

1. **`ToolComplete.error_kind` field migrated** from `str | None` to
   `ErrorCategory | None`. All producers that assign a raw string are migrated to
   pass an `ErrorCategory` instance (or `None`) directly. External string inputs
   (e.g., from JSON deserialization) are converted via
   `ErrorCategory[raw.upper()]` with `KeyError` → `ErrorCategory.UNKNOWN` fallback.
   `classify_error(stderr, exit_code)` remains unchanged — it categorises
   unstructured error output, not string labels.
2. `_ERROR_DISPLAY` is re-keyed using `ErrorCategory` **instances** as dict keys
   (e.g., `{ErrorCategory.ENOENT: (...), ErrorCategory.SIGNAL: (...), ...}`);
   covers all 10 categories plus the `None` fallback. Remove the legacy lowercase
   string keys entirely.
3. `_REMEDIATION_BY_CATEGORY` is re-keyed using `ErrorCategory` **instances** as
   dict keys; covers all 10 categories. Remove the legacy string keys (both
   uppercase partial-set and lowercase `usage`/`signal` shorthands). `EACCES`
   entry text is `"Re-permission · retry"` (current value `"→ Approve & retry"`
   is updated).
4. `parse()` unknown-category path emits `_log.warning` (not `_log.debug`) and
   routes to a sentinel `unknown_result` renderer (must be **created** — does not
   currently exist) that surfaces the missing category string in dev builds.
5. New invariant gate `test_invariants.py::test_error_taxonomy_closure`:
   AST sweep of every dict literal whose declared name matches
   `_ERROR_*`, `_REMEDIATION_*`, `_RECOVERY_*` — flags any string-constant key
   (whether uppercase or lowercase) because after the migration all such dicts
   use `ErrorCategory` instances as keys, not strings.
6. A synthetic `ToolComplete(error_kind=cat)` for each of the 10 categories
   renders a distinct icon + remediation text in unit tests (no two categories
   produce identical output for both fields).

## Test plan

- `tests/tui/test_error_taxonomy_render.py` — parametrised over all 10 categories;
  asserts icon, remediation text, and renderer kind for each.
- `tests/tui/test_error_taxonomy_invariants.py` — the gate from AC#5 as a
  standalone test module (mirrors the invariant gate logic so it can be run
  without loading the full `test_invariants.py`).
- Snapshot test of rendered headers for `ENOTDIR`/`EINVAL`/`ENETUNREACH`/`USAGE`/
  `RUNTIME` (the previously silently-broken categories).

## Migration notes

Producers to audit:

1. `grep -rn "error_kind\s*=" hermes_cli/` — find all assignment sites; route
   raw string assignments through `classify_error`.
2. `grep -rn "ToolComplete(" hermes_cli/` — find instantiation sites that omit
   `error_kind`; verify `None` is intentional (tool completed successfully) or
   add the enum value.
3. Any JSON/dict deserialization path that receives `error_kind` as an external
   string (e.g., from protocol messages) must convert it via
   `ErrorCategory[raw.upper()]` with a `KeyError` fallback to `ErrorCategory.UNKNOWN`
   before construction. Do NOT use `classify_error` here — that function takes
   `(stderr, exit_code)` and categorises unstructured error output; it is not a
   string-label converter.
