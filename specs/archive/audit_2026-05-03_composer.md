# Composer Deep Audit — 2026-05-03

**Concept doc:** `/home/xush/.hermes/hermes-agent/docs/composer-concept.md` (v1.0, APPROVED 2026-04-28)
**Branch:** `feat/textual-migration`
**Owner paths walked:**
- `hermes_cli/tui/input/` (`widget.py`, `_assist.py`, `_autocomplete.py`, `_constants.py`, `_history.py`, `_mode.py`, `_path_completion.py`)
- `hermes_cli/tui/input_widget.py`
- `hermes_cli/tui/completion_overlay.py`
- `hermes_cli/tui/completion_list.py`
- `hermes_cli/tui/completion_context.py`
- `hermes_cli/tui/path_search.py`
- `hermes_cli/tui/fuzzy.py`
- composer-related `hermes_cli/tui/app.py` (compose, `_open_skill_picker`, `_hide_completion_overlay_if_present`, `_flash_hint`)
- `hermes_cli/tui/services/watchers.py` (composer touch points)

**Counts:** 4 HIGH · 5 MED · 4 LOW

**Top 3 HIGH:** CD-H1 (SLASH_SUBCOMMAND dispatch missing), CD-H2 (ASSIST write-site bypass via `_hide_completion_overlay_if_present`), CD-H3 (`_set_input_locked` does not recompute MODE).

**Regressions vs `audit_composer_2026-04-28.md` / `-status.md`:** none of the audit-G HIGH items have regressed. Two genuinely new HIGH defects surface: CD-H1 (subcommand dispatch never wired up — predates v1.0 freeze and was not in audit-G scope) and CD-H2 (an app-level direct-CSS bypass that defeats the SPEC-ASS single-write-site contract; the bypass call sites are in `services/watchers.py:384,416`, both added during clarify/approval routing). Audit-G child spec 6 residue still partially open per status doc; this audit does **not** reopen those.

---

## CD-H1 · HIGH · `SLASH_SUBCOMMAND` dispatch missing

**Concept clause** (composer-concept.md, §"KIND axis", row `SLASH_SUBCOMMAND`):
> `^/([\w-]+)\s+([\w-]*)$` … Dispatch: `_show_subcommand_completions()` — per-command subcommand list.

**Site:** `hermes_cli/tui/input/_autocomplete.py:99-109`, `hermes_cli/tui/input/_history.py:336`.

**Problem:** `detect_context()` correctly returns `SLASH_SUBCOMMAND` for inputs like `/reasoning hi`, but `_AutocompleteMixin._update_autocomplete()` only branches on `SLASH_COMMAND`, the three `PATH_*` variants, and `SKILL_INVOKE`. `SLASH_SUBCOMMAND` falls through to the `else: _resolve_assist(NONE)` branch, hiding any overlay. `_show_subcommand_completions()` is defined in `_history.py` but called only from `tests/tui/test_slash_subcommand_completion.py`. KIND axis advertises a subcommand picker that the live dispatcher never opens.

**Exact fix:** insert in `_autocomplete.py` after the `SLASH_COMMAND` branch (~line 100):
```python
elif trigger.context is CompletionContext.SLASH_SUBCOMMAND:
    self._show_subcommand_completions(trigger.parent_command, trigger.fragment)  # type: ignore[attr-defined]
```
Add a regression test `test_slash_subcommand_dispatch.py` that types `/reasoning ` and asserts overlay becomes visible with the expected items.

---

## CD-H2 · HIGH · ASSIST write-site bypass: `_hide_completion_overlay_if_present`

**Concept clause** (composer-concept.md, §"Contracts that touch other concepts", CC-12):
> `_resolve_assist()` is the single write site; no other method may assign `self.assist` directly.

**Sites:**
- `hermes_cli/tui/app.py:2143-2149` (`HermesApp._hide_completion_overlay_if_present`)
- callers `hermes_cli/tui/services/watchers.py:384` (`on_clarify_state`) and `:416` (`on_approval_state`).

**Problem:** This helper directly removes the `--visible` CSS class on `CompletionOverlay` without going through `HermesInput._resolve_assist(AssistKind.NONE)`. After it runs, the overlay is invisible but `HermesInput.assist` remains `OVERLAY`. `_completion_overlay_visible()` (which reads `assist`) still returns True; subsequent escape handling in `widget.py:529-531` thinks the overlay is up and tries to dismiss it again. Mode resolver (`_compute_mode():800`) keeps reporting `COMPLETION` mode, so chevron + legend stay stuck on the COMPLETION variants.

