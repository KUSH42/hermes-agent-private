# Tool placement completion: closed records

Moved from [the plan](../tool-placement-completion-plan.md) on 2026-10-17, with relative links rewritten for the new directory. These records are history; "below" in the text refers to this file. The plan owns order and evidence links; each spec header owns status; each evidence `SUMMARY.md` owns results.

## Order-3 drafting record

The 2026-10-15 continuation drafts SFP against source `15234c51c19` on
`feat/order-2-tool-identity`. The [SFP spec](../spec_stream_partial_flush_integrity.md)
owns proposed behavior, implementation tasks, and all six runtime criteria.
This table tracks drafting only; no review pass or implementation is
authorized by this record.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| O3-D1 | A1; SFP scope and owners | Order-2 source baseline | Trace producer, IO, ingress, archive parser, and test callers; draft SFP. | complete | Confirm named source owners and a bounded fix under streaming I-1 through I-4. | Source locations and 18 named tests recorded in SFP. No runtime claim. |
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
[SFP review record](../spec_stream_partial_flush_integrity.md#review-record)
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
[SFP execution table](../spec_stream_partial_flush_integrity.md#implementation-order)
owns its tasks; [order-3 evidence](../order-3-verification/SUMMARY.md) owns the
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

## Order-2 implementation execution

The user authorizes order-2 implementation on 2026-10-15. The approved
TGP, TRB, and TRF criteria own behavior; this table owns execution.
Baseline revision: `973a3644f44`. Evidence lives in
`order-2-verification/`. Runtime acceptance was unverified at this point (historical; see the final order-2 result below).

| Task | Owning criterion | Dependencies | Bounded change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| O2-T0 | TGP/TRB verification step 1 | FU-2 approved | Record the regression baseline before production edits. | complete | Run the owner-named scoped regression set through `scripts/run_tests.sh`; record each failure and skip. | `order-2-verification/baseline.log` |
| O2-T1 | TGP-2 | O2-T0 | Preserve exact-only selection through admission and rendering. | complete | Four TGP-2 checks preserve unmatched generations and exact adoption. | `order-2-verification/acceptance.log` (per-node list in `acceptance-nodes.txt`) |
| O2-T2 | TGP-1, shutdown acceptance | O2-T1 | Select identities in CLI callbacks under the generation-state lock. | complete | CLI selection and synchronized ingress checks preserve identities and nonblocking admission. | `order-2-verification/acceptance.log` (per-node list in `acceptance-nodes.txt`) |
| O2-T3 | TRB-1, TRF-1 | O2-T0 | Emit response closes and end failed deliveries safely. | complete | Every emission and failure fixture returns the specified result without an extra request. | `order-2-verification/acceptance.log` (per-node list in `acceptance-nodes.txt`) |
| O2-T4 | TRB-2 | O2-T2, O2-T3 | Retire CLI slots and acknowledge DOM removal through an ingress barrier. | complete | Delayed removal blocks projection; transitions and shutdown preserve capture and release ownership. | `order-2-verification/acceptance.log` (per-node list in `acceptance-nodes.txt`) |
| O2-T5 | TGP-3, TRB-3 | O2-T4 | Verify pairing, response retirement, archive anchors, and reload. | complete | Integration and live fixtures preserve panel ownership, removal order, and anchors. | `order-2-verification/acceptance.log` and `live-check-verified.log` |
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
pass 8. At review close the three specs were approved with implementation
not started (historical; their headers own current status). No findings are rejected. Only lifecycle metadata,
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
review before order-2 implementation (historical; the spec headers own current status). Their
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
| GPR-A-C4 | passed | Fresh zero-issue GPR pass 8 approves only the amendment. GPR's implemented legacy evidence stays partial; (snapshot; superseded by the FU-2 implementation record below) amendment implementation was not started and runtime acceptance was unverified. |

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

Historical next action (order 2 is now implemented): order-2 implementation needed an explicit user request. FU-2's
document gate is closed; FU-1's provider-ID decision remains open.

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
acceptance rows. Broader TUI completion also requires dispositions for A1–A10.
An accepted limitation must name the user's decision; this plan accepts none.

Whole tool-subsystem closure has an additional observation gate. Follow
`hermes-agent/AGENTS.md`, “Tool block definition of done”: all four conditions
must hold for 14 consecutive days. A single green run cannot close that gate.
`AGENTS.md` ("Tool block definition of done") owns whether the older convergence plan stays open; its historical freeze wording does not override the current project instructions.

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
final regression comparison was in progress at this point (historical; the final result below supersedes it); real-provider behavior
and FU-1's provider-ID limits remain outside this evidence.

First order-2 final regression (`final-regression.log`; superseded by the final order-2 result below, kept as history, revision and environment in `order-2-verification/SUMMARY.md`): 1,692 passed,
7 failed, zero skips. One failure matches baseline. Six new failures cover
append-only callback-signature expectations, four architecture checks,
and a cancellation fixture without an event loop. Fixes preserve callback
position, use the existing bound-service delegation convention, annotate
intentional exception handling, and run the cancellation fixture on its
required loop. The six node IDs run individually in `regression-fixes.log`.
The next complete scoped run required user permission (the user's authorization follows).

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
