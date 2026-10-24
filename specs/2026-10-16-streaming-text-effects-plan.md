# Streaming text effects: specification index and execution plan

**Status:** DRAFT
**Implementation:** partial
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Addresses:** streaming text-effects audit F1–F10

## Scope and split

This index links six proposed changes for the
[audit](../docs/reports/2026-10-16-streaming-text-effects-audit.md).
It owns execution order, not behavior requirements. Each child owns its
criteria, test names, and evidence. Drafting authorizes no implementation.

The split follows six owners. Archive projection and suspended terminal
playback need independent recovery. Effect rendering, pacing, configuration,
and nameplate preparation have separate verification. A combined spec exceeds
two independent subsystems and approximately 35 tests.

| Child | Findings | Requirement owner | Estimated test functions |
| --- | --- | --- | ---: |
| [Archive presentation](2026-10-16-stream-effects-archive-spec.md) | F1, F3 | SEA-1, SEA-2, SEA-3 | 10 |
| [Character pacing](2026-10-16-stream-effects-pacing-spec.md) | F4 | SEP-1 | 6 |
| [Effect rendering](2026-10-16-stream-effects-rendering-spec.md) | F5, F6, F7; gradient finish | SER-1 through SER-4 | 18 |
| [Configuration](2026-10-16-stream-effects-config-spec.md) | F8, F9 | SEC-1, SEC-2 | 9 |
| [TTE lifecycle](2026-10-16-stream-effects-tte-spec.md) | F2 | SET-1, SET-2 | 8 |
| [Nameplate frames](2026-10-16-stream-effects-nameplate-spec.md) | F10 | SEN-1 | 4 |

All ten findings have an owner. SEA-3 owns combined terminal performance
acceptance. Isolated benchmark results remain separate from terminal results.
The estimates count named functions; fixtures include the input matrices
specified by each child.

## Existing contracts and recommendations

The following owners retain their current responsibilities.

| Owner | Clauses or sections | Use in this series |
| --- | --- | --- |
| [Streaming concept](../docs/streaming-concept.md) | I-1, archive path and stream preview; I-2 through I-4 | Canonical content, commit ownership, legacy line delivery |
| [Output history C](../docs/output-history-c.md) | Contract owners | Source-byte identities, copy snapshots, session transitions, resource policy |
| [Motion concept](../docs/motion-concept.md) | M-1 through M-3, M-5 through M-8; STREAM owners | Policy boundaries; v0.2 records group A contracts; concept remains DRAFT |
| [Frame scheduling reference](../skills/tui-development/references/frame-scheduling.md) | Scheduling and failure/measurement rules | Shared clock, eligibility, budgets, GC accounting, refresh coalescing |

Motion concept v0.2 (user-approved 2026-10-16) adopts group A's shared
contracts: M-6 uses SEP-1's frame-aware catch-up bound, the STREAM owner
table names archive presentation and the SER-2 input owner, and M-8 records
SER-3's elapsed-time/frame-demand contract. Motion concept v0.3
(user-approved 2026-10-16) names SEC-1's effect registry and parameter
schema as STREAM owners.

The streaming concept already names `_paint_tail` as the only preview writer.
SEA-1 retains that writer and the archive as content owner. SEA-1 proposes
watermark admission and view-revision gating; SER-2 proposes a shared
incremental input owner in `hermes_cli/tui/ansi.py`. These additions require
the shared-contract approval recorded by their children. This series adds
no prose-log writer, deduplication layer, motion tier, or phase trigger.

## Dependencies and exclusions

Configuration and renderer contracts precede archive wiring. Pacing repair
also precedes archive wiring. TTE lifecycle work can proceed independently
after its own review. Nameplate preparation follows correctness work.
Combined performance acceptance follows all six implementations.

The [pre-turn capture spec](spec_archive_pre_turn_capture.md) retains startup
capture ownership. SEA tests start after a user turn begins; this series
does not claim to close that separate DRAFT gap. Existing archive-only and
partial-flush owners retain their scope. Gateway, Ink, tool-block behavior,
braille engine internals, and third-party TTE internals remain excluded.
Animation-worker deployment stays deferred; this series does not enable
adapters, start that workstream, or add compiled dependencies.

## Demo follow-up drafts

The user requests demo gap specs on 2026-10-24 and asks whether shared
library code makes sense. Two drafts separate shared reveal ownership from
demo controls and lifecycle. Each child owns its own execution table;
this index adds no duplicate implementation tasks.

| Draft | Scope and execution owner | Dependency |
| --- | --- | --- |
| [Shared presentation library](2026-10-24-stream-presentation-library-spec.md) | SPL-1/SPL-2; internal coordination and production archive adapter | Review the proposed ownership amendment before approval |
| [Demo presentation](2026-10-24-stream-effects-demo-spec.md) | SDE-1 through SDE-3; controls, completion, export, and terminal demonstration | Library SPL-T2; existing STE-SH-T1 for corrected shimmer acceptance |
| [CHROME demo index](2026-10-24-chrome-motion-demo-spec.md) | CMD-1 through CMD-3 and TMD-1/TMD-2; optional production CHROME previews | SDE-T4; child approval blockers; host before thinking |

The 2026-10-24 CHROME drafting request adds two children under that index.
The host owns nameplate/spinner/status scenes; thinking owns its separate
activation and retirement. Their execution tables remain in those children.
The approved library boundary stays unchanged. All CHROME criteria remain
unverified; policy drift and host integration block approval.

The rendering child retains the shimmer arrival fix and its tasks below.
The demo child owns completion integration. Rendering SER-4 owns the
multi-frame gradient fade requested by the user on 2026-10-24; SEC-1 retains
parameter values. SER-4's `settle_frames` applicability extension is approved
after its 2026-10-24 review loop; the schema change remains unimplemented.
Drafting starts no review loop or implementation. A separate published
package remains outside these drafts.

Draft verification on 2026-10-24 uses `dev` at `cd516847074` with document
changes only. Python 3.11.13 `pathlib`/`re` checks pass for 22 local link
paths and every criterion/evidence pair across the two new children and
the amended rendering child. Checks confirm one owner row per gradient
task, both catalog entries, and both follow-up links. `git diff --check`
passes. The demo child's injected-clock baseline confirms retained flash
and gradient spans after settling; it does not verify the proposed fade.
The exact baseline command is recorded there.

