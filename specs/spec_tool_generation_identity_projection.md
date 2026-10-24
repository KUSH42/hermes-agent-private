# TUI — Tool generation identity projection spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `dev`
**Review baseline:** `59afec5aadc` (2026-10-15; TGI/TRL implemented)
**Addresses:** TGP-1..TGP-3; completion plan gap P1
**Test file:** `tests/tui/test_tool_generation_identity_projection.py`
**Estimated tests:** 14
**Depends on:** `spec_tool_generation_identity_contract.md` (TGI) and `spec_tool_response_identity_lifecycle.md` (TRL), both IMPLEMENTED; scoped acceptance passed
**Related specs:** `spec_tool_response_boundaries.md` (TRB), `spec_tool_generation_pairing.md` (GPR), `spec_tool_blocked_slot_identity.md` (SLI), `spec_tool_mount_order.md` (ORD)
**Plan owner:** `specs/tool-placement-completion-plan.md`, "Spec outlines and dependencies", row "Identity projection"
**Recommended profile:** H. The plan's "Recommended implementation order and model guidance" (order 2) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: pass 1 (2026-10-15, reviewed with TGI and TRB) found 1 HIGH,
14 MEDIUM, 5 LOW across the three specs; all applied; none rejected.
Pass 2 (2026-10-15) found 2 HIGH, 12 MEDIUM, 6 LOW across the three specs;
all applied; none rejected. Finding 12 (GPR status) was resolved by the
user's decision of 2026-10-15; see "Relation to GPR."
Pass 3 (2026-10-15) found 3 HIGH, 6 MEDIUM, 5 LOW across the three specs;
all applied; none rejected.
Pass 4 (2026-10-15) found 4 HIGH, 5 MEDIUM, 1 LOW across the three specs;
all applied; none rejected.
Pass 5 (2026-10-15) found 2 HIGH, 10 MEDIUM, 6 LOW across TGI, TGP, TRB, and
TRF; all applied except part of one LOW (recorded in TGI).

Lifecycle owner after TGI pass 7 (2026-10-15):
`spec_tool_response_identity_lifecycle.md` (TRL) owns every TGI-2 citation
in this file. Its "Delivery and retirement" section owns serialized
identity delivery. This citation update is not a new review pass; the
split and pass-7 fix were reviewed in TGI/TRL passes 8-13.
Order-1 implementation is the source baseline for this review.

