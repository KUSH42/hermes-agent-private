# TUI Spec 39 — Deferred gate widenings + v6 logic-bug residue

**Date:** 2026-05-15
**Status:** IMPLEMENTED (commits `7227f4793` + `13f5c51a3` + `92a0b6b89`; merged to feat/textual-migration 2026-05-16)
**Branch base:** `feat/textual-migration` (current HEAD: `239179a29`)
**Severity:** MED throughout (no RED gates at HEAD; this spec is scope-hole + logic-bug cleanup)
**Estimated tests:** ~17

---

## Why this spec exists

Spec 38 closed all six RED invariant gates and shipped the procedural CI fix.
Several bucket-B widenings and the residual v6 logic-bug list were explicitly
deferred so Spec 38 could land focused. Spec 39 picks up that residue.

This spec covers:
1. Bucket B gate-internal AST widenings (B2/B3/B5/B8/B9/B10) — each needs a
   one-shot pre-flight scan and a bounded caller migration.
2. B6 clause-b — wire three motion-loop consumers to the SPEC-MOT-CONSUMERS
   registry (`CompletionList._advance_shimmer`, `ImageBar._step`,
   `AnimatedEmojiWidget._advance_frame`).
3. C3 / C5 orphan triage.
4. Residual v6 logic bugs flagged by the audit (STR6-1, STR6-2, STR6-3, CMO6-3,
   SKN6-1).

Each item is independent and lands in its own commit. If any pre-flight count
exceeds the R5 cap, that item splits into its own sub-spec.

---

## Pre-flight requirement (carried over from Spec 38 R5)

For every gate widening below, the implementer must run the widened gate as a
one-shot scan **before writing the caller migration**, count the violations, and
update this spec with the actual count. The number listed is the v6-audit
estimate, not a contract.

If a widening's pre-flight count exceeds **30 sites**, split that item into its
own sub-spec — Spec 39 stays small.

---

## Bucket B (deferred from Spec 38)

### B2 [MED] — ILSTREAM-2 chokepoint-set broadening (Spec 38 §B2 deferred)

**Source:** v6 STR6-10/11.
**Current state:** `TestILSTREAM2.test_commit_methods_call_commit_with_ring` walks
methods named `_commit_to_log*` and requires each to call `self._commit_with_ring`.
The companion ring-mutation gate inspects only `_dup_body_ring.append` outside
the `_commit_with_ring` body.

**Audit gap:** mutations to `_log_texts` and `_log_plains` (parallel
backing arrays) and direct ring writes inside `_apply_write_to_log` are
covered today only by case-by-case `il-stream-2-exempt` tags. New code paths
(`write_inline`-side caches, future `_rewrite_inline`-style helpers) could grow
unchecked.

**Fix (two sub-changes):**
1. Widen the chokepoint-set used by the ring-mutation gate to:
   ```python
   _RING_CHOKEPOINTS = {
       "_commit_with_ring",
       "_apply_write_to_log",  # has its own il-stream-2-exempt tags today
   }
   ```
   and extend the mutation pattern from `_dup_body_ring.append` to also match
   `_log_texts.append`, `_log_plains.append`, `_source_ops.append`,
   `_log_texts[...] = ...`, `_log_plains[...] = ...`. Each newly-flagged site
   inside a chokepoint stays silent; sites outside need an `il-stream-2-exempt:`
   tag with a one-line reason.
2. Pre-flight: run the widened gate. Expected sites (audit estimate, verify):
   - `_commit_with_ring`: 1 `_log_texts.append`, 1 `_dup_body_ring.append` (existing)
   - `_apply_write_to_log`: 2 ring touches + 1 `_log_texts[i] = ...` (existing,
     already tagged)
   - Expected new flags outside the chokepoint set: 0.

**Tests (~2):**
- `test_b2_widened_chokepoint_set_silences_log_texts_writes`
- `test_b2_synthetic_log_texts_append_outside_chokepoint_flagged`

---

### B3 [MED] — ILCYCLE-1 extended to cover ResultKind cycle definitions

**Source:** v6 TB6-2.
**Current state:** `TestILCYCLE1` (test_tool_blocks_v.py:81) guards against
rogue `RendererKind` literal sequences outside `RENDERER_KIND_CYCLE`
(`body_renderers/__init__.py`). There is a parallel cycle definition for
`ResultKind` in `tool_panel/_actions.py:_build_cycle_kinds` — the function
that builds the ordered list of `ResultKind` values for the kind-cycle action
— but no gate enforces it as the single source of truth for `ResultKind`
sequences.