**Exact fix:** replace the helper body with a call into the input widget. Either (a) inline the resolver call:
```python
def _hide_completion_overlay_if_present(self) -> None:
    try:
        from hermes_cli.tui.input_widget import HermesInput
        from hermes_cli.tui.input._assist import AssistKind
        inp = self.query_one(HermesInput)
        if inp.assist is AssistKind.OVERLAY:
            inp._resolve_assist(AssistKind.NONE)
    except NoMatches:
        pass
```
or (b) add a public `HermesInput.dismiss_completion_overlay()` method that wraps `_resolve_assist(NONE)` and have `services/watchers.py` call it. Add an invariant test in `test_composer_invariants.py` that asserts after `_hide_completion_overlay_if_present()`, `inp.assist is AssistKind.NONE`.

---

## CD-H3 · HIGH · `_set_input_locked` does not recompute MODE

**Concept clause** (composer-concept.md, §"MODE axis", row `LOCKED`, and drift §2):
> `_compute_mode()` resolves `LOCKED` solely from `self.disabled` … `_set_input_locked(True)` *without* also … re-running mode resolution leaves chevron/legend stale.

**Site:** `hermes_cli/tui/input/widget.py:264-281`.

**Problem:** `_set_input_locked()` flips `self.disabled` directly. Textual's `disabled` setter does not implicitly trigger `watch__mode`; only an explicit `self._mode = self._compute_mode()` does. Result: chevron stays at `❯` / `$` / etc. when the agent locks the composer at the start of streaming, then jumps to `⊘` only at the next keystroke (which `disabled=True` blocks anyway, so chevron may never resync until unlock). Drift §2 was marked CLOSED in audit-G, but the recompute call is still missing — only the `--locked` CSS + `_pre_lock_disabled` stash were added.

**Exact fix:** at the end of `_set_input_locked()` (after `_refresh_placeholder()`), call:
```python
try:
    self._mode = self._compute_mode()
except AttributeError as exc:
    _log.debug("lock mode sync skipped: %s", exc, exc_info=True)
```
Add a test that locks the input and asserts `inp._mode is InputMode.LOCKED` and the chevron Label content is `⊘ `.

---

## CD-H4 · HIGH · `_resolve_assist(PICKER)` desync when `_open_skill_picker` is blocked

**Concept clause** (composer-concept.md, §"Cross-surface couplings"):
> Skill picker open/close … `app._open_skill_picker(seed_filter, trigger_source)`.

And §CC-12: `_resolve_assist` is the single write site.

**Sites:**
- `hermes_cli/tui/input/widget.py:335-349` (`_resolve_assist` PICKER branch)
- `hermes_cli/tui/app.py:2820-2827` (`_open_skill_picker` modal-block early return).

**Problem:** When a higher-priority modal is on top, `_open_skill_picker` returns silently (logs only). Control returns to `_resolve_assist` which then writes `self.assist = AssistKind.PICKER` regardless. The composer now claims PICKER while no `SkillPickerOverlay` is mounted. `watch_assist` flips chevron to `$`, legend to picker — UI lies. Subsequent `escape` cannot tear down the non-existent picker; only `_resolve_assist(NONE)` clears the lie.

**Exact fix:** make `_open_skill_picker` signal block. Either (a) raise a private `PickerBlocked` exception which `_resolve_assist` catches and bails out before writing `self.assist`, or (b) return `bool` and have `_resolve_assist` short-circuit:
```python
elif target is AssistKind.PICKER:
    self.suggestion = ""
    ...
    if not self.app._open_skill_picker(
        seed_filter=self._current_trigger.fragment,
        trigger_source=SKILL_PICKER_TRIGGER_PREFIX,
    ):
        return  # picker refused → keep ASSIST in current state
```
(`_open_skill_picker` would return `True` on mount/update, `False` on modal block.) Add a test that mounts a blocking modal, types `$foo`, and asserts `inp.assist is not AssistKind.PICKER`.

---

## CD-M1 · MED · ASSIST resolver write-order race vs MODE

**Concept clause** (composer-concept.md, §"MODE axis", `COMPLETION` row):
> `_compute_mode()` reads `self._completion_overlay_visible()` … which reads `self.assist == OVERLAY`.

**Site:** `hermes_cli/tui/input/widget.py:292-349` and `_path_completion.py:52-67`.

**Problem:** Inside `_resolve_assist` for the OVERLAY branch, `self._show_completion_overlay()` is called at line 334, then `self.assist = target` is written at line 349. `_show_completion_overlay()` calls `self._mode = self._compute_mode()` at `_path_completion.py:64`. At that moment `self.assist` is still the **previous** value, so `_compute_mode()` does not yet see OVERLAY → mode stays NORMAL. After line 349 fires `watch_assist`, the watcher does **not** recompute `_mode`. Chevron/legend remain on the prior mode until the next `on_text_area_changed` recompute (line 709). Race window = one event-loop tick per ASSIST flip.