Pass 6 (2026-10-15, fresh joint reviewer for TGP/TRB/TRF) found 0 HIGH,
2 MEDIUM, and 0 LOW: one MEDIUM here, one in TRB, none in TRF.
Both findings are applied; none rejected. The fixes were reviewed in pass 7.
Pass 7 (2026-10-15, fresh joint reviewer) found 0 HIGH, 2 MEDIUM, and
0 LOW, both MEDIUM in TRB. Both findings are applied; none rejected.
Pass 8 verifies these fixes. TGP and TRF have no pass-7 findings.
Pass 8 (2026-10-15, fresh joint reviewer) found 0 HIGH, 0 MEDIUM, and
0 LOW across all three specs. The loop stops and all three specs move to
APPROVED under the user-adopted gate. Implementation is not started;
runtime acceptance remains unverified. No findings are rejected.
Only lifecycle metadata, review records, and prose wrapping change after
this pass; the reviewed behavior and assertions stay unchanged.
The [order-2 review record](archive/tool-placement-completion-records.md#order-2-review)
owns finding details and verification.

---

## Summary

TGI makes the agent offer a call identity to display callbacks. This spec
makes the CLI accept it and use TGI-1's match decision to choose the
generation slot for a start or a blocked call. The shared selector then
honors that decision without its name fallbacks. A start whose identity
matches no generation opens a fresh panel and cannot take another call's
panel. Starts without an identity keep the GPR behavior.

### Terms

This spec uses the [identity concept's IC-V vocabulary](../docs/tool-call-identity-concept.md#ic-v--vocabulary-and-identity-boundaries).
"Identity start" means a start or blocked notification
that arrives with an `identity` keyword.

### Design decision: the decision crosses ingress, not the identity

The plan outline says "carry the approved identity through ingress,
adoption, cancellation, and archive anchors." This spec carries the CLI's
decision instead: an exact slot, or no slot, plus a flag that disables the
selector's name fallbacks. Reason: the CLI is the only consumer that sees
the identity before projection. Ingress (`_select_generation_mount`,
`hermes_cli/tui/services/stream_ingress.py:510-532`) and the rendering
service (`_pop_pending_gen_for`, `hermes_cli/tui/services/tools.py:1570`)
already select by exact slot through the shared selector.

A slot is unambiguous downstream without TRB, because existing code already
keeps one generation per slot: a new generation at a pending slot sets
`new_response` in the CLI (GPR-2 rule (b), `cli.py:12568-12569`); the service
discards GENERATED views on `new_response` (`services/tools.py:1664`); and
ingress replaces the generation mount at the same slot
(`stream_ingress.py:545-548`). The identity object therefore does not enter
`StreamEvent`, `preview_key`, the transcript, or the archive. ORD anchors
follow the selected generation mount unchanged.

Rejected alternative: add the identity to `StreamEvent` and match again in
ingress and the service. It repeats TGI-1 in three places and changes
`preview_key`, which SLI names as the single preview-identity owner.

### Rule ownership and concept citations

The [identity concept](../docs/tool-call-identity-concept.md), IC-M and IC-P,
owns shared matching and projection boundaries. TGI-1 owns the identity
matcher; GPR-3 owns the selector. This spec retains CLI selection, compatible
names, lock sites, and `exact_only` propagation. IC-D5 owns the shared lock
order; IC-C owns compatibility boundaries. The ownership reconciliation
changes no behavior, review allowance, or acceptance check.

- `docs/concept.md` UX guarantee 8 (Placement stability): related, not
  owning. This spec moves no panel; a wrong adoption shows one call's output
  in another call's panel.
- `docs/concept.md` §"PHASE transition model": no new edge.
- `docs/concept.md` changelog v3.6.1: exact `gen_index` stays first; TGP-2
  removes only the fallbacks for identity starts.

### Relation to GPR (implemented)

For identity starts and blocked notifications, TGP-1 replaces GPR-3's
smallest-compatible-slot rule (`spec_tool_generation_pairing.md`, GPR-3
"Fix" step 1, implemented as `_pop_pending_generation_slot`,
`cli.py:12718-12740`). Events without an identity (legacy producers, direct
calls, user retries) keep GPR-3. After TGI and TGP-1, every streamed CLI
start carries an identity, so GPR-3 step 1 no longer runs on production CLI starts. SLI-2's
slot consumption keeps its meaning, with TGP-1 choosing the slot for identity
events.

GPR's "Change control" and SLI's "Compatibility with approved specs" require
a GPR return to DRAFT when GPR behavior changes. User decision 2026-10-15
(plan row FU-2, option A): after TGP and TRB reach APPROVED, return GPR-2 and
GPR-3 to DRAFT, add a supersession clause that cites the approved TGP-1 and
TRB-2 text, and run a fresh GPR review to zero issues. Other GPR issues keep
their status and evidence. TGP implementation must not start before that GPR
review ends at zero issues.

### Scope

In scope: CLI callback signatures, CLI slot selection and locking, the
selector's exact-only rule, and the forwarding of that rule through ingress
and the service.

Not in scope: response retirement and cleanup at a response change (TRB);
argument-delta routing; user retry (GPR-2, unchanged); the non-archive
display path (spec 6); grouping (removed in concept v3.11).

---

## TGP-1 — The CLI ignores the call identity

### Problem

`_on_tool_gen_start(self, idx, tool_name)` (`cli.py:12548`),
`_on_tool_blocked(self, tool_call_id, function_name, function_args)`
(`cli.py:12742`), and `_on_tool_start(..., *, attempt=None)` (`cli.py:12766`)
do not declare `identity`, so TGI's producers do not send it.
`_pop_pending_generation_slot` (`cli.py:12718-12740`) selects the smallest
pending slot of a compatible name.

Example: two `terminal` calls, `id-a` and `id-b`. The preview for `id-a` never
arrives; the preview for `id-b` opens slot 0. The start of `id-a` takes slot 0,
so `id-a`'s output lands in `id-b`'s panel. The later start of `id-b` finds no
slot and opens a fresh panel.

### Fix

1. Declare keyword-only `identity=None` on `_on_tool_gen_start`,
   `_on_tool_blocked`, and `_on_tool_start`.
2. Add `self._pending_gen_identity: dict[int, ToolCallIdentity] = {}` and
   `self._gen_state_lock = threading.Lock()` next to `_pending_gen_index`
   (`cli.py:3061`). In `_on_tool_gen_start`, after the GPR-2 `new_response`
   clear, store `identity` under `idx` when it is not `None`. Clear
   `_pending_gen_identity` at every site that clears `_pending_gen_index`:
   the `new_response` branch (`cli.py:12571`) and the turn-start reset
   (`cli.py:14625`). When a slot leaves `_pending_gen_index`, remove the same
   slot from `_pending_gen_identity`.
3. Hold `_gen_state_lock` at every site that reads or writes
   `_pending_gen_index`, `_pending_gen_identity`, `_gen_boundary_pending`,
   or TRB's `_gen_response_id` and `_last_closed_response_id`:
   `_on_tool_gen_start`, `_on_tool_start`, `_on_tool_blocked`,
   `_pop_pending_generation_slot` (called with the lock held), TRB's
   `_on_tool_response_closed`, the `text is None` branch of `_stream_delta`
   (`cli.py:4288`), and the turn-start reset (`cli.py:14623-14626`). Release
   it before `tui.call_from_thread`. Reason: generation callbacks run on a
   worker thread and start/blocked callbacks on the agent thread (TGI-2,
   "Threading rules", now owned by TRL).
4. Change `_pop_pending_generation_slot(self, function_name, identity=None)`.
   It returns `(gen_idx, generated_name, exact_only)`.
   - If `identity` is `None`: run the existing GPR-3/SLI-2 algorithm
     unchanged and return `exact_only=False`.
   - Otherwise call `match_generation(self._pending_gen_identity, identity)`
     (TGI-1).
   - `matched`: find the name deque that holds the slot. If its name equals
     `function_name`, or it is a repair source of `function_name` (the
     existing GPR-3 test: not in `valid_tool_names` and
     `_repair_tool_call(name) == function_name`), remove the slot from that
     deque by value and return `(slot, name, True)`. Otherwise do not consume
     the slot, log one warning with both names, and return
     `(None, None, True)`. A call ID match with an unrelated name is a
     producer defect.
   - `none`: consume nothing; return `(None, None, True)`.
   - `unresolved`: among compatible deques (same name or repair source), take
     the smallest slot that is in `fallback_slots`; remove it from its deque
     by value; return `(slot, name, True)`. If none exists, return
     `(None, None, True)`.
5. In `_on_tool_start`, for non-retry starts, pass `identity` to
   `_pop_pending_generation_slot`. Forward `exact_only=True` in the start
   kwargs when the third value is True. A retry start keeps `gen_idx=None`
   and sends no `exact_only`.
6. In `_on_tool_blocked`, pass `identity` the same way. When the decision
   gives no slot, send no cancellation (existing SLI-2 rule for "no matching
   slot").

### Shutdown delivery contract

This section resolves the TGP-owned liveness requirement in TRL, "Delivery
and retirement," and completion-plan FU-8. It covers generation starts and
argument deltas. TRB-2 uses the same path for close cancellations.

`HermesApp.call_from_thread` is `producer_call_from_thread`
(`hermes_cli/tui/app.py:258`, `services/transcript.py:1710-1719`). Its
`STREAM_CALLBACKS` path calls `StreamIngress.deliver` and
`submit_required`; it does not call Textual's blocking `App.call_from_thread`
or `TranscriptService.wait_ui`. The allowlist includes
`open_tool_generation`, `append_generation_args_delta`, `close_reasoning`,
`start_tool_call`, and `cancel_tool_call` (`services/stream_ingress.py:28-37`).
Keep those callback names and the installed ingress path.

While holding the response lock, a generation or delta callback completes
admission or raises `StreamDeliveryError`. It must not wait for UI projection,
DOM removal, or the UI thread to acquire the response lock. After ingress
stops accepting, required delivery raises through `Acceptance.require`;
optional omitted previews retain the existing `preview-omitted` result.
TGI's callback-failure handler runs after releasing the response lock.
TRB-2's UI removal barrier must not change these admission semantics.

The guarded callbacks must use a real `HermesApp` with its ingress installed.
A plain Textual `App`, or a stub that invokes Textual's blocking dispatch,
is not a supported runtime replacement for these callbacks. Unit stubs can
record dispatch synchronously. This spec adds no production timeout and no
second dispatch mechanism.

### Shutdown acceptance

Use an initialized agent, real CLI generation and delta callbacks, and the
real `producer_call_from_thread`/ingress path. Pause UI projection with an
explicit test barrier. Parameterize generation-start and argument-delta
admission, including admission after ingress stops accepting. For deltas,
admit a generation first. Compete delivery with response retirement using
TRL's synchronized fixture. Assert that delivery completes or raises its
required delivery error without projection running, retirement completes,
and a later stale delivery changes neither CLI state nor admitted events.
Use bounded thread joins and event synchronization; no timing sleeps.
Record admitted events separately from projected widgets. Runtime acceptance
remains unverified until this test runs.

### Behavior table

| Pending (slot: name, call ID) | Event | Selected slot | exact_only |
|---|---|---|---|
| 0: terminal `id-b` | start terminal `id-a` | none | True |
| 0: terminal `id-b`, 1: terminal `id-a` | start terminal `id-a` | 1 | True |
| 0: terminal None, 1: terminal `id-a` | start terminal `id-c` | 0 | True |
| 0: Patch_tool `id-a` | start patch `id-a` (repaired) | 0, `generated_name="Patch_tool"` | True |
| 0: terminal `id-a` | start read_file `id-a` | none (slot 0 stays; warning) | True |
| 0: terminal (no identity) | start terminal, no identity | 0 (GPR) | False |
| 0: terminal `id-a` | retry start terminal | none | not sent |

### Acceptance criteria

- Precondition: `HermesCLI` with a stub TUI that records `call_from_thread`
  calls. Input: generations `(0, terminal, id-b)` and `(1, terminal, id-a)`
  with response `resp-1`; then starts for `id-a` and `id-b`. Action: call
  `_on_tool_gen_start` and `_on_tool_start` with `identity` keywords.
  Result: the `id-a` start carries `gen_idx=1`, the `id-b` start carries
  `gen_idx=0`, and both carry `exact_only=True`. Failure: any other value.
  Verification: unit test.
- Precondition: the same stub. Input: generation `(0, terminal, id-b)`, then
  a start for `id-a`. Result: the start carries `gen_idx=None` and
  `exact_only=True`; slot 0 stays pending. Failure: slot 0 consumed.
  Verification: unit test.

### Tests (7)

- `test_regression_tgp_1_reordered_same_name_calls_keep_own_slots` — first
  acceptance fixture. Why: P1, outputs must not swap panels.
- `test_regression_tgp_1_missing_preview_does_not_consume_other_slot` — second
  acceptance fixture. Why: P1, a missing preview cannot steal a panel.
- `test_tgp_1_unresolved_fallback_skips_identified_slots` — table row 3 and a
  deque whose head is identified. Why: an ID-less fallback must not take a
  known call's slot.
- `test_tgp_1_repaired_name_matches_by_call_id` — table row 4. Why: GPR-3
  repair stays one call.
- `test_tgp_1_incompatible_name_match_keeps_slot_and_warns` — table row 5
  with `caplog`. Why: a producer defect must not consume another slot.
- `test_tgp_1_blocked_identity_cancels_only_its_slot` — pending
  `(0, terminal, id-a)`, `(1, terminal, id-b)`; blocked `id-b`; then start
  `id-a`. Assert one cancellation for slot 1 and the start carries slot 0.
  Why: SLI's blocked case no longer depends on executor order.
- `test_tgp_1_start_without_identity_keeps_gpr_selection` — table row 6 and
  the retry row. Why: legacy producers and retries keep approved behavior.

### Delivery liveness test (1)

- `test_tgp_cli_identity_delivery_releases_response_lock_during_shutdown` —
  the shutdown acceptance fixture, parameterized over generation and delta
  delivery and accepting/stopped ingress. Why: shutdown must not leave the
  response lock held while waiting for UI projection.

---

## TGP-2 — The shared selector falls back by name after an identity decision

### Problem

`select_generation_candidate` (`hermes_cli/tui/services/tools.py:334-375`)
falls back to the name FIFO and then to a dictionary walk when `gen_index`
is `None` or names no compatible record. After TGP-1 decides `none`, the CLI
sends `gen_idx=None`. Both downstream selectors, ingress
`_select_generation_mount` (`stream_ingress.py:521`) and the service
`_pop_pending_gen_for` (`tools.py:1579`), would then adopt any GENERATED view
with the same name. The CLI decision would not hold.

### Fix

1. Add keyword `exact_only: bool = False` to `select_generation_candidate`.
   When it is True, apply only the exact-index branch (lines 359-363). If
   that branch does not return, return `(None, None)`. Do not run the name
   FIFO or the dictionary walk. `is_retry` keeps priority.
2. Ingress `_select_generation_mount`: pass
   `exact_only=event.payload[1].get('exact_only', False)`.
3. `ToolRenderingService.start_tool_call` (`tools.py:1795`): add keyword-only
   `exact_only: bool = False`. Pass it to `_pop_pending_gen_for`, which
   passes it to the selector. `_adopt_selected_generation` is unchanged: an
   admission decision already names one view.
4. Do not add the flag anywhere else. The selector stays the single owner of
   the selection rules (GPR-3 step 4).

### Acceptance criteria

- Precondition: Pilot app on the archive display. Input:
  `open_tool_generation(0, "terminal")`, pause, then
  `start_tool_call("c1", "terminal", {}, None, exact_only=True)`, pause.
  Action: the public app forwarders. Result: two ToolPanels; the slot-0 view
  stays GENERATED; `c1` is STARTED in a new panel. Failure: `c1` adopts the
  slot-0 view. Verification: Pilot test.
- Precondition: the same input through `StreamIngress` admission with
  `exact_only=True` in the start kwargs. Result: the admission decision has
  `selected_generation is None`, and the slot-0 generation mount record
  stays. Failure: the record is consumed. Verification: unit test against
  ingress.

### Tests (4)

- `test_tgp_2_selector_exact_only_skips_name_fallbacks` — pure selector with
  a same-name record at another slot. Why: the CLI decision must hold.
- `test_tgp_2_selector_exact_only_keeps_exact_index_adoption` — exact slot
  present. Why: identity matches still adopt.
- `test_regression_tgp_2_service_start_exact_only_opens_fresh_panel` — first
  acceptance fixture. Why: no stolen panel.
- `test_tgp_2_ingress_admission_exact_only_keeps_generation_mount` — second
  acceptance fixture. Why: ORD anchors of the unmatched generation stay.

---

## TGP-3 — End-to-end placement with identity

### Problem

TGP-1 and TGP-2 are unit-level. ORD owns anchors and cold reload. No test
proves that identity decisions keep ORD anchors, handle sparse slots, and
survive a reload.

### Fix

No new production code. Add the integration gates below, through the real
CLI callbacks and the app's ingress.

### Acceptance criteria

- Precondition: Pilot app, archive display, `HermesCLI` callbacks bound to
  the app. Input: response `resp-1` generates `terminal` `id-b` at slot 1 and
  `terminal` `id-a` at slot 3 (sparse slots, as an Anthropic stream gives
  when text blocks hold slots 0 and 2), with prose between them; then starts
  arrive for `id-a`, then `id-b`. Action: the real CLI callbacks with
  identity. Result: each call's output lands in its own generation panel;
  panel order and ORD anchors equal those of the generations. Then settle,
  unload, and reload the turn as ORD-3's reload tests do
  (`spec_tool_mount_order.md`,
  `test_ord_3_archive_reload_preserves_generation_order_boundary`); the two
  archive views keep that order relative to the prose. Failure: swapped
  output, a moved panel, or a changed reload order. Verification: Pilot test; the live check is in "Verification
  procedure."

### Tests (2)

- `test_tgp_3_identity_keeps_ord_anchors_sparse_slots_and_reload_order` — the
  acceptance fixture. Why: P1 sparse indices and reordered calls must not
  break ORD placement or archive order.
- `test_tgp_3_identity_start_after_blocked_call_keeps_survivor_anchor` —
  SLI's blocked scenario with identity; the survivor keeps its own anchor
  after reload. Why: SLI-3's ORD gate must hold on the identity path.

---

## Implementation order

1. Complete the GPR amendment and review ("Relation to GPR").
2. TGP-2 — the selector flag is inert until a caller sends it.
3. TGP-1 — the CLI starts to send identity decisions.
4. TGP-3 — integration gates over both.

TGI must be implemented first. TRB follows TGP; its tests reuse the TGP CLI
stub without copying the identity schema.

---

## Verification procedure

1. Before any change, run a baseline of the targeted test sets that the
   "Testing workflow" section of `AGENTS.md` names for each changed path
   (`services/tools.py`; `services/stream_ingress.py` and `cli.py` have no
   named set there, so add the files below). Add
   `test_tool_generation_pairing.py`, `test_tool_blocked_slot_identity.py`,
   and `test_tool_mount_order.py` under `tests/tui/`.
2. Run the 14 tests in the test file with the single-test syntax for each new
   or changed test.
3. Run the step-1 files again. No new failure against the baseline is
   allowed.
4. Live check (unverified until run): tmux, `TERM=xterm-256color`, 120x40,
   a fake provider on the Anthropic streaming path that streams text blocks
   at content indices 0 and 2 and two `terminal` tool calls with IDs at
   indices 1 and 3 (sparse slots). Record terminal type, size, OS, and the
   capture path. Two P1 cases are not live-checkable and stay unit-level in
   acceptance: reversed final call order (the Chat helper builds final calls
   in slot order, `chat_completion_helpers.py:1564`; Bedrock slots are
   dense, `:1271-1277`) is covered by
   `test_regression_tgp_1_reordered_same_name_calls_keep_own_slots`; a
   missing generation event cannot come from current producers, which always
   fire a generation for a named call (`:1538-1541`, `:1676-1681`,
   `:1273-1277`; ingress `'preview-omitted'` drops argument deltas, not
   generation events), and is covered by the CLI unit test
   `test_regression_tgp_1_missing_preview_does_not_consume_other_slot` as a
   defensive guarantee.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`. TGI's "Change control" dependency map owns
which TGI changes return this spec to `DRAFT`; TRL's dependency table owns
lifecycle invalidation.

---

## Test file layout

```python
# tests/tui/test_tool_generation_identity_projection.py

class TestCliIdentitySelection: ...   # 7 tests (TGP-1)
class TestCliDeliveryLiveness: ...    # 1 parameterized test (TGP-1)
class TestSelectorExactOnly: ...      # 4 tests (TGP-2)
class TestIdentityPlacement: ...      # 2 tests (TGP-3)
# Total: 14 tests
```

CLI tests use a stub TUI that records `call_from_thread`. Selector tests use
`types.SimpleNamespace` records. TGP-2 and TGP-3 placement tests mount the
app because they assert DOM order.

## Implementation evidence

The user authorizes implementation on 2026-10-15. The implementation commit
uses subject `feat(tui): preserve tool identity across response boundaries`.
[Order-2 evidence](order-2-verification/SUMMARY.md) owns the acceptance
mapping, exact commands, baseline comparison, live captures, and limitations.
All new acceptance checks pass. The broader comparison records 1,697 passes,
one pre-existing failure, and one comment-specificity failure fixed by the
passing focused check. Its only production edit is comment-only; the Python
runtime AST stays identical. No further full scoped run follows that comment
fix. The full suite and real-provider behavior remain unverified. FU-1's
provider-ID limits remain open and unaccepted. No new review pass runs.
