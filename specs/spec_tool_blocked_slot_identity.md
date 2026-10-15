# TUI — Blocked tool generation-slot identity spec

**Status:** IMPLEMENTED
**Implementation:** complete 2026-10-15; the 24th test passes with ORD-3 integration (`d96cd9ea5e3` SLI-3, `aa33242c958` SLI-2, `f1357b27e2d` SLI-1 and callback registration)
**Acceptance:** partial. Standalone gates pass (23 named tests, 40 parameter cases). The ORD integration gate `test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload` also passes in `tests/tui/test_tool_mount_order.py` (24 named gates, 41 parameter cases together). SLI remains headless; its blocked-call live-terminal check has not run. Evidence: `~/.hermes/slot-identity-verification/`
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** SLI-1..SLI-3; the deferred blocked duplicate-name gap in GPR-3
**Test files:** `tests/agent/test_tool_blocked_callback.py`, `tests/tui/test_tool_blocked_slot_identity.py`
**Estimated tests:** 24 named tests; parameter cases are additional
**Related specs:** `spec_tool_generation_pairing.md` (GPR), `spec_tool_mount_order.md` (ORD), `spec_output_history_single_mode.md` (OHM)
**Review:** APPROVED at pass 2. Implementation requested by the user 2026-10-15.
**Drift note (2026-10-15):** the text below still says ORD is DRAFT; ORD reached APPROVED at pass 12. Line numbers cited for `cli.py`, `services/tools.py`, `stream_ingress.py`, `app.py`, and `agent/tool_executor.py` predate PDD and SLI; re-grep before use.
**Additional verification (2026-10-15, follow-up `ad814b8e3a8`):** 12 delivery-failure regression cases pass through the real conversation loop and the next request to a strict mock provider. The existing outer exception handler fills missing results; no production fix is required. Broader comparison: 4830 passed, 8 unchanged failures, 3 unchanged skips; no new failures. The ORD integration gate now passes; the SLI live-terminal gate remains pending. Evidence: `slot-identity-verification/SUMMARY.md`.

Review log: pass 1 (2026-10-15) found 0 HIGH, 1 MEDIUM, 0 LOW.
Applied the MEDIUM ORD approval and implementation-order gate. None rejected.
Pass 2 (2026-10-15) found 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED.
Both fresh reviewers checked GPR, ORD, OHM, GRP, and the cited concept
contracts. Runtime acceptance remains unverified.

## Summary

If the executor blocks the first of two same-name calls, the surviving call
can adopt the blocked call's generation panel. Add an ordered blocked-call
notification. The CLI consumes the blocked call's pending generation slot
before a later start selects its slot. The rendering service removes only
the blocked, unstarted generation panel. The surviving panel keeps its
mounting position and receives its own output.

## Scope and contract owners

This spec covers two subsystems: agent execution callbacks and their CLI/TUI
projection. Provider parsing, policy decisions, execution results, grouping,
and deletion of the non-archive display path remain outside the scope.

The chosen approach adds an executor notification rather than a provider
generation identifier. The notification closes the concrete gap deferred by
GPR. It uses GPR's existing slot-order contract; it does not claim a new
pairing guarantee for arbitrary malformed provider streams.

- `docs/concept.md`, UX guarantee 8, owns placement stability. Removing an
  unstarted generation is allowed; moving the surviving panel is prohibited.
- `docs/concept.md`, "PHASE transition model," owns lifecycle transitions.
  A blocked GENERATED view is discarded without a new PHASE transition.
- `docs/concept.md`, changelog v3.6.1, owns exact `gen_index` preference.
  The blocked notification removes a slot before the later exact-index start.
- GPR-1 owns `_discard_generation`, mount acknowledgments, shell leases,
  generation-preview charges, and browse-count cleanup.
- GPR-2 owns response-boundary detection and saved retry classification.
- GPR-3 owns CLI name repair and smallest-compatible-name-slot selection.
  SLI-2 extracts that algorithm once and uses it for starts and blocks.
- GPR-3 owns widget-signature compatibility and adoption selection. A blocked
  call consumes its generation slot even if its repaired name would require
  a different widget. Discard does not adopt or construct a replacement.
- ORD-3 owns admission-time generation records and their mounting anchors.
  SLI-3 defines the generation-only cancellation event ORD must invalidate.
