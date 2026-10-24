# Input — Rev-Search Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** RSR-1 (MED), RSR-2..5 (LOW) — rev-search audit 2026-05-18
**Test file:** `tests/tui/test_rev_search_cleanup.py`
**Estimated tests:** 9

---

## Summary

Five issues found during the rev-search audit. One medium (stale placeholder count during
query edit due to reactive write ordering), three low-severity cleanups (dead `_rev_idx`
field, `_rev_match_positions` stored as instance attr, four fields absent from `__init__`),
and one performance nit (double `_refresh_placeholder()` per keystroke). All fixes are
confined to `input/_history.py` and `input/widget.py`.

---

## RSR-1 — Stale placeholder count on query edit

### Problem

`update_suggestion()` (`_history.py:553-562`) writes the `_rev_query` reactive **before**
resetting `_rev_match_idx` and `_rev_total_matches`:

```python
# _history.py:553-562 — CURRENT (broken order)
if self._rev_mode:
    self._rev_query = self.text          # ← reactive write fires watch immediately
    if "\n" in self._rev_query:
        self._exit_rev_mode(accept=False)
        return
    self._rev_match_idx = len(self._history)   # ← reset happens AFTER watch fired
    self._rev_search_find(direction=-1)
    return
```

`watch__rev_query` (`widget.py:1128`) fires `_refresh_placeholder()` the moment `_rev_query`
is assigned. At that point `_rev_match_idx` still holds the **previous** match position and
`_rev_total_matches` still holds the **previous** count. The placeholder momentarily shows
the stale `(1/3)` counter for the new query string before `_rev_search_find` corrects it.

### Fix

Reset both counter fields **before** writing `_rev_query` so the watch fires with clean
state:

```python
# _history.py:553-562 — FIXED order
if self._rev_mode:
    # RSR-1: reset counters before reactive write so watch__rev_query sees clean state
    self._rev_match_idx = len(self._history)
    self._rev_total_matches = 0
    self._rev_query = self.text          # watch fires here; _refresh_placeholder sees 0
    if "\n" in self._rev_query:
        self._exit_rev_mode(accept=False)
        return
    self._rev_search_find(direction=-1)  # sets real count, calls _refresh_placeholder again
    return
```

When the watch fires (at the `_rev_query =` assignment):
- `_rev_total_matches = 0` → `rev_total > 0` is False → placeholder shows no counter
- `_rev_match_idx = len(history)` is a reset sentinel (≥ len); irrelevant since `rev_total > 0` already short-circuits

`_rev_search_find` then computes the real count and calls `_refresh_placeholder()` with
correct values. Net: placeholder jumps from old-query counter → bare query → correct new
counter (two renders, neither misleading).

### Behavior table

| Trigger | `_rev_match_idx` at watch | `_rev_total_matches` at watch | Placeholder seen transiently |
|---------|--------------------------|-------------------------------|------------------------------|
| Before fix | old position (stale) | old count (stale) | `(1/3)` for new query — wrong |
| After fix | `len(history)` (reset) | `0` (reset) | bare `reverse-i-search: q_` — correct |

### Tests (3)

- `test_no_stale_count_on_query_change` — mocks `_refresh_placeholder`, captures
  `_rev_match_idx` + `_rev_total_matches` at the moment it is first called; asserts both
  are at their reset values (idx ≥ len(history), total == 0)
- `test_correct_count_after_search_completes` — after full `update_suggestion()` cycle,
  placeholder reflects the real match count from `_rev_search_find`
- `test_reset_order_precedes_reactive_write` — source gate: `inspect.getsource` of
  `update_suggestion`, asserts `_rev_match_idx = len(self._history)` appears before
  `self._rev_query = self.text` in the `_rev_mode` branch

---

## RSR-2 — `_rev_idx` dead code

### Problem

`_rev_idx` is initialized, set on rev-search entry, and reset on exit, but **never read**
anywhere in the codebase. It is a vestigial field from an earlier design that predated
`_rev_match_idx`.

Locations:
- `widget.py:184` — `self._rev_idx: int = -1` in `__init__`
- `_history.py:280` — `self._rev_idx = len(self._history)` on entry
- `_history.py:380` — `self._rev_idx = -1` on exit

### Fix

Delete all three sites. No callers or tests reference `_rev_idx`.

```python
# widget.py:184 — DELETE this line:
self._rev_idx: int = -1

# _history.py:280 — DELETE this line:
self._rev_idx = len(self._history)

# _history.py:380 — DELETE this line:
self._rev_idx = -1
```

### Tests (2)

- `test_rev_idx_absent_from_init` — `HermesInput.__init__` via `_FakeInput`; asserts
  `hasattr(widget, "_rev_idx")` is False
- `test_rev_idx_absent_after_rev_search_cycle` — enter + exit rev-search on `_FakeInput`;
  asserts `_rev_idx` never appears on the instance

---

## RSR-3 — `_rev_match_positions` stored as instance attribute

### Problem

`_rev_apply_match()` (`_history.py:343-344`) stores a list on `self` that is consumed only
four lines later in the same method and never accessed externally:

```python
# _history.py:343-344 — CURRENT
match_positions = [i for i, e in enumerate(hist) if query in e] if query else list(range(len(hist)))
self._rev_match_positions: list[int] = match_positions  # ← stored but never read again
```

This silently accumulates a stale list on every search cycle, polluting the instance
namespace.

### Fix

Use a local variable:

```python
# _history.py:343-344 — FIXED
match_positions: list[int] = (
    [i for i, e in enumerate(hist) if query in e] if query else list(range(len(hist)))
)
# No self._rev_match_positions assignment
```

