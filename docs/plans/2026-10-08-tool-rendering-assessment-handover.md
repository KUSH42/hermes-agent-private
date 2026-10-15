# Handover: Textual tool-rendering assessment

Collect evidence about the entire custom tool-rendering pipeline and visual
style. Compare the current implementation with the concept before proposing
an overhaul. The first deliverable is an assessment, not implementation.

Date: 2026-10-08. Repository: `~/.hermes/hermes-agent`.
Starting branch: `feat/textual-migration`.
Documentation setup commit: `442f56408ae`.

## User intent and scope

The user wants reference docs that make future Hermes development easier.
The first subsystem is the entire custom tool-rendering pipeline and visual
style. The user is open to overhauling the concept if evidence supports it.
No specific redesign is approved.

Textual is the only supported TUI. Ink is prohibited. The user explicitly
confirmed that requirement on 2026-10-08. Read the corrected `AGENTS.md`.
Existing Ink files and upstream launcher descriptions do not override it.

The earlier guide suggests starting with envelope rendering. The conversation
then broadens the starting point to a whole-system assessment. Treat the
existing envelope draft as one evidence input, not the assessment boundary.

## Model and effort

Use the following task-specific recommendations. Do not infer authorization
to spawn agents or change the current session's model.

| Work | Model and effort |
| --- | --- |
| Find documents, map owners and callers, collect existing test evidence | Sol Medium |
| Trace difficult lifecycle, registry, swap, or layout behavior | Sol High |
| Choose architecture and draft or redraft the concept | Astra High |

Start with Sol Medium. Collect enough evidence for design decisions. Reserve
Astra High for the later synthesis and drafting stage. No subagents are
authorized by this handover.

## Completed work and verification limits

Commit `442f56408ae` adds the following reference entry points.

- [Development index](../README.md).
- [Tool-rendering guide](../tool-rendering.md).
- [Spec workflow](../spec-workflow.md).
- [Spec catalog](../spec-catalog.md).

The catalog contains 659 top-level spec candidates under `~/.hermes`.
Forty-seven candidates lack a matching status header. Groups use filename
terms; statuses are copied source claims. The catalog is not an approval
register or proof of current behavior.

The setup checked 705 local link targets and whitespace. Runtime tests,
visual captures, and a complete concept-to-code audit were not performed.
The previous session read the concept's opening sections and the full renderer
contract. Do not assume that the whole concept was reviewed.

No adapted TOD-DL template was identified in the inspected locations.
[The tracked spec template](../spec-template.md) is now the template named in
`AGENTS.md`; the outer copy is removed after relocation.
TOD-DL's grouped contract library and dated evidence structure informed the
new references. The origin or existence of another adapted template remains
unverified.

At handover creation, the following files contain pre-existing user changes:
`agent/chat_completion_helpers.py`, `agent/conversation_loop.py`, and `cli.py`.
Recheck git status. Preserve those changes and exclude them from task commits.
If an assessment reads modified code, identify that fact in the evidence.

## Starting references

Read instructions and contracts before tracing source. Use the guide's source
map to limit further reads.

1. Read [AGENTS.md](../../AGENTS.md) and applicable nearer instruction files.
2. Read [the tool block concept](../concept.md) in full.
3. Read [the renderer contract](../renderers-concept.md).
4. Read [the tool-rendering guide](../tool-rendering.md).
5. Read [the spec workflow](../spec-workflow.md).
6. Read streaming, visual-grammar, skin, and other specs only where the trace
   reaches their owned behavior.

The [catalog](../spec-catalog.md) helps locate historical specs. Search for
ownership and implementation evidence before opening additional documents.
Follow the read-budget rules in `AGENTS.md`; this handover does not waive them.

## Evidence collection

Trace representative tools through the whole Textual pipeline. Record both
source behavior and runtime evidence, with their different limits.