**Fix:** extend ILCYCLE-1 with a second clause that gates `ResultKind`.
`_build_cycle_kinds` (in `tool_panel/_actions.py`) is the single source of
truth for `ResultKind` sequences of ≥3 members. Any other module that defines
a `ResultKind` literal sequence of ≥3 members must have an
`il-cycle-1-exempt:` tag. `_next_kind_label` (also in `_actions.py`) may
reference `ResultKind` values by name but must not define a new ordered
sequence — add it to the gate's allowlist so inline single-value references
inside it are not flagged as rogue sequences.

Note: `RendererKind` and `ResultKind` are separate enums; the existing
RendererKind clause is unchanged.

**Tests (~1):**
- `test_b3_ilcycle_walks_result_kind_cycles`

---

### B5 [MED] — ILSKIN-APPLY-1 widening

**Source:** v6 SKN6-1.
**Current state:** ILSKIN-APPLY-1 (test_skin_animation_v.py:741) walks
`_apply_*` / `apply_*` methods and requires each to walk the skin-consumers
registry. Does not include `services/theme.py:_apply_override_dict`. Also does
not enforce that `ThemeManager.load()` calls `apply()` before returning.

**Fix (two sub-changes):**
1. Add `services/theme.py` to the gate's scan set so `_apply_override_dict`
   is enforced like other `_apply_*` methods.
2. Add a new gate `test_b5_theme_manager_load_calls_apply`: parse
   `theme_manager.py:ThemeManager.load`, assert every return path is preceded
   by a `self.apply(...)` call (or has an `il-skin-apply-1-load-exempt` tag).

**Pre-flight cap:** R5 cap = 5; expect 1 site (`_apply_override_dict`).

**Tests (~2):**
- `test_b5_ilskin_apply_rejects_load_without_apply`
- `test_b5_apply_override_dict_walks_skin_consumers`

---

### B6 clause-b [HIGH] — wire 3 motion-loop consumers to the registry

**Source:** v6 SKN6-3.
**Sites:**
- `tui/completion_list.py:VirtualCompletionList._advance_shimmer`
- `tui/widgets/image_bar.py:ImageBar` (shimmer path — `_step` is a local
  closure inside the shimmer-start method, not a class method)
- `tui/emoji_registry.py:AnimatedEmojiWidget._advance_frame`

**Fix:** each site must:
1. Call `self.app.motion.should_animate_widget(self, ch, tier)`
   before scheduling the animation.
2. Call `self.app.motion.register(ch)` immediately before starting
   and `self.app.motion.unregister(ch)` when stopping (use
   `try/finally` so teardown always fires). Do not leak registrations across
   reload.

For `ImageBar`: `_step` already calls `_motion.should_animate(...)` on the
surrounding method (pre-registration check); the migration converts that
call to `should_animate_widget(self, ch, tier)` and adds `register`/
`unregister` around the `set_interval` call. No need to promote `_step` to
a class method — the surrounding method owns the lifetime.

Subscribe to `ReducedMotionChanged` via `on_reduced_motion_changed` on each
widget class (or verify the class already inherits this from a parent in
`_PARENT_ALLOWLIST`) so the ILMOTION-SUB-1 gate stays green.

**Verification:** ILMOTION-SUB-1 clause (b) is documented in the gate's
docstring (`test_skin_animation_v.py:TestILMotionSub1Gate`) but the AST
walk that implements it (`_get_motion_loop_classes`) only walks for
`_pulse_step` methods (clause a). This commit implements clause (b): add
an AST walk that detects classes calling `set_interval(...)` with a
callback referencing `_animate`, `_pulse`, or `_step`, and asserts each
such class also defines `on_reduced_motion_changed`. Add the three
migrations and the clause-b assertion in the same commit.

**Tests (~1):**
- `test_b6_ilmotion_sub_clause_b_implemented`

---

### B8 [MED] — ILSERVICE-1 class enumeration

**Source:** v6 SVC6-1/2.
**Pre-flight:** scan `app.py` + `services/*.py` for `self._<name> = SomeService(...)`
assignments. Audit named three bypasses (`_session_mgr`, `_theme_manager`,
`_pane_manager`); R5 cap is 5. If pre-flight surfaces >5, split.

**Fix:** widen ILSERVICE-1 to require `register_service(...)` or
`il-service-exempt:` tag on every such assignment. Migrate the 3 named
bypasses.

**Tests (~2):**
- `test_b8_ilservice_enumerates_classes`
- `test_b8_ilservice_fresh_service_without_register_caught`

---

### B9 [MED] — ILSUPER-CHAIN-1 transitive `_WIDGET_BASES`

