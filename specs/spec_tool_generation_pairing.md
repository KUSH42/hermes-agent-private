# TUI — Tool Generation Pairing Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** partial <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** GPR-1..GPR-5 (second panel for one call; orphaned generation panels; sibling calls nested by stack inference; a placed block replaced by a static diff)
**Test file:** `tests/tui/test_tool_generation_pairing.py`
**Estimated tests:** 23
**Decision:** GPR-4 confirmed by the user on 2026-10-15: parallel top-level calls render flat.
**Related specs:** `spec_tool_mount_order.md` (ORD), `spec_tool_group_adjacency.md` (GRP; its GRP-3 gate scans `services/tools.py` for panel removals), `spec_output_history_single_mode.md` (OHM).
**Amendment:** FU-2, GPR-2/GPR-3 identity supersession (2026-10-15).
**Review baseline:** `71ef9ec73ef`; TGI/TRL implemented, TGP/TRB/TRF APPROVED.
**Execution owner:** [Completion plan, FU-2](archive/tool-placement-completion-records.md#fu-2-gpr-identity-supersession).

The header includes the implemented FU-2 amendment. GPR-1, GPR-4, GPR-5,
and the GPR-2/3 legacy path retain their implementation and historical
evidence. The identity amendment has passing scoped acceptance in
[order-2 evidence](order-2-verification/SUMMARY.md), including removal
acknowledgement and both live synthetic fixtures. Overall acceptance stays
partial: the amendment does not prove every original live-terminal gate
or real-provider behavior.

Review log: pass 1 (2026-10-15) found 3 HIGH, 11 MEDIUM, 9 LOW; all applied.
GPR-5 was added from pass-1 finding 13.
Pass 2 (2026-10-15) found 4 HIGH, 3 MEDIUM, 0 LOW; all applied; none rejected.
Pass 3 (2026-10-15) found 0 HIGH, 1 MEDIUM, 0 LOW; applied; none rejected.
Pass 4 (2026-10-15) found 1 HIGH, 0 MEDIUM, 1 LOW; applied; none rejected.
Blocked duplicate-name slots are explicitly deferred below; no agent API change.
Pass 5 (2026-10-15) found 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED then.
GPR-3 returned to DRAFT for ORD-3 shared compatibility decision (2026-10-15);
acceptance stays unverified. Pass 6 found 0 HIGH, 0 MEDIUM, 0 LOW on that
version. GPR-3 revised for the shared admission adoption decision required by
ORD pass 9. Pass 7 found 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED.

Pass 8 (2026-10-15), fresh reviewer `gpr_amendment_pass8` without earlier
context, reports 0 HIGH, 0 MEDIUM, and 0 LOW on the 798-line FU-2 draft.
GPR-2/3's amendment moves from DRAFT to APPROVED. No findings require fixes
or rejection. Earlier GPR issue evidence retains its original scope.
The archived FU-2 records ([completion records](archive/tool-placement-completion-records.md#fu-2-gpr-identity-supersession)) hold document verification; runtime
acceptance remains unverified. No implementation is authorized.

Implementation (2026-10-15): all five issues; 23 tests in the test file pass
on the archive display (headless Pilot and CLI stubs). On the pre-change
code, 21 of the 23 tests fail; the 2 guard tests pass, as expected.
Acceptance is partial: no live-terminal or real-model run. Notes:
- The service accepts `selected_generation` and views store
  `generation_sequence` (ingress passes its event sequence at projection;
  direct calls use negative local values). Ingress-side generation records
  and sending `selected_generation` belong to ORD-3 step 7.
- Code fact: `classify_tool("delegate_task")` is UNKNOWN (not in
  `TOOL_REGISTRY`); only seed names such as `delegate`, `think`, `plan`, and
  skill tools are AGENT. The delegate tests use `delegate` so they can fail
  on the old code.
- The selector identity is `(slot index, generation_sequence)`;
  `_adopt_selected_generation` matches the identity's last element.

---

## Summary

A tool call can show two panels: the panel opened at argument generation and
a second panel opened at start. The generation panel then stays in GENERATED
phase until the session ends. Three causes exist: a stale generation index in
the CLI, a tool-name repair between generation and start, and a slot index
reused by a later API response in the same turn. This spec pairs generation
and start by slot, removes generation panels whose call never starts, stops
nesting parallel top-level calls under a running `delegate_task`, and keeps a
placed block in place when its call completes with an edit diff.

### FU-2 amendment: identity supersession

This amendment implements the user's FU-2 option A decision from
2026-10-15. TGP and TRB are APPROVED after joint pass 8. The contracts below
take effect together with order-2 implementation, after a fresh GPR review
reports zero issues. This amendment authorizes no implementation.

The [identity concept](../docs/tool-call-identity-concept.md), IC-V, IC-O,
IC-L, IC-M, IC-P, and IC-C, owns identity vocabulary, responsibility,
retirement, matching limits, placement, and legacy compatibility. IC-D
owns delivery ordering. The tool concept's placement guarantee and PHASE
transition model below still apply. No concept change is proposed.

The following table names the replacement contracts once. The original
GPR fix steps and tests below describe the implemented legacy path where
this table limits their scope.

| GPR contract | Identity-path owner after order-2 implementation | Retained behavior |
| --- | --- | --- |
| GPR-2 response-boundary rules (a)/(b) and generation Fix step 4 | [TRB-2, Fix](spec_tool_response_boundaries.md#trb-2--panels-of-a-retired-response-stay-until-turn-end) uses response identity and close notifications. | Generations without identity retain both heuristics. Retry exclusion, stream-end bookkeeping, turn-start reset, and turn-end cleanup remain backstops; TGP/TRB own their added locking and fields. |
| GPR-3 Fix step 1, CLI smallest-compatible-slot selection | [TGP-1](spec_tool_generation_identity_projection.md#tgp-1--the-cli-ignores-the-call-identity) selects for identity-bearing starts and blocked notifications using the TGI matcher. | Events without identity retain GPR-3/SLI-2 selection. User retries consume no pending generation. Identity without a provider call ID follows TGP's response-scoped fallback, not the legacy branch. |
| GPR-3 Fix step 4, downstream selector fallback | [TGP-2](spec_tool_generation_identity_projection.md#tgp-2--the-shared-selector-falls-back-by-name-after-an-identity-decision) adds `exact_only` through admission and projection. | GPR keeps widget compatibility, renaming, and ORD's admitted selection. Non-identity calls retain fallback. ORD's logged projection failure remains the result when an admitted selection is absent. |
| GPR-1 removal helper as used by GPR-2 response retirement | [TRB-2, Ordered generation removal](spec_tool_response_boundaries.md#ordered-generation-removal) owns the optional `removal_done` future, cancellation return forwarding, and ingress projection barrier. | Existing callers keep their behavior. GPR-1 still owns unindexing, mount acknowledgement, shell removal, lease release, generation reservation release, and traceback logging with retained charges on failure. |

The removal acknowledgement proves completed cleanup, not index removal
alone. TRB-2 owns success, failure, cancellation, rebind, and shutdown
handling. Admission remains nonblocking; the response-lock holder never
waits for UI removal. GPR's original removal snippet applies when no
`removal_done` is supplied. TRB-2 defines that optional extension and its
tests; this amendment adds no second removal algorithm.

After adoption, production streamed CLI events use the identity path.
Legacy producers, direct calls without identity, and user retries keep
their documented compatibility paths. The blocked duplicate-name finding
below describes the original GPR limit. SLI supplements it; TGP supplies
identity selection. Missing-provider-ID limits remain open under concept
IC-M and plan FU-1. This amendment neither accepts nor closes those limits.

### Amendment acceptance and evidence

The following criteria concern document consistency. Runtime acceptance
remains with the linked implementation owners.

| Criterion | Required result | Evidence owner |
| --- | --- | --- |
| GPR-A-C1 | Each superseded GPR-2/3 rule names one approved replacement; legacy selection and retry exclusion remain explicit. | Supersession table; fresh GPR review and completion-plan GPR-A3 checks. |
| GPR-A-C2 | Completed removal, retained cleanup ownership, nonblocking admission, and the TRB-2 barrier have one detailed owner. | TRB-2 "Ordered generation removal"; fresh GPR review. |
| GPR-A-C3 | GPR-1/4/5, all original fix steps, and all 23 named GPR tests remain unchanged; historical evidence proves only its original scope. | Baseline comparison with `71ef9ec73ef`; completion-plan GPR-A3. |
| GPR-A-C4 | Amendment approval requires a fresh zero-issue GPR pass; implementation and runtime acceptance remain separate and unverified. | Review log; TGP/TRB/TRF verification procedures for later runtime checks. |

Run the existing 23 GPR tests during order-2 verification to retain legacy
coverage. TGP's identity and selector tests and TRB's bookkeeping, delayed
mount, removal failure, teardown, and archive-order checks own the new
behavior. TRF owns required close-delivery failures. Their verification
procedures remain unchanged. No test or runtime check runs for this
document-only amendment. The completion plan records passing document
evidence for GPR-A-C1 through GPR-A-C4; runtime acceptance is unverified.

### Concept-doc citations

- `docs/concept.md` UX guarantee 8 (Placement stability, v3.11): GPR-1 removes
  only panels whose call never started; GPR-5 stops replacing a placed block.
- `docs/concept.md` §"PHASE transition model": no edge leaves GENERATED except
  to STARTED. GPR-1 removes an abandoned generation view without a PHASE
  transition and adds no edge.
- `docs/concept.md` changelog v3.6.1: `_pop_pending_gen_for` prefers the exact
  `gen_index` before the FIFO fallback. GPR-2 and GPR-3 keep that rule and make
  the CLI send the right index.
- `docs/concept.md` §"PHASE transition model" rules 2 and 5: preemption mounts
  a new block and keeps the prior one. The second panel without a DOM id when
  `#tool-<id>` exists (`services/tools.py:946-952`) is that designed behavior
  and is out of scope.

---

## GPR-1 — Generation panels whose call never starts stay mounted

### Problem

Three sites drop a GENERATED view from the index but leave its panel mounted:

1. `open_tool_generation` (`hermes_cli/tui/services/tools.py:1597`) writes
   `self._tool_views_by_gen_index[gen_index] = view` without a check. Slot
   indices restart for each API response: the chat-completions path resets
   its slot map per response (`agent/chat_completion_helpers.py:1389-1396`)
   and fires at line 1541; the Anthropic path uses the content-block index
   (line 1680); Bedrock uses its own counter (lines 1271-1277). The first slot
   is therefore not always 0, but indices repeat across responses. A GENERATED
   view left from an earlier response is overwritten; its panel stays in the
   DOM and no index refers to it.
2. `lc_clear_turn_state` (`services/tools.py:2282-2288`) pops stale GENERATED
   views at turn end but does not remove their panels.
3. `cancel_tool_call(gen_index=...)` (`services/tools.py:1954-1956`) pops the
   view without removing its panel. It has no caller today.

A call never starts when the model names an unknown tool and repair fails
(`agent/conversation_loop.py:3173-3176`), or when a stream dies during
argument generation.

### Fix

Add to `ToolRenderingService`:

```python
def _discard_generation(self, gen_index: int, view: "ToolCallViewState") -> None:
    """Remove a GENERATED view whose call never started. It has no archive entry."""
    if self._tool_views_by_gen_index.get(gen_index) is view:
        del self._tool_views_by_gen_index[gen_index]
    queue = getattr(self, "_pending_gen_by_name", {}).get(view.tool_name)
    if queue is not None and gen_index in queue:
        queue.remove(gen_index)
        if not queue:
            del self._pending_gen_by_name[view.tool_name]
    widget = view.panel or getattr(view.block, "_tool_panel", None) or view.block
    if widget is not None:
        async def remove_generation():
            from ..transcript.live import detach_live_shell, release_live_shell
            acknowledgement = getattr(widget, "_history_mount_ack", None)
            if acknowledgement is not None:
                await acknowledgement
            if widget.is_attached:
                await detach_live_shell(widget)
            else:
                release_live_shell(widget)
            generation = getattr(view.block, "_history_generation_reservation", None)
            if generation is not None:
                generation.release()
                view.block._history_generation_reservation = None
        self.app.run_worker(remove_generation(), exclusive=False)
        self.app._browse_total = max(0, self.app._browse_total - 1)
```

- In `MessagePanel._mount_nonprose_block`, store the `AwaitMount` returned
  by each top-level `self.mount(block, ...)` in `block._history_mount_ack`.
  Store the acknowledgment on the mounted shell, not the wrapped tool block.
  If the host is unattached and returns before scheduling a mount, no
  acknowledgment exists. Cleanup then releases the unmounted shell directly.
  A scheduled mount must finish before removal and capacity release. If mount
  or removal raises, log with a traceback and keep charges until ownership
  is resolved; do not release capacity while a subtree may still mount.
- No `_set_view_state` call: GENERATED has no legal exit except STARTED.
- `detach_live_shell` (`transcript/live.py:121-124`) owns removal and lease
  release. When `history.enabled` is not True (test hosts only, after OHM-1)
  the widget has no lease and `release_live_shell` is a no-op.
- `_browse_total` is incremented by `open_gen_block`,
  `open_execute_code_block`, and `open_write_file_block`
  (`services/tools.py:882`, `902`, `926`). This is the first decrement; other
  removal paths (`remove_streaming_tool_block`, `tools.py:1236-1251`) are out
  of scope.
- `_pending_gen_arg_deltas` has no writer (`tools.py:445`, `1606`, `1956`,
  `2265-2267` only initialize or pop it), so the helper does not touch it.

Call sites:

1. `open_tool_generation` gains keyword-only `new_response: bool = False`.
   Before the block is opened:

   ```python
   if new_response:
       for gi, prior in list(self._tool_views_by_gen_index.items()):
           if prior.state == ToolCallState.GENERATED:
               self._discard_generation(gi, prior)
   prior = self._tool_views_by_gen_index.get(gen_index)
   if prior is not None and prior.state == ToolCallState.GENERATED:
       self._discard_generation(gen_index, prior)
   ```

   The CLI owns `new_response` (GPR-2). The kwarg travels through
   `StreamIngress` in `kwargs`, like `attempt`.
2. `lc_clear_turn_state`: replace the pop loop at lines 2283-2288 with
   `self._discard_generation(gi, v)` for each stale GENERATED view. Keep the
   name-deque rebuild at lines 2289-2297.
3. `cancel_tool_call`: replace lines 1955-1956 with
   `view = self._tool_views_by_gen_index.get(gen_index)` and, when it is not
   None and GENERATED, `self._discard_generation(gen_index, view)`.

### Behavior table

| Event | Prior view at index | Result |
|---|---|---|
| `open_tool_generation(i, "x")` | none | open normally |
| `open_tool_generation(i, "x")` | GENERATED | prior panel removed, then open |
| `open_tool_generation(i, "x")` | adopted (index cleared on adoption, `tools.py:1534`) | open normally |
| `open_tool_generation(i, "x", new_response=True)` | any GENERATED views | all GENERATED panels removed, then open |
| turn end | GENERATED left | panel removed, indexes cleared |
| `cancel_tool_call(gen_index=i)` | GENERATED | panel removed |

### Acceptance criteria

- Fixture: Pilot app. Action: `open_tool_generation(0, "frobnicate_widget")`,
  then `open_tool_generation(0, "terminal")`, then `await pilot.pause()`.
  Result: one ToolPanel in the `MessagePanel`, labeled for `terminal`;
  `app._svc_transcript.ledger` holds no lease for the removed shell. Failure:
  two panels or a leaked lease. Verification: Pilot test.

### Tests (6)

- `test_regression_gpr_1_index_reuse_removes_orphan_generation_panel` — the
  acceptance fixture. Why: an unstarted call must not leave a spinning header.
- `test_gpr_1_new_response_discards_all_generated_views` — GENERATED views at
  slots 1 and 2, then `open_tool_generation(0, "terminal", new_response=True)`
  and `await pilot.pause()`; only the new panel remains. Why: slots from an
  earlier response never start.
- `test_gpr_1_turn_end_removes_unstarted_generation_panel` — GENERATED view at
  turn end; after `lc_clear_turn_state` and `await pilot.pause()`, the panel is
  gone. Why: the turn must not end with a live-looking header.
- `test_gpr_1_discard_releases_live_shell_lease` — on the archive display,
  feed an argument delta before discarding. After the worker runs, the shell
  lease and `block._history_generation_reservation` are both cleared, and
  ledger charges return to the pre-generation baseline. Why: both charges
  consume history capacity.
- `test_gpr_1_discard_before_mount_ack_leaves_no_shell_or_charge` — open and
  discard without an intervening Pilot pause; after cleanup, no shell or
  generation-preview charge remains. Why: scheduling a mount must not evade
  discarded-view cleanup.
- `test_gpr_1_adopted_generation_not_discarded` — an adopted view at index 0
  survives `open_tool_generation(0, ...)` and `await pilot.pause()`. Why: the
  discard must target only unstarted views.

---

## GPR-2 — The CLI keeps stale generation indices

### Problem

`HermesCLI._pending_gen_index` (`cli.py:3061`) maps a tool name to a deque of
slot indices. `_on_tool_gen_start` appends (`cli.py:12562`); `_on_tool_start`
pops (`cli.py:12743-12748`). Nothing else removes entries, including at turn
end. An index whose call never started stays in the deque, and a later start
for the same name pops it.

Example: response 1 generates `frobnicate_widget` at slot 0 and `terminal` at
slot 1. `frobnicate_widget` matches no tool and repair fails, so the agent
rejects the batch (`agent/conversation_loop.py:3177`) and no call starts.
Response 2 generates `terminal` at slot 0. The CLI deque for `terminal` is
`[1, 0]`, so the start pops the stale 1. `_pop_pending_gen_for(...,
gen_index=1)` finds the stale response-1 view at slot 1 with the same name and
adopts it (`services/tools.py:1531-1542`). The output lands in the old panel,
and the response-2 panel at slot 0 stays GENERATED.

### Response boundary (owner: the CLI)

For identity-bearing generations, the FU-2 supersession table replaces
rules (a)/(b) and Fix step 4 with TRB-2. This section retains the legacy
contract and its original evidence.

All starts of response N reach the CLI before the first generation of
response N+1. The agent signals the end of the response stream
(`agent/conversation_loop.py:3382-3386`, when `stream_delta_callback` is set)
and then runs the batch (line 3388); the next API call starts only after
`_execute_tool_calls` returns. A generation therefore begins a new response
when either holds:

- (a) a non-retry `_on_tool_start`, or `_stream_delta(None)`, ran after the
  last generation;
- (b) the incoming `idx` is already pending (a slot index is unique within one
  response).

A user retry also calls the start callback, outside the batch loop
(`agent/agent_runtime_helpers.py:1526-1548`), possibly during a streaming
response. It must not mark a boundary. The UI registers
`_svc_tools._pending_retry[attempt]` before it launches the retry worker
(`services/tools.py:2159-2170`), so the CLI can test membership.

Residual gaps:

- A rejected batch (no start, no `None` signal) followed by a response whose
  slot indices are all new. Wrong pairing then needs the same tool name in
  both responses; GPR-1 removes the leftover panel at turn end.
- A TTS-only configuration (`_stream_callback` set, `stream_delta_callback`
  not set, `run_agent.py:3191-3196`) has no `None` signal; rule (a) still
  applies through the start events.

### Fix

1. Add `self._gen_boundary_pending = False` next to `_pending_gen_index`
   (`cli.py:3061`).
2. In `_on_tool_start`, before selecting a generation index and before
   `tui.call_from_thread(tui.start_tool_call, ...)`, save:

   ```python
   is_retry = attempt is not None and attempt in tui._svc_tools._pending_retry
   ```

   If `is_retry`, send `gen_idx=None`, omit `generated_name`, and leave the
   generation deques unchanged. Otherwise perform GPR-3 selection. After
   dispatch and before the background-terminal return, mark the boundary
   only when `not is_retry`. Use the saved value: projection removes retry
   membership during dispatch. Pass `is_retry=is_retry` in the start kwargs
   for ORD-3 capture-time anchor matching. `start_tool_call` accepts the flag
   without replacing its existing retry-state calculation.
3. In `_stream_delta`, in the `text is None` branch (`cli.py:4282`), set
   `self._gen_boundary_pending = True`.
4. In `_on_tool_gen_start`, before the append at line 12562:

   ```python
   new_response = self._gen_boundary_pending or any(
       idx in queue for queue in self._pending_gen_index.values())
   if new_response:
       self._pending_gen_index.clear()
       self._gen_boundary_pending = False
   ```

   Pass it on: `tui.call_from_thread(tui.open_tool_generation, idx, tool_name,
   new_response=new_response)`.
5. At turn start, next to `self._reset_stream_state()` at `cli.py:14580`, add
   `self._pending_gen_index.clear()` and `self._gen_boundary_pending = False`.
   Do not clear the deques inside `_reset_stream_state`: it also runs from
   `_stream_delta(None)` (`cli.py:4282-4285`), before the starts arrive.

### Acceptance criteria

- Fixture: `HermesCLI` with a stub TUI that records `call_from_thread` calls.
  Action: the example sequence through `_on_tool_gen_start` and
  `_on_tool_start`. Result: the `terminal` start carries `gen_idx == 0`, and
  the response-2 generation carries `new_response=True`. Failure: any other
  value. Verification: unit test.

### Tests (5)

- `test_regression_gpr_2_rejected_batch_slots_do_not_pair_next_response` — the
  acceptance fixture. Why: a stale slot adopts the wrong panel.
- `test_gpr_2_start_marks_next_generation_as_new_response` — gen, start, gen:
  the second gen carries `new_response=True` and the deques hold only its
  slot. Why: rule (a).
- `test_gpr_2_retry_start_does_not_mark_boundary` — with `attempt` in the stub
  `_svc_tools._pending_retry`, `_on_tool_start` leaves
  `_gen_boundary_pending` False. Why: a user retry during streaming must not
  discard that response's generation panels.
- `test_gpr_2_same_name_retry_preserves_generation_queue` — keep a pending
  same-name slot and make the dispatch stub remove retry membership. Assert
  `gen_idx=None`, unchanged deques, and no boundary flag. Why: retry adoption
  must not consume a streamed call's slot or race projection.
- `test_gpr_2_stream_end_keeps_pending_indices_and_turn_start_clears_them` —
  `_stream_delta(None)` keeps the deques and sets the flag; the turn-start path
  empties both. Why: starts arrive after the response stream ends, and
  indices from a finished turn never pair.

---

## GPR-3 — A repaired tool name breaks generation pairing

For identity-bearing starts and blocked notifications, the FU-2 table
limits Fix steps 1 and 4 to their retained responsibilities. TGP-1 owns CLI
selection; TGP-2 owns `exact_only`. The legacy algorithm below stays intact.

### Problem

`agent/conversation_loop.py:3167-3172` repairs an unknown tool name after the
stream ends (abridged; line 3171 also prints a notice):

```python
repaired = agent._repair_tool_call(tc.function.name)
if repaired:
    tc.function.name = repaired
```

Generation already fired with the original name
(`agent/chat_completion_helpers.py:1541`). The start fires with the repaired
name. The CLI finds no deque for it and sends `gen_idx=None`
(`cli.py:12743-12749`). The service name lookup fails, opens a second panel,
and leaves the generation panel GENERATED until GPR-1 removes it at turn end.

### Fix

`repair_tool_call` (`agent/agent_runtime_helpers.py:1671`) is deterministic
for a fixed `agent.valid_tool_names`. The CLI repeats it to find the slot. No
agent API change.

1. CLI, for non-retry starts only (GPR-2 owns `is_retry`), replace the pop at `cli.py:12743-12748` with:

   ```python
   gen_idx = None
   agent = getattr(self, "agent", None)
   candidates = []
   for name, queue in self._pending_gen_index.items():
       if not queue:
           continue
       if name == function_name or (
               agent is not None and name not in agent.valid_tool_names
               and agent._repair_tool_call(name) == function_name):
           candidates.append((queue[0], name))
   if candidates:
       gen_idx, key = min(candidates)          # smallest pending slot wins
       self._pending_gen_index[key].popleft()
       if not self._pending_gen_index[key]:
           del self._pending_gen_index[key]
       if key != function_name:
           _kw["generated_name"] = key
   ```

   For batches where every generated call starts, starts follow `parsed_calls` order (`agent/tool_executor.py:210-215`), which
   is slot order, so the smallest slot pairs a batch with both `Patch_tool` and
   `patch` correctly.
2. `ToolRenderingService.start_tool_call` (`services/tools.py:1693-1698`): add
   keyword-only `generated_name: "str | None" = None`. Pass it to
   `_pop_pending_gen_for(tool_name, gen_index=gen_index,
   generated_name=generated_name)`.
3. `_pop_pending_gen_for` (`tools.py:1528-1546`): in the exact-index branch,
   accept `view.tool_name in (tool_name, generated_name)`. On a match by
   `generated_name`, remove `gen_index` from
   `_pending_gen_by_name[generated_name]`. Do not use `generated_name` in the
   FIFO and dict-walk fallbacks.
4. Define module-level `services/tools.py::generation_widget_signature(name)`
   as the single owner of generation widget compatibility. Return the block
   class and top-level panel class using the selection rules below. Generation
   creation, service adoption, and ORD-3 admission capture use this helper;
   do not repeat those rules.

   Also define pure `select_generation_candidate(by_index, name_queues,
   tool_name, gen_index=None, generated_name=None, is_retry=False)` as the
   single owner of generation selection. It returns `(selected, discard)`
   identities without mutating its inputs; both are `None` if no candidate
   qualifies. A compatible candidate returns `(identity, None)`; an
   incompatible candidate returns `(None, identity)`. Preserve the existing exact-index,
   name-FIFO, and dictionary fallback rules: an indexed different name blocks
   fallback; only GENERATED views are candidates; `generated_name` participates
   only in exact-index matching. A retry returns `(None, None)`. The caller
   performs index removal for `selected` or unstarted-generation discard for
   `discard` after the decision. `_pop_pending_gen_for` delegates to this
   selector rather than repeating selection rules. It returns the selected
   view after index removal; for a discard decision, it calls
   `_discard_generation` with that identity's actual index/view and returns
   `None`. No discard path dereferences an already-null `gen_view`.

   Ingress generation records and service views expose the same selection
   fields: index, name, state, and unique generation-event sequence. Store the
   sequence on the view when generation projects. For ingress starts add
   `selected_generation=...` (Ellipsis means no admission decision supplied).
   Explicit `None` means fresh construction. A selected identity must match
   that exact GENERATED view and compatible signature; no second fallback.
   Unexpected absence raises a logged projection failure under ORD-3. Direct
   calls outside ingress use the shared selector and the existing fallbacks.
   Admission invalidates records on cancellation, same-index replacement,
   response boundary, and turn cleanup before selection. No selector calls a
   language model or reads the UI from the admission thread.

   Apply the shared compatibility decision before the adoption
   `if gen_view is not None` (`tools.py:1734`): the generation path picks the block
   class by name (`tools.py:1574-1579`: `ExecuteCodeBlock` for `execute_code`,
   `WriteFileBlock` for `write_file`/`create_file`, else `StreamingToolBlock`).
   The signature uses both block class and panel type.
   `classify_tool(name) == ToolCategory.AGENT` requires `SubAgentPanel`;
   other top-level names require `ToolPanel`. An incompatible candidate
   becomes the selector's discard identity and yields `gen_view=None` before
   the adoption `if`/`else`. The fresh branch opens the correct block.
   Removal targets an unstarted call and is not a move.
5. If adoption remains compatible and `gen_view.tool_name != tool_name`,
   rename the adopted block before `_wire_args`. Exact-name adoption skips
   this rename entirely. The category-class update applies only to ToolPanel.
   For SubAgentPanel, keep its own header/count rendering and do not access
   `_category`, `_tool_name`, or category CSS classes on that shell:


   ```python
   gen_view.tool_name = tool_name
   gen_view.label = label
   block._tool_name = tool_name
   block._label = label
   header = getattr(block, "_header", None)
   if header is not None:
       header._label = label
       header._tool_name = tool_name
       header._refresh_tool_icon()
       header.refresh()
   panel = getattr(block, "_tool_panel", None)
   from hermes_cli.tui.tool_panel import ToolPanel
   if isinstance(panel, ToolPanel):
       from hermes_cli.tui.tool_category import classify_tool, ToolCategory
       panel.remove_class(f"category-{panel._category.value}")
       panel._tool_name = tool_name
       panel._category = classify_tool(tool_name)
       panel.add_class(f"category-{panel._category.value}")
       if hasattr(block, "_should_strip_cwd"):
           block._should_strip_cwd = panel._category == ToolCategory.SHELL
   ```

   `StreamingToolBlock` reads `self._tool_name` for its tool spec and link
   handling (`tool_blocks/_streaming.py:326, 398, 638, 664, 787, 934`;
   `tool_blocks/_block.py:164-165`). The header assignment follows
   `write_file_block.py:179`.
6. `StreamIngress`: for a start with `generated_name`, compute
   `original_preview_key = replace(event, attempt=None,
   tool_name=generated_name).preview_key`. In `_insert`, add that key to
   `sealed`, alongside the existing start-key seal. In `_project_one`, after
   the callback, discard it from both `omitted` and `sealed`. Projection must
   clear sealing so a later response can reuse that name and slot.

### Acceptance criteria

- Fixture: Pilot app. Action: `open_tool_generation(0, "Patch_tool")`, then
  `start_tool_call("c1", "patch", {}, 0, generated_name="Patch_tool")`, then
  `await pilot.pause()`. Result: one ToolPanel; header label is the `patch`
  display name; `block._tool_name == "patch"`; view state STARTED. Failure:
  two panels or the old name anywhere. Verification: Pilot test.

### Tests (9)

- `test_regression_gpr_3_repaired_name_adopts_generation_panel` — the
  acceptance fixture. Why: a repaired call is still one call.
- `test_gpr_3_cli_sends_generated_name_for_repaired_start` — CLI unit test; the
  stub agent's `_repair_tool_call` calls
  `agent.agent_runtime_helpers.repair_tool_call` and `valid_tool_names =
  {"patch"}`; after `_on_tool_gen_start(0, "Patch_tool")` and
  `_on_tool_start("c1", "patch", {})`, the TUI stub receives `gen_idx=0` and
  `generated_name="Patch_tool"`. Why: pairing must use the agent's own repair.
- `test_gpr_3_smallest_slot_wins_between_exact_and_repaired_names` —
  `Patch_tool` at slot 0, `patch` at slot 1; two `patch` starts receive slots 0
  then 1. Why: outputs must not swap panels.
- `test_gpr_3_block_class_change_opens_fresh_block` — generation
  `Write_File` (generic block), start `write_file`; after `await
  pilot.pause()`, one `WriteFileBlock` panel and no generic panel. Why: a
  repaired name can need a different block class.
- `test_gpr_3_exact_index_name_mismatch_without_generated_name_still_rejected`
  — `generated_name=None` and a different name at the index returns `None`.
  Why: L-TB2-2 protection for unrelated names stays.
- `test_gpr_3_original_name_slot_reusable_after_repaired_start` — repaired
  start projects, then another response reuses the original name and slot;
  its argument preview renders. Why: sealing belongs to one response.
- `test_gpr_3_exact_delegate_adoption_keeps_subagent_panel` — exact-name
  delegate generation/start adopts the same SubAgentPanel without category
  access. Why: ordinary delegate starts must not fail during renaming.
- `test_gpr_3_repaired_delegate_opens_correct_panel_type` — generic generation
  repaired to `delegate_task` leaves one SubAgentPanel after cleanup.
  Why: block-class equality alone does not prove panel compatibility.
- `test_gpr_3_repaired_terminal_updates_icon_and_shell_output_policy` — mount
  `Terminal_tool`, pause, then start `terminal` with that generated name.
  Assert the same panel remains, the header icon equals `get_tool_icon("terminal")`,
  and `_should_strip_cwd` is True. Why: repaired calls use canonical rendering.

---

## GPR-4 — Parallel top-level calls nest under a running delegate

### Problem

`_compute_parent_depth` (`services/tools.py:1488-1494`) and the non-adopted
branch of `open_streaming_tool_block` (`tools.py:957-960`) set a top-level
call's parent to `self._agent_stack[-1]`. `_agent_stack` is pushed only in
that non-adopted branch (`tools.py:977-978`). `app._explicit_parent_map` has
no writer in production code (reads only at `tools.py:958` and `1489`).

- Subagent tool calls do not use the top-level start path. `delegate_tool`
  relays child activity through `tool_progress_callback`
  (`tools/delegate_tool.py:761`, `1206`, `1406`), rendered by
  `handle_subagent_event` (`services/tools.py:590-635`).
- With a streaming provider, `delegate_task` is adopted from a generation
  panel, so `_agent_stack` is never pushed and parallel calls render flat.
- With a non-streaming provider, `delegate_task` takes the non-adopted branch
  and is pushed. A parallel `terminal` call in the same batch then renders as
  a `ChildPanel` inside the delegate panel (`widgets/message_panel.py:826-836`).

### Fix (user-confirmed 2026-10-15)

1. `_compute_parent_depth` returns `(None, 0)`. Delete the
   `_explicit_parent_map` and `_agent_stack` reads (lines 1489-1493).
2. Service `open_streaming_tool_block`:
   - replace lines 957-960 with `parent_tool_call_id = None`;
   - replace lines 972-974 with `depth = 0`;
   - delete lines 976-982 (stack push and parent `children` update);
   - delete lines 1002-1012 (depth-limit warning; it needs a parent).
   Line 989 (`_ToolCallRecord(parent_tool_call_id=...)`) keeps the local,
   now `None`. Remove `parent_tool_call_id` and `depth` keywords from the
   `msg.open_streaming_tool_block(...)` call at lines 1017-1018, because step
   4 removes those MessagePanel parameters.
3. Delete `_agent_stack` at all sites: initialization `services/tools.py:435`,
   removals `tools.py:1132` and `1206`, the reset at
   `services/lifecycle_hooks.py:226`, and the comment at `app.py:515`.
4. In `MessagePanel` (`widgets/message_panel.py`), delete the code that only
   served parent routing:
   - the `parent_tool_call_id` branch of `_mount_nonprose_block` (lines
     586-596) and the parameter;
   - `_flush_child_buffer` (lines 624-633), `_child_buffer`, and
     `_flush_scheduled`;
   - in `open_streaming_tool_block`: the `ChildPanel` branch (lines 826-836),
     the `parent_tool_call_id` and `depth` parameters, the
     `_subagent_panels` registration and buffer drain (lines 815-825; keep the
     `SubAgentPanel` construction and mount), and `_subagent_panels` itself
     when grep shows no other reader. Set the retained construction to
     `SubAgentPanel(depth=0)` and its mount to `_mount_nonprose_block(panel)`.
   Keep `ChildPanel`: `handle_subagent_event` mounts it
   (`services/tools.py:711-722`).
5. Tests: find them with `grep -rlE "_agent_stack|_explicit_parent_map"
   tests/` and record the count in the PR. Tests that assert nesting of
   top-level calls, or explicit-parent behavior
   (`tests/tui/test_nested_data_model.py:148-162`,
   `tests/tui/test_r3_vocab.py:249`), assert removed behavior: change them to
   assert flat rendering and say so in the docstring.

### Acceptance criteria

- Fixture: Pilot app, non-adopted path. Action: `start_tool_call("d1",
  "delegate_task", {})`, then `start_tool_call("t1", "terminal", {"command":
  "ls"})` before `d1` completes. Result: the terminal panel's parent is the
  `MessagePanel`. Failure: any `SubAgentPanel` ancestor. Verification: Pilot
  test.

### Tests (2)

- `test_regression_gpr_4_parallel_call_not_nested_under_delegate` — the
  acceptance fixture. Why: provider choice must not change the tree.
- `test_gpr_4_adopted_and_non_adopted_render_the_same_tree` — the same batch
  through both paths gives the same parent types. Why: one call sequence has
  one rendering.

---

## GPR-5 — A non-file edit diff replaces the placed block

### Problem

At tool completion, when the call produced an edit diff
(`cli.py:13015-13067`), the CLI keeps the streaming block only for file tools
(`_file_tools`, `cli.py:13035-13038`):

```python
if _was_streaming and function_name in _file_tools:
    pass  # complete_tool_call injects the diff in place
else:
    if _was_streaming:
        tui.call_from_thread(tui.remove_streaming_tool_block, tool_call_id)
    ...
    tui.call_from_thread(tui.mount_tool_block, "diff", ...)
```

`skill_manage` produces an edit snapshot (`agent/display.py:439-440`) but is
not in `_file_tools`. Its placed block is removed and a static diff block is
mounted at the end of the message, through a path outside ingress
(`mount_tool_block` is not in `STREAM_CALLBACKS`,
`services/stream_ingress.py:26-33`). This breaks UX guarantee 8. In-place
injection already works for any tool: `_diff_display_lines` is set for every
diff (`cli.py:13072`) and `complete_tool_call` passes it to
`close_streaming_tool_block_with_diff` (`services/tools.py:1905-1907`).

### Fix

Change the condition at `cli.py:13048` to `if _was_streaming:` and delete the
now unreachable `remove_streaming_tool_block` call (lines 13053-13054). The
static `mount_tool_block` diff stays only for `_was_streaming` False (a
background `terminal` call, `cli.py:12751-12753`). `_file_tools` becomes
unused; delete it.

### Acceptance criteria

- Fixture: `HermesCLI` with a stub TUI; a `skill_manage` call with an edit
  snapshot and `_was_streaming` True. Action: run the completion handler.
  Result: no `remove_streaming_tool_block` and no `mount_tool_block` call;
  `complete_tool_call` receives non-empty `diff_lines`. Verification: unit
  test.

### Tests (1)

- `test_regression_gpr_5_skill_manage_diff_injected_in_place` — the acceptance
  fixture. Why: a completing tool must not be replaced by another widget.

---

## Not in scope (recorded findings)

- Blocked duplicate-name slots: `agent/tool_executor.py:157-163,210-215`
  suppresses start callbacks for plugin- or guardrail-blocked calls. If slot
  0 and slot 1 have the same canonical tool name and only slot 1 starts,
  the smallest-slot rule can adopt slot 0. Correct identity requires an
  executor slot notification or a provider generation identifier on start;
  agent callback API changes remain outside this spec. Defer that change
  to a separate spec, with
  `test_gpr_3_blocked_same_name_call_does_not_consume_allowed_slot`, expected
  to adopt slot 1. The current pairing guarantee applies to batches where
  every generated call starts, and to unambiguous single-name candidates.
  GPR-1 removes the leftover GENERATED panel; it does not correct the
  admitted slot's identity. Record the gap in the handover before approval.
- `MessagePanel._adj_anchors` (`widgets/message_panel.py:369`, `850-853`) is
  never read by production code; `tests/tui/test_tool_blocks.py:1573-1655`
  read it. It also holds a strong reference to discarded generation panels.
  Delete it with those tests in a cleanup change.
- `cli.py:13082-13130` mounts static previews for `execute_code` and
  `read_file` through `tui.mount_tool_block`. In TUI mode that path needs
  `_was_streaming` False, and every non-background call is added to
  `_active_stream_tool_ids` (`cli.py:12757-12758`, read at `12864`), so it is
  unreachable for those tools. Do not route it through ingress: the
  `rerender_fn` callable would fail `StreamIngress._size`
  (`stream_ingress.py:352-390`) and stop the stream.
- `MessagePanel.mount_tool_block` accepts `parent_id` and never reads it
  (`widgets/message_panel.py:743`).
- Mount paths: `open_gen_block`, `open_execute_code_block`,
  `open_write_file_block`, `_create_write_fallback`, service
  `open_streaming_tool_block`, and `mount_tool_block` all end in
  `MessagePanel._mount_nonprose_block`, where ORD-3 stamps. Subagent
  `ChildPanel`s mount through `SubAgentPanel.add_child_panel`
  (`services/tools.py:711-722`) inside their parent's body and are not
  top-level.

---

## Implementation order

1. GPR-1 — removal helper; GPR-2 and GPR-3 rely on it.
2. GPR-2 — correct indices and the response boundary.
3. GPR-3 — repaired-name pairing; uses the exact-index branch after GPR-2.
4. GPR-4 — flat rendering of parallel top-level calls.
5. GPR-5 — independent; can land first.

Targeted test runs: `test_tool_generation_pairing.py`,
`test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`,
`test_stream_ingress.py`, `test_invariants.py`, the files from the GPR-4 grep,
and `test_tool_blocks.py`.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

For the FU-2 amendment, a behavioral change to its approved TGP-1/2 or TRB-2
dependencies reopens GPR-2/3 and invalidates amendment document evidence.
Keep unchanged GPR issue evidence and historical acceptance separate.
GPR's review count continues from pass 7; the amendment does not reset it.

---

## Test file layout

```python
# tests/tui/test_tool_generation_pairing.py

class TestOrphanGeneration: ...    # GPR-1, 6 tests
class TestCliSlotIndices: ...      # GPR-2, 5 tests
class TestRepairedNamePairing: ... # GPR-3, 9 tests
class TestTopLevelParent: ...      # GPR-4, 2 tests
class TestDiffInPlace: ...         # GPR-5, 1 test
# Total: 23 tests
```

FU-2 implementation (2026-10-15): TGP-1/2 and TRB-2 apply the reviewed
supersession and removal-acknowledgement contract. The user requests order-2
implementation after approval. The linked order-2 evidence owns runtime
results. Review counts and the original GPR requirement bodies stay unchanged.
