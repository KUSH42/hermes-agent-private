# Transcript resume — Browse before model-context restoration

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `850b2de741f61889aff3cc9de777c5c6d25e3704`
**Concept owners:** `docs/output-history-c.md`, Contract owners;
`docs/output-history-b.md`, Owners and behavior; `docs/streaming-concept.md`, I-1.
**Addresses:** MEDIUM eager model-message restoration during session resume.
**Test file:** proposed `tests/tui/test_transcript_resume_readiness.py`;
existing `tests/tui/test_transcript_sessions.py`.
**Estimated tests:** 12 functional cases and one measurement matrix.

## Summary

Open the stored transcript before decoding the complete model conversation.
Restore complete model context before any operation that reads or changes it,
so resume preserves answers, tool pairs, and provider replay items.

## Scope and owners

`HermesCLI` owns model-context readiness and the conversation list.
`SessionsService` owns the Textual resume presentation. `TranscriptService`
retains session-transition barriers and archive generation ownership.
`SessionDB.get_messages_as_conversation` remains the canonical replay decoder.
`AIAgent` continues to receive a complete conversation list.

Execution follows the [remediation index](2026-10-18-transcript-history-remediation-index.md#implementation-order).
The change covers the supported Textual startup resume and `/resume` paths.
Keep non-TUI callers' eager semantics; do not change the shared decoder or
provider payload format merely to optimize browsing. Gateway behavior is
outside scope. No message truncation, summarization, new context window,
capacity reduction, or claim of bounded whole-process memory belongs here.

Recommend an approved amendment to output history C for separate archive and
model-context readiness. That reference must own the shared readiness boundary
for commands, initialization, and session transitions. The state names below
are implementation-local proposals; no new concept is needed. This draft
changes no concept or approved reference.

## THR-1 — Separate browse readiness from context readiness

### Problem

`hermes_state.py:2784-2859` fetches and decodes all model messages, reasoning,
and provider replay fields. `cli.py:8796-8816` calls it before `/resume`
finishes and stores the result in `conversation_history`.
`_preload_resumed_session` at lines 7285–7360 and `_init_agent` at lines
5247–5275 also restore eagerly. `SessionsService.resume_session` at line 665
calls the CLI resume handler. Archive eviction cannot release this model list.
The charged display-payload bound does not bound process memory.

### Fix

For supported Textual resume, validate and resolve the target session first.
Keep existing same-session and missing-target behavior before transition gating.
Commit/drain the prior archive through its existing barrier, then bind and
present the target archive's bounded latest page and one resume banner.
Use session metadata for that banner; do not load the conversation for recap
or count text. If metadata lacks an exact count, omit the count. Archive
preparation under THQ can report preparing without claiming empty history.

Introduce explicit CLI-owned context states: pending, loading, ready, and
failed, tied to `(resolved_session_id, session_generation)`. An empty list
cannot represent pending readiness. Do not call the replay decoder during
browse-only resume, archive search, scroll, copy, or export of archive data.
Do not schedule speculative context restoration in the background. Once the
old turn is drained, release the old CLI/agent conversation references during
binding; never reuse old-session context for the new target.

Provide one CLI-owned readiness gate for operations that need model history.
Before modifying implementation, inventory every read/write of
`conversation_history` and distinguish archive-only actions from model-context
consumers. Route every model-context consumer through this gate, including
normal send, retry, undo, fork/branch, compression, memory commit, model-history
save/export, side questions, and agent initialization. Display-only counters
use metadata or state text. This inventory is implementation evidence; it
must name every remaining unguarded access and explain why it is safe.

The gate runs one shared restore per session generation in a worker. Concurrent
consumers wait on that restore. Show **Restoring model context…** while waiting;
keep archive browsing and cancellation responsive. Before new input mutates
`conversation_history`, restore through the existing decoder, retain its
sanitization and provider-specific fields, and filter `session_meta` exactly
as the current CLI does. Preserve ordering, tool-call pairs, compression
resolution, and ancestor inclusion semantics. Do not add ancestors where the
current CLI excludes them. Publish the complete result atomically after a
session-generation check. Synchronize agent session state and
`_last_flushed_db_idx` only after publication, using the existing persistence
contract. Append queued new input once, after readiness, to prevent duplicate
user messages or writes during restore.

Do not use `not conversation_history` as `_init_agent`'s resume test. A ready
empty session and a pending restore are distinct. A failed restore leaves
archive browsing usable, logs a traceback, and shows **Context restore failed ·
Retry**. It sends no provider request and persists no queued input. Keep that
input available to retry or cancel. Retry starts one new restore attempt.

A session switch, `/new`, or close invalidates the pending consumer and restore
publication token. Discard late results after the worker completes. Prevent
new model turns until the new session's own gate is ready. If the caller
cancels a pending operation, discard that operation's queued input; do not
invoke the provider later. Shared decoding can finish safely without publishing
a result to a different session.

| State or action | Expected behavior |
| --- | --- |
| Resume for archive browsing | Latest bounded archive page; context pending; no full-message decode |
| First model-context consumer | One restore; complete replay before input mutation or provider call |
| Concurrent consumers | Share restore; preserve existing per-session command serialization |
| Ready empty session | Ready state; no repeated restores |
| Restore fails | Browse remains usable; no provider call/write; explicit Retry |
| Session changes or user cancels | Old operation cannot publish context, input, or provider calls |
| Non-TUI resume | Existing eager behavior and decoder semantics remain unchanged |

### Acceptance criteria

Use real temporary `SessionDB` instances and synthetic tool/reasoning bodies.
The measurement target is browse readiness independent of full model decoding,
not a smaller model context after restoration.

- **THR-AC1:** Resume through both supported Textual startup and `/resume`.
  Seed 100, 1,000, and 10,000 model messages, with corresponding archive data.
  Hold the replay decoder behind an event. The archive must paint, accept
  navigation/search, and show the resume banner before that event releases;
  browse-only work must make zero decoder calls. Same/missing sessions retain
  the current viewport. Any eager full-message fetch/decode fails.
- **THR-AC2:** Through normal send and parameterized model-history commands,
  trigger a pending restore. Capture the complete conversation passed to a
  fake provider and compare it with the current eager decoder output plus
  the single new input where applicable. Include tool pairs, reasoning,
  provider replay items, an empty session, and a compressed descendant.
  Assert one restore and no provider call or durable input write before
  readiness. Lost fields, changed ancestor semantics, or duplicate input fail.
- **THR-AC3:** Inject decoder failure, retry, concurrent consumers, operation
  cancellation, and a session switch during decoding. Use public command
  entry points with event-controlled workers. Assert a terminal loading/error
  state, preserved browsing/input, correct generation ownership, and no
  stale provider call or context publication. Include the consumer-access
  inventory and eager non-TUI regression results in evidence.
- **THR-AC4:** Run the three message counts with short bodies and with 32 MiB
  aggregate synthetic tool/reasoning bodies. Record monotonic durations from
  resume request to first archive paint, browse-ready controls, restore start,
  restore completion, and first eligible model dispatch. Record whole-process
  resident memory and Python allocation peaks separately before resume,
  after browse, and after restoration. Run without concurrent benchmark work;
  retain machine, Python/Textual, source hashes, raw samples, and query trace.
  Pass only when browsing precedes any full model decode, browse-only work
  respects existing archive policy bounds, replay equality from AC2 holds,
  and parent TVV checks pass. Report absolute latency and memory without
  inventing a whole-process memory limit or claiming restore cost vanished.

### Tests

Parameterize these names for the 12 functional cases. The measurement matrix
is separate from ordinary functional runs.

- `test_textual_resume_is_browse_ready_without_model_history_decode` — prove
  startup and command resume do not wait for or start full restoration.
- `test_first_context_consumer_preserves_complete_eager_replay` — verify
  tool/reasoning/provider fields, compression semantics, and one input append.
- `test_context_readiness_distinguishes_empty_from_unrestored_history` —
  prevent repeated restores and accidental fresh-session behavior.
- `test_failed_or_stale_restore_keeps_browsing_and_prevents_wrong_session_send`
  — verify failure, retry, cancel, switch, and concurrent consumers.

## Implementation order

This table owns resume execution. No runtime task starts during drafting.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| THR-T1 | THR-AC1, THR-AC3 | THQ and existing TVV acceptance | Inventory consumers and separate Textual browse binding | pending | Public resume paths browse with zero decode calls | Review and authorize implementation; attach access inventory |
| THR-T2 | THR-AC2, THR-AC3 | THR-T1 | Add one readiness owner and gate every context consumer | pending | Full eager-equivalent replay, safe retry/cancellation | Record exact command/node coverage |
| THR-T3 | THR-AC1–AC4 | THR-T2 | Verify latency, memory, and combined session behavior | pending | Measurement matrix and scoped/TVV checks meet criteria | Retain raw measurements and limitations |

## Verification evidence

Current whole-process memory and resume latency remain unverified. Evidence
from implementation belongs in `specs/transcript-resume-verification/`.

| Criterion | Result | Evidence and renewal |
| --- | --- | --- |
| THR-AC1 | unverified | Run both resume entry points with held decoder |
| THR-AC2 | unverified | Compare complete provider replay and persisted input |
| THR-AC3 | unverified | Run failure/cancellation matrix and consumer-access inventory |
| THR-AC4 | unverified | Capture timings, process memory, allocations, and TVV frames |

Use `scripts/run_tests.sh` for existing owner files and, after creation,
the new readiness file. Existing targets are
`tests/tui/test_transcript_sessions.py`, `test_transcript_rollout.py`, and
`test_transcript_navigation.py` as scoped baseline/final checks. Add actual
CLI consumer-owner tests identified by the access inventory to that selection
before the baseline. Record the selection in the execution evidence. Run each
changed regression alone between baseline and final checks. Never run the
whole TUI directory. Use parent TVV's real-terminal procedure for continuity;
record terminal type, OS, size, and source identity. The six measurement
fixtures run separately; none count as verified until raw evidence exists.

## Rollout and recovery

No durable format changes. Before rollout, verify that unresolved context
cannot trigger history rewrite, compression, fork, or provider dispatch.
Stop on replay mismatch, input duplication, stale-session send, or visual
regression. Recover with the earlier eager Textual resume path and the same
canonical database. Never repair failure by clearing stored messages. Memory
still grows with restored model context after the first context consumer;
this spec makes browsing independent and does not promise global memory bounds.

## Open decisions

None. Review must confirm the consumer-access coverage and reference amendment
before rollout. Runtime latency and memory remain measurement gaps, with
explicit evidence requirements rather than an unmeasured performance claim.
