# Composer — Honest LOCKED text Spec

**Status:** APPROVED
**Implementation:** IMPLEMENTED 2026-10-12
**Acceptance:** partial (unit tests pass; live-app display per state unverified)
**Date:** 2026-10-12
**Branch base:** `feat/textual-migration`
**Addresses:** `docs/composer-concept.md` drift §18 (LOCKED legend and placeholder name a key that does nothing); this spec also adds the finding that no code path locks the composer on agent start
**Test file:** `tests/tui/test_composer_locked_text.py`
**Estimated tests:** 2
**Split:** this spec is part 1 of 2. Part 2 is `~/.hermes/2026-10-12-composer-queue-send-now-spec.md` (Enter queues, Ctrl+Enter or Ctrl+S sends now). Part 1 ships first and is independent of part 2. The file name of this spec keeps its first title (`...locked-interrupt-text-spec.md`) so that links stay valid.

---

## Summary

No code path sets `HermesInput.disabled` because an agent run started (verified by grep for `.disabled =` in `hermes_cli/tui/`, ignoring the writes inside `_set_input_locked` in `input/widget.py`). Two external code paths set `HermesInput.disabled`: the undo prompt (`hermes_cli/tui/services/watchers.py:743-751`) and browse mode (`hermes_cli/tui/services/browse.py:85`). The undo path sets it through `_set_input_locked` (`input/widget.py:446-488`), which only `watchers.py` calls and which also calls `_refresh_placeholder`. Browse mode sets `disabled` directly and does not call `_refresh_placeholder` or recompute `_mode`; no `watch_disabled` exists under `hermes_cli/tui/input/`. The current text `running…  ·  Ctrl+C to interrupt` is therefore wrong twice: it named a dead key (plain Ctrl+C does nothing while an agent runs) and it named a state that does not occur while an agent runs.

This spec changes two strings so that they describe the LOCKED states and name Esc, which closes both. Which state displays each string in the live app is unverified (see LIT-3). It changes no key behavior.

Concept doc in play: `docs/composer-concept.md` v1.6 (drift §18, LOCKED mock, MODE table, "Keys by state"). This spec bumps it to v1.7. `docs/concept.md` (tool call system) is not touched.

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

`disabled` is set in two cases: the undo prompt and browse mode. Browse mode does not refresh the placeholder or `_mode`, so the new text displays there only after another trigger calls `_refresh_placeholder`; the undo prompt shows the overlay hint instead of the placeholder. Whether any live state displays the new placeholder is unverified; the string is still the only text `_refresh_placeholder` writes when `disabled` is true. In the undo prompt the interrupt-overlay hint wins the placeholder (`widget.py:397`), because `services/watchers.py:731-735` presents the undo payload on the interrupt overlay. In both cases Esc closes the state when no earlier handler takes Esc (the known exception is the stuck lock, drift §20). The one state that likely shows the new placeholder is the §20 stuck lock: `_set_input_locked(False)` restores `disabled = True` and then calls `_refresh_placeholder`, and Esc has no effect there. This spec does not fix §20. The new text is accurate only when Esc has an effect; the spec reports this limit. browse mode exits at `hermes_cli/tui/services/keys.py:320-323`, and the undo prompt clears `undo_state` in the `undo_state` block (block `hermes_cli/tui/services/keys.py:146-162`; the `n`/`escape` branch spans `158-161`). The undo prompt is presented on `InterruptOverlay`, whose priority Esc bindings (`overlays/interrupt.py:234-235`) dismiss it and whose adapters clear `undo_state` (`overlays/_adapters.py:162, 172`), so either path clears it. In browse mode, earlier Esc branches in `keys.py` (`dismiss_top_modal` at 287, assist-overlay close, pane-focus return) run first.

`tests/tui/test_input_mode_safety.py:85` holds a stub copy of the placeholder string. Do not change that stub (see Out of scope).

### Fix

1. In `input_legend_bar.py:42` change the locked entry to `[("Esc", "close")]`.
2. In `input/widget.py` change the `self.disabled` placeholder to `"locked  ·  Esc to close"`. Keep the two spaces around `·`.
3. Do not change `services/keys.py`. Do not change the bash-mode legend or placeholder (`⌃C clear` is correct there).

### Acceptance criteria

- Precondition: `HermesInput` stub with `disabled=True`, no overlay. Action: `_refresh_placeholder()`. Result: placeholder equals `locked  ·  Esc to close`. Fail if it contains `Ctrl+C` or `running`. Verification: `test_locked_placeholder_names_esc_and_not_ctrl_c`.
- Precondition: `InputLegendBar`. Action: `show_legend("locked")`. Result: rendered plain text contains `Esc close`. Fail if it contains `⌃C`. Verification: `test_locked_legend_is_esc_close`.
- Live-app acceptance (which states show the locked text) is unverified. Acceptance stays partial until a live check of browse mode and the §20 stuck lock, or the §20 fix, is done. The text is accepted as shipped because it is correct in every state where Esc works; the limit is reported in `HANDOVER.md`.

### Tests (2)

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

## Concept doc and handover edits

Approving this spec approves the v1.7 bump and the new §19 and §20 items.

Edit `docs/composer-concept.md` (v1.6 → v1.7). Keep the box border aligned in any mock.

