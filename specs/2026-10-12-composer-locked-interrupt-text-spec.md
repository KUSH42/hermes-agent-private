# Composer — Honest LOCKED text Spec

**Status:** IMPLEMENTED
**Implementation:** complete (merged 2026-10-12)
**Status history:** approved 2026-10-12; reset to `DRAFT` by the user on 2026-10-17 for a review loop
**Source revision:** `9597a9650a7` (implementation, 2026-10-12). All file:line citations in this spec are from that revision and are historical (for example `browse.py:85` is now line 84). Find code by symbol (`_set_input_locked`, `_refresh_placeholder`).
**Concept owners:** `docs/composer-concept.md`: drift §18, §19, §20, LOCKED mock, MODE table, "Keys by state"
**Acceptance:** partial (unit tests pass; live-app display per state unverified)
**Date:** 2026-10-12
**Branch base:** `feat/textual-migration`
**Addresses:** `docs/composer-concept.md` drift §18 (LOCKED legend and placeholder name a key that does nothing); this spec also adds the finding that no code path locks the composer on agent start
**Test file:** `tests/tui/test_composer_locked_text.py`
**Estimated tests:** 2 (actual count)
**Review:** loop started 2026-10-17; findings and fixes live in the git history of this file
**Split:** part 1 of 2. Part 2: `specs/2026-10-12-composer-queue-send-now-spec.md` (depends on this spec). The file name keeps its first title so that links stay valid.

---

## Summary

The composer shows interrupt text (`⌃C interrupt`, `running…  ·  Ctrl+C to interrupt`) in the LOCKED state, but plain Ctrl+C does nothing there, and no code path locks the composer because an agent run started. LOCKED comes only from the undo prompt and browse mode. This spec changes two strings so that they name Esc, which closes the undo prompt and browse mode when no earlier Esc handler takes the key. The text is false in the §20 stuck lock, where Esc has no effect (LIT-3-AC4); which state shows the text in the live app is unverified. It changes no key behavior. The code trace is in LIT-3 Problem.

Concept in play: `docs/composer-concept.md` (drift §18, LOCKED mock, MODE table, "Keys by state"). This spec bumped it to v1.7 on 2026-10-12. `docs/concept.md` (tool call system) is not touched.

---

## Scope and owners

- Affected surfaces: the LOCKED legend entry (`LEGEND_ENTRIES["locked"]`, owner `widgets/input_legend_bar.py`) and the LOCKED placeholder (owner `input/widget.py`, `_refresh_placeholder`).
- Excluded: key behavior, the status bar and keymap help sites (drift §19), and the §20 stuck lock.
- Dependencies: none. Part 2 (`specs/2026-10-12-composer-queue-send-now-spec.md`) depends on this spec.
- Shared definitions: the MODE table, LOCKED mock and "Keys by state" in `docs/composer-concept.md`. This spec amended that concept to v1.7 with user approval (see Status history). It needs no further concept amendment.

---

## LIT-3 — LOCKED text names the real states

### Problem

`hermes_cli/tui/widgets/input_legend_bar.py:42`:

```python
"locked":     [("⌃C", "interrupt")],
```

`hermes_cli/tui/input/widget.py:401` (`_refresh_placeholder`):

```python
if self.disabled:
    self.placeholder = "running…  ·  Ctrl+C to interrupt"
```

`disabled` is set in two cases: the undo prompt and browse mode. Browse mode does not refresh the placeholder or `_mode`, so the new text displays there only after another trigger calls `_refresh_placeholder`; the undo prompt shows the overlay hint instead of the placeholder. Whether any live state displays the new placeholder is unverified; the string is still the only text `_refresh_placeholder` writes when `disabled` is true.

In the undo prompt the interrupt-overlay hint wins the placeholder (`widget.py:397`), because `services/watchers.py:731-735` presents the undo payload on the interrupt overlay. In both cases Esc closes the state when no earlier handler takes Esc (the known exception is the stuck lock, drift §20).

The one state that likely shows the new placeholder is the §20 stuck lock: `_set_input_locked(False)` restores `disabled = True` and then calls `_refresh_placeholder`, and Esc has no effect there. This spec does not fix §20. The new text is accurate only when Esc has an effect; the spec reports this limit.

Browse mode exits at `hermes_cli/tui/services/keys.py:320-323`, and the undo prompt clears `undo_state` in the `undo_state` block (block `hermes_cli/tui/services/keys.py:146-162`; the `n`/`escape` branch spans `158-161`). The undo prompt is presented on `InterruptOverlay`, whose priority Esc bindings (`overlays/interrupt.py:234-235`) dismiss it and whose adapters clear `undo_state` (`overlays/_adapters.py:162, 172`), so either path clears it. In browse mode, earlier Esc branches in `keys.py` (`dismiss_top_modal` at 287, assist-overlay close, pane-focus return) run first.

