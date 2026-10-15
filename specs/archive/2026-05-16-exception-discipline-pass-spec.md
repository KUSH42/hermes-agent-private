# Exception-discipline cleanup pass Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI audit T3; composer discipline drift, services M2/M3, app+widgets M11/M12
**Test file:** `tests/tui/test_exception_discipline_pass.py` + extends `test_invariants.py`
**Estimated tests:** 6 + gate widening

---

## Summary

CLAUDE.md Rule 12 + project rule "Every `except` block must re-raise, log with `exc_info=True`, or have an explicit comment explaining why the swallow is correct." The audit found ~25 sites violating in spirit — `except Exception: pass` paired with `il-ex-1-exempt: <reason>` where the reason is stale copy-paste, missing entirely, or generic "swallow" with no rationale. This spec migrates each site to either logging or accurate justification and widens the IL-8 reason-vocabulary gate.

---

## XD-1 — Lifecycle hooks: add `_log.debug(..., exc_info=True)` to silent swallows

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py` has five tagged bare-pass sites at `except
Exception` lines 236, 252, 263, 283, and 298, plus two untagged bare-pass sites at lines 141 and
147 that XD-6's gate will flag on merge.

**:236** (`lc_clear_streaming_blocks`), **:252** (`lc_restore_input_placeholder`), **:263**
(`lc_chevron_done_pulse`), **:283**, **:298** — each `except Exception: pass` carries
`il-ex-1-exempt: non-critical` tag. If the swallowed exception is non-DOM (e.g. renamed
attribute), regression is invisible.

**Lines 141 and 147** — inside `_dispatch_hooks`. The outer handler at line 141 (`except
Exception as exc`) is already compliant: it logs via `app.log.error(msg, *args, exc_info=True)`
with a fallback to `_log.error(...)`. The inner handler at line 147 (`except Exception:`) is
also compliant: it calls `_log.error(msg, *args, exc_info=True)`. Both pass the XD-6 gate's
log-presence arm without any tag needed. No change required.

### Fix

For lines 236, 252, 263, 283, 298: replace each `pass` with
`_log.debug("<hook name>: failed", exc_info=True)`. Keep the exempt tag.

Lines 141 and 147 are already compliant via `_log.error(..., exc_info=True)` in the handler
body; no change needed.

### Tests

- `test_lc_clear_streaming_blocks_logs_on_failure` — Patch `AgentLifecycleHooks.lc_clear_streaming_blocks` so the `app.query_one(OutputPanel)` call raises `RuntimeError("test")`. Call the hook via the dispatch path. Assert `mock_log_debug.assert_called_once_with("lc_clear_streaming_blocks: failed", exc_info=True)`. (The except clause is at line 236 inside `lc_clear_streaming_blocks`.)

---

## XD-2 — `services/keys.py:165, 410` log instead of silent swallow

### Problem

`keys.py` has eleven `except Exception` sites. Eight are already compliant:

- **:70** — `_get_interrupt_overlay` has two handlers: `except NoMatches: pass` at line 68
  (narrow type, allowed — `NoMatches` is expected when no overlay is mounted) and
  `except Exception:` at line 70 with `_log.debug("_get_interrupt_overlay: query failed",
  exc_info=True)` in the body — both compliant, no change needed.
- **:272** — `dispatch_key` interrupt-feedback arm: `except Exception as exc` with `self.app.log.warning(..., exc_info=True)` in the handler body — compliant, no change needed.
- **:309** — `dispatch_key` navigation arm: logs `_log.debug("dispatch_key (%s): navigation call failed", ...)` — compliant, no change needed.
- **:347** — `dispatch_key` interrupt-feedback second arm: same `self.app.log.warning(..., exc_info=True)` pattern as `:272` — compliant, no change needed.
- **:443** — same `dispatch_key` navigation arm (second branch): compliant, no change needed.
- **:491** — same `dispatch_key` navigation arm (third branch): compliant, no change needed.
- **:613** — `dispatch_input_submitted` postamble flush: logs `_log.debug("dispatch_input_submitted: postamble flush failed", exc_info=True)` — compliant, no change needed.
- **:703** — `dispatch_input_submitted` `_reset_turn_state`: logs `_log.debug("dispatch_input_submitted: _reset_turn_state failed", exc_info=True)` — compliant, no change needed.

**:653** (`dispatch_input_submitted`, slash-command validation): `il-ex-1-exempt: best-effort DOM
lookup; inp=None degrades gracefully during startup race`. The tag reason "best-effort DOM lookup"
is not `intentional_fire_and_forget`, so under XD-6 arm-4 this site would be newly flagged.
**Decision:** add `_log.debug("dispatch_input_submitted: slash-cmd input query failed",
exc_info=True)` so the site passes arm 2 instead. Update the tag comment to reflect that the log
is present: `# il-ex-1-exempt: transient_dom; inp=None degrades gracefully during startup race`.