### Tests (1)

- `test_rev_match_positions_not_on_instance` — call `_rev_apply_match()` on a `_FakeInput`
  with a populated history; assert `hasattr(widget, "_rev_match_positions")` is False

---

## RSR-4 — Rev-search state fields absent from `__init__`

### Problem

Four rev-search fields are created ad-hoc at first use but never initialized in
`HermesInput.__init__`. All callers guard with `getattr(self, ..., fallback)`, which masks
the inconsistency:

| Field | First created at | Guard used |
|-------|-----------------|------------|
| `_rev_saved_value` | `_history.py:277` | `getattr(self, "_rev_saved_value", "")` in `_exit_rev_mode:368` |
| `_rev_match_idx` | `_history.py:281` | `getattr(self, "_rev_match_idx", -1)` in `_exit_rev_mode:370` and `hasattr` in `_rev_search_find:458` |
| `_rev_total_matches` | `_history.py:282` | `getattr(self, "_rev_total_matches", 0)` in `widget.py:_refresh_placeholder:370` |

`_rev_mode` and the reactive `_rev_query` **are** initialized (`widget.py:183`, `219`).
These three fields should be too.

After RSR-3, `_rev_match_positions` becomes local so it is excluded.

### Fix

Add to `HermesInput.__init__` immediately after `_rev_mode` (widget.py:183):

```python
self._rev_mode: bool = False
# RSR-4: initialize all rev-search counter fields at construction
self._rev_saved_value: str = ""
self._rev_match_idx: int = -1
self._rev_total_matches: int = 0
```

Remove the `getattr` guards at the three call sites and replace with direct attribute
reads. The `hasattr` guard in `_rev_search_find:458` becomes a simple early-return:

```python
# _history.py:458-459 — BEFORE
if not hasattr(self, "_rev_match_idx"):
    self._rev_match_idx: int = len(self._history)

# AFTER (guard removed; field always present)
# (no replacement needed; field is already initialised)
```

### Tests (2)

- `test_rev_search_fields_in_init` — `_FakeInput()` (no `action_rev_search` called);
  asserts `_rev_saved_value == ""`, `_rev_match_idx == -1`, `_rev_total_matches == 0`
- `test_rev_search_getattr_guards_removed` — source gate: `inspect.getsource` of
  `_exit_rev_mode`; asserts `getattr(self, "_rev_match_idx"` does **not** appear;
  asserts `getattr(self, "_rev_total_matches"` does **not** appear

---

## RSR-5 — Double `_refresh_placeholder()` per keystroke

### Problem

`watch__rev_query` (`widget.py:1128-1130`) calls `_refresh_placeholder()` whenever
`_rev_query` changes. Every code path that writes `_rev_query` also eventually calls
`_refresh_placeholder()` via a different route, causing two renders per event:

| Write site | Via watch | Via other path |
|-----------|-----------|----------------|
| `action_rev_search:278` | watch fires | explicit call at line 284; `_rev_search_find:480` |
| `update_suggestion:552` | watch fires | `_rev_search_find:480` |
| `_exit_rev_mode:379` | watch fires (if `_rev_mode` still True at that point) | `_exit_rev_mode:432` explicit call |

The watch body:

```python
# widget.py:1128-1130
def watch__rev_query(self, old: str, new: str) -> None:
    if self._rev_mode:
        self._refresh_placeholder()
```

### Fix

Remove the `_refresh_placeholder()` call from the watch. All callers guarantee a
placeholder refresh through their own explicit paths. The watch declaration is retained
(it may be used by future extensions or tests that observe reactive changes):

```python
# widget.py:1128-1130 — FIXED
def watch__rev_query(self, old: str, new: str) -> None:
    pass  # RSR-5: refresh handled by each write-site's own explicit _refresh_placeholder call
```

### Tests (1)

- `test_refresh_placeholder_called_once_per_query_change` — mock `_refresh_placeholder` on
  `_FakeInput` in rev-mode; call `update_suggestion()` with a new text; assert
  `_refresh_placeholder.call_count == 1` (from `_rev_search_find`) not 2

---

## Implementation order

1. **RSR-4** first — adds `__init__` fields; enables direct attribute access in later fixes
2. **RSR-2** second — remove `_rev_idx` writes (including the one in `__init__` added in step 1 is avoided by not adding it)
3. **RSR-3** third — trivial local-var change in `_rev_apply_match`
4. **RSR-5** fourth — remove watch body; tests for this require RSR-4 fields to exist
5. **RSR-1** last — reorder in `update_suggestion`; depends on RSR-4 fields being present

---

## Test file layout

```python
# tests/tui/test_rev_search_cleanup.py

class TestRSR1PlaceholderOrdering:   # 3 tests
    # test_no_stale_count_on_query_change
    # test_correct_count_after_search_completes
    # test_reset_order_precedes_reactive_write

class TestRSR2RevIdxRemoved:          # 2 tests
    # test_rev_idx_absent_from_init
    # test_rev_idx_absent_after_rev_search_cycle

class TestRSR3MatchPositionsLocal:    # 1 test
    # test_rev_match_positions_not_on_instance

class TestRSR4FieldsInitialized:      # 2 tests
    # test_rev_search_fields_in_init
    # test_rev_search_getattr_guards_removed

class TestRSR5NoDoubleRefresh:        # 1 test
    # test_refresh_placeholder_called_once_per_query_change

# Total: 9 tests
```

All tests use a `_FakeInput` stub (plain namespace with `_history`, `_rev_mode`, `text`,
and mock `_refresh_placeholder`). No Textual app or pilot required — all affected code paths
are pure Python with no DOM dependency.
