# Tool placement completion: gap inventory and spec map

Updated: 2026-10-17
Status: not applicable. Plans have no status field; spec headers own status. This plan owns order and evidence links only.
Status and results: each spec header owns status; the [Order-2](order-2-verification/SUMMARY.md) and [Order-3](order-3-verification/SUMMARY.md) evidence summaries own results. The shared identity concept ([tool-call-identity-concept.md](../docs/tool-call-identity-concept.md)) owns its own version and review log. The handover's "Drafting state" owns the next action. Another review pass requires a user request.
Entry point: [Current handover](../.handoff/HANDOVER.md).

## Closed records

The Order-3 drafting, review and implementation records, the Order-2 execution and review records (including FU-2 review evidence) and the final-acceptance log moved to [tool-placement-completion-records.md](archive/tool-placement-completion-records.md). Status lives in spec headers and results live in the evidence `SUMMARY.md` files.

## Scope and evidence

This plan owns the remaining-work inventory, proposed spec boundaries,
recommended implementation order, and model guidance. Existing specs own
their behavior and acceptance criteria. This plan does not approve a spec or
authorize implementation. Draft detailed specs in dependency order after a
new request. Start a review loop only when the user requests one.

The inventory covers gaps recorded by the active handover and its cited
owners. Source searches confirm retained cleanup symbols. This planning task
does not reproduce defects, rerun tests, or audit the whole TUI. Historical
failure counts are evidence snapshots, not current failure counts. Do not
sum overlapping test sets.

Placement completion covers generation identity, response boundaries, archive
display, fixed tool placement, and relevant test contracts. The adjacent
workstreams below remain visible for broader TUI completion. Their separation
does not dismiss a gap or accept a limitation. Keep each gap open until a fix
passes its acceptance checks or the user explicitly accepts its disposition.