Two sites require fixes:

- **:165** (`dispatch_key`, focus probe) — `il-ex-1-exempt: swallow` with bare `pass`. Focus
  check failure could silently block Shift+X dismiss.
- **:410** (`dispatch_key`, overlay position persist) — `il-ex-1-exempt: swallow` with bare
  `pass`. User overlay position setting lost without trace.

**Dependency:** This fix MUST be committed after or in the same commit as XD-5's regex
extension. The new exempt tags `focus-probe` and `persistence` are not in the current
`_IL8_JUSTIFICATION_RE`; pushing XD-2 changes in isolation will cause an IL-8 gate failure.

### Fix

**:165** — add `_log.debug("dispatch_key: focus probe failed", exc_info=True)`. Update tag to
`il-ex-1-exempt: focus_probe` (underscore form, added to vocabulary in XD-5).

**:410** — add `_log.debug("dispatch_key: overlay position persist failed", exc_info=True)`.
Update tag to `il-ex-1-exempt: persistence` (added to vocabulary in XD-5).

### Tests

- `test_overlay_position_persist_failure_logs` — Two assertions:
  1. Patch `KeyService.dispatch_key` so the `overlay_position_persist` branch at line 410 raises `RuntimeError("test")`. Call the dispatch path that reaches that branch. Assert `mock_log_debug.assert_called_once_with("dispatch_key: overlay position persist failed", exc_info=True)`.
  2. Patch `app.query_one` to raise `RuntimeError("test")` before the focus-probe call at line 165. Assert `mock_log_debug.assert_called_once_with("dispatch_key: focus probe failed", exc_info=True)`.

---

## XD-3 — `plan_panel.py` exempt comments audit + correction

### Problem

`widgets/plan_panel.py` has 29 `il-ex-1-exempt: swallow` comment sites (i.e. lines matching
`il-ex-1-exempt.*swallow`). Of those 29, two catch `except NoMatches` only (lines :282 and :288)
and are not counted in the `grep "except Exception"` total. The file contains 32 `except Exception`
sites (including lines where the string `Exception` appears as part of `(NoMatches, Exception)`).
Of those 32: 27 carry `il-ex-1-exempt: swallow`, 3 carry `il-ex-1-exempt: CSS-only side effect`,
and 2 (:132, :619) are already compliant without any exempt tag.

Several swallow-tagged sites have stale copy-pasted comments (e.g. "cost_usd parse failed" above
a scroll call, "ToolBlock query failed" above a timer stop). Every site must be enumerated with an
explicit decision.

Sites that catch `except NoMatches` only (already narrow-type allowlisted, no change needed):
- **:282** — `_NextSection.update_calls` header query — `except NoMatches` only; already allowlisted.
- **:288** — same method, second header query — `except NoMatches` only; already allowlisted.

Sites that catch `except (NoMatches, Exception)` where `NoMatches` is the only realistic failure
(narrow to `except NoMatches`):
- **:195** — `_NowSection.show_call` existing entry query — narrow to `except NoMatches`.
- **:242** — `_NowSection.clear` query — narrow to `except NoMatches`.
- **:344** — `_NowSection._update_now_line` query — narrow to `except NoMatches`.
- **:481** — `_show_full` in `_PlanPanelHeader` — narrow to `except NoMatches`; update comment to `# widget not yet mounted`.
- **:531** — `_show_chip` in `_PlanPanelHeader` — narrow to `except NoMatches`; update comment to `# chip segment not yet mounted`.
- **:708** — `PlanPanel.on_mount` watcher: `watch(app, "plan_panel_collapsed", ...)` — narrow to `except NoMatches`.
- **:753** — `_on_collapse_changed` section query — narrow to `except NoMatches`.
- **:765** — `_rebuild_now` query — narrow to `except NoMatches`.
- **:772** — `_rebuild_next` query — narrow to `except NoMatches`.
- **:789** — `_refresh_budget_visibility` query — narrow to `except NoMatches`.