1. Record the current commit, branch, dirty paths, and test environment.
2. Map tool result producers, categories, payloads, parsing, and classification.
3. Trace renderer selection for live output and completion.
4. Trace view state, swaps, cancellation, errors, and approval preview.
5. Trace density, row budgets, clamping, omission markers, and user overrides.
6. Map visual grammar, theme tokens, TCSS, feedback, and motion owners.
7. Compare each traced behavior with the relevant concept clauses.
8. Run the targeted owner tests through `scripts/run_tests.sh`.
9. Capture representative Textual output where the environment permits it.
10. Record conflicts, unknowns, skipped checks, and the next bounded work items.

Use file, shell, search, JSON, diff, and fallback bodies as the initial content
set. Include representative live/completed, error/cancelled, empty/truncated,
narrow-width, density-change, approval, reduced-motion, and ASCII cases.
Avoid testing every combination. Justify the selected cases and name gaps.

For each trace, record the tool and synthetic input, PHASE, KIND, DENSITY,
selected renderer, output behavior, source location, and supporting test.
Cite stable symbols plus line numbers at the inspected revision. Distinguish
observed behavior, contract requirements, historical claims, and inference.

Visual captures must record revision, terminal dimensions, skin, configuration,
and fixture. Source inspection alone cannot establish visual consistency.
If capture is unavailable, state the cause and leave appearance claims open.
Do not invoke a live provider or incur external service costs for fixtures.

## Known inputs and conflicts

The following items require verification rather than automatic fixes.

| Item | Existing evidence | Assessment action |
| --- | --- | --- |
| Concept version and freeze | `AGENTS.md` names v3.6; `concept.md` declares v3.9 and a lifted freeze | Check history and completion evidence; record the authority conflict |
| Affordance freeze | Instructions call Spec C `DRAFT`; its source header says `IMPLEMENTED` | Check implementation evidence and the restricted surface |
| Palette note | The repo memory note says `DRAFT`; its source spec says `SUPERSEDED` | Follow the replacement pointer and compare current theme code |
| TUI dispatch | `hermes_cli/main.py` retains Ink dispatch; `cli.py` constructs `HermesApp` | Verify the Textual entry point before acceptance commands |
| Envelope rendering | The October 6 draft reports raw JSON and fallback gaps | Reproduce each relevant case against current code |

The envelope input is
[the October 6 draft](../../specs/2026-10-06-tool-envelope-rendering-spec.md).
The proposed `tests/tui/test_tool_envelope_rendering.py` was absent in the
setup snapshot. Recheck before assuming the draft remains unimplemented.

The existing [convergence plan](../../specs/archive/tool_block_convergence_plan.md) is
another evidence source. Do not infer that its completion criteria passed.
Apply the conflict-resolution rules from `AGENTS.md`. Do not silently change
instruction files, lifecycle states, or the concept to remove conflicts.

## Deliverable and stopping point

Write a dated assessment report under `docs/reports/`. Link it from the
subsystem guide when complete. The report must contain the following results.

- A source ownership map and end-to-end flow with lifecycle branches.
- A concept-to-code table with clause, owner, evidence, and unresolved gap.
- A representative visual baseline or explicit capture limitations.
- Exact test commands, results, skips, and the revision exercised.
- A list of current owners, duplicates, stale references, and conflicts.
- Evidence-backed candidates for keeping the contract, fixing implementation,
  or rewriting the contract. Mark design judgments as provisional.
- An ordered, bounded work list for the later Astra design stage.

Stop when the report covers the selected cases and clearly states its gaps.
Do not expand into repeated broad audits or collect every historical spec.
If a gap blocks the design stage, name the smallest check that resolves it.

Do not write production code, add tests, implement the envelope draft, approve
specs, move or delete historical files, or rewrite the concept in this stage.
This handover authorizes evidence collection and its report. Later drafting
can propose a short system concept, renderer contract, and visual-style guide,
but that split remains a design candidate.

## Verification and project hygiene

Use project test rules for the inspected owner paths. Never run the whole
`tests/tui/` directory. Do not use Ink or npm checks as Textual verification.
Report every test or capture that does not run.

Keep fixtures synthetic. Do not copy secrets, session transcripts, or personal
data into reports or commits. Update memory only for durable facts absent from
source and history. Apply skill-maintenance requirements when their conditions
hold. Commit only the assessment's finished, verified files; do not push.
