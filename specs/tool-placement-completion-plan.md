# Tool placement completion: gap inventory and spec map

Updated: 2026-10-15
Planning state: inventory and outlines recorded.
New detailed specs are unwritten.
Entry point: [HANDOVER.md](HANDOVER.md).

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
the user. Performance work must not enable adapters or reopen C1a/C1b/C2.

## Contract owners

Use the named contract before drafting or implementing a dependent spec.

| Surface | Owner |
| --- | --- |
| Tool PHASE, KIND, DENSITY; fixed placement; minimum width | `hermes-agent/docs/concept.md`, UX guarantee 8 and “Minimum viable width” |
| Generation adoption and residual response boundaries | `spec_tool_generation_pairing.md`, GPR-2, GPR-3, and “Not in scope” |
| Blocked-slot identity and provider-order limits | `spec_tool_blocked_slot_identity.md`, “Pairing guarantee and limits” |
| Archive-only deletion boundary | `spec_output_history_single_mode.md`, “Follow-up” |
| Archive mount order, admission anchors, preview coverage | `spec_tool_mount_order.md`, ORD-2/3/5/6; `hermes-agent/docs/reference_output_panel_mount_order.md` |
| Exactly-once streaming and parser preservation | `hermes-agent/docs/streaming-concept.md`, I-1 through I-4 and archive-path notes |
| Composer modes, assistance, and lock restoration | `hermes-agent/docs/composer-concept.md`, contracts and drift sections |
| Width-floor fix and browser evidence | `2026-10-13-web-markdown-acceptance-gap-spec.md`, WG-1 and WG-2 |
| Semantic web output and output-copy controls | `2026-10-13-web-renderers-output-copy-spec.md`, WR-O1 and WR-C1 |

New concept clauses require separate explicit approval. This plan changes no
concept contract. Re-grep source locations before drafting; older spec line
numbers predate PDD, SLI, and ORD.

## Placement gap inventory

Each row identifies work beyond the implemented OHM/GRP/GPR/PDD/SLI/ORD
foundation. Proposed filenames below are outlines, not existing specs.

| ID | Recorded gap and evidence | Spec owner or proposed outline | Completion evidence |
| --- | --- | --- | --- |
| P1 | Missing generation events or changed final call order defeat name/slot inference. SLI, “Pairing guarantee and limits.” | Identity contract, then identity projection | Same-name calls, omitted preview events, sparse indices, reordered final calls, and blocked calls retain correct call identity and anchors. A missing preview cannot steal another call's panel. |
| P2 | A rejected response with no start or end signal can leave pending generations for a later response with new indices. GPR-2, “Residual gaps.” | Response boundaries, using the identity contract | A rejected batch followed by a same-name call in a later response cannot adopt an earlier generation. Cover no-start, missing-end-signal, TTS-only callback configuration, and retry-inside-response cases. |
| P3 | Production selects archive display, but tests retain a non-archive implementation. OHM, “Follow-up.” | Spec 6: archive-only removal | Delete the obsolete branch and `_non_archive.py`; migrate its callers. Preserve startup output before capture and `ArchiveParser(ResponseFlowEngine)`. Preserve the ORD ordering and resource checks. |
| P4 | `_adj_anchors` retains panels; static `execute_code`/`read_file` preview branches are recorded as unreachable; `mount_tool_block` ignores `parent_id`. GPR, “Not in scope.” | Tool display cleanup, after caller checks | Prove each path unused before deletion. Remove retained references and obsolete arguments with their callers. Keep active mount paths and real subagent children. Do not send `rerender_fn` through ingress. |
| P5 | GRP, GPR, PDD, and SLI report pre-existing failures in overlapping targeted sets. HANDOVER workstream evidence and owner specs. | Test contract reconciliation, split into bounded batches after classification | Record current failure identities once. Classify each failure as obsolete contract, fixture defect, product defect, or environment gap. Fix relevant defects without deleting valid coverage or raising lint limits. Relevant final tool gates pass without skips or xfail; other baseline and environment gaps retain explicit dispositions. |

P1 and P2 are unresolved correctness limits. This plan does not classify the
affected provider streams as unsupported. The detailed specs must define
the supported event contract and failure behavior before implementation.