**Source:** v6 HYG6-4.
**Pre-flight:** resolve `_WIDGET_BASES` transitively to include any class whose
MRO traverses `Static`, `Vertical`, `Horizontal`, `Container`,
`ScrollableContainer`, `RichLog` and their descendants. Audit estimated ~25
widgets newly in scope; R5 cap = 30. If pre-flight surfaces >30, split.

**Fix:** widen the gate, then sweep newly-flagged bare
`super().on_mount()` / `super().on_unmount()` and either migrate to the safe
pattern or `il-super-chain-1-exempt`-tag with a reason.

**Tests (~2):**
- `test_b9_ilsuper_chain_widget_bases_transitive`
- `test_b9_fresh_static_subclass_missing_super_chain_caught`

---

### B10 [MED] — Deferred-callback `is_mounted` discovery

**Source:** v6 HYG6-5.
**Pre-flight:** extend `_collect_timer_callbacks` (test_is_mounted_sweep.py:323)
to detect `call_after_refresh(self.X)`, `call_later(self.X)`,
`set_timer(_, self.X)` targets in addition to `set_timer`/`set_interval`
schedulers. Audit named ~15 unguarded targets; R5 cap = 20.

**Fix:** add each discovered target to `_guarded_methods.py` REGISTRY.
Migrate or tag.

**Tests (~1):**
- `test_b10_deferred_callback_walker`

---

## Bucket C residue

### C3 [MED] — `summary_line` "(no output)" stub cleanup

**Source:** v6 TB6-7.
**Fix:** the contract (base.py:103-117) is "return `None` to opt out; `str`
for a real summary". Concrete renderers whose `summary_line` return type is
declared `-> str` (not `-> str | None`) and that return `"(no output)"` as a
sentinel need two changes:
1. Return `None` instead of `"(no output)"`.
2. Update the return type annotation to `-> str | None`.
Renderers that return a real summary string (not a sentinel) are unchanged.
Audit all concrete renderers in `hermes_cli/tui/body_renderers/`.

**Tests (~1):**
- `test_c3_summary_line_returns_none_when_absent`

---

### C5 [LOW] — Spec 04 passthrough alias spot-check

**Source:** v6 SVC6 walk.
**Fix:** spot-check the Spec 04 aliases listed in the project memory file
`~/.claude/projects/-home-xush--hermes-hermes-agent/memory/project_spec04_app_shrink.md`;
delete any with zero callers.

**Tests:** none new — coverage is by deletion.

---

## Residual v6 logic bugs (audit-confirmed)

These are real user-visible bugs surfaced by the v6 audit. Each lands in its
own commit. Test coverage is positive (reproduce the bug, assert the fix).

### LOG-STR6-1 [HIGH] — `_commit_with_ring` ring drift between kinds

**Source:** v6 STR6-1.
**Site:** `response_flow.py:_commit_with_ring` — populates `_dup_body_ring` for
both `prose` and `tool` kinds but the dedup check at the top of the method
only inspects when `kind == "prose"`. Tool kinds therefore poison the ring
without ever benefitting from it.

**Fix (option A — minimal):** restrict ring writes to `kind == "prose"`. Tool
kinds skip both read and write.

**Fix (option B — broaden):** restrict the ring's dedup check to also fire on
tool kinds. This would change observable streaming behaviour and needs
spec-team approval; default to option A.

**Test:**
- `test_str6_1_tool_kind_does_not_pollute_dup_body_ring`

---

### LOG-STR6-2 [MED] — `_rewrite_inline` mutates widget while `write_inline` returns False

**Source:** v6 STR6-2.
**Site:** `tui/widgets/prose.py:InlineProseLog.write_inline`. Three paths
return without having committed a new line, but one of them mutates first:
- Line 105 (reflow-queue path): bare `return` returning `None` — callers
  treating the return value as bool see a falsy `None` and assume no write
  occurred, which is correct (the write is queued), but the `-> bool` signature
  is violated.
- Lines 115-117 (index-collision path): calls `self._rewrite_inline(...)` then
  `return False` — widget IS mutated but caller sees False.
- Lines 150-153 (prefix-extension path): same pattern as 115-117.

The last two paths are the core bug: mutation happened but caller believes it
did not.

**Fix:** make `write_inline` atomic — each early-return path must be a
true no-op (return False) or a committed write (return True). Changes:
1. Lines 115-117: instead of calling `_rewrite_inline` then returning False,
   skip the call entirely and `return False`. (The rewrite is an optimisation
   that avoids counter increment; making it a no-op is safe — the caller will
   re-emit the line on the next tick.)
