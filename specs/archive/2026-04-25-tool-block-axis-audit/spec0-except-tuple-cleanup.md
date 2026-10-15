# Tool Block — Except Tuple Cleanup Spec (spec0)

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit L7 (extracted from former spec6)
**Test file:** `tests/tui/test_except_tuple_cleanup.py`
**Estimated tests:** 3

---

## Summary

Pure-cleanup warmup spec. No runtime behavior change. Drops the redundant narrow exception types from the lone `except (LookupError, ValueError, TypeError, Exception):` site in the tool-block render path: `Exception` already covers the narrow types (it is their supertype), so the tuple form only suggests precision the catch does not have. Python catches by isinstance against any tuple member; with `Exception` in the tuple the other names are dominated and removable.

Extracted from former spec6 so this cleanup ships first as a zero-risk warmup PR. AB-A and AB-B (axis-bus work) remain in spec6 and ship last.

---

## Scope

A single grep against `feat/textual-migration` HEAD (verified 2026-04-25) finds exactly one match:

```
$ rg -n "except \(LookupError, ValueError, TypeError, Exception\)" hermes_cli/tui/
hermes_cli/tui/tool_blocks/_header.py:43
```

This spec covers that one site only. Implementer must re-run the grep on their branch before editing; if zero matches, abort and do not open a PR. If more than one match, stop and re-scope.

The former spec6 also named two other sites; both turned out to already be plain `except Exception:` or unrelated mechanisms. Out of scope.

---

## EC-1 — Drop narrow types from `_resolve_max_header_gap`

### Problem

Current state of `hermes_cli/tui/tool_blocks/_header.py` lines 35-52 (verified verbatim 2026-04-25; constant declaration at line 35, function definition starts at line 38):

```python
MAX_HEADER_GAP_CELLS_FALLBACK = 8


def _resolve_max_header_gap(widget) -> int:
    try:
        v = widget.app.get_css_variables().get("tool-header-max-gap")
        if v is not None:
            return max(0, int(v))
    except (LookupError, ValueError, TypeError, Exception):
        # Three known failure modes, all recovered by falling back to the constant:
        #   1. NoActiveAppError / LookupError — widget.app accessed pre-mount, before
        #      the App ContextVar is set. NoActiveAppError lives at the private
        #      textual._context.NoActiveAppError, so we catch the base Exception
        #      rather than import a private symbol.
        #   2. ValueError — skin var present but not coercible to int (e.g. "garbage").
        #   3. TypeError — skin var resolves to a non-stringable object.
        pass
    return MAX_HEADER_GAP_CELLS_FALLBACK
```

`Exception` is the supertype of `LookupError`, `ValueError`, and `TypeError`; the tuple form does not narrow. The body is a lone `pass` and the fallback `return` lives at function scope (line 52, after the try/except block).

The existing comment block (lines 44-50) is correct and should be preserved verbatim — note that it explicitly addresses `NoActiveAppError`, justifies catching `Exception` because that exception lives at the private path `textual._context.NoActiveAppError`, and lists the three failure modes. `NoActiveAppError`'s MRO is `(NoActiveAppError, RuntimeError, Exception, BaseException, object)` — it does *not* subclass `LookupError`, which is exactly why the broad catch is needed.

The file has no module-level `_log`, no `import logging`. Both must be added.

### Fix

Three concrete edits to `_header.py`:

1. **Add logging imports.** Place `import logging` alphabetically before `import time` (line 4) in the existing stdlib import group. Place the `_log` declaration immediately above `MIN_LABEL_CELLS = 12` (current line 32) so it sits at the top of the module-level constants block, after all imports:
   ```python
   # near line 4 (stdlib imports):
   import logging
   import time
   from typing import Any
   # ... existing third-party + project imports unchanged ...

   # at the top of the module-level constants block (above current line 32):
   _log = logging.getLogger(__name__)

   MIN_LABEL_CELLS = 12

   # VN-2 fallback for tool-header label→stats gap when skin var unavailable.
   MAX_HEADER_GAP_CELLS_FALLBACK = 8
   ```

2. **Replace the 4-tuple with `except Exception:`.** Line 43:
   ```python
   except (LookupError, ValueError, TypeError, Exception):
   ```
   becomes:
   ```python
   except Exception:
   ```

3. **Replace the lone `pass` (line 51) with a `_log.debug` call.** The existing comment block (lines 44-50) stays exactly as-is. The `return MAX_HEADER_GAP_CELLS_FALLBACK` at line 52 stays exactly as-is — it is at function scope and is not part of the except body.

After all three edits, the function reads:

```python
def _resolve_max_header_gap(widget) -> int:
    try:
        v = widget.app.get_css_variables().get("tool-header-max-gap")
        if v is not None:
            return max(0, int(v))
    except Exception:
        # Three known failure modes, all recovered by falling back to the constant:
        #   1. NoActiveAppError / LookupError — widget.app accessed pre-mount, before
        #      the App ContextVar is set. NoActiveAppError lives at the private
        #      textual._context.NoActiveAppError, so we catch the base Exception
        #      rather than import a private symbol.
        #   2. ValueError — skin var present but not coercible to int (e.g. "garbage").
        #   3. TypeError — skin var resolves to a non-stringable object.
        _log.debug("max-header-gap resolve failed; using fallback", exc_info=True)
    return MAX_HEADER_GAP_CELLS_FALLBACK
```

