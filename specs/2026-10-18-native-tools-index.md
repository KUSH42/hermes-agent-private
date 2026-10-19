# Native tools — Spec set and execution index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Updated:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owner:** [Native tools concept v0.6](../docs/native-tools-concept.md)

## Purpose and scope

This set covers the full native-tools concept: its registry and adoption gaps,
existing consumer migration, and all 15 tool candidates. The candidate review
found no remaining documentation issues after two corrections; it did not verify
runtime behavior. These specs turn adoption questions into bounded work and
record decisions that still prevent approval.

The set contains eleven primary children because installation, shared
execution, measurement, consumer migration, and optional tool families have different
owners and recovery paths. Candidate evaluation is not mandatory adoption. A
rejected or blocked tool remains accounted for; it cannot become a runtime
backend without a separately approved consumer and capability mapping.

This index owns links, coverage, and task order. Each child owns its changes,
acceptance criteria, and evidence. The approved concept remains the shared
contract owner. NT-CONCEPT-1 records its completed review. No production code
or tests are written. Gateway
support and unrelated TUI work remain outside this set. THQ remains under its
existing owner; this set neither changes its status nor proves its runtime
acceptance.

## Implementation review follow-up

The [2026-10-18 implementation review](2026-10-18-native-tools-review.md)
records three HIGH and five MEDIUM issues against the registry and installer.
Its two repair children own the proposed changes and execution tasks. Existing
targeted checks pass, but do not cover those failures. Historical acceptance
records remain evidence for their original tested cases; repair acceptance is
unverified. The review does not authorize implementation or change concept
approval. Pending consumer migrations remain under their existing children.

## Children and coverage

Each issue or candidate has one primary change owner below. References to shared
registry, bench, and theme contracts do not transfer that ownership.

| Concept clauses, gaps, or candidates | Child owner | Bounded outcome |
| --- | --- | --- |
| NT-I1, NT-I2, NT-I6, NT-I7; NT-F1, NT-F2, NT-F3 | [Registry, execution, and settings](2026-10-18-native-tools-registry-spec.md) | Shared execution, fallback, plane identity, and worker boundary |
| NT-I8, NT-I10; NT-F6, NT-F7; NT-D5 | [Pinned installation and platform support](2026-10-18-native-tools-install-spec.md) | Pins, supported assets, atomic installs, report-only Tirith gap |
| NT-I9; non-parity walk; stale scratch benchmark | [Parity, timing, and adoption evidence](2026-10-18-native-tools-bench-spec.md) | Reproducible capability and fixed-action plan timing, eligibility, and candidate evidence schema |
| FILE_LIST and FUZZY_FILTER (host plane); NT-I5 | [Search, completion, and fuzzy migration](2026-10-18-native-tools-search-spec.md) | Host search/completion migration and fuzzy decisions |
| CLIPBOARD_WRITE, CLIPBOARD_READ; xclip timeout scenario | [Clipboard backend consolidation](2026-10-18-native-tools-clipboard-spec.md) | Linux probe consolidation and existing clipboard result contracts |
| DIFF_STYLE shared types; NT-I3, NT-I4, NT-I11 | [Theme bridge and validated diff styles](2026-10-18-native-tools-styling-spec.md) | Opaque theme export, source-line parity, escape validation |
| DIFF_STYLE adoption; NT-F4, NT-F5 | [Delta styling with Textual interaction](2026-10-20-delta-diff-integration-spec.md) | Backend adapters, in-place foreground styles, worker publication, reference fallback |
| PICKER; interactive fzf; mdcat, mdless, Glow, less, moor, lf, Yazi, mdpick | [Interactive viewers and selection evaluation](2026-10-18-native-tools-interactive-spec.md) | Screen handoff and identity-safe selection evaluation |
| lsd, eza, Chafa | [Directory and image preview evaluation](2026-10-18-native-tools-previews-spec.md) | Human listings and bounded terminal image evaluation |
| Asciidoctor, Pandoc | [Document conversion evaluation](2026-10-18-native-tools-export-spec.md) | Explicit conversion formats and safe output evaluation |
| jq, mikefarah/yq | [Structured data tool evaluation](2026-10-18-native-tools-structured-spec.md) | Read-only extraction and semantic comparison |