Gateway and Ink remain excluded. Animation-worker work remains deferred by
the user. Performance work must not enable adapters or reopen the animation-worker criteria C1a, C1b, and C2 (`specs/2026-10-11-textual-animation-workers-spec-C1b.md`, `specs/2026-10-11-textual-animation-workers-spec-C2.md`, and C1a, `specs/2026-10-10-textual-animation-workers-spec-C.md`; not the clear-timeout plan's plan-local criteria).

## Contract owners

Use the named contract before drafting or implementing a dependent spec.

| Surface | Owner |
| --- | --- |
| Tool PHASE, KIND, DENSITY; fixed placement; minimum width; block rhythm | `docs/concept.md` (its header owns the version), UX guarantee 8, “Minimum viable width”, and “Multi-block rhythm” |
| Shared call identity vocabulary, responsibilities, lifecycle, and delivery invariants | `docs/tool-call-identity-concept.md`, IC-V through IC-C; its reconciliation record maps concrete spec owners |
| Generation adoption and residual response boundaries | `spec_tool_generation_pairing.md`, GPR-2, GPR-3, and “Not in scope” |
| Blocked-slot identity and provider-order limits | `spec_tool_blocked_slot_identity.md`, “Pairing guarantee and limits” |
| Archive-only deletion boundary | `spec_output_history_single_mode.md`, “Follow-up” |
| Archive mount order, admission anchors, preview coverage | `spec_tool_mount_order.md`, ORD-2/3/5/6; `docs/reference_output_panel_mount_order.md` |
| Exactly-once streaming and parser preservation | `docs/streaming-concept.md`, I-1 through I-4 and archive-path notes |
| Composer modes, assistance, and lock restoration | `docs/composer-concept.md`, contracts and drift sections |
| Width-floor fix, its harness, and browser evidence | `spec_tool_panel_width_floor_resolver.md` (WFR, resolver), `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1, panel presentation), `spec_web_output_test_harness.md` (WH), `spec_web_native_link_receipt.md` (WG-2); split 2026-10-15 |
| Semantic web output and output-copy controls | `2026-10-13-web-renderers-output-copy-spec.md`, WR-O1 and WR-C1; native clipboard receipt in `spec_web_native_clipboard_receipt.md` (WCR) |

New concept clauses require separate explicit approval. This plan changes no
concept contract. Re-grep source locations before drafting; older spec line
numbers predate PDD, SLI, and ORD.

## Identity ownership reconciliation

The 2026-10-15 continuation reconciles the approved concept with the five
identity specs. This execution list covers documentation ownership only.
The [concept reconciliation record](../docs/tool-call-identity-concept.md#review-and-ownership-reconciliation)
owns the clause mapping and unresolved verification. Spec approval,
implementation, and runtime acceptance keep their existing gates.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| IR-1 | Concept reconciliation: shared definitions and compatibility | None | Compare IC-V through IC-C with TGI, TRL, TGP, TRB, and TRF; identify shared and concrete owners. | complete | Read the six documents; preserve every concrete algorithm, issue ID, and acceptance check. | Comparison complete at `499a756f047`; record the mapping in IR-2. |
| IR-2 | Concept reconciliation: shared definitions, FU-1, FU-2, and integration gates | IR-1 | Replace shared definitions with concept citations; retain concrete contracts and record unresolved runtime checks. | complete | Check clause coverage and unchanged test requirements; preserve all spec statuses as the headers recorded them at that revision and review allowances. | Concept reconciliation record and five spec diffs; IR-3 verifies document consistency. |
| IR-3 | Concept reconciliation: document evidence | IR-2 | Check links, ownership references, headers, review counts, whitespace, and handover state. | complete | Python standard-library checks and `git diff --check` pass; no runtime acceptance claim. | Verification evidence below; next spec review requires a user request. |

### Reconciliation verification evidence

The tested revision is `499a756f047` plus this 11-file Markdown diff on
`docs/identity-ownership-reconciliation`. Environment: Linux, Bash, and
Python 3. The checks verify document consistency, not runtime behavior.

| Criterion or task | Result | Command or procedure | Evidence and observed result |
| --- | --- | --- | --- |
| IR-1/2: clause and concrete ownership | passed | Compare IC-V through IC-C with the five specs; map each shared clause to retained concrete owners. | The concept reconciliation table covers all eight clause groups. FU-1 and FU-2 remain open gates; retirement and failure checks retain named owners. |
| IR-2: preserve spec requirements | passed | Run `python3` with standard-library `subprocess` and `re`; compare `git show 499a756f047:<path>` with each worktree spec. Compare metadata, acceptance sections, named test bullets, review logs, and fenced code blocks. | (snapshot at `499a756f047`; superseded by the spec headers) All compared content was unchanged, including 55 named planned tests. Concept status stays APPROVED v0.1. |
| IR-3: navigation and owner consistency | passed | Parse added or edited Markdown links with Python; check local targets and heading anchors. Search tracked entry points for old pending-transfer and TGI-vocabulary claims. Run `git diff --check`. | All 17 added or edited local links and anchors resolve. No obsolete current-owner claims remain in the searched entry points. Whitespace passes. |

Baseline, full-suite, single-test, build, and terminal checks are skipped:
only Markdown changes. Runtime acceptance remains unverified. Formatting is
skipped because the repository defines no format script. Skill and memory
writes are skipped: this task adds no reusable implementation finding or
fact absent from documents and git history. Existing memory pointers still
name the handover and plan. Archival is skipped because placement remains
open. Rollout, recovery, and operational checks do not apply to this
documentation change. No push runs.

## Placement gap inventory

Each row identifies work beyond the implemented OHM/GRP/PDD/SLI/ORD (and GPR; GPR acceptance is partial per its header)
foundation. Proposed filenames below are outlines, not existing specs.

| ID | Recorded gap and evidence | Spec owner or proposed outline | Completion evidence |
| --- | --- | --- | --- |
| P1 | Missing generation events or changed final call order defeat name/slot inference. SLI, “Pairing guarantee and limits.” | Identity contract, then identity projection | Same-name calls, omitted preview events, sparse indices, reordered final calls, and blocked calls retain correct call identity and anchors. A missing preview cannot steal another call's panel. |
| P2 | A rejected response with no start or end signal can leave pending generations for a later response with new indices. GPR-2, “Residual gaps.” | Response boundaries, using the identity contract | A rejected batch followed by a same-name call in a later response cannot adopt an earlier generation. Cover no-start, missing-end-signal, TTS-only callback configuration, and retry-inside-response cases. |
| P3 | Historical gap (OHM, “Follow-up”): tests retained a non-archive implementation. The ATM and AOD headers own current state. | Spec 6: archive-only removal | complete: ATM and AOD are implemented with scoped acceptance passed. AOD source: `65e237df36c`; invariant: `9f7d6a0fc80`. All 82 file results have no new failure or missing reference identity; 99 reference failures, four errors, and 17 skips remain. PTC startup/resume and ORD terminal order pass at matching committed hashes. See `aod-verification/profile-20261019/SUMMARY.md` for incremental repair scope. Preserve startup output, `ArchiveParser(ResponseFlowEngine)`, and ORD ordering/resource contracts. |
| P4 | `_adj_anchors` retains panels; static `execute_code`/`read_file` preview branches are recorded as unreachable; `mount_tool_block` ignores `parent_id`. GPR, “Not in scope.” | Tool display cleanup, after caller checks | Prove each path unused before deletion. Remove retained references and obsolete arguments with their callers. Keep active mount paths and real subagent children. Do not send `rerender_fn` through ingress. |
| P5 | GRP, GPR, PDD, and SLI report pre-existing failures in overlapping targeted sets. HANDOVER workstream evidence and owner specs. | Test contract reconciliation, split into bounded batches after classification | Record current failure identities once. Classify each failure as obsolete contract, fixture defect, product defect, or environment gap. Fix relevant defects without deleting valid coverage or raising lint limits. Relevant final tool gates pass without skips or xfail; other baseline and environment gaps retain explicit dispositions. |

P2's approved response-boundary criteria pass in order-2 evidence. P1's
identified-call projection criteria also pass; FU-1's missing/late/empty
provider-ID limits remain open. The plan does not classify those streams
as unsupported or accept their limits.

## Adjacent active workstreams

These rows are separate from placement completion. They must not disappear
from the handover when placement work finishes.

| ID | Recorded gap and evidence | Spec owner or proposed outline | Completion evidence |
| --- | --- | --- | --- |
| A1 | (Original gap, historical; SFP header owns state.) Partial flush retains only a line remainder for setext headings and can emit a loose table header as prose. `project_stream_reasoning_open_items.md`; `cli.py::_emit_stream_text`. | [Partial-flush integrity](spec_stream_partial_flush_integrity.md) (SFP, status: see header) | SFP owns the supported Textual producer change and acceptance. Classic fallback compatibility remains covered; its heading/table behavior is not expanded. [Order-3 evidence](order-3-verification/SUMMARY.md) passes all six scoped criteria; full-suite and real-provider checks remain unverified. |
| A2 | Re-paging about 40 views took 1–3.5 seconds in the recorded run. Memory above; `AnimationClock.apply_projection`. | Archive page-mount performance | Reproduce and measure on the archive path. Set a measurable latency budget during spec review. Preserve reader position, input responsiveness, resource bounds, and fixed tool placement. No budget is invented by this plan. |
| A3 | Shared panel width floors are not enforced. WG-1 and the web Markdown acceptance report. | WFR resolver spec, then WG-1 panel spec with its harness spec WH; WG-2 split to `spec_web_native_link_receipt.md` (each header owns status) | Review WFR, WG-1, WH, and WG-2 to approval before implementation. Prove one-row floor forms, resize recovery, focus, collapse intent, completion, child panels, and non-web panels. WG-2 separately owns native browser receipt. |
| A4 | Semantic web presentation and compact output-copy controls are not implemented. | Output-copy spec (header owns status; WR-C1 acceptance gated on native clipboard receipt; WR-O1 and WR-C1 behavior changed in review passes 11-12); receipt method in `spec_web_native_clipboard_receipt.md` (WCR; header owns status) | Follow WR-O1/WR-C1 for live and replay results. Preserve archive-source payloads and copy behavior. Do not redraft the output-copy spec without a behavior change. |
| A5 | Undo dismissal may restore a disabled composer. Composer drift section 20; code-derived, not reproduced. | Composer lock restoration | Reproduce the issue or record evidence that excludes it. Verify undo dismissal and browse-mode unlock restore prior input state and draft text. |
| A6 | Dequeue activation/reset is untraced; `/steer` injection is unverified. Queue/send-now spec and handover. | Composer queued-turn lifecycle | Trace the real processing loop. Prove activation/reset for dequeued messages and exactly-once steer injection at the intended boundary. Keep accepted queue order and send-now decisions. |
| A7 | Status/help promise Ctrl+C interruption, omit send-now keys, and website docs retain old behavior. `/background` acknowledgment is misleading; `/busy` affects the classic CLI only. Composer drift section 19 and queue/send-now follow-ups. | Composer controls and documentation | Match actual dispatch, key bindings, queue behavior, and surface-specific settings. Cover programmatic submit callers. Document accepted differences without changing queue policy. |
| A8 | Archive code-copy controls also have a recorded three-row presentation. The approved output-copy spec excludes historical code-copy semantics. | Archive code-copy presentation: investigate scope before drafting | Check the current control. Keep the row open until evidence shows the issue absent, the presentation fix passes, or the user accepts a disposition. Do not silently expand WR-C1. |
| A9 | Composer drift sections 1/1b, 5, 7, 8, and 16 retain observations or proposals. Some are fragility or accessibility questions, not reproduced defects. | Composer drift triage; split behavior specs only for confirmed gaps | Classify every listed item against the current contract. Record fix ownership or an explicit disposition. Preserve section 16's intentionally open accessibility question. No new visual or accessibility behavior is implied. |
| A10 | (Original gap, historical; FRI header owns state.) `read_file` summaries report envelope bytes; `search_files` files/count/empty results and truncated content results show a false zero or raw JSON. Deferred by the normalization spec, "Deferred scope and policy blockers"; probe at `6f501612e0c`. | [File-tool result interpretation](spec_file_tool_result_interpretation.md) (FRI; header owns status and review results) | Implementation authorized 2026-10-15. All 96 FRI automated cases pass; FRI-4-AC4 first failed on the raw read body; it passes after RFB-1 in the 2026-10-17 re-run. See [FRI evidence](fri-verification/SUMMARY.md#re-run-after-rfb-1). Code is integrated with matching source hashes. The post-change full suite times out at 98%; the full comparison is unverified. Producer output and the archive copy source stay unchanged. |

Historical stylesheet/layout/output-panel failures in the stream memory join
P5's classification, not a second overlapping test-cleanup count. The same
memory's user-entry styling still needs user confirmation before more styling.
Keep that confirmation with the final appearance checks.

COMPACT-footer concept/resolver drift is already recorded in the output-copy
spec. Classify the mismatch under A4 before changing behavior. Keep the
existing concept unchanged until the required approval exists.

## Spec outlines and dependencies

These outlines bound future drafting. Each detailed spec must add current
file/line evidence, exact behavior, named tests with expected assertions,
acceptance checks, and its own implementation order.

| Outline | Proposed file or existing owner | Boundary and dependency |
| --- | --- | --- |
| Identity contract | `spec_tool_generation_identity_contract.md` (status: see header) | Define schema, matcher, producer payloads, the argument-delta delivery guard (TGI-3 step 5), blocked notifications, absent previews, and transport compatibility under the identity concept's shared rules. Keep new fields inert until consumers support them. |
| Response identity lifecycle | `spec_tool_response_identity_lifecycle.md` (TRL, status: see header; historical issue TGI-2) | Own response state, begin/close/end/bar, threading, and serialized generation and guarded argument-delta delivery. Split after TGI pass 7; inherits its pass allowance. Shares order 1 with TGI: implement TGI-1, then TRL, then TGI-3/4. |
| Identity projection | `spec_tool_generation_identity_projection.md` (status: see spec header) | Carry the approved identity through ingress, adoption, cancellation, and archive anchors. Depends on the contract; preserves ORD placement and SLI blocked-slot behavior. |
| Response boundaries | `spec_tool_response_boundaries.md`; close-failure handling split to `spec_tool_response_close_failures.md` (TRF) 2026-10-15; each spec header owns its status | Define rejection, empty response, retries, and response retirement using the shared identity contract. Depends on the contract; coordinate projection tests without copying the identity schema. |
| Archive-only removal, spec 6 | [`spec_archive_only_display.md`](spec_archive_only_display.md) (AOD), with children [`spec_archive_pre_turn_capture.md`](spec_archive_pre_turn_capture.md) (PTC) and [`spec_archive_only_test_migration.md`](spec_archive_only_test_migration.md) (ATM). Each spec header and task table owns status and evidence. `aod-verification/test-migration.md` owns ATM findings. The AOD review log owns review results. Decision D1 is closed. | Own P3 only. Drafting found that archive display drops output written before the first user turn; PTC archives it as `status` entries (user decision 2026-10-15). Depends on verified identity/boundary behavior and the existing archive ordering gates. Preserve startup output and the parser base class. |
| Tool display cleanup | `spec_tool_display_cleanup.md` (unwritten) | Own P4 only. Draft after spec 6's deletion inventory to avoid duplicate removals. Resolve overlap in favor of spec 6 for non-archive-only code. |
| Partial-flush integrity | [spec_stream_partial_flush_integrity.md](spec_stream_partial_flush_integrity.md) (SFP, status: see header) | Own A1 on the supported Textual CLI producer. Raw delivery uses the existing parser; ordered IO flushes preserve boundaries. The SFP header and the Order-3 evidence summary own review and acceptance results and skipped checks. |
| File-tool result interpretation | [`spec_file_tool_result_interpretation.md`](spec_file_tool_result_interpretation.md) (FRI, status: see header) | Own A10 only. Adds one interpretation owner for the `read_file` and `search_files` wire formats; summary, classifier, and `SearchRenderer` use it. Depends on implemented N1/N2 only. Supersedes the intent of the October 6 envelope draft's R-TE2 to R-TE4. |
| Archive page-mount performance | `spec_archive_page_mount_performance.md` (unwritten) | Own A2 on the surviving archive path. Measure after archive-only removal; keep optional worker work deferred. |
| Panel floors | WFR resolver spec, WG-1 panel spec, WH harness spec, WG-2 receipt spec | Own A3. Split 2026-10-15 by user approval (more than two independent subsystems). Order: WFR, WH, WG-1; WG-2 is an independent evidence gate. |
| Web output and copy | Output-copy spec; WCR receipt spec | Own A4. The output-copy spec gates WR-C1 acceptance on WCR. Reviews are stopped; a WR-O1 replay-loading split is recommended (handover "Drafting state"). Approval and an explicit implementation request come first. WCR runs after WR-C1 is implemented. |
| Composer lock restoration | `spec_composer_lock_restore.md` (unwritten) | Own A5. Preserve the composer lock/stash contract; no new mode. |
| Composer queued-turn lifecycle | `spec_composer_queue_lifecycle.md` (unwritten) | Own A6. Establish runtime evidence before the controls/docs spec claims behavior. |
| Composer controls and docs | `spec_composer_control_guidance.md` (unwritten) | Own A7, including relevant stale test strings/names. Depends on verified lock and queue behavior. |
| Archive code-copy presentation | `spec_archive_code_copy_controls.md` (conditional, unwritten) | Own A8 only if investigation confirms an unresolved requirement. Preserve code-copy semantics. |
| Composer drift disposition | This inventory, A9; later bounded specs if required | Triage first. Do not turn every observation into a feature request. |
| Test contract reconciliation | This inventory, P5; later per-owner specs if required | Split large batches before drafting. Do not write one spec spanning every old failure. |

Split a proposed spec before its body if it spans more than two independent
subsystems, needs more than about 35 tests, or has a phase that needs separate
rollback. The identity contract owns the schema; dependent specs cite it.

### Follow-up specs from drafting (2026-10-15)

Drafting the identity set and reviewing the WG spec left the items below.
Each row names its trigger. A conditional row is not drafted until its
trigger holds. Profiles refer to the model guidance below.

| ID | Item and evidence | Proposed spec or disposition | Trigger and dependency | Profile |
| --- | --- | --- | --- | --- |
| FU-1 | P1 stays open for streams without a provider call ID, with the ID after the name, or with an empty final ID. Identity contract, "Known limits" 1–3. | `spec_tool_generation_slot_binding.md` (conditional, unwritten). Candidate approaches: carry the generation slot through chat normalization in tool-call `provider_data` (`agent/transports/chat_completions.py:568-584`; verify that no serializer copies `provider_data` wholesale), and a deferred identity update when the ID arrives after the name. | Drafted only if the user declines to accept the limits. Depends on implemented identity contract and projection. Does not block spec 6. | H |
| FU-2 | The approved identity specs replace GPR-2/3 rules for identity events and extend generation removal acknowledgement. | Closed (see the GPR header and the archived FU-2 records): legacy contracts and historical evidence retained. See [FU-2: GPR identity supersession](archive/tool-placement-completion-records.md#fu-2-gpr-identity-supersession) for document evidence. | See the GPR header and the order-2 evidence summary. | H |
| FU-3 | WG-1 needs a test harness with an `OutputPanel` and the production stylesheet. | Done: `spec_web_output_test_harness.md` (WH, status: see header), made unconditional by the 2026-10-15 split. Its stop rule still applies if `OutputPanel` cannot mount outside `HermesApp`. | Review loop on WH; implement before WG-1. | M |
| FU-4 | Clipboard receipt scope. Resolved 2026-10-15: the user keeps clipboard receipt in scope. | Done: output-copy spec WR-C1 criterion 4 is a gate on `spec_web_native_clipboard_receipt.md` (WCR), split out after output-copy pass 9 by the recorded split rule. Copy behavior is unchanged. | Review loops on the output-copy spec and WCR. | M |
| FU-5 | Silent catch: `except Exception: pass` around `stream_delta_callback(None)` at `agent/conversation_loop.py` (the `except Exception: pass` after the `stream_delta_callback(None)` call), in a file the response-boundary spec changes. | Reported only. Fix under a bounded exception-discipline change if the user asks; the response-boundary spec does not touch it. | User request. | M |
| FU-6 | `ChildPanel`s get no view state in production (`ChildPanel` creation in `hermes_cli/tui/services/tools.py`), so WG-1 cannot give them their own width floor; they hide only with a floored delegate parent. | Rhythm drift: resolved 2026-10-15; `docs/concept.md` v3.12 now matches `hermes.tcss` LP-RHYTHM-1 (user-approved). Child-panel floors: no spec yet; needs a design for child-panel resolve inputs. | Child-panel floors: user request. | H |
| FU-7 | A width floor can clamp `OutputPanel.scroll_y` to 0, and the resize path keeps only a scroll fraction (the `OutputPanel` resize path in `hermes_cli/tui/widgets/output_panel.py`), so a user-scrolled position is not kept across a floor. Found by WG-1 review pass 6. | No spec yet. WG-1 criterion 3 asserts only that floor mode adds no scroll write. A follow-up needs a scroll-anchor design (capture before floor entry, apply on restore). | User request. | H |
| FU-8 | TRL's liveness precondition: a thread that holds the response lock must not wait forever on another thread. TGI/TRL pass 8 raises a shutdown concern from Textual's unbounded base wait. Joint review verifies HermesApp instead uses the nonblocking producer/ingress wrapper for generation, delta, and cancellation callbacks. | No new spec. TGP "Shutdown delivery contract" specifies the existing nonblocking ingress path and its named liveness test; TRB-2 keeps removal waits on the event loop. Joint pass 8 verified the contract with zero findings (historical: runtime evidence was unverified then). Owner text: TRL, "Delivery and retirement" and "Open decisions". | Approval gate resolved at joint pass 8; the named runtime check passes in order-2 evidence. | H |
| FU-9 | Argument deltas: `_fire_tool_gen_args_delta` had no delivery guard and keyed by slot only at drafting time, so a retired stream worker can deliver buffered deltas to a later response's pending generation in the same slot. Identity contract, TGI-3 "Problem". Found by TGI/TRL review pass 8. | Decided 2026-10-15 by the user (option B): concept v0.2 IC-D3 covers argument deltas; delta routing stays slot-keyed. Folded into TGI-3 step 5 by user request 2026-10-15 (no separate spec): the guard uses the producer's captured response ID under TRL's response lock; regression `test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered`. | Resolved into TGI and implemented (see the TGI header for current state; historical action was "implement with TGI-T2 in order 1"). TGP review (FU-8) also covers the CLI delta callback's `call_from_thread` wait. | H |

Not follow-ups: the WG threshold-comment drift (`hermes_cli/tui/tool_panel/layout_resolver.py`, the threshold comment)
is corrected inside WG; Gateway and Ink identity consumers stay excluded.

## Recommended implementation order and model guidance

The orders below are recommendations, not tracked tasks. Each spec's task table owns task IDs, state, dependencies, and blockers. Orders without a spec have no task state until a spec exists.

Use these profiles for the table. The assignments are engineering judgment,
not a measured comparison of models on this repository. The OpenAI model names and the documentation claim below cannot be verified from the repository; they are author notes dated 2026-10-15.

| Profile | OpenAI model and reasoning | Anthropic equivalent and effort | Use |
| --- | --- | --- | --- |
| **H** | `gpt-6.1-sol`, high | `claude-opus-5-5` (Opus 5.5), effort `high` | Spec design, shared state, event ordering, parser integrity, and performance work |
| **M** | `gpt-6.1-sol`, medium | `claude-opus-5-5` (Opus 5.5), effort `medium` | Bounded caller migration, presentation work, documentation, and established acceptance procedures |
| **E** | `gpt-6-astra`, high | `claude-opus-5-5` (Opus 5.5), effort `max` | Escalation for unresolved cross-owner correctness or conflicting evidence |

Keep model and effort choices explicit; do not infer equivalence with older
provider labels. The Anthropic column is engineering judgment, not a measured
comparison. It keeps the OpenAI column's structure: M is the H model at a
lower effort. Anthropic has no separate escalation model in the same role as
`gpt-6-astra`, so E is the H model at the highest effort level. Model IDs and
effort levels (`low`, `medium`, `high`, `xhigh`, `max`) come from the Claude
Code session environment, checked 2026-10-15. `claude-sonnet-5-5` and
`claude-haiku-5-5` are not assigned. `claude-fable-5-1` is not assigned,
because the session sources do not state its capability tier relative to
Opus 5.5.

A split or re-review of the identity specs uses profile H. Partial-flush
integrity is order 3 (profile H).
Archive-only removal (order 4, H) is specified as AOD, PTC, and ATM (see their headers for status). This guidance does not
approve specs or authorize implementation or subagents.

Official OpenAI documentation recommends GPT-6.1 Sol for complex coding when
available and Astra for the most demanding work. High reasoning suits
difficult work with multiple steps, sources, or tradeoffs. Source checked
2026-10-15: [Codex models and reasoning effort](https://learn.chatgpt.com/docs/models).
Model access depends on the account and client. These recommendations do not
change the active model, account settings, or permissions.

| Order | Work | Prerequisite and reason | Profile |
| --- | --- | --- | --- |
| 0 | Classify P5 and investigate A5/A6/A8/A9 (identity contract drafted 2026-10-15) | Confirm recorded gaps and boundaries before detailed dependent specs. This is evidence/drafting work. | H |
| 1 | Identity producer contract (TGI) and response identity lifecycle (TRL) | (Done; spec headers own state.) Approve both specs. Implement TGI-1, then TRL, then TGI-3/4. The split follows the TGI pass-7 HIGH and keeps the original review allowance. | H; E if identity or recovery semantics remain disputed |
| 2 | Identity projection (TGP), then response boundaries (TRB) with close-failure handling (TRF) in the same change | Finish the P1/P2 vertical path; run adoption, block, retry, rejection, and cold-reload checks together. (Done; order-2 evidence owns the result.) | H |
| 3 | Partial-flush integrity | Preserve source content before final archive and real-model acceptance. Independent of identity once its own spec is approved. | H |
| 3a | File-tool result interpretation (FRI) | Implementation authorized 2026-10-15. D1-D4 are resolved; pass 8 approves the spec. The FRI header and [evidence](fri-verification/SUMMARY.md) own the results. Independent of identity and archive-only removal; it touches the summary parser, classifier, and search renderer, not transcript or panel owners. | M; H if review changes the KIND or swap contract |
| 4 | Archive-only removal, spec 6 | Pairing/boundaries and ORD archive gates pass. Order: PTC, then ATM (test migration, its own change), then AOD (production deletion). | H |
| 5 | Tool display cleanup | Check the post-deletion caller graph. P4 removals must not duplicate spec 6. | M; H if lifecycle ownership changes |
| 6 | Archive page-mount performance | Measure the single surviving display path; preserve placement and resource bounds. | H; E for an unresolved scheduling tradeoff |
| 7 | Shared panel width floors: WFR, then WH, then WG-1; WG-2 is an independent evidence gate | Approve the four specs first. Stabilize shared geometry before final renderer captures. | H; M for WH (row FU-3) |
| 8 | Web output-copy spec (status in row A4), then the WCR clipboard-receipt check; code-copy presentation if confirmed | Use the behavior the output-copy spec defines; review passes 11-12 changed it after its pass-6 approval, and it needs approval again before implementation. WR-O1 now changes shared replay ownership (`replace_web_body` in the transcript controller, ledger reservations, `projected_widget_count`). Keep A8 separate and preserve copy sources. | H for the output-copy spec; M for WCR and for code-copy presentation |
| 9 | Composer lock restoration, then queued-turn lifecycle | Confirm the runtime facts before revising user guidance. These can be scheduled earlier because placement has no dependency on them. | H |
| 10 | Composer controls/docs and confirmed drift fixes | Use the runtime evidence from order 9. Keep behavior changes separately approved. | M for guidance; H for confirmed behavior changes |
| 11 | Finish bounded P5 test reconciliation | Migrate obsolete contracts after their owner changes; fix relevant product failures before final acceptance. | M for fixtures; H for product failures |
| 12 | Run final acceptance and record dispositions | Run the evidence-only checklist in [Final acceptance and completion](archive/tool-placement-completion-records.md#final-acceptance-and-completion) on the final revisions. Model confidence cannot replace a terminal or native application check. | M; H for diagnosing a failed gate |

Orders 3, 3a, and 7–10 have no hard dependency on identity. The serial order reduces
overlapping changes to transcript and panel owners; it does not request
subagents or concurrent editing. Keep spec 6 after the pairing foundation,
not as a claim that spec 6 closes the whole handover.

Stop implementation if a required behavior is unspecified, the same failure
remains unexplained after two focused checks, or ownership cannot be stated
in a short checkpoint. Resolve the evidence or spec first. Recommend E when
H cannot resolve a cross-owner issue; ask the user before a model switch
that the session cannot make. A larger model does not replace spec approval.

## Review closure — 2026-10-17

Pass 11 reports zero findings for this plan, including all 24 local links and
anchors. The [continuation record](2026-10-17-spec-review-continuation-plan.md)
owns review evidence; existing backlog and acceptance states remain open.