The lone `pass` is *replaced* (not appended to) by `_log.debug`. The except-body must remain a single statement so the function shape — try → except (single statement) → fallback return — is unchanged.

### Behavior

| Aspect | Before | After |
| --- | --- | --- |
| Exceptions caught at runtime | Anything subclassing `Exception` | Anything subclassing `Exception` (identical) |
| Source-level type list | `(LookupError, ValueError, TypeError, Exception)` | `Exception` |
| Comment block | present | present (verbatim copy) |
| Logging | none | `_log.debug` with traceback (silent at default WARNING level) |
| Fallback return value | `MAX_HEADER_GAP_CELLS_FALLBACK` (= 8) | `MAX_HEADER_GAP_CELLS_FALLBACK` (= 8) |
| Public API | unchanged | unchanged |

Zero behavior change at INFO/WARNING/ERROR log levels. At DEBUG level, one new line may appear when the fallback fires.

### Tests (3)

All in `tests/tui/test_except_tuple_cleanup.py::TestResolveMaxHeaderGap`. Targeted unit tests against `_resolve_max_header_gap` only. No Pilot, no full-app harness.

```python
from unittest.mock import MagicMock, PropertyMock  # PropertyMock used only by test 1
from hermes_cli.tui.tool_blocks._header import _resolve_max_header_gap, MAX_HEADER_GAP_CELLS_FALLBACK
```

**Important — `MagicMock` does not raise on attribute access by default.** A bare `MagicMock().app` returns a child mock, not an exception. Tests that need `.app` to raise must use `PropertyMock(side_effect=...)` patched onto `type(mock)` (per the existing memory note `feedback_textual_property_mock.md` for this codebase). Tests that need a chained call to return a specific value must wire the chain via `.return_value` chains, not lambda-substitution on a single mock node.

- `test_resolve_max_header_gap_recovers_from_no_active_app` — set up a widget mock whose `.app` *property* raises `RuntimeError` when accessed. (`RuntimeError` was chosen because `NoActiveAppError` subclasses it and lives at a private path; using `RuntimeError` keeps the test free of private Textual imports while exercising the broad-catch regression guard.):
  ```python
  widget = MagicMock()
  type(widget).app = PropertyMock(side_effect=RuntimeError("no active app"))
  assert _resolve_max_header_gap(widget) == MAX_HEADER_GAP_CELLS_FALLBACK
  ```
  Regression guard for failure-mode 1 (widget.app accessed pre-mount).

- `test_resolve_max_header_gap_recovers_from_garbage_value` — wire the chained call so `widget.app.get_css_variables()` returns a dict-like whose `.get("tool-header-max-gap")` returns `"garbage"`:
  ```python
  widget = MagicMock()
  widget.app.get_css_variables.return_value = {"tool-header-max-gap": "garbage"}
  assert _resolve_max_header_gap(widget) == MAX_HEADER_GAP_CELLS_FALLBACK
  ```
  `int("garbage")` raises `ValueError` inside the try; the broad catch recovers. Regression guard for failure-mode 2. The dict here is a real dict (not a mock-of-dict), so `.get(...)` returns `"garbage"` exactly. Failure-mode 3 (`TypeError` from `int(non_stringable)`) is handled by the same broad catch; an explicit test for it would duplicate the proof — out of scope for these 3 tests.

- `test_resolve_max_header_gap_returns_int_value` — same chain wiring as test 2 but with the value `"12"`:
  ```python
  widget = MagicMock()
  widget.app.get_css_variables.return_value = {"tool-header-max-gap": "12"}
  assert _resolve_max_header_gap(widget) == 12
  ```
  Happy-path guard against accidentally collapsing the success path into the except branch during the cleanup edit.

Each test is ≤8 lines. No fixtures required beyond `unittest.mock.{MagicMock, PropertyMock}`.

### Out of scope

- Auditing other `except (..., Exception)` tuples elsewhere in the codebase. Mech-sweep B has already removed the obvious dead exception sites; a wider sweep belongs in a follow-up if maintainers want one.
- Replacing the bare exception swallow with stronger recovery (e.g. caching the failure to avoid re-raising every paint).
- Touching the other two sites named in former spec6 — they are already plain `except Exception:` or unrelated mechanisms.

---

## Implementation order

Single phase — three edits in one file + one new test file. Land as one commit on a worktree branched from `feat/textual-migration`.

---

## Test file layout

```python
# tests/tui/test_except_tuple_cleanup.py

class TestResolveMaxHeaderGap:
    def test_resolve_max_header_gap_recovers_from_no_active_app(self): ...
    def test_resolve_max_header_gap_recovers_from_garbage_value(self): ...
    def test_resolve_max_header_gap_returns_int_value(self): ...
# Total: 3 tests
```

---

## Risks & rollback

- **Risk:** negligible. Runtime catch is unchanged (Python catches by isinstance against any tuple member; `Exception` already dominates). Only the source-level type list, a debug-only log line, and one new module-level logger registration are different.
- **Rollback:** revert the single commit. No state migration, no data shape change, no skin/CSS impact.
- **Interaction with later specs:** none. spec1–spec6 do not touch `_resolve_max_header_gap`.