## Adjacent active workstreams

These rows are separate from placement completion. They must not disappear
from the handover when placement work finishes.

| ID | Recorded gap and evidence | Spec owner or proposed outline | Completion evidence |
| --- | --- | --- | --- |
| A1 | Partial flush retains only a line remainder for setext headings and can emit a loose table header as prose. `project_stream_reasoning_open_items.md`; `cli.py::_emit_stream_text`. | Partial-flush integrity | Chunked long headings and table headers preserve complete content and structure through partial flush and completion, without duplicate paragraphs. |
| A2 | Re-paging about 40 views took 1–3.5 seconds in the recorded run. Memory above; `AnimationClock.apply_projection`. | Archive page-mount performance | Reproduce and measure on the archive path. Set a measurable latency budget during spec review. Preserve reader position, input responsiveness, resource bounds, and fixed tool placement. No budget is invented by this plan. |
| A3 | Shared panel width floors are not enforced. WG-1 and the web Markdown acceptance report. | Existing WG spec: DRAFT, implementation not started | Review WG-1 before implementation. Prove one-row floor forms, resize recovery, focus, collapse intent, completion, child panels, and non-web panels. WG-2 separately owns native browser receipt. |
| A4 | Semantic web presentation and compact output-copy controls are not implemented. | Existing output-copy spec: APPROVED | Follow WR-O1/WR-C1 for live and replay results. Preserve archive-source payloads and copy behavior. Do not redraft the approved spec without a behavior change. |
| A5 | Undo dismissal may restore a disabled composer. Composer drift section 20; code-derived, not reproduced. | Composer lock restoration | Reproduce the issue or record evidence that excludes it. Verify undo dismissal and browse-mode unlock restore prior input state and draft text. |
| A6 | Dequeue activation/reset is untraced; `/steer` injection is unverified. Queue/send-now spec and handover. | Composer queued-turn lifecycle | Trace the real processing loop. Prove activation/reset for dequeued messages and exactly-once steer injection at the intended boundary. Keep accepted queue order and send-now decisions. |
| A7 | Status/help promise Ctrl+C interruption, omit send-now keys, and website docs retain old behavior. `/background` acknowledgment is misleading; `/busy` affects the classic CLI only. Composer drift section 19 and queue/send-now follow-ups. | Composer controls and documentation | Match actual dispatch, key bindings, queue behavior, and surface-specific settings. Cover programmatic submit callers. Document accepted differences without changing queue policy. |
| A8 | Archive code-copy controls also have a recorded three-row presentation. The approved output-copy spec excludes historical code-copy semantics. | Archive code-copy presentation: investigate scope before drafting | Check the current control. Keep the row open until evidence shows the issue absent, the presentation fix passes, or the user accepts a disposition. Do not silently expand WR-C1. |
| A9 | Composer drift sections 1/1b, 5, 7, 8, and 16 retain observations or proposals. Some are fragility or accessibility questions, not reproduced defects. | Composer drift triage; split behavior specs only for confirmed gaps | Classify every listed item against the current contract. Record fix ownership or an explicit disposition. Preserve section 16's intentionally open accessibility question. No new visual or accessibility behavior is implied. |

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
| Identity contract | `spec_tool_generation_identity_contract.md` (unwritten) | Define response/call identity, producer ownership, blocked notifications, absent previews, and transport compatibility. Establish P1/P2 vocabulary once. Keep new fields inert until consumers support them. |
| Identity projection | `spec_tool_generation_identity_projection.md` (unwritten) | Carry the approved identity through ingress, adoption, cancellation, and archive anchors. Depends on the contract; preserves ORD placement and SLI blocked-slot behavior. |
| Response boundaries | `spec_tool_response_boundaries.md` (unwritten) | Define rejection, empty response, retries, and response retirement using the shared identity contract. Depends on the contract; coordinate projection tests without copying the identity schema. |
| Archive-only removal, spec 6 | `spec_archive_only_display.md` (unwritten; proposed filename) | Own P3 only. Depends on verified identity/boundary behavior and the existing archive ordering gates. Preserve startup output and the parser base class. |
| Tool display cleanup | `spec_tool_display_cleanup.md` (unwritten) | Own P4 only. Draft after spec 6's deletion inventory to avoid duplicate removals. Resolve overlap in favor of spec 6 for non-archive-only code. |
| Partial-flush integrity | `spec_stream_partial_flush_integrity.md` (unwritten) | Own A1 at the CLI producer. Add no alternate TUI prose writer or parser. |
| Archive page-mount performance | `spec_archive_page_mount_performance.md` (unwritten) | Own A2 on the surviving archive path. Measure after archive-only removal; keep optional worker work deferred. |
| Panel floors | Existing WG spec | Own A3. Review the existing DRAFT; preserve its separate native-browser gate. |
| Web output and copy | Existing output-copy spec | Own A4. Already APPROVED; await explicit implementation request. |
| Composer lock restoration | `spec_composer_lock_restore.md` (unwritten) | Own A5. Preserve the composer lock/stash contract; no new mode. |
| Composer queued-turn lifecycle | `spec_composer_queue_lifecycle.md` (unwritten) | Own A6. Establish runtime evidence before the controls/docs spec claims behavior. |
| Composer controls and docs | `spec_composer_control_guidance.md` (unwritten) | Own A7, including relevant stale test strings/names. Depends on verified lock and queue behavior. |
| Archive code-copy presentation | `spec_archive_code_copy_controls.md` (conditional, unwritten) | Own A8 only if investigation confirms an unresolved requirement. Preserve code-copy semantics. |
| Composer drift disposition | This inventory, A9; later bounded specs if required | Triage first. Do not turn every observation into a feature request. |
| Test contract reconciliation | This inventory, P5; later per-owner specs if required | Split large batches before drafting. Do not write one spec spanning every old failure. |