Sites with stale comments that need correct rationale (keep `except Exception`, add
`_log.debug(..., exc_info=True)`):
- **:142** — `_PlanEntry._jump`: comment says nothing; context is `svc.scroll_to_tool(...)`. Fix
  comment to `# scroll_to_tool failed; panel remains at current position` and add
  `_log.debug("_PlanEntry._jump: scroll_to_tool failed", exc_info=True)`.
- **:186** — `_NowSection.show_call` exception arm (after `NoMatches`): currently bare pass.
  Fix comment to `# show_call update failed; now-line may be stale` and add
  `_log.debug("_NowSection.show_call: update failed", exc_info=True)`.
- **:209** — `_NowSection._stop_timer`: comment says "ToolBlock query failed; skip plan entry" —
  stale (no ToolBlock involved). Fix comment to `# timer stop failed; handle cleared below` and
  add `_log.debug("_NowSection._stop_timer: timer stop failed", exc_info=True)`.
- **:359** — `_BudgetSection.update_budget` query: bare pass. Fix comment to `# DOM query for
  #budget-line failed; stale display acceptable` and add
  `_log.debug("_BudgetSection.update_budget: query failed", exc_info=True)`.
- **:401** — `_ChipSegment._jump_running`: comment says "cost_usd parse failed" — stale (no
  parse here). Fix comment to `# scroll_to_tool failed; best-effort chip click` and add
  `_log.debug("_ChipSegment._jump_running: scroll_to_tool failed", exc_info=True)`.
- **:412** — `_ChipSegment._jump_first_error`: comment says "token count parse failed" — stale.
  Fix comment to `# scroll_to_tool failed; best-effort chip click` and add
  `_log.debug("_ChipSegment._jump_first_error: scroll_to_tool failed", exc_info=True)`.
- **:424** — `_ChipSegment._open_usage`: bare pass. Fix comment to `# UsageOverlay absent;
  best-effort — no crash on open` and add
  `_log.debug("_ChipSegment._open_usage: UsageOverlay query failed", exc_info=True)`.
- **:539** — `_PlanPanelHeader.on_click` collapse toggle: handler body is `pass  # reactive write failed; collapse state unchanged` — comment is correct but no `_log.*` call. Replace the bare `pass` with `_log.debug("_PlanPanelHeader.on_click: collapse toggle failed", exc_info=True)` and move the existing comment to the same line as the log call (i.e. `_log.debug(..., exc_info=True)  # reactive write failed; collapse state unchanged`). Do NOT leave a bare `pass` after the log call.
- **:592** — `PlanPanel.on_mount` planned_calls watcher: bare pass. Fix comment to
  `# watcher registration failed; planned_calls updates will not trigger rebuild` and add
  `_log.debug("PlanPanel.on_mount: planned_calls watch failed", exc_info=True)`.
- **:599** — `PlanPanel.on_mount` budget watchers: bare pass. Fix comment to `# watcher
  registration failed; budget displays may be stale` and add
  `_log.debug("PlanPanel.on_mount: budget watchers failed", exc_info=True)`.
- **:604** — `PlanPanel.on_mount` collapse watcher: bare pass. Fix comment to `# watcher
  registration failed; collapse reactive will not sync` and add
  `_log.debug("PlanPanel.on_mount: collapse watch failed", exc_info=True)`.
- **:611** — `PlanPanel.on_mount` initial collapse sync: bare pass. Fix comment to `# initial
  collapse sync failed; mount-flash possible` and add
  `_log.debug("PlanPanel.on_mount: initial collapse sync failed", exc_info=True)`.
- **:669–670** — `_do_hide_active`: `except Exception` is at line 669; the `pass` line (670)
  already carries `# CSS class removal failed; widget may already be unmounted`. Comment is
  correct; just add `_log.debug("PlanPanel._do_hide_active: class removal failed",
  exc_info=True)` after the existing pass line (or replace `pass` with the log call).
- **:688** — `_on_budget_changed`: comment explains DOM query can fail during teardown — correct.
  Add `_log.debug("PlanPanel._on_budget_changed: DOM update failed", exc_info=True)`.
- **:715** — `_rebuild` `getattr(self.app, ...)` fallback: comment says "tool call list parse
  failed; empty list is safe fallback". Correct; add
  `_log.debug("PlanPanel._rebuild: planned_calls read failed", exc_info=True)`.
- **:725** — `_rebuild_header` `getattr(self.app, ...)` fallback: same pattern. Add
  `_log.debug("PlanPanel._rebuild_header: planned_calls read failed", exc_info=True)`.