`tests/tui/test_input_mode_safety.py:85` holds a stub copy of the placeholder string. Do not change that stub (see Out of scope).

### Fix (historical; applied 2026-10-12)

All line numbers in this section and in the "Update, do not add" list are historical. Find code by symbol.

1. In `input_legend_bar.py:42` change the locked entry to `[("Esc", "close")]`.
2. In `input/widget.py` change the `self.disabled` placeholder to `"locked  ·  Esc to close"`. Keep the two spaces around `·`.
3. Do not change `services/keys.py`. Do not change the bash-mode legend or placeholder (`⌃C clear` is correct there).

### Acceptance criteria

- **LIT-3-AC1** — Precondition: `HermesInput` stub with `disabled=True`, no overlay. Action: `_refresh_placeholder()`. Result: placeholder equals `locked  ·  Esc to close`. Fail if it contains `Ctrl+C` or `running`. Verification: `test_locked_placeholder_names_esc_and_not_ctrl_c`.
- **LIT-3-AC2** — Precondition: `InputLegendBar`. Action: `show_legend("locked")`. Result: rendered plain text contains `Esc close`. Fail if it contains `⌃C`. Verification: `test_locked_legend_is_esc_close`.
- **LIT-3-AC3** — Precondition: a real terminal session in browse mode. Action: enter browse mode, then press Esc. Result: Esc closes browse mode. If the placeholder is displayed, it reads `locked  ·  Esc to close`. Fail if Esc does not close browse mode or a displayed locked placeholder differs. This spec adds no placeholder refresh on browse entry, so a placeholder that does not refresh there is not a failure. Verification: manual live check (unverified).
- **LIT-3-AC4** — Precondition: the §20 stuck lock (after the undo prompt closes, `_set_input_locked(False)` restores `disabled = True`). Action: press Esc. Result: the composer becomes enabled. Expected to fail while drift §20 is open (derived from code, not run), so the locked text is false in that state. Fix owner: the input lock service (drift §20), not this spec. Verification: manual live check (unverified).

### Tests (2; procedure historical, applied 2026-10-12)

New file `tests/tui/test_composer_locked_text.py`. Each test name states why the behavior matters.

- `test_locked_placeholder_names_esc_and_not_ctrl_c` — users must see a key that works. Reuse `_make_stub(disabled=True)` from `tests/tui/test_composer_single_hint.py` (it binds the real `_refresh_placeholder`); read `stub._placeholder_written[-1]`.
- `test_locked_legend_is_esc_close` — `LEGEND_ENTRIES["locked"] == [("Esc", "close")]`, and after `show_legend("locked")` the rendered text is `Esc close` with no `⌃C`. Write a minimal `App` in the new file whose `compose` yields `InputLegendBar()` (copy the `_App` shape at `test_input_status_plan_ux.py:95-101` without its `CSS_PATH` line; that fixture is a class method and cannot be imported). Loading `hermes.tcss` is not needed (no display assertion). Run it with `run_test`, call `show_legend("locked")`, `await pilot.pause()`, then read `str(legend.render())` (plain text, no markup), as `test_input_status_plan_ux.py:111-115` does. Assert `"Esc close" in rendered` and `"⌃C" not in rendered`; use exact equality only if a run confirms that `str(legend.render())` is plain `Esc close`.

Update, do not add:

- `tests/tui/test_composer_single_hint.py` lines 117 and 149: change the string literal to `locked  ·  Esc to close`. Line 176 is `assert last != "running…  ·  Ctrl+C to interrupt"`; replace it with `assert "Esc to close" not in last` (the interrupt-overlay hint must win over the locked text). Change nothing else. The tests `test_streaming_hint_without_overlay` and `test_overlay_close_restores_streaming_hint` keep their names; their docstrings may still say "streaming", and `test_input_status_plan_ux.py::test_compact_locked_input_still_shows_interrupt_legend` keeps "interrupt" in its name (leave them: renaming is outside this change and each name still describes its precondition; report the stale wording in `HANDOVER.md`).
- `tests/tui/test_composer_invariants.py:100`: `assert inp.placeholder.startswith("running")` after `_set_input_locked(True)`. Change it to `startswith("locked")`.
- `tests/tui/test_audit3_input_mode_enum.py:474-477` (`test_locked_legend_key_in_input_legend_bar`): the assertion `any("C" in k ...)` fails for the key `Esc`. Change it to `assert keys == ["Esc"]`, and change the comment and message to name Esc.
- `tests/tui/test_input_status_plan_ux.py:115`: asserts `"Ctrl+C" in rendered` after `show_legend("locked")`. Change `Ctrl+C` to `Esc` at line 115. Run it before the change to record the baseline. The fix is the same if the baseline is green or red. Read the legend text as that test does (`str(legend.render())`).
- `tests/tui/test_input_feedback_completion.py:447,514,551`: the assertion `"running" in h.placeholder or "Ctrl+C" in h.placeholder` uses the real `_refresh_placeholder` (line 123) and fails on `locked  ·  Esc to close`. Change the assertion to `"Esc to close" in h.placeholder` (the error and completion placeholders also contain `Esc`, so a bare `Esc` check would pass for the wrong branch). Change nothing else.

