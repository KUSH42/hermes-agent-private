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

The following findings concern workflow structure. They do not authorize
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

## Remaining project work

The [completion plan](../../specs/tool-placement-completion-plan.md) remains
the owner of the implementation backlog. This report adds no competing task
list. The existing plan records these unfinished groups:

- P1/P2: generation identity and response lifecycle contracts remain DRAFT.
  The shared identity concept also remains DRAFT. Review requires a new user
  request; implementation requires approval and explicit authorization.
- P3/P4: archive-only removal and tool display cleanup remain open.
- P5: test contract reconciliation needs current failure identities and
  dispositions. Historical overlapping failure counts must not be summed.
- A1–A9: streaming integrity, page-mount performance, width floors, output
  copy, and composer work remain subject to their existing owner decisions.

The plan's [final acceptance section](../../specs/tool-placement-completion-plan.md#final-acceptance-and-completion)
already names real startup, provider, terminal, native-application, composer,
and test-disposition checks. The missing result is passing evidence for those
checks, not another acceptance document. Tool-subsystem closure also requires
the 14-day observation period owned by
[AGENTS.md](../../AGENTS.md#tool-block-definition-of-done).

## Changes and verification

The global instructions at `~/.codex/AGENTS.md`, “Execution plans and
verification,” now require durable tasks, owner links, progress, blockers,
revision-specific evidence, and explicit acceptance dispositions. Rule 4
keeps work order adaptable to evidence. The global rules permit execution
sections inside existing specs and avoid duplicate task lists.

This task adds this assessment and links it from the current handover.
Project templates, workflow guides, CI, concepts, specs, and code remain
unchanged. Follow-up work starts with WF-1/WF-2, then WF-3/WF-4. WF-5 uses
the agreed task format. Existing implementation order stays with its owner.

Static verification covers local links, whitespace, and the scope of both
commits. Baseline, single-test, full-suite, build, and live acceptance runs
are skipped because this task changes instructions and documentation only.
Skill changes are skipped because no applicable user-authored skill gains
new domain knowledge. Memory changes are skipped because the findings and
decisions are recorded in tracked documents. Workstream archival is skipped
because the assessment leaves implementation work open. No push runs.