- `StreamEvent.preview_key` in `services/stream_ingress.py:81-83` owns preview
  identity. Do not define another key format.

### Pairing guarantee and limits

The guarantee applies when pending generation slots correspond to final
calls in GPR's slot order, and each preceding call either starts or emits
the new blocked notification. A response can use nonzero or sparse indices.
The executor's loop ordinal is not a provider generation index.

The notification includes every plugin- or guardrail-blocked call, even
when the call has no visible generation panel. If no matching pending slot
exists, the CLI performs no cancellation. Non-streaming batches therefore
keep their existing display behavior.

An unreported generation before a reported same-name generation, or a
provider that changes final call order, can still defeat name/slot inference.
Those cases require an actual provider generation identifier and remain
outside this spec. GPR's rejected-response boundary gaps also remain open.
Do not claim those gaps are fixed by blocked notifications.

### Compatibility with approved specs

GPR's start/retry behavior, selection priority, and cleanup contract stay
unchanged. The new blocked event supplements GPR's documented limited
guarantee. Do not edit GPR's approved text during this draft task. Before
implementation, review this supplement with GPR-2, GPR-3, and ORD-3. If a fix
changes an approved GPR behavior, return the affected GPR contract to DRAFT
and obtain a fresh zero-issue review before implementation.

ORD remains DRAFT. Its "Implementation order" still omits the GPR and SLI
dependencies required by ORD-3. Reconcile that section during ORD review with
the order below: complete OHM, GRP, GPR, and SLI before ORD-3. This task does
not edit ORD. SLI approval does not authorize implementation of DRAFT ORD.
Before ORD integration, the affected ORD revision must reach APPROVED with
the reconciled order. SLI acceptance cannot pass before that gate and the
named ORD integration test pass.

## SLI-1 — The executor does not announce blocked slots

### Problem

`agent/tool_executor.py:157-165` records plugin and guardrail blocks. The
concurrent start loop at lines 210-217 skips those calls. The sequential path
at lines 642-648 and 684-690 also skips the start callback. Neither path
notifies the display that the blocked call consumed a batch position.

For example, pending `terminal` slots are `[0, 1]`. Policy blocks slot 0.
The executor starts slot 1. GPR-3 selects the smallest pending slot, 0,
because the CLI did not receive an event for the blocked call.

The concurrent `tool_batch_callback` omits blocked calls at lines 183-193.
The sequential batch callback includes calls before checking policy at lines
577-595. That callback is not a reliable blocked-slot notification.

### Fix

Add an optional callback to `AIAgent`:

```python
tool_blocked_callback(tool_call_id: str, function_name: str,
                      function_args: dict) -> None
```

Add the constructor parameter at the end of the existing parameter list to
preserve positional callers. Forward it by keyword to `agent/agent_init.py`
and store it as `agent.tool_blocked_callback`, defaulting to `None`.
The callback has three positional arguments. It receives the final repaired
name and parsed arguments used by the executor. It receives no `attempt`:
a policy-blocked call never starts an execution attempt.

Add one module-level blocked-notification helper in `agent/tool_executor.py`.
Both executors call the helper. The helper does nothing when the callback is
absent. On a callback exception, call `agent._stream_callback_failed(error)`
from inside the exception handler. That existing method owns redacted
traceback logging and re-raises `StreamDeliveryError`; ordinary observer
errors remain best effort. Do not catch its re-raised delivery error in the
new caller or continue selecting later generation slots after that error.

In the concurrent start loop, replace the blocked `continue` with notification
then `continue`. Do not create a separate loop that announces every block
before every start. The ordered stream for a batch must be its original
parsed-call order: each call emits either blocked or start. Emit the blocked
notification even when `tool_start_callback` is absent. Keep the existing
batch callback before this disposition loop and keep workers after the loop.

In the sequential executor, notify once immediately after `_execution_blocked`
becomes true, before processing the next call. Use the already parsed
arguments and already computed policy result. Do not evaluate a plugin or
guardrail twice. Do not create an attempt token, run the tool, or invoke start
or complete callbacks for the blocked call.

Keep each blocked call's existing synthetic result and message order. Keep
existing counters, guardrail bookkeeping, progress callbacks, checkpoint
behavior, and halt decisions. Concurrent checkpoint work currently precedes
policy checks; correcting that separate behavior is outside this spec.

