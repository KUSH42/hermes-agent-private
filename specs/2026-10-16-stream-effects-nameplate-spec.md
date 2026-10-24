# Streaming effects: one prepared nameplate frame

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/motion-concept.md`, CHROME layer, M-1 through M-3,
M-5 and M-7 (DRAFT)
**Addresses:** audit F10
**Test file:** `tests/tui/test_nameplate.py`
**Estimated tests:** 4

## Summary

Prepare a nameplate appearance once per state revision. Reuse it across
visible title rules without changing animation timing or shared frame data.

## Scope and owners

`Nameplate` owns animation state, palette, and the proposed prepared frame.
`TitledRule` consumes that frame. `AnimationClock` retains eligibility and
refresh coalescing. This spec does not add a title-rule registry, change
compositor traversal, or add another color/sine implementation.
The [index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SEN-1 — Reuse prepared appearance across title rules

The audit establishes repeated construction in source. It does not measure
live fan-out cost; measurements precede any broader optimization claim.

### Problem

`hermes_cli/tui/widgets/nameplate.py:441` advances one state but refreshes
multiple rules. Each rule can call `render` again. `_render_active_pulse:418`
and beat renderers near line 780 repeat sine, interpolation, Style lookup,
and Rich Text construction for the same sampled frame.

### Fix

Keep one current prepared Text per Nameplate instance. Invalidate it when
tick/sample, state, target/active text, effect options, or palette changes.
Include synchronous setters and skin changes even when no clock tick runs.
Resolve palette styles once for the current palette revision. Retain the
existing interpolation and rounding; helper migration is a separate visual
change under motion concept M-7. Build appearance lazily on the first render
request for the current revision, then reuse it for other rules. Keep one
palette and one frame; never retain a history of ticks or titles.

Inspect `TitledRule` composition before choosing the return strategy. Use a
copy at the consumer boundary if that consumer adds or changes spans.
No caller can mutate the owner's prepared frame or another rule's output.
Copy cost remains in benchmark results. Keep `_frame_visible` and compositor
eligibility behavior: a hidden nameplate can serve visible linked rules,
but an owner with no visible consumers performs no periodic preparation.
Do not alter traversal unless measured evidence supports a separate change.

| Event | Expected prepared-frame behavior |
| --- | --- |
| Three rules render the same revision | One expensive frame construction |
| Animation advances | First consumer rebuilds once |
| Skin or target text changes without a tick | Next consumer sees updated content |
| One consumer mutates its result | Other consumers and cached frame stay exact |
| All linked rules hidden | No periodic frame preparation |
| Unmount or remount | Clear old prepared content and palette state |

### Acceptance criteria

SEN-1-AC1: Through mounted Nameplate and one, three, and ten visible
TitledRules, drive startup, active pulse, morph, glitch, idle pulse, and
shimmer states. Count expensive appearance construction and actual render
calls separately. For each state revision, at most one construction occurs
regardless of consumer count. Compare text/spans with the pre-change
reference at fixed sampled state. Exercise skin/text changes without a tick,
consumer mutation, hidden rules, and remount. Verify the four tests below;
record counts in `stream-effects-verification/nameplate.md`.

SEN-1-AC2: On the same host and interpreter, benchmark one, three, and ten
mounted consumers before and after. For each state and consumer count, run
one warm-up, then 30 paired samples with identical sampled state. Each sample
advances to a new controlled state revision, then renders every consumer
once. Start timing before the first lazy construction; include construction,
Text copies, style preparation, and title composition. Exclude the controlled
state advance from rendering time on both sides. Calculate P95 as the 29th
value of 30 ascending samples (nearest-rank method). Apply each target
separately to each state and consumer count. At ten
consumers, require at least 75% fewer expensive constructions. Require P95
total title rendering no greater than baseline plus 0.5 ms for one consumer,
and no greater than baseline for three and ten consumers. Record all samples
and hidden-owner callback counts. No live CPU claim follows until SEA-3.
These are proposed acceptance targets, not measured improvements.

### Tests (4)

These checks target repeated work and cache correctness.

- `test_sen_visible_rules_share_one_prepared_revision` — checks fan-out
  and fixed-state visual equivalence.
- `test_sen_skin_and_text_changes_invalidate_without_tick` — prevents stale content.
- `test_sen_consumer_mutation_cannot_change_shared_frame` — protects cache ownership.
- `test_sen_hidden_and_remounted_owners_release_preparation` — prevents idle work
  and stale retained state.

## Implementation order

Use [STE-T7](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Run this bounded baseline and final set, with single-test checks between.
Benchmark fan-out separately from functional tests.

```bash
scripts/run_tests.sh tests/tui/test_nameplate.py tests/tui/test_frame_scheduler.py -q
```

## Verification evidence

Mounted functional checks and the paired benchmark now verify both criteria.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEN-1-AC1 | passed | `bc67931a571` plus SEN task diff | Linux; Python 3.11.13; mounted Textual | Four named SEN checks, individually and in final bounded run | [SEN evidence](stream-effects-verification/nameplate.md): six states, 1/3/10 rules, snapshots, setters, mutation, hidden and remounted owners pass | Full default suite excluded; SEA-3 remains separate |
| SEN-1-AC2 | passed | Same base plus SEN task diff | Same host and interpreter; mounted consumers | One warm-up and 30 alternating pairs per cell | [Raw samples](stream-effects-verification/nameplate-samples.json): all 18 cells meet P95 bounds; ten consumers use 90% fewer constructions | Combined live CPU remains SEA-3 acceptance |

## Rollout and recovery

No data or config migration occurs. Revert the cache and consumer-copy
change together if output or invalidation differs. Keep source animation
state unchanged. Existing best-effort refresh catches in Nameplate need
reporting during implementation; changed catches must retain a reason or
log the traceback under project rules.

## Open decisions

None. The user approved the bounded per-instance cache and benchmark
targets on 2026-10-16, subject to review fixes. The copy boundary follows
the required consumer inspection; the nonmutation requirement is fixed.
No new concept clause is needed for caching existing appearance within
its current owner.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SEA-3 owns combined terminal performance, including nameplate contention.
