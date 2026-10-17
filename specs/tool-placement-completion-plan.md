# Tool placement completion: gap inventory and spec map

Updated: 2026-10-15
Planning state: inventory and outlines recorded.
Implemented with scoped acceptance passed: identity contract (TGI) and
response identity lifecycle (TRL), identity projection (TGP), response
boundaries (TRB), close failures (TRF), and GPR-2/3's FU-2 amendment.
[Order-2 evidence](order-2-verification/SUMMARY.md) owns current runtime
results and the remaining baseline failure. Review counts stay unchanged.
Implemented with scoped acceptance passed: partial-flush integrity (SFP).
[Order-3 evidence](order-3-verification/SUMMARY.md) records 567 passes,
16 skipped opt-in benchmarks, and passing synthetic terminal acceptance.
Drafted (DRAFT, not implemented): width floors (WFR, WG-1, WH, WG-2) and
clipboard receipt (WCR); the output-copy spec is DRAFT again.
TGI pass 7 split TGI-2 to TRL (2026-10-15). The spec
headers' review logs own the pass counts and review state of TGI and TRL.
The handover's "Drafting state" owns the next action and remaining split
candidates.
The [shared identity concept](../docs/tool-call-identity-concept.md) is
APPROVED (2026-10-15) at `5be9a33ef48` (v0.1); the current v0.2
(`289cb2a7d26`, IC-D3 argument deltas) had no review pass and keeps that
status. Its review log owns the findings and
document checks. Order-2 implementation and scoped acceptance now pass;
real-provider behavior and FU-1 remain unverified. Ownership reconciliation assigns shared rules to the
concept and concrete changes to the five specs. The reconciliation record
owns the mapping and open integration gates. Another review pass requires a user
request.
Other new detailed specs are unwritten.
Entry point: [Current handover](../.handoff/HANDOVER.md).

## Order-3 drafting record

The 2026-10-15 continuation drafts SFP against source `15234c51c19` on
`feat/order-2-tool-identity`. The [SFP spec](spec_stream_partial_flush_integrity.md)
owns proposed behavior, implementation tasks, and all six runtime criteria.
This table tracks drafting only; no review pass or implementation is
authorized by this record.

| Task ID | Owner | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| O3-D1 | A1; SFP scope and owners | Order-2 source baseline | Trace producer, IO, ingress, archive parser, and test callers; draft SFP. | complete | Confirm named source owners and a bounded fix under streaming I-1 through I-4. | Source locations and 18 named planned tests recorded in SFP. No runtime claim. |
| O3-D2 | SFP document consistency | O3-D1 | Check links, metadata, criterion/test counts, catalog, and handover. | complete | Static checks and `git diff --check` pass; DRAFT and unverified acceptance remain explicit. | Document evidence below; next action is user-requested review. |

Document evidence (Linux, Python 3; source `15234c51c19` plus this
documentation diff): a Python standard-library check resolves every added
local link and heading anchor; counts SFP criteria, named tests, and their
unverified evidence rows; compares URL-decoded catalog paths with
`git ls-files specs` plus the new draft; and checks changed-file scope.
Result: 11 links and anchors, six criteria, 18 named tests, 952 distinct
catalog paths, 68 active paths, and 12 handover specs pass. DRAFT metadata
and documentation-only scope pass. `git diff --check` passes. The first
catalog comparison used encoded paths literally; decoding those paths
corrects the checker without changing catalog entries. Later edits to
links, metadata, or counts require these checks again. The drafting snapshot
contains 334 SFP lines; the review record below owns the current result.

Runtime baseline, full-suite, single-test, build, and terminal checks are
skipped for this documentation-only draft. No test or production file
changes. The repository prohibits npm verification for Textual and defines
no relevant document formatter. Review loops remain stopped.

Skill updates and new memory entries are skipped: no API or runtime
behavior changes, and no distinct fact needs an owner outside the draft and
source history. The existing stream workstream memory gains the draft
pointer; its index entry remains valid. Archival is skipped because A1 and
placement remain open. No push runs.

## Order-3 review record