An interrupt skip is not a policy block. Do not emit this callback for
interrupt-skipped calls, executor timeouts, tool failures after start, or
`retry_tool`. GPR-1 owns turn-end cleanup for calls skipped by interruption.

### Behavior table

| Batch policy decisions | Ordered notifications | Execution |
|---|---|---|
| block A, allow B | blocked A, start B | B only |
| allow A, block B, allow C | start A, blocked B, start C | A and C |
| block A, block B | blocked A, blocked B | none |
| plugin blocks A | blocked A once; no guardrail recheck | none for A |
| guardrail blocks A | blocked A once | none for A |
| interrupt before batch | no blocked or start notification | none |
| callback unset | existing start notifications | existing policy result |

### Acceptance criteria

Use real `AIAgent._execute_tool_calls_sequential` and
`AIAgent._execute_tool_calls_concurrent` entry points. Build three synthetic
`terminal` calls with distinct commands; block the middle command through a
plugin fixture, then through a guardrail fixture. Mock actual tool execution.
Assert the notification order is start A, blocked B, start C. Assert exactly
two executions, zero start/complete events for B, and one unchanged synthetic
blocked result in the original result position. Any extra execution or missing
notification fails. Record evidence in the scoped test log.

Inject a required delivery failure in the blocked callback. Assert that the
executor propagates `StreamDeliveryError` and emits no later start. Assert
the existing failure handler requests interruption for a non-stale error.
The failure does not replay calls that already ran in the sequential path.

### Tests (8)

Parameterize executor tests across both paths where stated. Use synthetic
values and complete fixtures. Do not copy the conditional assertions or
swallowed setup exceptions in `tests/agent/test_tool_batch_callback.py`.

- `test_sli_1_callback_wiring_preserves_existing_callers` — verify constructor,
  initializer storage, and default `None`; existing callers need no new kwarg.
- `test_sli_1_plugin_block_notification_preserves_batch_order` — parameterize
  both executors and first/middle/last blocked position; survivors must retain
  their original generation order and synthetic result position.
- `test_sli_1_guardrail_block_notification_preserves_batch_order` — the same
  checks through a guardrail fixture; guardrails must not bypass pairing.
- `test_sli_1_all_blocked_calls_notify_without_execution` — parameterize both
  executors; every blocked slot must be consumed despite zero start events.
- `test_sli_1_repeated_call_ids_do_not_merge_block_notifications` — block one
  call in a repeated-ID batch; notification count follows calls, not ID keys.
- `test_sli_1_unset_callback_keeps_policy_results_and_attempt_tokens` — check
  both paths; the optional observer must not change execution semantics.
- `test_sli_1_required_block_delivery_failure_stops_later_starts` — verify
  propagation, traceback evidence, interruption, and no later start.
- `test_sli_1_interrupt_skips_and_retries_are_not_policy_blocks` — use the
  executor interrupt path and `retry_tool`; cleanup must not consume a
  generation slot belonging to an unrelated streamed call.

## SLI-2 — The CLI must consume blocked slots with the start rule

### Problem

`cli.py:12562` enqueues generation indices by name. The current start path
at lines 12743-12749 consumes a same-name queue. GPR-3 replaces that code with
deterministic repaired-name selection, but neither version consumes a slot
whose call is blocked. The CLI also lacks a blocked callback registration
beside its agent callbacks at `cli.py:5171-5177`.

### Fix

Extract the GPR-3 CLI candidate-selection code into
`HermesCLI._pop_pending_generation_slot(function_name)`. Return
`(gen_index, generated_name)` on selection and `(None, None)` otherwise.
The returned `generated_name` is always the queue's original key, including
an exact-name match. The helper consumes one queue entry and removes an
empty queue. Use the agent's existing deterministic repair method and
`valid_tool_names` rule. Do not repeat repair rules, compare arguments, or
use `tool_call_id` as a slot identity.

Use the helper in the non-retry `_on_tool_start` path. Pass `generated_name`
to start only when the name differs, as GPR-3 requires. Keep GPR-2's saved
retry check before selection. A retry consumes no generation slot and sets
no response boundary.

Add `HermesCLI._on_tool_blocked(tool_call_id, function_name, function_args)`
and register it as `tool_blocked_callback` in the CLI's AIAgent constructor.
When a TUI exists, select and consume one slot through the helper. If a slot
exists, dispatch through the normal ingress route:

```python
tui.call_from_thread(tui.cancel_tool_call,
                     gen_index=gen_index, generated_name=generated_name)
```

Omit `tool_call_id` from this dispatch. Cancellation targets a GENERATED
slot, not a live or historical view with the executor's possibly reused ID.
Set `_gen_boundary_pending = True` after a successful blocked notification,
including when no slot matches. As with GPR-2 starts, leave other pending
slots intact until the next generation begins a new response. A blocks-only
response must not leave stale CLI queues across the next response.

The blocked callback performs no edit snapshot, streaming-output registration,
duration bookkeeping, attempt registration, plan-running transition, or voice
start effect. When no TUI exists, return without visual dispatch.

Treat cancellation as required delivery. Preserve an existing
`StreamDeliveryError`. If selection or dispatch raises another exception,
convert the error to `StreamDeliveryError('projection')` with exception
chaining. SLI-1's existing failure handler logs the redacted traceback and
interrupts the turn. Do not suppress failure and let a later start consume
the wrong generation slot.

### Behavior table

| Pending queues | Notification | Expected result |
|---|---|---|
| terminal: [0, 1] | blocked terminal | cancel 0; queue becomes [1] |
| terminal: [1] | start terminal | adopt 1; queue becomes empty |
| Patch_tool: [2], patch: [5] | blocked patch, then start patch | cancel original-name slot 2; adopt 5 |
| no matching name | blocked terminal | no cancellation; next generation starts a new response |
| terminal: [0, 1] | retry terminal | no queue mutation; no boundary change |
| blocks-only response, next index differs | next generation | GPR-2 clears previous queues and sends new_response=True |

### Acceptance criteria

Use `HermesCLI._on_tool_gen_start` and real executor callbacks with a recording
TUI. Generate `terminal` at slots 0 and 1. Block the first command and allow
the second. Assert cancellation carries slot 0 and original name `terminal`.
Assert the surviving start carries slot 1. Failure is cancellation by runtime
ID, selection of slot 0 for the survivor, or an extra start for the blocked
call. Record evidence in the scoped test log.

### Tests (7)

- `test_gpr_3_blocked_same_name_call_does_not_consume_allowed_slot` — the exact
  deferred GPR regression; parameterize both executor paths. The start must
  receive slot 1 after slot 0 is blocked.
- `test_sli_2_repaired_block_consumes_original_name_slot` — use the actual
  deterministic repair method; repaired and exact-name queues must not swap.
- `test_sli_2_sparse_generation_indices_are_not_batch_ordinals` — use slots
  2 and 5; cancellation and start must carry 2 and 5, not 0 and 1.
- `test_sli_2_unmatched_block_does_not_cancel_another_name` — preserve an
  unrelated queue; no guessed cancellation may remove another tool's panel.
- `test_sli_2_blocks_only_response_marks_next_generation_boundary` — block
  all calls and then generate a different index; stale response slots clear.
- `test_sli_2_retry_preserves_pending_generation_after_block` — retain a
  survivor, dispatch a user retry, then its real start; the retry must not
  consume the survivor or change the boundary flag.
- `test_sli_2_block_dispatch_failure_prevents_later_wrong_pairing` — inject
  dispatch failure through the executor callback; verify required failure
  propagation and zero later starts, rather than a stale-slot fallback.

## SLI-3 — Generation-only cancellation must cross ingress and release ownership

### Problem

`ToolRenderingService.cancel_tool_call` at `services/tools.py:1948-1956`
accepts a generation index, but GPR-1 must first fix its removal behavior.
`HermesApp` lacks a `cancel_tool_call` forwarder beside the tool forwarders at
`app.py:2097-2117`. `cancel_tool_call` already belongs to `STREAM_CALLBACKS`.

Ingress currently treats cancellation as an execution-attempt event
(`stream_ingress.py:433-449`). A generation-only event has no started attempt
and would be rejected. `_capture` at lines 483-484 also assumes a positional
runtime ID and writes a terminal archive record. A blocked generation owns
neither an execution attempt nor a started tool archive entry.

### Fix

Add the app forwarder `cancel_tool_call(*args, **kwargs)` to delegate to
`_svc_tools.cancel_tool_call`. Keep the callback name so the existing
`STREAM_CALLBACKS` entry routes the event through required admission.