**Exact fix:** in `watch_assist` (`widget.py:810-815`), recompute mode after every assist transition:
```python
def watch_assist(self, old, new):
    ...
    try:
        self._mode = self._compute_mode()
    except AttributeError as exc:
        _log.debug("assist watch mode sync skipped: %s", exc, exc_info=True)
    self._refresh_placeholder()
```
Then drop the redundant `_show_completion_overlay`/`_hide_completion_overlay` self-recompute calls — they become double work. Add a test that opens overlay programmatically and asserts `inp._mode is InputMode.COMPLETION` synchronously after `_resolve_assist(OVERLAY)`.

---

## CD-M2 · MED · `error_state` change does not recompute MODE/legend

**Concept clause** (composer-concept.md, §"ASSIST axis", ERROR_FLASH row + redundancy table):
> ERROR_FLASH … Source state: `error_state: str | None` reactive.

**Site:** `hermes_cli/tui/input/widget.py:260-262`.

**Problem:** `watch_error_state` toggles the `--error` class and calls `_refresh_placeholder()`. It does not recompute `_mode`. Concept maps ERROR_FLASH to placeholder + glyph only (drift §7), so MODE need not change — but if the user sets `error_state` while the completion overlay is up, the placeholder priority chain leaves the overlay's "(unchanged)" branch in effect (`widget.py:252-253`) and the error never displays. The error placeholder is only reachable when `assist != OVERLAY`. This is a contract gap, not a write-site violation.

**Exact fix:** clarify in concept doc whether ERROR_FLASH must dismiss the overlay. If yes, `error_state` setter should call `_resolve_assist(AssistKind.NONE)` before flipping. If no, document the swallow explicitly in §ASSIST. Either way, add a test capturing the chosen behaviour.

---

## CD-M3 · MED · Picker placeholder is `(skill)` regardless of fragment

**Concept clause** (composer-concept.md, §"ASSIST axis", drift §1 closed addendum):
> PICKER gets a `(skill)` placeholder.

**Site:** `hermes_cli/tui/input/widget.py:242-244`.

**Problem:** Spec accepted; implementation matches. However the typed `$fragment` is still in `self.text`, so the user sees `$foo` displayed in the TextArea while the placeholder reads `(skill)` — placeholders only render when text is empty, so the placeholder never shows here. Effectively dead code; the visual "PICKER mode" indicator is the chevron `$` only. Redundancy contract requires two channels; PICKER currently has chevron + legend ("picker") but no visible placeholder change. Not a HIGH because legend is the second channel.

