# Agentic workflow assessment

The project has concepts, change specs, execution inventories, and verification
tools. The missing connection is consistent task tracking through acceptance
evidence. A new project-wide `tasks.md` would duplicate existing owners.

Assessment date: 2026-10-15. Source revision:
`5fc752c80a4269e7d3eb0d1905ae565f9ce482d3` on `dev`.
The assessment checks documents, plan structure, and CI definitions. Runtime
behavior, current test results, hosted branch protection, and deployed
permissions remain unverified. Historical results below are owner claims.

## Responsibilities and existing owners

Execution and verification have separate responsibilities within the third
component. Written rules describe boundaries; executable tools enforce them.

| Responsibility | Existing owner | Assessment |
| --- | --- | --- |
| Shared vocabulary and invariants | Concept map in [AGENTS.md](../../AGENTS.md#concept-docs) | Present; this assessment does not review concept behavior. |
| Change contract and acceptance | [Spec template](../spec-template.md) and individual specs | Present; criteria include methods, environments, and evidence locations. |
| Cross-spec order and open work | [Completion plan](../../specs/tool-placement-completion-plan.md) | Present; P1–P5, A1–A9, dependencies, and final acceptance already have owners. |
| Current workstream entry point | [Handover](../../.handoff/HANDOVER.md) | Present; review loops remain stopped and animation-worker work remains deferred. |
| Rules and executable checks | [Project rules](../../AGENTS.md#testing), [test wrapper](../../scripts/run_tests.sh), and CI workflows | Present; coverage and local/CI command differences remain below. |

## Missing connections

The following findings record the initial assessment. The follow-up section
below owns their current disposition. The findings do not authorize
implementation, spec review loops, or changes to shared concept contracts.

| ID | Evidence | Missing connection and recommended next action |
| --- | --- | --- |
| WF-1 | [Template implementation order](../spec-template.md#implementation-order) lists issue order. The completion plan tracks broader gaps. Neither provides a standard task row with progress and evidence. | Extend the existing template with task ID, owning criterion, dependency, bounded change, state, verification command or procedure, expected result, blocker, and evidence link. Keep one execution list per scope. Use a separate plan only for independently tracked work. |
| WF-2 | [Workflow guide](../spec-workflow.md#what-exists-today) names the removed outer template. [Development reference](../README.md) and [catalog](../spec-catalog.md) still describe outer spec paths. | Reconcile navigation with tracked `specs/` and `docs/spec-template.md`. The latest project instructions own these locations. Refresh discovery links before another session follows obsolete owners. |
| WF-3 | [General tests](../../.github/workflows/tests.yml) target `main`. [TUI invariants](../../.github/workflows/tui-invariants.yml) target `main` and `feat/textual-migration`. The current branch is `dev`. | These workflows do not run on pushes to `dev` or pull requests targeting `dev`. Confirm the intended integration branch, then align triggers and required hosted checks. Hosted settings were not inspected. |
| WF-4 | CI calls pytest directly. The wrapper fixes workers and environment, excludes integration/e2e tests, and defaults to collection that includes TUI tests. Project rules prohibit the complete TUI run. | Define explicit supported verification scopes and align CI with the canonical local runner or document intentional differences. Preserve the targeted TUI policy. State which integration, end-to-end, terminal, and native-application checks each scope excludes. |
| WF-5 | The template requires evidence, but no spec-to-task-to-evidence checker was identified in the inspected scripts, tests, or CI definitions. | Begin with a small evidence table in the owning spec or plan. Link each criterion to its current result and tested revision. Consider deterministic link, ID, and status checks after the format is agreed. Such checks cannot prove runtime acceptance. |

The path conflict is already recorded in the handover. Git history dates
`AGENTS.md` to 2026-10-15 and `docs/spec-workflow.md` to 2026-10-08.
Follow the newer project instructions. The older guide and catalog need
cleanup; this assessment does not move or delete files.

## Template and navigation follow-up

The user authorizes the template and navigation work on 2026-10-15, including
a concept template. This table owns the follow-up tasks. Existing concept
contracts, review allowances, and implementation order keep their owners.

| Task | Finding | Dependency | Bounded change | State | Verification and expected result | Evidence or blocker |
| --- | --- | --- | --- | --- | --- | --- |
| WF-T1 | WF-1 | None | Add a concept template and spec task/evidence sections; link project rules to the templates. | complete | Check that concepts cover shared contracts and specs link tasks to acceptance criteria and evidence. | [Follow-up evidence](#follow-up-evidence); no blocker. |
| WF-T2 | WF-2 | WF-T1 | Repair tracked discovery paths and refresh catalog metadata. | complete | Resolve every local link in the edited guides and catalog; account for historical files outside the repository. | [Follow-up evidence](#follow-up-evidence); unresolved historical names retain no external links. |
| WF-T3 | WF-1, WF-2, WF-5 | WF-T1, WF-T2 | Update the handover and record static verification. | complete | Verify metadata, links, whitespace, and commit scope; preserve stopped review loops. | [Follow-up evidence](#follow-up-evidence); CI alignment and runtime acceptance remain open. |

### Follow-up evidence

The follow-up checks revision `8bc2a3995bb` plus the eleven documentation
changes in this commit. All created and changed files stay inside the
repository. No global file, external memory file, runtime code, CI workflow,
or existing concept contract changes in this follow-up.

| Check | Procedure and expected result | Result |
| --- | --- | --- |
| Template structure | Read the concept sections against the vocabulary, lifecycle, invariant, and ownership patterns in `docs/tool-call-identity-concept.md`, IC-V, IC-O, IC-L, and IC-D. Check that the spec task row names a criterion and its evidence row names a tested revision and environment. | Passed; the templates define separate responsibilities and preserve approval gates. |
| Local targets | Parse inline Markdown links in all eleven changed files, URL-decode each path, and resolve it relative to its source. Require every local target and heading fragment to exist within the repository. | Passed; 1,050 local links resolve, including 20 heading fragments. |
| Catalog metadata | Compare catalog paths with `git ls-files` Markdown paths in `specs/`. Compare each status with the first matching header from `rg`. | Passed; 948 tracked files, 186 missing headers, and ten unmatched historical names remain explicit. Same-basename files retain separate paths. |
| Scope and whitespace | Run `git diff --check` and inspect the staged paths and added text. | Passed; only eleven repository Markdown files change. |

WF-1 and WF-2 are resolved for the inspected templates and discovery pages.
WF-5 now has a manual task/evidence format; an automated checker remains
open. WF-3/WF-4 and runtime acceptance remain open. This follow-up starts no
review loop and approves no existing draft. Find its local commit with
subject `docs(repo): add concept and execution templates with tracked links`.

Baseline, single-test, full-suite, build, and live acceptance runs are skipped
because the follow-up changes Markdown only. Skill writes are skipped because
no applicable user-authored skill qualifies. Memory writes are skipped
because the findings are recorded in tracked documents. Workstream archival
is skipped because CI and acceptance work remain open. No push runs.

## Template and workflow review

The user requests a review-fix loop on 2026-10-15 for the concept template,
spec template, and workflow guidance added in `4276f1ee5e6`. This review
includes the commit's navigation and evidence claims. Existing concept
contracts, runtime code, tests, and CI configuration remain outside scope.
Other workstreams retain their stopped or deferred review states.

The review has three acceptance criteria:

- R-AC1: A fresh reviewer reports zero remaining issues across the reviewed
  documents. Stop after ten passes if issues remain.
- R-AC2: Local links and catalog metadata pass static checks after fixes.
- R-AC3: The report and handover state results, skipped checks, and open work.

The following table owns execution for this review.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| R-T1 | R-AC1 | None | Run fresh review passes and fix findings in severity order. | complete | Fresh reviewer reports zero issues within ten passes. | Pass 2 reports zero issues; see the pass table below. |
| R-T2 | R-AC2 | R-T1 | Check links, catalog metadata, and whitespace after fixes. | complete | Resolve local targets and compare catalog paths and headers with tracked sources. | Post-fix checks pass; see review verification below. |
| R-T3 | R-AC3 | R-T2 | Record final results and update the handover. | complete | Review the diff for scope, evidence, and explicit skipped checks. | Report and handover record the result and remaining work. |

Initial verification checks `4276f1ee5e6` without worktree changes on Linux
using Python 3, `rg`, and Git. Inline-link checks resolve all 1,050 local
links and 20 heading fragments in the original eleven changed files.
Catalog comparison finds 948 tracked paths, 186 missing status headers,
and ten unmatched historical names. No metadata mismatch exists.
`git diff --check` passes.

### Review passes

Each pass uses a fresh reviewer without earlier-pass context. The templates'
`DRAFT` headers are placeholders for new documents, not review status for
the templates themselves.

| Pass | Findings | Disposition | Remaining |
| --- | --- | --- | --- |
| 1 | 0 HIGH, 2 MEDIUM, 0 LOW | Fixed both MEDIUM findings in the spec template: define header acceptance aggregation, and reset behavioral amendments to approved or implemented specs. Reassess implementation progress and invalidate affected evidence. No findings rejected. | Both fixes receive fresh review in pass 2. |
| 2 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh reviewer checks current templates, guidance, navigation, and evidence claims. No findings rejected. | None; stop the loop. |

### Review verification

The tested revision is `4276f1ee5e6` plus the three-file Markdown diff in
`docs/spec-template.md`, this report, and `.handoff/HANDOVER.md`. The
environment is Linux with Python 3, `rg`, and Git. The review changes no
existing concept contract and approves no dependent spec. Template status
placeholders remain unchanged.

| Criterion | Result | Procedure and observed result |
| --- | --- | --- |
| R-AC1 | passed | Fresh pass 2 reports zero issues after the two pass 1 fixes. |
| R-AC2 | passed | Parse inline Markdown links across the original eleven files; URL-decode paths and resolve targets and heading fragments. All 1,052 local links and 22 fragments resolve. Compare catalog rows against `git ls-files specs` and the first status header from `rg`: all 948 paths and statuses match, with 186 missing headers and ten unmatched historical names. `git diff --check` passes. |
| R-AC3 | passed | Inspect the three-file diff: findings, review scope, handover result, and skipped checks are explicit. No runtime or CI files change. |

Baseline, single-test, full-suite, build, live acceptance, and runtime checks
are skipped because only Markdown changes. No test is added or changed.
`npm run format` is skipped because the repository defines no format script.
Skill updates are skipped because no applicable user-authored skill gains
reusable domain knowledge. Memory updates are skipped because the findings
and decisions are recorded here and in Git. Archival is skipped because
WF-3/WF-4, the automated evidence checker, and runtime acceptance remain open.
Rollout, recovery, and operational checks do not apply to these documentation
changes. The fixes remain local; no push runs. The commit subject is
`docs(repo): clarify template acceptance and amendment rules`.

## Remaining project work

The [completion plan](../../specs/tool-placement-completion-plan.md) remains
the owner of the implementation backlog. This report adds no competing task
list. The existing plan records these unfinished groups:

- P1/P2: generation identity and response lifecycle contracts remain DRAFT.
  The shared identity concept is APPROVED at `5be9a33ef48`; its review log
  owns the results. Its ownership reconciliation maps shared rules to the
  concept and concrete changes to specs; runtime integration stays
  unverified. Further spec review requires a new user request;
  implementation requires approval and explicit authorization.
- P3/P4: archive-only removal and tool display cleanup remain open.
- P5: test contract reconciliation needs current failure identities and
  dispositions. Historical overlapping failure counts must not be summed.
- A1–A9: streaming integrity, page-mount performance, width floors, output
  copy, and composer work remain subject to their existing owner decisions.

The plan's [final acceptance section](../../specs/archive/tool-placement-completion-records.md#final-acceptance-and-completion)
already names real startup, provider, terminal, native-application, composer,
and test-disposition checks. The missing result is passing evidence for those
checks, not another acceptance document. Tool-subsystem closure also requires
the 14-day observation period owned by
[AGENTS.md](../../AGENTS.md#tool-block-definition-of-done).

## Initial assessment changes and verification

The global instructions at `~/.codex/AGENTS.md`, “Execution plans and
verification,” now require durable tasks, owner links, progress, blockers,
revision-specific evidence, and explicit acceptance dispositions. Rule 4
keeps work order adaptable to evidence. The global rules permit execution
sections inside existing specs and avoid duplicate task lists.

The initial task adds this assessment and links it from the current handover.
That commit leaves project templates, workflow guides, CI, concepts, specs,
and code unchanged. Its recommended follow-up starts with WF-1/WF-2, then
WF-3/WF-4. The follow-up section above owns current completion results.
Existing implementation order stays with its owner.

Static verification covers local links, whitespace, and the scope of both
commits. Baseline, single-test, full-suite, build, and live acceptance runs
are skipped because this task changes instructions and documentation only.
Skill changes are skipped because no applicable user-authored skill gains
new domain knowledge. Memory changes are skipped because the findings and
decisions are recorded in tracked documents. Workstream archival is skipped
because the assessment leaves implementation work open. No push runs.
