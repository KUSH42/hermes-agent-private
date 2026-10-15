# Textual — Stream and storage isolation spec A

**Status:** IMPLEMENTED
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Source revision:** `437c263ea6948b85d438e1b9138ef40fd77e47af`

**Addresses:** synchronous UI callbacks blocking stream consumption
**Test files:** `tests/tui/test_stream_ingress.py`,
`tests/tui/test_stream_storage_isolation.py`
**Estimated tests:** 29
**Dependencies:** implemented output-history A capture/replay APIs and the
resource policy owned by output-history B. Output-history C owns the session
preflight, binding, and snapshot APIs used by SI-4. Implement this bridge after
those APIs, even if OH-C4's default rollout remains pending. Frame B and worker C
in this series improve display throughput separately.

## Summary

The stream reader submits ordered events without waiting for Textual, rendering,
or transcript writes. Complete arguments remain owned by the agent accumulator.
Preview work can be combined or omitted. Required content and lifecycle events
must either be accepted or produce an explicit interrupted capture.

## Evidence and scope

The user reports 2.99 UI CPU seconds in three seconds, approximately 60 KB of
unread HTTPS data across three checks, and 698 chunks in 19.18 seconds without
UI callbacks. These measurements are supplied evidence, not measurements from
this drafting session. The component closing the connection remains unverified.

Source inspection confirms the synchronous callback and an additional archive
wait. The draft treats slow UI consumption as the cause to remove. Acceptance
must not claim that every disconnect has the same cause.

Scope covers Textual stream callbacks for response text, reasoning, argument
previews, generation boundaries, tool output, and tool lifecycle notifications.
Interactive approval and OH-C3 session-transition waits remain intentional
agent-control boundaries. The nonwaiting rule applies to chunk submission.
Network
timeouts, provider parsing, and non-Textual output behavior remain unchanged.

This is delivery and PHASE scheduling work, not KIND or DENSITY vocabulary work.
`docs/concept.md` remains unchanged. Its current thread-boundary wording names
`call_from_thread`; flag the new nonblocking delivery path for later contract
reconciliation. All view-state changes remain on the event loop.

## Related specs and contract ownership

This draft changes network-reader delivery. It preserves the following owners.

| Contract | Owner | Required integration |
| --- | --- | --- |
| Capture order, receipts, replay, failure recovery, shutdown | [Output-history A](2026-10-09-output-history-A-store-replay-spec.md), OH-A2 through OH-A5 | Feed the existing service; retain one archive writer and committed-source cursors. |
| Queue, chunk, batch, resident, and metadata limits | [Output-history B](2026-10-09-output-history-B-window-resources-spec.md), policy section and OH-B1 | Reuse `TranscriptPolicy` and the resident ledger; do not create an independent payload budget. |
| Session transition, navigation, and copy snapshots | [Output-history C](2026-10-09-output-history-C-navigation-sessions-spec.md), OH-C1 through OH-C4 | Include handoff content in preflight; preserve committed cutoffs and session-generation checks. |
| Empty versus malformed terminal output | [Terminal parsing](2026-10-10-b-terminal-result-parsing-spec.md), TERM-PARSE-1 through TERM-PARSE-3 | Preserve `[]`, `None`, raw results, and `use_stream` across queued completion. |
| Execution failure and recorded outcome | [Tool-result classification](2026-10-10-a-tool-result-classification-spec.md), TRC-1 through TRC-3 | Transport the resolved boolean; never classify in ingress or reinterpret history. |
| Auxiliary web request planning and retries | [Web extraction budget](2026-10-10-web-extraction-budget-spec.md) | Independent; ingress does not change model budgets, retry rules, or fallback advice. |

OH-A3 requires interruptible backpressure on archive producers. Keep that rule
on the admission worker. The network reader submits to a bounded handoff before
archive admission; it does not wait for archive capacity. Required handoff
exhaustion interrupts the response and records a gap rather than claiming full
capture. This is an explicit new reader-boundary rule, not a replacement for
OH-A3's archive queue behavior. Bash pipe backpressure and synchronous UI action
gating retain their existing owners and behavior.

Acceptance into ingress is a volatile handoff, not an archive receipt. Only the
existing transcript receipt establishes durable admission acknowledgement.
Existing archive guarantees begin at their current admission boundary. Retain
handoff-accepted content until transfer succeeds or failure recovery records the
incomplete capture. A process crash can lose uncommitted handoff bytes.

## SI-1 — Separate reader, admission, and display ownership

### Problem