Split a proposed spec before its body if it spans more than two independent
subsystems, needs more than about 35 tests, or has a phase that needs separate
rollback. The identity contract owns the schema; dependent specs cite it.

## Recommended implementation order and model guidance

The order below is a recommendation for future authorized implementation.
Detailed specs and approval come first. No implementation starts from this map.

Use these profiles for the table. The assignments are engineering judgment,
not a measured comparison of models on this repository.

- **H:** `gpt-6.1-sol`, high reasoning. Use for spec design, shared state,
  event ordering, parser integrity, and performance work.
- **M:** `gpt-6.1-sol`, medium reasoning. Use for bounded caller migration,
  presentation work, documentation, and established acceptance procedures.
- **E:** `gpt-6-astra`, high reasoning. Use as an escalation for unresolved
  cross-owner correctness or conflicting evidence. Keep medium/high model
  choices explicit; do not infer equivalence with older provider labels.

Immediate next drafting task: write
`spec_tool_generation_identity_contract.md` with profile H. Then draft
`spec_tool_generation_identity_projection.md` and
`spec_tool_response_boundaries.md`. This guidance does not approve the specs
or authorize implementation or subagents.

Official OpenAI documentation recommends GPT-6.1 Sol for complex coding when
available and Astra for the most demanding work. High reasoning suits
difficult work with multiple steps, sources, or tradeoffs. Source checked
2026-10-15: [Codex models and reasoning effort](https://learn.chatgpt.com/docs/models).
Model access depends on the account and client. These recommendations do not
change the active model, account settings, or permissions.

| Order | Work | Prerequisite and reason | Profile |
| --- | --- | --- | --- |
| 0 | Classify P5, investigate A5/A6/A8/A9, and draft the identity contract | Confirm recorded gaps and boundaries before detailed dependent specs. This is evidence/drafting work. | H |
| 1 | Identity producer contract | Approve the shared schema and define compatible producer changes first. | H; E if identity or recovery semantics remain disputed |
| 2 | Identity projection, then response boundaries | Finish the P1/P2 vertical path; run adoption, block, retry, rejection, and cold-reload checks together. | H |
| 3 | Partial-flush integrity | Preserve source content before final archive and real-model acceptance. Independent of identity once its own spec is approved. | H |
| 4 | Archive-only removal, spec 6 | Pairing/boundaries and ORD archive gates pass. Migrate test callers with the branch deletion. | H |
| 5 | Tool display cleanup | Check the post-deletion caller graph. P4 removals must not duplicate spec 6. | M; H if lifecycle ownership changes |
| 6 | Archive page-mount performance | Measure the single surviving display path; preserve placement and resource bounds. | H; E for an unresolved scheduling tradeoff |
| 7 | Shared panel width floors | Review the existing WG DRAFT first. Stabilize shared geometry before final renderer captures. | H |
| 8 | Approved web output-copy spec; code-copy presentation if confirmed | Use the existing approved behavior. Keep A8 separate and preserve copy sources. | M; H if shared replay ownership changes |
| 9 | Composer lock restoration, then queued-turn lifecycle | Confirm the runtime facts before revising user guidance. These can be scheduled earlier because placement has no dependency on them. | H |
| 10 | Composer controls/docs and confirmed drift fixes | Use the runtime evidence from order 9. Keep behavior changes separately approved. | M for guidance; H for confirmed behavior changes |
| 11 | Finish bounded P5 test reconciliation | Migrate obsolete contracts after their owner changes; fix relevant product failures before final acceptance. | M for fixtures; H for product failures |
| 12 | Run final acceptance and record dispositions | Run the evidence-only checklist below on the final revisions. Model confidence cannot replace a terminal or native application check. | M; H for diagnosing a failed gate |

Orders 3 and 7–10 have no hard dependency on identity. The serial order reduces
overlapping changes to transcript and panel owners; it does not request
subagents or concurrent editing. Keep spec 6 after the pairing foundation,
not as a claim that spec 6 closes the whole handover.

Stop implementation if a required behavior is unspecified, the same failure
remains unexplained after two focused checks, or ownership cannot be stated
in a short checkpoint. Resolve the evidence or spec first. Recommend E when
H cannot resolve a cross-owner issue; ask the user before a model switch
that the session cannot make. A larger model does not replace spec approval.

## Final acceptance and completion

These checks require evidence, not new implementation specs unless a defect
appears. Record revision, command, terminal geometry, result, skips, and
evidence path for each applicable owner.

| Gate | Remaining evidence |
| --- | --- |
| Archive-only startup | Real entry-point startup and stale-config behavior; startup output remains visible before first capture. OHM owns the original check. |
| Tool lifecycle and placement | GRP gutter capture, GPR identity paths, PDD same-file patch/cancel paths, SLI blocked same-name calls, and ORD anchors/previews after the new changes. Preserve the existing scoped ORD evidence. |
| Real model path | Verify prose, reasoning, tools, completion, cold reload, and resume against a real supported provider. The ORD synthetic run stops at approval and does not establish execution afterward. |
| Web and native applications | Width-floor terminal capture, footer production-skin appearance, native browser receipt, and applicable clipboard receipt. A callback spy or tmux capture alone does not prove native receipt. |
| Composer | Live send-now keys, terminal protocol and flow-control behavior, browse/undo lock restoration, queued turns, and the handover's unverified BASH/completion-list observations. |
| Test and evidence disposition | Explain every relevant failure, skip, xfail, and lint gap. Keep historical baseline counts separate from current runs. |

The transcript-panel follow-up is already IMPLEMENTED with passed acceptance;
its owner records 564 passes and 32 opt-in benchmark skips at `bcce09b1817`.
Do not reopen TOP-1..TOP-5 or infer that all benchmarks ran. Historical cause
U2 remains unknown after a bounded investigation; uncertainty alone is not a
new repair task. Owner: `2026-10-13-transcript-panel-open-items-spec.md`,
“Implementation evidence.”

Placement completion requires dispositions for P1–P5 and the applicable
acceptance rows. Broader TUI completion also requires dispositions for A1–A9.
An accepted limitation must name the user's decision; this plan accepts none.

Whole tool-subsystem closure has an additional observation gate. Follow
`hermes-agent/AGENTS.md`, “Tool block definition of done”: all four conditions
must hold for 14 consecutive days. A single green run cannot close that gate.
Keep the older convergence plan open; its historical freeze wording does not
override the current project instructions.
