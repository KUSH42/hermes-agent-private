# Composer / Input Audit — 2026-05-16

**Scope:** `hermes_cli/tui/input/`, `hermes_cli/tui/_composer_shared.py`, app/services touch-points for skill picker, paste guard, lock cycle.
**Concept doc:** `docs/composer-concept.md` v1.3 (APPROVED 2026-05-16).
**Reviewer:** fresh pass, no prior audit context.

## Counts

| Severity | Count |
|----------|-------|
| HIGH     | 0     |
| MED      | 3     |
| LOW      | 6     |

**Verdict:** SHIPPABLE — single-write-site invariant holds, all v1.3 axis claims map to code, no race conditions found, only doc-drift and edge-case nits.

---

## HIGH

(none)

---

## MED

### MED-1 — `_apply_assist` test shim writes `self.suggestion` outside `_resolve_assist`

**File:** `hermes_cli/tui/input/_history.py:61-75`

**Problem:** The `_apply_assist(widget, kind, suggestion)` helper has a "test shim path" that bypasses `_resolve_assist` and writes `widget.suggestion` directly when the resolver is absent. Concept §"ASSIST axis scope (CC-12)" and SPEC-ASS declare `_resolve_assist` the single write site for `self.assist`/`self.suggestion`. The shim is gated on `getattr(widget, "_resolve_assist", None)` so production never hits it, but the existence of a second write path:

1. Makes the ASSIST AST gate (`AssistWriteVisitor`) interpret correctness — it allows `_apply_assist` to be a wrapper, but only the function-name-allowlist (`{"_resolve_assist", "_resolve_assist_to_none"}`) is enforced. Direct `widget.suggestion = ...` inside `_apply_assist` is not currently caught because it targets `widget.suggestion`, not `self.assist`. So technically not a gate violation — but it is a documentation lie: the doc says "single write site" yet there are two.
2. Tests can drift further from production behavior because the shim short-circuits all the side effects of `_resolve_assist` (status_ghost_suggestion propagation, OVERLAY/PICKER teardown).

**Fix:** Either (a) require tests to mock `_resolve_assist` directly and delete the shim, or (b) document in concept §CC-12 that `_apply_assist` is an opaque wrapper with a documented test-only fallback. Recommendation: option (a) — the shim is one mixin module, callers all pass through `_HistoryMixin`, and mocking `_resolve_assist` on the mock widget is trivial.

### MED-2 — Drift §12 (rev-search placeholder not updated on ↑/↓) is closed in code but still listed open in concept doc

**File:** `docs/composer-concept.md:320` (drift §12); evidence in `hermes_cli/tui/input/widget.py:1006-1008` (`watch__rev_query` → `_refresh_placeholder()`) and `hermes_cli/tui/input/_history.py:350,365` (`_rev_search_find` → `_refresh_placeholder()`).

**Problem:** §12 says "Subsequent ↑/↓ during rev-search update `_rev_query` but the placeholder is not re-rendered until exit." Code refreshes the placeholder both on `_rev_query` reactive write (`watch__rev_query`) and on every `_rev_search_find` traversal. The drift item is stale.

**Fix:** Close §12 with a dated note in `docs/composer-concept.md` and a v1.4 changelog entry naming the close. Note: this is a doc-only edit during the v3.6 tool-block freeze window, but composer-concept is NOT under freeze — drift closures are allowed.

### MED-3 — Drift §15 (draft stash leak) is partially closed; doc and code disagree

**File:** `docs/composer-concept.md:326` (drift §15); evidence in `hermes_cli/tui/input/widget.py:803-806` (`on_text_area_changed` invalidates stash when `text != draft_stash`) and `widget.py:867` (`load_text("")` after submit → triggers on_text_area_changed → clears stash).

**Problem:** §15 claims "`_draft_stash` is cleared on `action_submit()` and `_exit_rev_mode()` only". In fact, on_text_area_changed at line 803-806 also clears `_draft_stash` whenever the user types something different from it (and `_history_idx == -1`). The "entering and exiting rev-search without typing" leak still holds (rev-search loads history entries via `_history_loading=True`, suppressing the watch), so the drift is real but the *cause* in the doc is wrong.

**Fix:** Rewrite §15 to name on_text_area_changed as the third clear site, and reduce the scope of the leak to "rev-search entered and exited without typing or matching anything". Optionally close it by clearing `_draft_stash` at the start of `action_rev_search` (mirroring `_exit_rev_mode`).

---

## LOW

### LOW-1 — Drift §9 (BASH triggers on any leading `!`) is partially mitigated but doc unchanged

**File:** `docs/composer-concept.md:314` (drift §9); evidence in `hermes_cli/tui/input/widget.py:841` (`_re.match(r"!\w", self.text)`).

**Problem:** CMP-11 narrowed the trigger from `text.startswith("!")` to `!\w` (any `!` followed by a word char). Doc still says "any leading `!`". Pasting `! foo` (space after `!`) no longer trips BASH, but `!important` still does (matches `!w`). Doc text needs a small refinement.

**Fix:** Update §9 to "Bash mode triggers on `!\w` (any `!` followed by a word character)". Add a note that CMP-11 added a first-entry hint and Backspace-at-col-1 escape hatch.

### LOW-2 — Drift §14 (paste focus drift) — `focus()` only on len>80

**File:** `hermes_cli/tui/input/widget.py:776-781` — `self.focus()` is called only when `len(event.text) > 80` (the flash-paste path). Small pastes that happen to trigger flashes through other channels (e.g. file-drop hint via FilesDropped) do not re-focus.

**Fix:** Either drop the conditional and always call `self.focus()` at the end of `_on_paste`, or close §14 with a note that the only flash-emitting path now self-focuses.