Runtime acceptance, formal review, and real-terminal checks remain pending.
Pytest baseline, focused tests, and final runs are skipped for this docs-only
task. Skill implementation updates are skipped because no TUI code changes.
Memory updates are skipped because these drafts and git retain the decisions;
no additional project fact outside source and history is identified.

## Execution plan

This is the only execution task list for the six children. The user requested
a review-fix loop for group A on 2026-10-16. On 2026-10-16 the user approved
group A's decisions and the motion-concept v0.2 amendments, and authorized
STE-T3. On 2026-10-16 the user also authorized STE-T1, with a fresh targeted
baseline and invariant run before test or code changes, then SEC-2 before
SEC-1. The user requested the SET/SEN review-fix loop on 2026-10-16.
The user authorizes SET and SEN implementation on 2026-10-16. STE-T7 now
follows STE-R1 directly: the bounded cache retains existing renderer behavior
and has no production dependency on STE-T4. On 2026-10-16 the user requests continuation through the remaining plan
and handover. STE-T4 through STE-T6 and STE-T8 are now authorized.

On 2026-10-24 the user authorizes the shimmer continuity spec amendment.
STE-SH-D1 records that document work. STE-SH-R1 and STE-SH-T1 remain pending;
the new request starts no review loop and authorizes no implementation.
The [SER-3 amendment](2026-10-16-stream-effects-rendering-spec.md#shimmer-continuity-during-appended-input)
owns behavior, acceptance, and evidence. No concept amendment is required.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STE-D1 | Audit F1–F10; child map above | None | Draft the index and six children. | complete | Each finding has one owner and named acceptance checks. | Source trace at `5a098579d6c`; unrelated checkout changes remain outside this task. |
| STE-D2 | Document structure and links | STE-D1 | Check links, IDs, coverage, and whitespace. | complete | Static document checks and `git diff --check` pass. | Six child schemas, F1–F10 ownership, 19 criterion/evidence pairs, 48 test names, and 37 links checked. No runtime acceptance claim. |
| STE-R1D | Motion concept scope that SET and SEN cite: BANNER, CHROME, TIER table, M-1 to M-3, M-5, M-7, drift | STE-R1C | Scoped review-fix loop on `docs/motion-concept.md` with user fix authority (2026-10-16). | complete | A fresh scoped pass returns zero findings; the trend rule permits stopping at no HIGH or MEDIUM after fixing LOW findings. | Pass 4 returns 0 HIGH, 0 MEDIUM, 0 LOW; see the motion concept review record. Concept v0.4 is DRAFT (REVIEWED). D-6, D-8 to D-10 remain SET/SEN approval inputs. |
| STE-R1 | Group B open decisions: SET, SEN | STE-D2, STE-R1C, STE-R1D | Review SET and SEN and resolve their approval. | complete | No unresolved behavior, ownership, or approval dependency remains. | SET and SEN are APPROVED: user approves design choices on 2026-10-16; fresh pass 2 returns 0 HIGH, 0 MEDIUM, 0 LOW. See the SET/SEN review record. Implementation authorized on 2026-10-16; acceptance remains unverified. |
| STE-R1C | Group B SEC review and approval | STE-D2, STE-R1B | Review SEC, record user approval and the motion-concept amendment. | complete | SEC is APPROVED; concept v0.3 names its owners. | Loop stopped by the user after pass 8; see the group B review record. User approval 2026-10-16. `docs/motion-concept.md` v0.3: STREAM owners, M-6. |
| STE-R1B | Group A open decisions: SEA, SEP, SER | STE-R1A | Record user approvals and motion-concept amendments. | complete | Group A specs are APPROVED; concept v0.2 names their contracts. | User approval 2026-10-16. `docs/motion-concept.md` v0.2: M-6, STREAM owners, archive group, M-8. Zalgo fallback and SEA-3 results are deferred to SEA-3. |
| STE-R1A | Group A review: SEA, SEP, SER | STE-D2 | Review and fix the first three-spec group. | complete | Fresh pass 3 returns 0 HIGH, 0 MEDIUM, 0 LOW. | Pass counts: 7 → 2 → 0. Source trace only; runtime acceptance remains unverified. User prohibits pass 4. |
| STE-T1 | SEC-1-AC1, SEC-1-AC2, SEC-2-AC1 | STE-R1C | Repair config test imports, then centralize parameter validation. | complete | Run SEC commands; all nine named tests pass, including restored F9 assertions, with the invariant gate before and after. | [config.md](stream-effects-verification/config.md): baseline 183 passed / 11 failed; SEC-2 repair 188 passed / 6 unchanged failures; final 212 passed / the same 6 failures. Invariants 247 passed before and after. All SEC criteria pass; archive delivery remains STE-T5's check. |
| STE-T2 | SET-1-AC1, SET-1-AC2, SET-2-AC1 | STE-R1 | Retire inline and suspended playback producers. | complete | Run SET commands and terminal cancellation procedure. | [SET evidence](stream-effects-verification/tte.md): all three criteria pass, including 100 cycles and real PTY restoration at both sizes. Nine baseline failures remain; three new annotation failures pass focused corrections. |
| STE-T3 | SEP-1-AC1, SEP-1-AC2 | STE-R1B | Correct pacer deadline accounting and bounded catch-up. | complete | Run SEP commands; fake-time rate and stall bounds pass. | [pacing.md](stream-effects-verification/pacing.md): baseline 55 passed / 1 failed, final 66 passed; invariants 247 passed. Terminal results deferred to SEA-3. |
| STE-T4 | SER-2-AC1, SER-3-AC1, SER-3-AC2 | STE-T1 | Stabilize glyph geometry and elapsed-time/frame-demand behavior. | complete | Run SER correctness tests, including Generator waiting work. | [Rendering evidence](stream-effects-verification/rendering.md): 394 baseline passes / 4 failures; final 468 passes / 8 failures. Four IDs match baseline; four new failures pass focused corrections. New headless contracts pass. Terminal geometry remains STE-T8. |
| STE-T5 | SEA-1-AC1, SEA-1-AC2, SEA-2-AC1 | STE-T1, STE-T3, STE-T4 | Wire archive presentation and repair legacy multiline alignment. | complete | Run SEA functional checks; canonical text, ordering, and source ranges remain exact. SEC's scope (owner) requires the archive controller to build its effect from its own `_stream_effect_cfg()` call: with `gradient_tail` and a non-default `length`, that value reaches the archive effect; record it in `stream-effects-verification/config.md`. | [archive.md](stream-effects-verification/archive.md): 21 SEA cases pass; bounded run 601 passed / 5 failed (4 baseline thinking-widget IDs; 1 stub `turn_id` failure fixed and passing alone). SEA-1-AC2 gaps: concurrent open sources and the interruption marker row. Gradient length delivery recorded in config.md. |
| STE-T6 | SER-1-AC1, SER-1-AC2 | STE-T4 | Compact settled state and style runs. | complete | Run SER benchmarks against a same-host baseline. | [Rendering evidence](stream-effects-verification/rendering.md#ste-t6-compaction): 51 new cases pass; bounded run 523 passed / 4 baseline failures. Paired benchmark: 34/34 targets pass against `5a098579d6c`; against STE-T5 the 8 unstyled settled ratios are at parity (baseline conflict recorded). |
| STE-T7 | SEN-1-AC1, SEN-1-AC2 | STE-R1 | Prepare one nameplate frame for all visible title rules. | complete | Run SEN checks; frame construction and cache bounds pass. | [SEN evidence](stream-effects-verification/nameplate.md): both criteria pass; four mounted tests and all 18 benchmark cells pass. One construction per revision; 90% reduction at ten consumers. Traversal stays unchanged. |
| STE-T8 | SEA-3-AC1; all child evidence tables | STE-T2, STE-T5, STE-T6, STE-T7 | Run combined terminal acceptance and reconcile every criterion. | blocked | Run SEA-3 terminal matrix; all criteria have passing evidence. | [live-terminal.md](stream-effects-verification/live-terminal.md): run 1 is invalid (pane left scrolled up; BSpace ordering race lost probes). The revised harness adds synthetic tool output, source/copy and geometry checks, the pre-change `bd3df504454` comparison, xterm on Xvfb, render/pacer/source-to-display timing, and a summarizer. Run 2 is invalid (host out of memory from leaked hermes processes; finding 6). Run 3 is invalid (badge check passed while the pane stayed anchored); the harness now judges the rejoin by `scroll_state` (`9f85ce5b929`). Blocked: findings 5 and 7 fail lifecycle assertions in control runs, so SEA-3 cannot pass until they are fixed. Next: user decision to run the 14 h matrix now or after fixes; then summarize, classify control misses, reconcile criteria. |
| STE-SH-D1 | SER-3-AC3 through SER-3-AC5 | None | Draft the shimmer continuity amendment and record its baseline. | complete | Check local links, criterion/evidence coverage, task references, and `git diff --check`; reproduce the arrival jump with an injected clock. | Amendment base: `dev` at `d788649aa8bb`. Python 3.11.13 document checks pass for 34 local link paths, criterion/evidence pairs, and task references. The child's baseline reproduction confirms backward jumps. Whitespace checks pass. Runtime correction, review, and terminal appearance remain pending. |
| STE-SH-R1 | SER-3-AC3 through SER-3-AC5 | STE-SH-D1 | Review the amendment's arrival, wrap, and lifecycle rules. | complete | An authorized review resolves every finding before approval. | User authorizes review and implementation on 2026-10-24. Fresh pass 1 finds zero HIGH, MEDIUM, or LOW issues; the shimmer amendment alone is APPROVED. Runtime acceptance remains unverified. |
| STE-SH-T1 | SER-3-AC3 through SER-3-AC5; renew SER-3-AC1 and SER-3-AC2 | STE-SH-R1 | Correct shimmer progression and add the three named regression tests. | complete | Run the child's bounded baseline and final commands, each new test individually, and the shimmer-only terminal procedure; record all skips and baseline failures. | [Shimmer evidence](chrome-motion-demo-verification/shimmer/SUMMARY.md): source correction, five new cases, and 364 final cases pass. Real 160x48 truecolor terminal captures show growing-source movement and wrap with repeat disabled; input settings restore. No production performance claim. |
| STE-GF-R1 | SER-4-AC1, SER-4-AC2 | None | Review the proposed gradient finish API and parameter applicability. | complete | Fresh reviewers return findings only; fix HIGH, MEDIUM, then LOW findings within ten passes. Require zero remaining findings for SER-4 approval. | [Review record](2026-10-16-stream-effects-rendering-spec.md#ser-4-review-loop-2026-10-24): pass 1 finds 1 HIGH and 3 MEDIUM issues, all fixed; pass 2 finds zero issues. SER-4 alone is APPROVED; implementation remains pending. |
| STE-GF-T1 | SER-4-AC1, SER-4-AC2; renew affected SER-3 and SEC-1 evidence | STE-GF-R1; user authorization on 2026-10-24 | Add elapsed-time gradient completion, extend schema applicability, and add three renderer/config regressions. | complete | Run the renderer child's bounded checks and real config entry points; require intermediate styles, exact endpoint, and released demand. | [Implementation evidence](2026-10-16-stream-effects-rendering-spec.md#ser-4-implementation-evidence-2026-10-24): 13 new SER-4 cases pass; final renderer/config/consumer set passes 322 tests. Archive keeps immediate promotion. |

## Recommended implementation order

STE-SH-D1 verification on 2026-10-24 covers only the child amendment and
these tracking changes at the recorded amendment base. The child contains
the exact injected-clock reproduction and its observed failure. Python
`pathlib` and `re` checks resolve all 34 local link paths across both files,
check one definition and evidence row for each new criterion, and check the
three task rows and named regression tests. `git diff --check` passes.
These checks prove document consistency, not runtime acceptance. Baseline,
individual, and final pytest runs are skipped because this task changes no
application code or tests. Runtime and terminal checks belong to STE-SH-T1.
The spec and plan contain the reusable facts and decisions; skill, project
memory, feedback, user, and reference memory updates are skipped because
there is no additional durable information to record. No implementation
occurs, so the TUI implementation skill-update requirement does not apply.

STE-T1 and STE-T3 are complete. SET and SEN are approved; the current
request authorizes STE-T2 and STE-T7. Run their bounded baseline together,
implement lifecycle retirement before frame preparation, then run focused
checks and one final bounded verification. The continuation completes STE-T4 headless checks. The user requests the full SEA-3 matrix (at least 10 hours 24 minutes of samples). Producer retirement must precede combined acceptance because
stale work can corrupt replacement playback and terminal ownership. Complete
renderer geometry/time (STE-T4) before archive presentation (STE-T5).

Optimize settled renderer work in STE-T6 after its behavior is stable.
Prepare shared nameplate frames in STE-T7 after measuring fan-out.
Finish with STE-T8's real-terminal acceptance. Passing isolated benchmarks
does not skip this last task. Each bounded change is a separate reviewable
commit; do not combine the suspended-terminal and archive projection changes.

If delegated implementation is later authorized, STE-T2 can run beside
STE-T1/STE-T3 because its production owners differ. Keep STE-T1 and STE-T4
sequential: both change `stream_effects.py`. Keep STE-T4 and STE-T5
sequential: both touch LiveLine adapters. Shared test edits also need one
owner. This paragraph describes possible scheduling, not permission to
start agents or implementation.

## Model and grouped-review guidance

These are project recommendations, not measured model comparisons.
[Official OpenAI model-selection guidance](https://developers.openai.com/api/docs/guides/model-selection)
describes GPT-6.1 Sol for complex technical work with time/cost constraints,
Luna for bounded work, and higher reasoning effort for demanding analysis.
The page was checked on 2026-10-16. This session exposes `gpt-6.1-sol` and
`gpt-6-luna`; account access outside this session remains unverified.

Prefer the current session model when it can complete the scope. The names
below are starting points for a future implementation session, not automatic
overrides. Subagents remain subject to the project rule: same model or a
smaller model, never a larger one. If a named recommendation exceeds that
limit, keep the current model and increase supported reasoning effort.

| Scope | Recommended starting model / effort | Reason |
| --- | --- | --- |
| SEC-2's five test repairs only | `gpt-6-luna` / medium | Small, bounded test change with exact assertions |
| SEC-1 schema and SEN cache | `gpt-6.1-sol` / medium | Coordinated config and invalidation behavior |
| SEP pacing | `gpt-6.1-sol` / high | Bounded deadline arithmetic and lifecycle checks |
| SEA archive and SER rendering | `gpt-6.1-sol` / high | Source admission, revision handoff, fragmented Unicode/ANSI, and shared lifecycle |
| SET lifecycle | `gpt-6.1-sol` / high | Thread retirement and terminal ownership |
| Grouped specification review and integration review | Current permitted model / xhigh, if supported | Cross-document contradictions and missing lifecycle behavior |
| Benchmark collection | Current permitted model / medium | Execute deterministic probes; compare raw samples with code |

For group A implementation, use `gpt-6.1-sol` / high across all three specs.
High is the recommended starting effort for this reviewed scope. These
choices are task judgments, not comparative benchmark results.
Official OpenAI documentation confirms support for high.

Keep one reviewer for three related specs within a review pass. Recommend
group A: SEA archive, SEP pacing, and SER rendering. Give that reviewer SEC's
schema contract as a dependency. Recommend group B: SEC configuration, SET
TTE lifecycle, and SEN nameplate preparation. Give that reviewer the index
and group A's shared contracts. Each reviewer checks its three specs and
their integration as one scope.

For a requested pass, start a fresh reviewer without conversation history.
Provide the exact files, owning concept clauses, source revision, and review
scope. The reviewer returns findings only. The current session applies fixes
in severity order. A later pass needs a fresh reviewer; do not reuse the
same agent across passes. Review shared contracts across both groups before
approval. Follow AGENTS.md pass limits if a loop is explicitly requested.
The group A review record below tracks the requested loop. The group B
review record tracks SEC's review loop.

## Evidence and verification limits

The audit records 172 passing tests and four pre-existing F9 failures.
Its probes demonstrate isolated defects and costs. Those results do not
verify these proposed fixes. Each child starts with unverified acceptance.
No runtime test runs during drafting because this task changes documents.
No focused test applies until implementation changes a test or code.
The whole TUI suite remains prohibited by project instructions.

Before implementation, run each child's bounded baseline once through
`scripts/run_tests.sh`. After changes, run changed tests individually, then
one bounded final pass. Record baseline failures by identity, skips, and
new failures separately. Follow the project limit on repeated suite runs.

Document checks examine the seven new Markdown files and their local links.
They do not prove production readiness. Runtime evidence belongs beside the
owning child under `stream-effects-verification/`; that directory is not
created by drafting.

Draft verification uses Python 3's `pathlib` and `re` to compare child
headers, unique finding owners, named test counts, and criterion/evidence
IDs. It resolves local Markdown paths and checks anchors against searched
headings. The procedure passes at the source revision above with only these
seven new specs in this task's change set. The index's targeted searches
confirm DRAFT/not-started/unverified metadata and both guidance sections.
`git diff --check` passes. This verifies document structure, not behavior.

## Hygiene and change control

This draft changes no application, test, dependency, concept, or skill file.
Skill updates are skipped because this task introduces no implemented API
or reusable fact absent from the audit and source. Memory updates are
skipped because the decisions and gaps belong to these versioned specs.
No relevant repository formatter is identified for this Markdown-only task.
The catalog has a concurrent staged change from separate work. This task
preserves that change; its owner can refresh the snapshot after these new
paths are tracked. The index above provides discovery for this series.

Keep status, implementation, and acceptance separate. A behavior change to
an approved child returns that child to DRAFT and invalidates its affected
evidence. Review and explicit implementation authorization precede code.

## Group A review record

The review scope contains SEA, SEP, SER, and their shared contracts. Review
checks documents against source; it does not verify runtime acceptance.
Each pass uses a fresh reviewer without conversation history. The initial
loop permits at most ten passes. The user stopped this request at pass 3
on 2026-10-16: do not start pass 4. Concept changes require separate approval.

| Pass | Reviewed revision or change set | Findings and disposition | Spec line counts (SEA / SEP / SER) | Result and next action |
| --- | --- | --- | --- | --- |
| 1 | `1ef3c6df7e8`; unrelated checkout changes excluded | 5 HIGH, 2 MEDIUM, 0 LOW; all seven fixes applied; none rejected | 276 / 138 / 285 reviewed; 337 / 138 / 349 after fixes | Added admission watermarks, revision gating, input assembly, motion registration, settled benchmarks, and explicit compatibility. Pass 2 checks these changes and shared contracts. |
| 2 | Pass-1 worktree diff against `1ef3c6df7e8`; restarted after interruption | 2 HIGH, 0 MEDIUM, 0 LOW; both fixed; none rejected | 337 / 138 / 349 reviewed; 337 / 138 / 367 after fixes | Preserve ANSI source styles; separate finite and continuous settlement. Fresh pass 3 verifies integration. |
| 3 | Pass-2 worktree diff against `1ef3c6df7e8` | 0 HIGH, 0 MEDIUM, 0 LOW; no fixes | 337 / 138 / 367 | Review loop passes. Stop under the user's pass-3 limit; no pass 4. Shared approvals and runtime acceptance remain pending. |

Pass 1 dispositions (2026-10-16): SEA-1 fixes missed admission from coalesced
tails and gates mounted revisions; SER-2 owns fragmented clusters and ANSI
decoding; SEA-1 declares one CURSOR/EXPRESSIVE registration. SER-1 separates
diagnostic tick loops from settled acceptance samples. SER-3 defines
compatibility time and explicit changed-label settlement. All findings are
accepted. Shared-contract approval remains open and no concept file changed.
`git diff --check` passes for the changed specs and plan. Runtime tests, live
terminal performance, and cancellation races remain unverified.

Pass 2 reviews the three group A specs, their integration, and shared
contracts against the pass-1 worktree diff. The first attempt was interrupted
before its final report; it supplies no review result. A fresh reviewer
restarts pass 2 from the saved files.

Pass 2 returns 2 HIGH, 0 MEDIUM, 0 LOW findings, down from seven in pass 1.
Both fixes are applied: SER-1 preserves canonical ANSI style runs and bounds
effect-only state separately; SER-3 defines finite and continuous settlement
with explicit frame-demand assertions. Neither finding is rejected. The
interrupted attempt supplies no result and does not reset the pass allowance.

Pass 3 finds no further defect, so it requires no final fix. The review loop
ends at zero findings under the user's three-pass limit. No pass 4 starts.
SEA, SEP, and SER remain DRAFT because their Open decisions explicitly gate
approval on shared-contract adoption. Review evidence does not grant that
approval. Group B remains unreviewed. Implementation and runtime acceptance
remain not started and unverified.

Final document verification checks all local link paths and anchors in the
three specs and this plan, unique test names, header states, and criterion /
evidence coverage. It also runs `git diff --check` on this task's three changed
files. Runtime baseline, focused tests, and final suite are skipped because
this task changes specifications only. Live-terminal and cancellation checks
remain future acceptance work. There are no deployment or durable-data
changes in this task.

Pre-commit hygiene: skill changes are skipped because spec-only scope permits
only specs and tracking plans, and no API was implemented. Project, feedback,
user, and reference memory writes are skipped: review decisions and gaps are
recorded in these versioned specs; no separate lasting fact is needed.
Unrelated staged and unstaged changes remain outside this commit. The diff
and commit message contain no added personal data or credentials.

Final check result at `2026-10-15T22:43:37Z`: Python 3.11.13
on `linux`, task diff against `1ef3c6df7e8`. Four headers, 27 local
links/anchors, 11 criterion/evidence pairs, and 28 unique named tests pass.
The procedure uses `pathlib`/`re` for document checks and `rg` for target
headings; `git diff --check --` with the three changed paths passes. The
subsequent plan-only edits record these results and implementation model
guidance; they change no child behavior or runtime acceptance.

## Group B review record

The user requested a single SEC review on 2026-10-16, including SEC's shared
contract with SER and SEA. The current session reviewed pass 1. The user
then requested a review-fix loop that stops before STE-T1. From pass 2,
each pass uses a fresh `spec-reviewer` subagent; the current session fixes.
SET and SEN remain unreviewed.

| Pass | Reviewed revision or change set | Findings and disposition | SEC line count | Result and next action |
| --- | --- | --- | --- | --- |
| 1 | `37d980f59e8` | 4 HIGH, 6 MEDIUM, 3 LOW; all fixed; none rejected | 193 reviewed; 214 after fixes | Fixes are unverified by a fresh reviewer. SEC stays DRAFT; its open decisions need user approval. |
| 2 | `f02bd1e69f9` | 1 HIGH, 13 MEDIUM, 5 LOW; all fixed; none rejected | 214 reviewed; 251 after fixes | Start pass 3. |
| 3 | `967bb179eef` | 0 HIGH, 9 MEDIUM, 7 LOW; 15 fixed; 1 rejected | 251 reviewed; 277 after fixes | 16 ≥ pass 1's 13: pass 4 reviews the pass 3 fix diff plus shared contracts; stop at no HIGH or MEDIUM. |
| 4 | `53d9154b778`, scoped | 1 HIGH, 8 MEDIUM, 3 LOW; all fixed; none rejected | 277 reviewed; 287 after fixes | Pass 5 reviews the pass 4 fix diff plus shared contracts. |
| 5 | `c49e81134b5`, scoped | 1 HIGH, 3 MEDIUM, 2 LOW; all fixed; none rejected | 287 reviewed; 296 after fixes | User stopped the loop on 2026-10-16, then resumed it. Pass 6 reviews the pass 5 fix diff plus shared contracts. |
| 6 | `a2be66f5a49`, scoped | 0 HIGH, 3 MEDIUM, 3 LOW; all fixed; none rejected | 296 reviewed; 305 after fixes | Pass 7 reviews the pass 6 fix diff plus shared contracts. |
| 7 | `60274152e87`, scoped | 0 HIGH, 1 MEDIUM, 2 LOW; all fixed; none rejected | 305 reviewed; 308 after fixes, including the user-requested config comment record | Pass 8 reviews the pass 7 fix diff plus shared contracts. |
| 8 | `1014b9dd7ef`, scoped | 0 HIGH, 5 MEDIUM, 2 LOW; all fixed; none rejected | 308 reviewed; 303 after fixes and user decisions | User stopped the loop on 2026-10-16; no pass 9. Pass 8 fixes are unverified by a fresh reviewer. SEC stays DRAFT. |

Pass 1 findings: (H) G3 and G4 pass a file path to `_resolve_skin_path`,
which resolves names only; a scratch probe with repaired imports gave
"2 failed, 2 passed". (H) Forwarding only supported fields contradicted the
existing `cascade_ticks` assertion for Decrypt. (H) Effect-name validity was
undefined for unknown and non-string skin names. (H) The default for an
unconsumed `scramble_frames` was undefined. (M) Type rules for booleans in
`period`, integral floats, and integer strings. (M) Generator pair check
order. (M) `x-hermes` merge versus replacement and malformed config values.
(M) Normalizer output key form. (M) SEC endpoint tests versus SER-3 duration
ownership and its two-second cap. (M) `DEFAULT_CONFIG` copies four defaults
and a five-name list. (L) Stale line citation. (L) `color` and `speed` keys
outside the schema. (L) Skin-name resolution failure logging.

Pass 2 findings: (H) The normalizer signature, name key, constructor
identity, and dropped keys were undefined. (M) Total warning count and
name-resolution owner. (M) `period` string syntax. (M) `length` 0 versus
test C5. (M) Unrecorded Nier config change from 14 to 12. (M)
`DEFAULT_CONFIG` comparison scope and copy reason. (M) IL-8 specificity
baseline entry for `_stream_effect.py`. (M) `TestO4` uses the same skin-path
pattern and fails at `f02bd1e69f9`. (M) Failure-logging cases missing from
acceptance. (M) Registry coverage method. (M) Copied SER-3 numbers. (M)
Zero-value owner. (M) `length` maximum versus SER-1's bound. (M)
`VALID_EFFECTS` duplicate list. (L) Rollout traceback wording and the
silent `_get_accent_hex` catch. (L) Frame counts called durations. (L)
Concept duplicate name list. (L) New-test file and command name. (L)
Generator pair with one missing key.

Pass 3 findings: (M) Output value types. (M) Full-match string patterns.
(M) Rejected public value beside a valid flattened value. (M) `None` name
values. (M) Registry scan method versus built keys. (M) Constructor
comparison scope. (M) Thinking-label factory callers missing from the
bounded command. (M) Invariant gate baseline and evidence row. (M)
Incomplete list of visible changes, including skin-selected Nier. (L)
Consumed-by column; concept line 104 lists `flash`. (L) Skin-engine copy
of the `x-hermes` precedence rule. (L) Header test files. (L) Module
logger. (L) Bounded-command wording. (L) Revert trigger and owner. (L)
Rejected: the stale branch-base header, because it pairs with the drafting
source revision that the index owns.

Pass 4 findings: (H) The reader could forward flattened keys from config
and skins, so a config value could beat a skin override. (M) Two senses of
"present". (M) `None` values during the merge and as public fields. (M)
"Raises for no input value" was ambiguous. (M) Accepted forms were not
exhaustive. (M) Base and subclass constructors could each normalize and
warn. (M) "Today" claims covered fields the reader does not convert. (M)
New config keys versus AGENTS.md "Adding Configuration". (M) Invariant
gate baseline wording. (L) `period` does not come from `DEFAULT_CONFIG`.
(L) Skin-selected Nier missing from SEC-1-AC2. (L) Line wrapping.

Pass 5 findings: (H) `b3b4c62f9a1` changed `DEFAULT_CONFIG` to settle 12
and scramble 24, which broke the planned default comparison. The user
decided on 2026-10-16 that constructors follow `DEFAULT_CONFIG`;
`7ef51079450` applies that, and the schema table follows it. (M) Adding
seven `DEFAULT_CONFIG` keys lets `hermes update` and `migrate_config`
write them into config.yaml. (M) The both-forms rule versus the name rule.
(M) Unregistered subclasses. (L) Stale five-name count. (L) Line wrapping.

Pass 6 findings: (M) `hermes update` does not report new keys,
because `load_config` starts from `DEFAULT_CONFIG`. (M) The defaults
sentence claimed Nier's 12 matches `DEFAULT_CONFIG`; Nier's default is now
an open decision. (M) No spec named the effect-parameter source for SEA's
archive controller. (L) Stale "five-name list" pointer. (L) The SER-3 time
boundary appeared twice in SEC. (L) The pass 5 record and STE-R1 still said
the loop had stopped.

Pass 7 findings: (M) No check verified that configured parameters reach
SEA's archive effect; STE-T5's verification now checks it. (L) The pass 6
record said "nested" new keys. (L) Line wrapping. Separately, the user asked
on 2026-10-16 that `config.py` list every effect; `9c57253af8f` did that,
and SEC now records the comment and its test instead of a pointer.

Pass 8 findings: (M) The comment test did not say how to find the comment.
(M) No acceptance criterion owned the comment check. (M) The STE-T5 check
had no owner. (M) "Read where LiveLine reads it" was ambiguous, and
`length` proves nothing unless `gradient_tail` is selected. (M) The
nameplate idle comment omitted `none` and `breathe`; `2b70b477f58` fixes
it. (L) The Nier open decision did not name the config comment. (L) The
comment check needed a stated reason. User decisions on 2026-10-16: Nier
defaults to 24 (`eeda1edfd09`), and `DEFAULT_CONFIG` holds all 11 table
keys (`eeda1edfd09`, `8f6edfba0d4`). SEC drops the Nier visible change and
both related open decisions.

## Motion concept review record

STE-R1D tracks the scoped motion concept review. The user resumed the loop
on 2026-10-16 after stopping it at pass 2. This continuation permits at most
five further passes, numbered 3 through 7. Each pass uses a fresh reviewer
without conversation history. Review covers BANNER, CHROME, the TIER table,
M-1 through M-3, M-5, M-7, FM-M-6, drift, and SET/SEN shared contracts.
Other concept clauses and implementation remain outside this review.

| Pass | Reviewed revision or change set | Findings and disposition | Concept lines after fixes | Result and next action |
| --- | --- | --- | --- | --- |
| 1 | Prior session; revision not recorded in the handover | 5 HIGH, 9 MEDIUM, 2 LOW; all fixed; none rejected | 169 | Pass 2 checked these fixes. |
| 2 | Fixes committed in `528aacd7c22` | 3 HIGH, 8 MEDIUM, 4 LOW; all fixed; none rejected | 172 | User stopped, then resumed; pass 3 checks these fixes. |
| 3 | `528aacd7c22` | 1 HIGH, 1 MEDIUM, 0 LOW; both fixed; none rejected | 172 | SEN retains existing interpolation and rounding; D-8 distinguishes shared-clock suppression from its clock-less fallback. Pass 4 checks both fixes and shared contracts. |
| 4 | Pass-3 fix diff against `528aacd7c22` | 0 HIGH, 0 MEDIUM, 0 LOW; no fixes | 172 | Fresh reviewer verifies the fixes and shared contracts. Scoped loop stops at zero findings. |

At the user's request, the concept status is `DRAFT (REVIEWED)` after pass 4.
Passing this scope does not approve the whole concept or SET/SEN.
Source review cannot prove runtime behavior. Runtime tests and terminal
checks remain unverified; document-only changes need no runtime baseline,
focused test, or final test suite. No deployment or durable-data change
belongs to this task.

Pass 3 fixes the SEN interpolation conflict before correcting D-8's source
inference. Both findings are accepted; none are rejected. Pass 4 finds no
further defect in the requested scope. The finding totals are 16, 15, 2,
and 0, so the trend rule does not change the review scope or stop condition.
STE-R1D is complete. SET/SEN review and approval remain STE-R1's work.

Document verification uses Python 3 `pathlib` and `re` to resolve all 16
local Markdown link paths in the concept, SEN, and this plan. It checks
DRAFT states, SEN's retained interpolation contract, and one motion review
record. The following whitespace check passes. These checks prove
document consistency only; runtime baseline, focused tests, and final suite
are skipped because application code and tests do not change in this task.

```bash
git diff --check -- docs/motion-concept.md \
  specs/2026-10-16-stream-effects-nameplate-spec.md \
  specs/2026-10-16-streaming-text-effects-plan.md
```

Pre-commit hygiene: skill changes are skipped because this document-only
review implements no API and stays within its authorized document scope.
Project memory is skipped because findings and decisions live in these
versioned documents. Feedback memory is skipped because this review adds no
lasting correction outside those contracts. User and reference memory are
skipped because this task adds no preference, role, or external pointer.
Concurrent SEC implementation and its plan edits remain outside this commit.

Verification environment: Python 3.11.13 on linux, 2026-10-16T02:41:20Z;
reviewed base `528aacd7c22` plus the pass-3 document fixes. Final tracking
edits record this evidence and change no reviewed contract.

## SET/SEN review record

The user requested this review-fix loop on 2026-10-16. Each pass uses a
fresh reviewer without conversation history and returns findings only. The
current session fixes HIGH, then MEDIUM, then LOW findings. The initial
allowance is ten passes; the trend rule in AGENTS.md can narrow later passes
to the last fix diff and shared contracts. No implementation is authorized.

Review covers SET-1, SET-2, SEN-1, their integration, and the cited BANNER,
CHROME, M-1 through M-3, M-5, M-7, and drift clauses in
`docs/motion-concept.md` v0.4. The concept stays DRAFT (REVIEWED); this task
does not change it. Source inspection cannot verify runtime acceptance.
Success requires no unresolved review findings or approval dependencies,
consistent criterion/evidence IDs, valid local links, and clean whitespace.

The user approves separate caller-complete and producer-exited states, the
one-slot publication bound, retained suspension for blocked iterators,
the bounded nameplate cache, and the stated benchmark targets, subject to
review fixes. The approval grants no implementation authority.

| Pass | Reviewed revision or change set | Findings and disposition | Spec lines (SET / SEN) | Result and next action |
| --- | --- | --- | --- | --- |
| 1 | `f48d6c70608` plus preserved unrelated worktree changes | 1 HIGH, 3 MEDIUM, 0 LOW; all fixed; none rejected | 211 / 136 reviewed; 237 / 143 after fixes | Add pre-teardown shutdown coordination, normal suspend-context exit, wrapper-owned acknowledgement, and revision-based benchmark samples. Pass 2 checks fixes and shared contracts. |
| 2 | Pass-1 document fix diff against `f48d6c70608`; unrelated changes excluded | 0 HIGH, 0 MEDIUM, 0 LOW; no fixes | 237 / 143 | Fresh reviewer verifies both specs and shared contracts. Loop ends at zero findings. User design approval closes both Open decisions sections; SET and SEN become APPROVED. |

Pass 1 accepts all four findings. The HIGH fix defines the HermesApp
pre-teardown barrier before MEDIUM fixes define suspend resume, wrapper
output lifetime, and benchmark sampling. The user-approved design choices
close both Open decisions sections; headers remain DRAFT until review ends.
The shutdown scope is graceful app exit, not forceful process termination.

Source evidence includes installed Textual `app.py` message-loop teardown
and `App.suspend`, HermesApp service teardown, IO's executor boundary, and
`app_utils._run_effect_sync` wrapper writes. Source review does not replace
mounted-app or real-terminal acceptance. Whitespace checks pass; runtime
baseline, focused tests, and final suite remain skipped for document-only
changes. No deployment or durable-data change belongs to this review.

Pass 2 finds no further defect. The finding totals are 4 and 0, so the
trend rule does not narrow this loop. No pass 3 starts. STE-R1 is complete;
SET and SEN are APPROVED, implementation stays not started, and every
runtime criterion stays unverified. `docs/motion-concept.md` remains
DRAFT (REVIEWED). Its D-6 and D-8 through D-10 describe existing drift;
this review adds no policy-gate, status-bar, startup-consumer, or shared-clock
changes. Those gaps stay outside the two bounded fixes.

Pre-commit hygiene: skill changes are skipped because this spec-only review
implements no API and permits only specs and their tracking plan. Project
memory is skipped because the source constraints, decisions, and gaps are
recorded in versioned documents. Feedback memory is skipped because no
lasting correction needs a separate owner. User and reference memories are
skipped because this task adds no role, preference, or external pointer.
No repository Markdown formatter is identified for these files. Unrelated
config, code, tests, skills, SEC evidence, and existing plan edits remain
outside this commit.

Final document verification: `2026-10-16T02:54:40Z`, Python 3.11.13
on linux, base `000ea216434` plus this review's document diff.
5 criterion/evidence pairs, 12 unique named tests, 20 local link paths,
internal review-file anchors, and whitespace checks pass.
The procedure uses Python `pathlib` and `re`, then
`git diff --check --` with the two child specs and this plan. Runtime baseline,
focused tests, final suite, mounted shutdown, real-terminal restoration,
and nameplate benchmarks are skipped because this task changes documents
only. Each runtime criterion remains explicitly unverified.

Concurrent SEC work was committed separately as `000ea216434` during this
review. Its changes remain intact. This commit contains only the two
reviewed specs and their SET/SEN tracking edits. The reviewed diff and
commit message contain no added credentials or personal data.

## SET/SEN implementation record

2026-10-16: current branch `dev`, clean starting worktree. Success criteria
remain in the two approved child specs. Baseline runs the SET command plus
rapid replay and the SEN command together; console evidence starts at
`/tmp/set-sen-baseline.log`. The full default suite is excluded because it
includes the prohibited whole TUI suite. No dependency or durable data
changes occur. STE-T2 is in progress; STE-T7 follows its functional checks.

Implementation checkpoint: SET uses explicit daemon threads for inline
producers because Textual can cancel a queued worker before its body starts;
that worker cannot acknowledge producer exit. The 100-cycle stop/unmount
check now passes. IO retains shielded executor ownership and the suspend
context until cleanup completes; mounted HermesApp shutdown passes. SEN's
four mounted checks pass individually. The 30-pair benchmark passes all 18
state/consumer cells, with one construction per revision (90% fewer at ten
consumers). The discarded diagnostic included Mock call-recording overhead;
the recorded benchmark uses matching lightweight counters. Evidence owners
are `stream-effects-verification/tte.md` and `nameplate.md`. Real PTY checks
and final bounded regression verification are in progress. This checkpoint
supersedes earlier source-only evidence for these checks.

SET verification checkpoint: the bounded run reports 376 passed / 12 failed,
with no skips. Nine failures match baseline. Three new exception-annotation
failures are corrected and pass focused checks; specificity also passes.
The full bounded set is not rerun a third time. PTY cancellation, replacement,
failure, cursor, input, and terminal flags pass both required sizes. STE-T2
is complete. Its child is IMPLEMENTED with passed scoped acceptance. SEA-3
and a finite deadline for arbitrary blocked third-party iterators remain
outside this result. Hygiene: SET skill/reference updates are recorded;
project, feedback, user, and reference memory writes are skipped because
versioned source/evidence owns all new facts and no new preference or
external pointer exists. Existing memory indexes need no synchronization.

SEN completion checkpoint: STE-T7 is complete, with both criteria passed.
All 18 benchmark cells meet their separate P95 bounds; raw samples and
pre-change base are in `stream-effects-verification/nameplate-samples.json`.
The four named mounted checks pass individually and in the final bounded
run. The child is IMPLEMENTED with complete implementation and passed scoped
acceptance. SET commit: `b5efdf88aaa`; SEN uses commit subject
`perf(tui): reuse prepared nameplate frames across title rules`.
Both remain local on `dev`; no push runs. Skill and frame-scheduling
references are updated. Memory writes and mirror synchronization are skipped
because this task adds no fact outside the versioned owners. Handover is
updated. Next work remains STE-T4, then the dependency order above; combined
SEA-3 acceptance is still unverified. An unrelated read-body spec edit that
appears during this task remains outside both commits.


## Continuation checkpoint for compaction

**STE-T6 complete (2026-10-16).** Evidence is in [rendering.md](stream-effects-verification/rendering.md#ste-t6-compaction). Next: STE-T8.

**STE-T5 complete (2026-10-16).** The wiring, tests, and evidence are in
[archive.md](stream-effects-verification/archive.md). The rest of this
section is the pre-STE-T5 checkpoint and remains for history. Next: STE-T6
(compaction and paired benchmarks), then STE-T8. The renderer now has
`drop_prefix_tui`, so STE-T6's pre-change baseline must use the STE-T5
commit.

The user authorizes the full remaining plan and the full SEA-3 matrix on
2026-10-16. The user also permits the additional files needed for this plan,
waiving WR-004.6's 25-file read gate for this scope. Stay on `dev`; no push.
STE-T4 is committed as `c41ae30e7bc`. Four pre-existing thinking-widget
stub failures remain in its bounded set; four added failure IDs pass their
focused corrections. The exact evidence is in
[rendering.md](stream-effects-verification/rendering.md).

STE-T5 has a clean 127-case baseline, including transcript integration,
stream wiring, and timer/pacer lifecycle. The new untracked
`hermes_cli/tui/transcript/presentation.py` is only a draft. No runtime file
imports it yet. It has no tests and calls the not-yet-added
`StreamEffectRenderer.drop_prefix_tui`. Do not claim archive implementation.

Resume by checking the draft against SEA-1/SEA-2 and wiring these owners:
`services/transcript.py:next_display` must admit committed raw source through
the controller, including complete lines parsed before delivery;
`transcript/window.py` must gate replacement revisions before dropping old
views and reconcile preview coverage in `_paint_tail`, its only writer.
Use `PREVIEW_CONSUMED_RANGES` and raw UTF-8 offsets, not text-prefix matching.
Add the archive tests named by the approved child. Preserve immediate
capture, reasoning behavior, copy ownership, tool order, ledger charges,
and session/generation checks.

Audit draft gaps before wiring: promoted-source records need bounded
lifetime; a new-source allocation failure must release its input adapter;
all promoted/closed sources must release the group without stopping another
active source; view coverage must remove source mappings without replay;
policy/hidden/scroll/abort/flush cleanup needs real mounted checks. The
current draft's complete-line preview handoff and close promotion still
need implementation. It is a starting point, not accepted design evidence.

STE-T6 still owns active-cluster/style compaction and same-host paired
benchmarks. `STREAM_EFFECT_POLICY` already declares the bound, but STE-T4
does not enforce it. Keep a pre-change renderer baseline for the required
13-effect matrix and use real elapsed settlement on the new renderer.
STE-T8 remains wholly unverified. Its 104 cells require three paired
60-second runs per cell, at least 10 hours 24 minutes before setup, idle
checks, and short-label comparisons. The user explicitly chooses the full
matrix. No matrix process or server is running at this checkpoint. The draft helper
passes Python compilation only; whitespace checks pass. This checkpoint
updates the plan and handover; runtime acceptance, new skill facts, memory
writes, and archival remain open or skipped for the reasons above. The
checkpoint documentation commit uses subject
`docs(specs): save stream effects continuation checkpoint`.

No unrelated files remain dirty after concurrent read-file work commits.
Recheck `git status`; do not alter other work. Temporary focused logs and
migration scripts remain under `/tmp/ste-*`. The next implementation must
update this plan, the handover, evidence, and canonical TUI skill references.
Memory writes remain skipped because versioned owners contain the facts.