`cli.py:12252–12260` waits for generation creation and every argument delta.
Response and reasoning callbacks also wait at `cli.py:4254` and `4536`.
`app.py:291` replaces `call_from_thread` with `producer_call_from_thread`.
`services/transcript.py:1161–1167` waits first for Textual, then archive admission.
`wait_ui()` at line 1030 waits on a UI future. Moving only argument deltas leaves
other reader-side waits intact.

### Fix

Create `hermes_cli/tui/services/stream_ingress.py`. `StreamIngress` owns one
ordered admission queue and one admission worker per active application.
Expose `submit(event)` and `close(deadline)`; submission returns an acceptance
result and never waits on a UI future, archive receipt, queue capacity, or render.
A short lock protects sequence allocation and queue insertion only. No parsing,
serialization, file access, widget access, or user callbacks occur under the lock.

Each immutable event carries session ID, session generation, capture generation,
turn identity, attempt identity, delivery sequence, event kind, source identity,
and payload. Generation previews also carry
generation index and tool name. Tool IDs alone must not identify retries.
Allocate delivery sequence numbers under the insertion lock; concurrent producers
cannot publish a later delivery before an earlier delivery. These numbers are
local handoff order, not archive operation or entry numbers. `TranscriptService`
remains the capture-order owner. All persistent producers use its existing
serialized admission path; the bridge must not allocate archive numbers.

The agent accumulator remains the only execution-argument owner. Never reconstruct
execution arguments from previews. Forward complete final arguments at tool start.
Detach mutable argument dictionaries before another thread can modify them.

The admission worker invokes transcript capture before display publication.
Refactor transcript admission into worker-owned content operations and UI-owned
widget bindings. Use existing transcript policy, ledger, canonical serialization,
writer receipts, and failure reporting. Do not build a second archive format.
Archive acknowledgement stays separate from visual acknowledgement. Establish worker-owned admission identities from ordered start and retry events
before capturing their output. Key identities by session generation, capture,
turn, call ID, and attempt. A newer attempt replaces the active attempt for that
call; old output and completion are rejected before capture. Valid output must
not depend on a widget being mounted or a UI callback running. Detach retry
lineage, including the prior archive entry identity, and required start metadata
from the producer before submission. Do not read widgets on the admission worker.
Validate visual application separately against UI-owned attempt state after the
ordered start has created its view. Preserve the existing runtime owner's attempt
values; ingress does not allocate competing attempts.
Preserve the completion owner's selected stream/result sources and copy source.
Ingress must not infer DONE/ERROR or select a display body from envelope text.

Route every reader-reachable callback listed in scope through this owner. Audit
both response adapter paths and CLI close/flush helpers. Submission failure must
interrupt the active stream through agent control; callbacks must not silently
convert required-content failure into successful completion.

### Behavior table

| Event | Admission | Display |
| --- | --- | --- |
| Argument preview | Optional | Combine adjacent deltas for one identity |
| Response/reasoning/tool output | Required | Capture all bytes before projection |
| Start, completion, cancellation, error | Required | Preserve sequence and barriers |
| User approval | Existing control path | Wait only for the user's decision |
| Stale capture/attempt | Reject | Never mutate a replacement view |

### Tests (7)

- `test_admission_identity_survives_delayed_ui_start` — block UI start delivery; capture valid start/output/completion in order, then assert old retry output and completion reject before capture.
- `test_ui_stall_cannot_hold_reader` — block UI delivery; reader consumes all 698 fixture chunks before UI release.
- `test_archive_stall_cannot_hold_reader` — block writer; accepted reader callbacks return without receipt waits.
- `test_complete_arguments_survive_preview_loss` — executed arguments equal the provider's parsed argument value; any raw argument text supplied by the callback is transported unchanged.
- `test_concurrent_submission_preserves_sequence` — two producers yield strictly ordered accepted sequences.
- `test_mutable_arguments_cannot_change_admitted_event` — later producer mutation does not alter captured arguments.
- `test_all_stream_callbacks_avoid_ui_waits` — instrument reader-reachable callback families; fail on Textual calls or future waits.

## SI-2 — Bound memory without hiding lost content

### Problem

`services/tools.py:1584–1603` can retain every pre-open delta in legacy mode.
Unbounded asynchronous delivery would exchange a UI stall for memory growth.
`ArchiveWriter.submit()` at `services/transcript.py:66` intentionally waits for
archive capacity; that wait must stay off both reader and UI threads.

### Fix

Use the existing `TranscriptPolicy` in `transcript/policy.py` for payload,
metadata, chunk, and archive bounds. Remove the proposed independent ingress
payload policy. Reserve retained handoff payloads and detached argument copies
in the shared resident ledger before accepting them. Use nonwaiting reservation;
reader submission must not trigger eviction, paging, or capacity waits.