Extend service `cancel_tool_call` with keyword-only `generated_name=None`.
For its generation branch, read the exact indexed view. If `generated_name`
is supplied, require that original name. Discard only a matching GENERATED
view through GPR-1's `_discard_generation`; an absent, adopted, or differently
named view is a no-op. Keep direct legacy `gen_index` cancellation working
when the name is omitted. Preserve runtime-ID cancellation behavior.

In `StreamIngress.event`, detect generation-only cancellation when the event
kind is `cancel_tool_call`, `gen_index` is supplied, and no non-null runtime
ID is supplied through positional args or `tool_call_id`. Set
`generation_index` from that kwarg and `tool_name` from `generated_name`.
Keep `source_id=None` and `attempt=None`. The production CLI always supplies
the original name; legacy direct service cancellation need not use ingress.

Use that same generation-only predicate in attempt validation and capture.
The predicate is defined once in the ingress module. Generation-only events
still require the existing current session/capture/turn checks, but bypass
execution-attempt lookup. `_capture` must not call `history.tool_terminal`,
create a tool source, or seal assistant prose for this event. A cancellation
containing a runtime ID retains the existing attempt and terminal behavior.

Seal the generation-only cancellation's `preview_key` during insertion, as
starts seal their generation preview. Queued deltas before cancellation can
project in order; optional deltas admitted after cancellation and before its
projection are omitted. After successful cancellation projection, clear both
`sealed` and `omitted` for that key. The next response can reuse the name and
index. Normal ordered provider callbacks cannot emit old deltas after the
blocked notification; malformed late callbacks remain outside this contract.

When ORD-3 is implemented, its admission branch must remove the exact
generation record before processing a later start and release that record's
metadata charge once. Match the event's index and original name within its
session/capture/turn identity. Do not run widget-signature selection for
cancellation, reuse the removed mounting anchor, or clear other candidates.
The later allowed start must retain its own generation's anchor and ordinal.
Before ORD exists, no admission generation map needs removal.

Projection invokes service cleanup through the app forwarder. GPR-1 owns
waiting for mount acknowledgment, detach, lease release, preview-reservation
release, name-index removal, and browse decrement. Do not duplicate that
cleanup. A duplicate cancellation must not decrement counts or release
charges twice. Cleanup errors retain unresolved charges and log a traceback
under GPR-1; they must not silently report successful capacity release.

### Behavior table

| Event or view | Expected result |
|---|---|
| matching GENERATED slot | remove panel and pending indexes; release its charges |
| absent slot or duplicate cancellation | no mutation or extra release |
| adopted slot | preserve running view and panel |
| different original name at index | preserve unrelated generation |
| generation-only event without attempt | admit; no terminal archive record |
| runtime-ID cancellation | existing attempt validation and terminal behavior |
| stale session/capture/turn | existing stale-event rejection |
| blocked slot before surviving start | discard blocked record; preserve survivor anchor |

### Acceptance criteria

Use a mounted archive-enabled Pilot fixture and a worker thread that calls
the CLI callbacks through the production ingress route. Open slots 0 and 1
for the same tool. Record both panel identities. Block slot 0 and start slot
1 without an intervening pause. After projection and cleanup settle, assert
slot 0's panel is absent and slot 1 uses its original panel in STARTED phase.
Assert no start or terminal archive entry for the blocked call. Assert slot
0's shell and preview charges are released and the surviving panel remains
charged. Any swapped panel, extra panel, or leaked blocked charge fails.
Record evidence in the scoped test log.

After ORD-3 integration, admit preceding prose and two generation boundaries
with distinct anchors. Block the first and start the second. Inspect durable
tool metadata and projected display keys. Assert the survivor keeps its own
anchor and ordinal through archive reload. Pilot proves identity and archive
state; no claim about physical terminal paint follows from this evidence.

### Tests (9)

- `test_sli_3_ingress_admits_generation_cancel_without_started_attempt` — use
  required admission and projection; no missing-attempt rejection is allowed.
- `test_sli_3_generation_cancel_writes_no_terminal_archive_entry` — inspect
  the real transcript store; an unstarted blocked call has no execution record.
- `test_sli_3_blocked_panel_removed_survivor_keeps_widget_identity` — the
  mounted acceptance fixture; execution must adopt the correct placed panel.
