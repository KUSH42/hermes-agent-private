# Composer smell refactors Spec

**Status:** DRAFT
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Composer audit S1-S5; plus LOW polish
**Test file:** `tests/tui/test_composer_smell_refactors.py`
**Estimated tests:** 4

---

## Summary

Five MED-severity smells in `hermes_cli/tui/input/` are polish items: extract six-fold duplicated `status_ghost_suggestion` propagation; remove dead `_cancel_dym_timer` shadow method; fix narrow-width placeholder advertising a non-existent `?` binding; replace test-scaffolding-leak `getattr` in `_apply_assist`; enforce `_handling_file_drop` invariant via test. No behavior change.

---

## CR-1 — Extract `_propagate_ghost_status` helper

### Problem
`hermes_cli/tui/input/widget.py:413-461`. Six near-identical try/except blocks around `app.status_ghost_suggestion = ...` in `_resolve_assist`.

### Fix
Extract `def _propagate_ghost_status(self, active: bool) -> None:` with the single try/except + log pattern. Replace each call site.

### Tests
- `test_propagate_ghost_status_swallows_attribute_error`

---

## CR-2 — Delete duplicate `_cancel_dym_timer`

### Problem
`widget.py:273-277` and `_autocomplete.py:210-218` both define `_cancel_dym_timer`. The autocomplete-mixin version wins via MRO; widget.py version is dead.

### Fix
Delete `widget.py:273-277`.

### Tests
- AST gate: only one definition exists.

---

## CR-3 — Fix narrow-width placeholder

### Problem
`widget.py:340-343` under 60 cols: `"Type a message  ·  ? for help"`. No `?` binding in `HermesInput.BINDINGS`.

### Fix
Either:
(a) Add a `?` binding that dispatches to the help overlay.
(b) Change narrow placeholder to remove `?` reference; say `"Type a message"`.

Prefer (a) if a help overlay/action exists; else (b).

### Tests
- `test_narrow_placeholder_no_dead_binding_advertised`

---

## CR-4 — Replace `getattr` test-scaffolding in `_apply_assist`

### Problem
`_history.py:61-73`. `getattr(widget, "_resolve_assist", None)` only exists to accommodate test stubs.

### Fix
Direct `self._resolve_assist(...)`. Update tests to provide a proper subclass instead of attribute-stubbed mocks.

### Tests
- `test_apply_assist_calls_resolver_directly` (production)
- `test_apply_assist_subclass_stub_works` (test pattern documentation)

---

## CR-5 — Enforce `_handling_file_drop` invariant

### Problem
`widget.py:186-189` comment claims "no `watch_*` method on HermesInput calls `load_text()`; if one ever does, it must guard". No invariant test.

### Fix
Add gate to `tests/tui/test_invariants.py`: AST-scan `HermesInput` class methods named `watch_*`; assert none call `load_text` directly.

### Tests
- Gate test.

---

## Implementation order
Any order. All small, isolated.

## Test file layout
```python
# tests/tui/test_composer_smell_refactors.py
class TestCR1: ... # 1
class TestCR2: ... # 1 (AST)
class TestCR3: ... # 1
class TestCR4: ... # 2
# Total: 5 (CR-5 lives in test_invariants.py)
```