Before accepting handoff payloads, reserve the admission workspace needed for
their source creation and projection. Use
`TranscriptPolicy.projection_workspace_bytes(active_sources)` as the sizing
owner. Account for sources introduced by queued start/content events before
accepting those events. Keep workspace separate from handoff payload capacity;
accepted handoff must not occupy space required for its own transfer. If the
additional required workspace cannot fit, use the explicit capacity-failure
path before accepting the event. Transfer a reservation atomically when the
same retained representation changes owners; charge simultaneous copies separately.

The handoff payload ceiling is the smaller of `writer_queue_bytes` and resident
capacity remaining after admission workspace reservations. Archive serialized records remain charged to the separate
writer queue until receipt. During transfer, charge each retained representation
to its actual owner; release the handoff copy only after successful transfer.
Do not reuse archive queue space as unaccounted resident space.

Add `stream_ingress_events` to `TranscriptPolicy`, with a proposed default of
4,096. Use the policy's positive-integer validation and default-config derivation.
The field bounds retained descriptors, including zero-text events. Tests import
the policy. Apply these bounds in legacy mode as well, without enabling capture
or archive-window behavior. Use a ledger for handoff accounting in that mode.

Required payloads larger than the handoff ceiling fail explicitly before
acceptance. Archive operations still split according to the existing chunk and
batch policy; changing this delivery path must not reduce archive source limits.
Count retained structured arguments conservatively through the existing sizing
owner. Do not add a competing serializer or metadata schema.

Reserve one failure latch outside queue capacity. On required-event overflow,
atomically stop admission, latch the first rejected sequence and reason, and
request stream interruption. Reject the overflowing event explicitly; never
drop an accepted required event or wait for capacity on the reader.
The admitted prefix remains available to the archive worker. Mark the capture
interrupted with a gap; forbid a normal completion marker. Present the existing
storage/capacity failure surface when the event loop resumes. Log identities and
counts with a redacted traceback; never log source text or arguments.

The admission worker must use OH-A3's interruptible archive-capacity wait.
Queue pressure alone does not interrupt while the bounded handoff has capacity.
Local bash producers keep existing pipe backpressure; do not route their reads
through the network-reader overflow rule. Writer failure must
stop ingress admission immediately through a thread-safe latch, independent of
UI delivery. Keep retry and recovery in the existing transcript owner. Retry
can commit the retained prefix; it cannot invent rejected bytes or resume the
old response. A new response uses a new attempt.

Optional previews may be dropped under pressure. Mark their projection incomplete
and rebuild from final arguments at start. Keep at most one pending preview per
identity and use the existing specialized-payload bound. Never retain a sequence
of growing `accumulated` snapshots. A preview payload must include only appended
text and the latest byte count; the final argument event owns the full value.

When capture is disabled, required content still uses bounded ingress and ordered
live delivery. Capacity failure remains explicit; storage-disabled mode does not
license silent text loss. Reuse the existing capacity message owner.

### Tests (7)

- `test_handoff_saturation_cannot_block_source_creation` — fill permitted handoff capacity and open a new source with UI delivery blocked; admission progresses using reserved workspace or rejects explicitly before acceptance, without a capacity wait caused by its own payloads.
- `test_preview_pressure_cannot_corrupt_execution` — preview overflow preserves final arguments.
- `test_required_overflow_marks_capture_incomplete` — shared resident and event bounds trigger interruption and prohibit success; archive pressure alone waits on the worker while handoff capacity remains.
- `test_oversized_event_fails_without_waiting` — one oversized payload uses the failure latch.
- `test_writer_failure_visible_after_ui_stall` — failure interrupts before UI release and shows the storage surface afterward.
- `test_disabled_capture_keeps_required_content_order` — live-only mode preserves content or reports capacity failure.
- `test_retry_cannot_erase_capture_gap` — retained prefix commits; rejected sequence stays recorded as a gap.

## SI-3 — Batch previews with lifecycle barriers

### Problem

`services/tools.py:1516–1603` creates generation views and feeds deltas one at a
time. Generic replacement with latest snapshots breaks `feed_delta()` consumers.

### Fix

Publish a bounded UI projection queue with one scheduled wake at most. Use a
thread-safe event-loop wake, without waiting for the wake callback. Initially
drain at most 64 events or 4 ms per UI turn, whichever occurs first. Spec B
moves this drain into the shared frame owner and owns its cadence afterward.