- **:743** — `_rebuild_header` cost_usd/tokens fallback: comment says "cost_usd calculation
  failed; 0.0 is safe fallback". Correct; add
  `_log.debug("PlanPanel._rebuild_header: budget read failed", exc_info=True)`.

### Additional sites — CSS-only bare-pass

Three bare-pass sites carry tag `il-ex-1-exempt: CSS-only side effect; failure is non-fatal` at
lines 637, 646, and 652. These do not use `intentional_fire_and_forget`, so arm (d) of the test
does not cover them. Fix: add `_log.debug('<method>: CSS toggle failed', exc_info=True)` to each
so they pass arm (c):

- **:637** — `_do_show_active`: `app.add_class("plan-active")` / `app.remove_class("plan-active")`
  toggle. Add `_log.debug("PlanPanel._do_show_active: app CSS class toggle failed", exc_info=True)`.
- **:646** — `_do_show_active`: `self._active_hide_timer.stop()` call. Add
  `_log.debug("PlanPanel._do_show_active: timer stop failed", exc_info=True)`.
- **:652** — `_do_show_active`: `self.add_class("--active")` call. Add
  `_log.debug("PlanPanel._do_show_active: widget CSS class add failed", exc_info=True)`.

Do not retag these sites — the existing tag comment describes the intent correctly. After adding
`_log.debug(...)`, the handler passes arm-2 of XD-6; the existing tag becomes documentation-only
and is never consulted by the gate.

### Already-compliant sites — no change

Lines **:132** (`_PlanEntry.on_key` escape focus redirect) and **:619** (`PlanPanel.on_unmount`
active-hide-timer stop) are already compliant: both call `_log.*(..., exc_info=True)` in the
handler body. They pass arm (c) without modification. The three CSS-only sites (:637, :646, :652)
are handled in the "Additional sites" paragraph above.

### Tests

- `test_plan_panel_no_bare_except_exception_pass` — Parse `plan_panel.py` with `ast`. For every
  `ExceptHandler` whose type is `Exception` or a tuple containing `Exception`, a site PASSES if
  any of: (a) the handler body contains a `raise` statement, (b) the handler body contains a
  `_log.exception(...)` call, (c) the handler body contains a `_log.*(..., exc_info=True)` call,
  or (d) the immediately-preceding line or inline comment matches `_IL8_JUSTIFICATION_RE` AND the
  matched token is `intentional_fire_and_forget`. Any site that does not meet one of these arms
  FAILs with `f'plan_panel.py:{lineno}: bare Exception swallow — add log or narrow type'`. (Aligns
  with XD-6 arm logic — a tag with a non-`intentional_fire_and_forget` reason does not satisfy arm
  4 and must have logging.)

---

## XD-4 — Composer discipline drift

### Problem

`hermes_cli/tui/input/widget.py` has `except Exception` sites that need correction. Lines 127
and 289 are compliant (both already call `_log.debug(..., exc_info=True)`) — no changes needed.
Line 344 carries `il-ex-1-exempt: pre-mount DOM/app access; placeholder update skipped` which
passes the gate — no change needed.

Real violations (carry `il-ex-1-exempt: swallow` but `_log.debug(...)` call is present without
`exc_info=True`):

- **:415** — `_resolve_assist` ghost-propagation (GHOST target entry): has `_log.debug(...)` but
  missing `exc_info=True`. Tag says "swallow" but logging is present. Fix: add `exc_info=True`;
  update tag to `il-ex-1-exempt: pre-mount race; logged`. After adding `exc_info=True`, the site
  passes XD-6 arm 2 and the tag is never consulted by the gate — it becomes documentation-only.
  Implementer may either remove the tag entirely or keep it with a note such as `# tag is
  documentation-only; XD-6 arm-2 fires first`.
- **:431** — same method (NONE target arm): same pattern. Fix: add `exc_info=True`; update tag
  (same stale-tag note applies — tag becomes documentation-only after arm 2 fires).
- **:438** — same method (GHOST target arm): same pattern. Fix: add `exc_info=True`; update tag
  (same stale-tag note applies).
- **:445** — same method (OVERLAY target arm): same pattern. Fix: add `exc_info=True`; update tag
  (same stale-tag note applies).
- **:459** — same method (PICKER target arm): same pattern. Fix: add `exc_info=True`; update tag
  (same stale-tag note applies).