---

## Concept doc and handover edits (historical; applied 2026-10-12)

The user approved the v1.7 bump and the new §19 and §20 items on 2026-10-12 (see Status history). `docs/composer-concept.md` owns the resulting text: see its v1.7 changelog entry, drift §18 to §20, the LOCKED mock, the MODE table and "Keys by state". This spec does not copy that text. `.handoff/HANDOVER.md` records the deferred items: the duplicate placeholder stub in `tests/tui/test_input_mode_safety.py` and the stale wording in test names and docstrings.

---

## Out of scope

- Part 2 (`specs/2026-10-12-composer-queue-send-now-spec.md`) later amends drift §19 and the Enter rows of "Keys by state" in `docs/composer-concept.md`.

- Changing Ctrl+C or Esc behavior. Queue and send-now behavior: part 2.
- `tests/tui/test_input_mode_safety.py:85`: a stub that copies the placeholder string. It tests other logic and does not import the real method. Record the duplicate in `HANDOVER.md`; change it only if the user asks. Owner of the placeholder string: `input/widget.py`. Owner of the legend entry: `input_legend_bar.py` (`LEGEND_ENTRIES`).
- Status bar and keymap help sites that say `Ctrl+C` interrupt. The concept doc owns them as drift §19.
- Drift §8 and the live-app checks (separate handover items).

## Implementation order (historical; LIT-3-T1 to LIT-3-T3 complete 2026-10-12)

| Task | Criterion | Dependencies | Change | State | Verification | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| LIT-3-T1 | LIT-3-AC1, AC2 | none | Record baselines with the targeted run below | complete | baseline recorded | `9597a9650a7` |
| LIT-3-T2 | LIT-3-AC1, AC2 | LIT-3-T1 | Change the two strings; update the existing tests under "Update, do not add" | complete | targeted run green | `9597a9650a7` |
| LIT-3-T3 | LIT-3-AC1, AC2 | LIT-3-T2 | Add `test_composer_locked_text.py` | complete | 2 tests pass | `9597a9650a7` |
| LIT-3-T4 | LIT-3-AC3 | LIT-3-T2 | Live check of browse mode | pending | manual | none yet |

Targeted test run: `test_composer_locked_text.py`, `test_composer_single_hint.py`, `test_audit3_input_mode_enum.py`, `test_input_status_plan_ux.py`, `test_input_feedback_completion.py`, `test_input_mode_safety.py`, `test_composer_invariants.py`, `test_invariants.py`. Do not run `tests/tui/`.

## Change control

If this spec changes behavior after approval, set `Status` to `DRAFT` and mark the evidence unverified.

## Rollout and recovery

No deployment step, durable data, or schema changes. The change replaces two display strings. To recover, revert commit `9597a9650a7`; the result is the old strings and the updated tests must revert with it. Operational check after a rollout: none beyond the targeted tests.

## Open decisions

None.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| LIT-3-AC1 (placeholder text) | passed | `9597a9650a7` | Local virtual environment, Textual 8.2.8 | `scripts/run_tests.sh` targeted files | `tests/tui/test_composer_locked_text.py` and the updated tests listed above pass | none |
| LIT-3-AC2 (legend `Esc close`) | passed | `9597a9650a7` | Local virtual environment, Textual 8.2.8 | same | `tests/tui/test_composer_locked_text.py` passes | none |
| LIT-3-AC3 (browse mode: Esc closes; displayed text) | unverified | none | none | none run | none | Live check (task LIT-3-T4) |
| LIT-3-AC4 (§20 stuck lock) | unverified (expected to fail while §20 is open) | none | none | none run | none | Live check after drift §20 is fixed |

Run logs are not retained in the repository (see `.handoff/HANDOVER.md`). Open items: the test docstring in `tests/tui/test_composer_locked_text.py` cites a stale spec path (next action: fix it in the next change to that file, not in this spec-only loop); the catalog rows now list `DRAFT` (reconciled 2026-10-17).

## Review closure — 2026-10-17

Pass 11 closes under the trend rule: 0 HIGH, 0 MEDIUM, 2 LOW across the composer pair; both LOW findings are fixed without another pass. Existing merged implementation remains complete; terminal acceptance stays partial.
The [continuation record](2026-10-17-spec-review-continuation-plan.md) owns review evidence.