**Exact fix:** either delete the `(skill)` branch (it never fires when assist=PICKER unless text is empty, which detect_context wouldn't classify as SKILL_INVOKE in the first place) or document this as intentional and remove the dead branch. Recommend deletion + doc note.

---

## CD-M4 · MED · `_resolve_assist` GHOST idempotent path bypasses `_show_ghost_legend`

**Concept clause** (composer-concept.md, §"ASSIST axis", A12 one-shot legend gate).

**Site:** `hermes_cli/tui/input/widget.py:294-304`.

**Problem:** When current=GHOST and target=GHOST and the suggestion changes, `_resolve_assist` updates `self.suggestion` and `status_ghost_suggestion` but never calls `_show_ghost_legend(self)`. The legend was already shown earlier (one-shot per session) so the visual is fine for the legend bar — but the propagation path used elsewhere in `_history.py` (`_apply_assist` → `_show_ghost_legend` outside the resolver at lines 382, 399) bypasses the resolver. Two write paths that disagree on the legend gate.

**Exact fix:** move `_show_ghost_legend(self)` / `_hide_ghost_legend(self)` calls **inside** `_resolve_assist` (in the GHOST/NONE build branches respectively). Drop them from `update_suggestion` in `_history.py`. Then resolver owns all GHOST surfaces uniformly.

---

## CD-M5 · MED · Silent swallows in `_history.py` rev-search exit chain

**Project rule** (project CLAUDE.md, "Exception handling"):
> Every `except` block must re-raise, log, or have an explicit comment.

**Sites:**
- `_history.py:188` — feedback flash for rev-search hint
- `_history.py:249` — `feedback.cancel("hint-bar")` after rev exit
- `_history.py:254` — `_refresh_placeholder()` after rev exit
- `_history.py:257` — fallback `self.placeholder = self._idle_placeholder`

**Problem:** `except Exception: pass` with no comment, no log. If `feedback` or placeholder code raises, the rev-search exit silently leaves chrome in a bad state.

**Exact fix:** add `# feedback service unavailable in test pilots — best-effort` plus `_log.debug(..., exc_info=True)` to each. Narrow to `(AttributeError, NoMatches)` where possible.

---

## CD-L1 · LOW · `BINDINGS` does not declare `escape`

**Site:** `hermes_cli/tui/input/widget.py:101-110`.

**Problem:** Escape is handled in `_on_key` via `event.stop() / event.prevent_default()`, not via Binding. Concept doc §"Cross-surface couplings" doesn't mandate Binding form, but other modal escapes use ModalOverlayMixin Binding. Inconsistent vocabulary, no functional bug.

**Exact fix:** add `Binding("escape", "handle_escape", "", show=False, priority=True)` and route the existing escape body into `action_handle_escape`. Optional refactor.

---

## CD-L2 · LOW · `_compute_mode` returns `COMPLETION` only when assist is OVERLAY, ignoring PICKER

**Concept clause** (composer-concept.md, §"MODE axis"):
> Precedence: `LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL`.

**Site:** `widget.py:792-802`.

**Problem:** PICKER is treated outside the MODE axis: `_compute_mode` returns NORMAL when `assist=PICKER`, then `watch_assist` overrides chevron/legend post-hoc via `_sync_picker_chevron`/`_sync_picker_legend`. This works but means MODE does not reflect "user is picking a skill". Reviewers reading the resolver cannot answer "what mode is the composer in?" by reading `_compute_mode` alone — they must also inspect `watch_assist`. Vocabulary creep.

**Exact fix:** either add `InputMode.PICKER` and have `_compute_mode` return it (and remove the `_sync_picker_*` overrides), or add a doc note that PICKER is owned by the ASSIST axis exclusively, never reflected in MODE. Recommend the doc-note path during the freeze (no new MODE value).

---

## CD-L3 · LOW · `completion_list.py:177` `except Exception: continue` swallow inside loop

**Site:** `hermes_cli/tui/completion_list.py:175-178` (`_safe_style_color`).

**Problem:** `RichColor.parse(candidate)` failures silently move to the next fallback. Acceptable for color parsing but undocumented.

**Exact fix:** add a comment `# RichColor.parse rejects unparseable token — try next fallback`. No log needed (per-keystroke hot path).

---

## CD-L4 · LOW · `_apply_assist` shim diverges from `_resolve_assist` on non-GHOST writes

**Site:** `hermes_cli/tui/input/_history.py:43-52`.

**Problem:** When the shim is hit on a fake widget without `_resolve_assist`, the else branch sets `widget.suggestion = ""` for *every* non-GHOST kind, including OVERLAY/PICKER. A unit fake transitioning to OVERLAY via the shim ends up with no overlay and `suggestion=""`. Tests that exercise the shim must therefore assume only GHOST/NONE. Not a production defect (real `HermesInput` always has the resolver).

**Exact fix:** add a docstring line: `Test fakes that exercise non-GHOST kinds must implement _resolve_assist; the shim only handles GHOST/NONE for legacy ghost-only fakes.`

---

## Cross-check: 2026-04-28 audit residue

From `audit_composer_2026-04-28-status.md`:

- **A-M3 ghost-legend reset:** still partial. `_history.py:88-89` resets `_ghost_legend_shown = False` only when `deduped` is empty. Per-session reset gap remains. Not re-flagged here (audit-G child spec 6 deferred, drift §5 listed).
- **A-M7 draft-stash leak:** `widget.py:672-675` invalidates stash if user types past it; `_exit_rev_mode` clears it on exit (`_history.py:226`). Looks closed in practice but still depends on `text != stash` comparison at every keystroke. Not re-flagged.
- **NEW-M1 slash hint dedup:** still uses split `_last_slash_hint_fragment` + `_last_slash_hint_time` (`_autocomplete.py:136-141`). Functional; cosmetic refactor only. Not re-flagged.

No regressions vs the 2026-04-28 fixes. The four HIGHs above are independent of audit-G scope.

---

## Implementation order

1. **CD-H1** (subcommand dispatch) — single-line change + 1 test, no contract impact.
2. **CD-H3** (lock mode recompute) — 3-line change + 1 test, closes drift §2 fully.
3. **CD-H4** (picker block desync) — change `_open_skill_picker` return type, update one resolver branch, 1 test.
4. **CD-H2** (ASSIST bypass) — add public dismiss method or inline resolver call, swap two callers in `services/watchers.py`, 1 invariant test.
5. **CD-M1** (write-order race) — `watch_assist` recompute, drop two redundant inline recomputes, 1 test.
6. **CD-M5** (swallow comments) — mechanical sweep.
7. CD-M2/M3/M4/L1-L4 — drive-by, batchable into a follow-up cleanup spec.

---