- Header field `**Version:** 1.7`. The header `Last updated` already reads 2026-10-12; leave it.
- Drift §18: use the closed format of the doc (strikethrough text, then `**CLOSED 2026-10-12**` and this spec name). Reword the struck text to the corrected finding: no code path locks the composer because an agent run started. Mark the live-app behavior as unverified.
- LOCKED mock (lines 194-198): add a note under the mock that browse mode sets `disabled` without refreshing the placeholder or `_mode`, that in the undo prompt the interrupt-overlay hint wins the placeholder, and that the text displayed in each live state is unverified. The first line becomes `LOCKED · — · NONE                         (browse mode or undo prompt)`; legend `Esc close`; placeholder `locked  ·  Esc to close`.
- LOCKED row of the MODE table (line 223): the trigger column says that the undo prompt and browse mode set `disabled`, and that an agent run does not set it (grep-verified; live-app behavior unverified). The Legend cell becomes `Esc close`. The Placeholder cell becomes the bare string `locked  ·  Esc to close` (the cells are byte-exact with code; keep the cell free of caveats). Put the caveat "written only when `_refresh_placeholder` runs with `disabled`; live display unverified" in the Notes column of that row. (The Legend cell holds the placeholder text today; this is a second drift. Fix it in this edit.)
- Line 362 ("Lock from streaming") and line 373 ("Lock/streaming contract"): replace the streaming claims. Line 362 becomes: `Lock from undo or browse | services → input | watchers.py (undo prompt) and browse.py (browse mode) set disabled; the undo path also calls _set_input_locked(True). No code path locks the composer because an agent run started (live-app behavior unverified).` Line 373 becomes: `Lock contract. MODE = LOCKED is set by the undo prompt and by browse mode. No code path locks the composer because an agent run started (live-app behavior unverified).`
- "Keys by state" table: the Esc row (line 124), Locked cell, becomes `Close the undo prompt or exit browse mode (when no modal, assist overlay or side pane takes Esc first)`. Preamble (the sentence at line 114 beginning `In the Locked column`): say that the Esc Locked cell is traced to `hermes_cli/tui/services/keys.py:320-323` (browse mode, when no modal, assist overlay or side pane takes Esc first) and to `overlays/interrupt.py:234-235`, `overlays/_adapters.py:162, 172` and `services/keys.py:158-161` (undo prompt); the other Locked cells stay "Ignored by expectation, not traced".
- Line 143: delete the sentence `See drift §18.`; the drift item is closed. Leave the rest of the sentence.
- New drift §19 (open), appended after item 18 in the drift list: the status bar names `Ctrl+C` as interrupt at `status_bar.py:137, 231, 599` (`KEY_CTRL_C`), and the keymap help tables list `Interrupt agent  Ctrl+C` (wide table) and `Interrupt  Ctrl+C` (narrow table) at `hermes_cli/tui/widgets/overlays.py:315-320` and `:372-378`; same false promise as §18; owner: status bar and help overlay. Not fixed here; check `test_help_keymap_wiring.py` when it is fixed.
- New drift §20 (open), appended after §19: possible stuck lock after the undo prompt. `services/watchers.py:743-745` sets `disabled = True` before `_set_input_locked(True)`, so `_pre_lock_disabled` stashes `True`; `:749-751` then restores `disabled = True` on dismissal (`input/widget.py:464-465, 481`). Derived from reading the code; not run. Not fixed here; owner: input lock service.
- Line 389 and the glossary entry at line 435 say that `_set_input_locked(False)` always sets `disabled = False` and does not preserve external state. The code restores the stashed value (`input/widget.py:464-465, 481`, CMP-4). Correct both statements to the stash-and-restore behavior and cite drift §20 for the possible stuck lock.
- Changelog: add the v1.7 entry above the v1.6 entry, with the fields the changelog header (line 443) requires: axis changes (none; MODE trigger text corrected); drift items added or closed (§18 closed, §19 and §20 added); code references touched (`input/widget.py`, `widgets/input_legend_bar.py`); inter-concept boundary changes (none).

Edit `/home/xush/.hermes/HANDOVER.md`: update the line that names this spec (about line 58), add the part 2 spec as a new entry, add drift §19 and §20, and record the `test_input_mode_safety.py:85` duplicate.

---

## Out of scope

- Changing Ctrl+C or Esc behavior. Queue and send-now behavior: part 2.
- `tests/tui/test_input_mode_safety.py:85`: a stub that copies the placeholder string. It tests other logic and does not import the real method. Record the duplicate in `HANDOVER.md`; change it only if the user asks. Owner of the placeholder string: `input/widget.py`. Owner of the legend entry: `input_legend_bar.py` (`LEGEND_ENTRIES`).
- Status bar and keymap help sites that say `Ctrl+C` interrupt. The concept doc owns them as drift §19.
- Drift §8 and the live-app checks (separate handover items).

## Implementation order

1. Record baselines: run the targeted tests below.
2. LIT-3 strings.
3. Update the existing tests listed under "Update, do not add".
4. New tests in `test_composer_locked_text.py`.
5. Doc and handover edits.

Targeted test run: `test_composer_locked_text.py`, `test_composer_single_hint.py`, `test_audit3_input_mode_enum.py`, `test_input_status_plan_ux.py`, `test_input_feedback_completion.py`, `test_input_mode_safety.py`, `test_composer_invariants.py`, `test_invariants.py`. Do not run `tests/tui/`.

## Change control

If this spec changes behavior after approval, set `Status` to `DRAFT` and mark the evidence unverified.
