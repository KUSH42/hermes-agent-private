# TAUD-16 — Composer Concept Drift Factual Corrections Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-9, COMP-12, COMP-18 (low)
**Test file:** `tests/tui/test_composer_invariants.py` (COMP-9 regression already present), `tests/tui/test_input_completion_ux.py` (COMP-12 regression already present)
**Estimated tests:** 0 (all regression coverage already exists)

---

## Summary

Two stale clauses in `docs/composer-concept.md` describe behaviour the implementation no longer matches. Per project rules, factual corrections to existing clauses are allowed during a doc freeze.

This spec lists the exact edits (quoting the actual stale text in the doc), the replacement text for each location, and the regression-guard tests that pin the new wording to the code.

---

## COMP-9 — Drift §2 (locked vs disabled)

### Stale text — four locations in `docs/composer-concept.md`

The implementation at `input/widget.py:288-309` shows `_set_input_locked(True)` **does** set `self.disabled = True` (line 298), stashing prior state in `_pre_lock_disabled`; `_set_input_locked(False)` restores `self.disabled` from the stash (line 302). Lock and disabled are coupled. The following four locations in `docs/composer-concept.md` contradict this:

**Location 1 — MODE table, LOCKED row (line 148), "Notes" cell:**

> `_set_input_locked(True)` does **not** flip `disabled` — only adds `--locked` CSS + locked placeholder. The setter and the MODE resolver are decoupled (see drift §2).

**Location 2 — Cross-surface couplings table, "Lock from streaming" row (line 271), "Mechanism" cell:**

> `app` calls `input._set_input_locked(True/False)` around streaming. Note the gap: this sets CSS only; if MODE = LOCKED is required, the caller must also flip `input.disabled` (drift §2).

**Location 3 — Known drift §2 body (line 298):**

> **`--locked` CSS class is decoupled from `disabled` (and from MODE).** `_set_input_locked()` adds the `--locked` class and re-runs `_refresh_placeholder()`, but the locked-text branch only fires when `disabled=True` — and `_set_input_locked` does **not** flip `self.disabled`. Net effect: the placeholder resolves to whichever lower-priority tier (BASH/error/idle) was already active. `_compute_mode()` resolves `LOCKED` solely from `self.disabled`. Therefore: a caller using `_set_input_locked(True)` *without* also setting `disabled` produces a "visually locked, mode-wise NORMAL" composite. The intent of the split (allow CSS-only lock without trapping focus?) is undocumented.  *Owner: composer + services (caller contract).*

**Location 4 — Glossary "Lock" entry (line 340):**

> **Lock** — composer state currently CSS-only, set by `_set_input_locked()` (toggles `--locked` class + locked placeholder). Decoupled from `self.disabled` and therefore from MODE = LOCKED — this decoupling is treated as drift, not contract (see drift §2).

### Proposed replacements

**Location 1 — MODE table, LOCKED row, "Notes" cell:** replace the Notes cell text with:

> `_set_input_locked(True)` sets `self.disabled = True` and stashes prior value in `_pre_lock_disabled`. `_set_input_locked(False)` restores `disabled` from the stash. Lock and disabled are coupled; the distinction is internal (lock has stash semantics, plain `disabled` assignment does not). Corrected 2026-05-12 (see drift §2).

**Location 2 — Cross-surface couplings table, "Lock from streaming" row, "Mechanism" cell:** replace with:

> `app` calls `input._set_input_locked(True/False)` around streaming. `_set_input_locked(True)` sets `self.disabled = True` (stashing prior state) and triggers `_compute_mode()` to resolve `MODE = LOCKED`. No separate `disabled` flip is needed by the caller.

**Location 3 — Known drift §2 body:** replace the entire drift §2 item with:

> 2. ~~**`--locked` CSS class is decoupled from `disabled` (and from MODE).** `_set_input_locked()` adds the `--locked` class and re-runs `_refresh_placeholder()`, but the locked-text branch only fires when `disabled=True` — and `_set_input_locked` does **not** flip `self.disabled`.~~ **CLOSED 2026-05-12** — `_set_input_locked(True)` sets `self.disabled = True` and stashes prior state in `_pre_lock_disabled`; `_set_input_locked(False)` restores. Lock and disabled are coupled; `_compute_mode()` resolves `LOCKED` from `self.disabled` as before. The distinction between lock and plain `disabled` is internal: lock has stash-and-restore semantics, raw `disabled` assignment does not.  *Owner: composer + services.*

**Location 4 — Glossary "Lock" entry:** replace with:

> **Lock** — composer state set by `_set_input_locked()` (toggles `--locked` CSS class, sets `self.disabled = True`, stashes prior `disabled` value in `_pre_lock_disabled`). Coupled to `self.disabled`: `_compute_mode()` resolves `MODE = LOCKED` solely from `self.disabled`. The distinction from a plain `disabled` assignment is stash-and-restore semantics only. Corrected 2026-05-12; see drift §2 (closed).

### Production code change (docstring)

Add the following docstring to `_set_input_locked` in `hermes_cli/tui/input/widget.py` (current docstring at line 289: `"""Sync visual locked state and preserve the pre-lock disabled state."""`). Replace it with:

```python
"""Lock or unlock the composer.

LOCK COUPLES TO `disabled` (corrected 2026-05-12; see composer-concept drift §2).
`_set_input_locked(True)`: stashes `self.disabled` in `_pre_lock_disabled`, then
sets `self.disabled = True` and adds `--locked` CSS. `_compute_mode()` resolves
`LOCKED` from `self.disabled`.
`_set_input_locked(False)`: restores `self.disabled` from `_pre_lock_disabled`.
"""
```

### Regression test (already present — COMP-9)

`tests/tui/test_composer_invariants.py::test_unlock_restores_prior_disabled_state` (lines 103-108) already covers this contract exactly:
- Sets `inp.disabled = True`.
- Calls `_set_input_locked(True)` then `_set_input_locked(False)`.
- Asserts `inp.disabled is True` (stash-and-restore preserves pre-lock value).

No new test is needed. The doc and docstring edits are sufficient to bring the documentation in line with the already-passing test.

---

## COMP-12 — Drift §10 (history persistence)

### Stale text — two locations in `docs/composer-concept.md`

The implementation at `input/_history.py:93-126` shows `_save_to_history()` deduplicates at **write time** (removes prior identical entry from `self._history` in-memory list, then serializes the full list via tempfile + `os.replace`) — not at next load. The following two locations contradict this:

**Location 1 — Known drift §10 body (line 314):**

> **History dedup is in-memory only; the on-disk file accumulates duplicates.** `_save_to_history()` in `_history.py` removes prior identical entries from the in-memory `self._history` list via `==` equality and **appends** the new line to `~/.hermes/.hermes_history` (no rewrite). Duplicates are collapsed only at next `_load_history()`. Comparison is content-exact, so trailing whitespace, case, or punctuation differences create distinct slots (e.g. `/help` and `/help ` both persist on disk).  *(Note: chord trigger via `Alt+$` REMOVED 2026-05-02 — use `$` prefix only. `SkillPickerOverlay` docstring updated to remove chord references.)* *Owner: composer (`_history.py`).*

**Location 2 — Cross-surface couplings table, "History file I/O" row (line 270), "Mechanism" cell:**

> `~/.hermes/.hermes_history`, append via `safe_write_file()`, deduped on save

### Proposed replacements

**Location 1 — Known drift §10 body:** replace the entire drift §10 item with:

> 10. ~~**History dedup is in-memory only; the on-disk file accumulates duplicates.** `_save_to_history()` appends to `~/.hermes/.hermes_history` (no rewrite). Duplicates are collapsed only at next `_load_history()`.~~ **CLOSED 2026-05-12** — `_save_to_history()` deduplicates at write time: removes the prior identical entry from the in-memory `self._history` list, then rewrites the file atomically via tempfile + `os.replace`. No append path remains; no duplicate can accumulate on disk. Cost is O(N) per submit (N = history length), acceptable up to the default 5000-entry cap. Comparison remains content-exact (`==`); trailing-whitespace variants still create distinct slots.  *(Note: chord trigger via `Alt+$` REMOVED 2026-05-02 — use `$` prefix only. `SkillPickerOverlay` docstring updated to remove chord references.)*  *Owner: composer (`_history.py`).*

**Location 2 — Cross-surface couplings table, "History file I/O" row, "Mechanism" cell:** replace the cell text with:

> `~/.hermes/.hermes_history`, rewritten atomically via tempfile + `os.replace` on every submit; duplicates deduplicated at write time (corrected 2026-05-12; see drift §10 closed)

### Regression test (already present — COMP-12)

`tests/tui/test_input_completion_ux.py::TestHistoryTrash::test_save_to_history_no_duplicates_on_disk` already exists and covers this contract (submits `"repeat me"` twice; asserts the on-disk file contains exactly one entry). No new test is needed. The doc edit is sufficient to bring the documentation in line with the already-passing test.

---

## COMP-18 (low) — `_history_navigate_skip_cmds`

`_history_navigate_skip_cmds` is confirmed present in `hermes_cli/tui/input/_history.py:319-343` (navigates history skipping `/` and `!` entries; fully implemented). The function is not dead code. TAUD-7's decision about this function is unknown to this spec.

**This item is deferred to TAUD-7.** TAUD-16 does not edit any COMP-18 clause. When TAUD-7 resolves:
- If TAUD-7 deletes `_history_navigate_skip_cmds`: COMP-18 requires no doc change.
- If TAUD-7 wires `_history_navigate_skip_cmds` (e.g. binds Alt+Up): TAUD-7's spec must add a new §17 clause documenting "Alt+Up in composer skips `/` and `!` entries when navigating history". TAUD-16 takes no action either way.

---

## Implementation order

1. Apply COMP-9 doc edits (all four locations in `docs/composer-concept.md`) and docstring change in `widget.py` in one commit.
2. Apply COMP-12 doc edits (two locations) in the same commit or a follow-on.
3. Verify COMP-9 regression: `pytest tests/tui/test_composer_invariants.py::test_unlock_restores_prior_disabled_state`.
4. Verify COMP-12 regression: `pytest tests/tui/test_input_completion_ux.py::TestHistoryTrash::test_save_to_history_no_duplicates_on_disk`.
5. COMP-18: take no action; see TAUD-7.

(Concept doc freeze ends 2026-05-11. This spec lands 2026-05-12, after freeze — but `composer-concept.md` has no freeze; only `docs/concept.md` does. Both edits are safe today.)