### LOW-3 — `action_rev_search` uses `move_cursor((0, ...))` while CMPDRIFT-6 test only audits 3 other rev-search functions

**File:** `hermes_cli/tui/input/_history.py:257`.

**Problem:** `action_rev_search` line 257 calls `self.move_cursor((0, len(...)))` — a 2-tuple form. CMPDRIFT-6 test (in `test_composer_doc_code_drift.py`) requires `_history_load`, `_exit_rev_mode`, `_rev_search_find` to use the flat-offset `cursor_pos = len(...)` setter. `action_rev_search` is not in that audit list. Either intentional (entry point, not navigation) or oversight. Behavior is correct either way; surface inconsistency.

**Fix:** Either add `action_rev_search` to the CMPDRIFT-6 audit list and convert to `cursor_pos = len(...)`, or add a code comment explaining why the entry-point uses `move_cursor` (e.g. "intentional 2-tuple — entry point, no flat-offset bridge needed").

### LOW-4 — `_idle_placeholder` initialised once in `__init__`; width-conditional path doesn't override the canonical default

**File:** `hermes_cli/tui/input/widget.py:153-176, 335-340`.

**Problem:** The default placeholder string uses `· @file · /cmd · $skill · !shell` (Latin midpoint, space-padded). Concept doc mock for `NORMAL · NATURAL · NONE` shows `Type a message @file /cmd !shell` (no midpoint separators, no `$skill`). The mock is schematic, but byte-exactness with `LEGEND_ENTRIES` is enforced for legends — same standard should apply here.

**Fix:** Either update the mock to byte-exact match the code, or simplify the code default. Recommendation: update the mock — the code text is the more recent change.

### LOW-5 — `_dym_timer` is bare `object` typed in widget.py:189; should be `Timer | None`

**File:** `hermes_cli/tui/input/widget.py:189`, `_autocomplete.py:147,198`.

**Problem:** `self._dym_timer: "object | None" = None` is a deliberately loose type. Same field is used by `_cancel_dym_timer` calling `.stop()`. Tightening to `Timer | None` (forward-ref from `textual.timer`) makes the contract explicit.

**Fix:** Forward-ref `Timer` and annotate. Cosmetic.

### LOW-6 — Drift §16 (no custom ARIA) — no progress, but no scope creep either; can stay open

**File:** `docs/composer-concept.md:328`.

**Problem:** Drift item still open, no implementation. This is intentional — listed as "candidate for future spec". Mention here only to confirm it was checked and not silently closed.

---

## Single-write-site invariant verification

Grepped `self.assist =` and `widget.suggestion =`:
- `self.assist =` → only at `widget.py:479` (inside `_resolve_assist`).
- `widget.suggestion =` writes → all inside `_resolve_assist` body (`widget.py:409, 422, 425, 432, 439, 453`), except the test-shim path in `_history.py:73,75` (see MED-1).
- All callers of "want ASSIST change" go through `_resolve_assist` or `_apply_assist` wrapper or the `_resolve_assist_to_none` helper (which itself routes through `_resolve_assist`). Confirmed via `grep -rn "_resolve_assist\|_apply_assist"`.

**Verdict: invariant holds in production code.**

---

## Race / concurrency verification

| Concern | Status | Evidence |
|---------|--------|----------|
| Paste race (middle-click + terminal paste) | OK | `_paste_guard.invalidate()` on entry + token capture; both paths stamp |
| Path-search stale batch | OK | `_path_search_token` bumped on every `_show_path_completions`, `_hide_completion_overlay`, slash-only switch, `on_unmount`, OVERLAY supersede |
| Picker rollback on `_open_skill_picker == False` | OK | tested in `test_composer_assist_write_site.py::TestComp13PickerFailPath`; rollback path defensively dismisses + routes to NONE |
| Lock toggle | OK | `_set_input_locked` early-returns on re-entry (idempotent); stashes `_pre_lock_disabled` |
| Rapid REV_SEARCH toggle | partial | `_draft_stash` not cleared on entry — see MED-3 |
| DYM hint timer cancellation | OK | `_cancel_dym_timer` on every keystroke + on_unmount |

No HIGH-severity races. MED-3 covers the only observable leak.

---

## Doc-code drift summary (concept v1.3)

| Drift item | Doc status | Code reality |
|------------|------------|--------------|
| §1 / §1b / §2 / §3 / §4 / §6 / §8 / §10 / §11 / §13 | CLOSED in doc | Verified closed in code |
| §5 (A12 one-shot) | Open | Open — intentional |
| §7 (ERROR_FLASH redundancy) | Open | Open — accurate |
| §9 (BASH `!` trigger) | Open | Partially mitigated, doc unchanged — LOW-1 |
| §12 (rev-search placeholder) | Open | Closed in code — MED-2 |
| §14 (paste focus) | Open | Partially handled — LOW-2 |
| §15 (draft stash leak) | Open | Partially fixed, cause misnamed — MED-3 |
| §16 (ARIA) | Open | Open — LOW-6 |
| §17 (Alt+Up/Down) | Open (descriptive) | Matches code |

---

## KB layout parity

Composer `BINDINGS` (`widget.py:101-110`): `ctrl+shift+a`, `ctrl+shift+z`, `ctrl+r`, `ctrl+g`, `ctrl+u`, `ctrl+k`, `alt+up`, `alt+down`. None of these use AltGr-only key names (no brackets, backslash, vertical_line, at_sign, tilde, circumflex). **IL-KB-1 passes for composer BINDINGS.**

---

## Recommendation

Three MEDs are doc-side or test-shim, not behavioral. SHIPPABLE.

Suggested follow-up spec scope: one-pass composer-concept v1.4 closing §9 / §12 / §15 with the corrections above, plus the `_apply_assist` shim cleanup (MED-1). Estimated <12 tests.