The capability table is covered except one environment-plane gap: search
owns FILE_LIST and FUZZY_FILTER on the host plane. CONTENT_SEARCH, FILE_LIST on the environment
plane, and the agent `search_files` migration have no owner yet; they wait for an environment executor that claims
bounded cleanup (see the search spec's scope). Clipboard owns
CLIPBOARD_WRITE and CLIPBOARD_READ; styling owns shared style validation;
the delta child owns DIFF_STYLE consumer adoption. Interactive evaluation
owns PICKER adoption checks. The bench owner supplies candidate evidence to every evaluation family. All NT-I1..NT-I11,
NT-F1..NT-F7, and NT-D5 have an owner in this table. NT-D5 remains report-only
under the concept's existing user decision.

## Shared contract dependencies and approval gates

The registry child proposes the common execution API and limits. The bench child
owns normalization, report schema, and eligibility. The install child owns the
manifest schema. Consumers import or cite those owners rather than copying their
definitions.

The current concepts retain authority. Read `docs/concept.md` renderer purity
and concurrency clauses, `docs/renderers-concept.md` lifecycle and swap
contracts, and `docs/composer-concept.md` ASSIST ownership before relevant
implementation. The palette owner records the user-approved SYN-N1 mapping;
the styling child owns its cache contract. Candidate families record required
capability mappings; their recommendations do not amend the concepts.

Approval blockers are owned in the children, including the environment argv
adapter, fzf spans and failure semantics, file ignore parity, exact pin and
platform evidence and concrete candidate consumers. Resolve
those decisions before approving affected specs. Drafting starts no review loop,
and approval alone permits no implementation.

## Execution plan

The following table is the only execution task list for this set. Tasks stay
pending for implementation until the concept and affected specs are approved
and the user gives an explicit implementation instruction. Review tasks can
proceed under the user's review instruction. Candidate verification tasks
evaluate proposals; they do not authorize installing a candidate for product use.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-CONCEPT-1 | [Concept review and change control](../docs/native-tools-concept.md#review-and-change-control) | None | Review the full concept and resolve shared-contract findings. | complete | Fresh review passes report zero remaining HIGH, MEDIUM, and LOW findings; document checks pass. | User requests the full concept review loop on 2026-10-18. Five passes end with zero findings; concept v0.6 is APPROVED. Document checks pass. The bench child remains DRAFT with NT-B-AC4 unverified. Implementation and runtime acceptance remain outside scope. |
| NT-REGISTRY-1 | [Registry, execution, and settings](2026-10-18-native-tools-registry-spec.md#open-decisions) | None | Resolve this child's decisions and approve its exact proposal. | complete | Review decisions and source owners; no unresolved behavior or ownership. | Three passes end with zero findings. User approves NT-I2 clarification on 2026-10-18; concept v0.5 records it and this child is APPROVED. Overall concept approval and real adapter acceptance remain implementation/migration prerequisites. See the [review record](2026-10-18-native-tools-registry-spec.md#review-record). |
| NT-REGISTRY-2 | [NT-R acceptance](2026-10-18-native-tools-registry-spec.md#acceptance-criteria) | NT-REGISTRY-1 | Implement the approved core scope, or run the approved candidate evaluation. | complete | Run every child criterion; record each passing, failed, or unverified result. | Implemented under user authorization on 2026-10-18. All 24 registry cases pass; all three shared-boundary criteria pass. Baseline/final broad comparison has no new failure identities, with existing failures and skips retained. [Evidence](native-tools-verification/registry/report.md). Real environment adapters and consumer migration remain separate prerequisites. |
| NT-INSTALL-1 | [Pinned installation and platform support](2026-10-18-native-tools-install-spec.md#open-decisions) | NT-REGISTRY-1 | Resolve this child's decisions and approve its exact proposal. | complete | Review decisions and source owners; no unresolved behavior or ownership. | Three fresh passes end with zero findings; this child is APPROVED. Linux x86_64 core assets and checksums are verified; runtime acceptance remains unverified. See the [review record](2026-10-18-native-tools-install-spec.md#review-record). |
| NT-INSTALL-2 | [NT-IN acceptance](2026-10-18-native-tools-install-spec.md#acceptance-criteria) | NT-INSTALL-1, NT-REGISTRY-2 | Implement validated pins, bounded staging, locked publication/reconciliation, recovery, and CLI integration in that order. | blocked | Run every child criterion; record each passing, failed, or unverified result. | Implementation is complete; all four installer criteria pass, with 105 targeted cases and real host checks. Overall acceptance remains partial. The three schema expectations are fixed and pass against committed and working schema versions. Two vision broad-context failures remain unverified despite isolated passes. See the [handover](2026-10-18-native-tools-handover.md) before another authorized broad run. [Evidence](native-tools-verification/install/report.md). |
| NT-BENCH-1 | [Parity, timing, and adoption evidence](2026-10-18-native-tools-bench-spec.md#open-decisions) | NT-REGISTRY-1 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-BENCH-2 | [NT-B acceptance](2026-10-18-native-tools-bench-spec.md#acceptance-criteria) | NT-BENCH-1, NT-REGISTRY-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-SEARCH-1 | [Search, completion, and fuzzy migration](2026-10-18-native-tools-search-spec.md#decisions) | NT-REGISTRY-2, NT-BENCH-2 | Resolve this child's decisions and approve its exact proposal. | blocked | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT. The user stopped the review loop on 2026-10-19 after four passes (13, 17, 13, 15 findings). All findings are fixed; no reviewer has checked the pass-4 fixes. Open: whether `timeout` and `output_limit` demote a backend (registry-spec decision; conflicts with NT-I1). |
| NT-SEARCH-2 | [NT-S acceptance](2026-10-18-native-tools-search-spec.md#acceptance-criteria) | NT-SEARCH-1, NT-REGISTRY-2, NT-BENCH-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-CLIPBOARD-1 | [Clipboard backend consolidation](2026-10-18-native-tools-clipboard-spec.md#open-decisions) | NT-REGISTRY-2 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-CLIPBOARD-2 | [NT-C acceptance](2026-10-18-native-tools-clipboard-spec.md#acceptance-criteria) | NT-CLIPBOARD-1, NT-REGISTRY-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-STYLING-1 | [Native theme bridge and diff colors](2026-10-18-native-tools-styling-spec.md#open-decisions) | NT-REGISTRY-2, NT-BENCH-2 | Resolve this child's decisions and approve its exact proposal. | complete | Review decisions and source owners; no unresolved behavior or ownership. | User approves palette direction and cache compiler on 2026-10-20. Pass 7 reviews SYN-N1 and the exact cache contract with zero findings; the styling child is APPROVED. An isolated bat/delta probe passes. Managed releases, isolated registry environments, bench eligibility, and application acceptance remain implementation gates. |
| NT-STYLING-2 | [NT-T acceptance](2026-10-18-native-tools-styling-spec.md#acceptance-criteria) | NT-STYLING-1, NT-REGISTRY-2, NT-BENCH-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-DELTA-1 | [Delta open decisions](2026-10-20-delta-diff-integration-spec.md#open-decisions) | NT-STYLING-1 | Resolve executor environment amendment and exact binary evidence; review the integration child. | pending | No unresolved behavior, version, or shared API ownership. | DRAFT; draft the executor amendment, verify delta flags, and request review. |
| NT-DELTA-2 | DDI-1-AC1, DDI-1-AC2 in [delta child](2026-10-20-delta-diff-integration-spec.md#acceptance-criteria) | NT-DELTA-1, NT-STYLING-2, NT-REGISTRY-2, NT-BENCH-2 | Register reference and delta adapters through the existing executor. | pending | Proposed adapter tests prove whole-diff jobs, isolated options, fallback, and cleanup. | Not authorized or run; implemented registry repair must remain applicable. |
| NT-DELTA-3 | DDI-2-AC1, DDI-2-AC2 in [delta child](2026-10-20-delta-diff-integration-spec.md#ddi-2--apply-validated-colors-without-replacing-widgets) | NT-DELTA-2 | Apply native foregrounds by source index to both renderer paths. | pending | Text, widgets, focus, raw copy, and existing emphasis remain equal. | Not authorized or run; preserve existing reference limitations. |
| NT-DELTA-4 | DDI-3-AC1 in [delta child](2026-10-20-delta-diff-integration-spec.md#ddi-3--publish-styles-through-the-existing-completion-lifecycle) | NT-DELTA-3 | Schedule worker styling and reject stale completion results. | pending | Gated lifecycle tests prove reference-first rendering and event-loop publication. | Not authorized or run; no subprocess from renderer builds. |
| NT-DELTA-5 | DDI-3-AC2 and all [delta criteria](2026-10-20-delta-diff-integration-spec.md#verification-evidence) | NT-DELTA-4 | Run cross-spec regression and real Textual terminal acceptance. | pending | Every criterion has passing evidence, or its explicit unresolved result. | No runtime evidence; use the existing targeted test mapping and resource controls. |
| NT-INTERACTIVE-1 | [Interactive viewers and selection evaluation](2026-10-18-native-tools-interactive-spec.md#open-decisions) | NT-REGISTRY-2, NT-INSTALL-2, NT-BENCH-2 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-INTERACTIVE-2 | [NT-V acceptance](2026-10-18-native-tools-interactive-spec.md#acceptance-criteria) | NT-INTERACTIVE-1, NT-REGISTRY-2, NT-INSTALL-2, NT-BENCH-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-PREVIEWS-1 | [Directory and image preview evaluation](2026-10-18-native-tools-previews-spec.md#open-decisions) | NT-REGISTRY-2, NT-BENCH-2, NT-STYLING-2 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-PREVIEWS-2 | [NT-P acceptance](2026-10-18-native-tools-previews-spec.md#acceptance-criteria) | NT-PREVIEWS-1, NT-REGISTRY-2, NT-BENCH-2, NT-STYLING-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-EXPORT-1 | [Document conversion evaluation](2026-10-18-native-tools-export-spec.md#open-decisions) | NT-INSTALL-2, NT-BENCH-2 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-EXPORT-2 | [NT-E acceptance](2026-10-18-native-tools-export-spec.md#acceptance-criteria) | NT-EXPORT-1, NT-INSTALL-2, NT-BENCH-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |
| NT-STRUCTURED-1 | [Structured data tool evaluation](2026-10-18-native-tools-structured-spec.md#open-decisions) | NT-REGISTRY-2, NT-INSTALL-2, NT-BENCH-2 | Resolve this child's decisions and approve its exact proposal. | pending | Review decisions and source owners; no unresolved behavior or ownership. | DRAFT; resolve child blockers and obtain review. |
| NT-STRUCTURED-2 | [NT-J acceptance](2026-10-18-native-tools-structured-spec.md#acceptance-criteria) | NT-STRUCTURED-1, NT-REGISTRY-2, NT-INSTALL-2, NT-BENCH-2 | Implement the approved core scope, or run the approved candidate evaluation. | pending | Run every child criterion; record each passing, failed, or unverified result. | Not authorized or run; obtain explicit implementation instruction after approval. |

Implement registry before consumers. Installation and bench can then proceed
independently. Migrate search and clipboard separately. Enable styling only
after its palette dependency passes. Then implement delta adapters, renderer
span projection, and worker publication in that order. The delta child records
the missing executor environment API as an approval blocker. Evaluate
interactive tools and the three other candidate families after their shared evidence owners are available. If
evidence changes order, update this table and record the reason.

## Integration checks

Use one cross-spec acceptance pass after the child checks. Exercise a host with
missing native tools, a container with a different PATH, a failing xclip, a
stale bench report, and a skin change during native diff work. Verify each
outcome against its child criterion; this index introduces no duplicate
requirements. For selected interactive candidates, include real PTY exit,
signal, resize, focus, and draft-preservation checks. Never use the inherited
Ink launcher as Textual evidence.

Check rollout and recovery for each durable artifact: managed binaries, bench
reports, and generated theme caches. Candidate evaluation does not claim
production readiness or authorize a rollout.

## Drafting evidence and limits

Source inspection uses the revision in the header. The worktree contains
unrelated source and test changes; this set does not certify them. Document
checks must verify links, unique IDs, criterion/evidence coverage, child
headers, candidate coverage, and task dependencies before commit. No acceptance
criterion passes from document checks alone.

Draft checks on 2026-10-18 pass for `c4357276ebf` in this Linux checkout.
`git diff --check` and Python document checks verify 11 DRAFT documents,
30 unique criterion/evidence pairs, 20 acyclic tasks, all 15 candidates,
local links, catalog entries, and 19 existing regression-test targets.
No runtime check runs. These checks cover document structure; they do not
prove behavioral correctness. Changed links, IDs, or dependencies require
renewal. This evidence note changes none of those checked fields.

NT-REGISTRY-2 is complete; its shared-boundary acceptance passes. Other
implementation tasks remain pending; their runtime acceptance remains unverified. No full or targeted runtime suite runs for this documentation-only
change. A later implementer must record the baseline and final checks under
AGENTS.md, use scripts/run_tests.sh, and follow targeted TUI mappings. Skill and
memory changes are skipped unless drafting reveals durable facts absent from
these tracked documents and history.

## Delta drafting update — 2026-10-20

The user selects delta styling within the existing Textual renderer. The theme
child now owns shared theme data and validation; the new delta child owns
consumer integration. This split separates theme review from asynchronous UI
publication. No delta fork or standalone pager is proposed. No concept changes,
review loop, production edits, or runtime acceptance occur during drafting.

Historical set checks above do not cover the new child, changed NT-T criteria,
or new task dependencies. The document checks below cover this update. Implementation
requires the palette owner's amendment, an executor environment amendment,
exact delta evidence, child review, and explicit implementation authorization.
The source anchor for this update is `608a07cee4975ff68d45f81e125375defb4d0ac2`.
The existing concept review is complete; neither child inherits that approval.

Document checks pass on 2026-10-20 against the source anchor plus these draft
changes. `git diff --check` and Python structural checks verify local file and
heading targets, nine unique criterion/evidence pairs, DRAFT headers,
26 unique acyclic central tasks, and the existing regression-test paths.
The catalog check covers the changed delta/styling entries only. Runtime
baseline, focused, final, benchmark, and PTY checks are skipped because this
task changes documentation only. All nine runtime criteria remain unverified.
No review pass runs. Skill and memory hygiene steps are skipped: reusable
contracts and decisions are in these tracked specs, with no separate lasting
correction, user fact, or external pointer to store.

## Change control

Keep this index DRAFT until review resolves the applicable child blockers.
Reviewing this set does not approve the parent concept by implication. Any
changed requirement belongs in its child; update links and task relationships
here. Preserve acceptance IDs when wording changes.