- `test_sli_3_cancel_before_mount_ack_releases_only_blocked_capacity` — no
  pause before cancellation; scheduled mounting must not leak a blocked shell.
- `test_sli_3_duplicate_cancel_does_not_release_twice` — also check absent,
  adopted, and wrong-name views; unrelated panels and browse counts survive.
- `test_sli_3_cancel_seals_preview_and_allows_next_response_reuse` — inject
  a queued optional delta, cancel, project, then open the next response's
  same name/index; the new argument preview must render.
- `test_sli_3_runtime_cancel_and_stale_generation_cancel_keep_existing_rules`
  — verify runtime attempts and stale session/capture/turn rejection.
- `test_sli_3_repaired_incompatible_block_discards_without_replacement` —
  generate `Write_File`, block repaired `write_file`; release the generic
  panel without constructing a WriteFileBlock or adopting another slot.
- `test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload` — add
  during ORD integration; reject the blocked anchor and verify metadata-charge
  release and surviving archive order. Do not skip or mark xfail before ORD;
  record this gate as pending until the dependency is implemented.

## Implementation order

Apply these changes only after an explicit implementation request and spec
approval. The handover's wider order remains OHM, GRP, GPR, SLI, ORD, then
non-archive deletion.

1. Implement OHM, GRP, and GPR, including GPR-1 cleanup and GPR-2/3 pairing.
2. Implement SLI-3's app forwarder, generation-only ingress route, and service
   guard before registering any producer of the new event.
3. Implement SLI-2's shared CLI helper and blocked handler, initially without
   callback registration.
4. Implement SLI-1's constructor wiring and ordered executor notifications.
   Register the CLI callback after the consumer route exists.
5. Verify SLI's standalone regression and ownership gates. Record acceptance
   as partial while the ORD integration gate remains pending.
6. Require the affected ORD revision to be APPROVED before integration.
   During ORD review, reconcile its implementation order with the GPR and
   SLI dependencies above. Then implement ORD-3's admission invalidation
   using SLI-3's event contract and run the named anchor/reload test. Keep
   SLI acceptance partial until the approval, standalone, and integration
   gates pass. SLI approval does not authorize implementation of DRAFT ORD.

## Verification procedure

This draft changes no production code or tests. No runtime verification has
run. During implementation, use `scripts/run_tests.sh`, with the scoped TUI
baseline and verification passes required by AGENTS.md. Never run the entire
`tests/tui/` directory. Run the project default suite before and after agent
code changes if the environment permits; record unavailable tests explicitly.

Use these relevant targets in the scoped pass:

```bash
scripts/run_tests.sh tests/agent/test_tool_blocked_callback.py tests/agent/test_tool_batch_callback.py tests/agent/test_tool_executor_attempt_token.py tests/agent/test_tool_guardrails.py tests/tui/test_tool_blocked_slot_identity.py tests/tui/test_tool_generation_pairing.py tests/tui/test_stream_ingress.py tests/tui/test_tool_call_state_machine.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_invariants.py
```

Run the deferred regression alone between baseline and verification:

```bash
scripts/run_tests.sh tests/tui/test_tool_blocked_slot_identity.py::TestBlockedSlotCLI::test_gpr_3_blocked_same_name_call_does_not_consume_allowed_slot
```

Add ORD's targeted pairing and mount-order files during integration. Store
test logs under `~/.hermes/slot-identity-verification/`. Record the source
commit, test command, parameter-case counts, failures, skips, and pending
integration gates. Approval does not establish runtime acceptance.

## Change control

If an APPROVED revision changes behavior, return this spec to DRAFT. Name the
affected issue IDs and mark their evidence unverified. Do not amend concept
clauses or approved GPR behavior silently. No new concept clause is proposed
by this draft.

## Test file layout

Keep executor tests outside the TUI test directory. Use existing fixtures,
`SimpleNamespace`, and targeted mocks. Mounted cleanup tests require Pilot;
pure CLI pairing tests use a recording TUI.

```python
# tests/agent/test_tool_blocked_callback.py
# Eight named tests for SLI-1; parameterize both executor paths.

# tests/tui/test_tool_blocked_slot_identity.py
class TestBlockedSlotCLI: ...         # Seven named tests for SLI-2.
class TestBlockedSlotIngress: ...     # Nine named tests for SLI-3.
# Total: 24 named tests, including one pending ORD integration test.
```