Sites **:995** and **:1102** carry `il-ex-1-exempt: swallow` tags but their handler bodies
contain inline comments with `safe to skip` and `fallback color is fine` respectively — these
already match `_IL8_JUSTIFICATION_RE` and pass the gate. No changes needed.

The five target sites (415, 431, 438, 445, 459) currently carry `il-ex-1-exempt: swallow` inline
comments and call `_log.debug(...)` without `exc_info=True`. After the XD-4 fix adds `exc_info=True`,
they pass arm 2 (`_log.*(..., exc_info=True)` present) and the tag becomes documentation-only; the
gate never reaches arm 4 for them. The `il-ex-1-exempt: swallow` tag comment may be kept as
documentation or removed — either is acceptable.

`widget.py` contains approximately 14 additional bare-pass `except Exception` sites outside the
five XD-4 targets; all carry non-`swallow` exempt inline comments (e.g. "pre-mount DOM/app
access", "VirtualCompletionList absent", "dismiss_top_modal absent in tests"). These sites have no
`_log.*(..., exc_info=True)` call and do not use `intentional_fire_and_forget`. The XD-4 test gate
would flag them under arm (d) unless the arm accepts any valid `_IL8_JUSTIFICATION_RE` match. To
keep the gate from requiring `intentional_fire_and_forget` for every descriptive inline reason, arm
(d) accepts any `_IL8_JUSTIFICATION_RE` match — not only `intentional_fire_and_forget` — for
`widget.py`'s test scope.

### Tests

- `test_composer_widget_no_silent_except_exception_pass` — Parse `hermes_cli/tui/input/widget.py`
  with `ast`. For every `ExceptHandler` catching `Exception` or a tuple containing `Exception`:
  FAIL if the handler body has no `raise` statement AND no `_log.*` call with `exc_info=True` AND
  neither the immediately-preceding line nor the inline comment on the `except` line matches
  `_IL8_JUSTIFICATION_RE` (any valid reason token). PASS otherwise. Report failures as
  `f'widget.py:{lineno}: broad Exception handler has no log and no exempt comment — add exc_info=True or narrow type'`.

---

## XD-5 — Widen IL-8 reason vocabulary gate

### Problem

`feedback_il8_reason_vocabulary.md` notes the IL-8 justification regex accepts only a fixed
keyword set. New reasons (`focus-probe`, `persistence`, `transient-dom`, `replay-race`) need
addition.

Additionally, Python `re`'s `\b` fires between a word character and `-`, so `\bfocus-probe\b`
does NOT match the string `focus-probe` (the boundary falls between `focus` and `-`). The
canonical form must use underscores (`focus_probe`) or the regex must escape the hyphen and drop
word-boundary anchors around the compound.

**Decision:** adopt underscore-separated canonical form for multi-word tags:
`focus_probe`, `persistence`, `transient_dom`, `replay_race`. The `il-ex-1-exempt:` comment must
use underscore form (e.g. `il-ex-1-exempt: focus_probe`). Update XD-2 fix instructions
accordingly (`:165` → `focus_probe`, `:410` → `persistence`).

### Fix

Extend `_IL8_JUSTIFICATION_RE` in `test_invariants.py` to add these terms to the alternation:
`focus_probe|persistence|transient_dom|replay_race|intentional_fire_and_forget`.

Both XD-5 tests must include inputs that contain hyphenated strings (`focus-probe`) and verify
they do NOT match, while `focus_probe` does match (confirming underscore is canonical).

Document new vocabulary in `feedback_il8_reason_vocabulary.md`.

### Tests

- `test_il8_justification_regex_accepts_new_vocab` — positive: assert `_IL8_JUSTIFICATION_RE`
  matches `# il-ex-1-exempt: focus_probe`, `# il-ex-1-exempt: persistence`,
  `# il-ex-1-exempt: transient_dom`, `# il-ex-1-exempt: replay_race`,
  `# il-ex-1-exempt: intentional_fire_and_forget`.
- `test_il8_justification_regex_rejects_meaningless_word` — negative: assert no match for
  `# il-ex-1-exempt: todo`; also assert no match for `# il-ex-1-exempt: focus-probe` — the regex
  term is `focus_probe` (underscore); the hyphenated form `focus-probe` is a distinct string and
  must not accidentally pass (this confirms underscore is the canonical form, not a word-boundary
  concern); also assert no match for `# il-ex-1-exempt: intentional-fire-and-forget` (hyphenated
  form must not pass — only the underscore form `intentional_fire_and_forget` is accepted).

---

## XD-6 — Invariant gate: every `except Exception: pass` requires `_log.*` within 5 lines OR `il-ex-1-exempt` tag

### Problem

Existing gate catches missing tag but not missing log on tagged sites that imply best-effort. Per
CLAUDE.md, only `except SomeNarrowType: pass` is allowed without log; broad `Exception` always
requires log even when tagged.

### Fix

Update IL-8 gate in `test_invariants.py`: when the except-clause type is `Exception` (or alias),
apply the following ordered checks — the first arm that matches is a PASS:

1. Handler body contains a `raise` statement → PASS
2. Handler body contains `_log.exception(...)` OR any `_log.*(..., exc_info=True)` call → PASS
3. Handler type is a narrow allowlisted non-`Exception` type (e.g. `NoMatches`, `KeyError`) → PASS
4. Handler has an `il-ex-1-exempt:` tag whose reason matches `_IL8_JUSTIFICATION_RE` AND the
   matched token is `intentional_fire_and_forget` AND the handler body is literally `pass` (nothing
   else) → PASS (bare-pass escape hatch; no log required). Arm 4 applies ONLY to handlers whose
   body is a bare `pass` — any handler with additional statements must use arm 1 or arm 2.
5. Otherwise → FAIL

Note: a site with a valid exempt tag but logging present is caught by arm 2 before reaching arm 4;
arms 2 and 4 are mutually exclusive by construction. Do not require an `il-ex-1-exempt:` tag on
sites that already pass arm 2.

**Scope of XD-6 versus XD-1–4:** XD-6 tightens the gate for the six owner paths
(`tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`,
`services/feedback.py`) independently of XD-1–4. XD-1–4 fix files outside the owner paths
(`lifecycle_hooks.py`, `keys.py`, `plan_panel.py`, `widget.py`); those files are not scanned by the
owner-path gate. Note: XD-3's standalone AST scan of `plan_panel.py` lives in
`test_exception_discipline_pass.py` (not the owner-path gate). XD-6's gate covers only the six
owner paths listed above. Before merging XD-6, audit the six owner paths separately for any bare-pass
`except Exception` sites that will be newly flagged under the tightened arm logic, and either
migrate them or tag them `il-ex-1-exempt: intentional_fire_and_forget` in the same commit. Do NOT
assume XD-1–4 have cleared all owner-path sites — the owner paths are a distinct scan scope.

**XD-6 extends `test_invariants.py`** by modifying the `_il8_violations` function (the gate
function that drives `TestIL8ExceptHandling.test_no_silent_swallows_in_owner_paths`). New test
function: `test_il8_broad_exception_requires_log_or_narrow` in the existing
`TestIL8ExceptHandling` class.

### Tests

- Gate extends `TestIL8ExceptHandling` in `test_invariants.py` via new function
  `test_il8_broad_exception_requires_log_or_narrow`.

---

## Implementation order

1. XD-5 (vocab widen) — landlord; must land first so XD-2's new tags don't break IL-8.
2. XD-1, XD-2, XD-4 (small file diffs) — can land together after XD-5.
3. XD-3 (largest — plan_panel audit).
4. XD-6 (gate tightening, MUST follow 1-4 to keep CI green; per `feedback_hygiene_pass_silent_deletions.md` enumerate every newly-flagged site and migrate in same commit).

## Test file layout

```python
# tests/tui/test_exception_discipline_pass.py
class TestXD1Lifecycle: ... # 1
class TestXD2Keys: ... # 1
class TestXD3PlanPanel: ... # 1 (gate)
class TestXD4Composer: ... # 1
class TestXD5Vocab: ... # 2
# Total: 6
# XD-6 lives in test_invariants.py → TestIL8ExceptHandling.test_il8_broad_exception_requires_log_or_narrow
```

## Risk note

This spec widens an invariant gate. Per `feedback_hygiene_pass_silent_deletions.md` and the pre-enumeration done in XD-6 above,
before merging XD-6:
1. Run the new gate against only the six owner paths.
2. For each flagged site: the site catches `except Exception` without logging and without `intentional_fire_and_forget`. Fix by adding `_log.exception(...)` or narrowing the type. Do NOT assume XD-1/2/3/4 will clear owner-path sites — those specs touch different files.
3. Any site not covered by steps 1-2 must be migrated or tagged `il-ex-1-exempt: intentional_fire_and_forget` IN THE SAME COMMIT as XD-6.
4. Do NOT delete silent-swallow code paths — fix them. The gate landing with zero failures is the merge precondition.
