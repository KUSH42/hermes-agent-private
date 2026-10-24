# Streaming effects: character pacing

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/motion-concept.md`, M-3 and M-6 (DRAFT v0.2);
`docs/streaming-concept.md`, I-1 and I-2
**Addresses:** audit F4
**Test file:** `tests/tui/test_character_pacer.py`
**Estimated tests:** 6

## Summary

Deliver the requested character rate on the shared frame clock. Bound
catch-up after a stall without losing, repeating, or reordering input.

## Scope and owners

`CharacterPacer` owns deadline accounting. `AnimationClock` owns callbacks
and frame cadence. Live-line, code, and proposed archive consumers use the
same pacer. Search all `CharacterPacer` callers before implementation.
This spec changes no global frame frequency or scheduler deadline policy.
The [index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SEP-1 — Count all characters due at a deadline

The audit's fake-clock probe reveals 62 characters over two seconds at
60 characters per second (cps). The expected steady rate is approximately
120 characters. These are probe results, not terminal measurements.

### Problem

At `hermes_cli/tui/character_pacer.py:235`, the due calculation omits the
character at the deadline. The guard at line 230 mistakes ordinary 30-Hz
batching for a stall. The subscription at line 183 requests 60 Hz, while
`FRAME_POLICY` runs at 30 Hz.

### Fix

Keep the existing deadline model. When the buffer changes from empty to
nonempty, anchor the first deadline to the injected monotonic clock. On a
callback, count the deadline character plus all elapsed character intervals.
Use a documented floating-point tolerance sufficient for exact fake-clock
boundaries; do not add an extra character outside the due count.

Define the catch-up horizon in `character_pacer.py` as the larger of two
shared frame periods and two character intervals. Obtain the frame period
from the attached clock's policy; use the fallback timer interval only for
a standalone host. Clamp overdue time to this horizon before counting due
units. Advance from the clamped deadline by the number actually emitted.
Discard excess time credit, never buffered text.

At most `1 + floor(cps * catch_up_horizon)` deque units leave on one
callback. Ordinary jitter inside that horizon retains fractional credit.
Atomic ANSI tokens remain indivisible deque units; this preserves their
existing accounting. Plain-text rate assertions exclude ANSI units.
Use monotonic time throughout. Retain the existing no-app and zero-rate
pass-through paths, failure logging, and lifecycle release.
Bind each scheduled callback to its subscription generation. `stop` and
`flush` invalidate that generation before releasing the handle. A queued
callback from a retired subscription returns without revealing text.

| Input or event | Condition | Expected |
| --- | --- | --- |
| Buffered plain text | Continuous 30-Hz callbacks | Requested rate, within one character of the deadline model |
| One-second callback gap | Buffer remains nonempty | One bounded batch; excess time credit discarded |
| Empty buffer, then new text | Arbitrary idle duration | New deadline; no idle credit |
| `flush()` | Buffered text exists | Emit remaining text once and release subscription |
| `stop()` | Owner retires | Release subscription; no reveal callback from a stale scheduled tick |
| Atomic ANSI token | Deadline permits one unit | Emit the full token; never emit an escape prefix |

### Acceptance criteria

SEP-1-AC1: Feed 1,024 plain characters through `feed` with a real shared
clock and injected time. Advance 60 frames over two seconds, then repeat
with irregular intervals of 20, 40, and 40 ms. At 30, 60, and 120 cps,
the revealed count differs from the due-deadline count by at most one.
The due-deadline count includes the initial immediate deadline. Input order
is exact, and no text disappears. Verify through the six tests below and
record the fake-clock schedule in `stream-effects-verification/pacing.md`.

SEP-1-AC2: Feed mixed plain text and complete ANSI tokens, introduce a
one-second stall, then invoke `flush` and `stop` through their public APIs.
The stall batch stays within the formula above. Flush emits all pending
units once; repeated flush emits nothing. After stop and owner removal,
a previously queued callback emits nothing. Verify subscriptions return
to baseline. Record the command, revision, and results in the same evidence.

### Tests (6)

The tests use fake monotonic time to make rate and lifetime failures exact.

- `test_sep_rate_matches_deadlines_on_shared_clock` — checks all three rates.
- `test_sep_jitter_preserves_fractional_credit` — prevents cumulative drift.
- `test_sep_stall_limits_batch_without_losing_text` — protects UI latency.
- `test_sep_idle_restarts_without_accumulated_credit` — prevents idle bursts.
- `test_sep_flush_and_stop_release_projection` — prevents stale delivery.
- `test_sep_atomic_ansi_survives_bounded_batches` — prevents broken escapes.

## Implementation order

Use [STE-T3](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Run the baseline and final bounded set with this command. Run each changed
test alone between those passes using its full node ID.

```bash
scripts/run_tests.sh tests/tui/test_character_pacer.py tests/tui/test_timer_pacer_lifecycle.py tests/tui/test_frame_scheduler.py -q
```

## Verification evidence

Fake-clock checks pass. Terminal results belong to SEA-3.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEP-1-AC1 | passed | `bd3df504454` plus pacer and test changes | Real `AnimationClock`, fake monotonic time; Python 3.11.13, Textual 8.2.8 | Bounded command above; each new test alone | [pacing.md](stream-effects-verification/pacing.md): 66 passed; rate and jitter within one char at 30/60/120 cps | Terminal smoothness deferred to SEA-3 |
| SEP-1-AC2 | passed | Same | Same shared-clock harness | Stall, flush, ANSI, and retirement cases | Same evidence: stall batch equals the clamp; stale callbacks reveal nothing; subscriptions return to 0 | Three callers use only the public API; three pre-existing caller-test failures stay open |

## Rollout and recovery

There is no data migration. Revert the bounded pacer change if rate or
lifecycle checks fail. Do not change the shared frame rate as a fallback.
Record terminal performance under SEA-3 before claiming smoother output.

## Open decisions

None. The user approved the frame-aware catch-up formula on 2026-10-16.
Motion concept v0.2 M-6 records it and cites SEP-1 as owner.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SEA consumes this pacing contract by reference.