Combine only adjacent preview events with equal capture, turn, attempt,
generation index, and tool name. Join their deltas once at drain time and retain
the last byte count. Do not combine across another identity or lifecycle event.
Feed the joined delta through the existing service once. If preview bytes were
omitted, stop feeding incremental previews and wait for final reconstruction.
Start and terminal events seal earlier preview work before applying their PHASE
transition. Never merge response text with reasoning or tool output.

Charge unconsumed live-only projection payloads against SI-2 ingress bounds,
including payloads already removed from the admission queue. In archive modes,
publish committed source cursors rather than copying required content into an
unbounded display queue. Charge lifecycle descriptors against the event bound
until applied. Preview slots share the payload bound. If projection cannot accept
a required descriptor, use SI-2's explicit interruption path. Queue removal alone
must not release a reservation still owned by display or admission work.

Control events share ordering with content. No terminal event may overtake
previous required content admission. Visual projection can lag durable capture;
lag must not delay tool execution or provider reads. Terminal application first
applies any bounded remaining projection or rebuilds from committed content.

Close stops new admission, drains the admitted prefix off the event loop, and
uses the existing transcript shutdown deadline. UI teardown invalidates pending
wakes. A timeout marks capture interrupted and releases workers without joining
on the UI thread. Late events cannot mutate a new turn or application.

Replace empty callback catches in `run_agent.py:3145–3172` for changed callback
paths with redacted traceback logging and explicit required-failure propagation.
Do not reset or stage the existing unrelated `run_agent.py` work.

### Tests (10)

- `test_adjacent_preview_join_preserves_unicode` — joined split JSON strings reach the preview parser unchanged.
- `test_lifecycle_barrier_prevents_cross_start_merge` — start observes the preceding preview and final arguments.
- `test_parallel_calls_never_share_preview_bytes` — interleaved same-name calls remain separate.
- `test_one_wake_bounds_ui_message_growth` — 10,000 submissions schedule one outstanding wake.
- `test_drain_yields_before_input_starves` — fake elapsed time and event count enforce both drain bounds.
- `test_retry_rejects_old_attempt_events` — old completion cannot finish a replacement call.
- `test_close_deadline_keeps_incomplete_capture_visible` — blocked archive produces interrupted status without UI join.
- `test_callback_failure_cannot_report_success` — required admission failure logs a traceback and interrupts.

- `test_queued_terminal_completion_preserves_parser_selection` — valid empty output keeps `result_lines=[]` and `use_stream=False`; malformed and live-streamed cases keep their existing `None` paths, warnings, raw sources, and copy selection.
- `test_queued_completion_preserves_resolved_outcome` — shared classifier outcomes reach capture unchanged; replay uses recorded phase and never calls the classifier.

## SI-4 — Preserve session transitions and committed snapshots

### Problem

Output-history C's OH-C3 preflight drains accepted IO/parser work before session
mutation. A new upstream handoff can retain accepted content outside that drain.
OH-C2 freezes committed source cutoffs for copy/export. Treating handoff acceptance
as a receipt would include uncommitted content or contaminate replacement sessions.

### Fix

Extend OH-C3's existing `prepare_session_transition(kind)` integration. Atomically
gate external ingress submission and record its last accepted delivery sequence.
Drain the accepted prefix through transcript admission, source parsing, and the
existing committed projection barrier before session mutation. Internal drain
admission stays active. Do not wait for the running turn to finish.

Control workers may await preflight and child capture binding. The UI thread must
not wait on either barrier. Chunk submission never waits behind a transition gate:
return an explicit transition-gated result to the producer's existing cancellation
or handoff control. A gated submission is not accepted and cannot be retagged for
the child session. The producer must not treat that result as normal completion.
Use the existing transition token to identify this control result; do not invent
an archive failure or capture gap solely because a valid transition gates output.

Use OH-C3's existing failure behavior. Before the session transaction commits,
failed preflight or CLI mutation preserves old ownership and recovery choices.
After commit, failed child binding keeps admission gated on the committed child.
Do not reopen the ended parent. Publish the new session generation once per
transition token, and accept new output only after its capture is bound.
Same-session resume remains a no-op, including pending handoff and frame work.

Validate session ID and session generation at handoff consumption and before UI
application. Reject stale previews and results, and release their reservations.
Old accepted required content drains under old capture ownership; stale rejection
must not discard that prefix. Never use replacement-session callbacks to complete
an old capture. Close/shutdown also drains the accepted handoff prefix before the
existing archive barrier and within its existing deadline.

OH-C2 snapshots retain the existing action-time committed cutoffs and source
selection. Handoff bytes and newer receipts remain outside an already frozen
snapshot. Copy/export must not drain ingress to widen that snapshot. Navigation
uses OH-C1's exact locator and selected revision; queued completion cannot change
the selected target. Preserve incomplete-history confirmation for recorded gaps.