The user requests the initial SFP review-fix loop on 2026-10-15. The
[SFP review record](spec_stream_partial_flush_integrity.md#review-record)
owns its task, allowance, findings, and document evidence. Fresh pass 1
reports 0 HIGH, 0 MEDIUM, and 0 LOW findings; no fixes or split are required.
At review close, SFP was APPROVED, with implementation not started and
acceptance unverified. The implementation record below supersedes that
runtime snapshot; the review count stays one.

Final Python 3 checks on Linux resolve the spec's local links and heading
anchors and verify metadata, criterion/test counts, and evidence rows.
`git diff --check` passes against `6ea49ef17df` plus the spec and plan edits.
Runtime baseline, single-test, full-suite, and terminal checks are skipped:
this review changes documentation only. No new runtime evidence is claimed.

Skill changes, new memories, and archival are skipped: this pass adds no
API, runtime behavior, reusable correction, or fact outside the spec and
history. That review changed only the spec and its tracking plan; the catalog and
handover then retained their pre-review snapshots. The implementation
record below owns the later runtime result and tracking updates. No push ran.

## Order-3 implementation record

The user authorizes SFP implementation on 2026-10-15. The
[SFP execution table](spec_stream_partial_flush_integrity.md#implementation-order)
owns its tasks; [order-3 evidence](order-3-verification/SUMMARY.md) owns the
commands, tested file hashes, criterion mapping, and limits. SFP is
IMPLEMENTED with all six scoped criteria passed. Its 18 named tests expand
to 34 cases. Raw Textual delivery and ordered IO flushes change only two
CLI branches; classic rendering retains its existing formatter.

The baseline has 533 passes and 16 skips. The first comparison finds one
stale TUI formatter assertion. After its focused correction and the
user-authorized third comparison, 567 tests pass, zero fail, and the same
16 opt-in performance benchmark cases skip. The real entry point passes
synthetic terminal acceptance at 120x40, 80x24, restored 120x40, and process
restart. The full suite and real-provider behavior remain unverified.

Skill and existing stream-memory updates retain reusable ownership and
fixture details. New memories and feedback entries are skipped because the
existing owners and history cover the facts. Archival is skipped because
placement remains open. No dependency or concept changes and no push run.
Archive-only removal (order 4) is drafted on 2026-10-15 as three DRAFT specs;
see the outline row below. Review and implementation each need a new request.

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
| Tool PHASE, KIND, DENSITY; fixed placement; minimum width; block rhythm | `docs/concept.md` (v3.12), UX guarantee 8, “Minimum viable width”, and “Multi-block rhythm” |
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
| IR-2 | Concept reconciliation: shared definitions, FU-1, FU-2, and integration gates | IR-1 | Replace shared definitions with concept citations; retain concrete contracts and record unresolved runtime checks. | complete | Check clause coverage and unchanged test requirements; preserve all DRAFT statuses and review allowances. | Concept reconciliation record and five spec diffs; IR-3 verifies document consistency. |
| IR-3 | Concept reconciliation: document evidence | IR-2 | Check links, ownership references, headers, review counts, whitespace, and handover state. | complete | Python standard-library checks and `git diff --check` pass; no runtime acceptance claim. | Verification evidence below; next spec review requires a user request. |

### Reconciliation verification evidence

The tested revision is `499a756f047` plus this 11-file Markdown diff on
`docs/identity-ownership-reconciliation`. Environment: Linux, Bash, and
Python 3. The checks verify document consistency, not runtime behavior.

| Criterion or task | Result | Command or procedure | Evidence and observed result |
| --- | --- | --- | --- |
| IR-1/2: clause and concrete ownership | passed | Compare IC-V through IC-C with the five specs; map each shared clause to retained concrete owners. | The concept reconciliation table covers all eight clause groups. FU-1 and FU-2 remain open gates; retirement and failure checks retain named owners. |
| IR-2: preserve spec requirements | passed | Run `python3` with standard-library `subprocess` and `re`; compare `git show 499a756f047:<path>` with each worktree spec. Compare metadata, acceptance sections, named test bullets, review logs, and fenced code blocks. | All five specs remain DRAFT; all compared content is unchanged, including 55 named planned tests. Concept status stays APPROVED v0.1. |
| IR-3: navigation and owner consistency | passed | Parse added or edited Markdown links with Python; check local targets and heading anchors. Search tracked entry points for old pending-transfer and TGI-vocabulary claims. Run `git diff --check`. | All 17 added or edited local links and anchors resolve. No obsolete current-owner claims remain in the searched entry points. Whitespace passes. |

Baseline, full-suite, single-test, build, and terminal checks are skipped:
only Markdown changes. Runtime acceptance remains unverified. Formatting is
skipped because the repository defines no format script. Skill and memory
writes are skipped: this task adds no reusable implementation finding or
fact absent from documents and git history. Existing memory pointers still
name the handover and plan. Archival is skipped because placement remains
open. Rollout, recovery, and operational checks do not apply to this
documentation change. No push runs.

## Order-2 implementation execution

The user authorizes order-2 implementation on 2026-10-15. The approved
TGP, TRB, and TRF criteria own behavior; this table owns execution.
Baseline revision: `973a3644f44`. Evidence lives in
`order-2-verification/`. Runtime acceptance stays unverified until measured.

| Task | Owning criterion | Dependencies | Bounded change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| O2-T0 | TGP/TRB verification step 1 | FU-2 approved | Record the regression baseline before production edits. | complete | Run the owner-named scoped regression set through `scripts/run_tests.sh`; record each failure and skip. | `order-2-verification/baseline.log` |
| O2-T1 | TGP-2 | O2-T0 | Preserve exact-only selection through admission and rendering. | complete | Four TGP-2 checks preserve unmatched generations and exact adoption. | Acceptance log |
| O2-T2 | TGP-1, shutdown acceptance | O2-T1 | Select identities in CLI callbacks under the generation-state lock. | complete | CLI selection and synchronized ingress checks preserve identities and nonblocking admission. | Acceptance log |
| O2-T3 | TRB-1, TRF-1 | O2-T0 | Emit response closes and end failed deliveries safely. | complete | Every emission and failure fixture returns the specified result without an extra request. | Acceptance log |
| O2-T4 | TRB-2 | O2-T2, O2-T3 | Retire CLI slots and acknowledge DOM removal through an ingress barrier. | complete | Delayed removal blocks projection; transitions and shutdown preserve capture and release ownership. | Acceptance log |
| O2-T5 | TGP-3, TRB-3 | O2-T4 | Verify pairing, response retirement, archive anchors, and reload. | complete | Integration and live fixtures preserve panel ownership, removal order, and anchors. | Acceptance and live evidence |
| O2-T6 | TGP/TRB verification step 3 | O2-T5 | Compare final regressions with baseline and record each acceptance disposition. | complete | No new regression failure; all omissions remain explicit. | `final-verified.log`, `comment-check.log`, and summary |

The repository prohibits a complete TUI suite run because it times out.
Use the owner-named scoped set rather than the default all-tests command.
No deployment or durable-data migration is involved. Recovery uses the
implementation commit's revert; no push is authorized.

## Order-2 review

The user authorizes a joint TGP/TRB/TRF review loop on 2026-10-15, with a
fresh reviewer without earlier review context for each pass. Stop when a
fresh pass reports zero HIGH and MEDIUM findings, or at initial pass 10.
Apply or record LOW findings. This review authorizes no implementation.
The three spec headers own pass counts and lifecycle status.

| Task ID | Owner | Dependency | Bounded work | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| O2-R1 | TGP/TRB/TRF approval gate | Implemented TGI/TRL | Review the three specs together; apply findings with a fresh reviewer for each subsequent pass. | complete | One fresh pass reports 0 HIGH and 0 MEDIUM within the existing allowance. | Pass 8 reports 0/0/0 across all three specs. |
| O2-R2 | O2-R1 document evidence | O2-R1 | Check links, counts, statuses, whitespace, and handover after the last pass. | complete | All changed local links resolve; counts and lifecycle fields agree. | Static verification below; runtime acceptance remains unverified. |

### Pass 6 findings and fixes

Reviewer: fresh subagent `order2_review_pass6`; source baseline
`59afec5aadc`, Python checkout on Linux. Review only; no runtime test runs.
Counts: 0 HIGH, 2 MEDIUM, 0 LOW. Both findings are applied; none rejected.

| ID | Severity and owner | Finding | Applied correction |
| --- | --- | --- | --- |
| O2-P6-1 | MEDIUM, TGP-1 | TRL delegates shutdown liveness to TGP, but TGP states no acceptance check for the real nonblocking dispatch. | Add "Shutdown delivery contract" and one parameterized liveness test for generation/delta admission, stopped ingress, competing retirement, and stale delivery. Use the existing ingress path; add no blocking wait. |
| O2-P6-2 | MEDIUM, TRB-2/3 | Index removal does not prove DOM detachment before the next generation projects. | Add an event-loop removal future and FIFO projection barrier; keep admission nonblocking; test delayed mount acknowledgement, actual panel detachment, failure, teardown, and resource ownership. TRF distinguishes asynchronous projection failure from required admission failure. |

Pass-6 fixes also refresh branch/dependency/source metadata and the
`AGENTS.md` test-owner citations after order-1 implementation. No concept
changes run. FU-8 has a specified acceptance check; runtime evidence remains
unverified. FU-2's required GPR amendment also covers removal completion.

### Pass 7 findings and fixes

Reviewer: fresh subagent `order2_review_pass7`, without earlier review
context; baseline `59afec5aadc` plus the saved pass-6 documentation diff.
Counts: 0 HIGH, 2 MEDIUM, 0 LOW, both MEDIUM in TRB. Both are applied;
none rejected. TGP and TRF have no findings in this pass.

| ID | Severity and owner | Finding | Applied correction |
| --- | --- | --- | --- |
| O2-P7-1 | MEDIUM, TRB-2 | A future is done before its callback validates success; later projection could bypass failure handling. | Block on the barrier reference, not pending status. Only validated success clears it and resumes once. Test an exceptional future before the done callback runs. |
| O2-P7-2 | MEDIUM, TRB-2 | Cancelling the barrier during transition preparation loses removal ordering on abort. | Retain the barrier through gate/reopen; retire its capture identity/token only on committed rebind or queue-discarding shutdown. Marshal off-loop future cancellation without waiting. Test aborted and same-session transitions separately from committed rebind/shutdown. |

Split assessment: both findings refine the same bounded removal-barrier
lifecycle. They expose no separate subsystem or unresolved product decision.
Keep the barrier in TRB-2; no split is required.

### Pass 8 and final verification

Reviewer: fresh subagent `order2_review_pass8`, without earlier review
context; baseline `59afec5aadc` plus the saved pass-6/7 documentation diff.
Counts: 0 HIGH, 0 MEDIUM, 0 LOW in TGP, TRB, and TRF. The loop stops at
pass 8. All three specs are APPROVED, implementation not started,
acceptance unverified. No findings are rejected. Only lifecycle metadata,
review records, and prose wrapping change after the reviewed body.

Static verification uses Python 3.11.13 on Linux and Git. Check all three
specs' inline local links, new tracking links and heading anchors, unique
named tests (14 TGP, 18 TRB, 3 TRF), matching estimated counts, APPROVED
headers, not-started implementation, unverified acceptance, and pass logs.
Compare whitespace-normalized spec bodies before and after the final
metadata/wrapping update: every body token stays unchanged. Run
`git diff --check`. All 12 local link/anchor checks and the other static checks pass on
`59afec5aadc` plus this documentation diff. This evidence proves document consistency only.

Runtime baseline, full-suite, single-test, build, and live checks are skipped:
no production code or tests change. Formatting commands are skipped; this
repository defines no Markdown format command. Skill/memory writes are
skipped because the source and specs already record these facts; review-only
scope excludes skill edits. Archival is skipped because placement stays open.
No push runs. The local review commit uses subject
`docs(repo): approve order-2 identity specs after joint review`.

At the end of the three-spec review, FU-2 remains required. The continuation
below closes that document gate, including TRB-2's removal acknowledgement.
No GPR change or implementation runs within the three-spec review itself.

## FU-2: GPR identity supersession

The 2026-10-15 handover continuation covers the GPR amendment and a fresh
review before order-2 implementation. TGP/TRB/TRF are APPROVED. Their
contracts remain unchanged. This task changes no concept, code, or test.
The GPR amendment owns the supersession criteria; this table owns execution.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| GPR-A1 | FU-2; GPR-2/3 change control | TGP/TRB approval | Reopen only GPR-2/3; name replacement owners and removal acknowledgement; preserve legacy and implemented contracts. | complete | Compare TGP-1/2, TRB-2, SLI compatibility, and identity-concept clauses; every changed rule has one owner. | Baseline `71ef9ec73ef`; branch `docs/gpr-identity-supersession`; amendment saved. |
| GPR-A2 | GPR amendment review gate | GPR-A1 | Obtain one fresh reviewer without earlier context; fix findings in severity order. | complete | A fresh pass reports zero issues; otherwise report findings and the remaining gate. Preserve cumulative GPR pass numbers. | Fresh `gpr_amendment_pass8`, GPR pass 8: 0 HIGH, 0 MEDIUM, 0 LOW on the 798-line draft; no fixes or rejections. |
| GPR-A3 | GPR amendment document acceptance | GPR-A2 | Verify links, preserved contracts and test names, status scope, and current handover. | complete | Static checks and `git diff --check` pass; historical runtime evidence stays distinct from unverified amendment acceptance. | Final checks pass: 11 added/edited links and anchors; GPR status/catalog; preserved original contracts; three identical master indexes; two updated workstream memories. |

### FU-2 review evidence

Baseline: `71ef9ec73ef` plus this documentation diff. Environment: Linux,
Bash, Python 3, and Git; branch `docs/gpr-identity-supersession`.
Reviewer: fresh subagent `gpr_amendment_pass8`, without earlier context.
Reviewed GPR draft: 798 lines, SHA-256
`6f304f4191e087f6e65da2a0e35a73d25a2d646df13b930908ca1e38790945cf`.
Pass 8 reports zero findings at every severity. The review ends after one
pass; the cumulative GPR count is 8. No finding is rejected.

| Criterion | Result | Procedure and observed evidence |
| --- | --- | --- |
| GPR-A-C1 | passed | Compare GPR's replacement table with approved TGP-1/2 and TRB-2; fresh pass 8 reports no contradictions. Six new local links and anchors resolve. |
| GPR-A-C2 | passed | Fresh pass 8 checks TRB-2's optional removal acknowledgement and barrier against GPR/SLI cleanup ownership and nonblocking admission. No issue remains. |
| GPR-A-C3 | passed | Python baseline comparison preserves all 23 original test names, every fenced code block, GPR-1..5 bodies apart from two scope notes, exclusions, and original implementation order. Approved TGP/TRB/TRF files have no diff. |
| GPR-A-C4 | passed | Fresh zero-issue GPR pass 8 approves only the amendment. GPR's implemented legacy evidence stays partial; amendment implementation is not started and runtime acceptance is unverified. |

These checks prove document acceptance only. Runtime baseline/full-suite,
single-test, build, and live checks are skipped because no code or tests
change. No Markdown format command exists. Skill changelog writes and new
memories are skipped: no reusable implementation finding or fact absent
from source and history qualifies. Existing workstream memory summaries
and index pointers are updated for the amendment state. Archival is skipped
because placement stays open. Rollout, recovery, and operational checks do
not apply to this document-only change. No push runs.

Final metadata and maintenance check: Python standard-library assertions
(`pathlib`, `re`, `subprocess`) compare the saved worktree with
`git show 71ef9ec73ef:specs/spec_tool_generation_pairing.md`, resolve eleven
added or edited links and anchors, check GPR/catalog status, compare the
three master index bytes, and check both workstream memories. All pass.
`git diff --check` passes. The final GPR file has 805 lines; additions after
the reviewed 798-line draft record approval and evidence only. The five-file
repository diff contains documentation only. The other four updated files
are existing external memory mirrors. No original GPR behavior text, code
block, test name, or approved TGP/TRB/TRF dependency changes.

Next action: order-2 implementation needs an explicit user request. FU-2's
document gate is closed; FU-1's provider-ID decision remains open.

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

P2's approved response-boundary criteria pass in order-2 evidence. P1's
identified-call projection criteria also pass; FU-1's missing/late/empty
provider-ID limits remain open. The plan does not classify those streams
as unsupported or accept their limits.

## Adjacent active workstreams

These rows are separate from placement completion. They must not disappear
from the handover when placement work finishes.

| ID | Recorded gap and evidence | Spec owner or proposed outline | Completion evidence |
| --- | --- | --- | --- |
| A1 | Partial flush retains only a line remainder for setext headings and can emit a loose table header as prose. `project_stream_reasoning_open_items.md`; `cli.py::_emit_stream_text`. | [Partial-flush integrity](spec_stream_partial_flush_integrity.md) (SFP, IMPLEMENTED) | SFP owns the supported Textual producer change and acceptance. Classic fallback compatibility remains covered; its heading/table behavior is not expanded. [Order-3 evidence](order-3-verification/SUMMARY.md) passes all six scoped criteria; full-suite and real-provider checks remain unverified. |
| A2 | Re-paging about 40 views took 1–3.5 seconds in the recorded run. Memory above; `AnimationClock.apply_projection`. | Archive page-mount performance | Reproduce and measure on the archive path. Set a measurable latency budget during spec review. Preserve reader position, input responsiveness, resource bounds, and fixed tool placement. No budget is invented by this plan. |
| A3 | Shared panel width floors are not enforced. WG-1 and the web Markdown acceptance report. | WFR resolver spec (DRAFT), then WG-1 panel spec (DRAFT) with its harness spec WH (DRAFT); WG-2 split to `spec_web_native_link_receipt.md` (DRAFT); implementation not started | Review WFR, WG-1, WH, and WG-2 to approval before implementation. Prove one-row floor forms, resize recovery, focus, collapse intent, completion, child panels, and non-web panels. WG-2 separately owns native browser receipt. |
| A4 | Semantic web presentation and compact output-copy controls are not implemented. | Output-copy spec: DRAFT since 2026-10-15 (WR-C1 acceptance gated on native clipboard receipt; WR-O1 and WR-C1 behavior changed in review passes 11-12); receipt method in `spec_web_native_clipboard_receipt.md` (WCR, DRAFT) | Follow WR-O1/WR-C1 for live and replay results. Preserve archive-source payloads and copy behavior. Do not redraft the output-copy spec without a behavior change. |
| A5 | Undo dismissal may restore a disabled composer. Composer drift section 20; code-derived, not reproduced. | Composer lock restoration | Reproduce the issue or record evidence that excludes it. Verify undo dismissal and browse-mode unlock restore prior input state and draft text. |
| A6 | Dequeue activation/reset is untraced; `/steer` injection is unverified. Queue/send-now spec and handover. | Composer queued-turn lifecycle | Trace the real processing loop. Prove activation/reset for dequeued messages and exactly-once steer injection at the intended boundary. Keep accepted queue order and send-now decisions. |
| A7 | Status/help promise Ctrl+C interruption, omit send-now keys, and website docs retain old behavior. `/background` acknowledgment is misleading; `/busy` affects the classic CLI only. Composer drift section 19 and queue/send-now follow-ups. | Composer controls and documentation | Match actual dispatch, key bindings, queue behavior, and surface-specific settings. Cover programmatic submit callers. Document accepted differences without changing queue policy. |
| A8 | Archive code-copy controls also have a recorded three-row presentation. The approved output-copy spec excludes historical code-copy semantics. | Archive code-copy presentation: investigate scope before drafting | Check the current control. Keep the row open until evidence shows the issue absent, the presentation fix passes, or the user accepts a disposition. Do not silently expand WR-C1. |
| A9 | Composer drift sections 1/1b, 5, 7, 8, and 16 retain observations or proposals. Some are fragility or accessibility questions, not reproduced defects. | Composer drift triage; split behavior specs only for confirmed gaps | Classify every listed item against the current contract. Record fix ownership or an explicit disposition. Preserve section 16's intentionally open accessibility question. No new visual or accessibility behavior is implied. |
| A10 | `read_file` summaries report envelope bytes; `search_files` files/count/empty results and truncated content results show a false zero or raw JSON. Deferred by the normalization spec, "Deferred scope and policy blockers"; probe at `6f501612e0c`. | [File-tool result interpretation](spec_file_tool_result_interpretation.md) (FRI, IMPLEMENTED, pass 8: 0/0/0; D1-D4 resolved 2026-10-15) | Implementation authorized 2026-10-15. All 96 FRI automated cases pass; FRI-4-AC4 first failed on the raw read body; it passes after RFB-1 in the 2026-10-17 re-run. See [FRI evidence](fri-verification/SUMMARY.md#re-run-after-rfb-1). Code is integrated with matching source hashes. The post-change full suite times out at 98%; the full comparison is unverified. Producer output and the archive copy source stay unchanged. |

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
| Identity contract | `spec_tool_generation_identity_contract.md` (IMPLEMENTED) | Define schema, matcher, producer payloads, the argument-delta delivery guard (TGI-3 step 5), blocked notifications, absent previews, and transport compatibility under the identity concept's shared rules. Keep new fields inert until consumers support them. |
| Response identity lifecycle | `spec_tool_response_identity_lifecycle.md` (TRL, IMPLEMENTED; historical issue TGI-2) | Own response state, begin/close/end/bar, threading, and serialized generation and guarded argument-delta delivery. Split after TGI pass 7; inherits its pass allowance. Shares order 1 with TGI: implement TGI-1, then TRL, then TGI-3/4. |
| Identity projection | `spec_tool_generation_identity_projection.md` (APPROVED) | Carry the approved identity through ingress, adoption, cancellation, and archive anchors. Depends on the contract; preserves ORD placement and SLI blocked-slot behavior. |
| Response boundaries | `spec_tool_response_boundaries.md` (APPROVED); close-failure handling split to `spec_tool_response_close_failures.md` (TRF, APPROVED) 2026-10-15 | Define rejection, empty response, retries, and response retirement using the shared identity contract. Depends on the contract; coordinate projection tests without copying the identity schema. |
| Archive-only removal, spec 6 | [`spec_archive_only_display.md`](spec_archive_only_display.md) (AOD, APPROVED index), with children [`spec_archive_pre_turn_capture.md`](spec_archive_pre_turn_capture.md) (PTC, IMPLEMENTED; seven criteria passed) and [`spec_archive_only_test_migration.md`](spec_archive_only_test_migration.md) (ATM, APPROVED); 11 review passes ran 2026-10-17; pass 11 found 0/0/0 and approves all three specs; decision D1 is closed; implementation authorized 2026-10-17; PTC is implemented with scoped acceptance passed; final ownership edits have focused verification only at the user request; ATM is partial and stopped for review at response-flow K3 (31 trial failures, 20 passes; source restored); twelve files have passing focused evidence; the user selects focused checks only; combined comparison unverified; `aod-verification/test-migration.md` owns current findings; AOD remains unstarted; the AOD review log owns the results | Own P3 only. Drafting found that archive display drops output written before the first user turn; PTC archives it as `status` entries (user decision 2026-10-15). Depends on verified identity/boundary behavior and the existing archive ordering gates. Preserve startup output and the parser base class. |
| Tool display cleanup | `spec_tool_display_cleanup.md` (unwritten) | Own P4 only. Draft after spec 6's deletion inventory to avoid duplicate removals. Resolve overlap in favor of spec 6 for non-archive-only code. |
| Partial-flush integrity | [spec_stream_partial_flush_integrity.md](spec_stream_partial_flush_integrity.md) (SFP, IMPLEMENTED) | Own A1 on the supported Textual CLI producer. Raw delivery uses the existing parser; ordered IO flushes preserve boundaries. Initial review pass 1 reports zero issues; implementation and all six scoped criteria pass. The evidence owns skipped checks. |
| File-tool result interpretation | [`spec_file_tool_result_interpretation.md`](spec_file_tool_result_interpretation.md) (FRI, IMPLEMENTED); pass 8: 0/0/0; code integrated, acceptance passed after the RFB-1 re-run 2026-10-17 | Own A10 only. Adds one interpretation owner for the `read_file` and `search_files` wire formats; summary, classifier, and `SearchRenderer` use it. Depends on implemented N1/N2 only. Supersedes the intent of the October 6 envelope draft's R-TE2 to R-TE4. |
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
| FU-2 | The approved identity specs replace GPR-2/3 rules for identity events and extend generation removal acknowledgement. | Closed: GPR-2/3 amendment APPROVED after fresh GPR pass 8 reports 0/0/0; legacy contracts and historical evidence retained. See "FU-2: GPR identity supersession" for document evidence. | Implemented with order 2; scoped runtime acceptance passes. See order-2 evidence. | H |
| FU-3 | WG-1 needs a test harness with an `OutputPanel` and the production stylesheet. | Done: `spec_web_output_test_harness.md` (WH, DRAFT), made unconditional by the 2026-10-15 split. Its stop rule still applies if `OutputPanel` cannot mount outside `HermesApp`. | Review loop on WH; implement before WG-1. | M |
| FU-4 | Clipboard receipt scope. Resolved 2026-10-15: the user keeps clipboard receipt in scope. | Done: output-copy spec WR-C1 criterion 4 is a gate on `spec_web_native_clipboard_receipt.md` (WCR), split out after output-copy pass 9 by the recorded split rule. Copy behavior is unchanged. | Review loops on the output-copy spec and WCR. | Order 8 owns it (M for WCR) |
| FU-5 | Silent catch: `except Exception: pass` around `stream_delta_callback(None)` at `agent/conversation_loop.py:3383-3386`, in a file the response-boundary spec changes. | Reported only. Fix under a bounded exception-discipline change if the user asks; the response-boundary spec does not touch it. | User request. | M |
| FU-6 | `ChildPanel`s get no view state in production (`services/tools.py:792`), so WG-1 cannot give them their own width floor; they hide only with a floored delegate parent. | Rhythm drift: resolved 2026-10-15; `docs/concept.md` v3.12 now matches `hermes.tcss` LP-RHYTHM-1 (user-approved). Child-panel floors: no spec yet; needs a design for child-panel resolve inputs. | Child-panel floors: user request. | H |
| FU-7 | A width floor can clamp `OutputPanel.scroll_y` to 0, and the resize path keeps only a scroll fraction (`hermes_cli/tui/widgets/output_panel.py:833-840`), so a user-scrolled position is not kept across a floor. Found by WG-1 review pass 6. | No spec yet. WG-1 criterion 3 asserts only that floor mode adds no scroll write. A follow-up needs a scroll-anchor design (capture before floor entry, apply on restore). | User request. | H |
| FU-8 | TRL's liveness precondition: a thread that holds the response lock must not wait forever on another thread. TGI/TRL pass 8 raises a shutdown concern from Textual's unbounded base wait. Joint review verifies HermesApp instead uses the nonblocking producer/ingress wrapper for generation, delta, and cancellation callbacks. | No new spec. TGP "Shutdown delivery contract" specifies the existing nonblocking ingress path and its named liveness test; TRB-2 keeps removal waits on the event loop. Joint pass 8 verifies the contract with zero findings; runtime evidence is unverified. Owner text: TRL, "Delivery and retirement" and "Open decisions". | Approval gate resolved at joint pass 8; the named runtime check passes in order-2 evidence. | H |
| FU-9 | Argument deltas: `_fire_tool_gen_args_delta` has no delivery guard and keys by slot only, so a retired stream worker can deliver buffered deltas to a later response's pending generation in the same slot. Identity contract, TGI-3 "Problem". Found by TGI/TRL review pass 8. | Decided 2026-10-15 by the user (option B): concept v0.2 IC-D3 covers argument deltas; delta routing stays slot-keyed. Folded into TGI-3 step 5 by user request 2026-10-15 (no separate spec): the guard uses the producer's captured response ID under TRL's response lock; regression `test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered`. | Resolved into TGI; implement with TGI-T2 in order 1. TGP review (FU-8) also covers the CLI delta callback's `call_from_thread` wait. | H |

Not follow-ups: the WG threshold-comment drift (`layout_resolver.py:61-62`)
is corrected inside WG; Gateway and Ink identity consumers stay excluded.

## Recommended implementation order and model guidance

The order below is a recommendation for future authorized implementation.
Detailed specs and approval come first. No implementation starts from this map.

Use these profiles for the table. The assignments are engineering judgment,
not a measured comparison of models on this repository.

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

Current drafting state (2026-10-15): the shared identity concept is APPROVED;
ownership reconciliation is complete. Runtime integration remains
unverified. The spec headers' review logs own TGI and TRL review state; the
handover's "Drafting state" owns the
next action. TGI and TRL are IMPLEMENTED (2026-10-15); their scoped
acceptance passes. The sequence was TGI-1, TRL, then TGI-3/4.
[Order-1 evidence](order-1-verification/SUMMARY.md) records 975 passes with
zero failures or skips after the user-authorized provider-fixture repair.
TGP, TRB, and TRF are IMPLEMENTED with scoped acceptance passed. Fresh
joint pass 8 approved their contracts with 0 HIGH, 0 MEDIUM, and 0 LOW
findings. The order-2 review record owns that document evidence. FU-2's GPR amendment and
fresh review pass their document gate; order-2 evidence now records passing
scoped runtime acceptance.

A split or re-review of the identity specs uses profile H. Partial-flush
integrity (order 3, H) is IMPLEMENTED with scoped acceptance passed.
Archive-only removal (order 4, H) is approved as AOD, PTC, and ATM (APPROVED). This guidance does not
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
| 1 | Identity producer contract (TGI) and response identity lifecycle (TRL) | Approve both specs. Implement TGI-1, then TRL, then TGI-3/4. The split follows the TGI pass-7 HIGH and keeps the original review allowance. | H; E if identity or recovery semantics remain disputed |
| 2 | Identity projection (TGP), then response boundaries (TRB) with close-failure handling (TRF) in the same change | Finish the P1/P2 vertical path; run adoption, block, retry, rejection, and cold-reload checks together. FU-2's GPR amendment and fresh review pass; an explicit implementation request remains required. | H |
| 3 | Partial-flush integrity | Preserve source content before final archive and real-model acceptance. Independent of identity once its own spec is approved. | H |
| 3a | File-tool result interpretation (FRI) | Implementation authorized 2026-10-15. D1-D4 are resolved; pass 8 approves the spec. All 96 FRI automated cases pass; the real-terminal criterion passes after RFB-1 (re-run 2026-10-17). See [evidence](fri-verification/SUMMARY.md). Independent of identity and archive-only removal; it touches the summary parser, classifier, and search renderer, not transcript or panel owners. | M; H if review changes the KIND or swap contract |
| 4 | Archive-only removal, spec 6 | Pairing/boundaries and ORD archive gates pass. Order: PTC, then ATM (test migration, its own change), then AOD (production deletion). | H |
| 5 | Tool display cleanup | Check the post-deletion caller graph. P4 removals must not duplicate spec 6. | M; H if lifecycle ownership changes |
| 6 | Archive page-mount performance | Measure the single surviving display path; preserve placement and resource bounds. | H; E for an unresolved scheduling tradeoff |
| 7 | Shared panel width floors: WFR, then WH, then WG-1; WG-2 is an independent evidence gate | Approve the four specs first. Stabilize shared geometry before final renderer captures. | H; M for WH (row FU-3) |
| 8 | Web output-copy spec (status in row A4), then the WCR clipboard-receipt check; code-copy presentation if confirmed | Use the behavior the output-copy spec defines; review passes 11-12 changed it after its pass-6 approval, and it needs approval again before implementation. WR-O1 now changes shared replay ownership (`replace_web_body` in the transcript controller, ledger reservations, `projected_widget_count`). Keep A8 separate and preserve copy sources. | H for the output-copy spec; M for WCR and for code-copy presentation |
| 9 | Composer lock restoration, then queued-turn lifecycle | Confirm the runtime facts before revising user guidance. These can be scheduled earlier because placement has no dependency on them. | H |
| 10 | Composer controls/docs and confirmed drift fixes | Use the runtime evidence from order 9. Keep behavior changes separately approved. | M for guidance; H for confirmed behavior changes |
| 11 | Finish bounded P5 test reconciliation | Migrate obsolete contracts after their owner changes; fix relevant product failures before final acceptance. | M for fixtures; H for product failures |
| 12 | Run final acceptance and record dispositions | Run the evidence-only checklist below on the final revisions. Model confidence cannot replace a terminal or native application check. | M; H for diagnosing a failed gate |

Orders 3, 3a, and 7–10 have no hard dependency on identity. The serial order reduces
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

Order-2 baseline (Linux, Python 3.11, source `973a3644f44`):
`baseline.log` records 1,492 passes and one pre-existing failure,
`tests/tui/test_tool_blocks.py::test_T5_last_file_tool_block_cleared_on_turn_end`.
`baseline-callers.log` records 127 passes and one warning. Production edits
start after both baselines finish. No check is skipped in either set.

Order-2 live finding: the first sparse Anthropic tmux run admits slots 1
and 3 but opens fresh start panels. `_stream_delta(None)` calls
`_reset_stream_state`, whose same-turn `bind_turn` cleared admitted ORD
mounts before execution. Preserve mounts when the capture/turn identity is
unchanged; identity changes still release them. The TGP-3 sparse/reload
check now includes the real intermediate stream reset. The first capture
is diagnostic evidence; final live acceptance must run after this fix.

Order-2 acceptance checkpoint (Linux, Python 3.11): `acceptance.log`
records 82 passes with no failures or skips. `shutdown-check.log` adds the
queue-retirement race check and verifies close failures (19 passes).
`live-check-fixed.log` records both tmux fixtures passing at 120x40 with
`TERM=xterm-256color`: sparse Anthropic indices 1/3 retain their panels;
rejected indices 0/1 detach before replacement index 2 projects. Both
fixtures execute synthetic terminal commands and finish normally. The
final regression comparison remains in progress; real-provider behavior
and FU-1's provider-ID limits remain outside this evidence.

First order-2 final regression (`final-regression.log`): 1,692 passed,
7 failed, zero skips. One failure matches baseline. Six new failures cover
append-only callback-signature expectations, four architecture checks,
and a cancellation fixture without an event loop. Fixes preserve callback
position, use the existing bound-service delegation convention, annotate
intentional exception handling, and run the cancellation fixture on its
required loop. The six node IDs run individually in `regression-fixes.log`.
The next complete scoped run requires user permission under WR-009.

Verification authorization: the user first keeps focused checks, then says
"fine do broader regression comp" on 2026-10-15. That later instruction
authorizes the third scoped comparison. `final-verified.log` owns its result;
this authorization changes no test scope or implementation requirement.

Final order-2 result (2026-10-15): `final-verified.log` records 1,697 passed,
2 failed, zero skipped, and one pre-existing coroutine warning. The
`test_T5_last_file_tool_block_cleared_on_turn_end` failure matches baseline.
The new `test_il8_justification_specificity` failure is corrected by a
comment-only edit and passes in `comment-check.log` (1 pass). Runtime ASTs
before and after that comment are identical (`static-checks.log`); no further
full scoped run follows. All new checks now pass. Both final live fixtures
pass in `live-check-verified.log`. The implementation and scoped acceptance
are complete; the baseline failure, full-suite exclusion, real-provider
behavior, and FU-1 stay explicit. This closes order 2, not the whole plan.