2. Lines 150-153: same — remove the `_rewrite_inline(...)` call; `return False`.
3. Line 105 (queue path): change bare `return` to `return False` to satisfy
   the `-> bool` type contract. Semantics unchanged — the write is queued and
   the caller correctly treats falsy as "no new line committed".

**Test:**
- `test_str6_2_write_inline_returns_false_when_no_mutation_occurred`

---

### LOG-STR6-3 [MED] — default AGENT shimmer path bypasses width trimming

**Source:** v6 STR6-3.
**Site:** `tui/streaming_microcopy.py:microcopy_line()` — the `ToolCategory.AGENT`
branch (lines 292-302). When `reduced_motion` is False, the path calls
`_thinking_shimmer(...)` and returns the `Text` result directly. Every other
category branch (BROWSER, DEFAULT, VALUE, UNKNOWN) passes its result through
`_trim_segments_for_width(segments, elapsed_s, stall, width)` before returning.
The `width` parameter is already passed by the caller (`_streaming.py:762`) but
is ignored by the AGENT branch. On narrow terminals the shimmer text overflows.

**Fix:** `_trim_segments_for_width` expects `list[tuple[str, str]]` — plain text plus
style string. The `Text` returned by `_thinking_shimmer` is multi-span and
cannot be directly wrapped in that format. The correct approach:

```python
result = _thinking_shimmer(shimmer_phase, state.elapsed_s, colors=colors)
if stall is not None:
    result.append_text(stall)
from rich.cells import cell_len
if width > 0 and cell_len(result.plain) > width - 2:
    # Overflow on narrow terminal: fall back to static text through width trim
    segments = [("thinking…", _VALUE_STYLE)]
    segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
    return _microcopy_text(segs_w, elap_w, stall_w)
return result
```

This preserves the animation on terminals with adequate width and degrades
gracefully to the same static-text trim path used by reduced-motion mode.

**Test:**
- `test_str6_3_agent_shimmer_respects_width_budget`

---

### CMO6-3 [MED] — `AnimConfigPanel` / `AnimGalleryOverlay` dismiss stashes draft but never restores

**Source:** v6 CMO6-3.
**Site:** both overlays inherit `_DraftStashMixin` (moved to
`_composer_shared.py` in Spec 38 A4). They call `_stash_draft_before_inject`
on open but no corresponding `_restore_draft_after_dismiss` on dismiss. User
loses their draft.

**Fix:** add `_restore_draft_after_dismiss` to the dismiss path on both
overlays. Verify via overlay-close → composer-has-stashed-text assertion.

**Test:**
- `test_cmo6_3_anim_overlays_restore_draft_on_dismiss`

---

### SKN6-1 [HIGH] — `ThemeManager.load()` returns success without calling `apply()`

**Source:** v6 SKN6-1 (Spec 39 §B5 widens the gate to catch future regressions;
this item is the actual call-chain fix).
**Site:** `theme_manager.py:ThemeManager.load` has an early-return path where
the new skin is loaded into memory but `apply()` is not called before the
return. The caller treats this as a successful skin switch; the user sees the
previous skin still in effect.

**Fix:** every successful-return path in `load()` must call `apply()`. The B5
gate (Spec 39 §B5) catches future regressions.

**Test:**
- `test_skn6_1_load_calls_apply_on_every_success_path`

---

## Out of scope

Anything not enumerated above is out of scope. If the audit's slice files name
items not appearing here, they were intentionally left for Spec 40+.

---

## Convergence criteria

1. All gates listed in Spec 38 convergence criteria stay green
   (`tests/tui/test_invariants.py` + `test_hygiene_v.py` + `test_is_mounted_sweep.py`).
2. The new tests added by this spec (~17) are green.
3. The v6 audit slice files (`/home/xush/.hermes/audit-v6-2026-05-15/`) can be
   updated to mark each item resolved-by-Spec-39 (audit hygiene; not test).
4. The new `tui-invariants.yml` CI job is green on the resulting branch.

Stop only at 4/4.

---

## Landing order

1. **B6 clause-b** first — it depends on no other item and gives an early win.
2. **B2 / B3 / B5 / B8 / B10** in any order; each is independent.
3. **B9** last in the B-bucket — largest potential migration sweep; landing
   late means the previous wins are already shipped if B9 has to split.
4. **C3 / C5** after B.
5. **Residual logic bugs** (LOG-STR6-1..3, CMO6-3, SKN6-1) interleaved with B
   work. Each has its own commit.

Do NOT bundle multiple items into one commit unless they share a test or a
file. Each item is independently revertable.