### Behavior table

| Condition | Required behavior |
| --- | --- |
| Session transition with accepted handoff | Drain old prefix and projection barrier before mutation |
| Chunk arrives while transition gate is closed | Return explicit gated result; never wait or retag |
| Same-session resume | Preserve generation, capture, queue, and gate |
| Child transaction commits but binding fails | Keep child gated and expose existing recovery |
| Copy starts before queued bytes commit | Freeze existing cutoff; exclude later commits |
| Old UI callback arrives after switch | Reject callback and release optional reservations |

### Tests (5)

- `test_session_preflight_includes_accepted_ingress_prefix` — hold handoff work, start transition, and assert source/projection receipt precedes session mutation without a UI wait.
- `test_transition_gate_cannot_block_or_retag_reader_submission` — gated chunks return immediately; old accepted content stays owned by the parent; child accepts only after binding.
- `test_same_session_resume_preserves_pending_delivery` — resume changes neither queue nor capture/generation; original events apply once.
- `test_failed_child_binding_cannot_reopen_parent_ingress` — commit child, fail binding, and deliver duplicate success; child stays gated and generation advances once.
- `test_copy_snapshot_excludes_pending_ingress_and_stale_callbacks` — freeze copy cutoff, commit queued bytes later, then switch sessions; frozen content stays unchanged and stale clipboard/UI handoff is rejected.

## Implementation order

Implement SI-1 ownership and failure routing first, SI-2 bounds second, and SI-3
projection batching third. Implement SI-4 transition and snapshot integration
fourth. Enable the new bridge for Textual only when all four pass. Roll back the bridge as one unit; never retain nonblocking callbacks with
old UI-dependent capture. Do not silently fall back after an admission failure.

## Verification

Use the two named test files, `test_tool_call_state_machine.py`,
`test_tool_call_lifecycle_regression.py`, and `test_invariants.py`. Run relevant
transcript tests after identifying the capture operations changed. Follow the
project baseline/single-test/verification sequence; do not run all `tests/tui/`.
Retain TERM-PARSE-3 and TRC-3 archive regressions. Update their callback fixtures
to consume queued completions instead of assuming synchronous `call_from_thread`.
Run the existing transcript capture, replay, copy, resource, navigation, and
session tests. Retain OH-C3 compression, duplicate-token, and failure regressions. Keep OH-A3
backpressure tests and add reader-isolation assertions rather than replacing them.
Use deterministic blocked-UI and blocked-writer fixtures without network access.
A live proxy replay is a separate manual check; record disconnects without
claiming the closing peer is identified. No live check is required to prove
callback isolation.

This spec is APPROVED after the review loop. Implementation requires an explicit
user instruction. After verification, update the
TUI development skill and required memory mirrors, then mark IMPLEMENTED.

## Fresh-agent handover

Use [the implementation handover](2026-10-10-textual-pipeline-handover.md) to
resume work. Update its current state and append a checkpoint after every step
or milestone, including verification, failure, approval, and rollback. Update
the handover before ending a turn or transferring work. Spec requirements remain
owned by this file; the handover records execution state and evidence only.


## Review record

Pass 1 fixes 2 HIGH issues and 1 MEDIUM issue. Admission workspace remains
reserved outside handoff payload capacity. Ordered admission identities replace
UI-dependent pre-capture validation. Argument checks compare parsed values and
retain supplied raw text. Added two named regressions; total named tests: 29.
No findings rejected. A fresh pass must verify these fixes.

Pass 2 reports zero HIGH, MEDIUM, or LOW findings. The review loop stops after
two passes. Status is APPROVED. Implementation and performance remain unverified;
no implementation instruction is inferred from spec review.


## Implementation evidence

SI-1 through SI-4 are implemented. The implementation includes all 29 named
regressions and seven additional tests. Evidence is
[the portable verification report](hermes-agent/docs/stream-isolation-a.md).
The baseline reports 529 passed and 32 skipped. The complete verification pass
reports 554 passed, 9 failed, and 32 skipped. Eight corrected deterministic cases
pass individually. The viewport overlap case passes on its first rerun and remains
recorded as intermittent. The 32 resource measurements remain opt-in. No third
complete pass runs. Additional closed-turn, stale-reader, and callback checks pass.

The TUI skill and required memory mirrors include the context and ownership notes.
The concept note remains unchanged; its blocking publication wording differs from
this approved implementation. Live proxy replay and the connection closing peer
remain unverified. Frame pipeline B and Animation workers C remain DRAFT.

Implementation verified at: 2026-10-10T17:59:04Z
