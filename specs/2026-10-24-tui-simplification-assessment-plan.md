# TUI simplification assessment plan

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `f71377027e79eae12df08015e879e5977598f908`
**Concept owners:** The clause map below names the existing owners.
**Addresses:** The next planning task in the
[rendering handover](2026-10-20-session-rendering-implementation-handover.md#next-task-plan-the-tui-simplification-assessment).
**Test files:** Selected per candidate; no tests change during planning.
**Estimated tests:** Unknown until the class inventory and candidate scopes exist.

## Result and scope

This plan defines an assessment of the supported Textual frontend. The
assessment will identify behavior-preserving simplifications and measured
performance candidates. It starts with `TranscriptWindowController`, then
covers every frontend class and the frontend-facing adapter boundaries.

The current deliverable is this draft and its inventory method. The class
assessment, measurements, prototype, and implementation have not run.
This document owns their assessment task list. Existing specs retain their
requirements, implementation tasks, and unresolved acceptance gates.

This is an execution plan across existing owners, not a combined behavior
change spec. Each retained implementation scope needs its own owner-linked
change spec before implementation. Split those specs under the project
thresholds: more than two independent subsystems, about 35 tests, or an
independent rollback risk. Keep the archive-prose experiment separate.

Include `hermes_cli/tui/` and frontend-facing portions of `cli.py`,
`hermes_cli/main.py`, `hermes_cli/cli_output.py`, `hermes_cli/relaunch.py`,
`hermes_cli/stream_effects.py`, and `hermes_cli/skin_engine.py`. Follow exports,
immediate callers, registries, and shared utilities to identify further
adapters. Record why each discovered boundary is included or excluded.
Shared backend code enters the assessment only through its frontend contract.

Exclude unsupported `ui-tui/`, `tui_gateway/`, gateway-only paths, provider
changes, Runpod work, schema migrations, and new product features. Preserve
the permissive frontend boundary in
[product vision, Decisions 1–4](../docs/product-vision.md#decisions).

## Evidence at drafting

These observations establish starting points, not optimization findings.

| Kind | Observation | Evidence and limit |
| --- | --- | --- |
| Verified source | `TranscriptWindowController` starts at `window.py:122`. Page loading, tail updates, geometry, restoration, reconciliation, and seek share this class. | Source search at the recorded revision; size alone proves no defect. |
| Verified boundary | `TranscriptService._apply_tail` calls `controller.set_live_tail`; `OutputPanel.attach_history_window` constructs the controller. | `services/transcript.py:691` and `widgets/output_panel.py:112`; lifecycle analysis remains pending. |
| Verified launch | `HermesCLI.run` imports `HermesApp` for the supported application. | `cli.py:17807`; assess public dispatch before selecting a native launch command. |
| Retained failure | Effects-on rapid resize fails in the I32 and I33 owner renewals and passes isolated runs. | Handover and its I33 record; this draft performs no rerun and establishes no cause. |
| Hypothesis | Clearer controller ownership can reduce repeated work or state coupling. | Requires caller, lifecycle, and measurement evidence; no extraction is selected. |
| Hypothesis | A `ScrollView.render_line` archive-prose model can reduce paint work. | Requires the separate experiment below; no migration is recommended. |
| Unknown input | The handover refers to a supplied source-and-git critique. Its original text is absent from this request. | Obtain the critique before claiming to assess its individual claims. The inventory can proceed without it. |

Keep critique counts, risk claims, commit-volume claims, and rendering advice
as hypotheses until checked. Commit count alone establishes no defect.
Retain the original claim, source revision, checked callers, owning clause,
and final finding or rejection reason in the assessment report.

## Contract map

These clauses constrain the assessment. Read each complete affected owner
before assessing its classes. Follow linked implementation specs to resolve
details; this table does not replace their requirements or acceptance.

| Surface | Existing owner and exact clause | Assessment constraint |
| --- | --- | --- |
| Durable capture and replay | [Output history A, Owners and behavior](../docs/output-history-a.md#owners-and-behavior) | Preserve accepted source bytes, staged publication, explicit revisions, receipts, passive replay, Retry, and Stop. |
| Residency and cancellation | [Output history B, Owners and behavior](../docs/output-history-b.md#owners-and-behavior) | Preserve byte and descendant-widget reservations, bounded caches, source-backed bodies, and charges held until canceled workers finish. |
| Navigation and copying | [Output history C, Contract owners](../docs/output-history-c.md#contract-owners) | Preserve latest-request admission, source anchors, immutable selected revisions and cutoffs, focus, selection, and session transitions. |
| Live placement | [Tool concept, UX guarantees, rule 8](../docs/concept.md#ux-guarantees-the-contract-these-intents-create) and [mount order, Order of prose and live widgets](../docs/reference_output_panel_mount_order.md#order-of-prose-and-live-widgets) | Preserve live-tool parent and sibling order; archive views and previews move around live tools. |
| Tool interaction | [Tool concept, Focus model](../docs/concept.md#focus-model), [A11y channel rules](../docs/concept.md#a11y-channel-rules), and [Concurrency invariants](../docs/concept.md#concurrency-invariants) | Preserve focus, accessible controls, PHASE × KIND × DENSITY, and event-loop ownership. |
| Identity and delivery | [Identity concept, IC-D](../docs/tool-call-identity-concept.md#ic-d--delivery-and-retirement-invariants) and [IC-P](../docs/tool-call-identity-concept.md#ic-p--projection-and-stable-placement) | Reject retired work before effects and preserve admitted projection order. |
| Streaming | [Streaming concept, I-1–I-4](../docs/streaming-concept.md#invariants) | Preserve the archive preview boundary, paragraph delivery, parallel tracking, and resize geometry. Distinguish proposed clauses from shipped behavior. |
| Renderers | [Renderer concept, ClassVar surface](../docs/renderers-concept.md#the-bodyrenderer-classvar-surface-single-source-of-truth), [Lifecycle hooks](../docs/renderers-concept.md#lifecycle-hooks), and [Registry registration](../docs/renderers-concept.md#registry-registration) | Preserve dispatch order, tier opt-in, worker restrictions, and swap lifecycle. |
| Composer | [Composer concept, MODE](../docs/composer-concept.md#mode-axis--regimes-the-composer-is-behind), [ASSIST](../docs/composer-concept.md#assist-axis--what-the-composer-offers-back), and [A11y channel](../docs/composer-concept.md#a11y-channel) | Preserve independent MODE × KIND × ASSIST state, the ASSIST write owner, locked stash/restore, and keyboard access. |
| Paint and motion | [Motion concept, M-1–M-9](../docs/motion-concept.md#invariants), especially M-3, M-8, and M-9 | Preserve frame ownership, elapsed-time effects, bounded work, and separate layout and paint. Record draft targets separately from current guarantees. |
| Geometry and frame acceptance | [Geometry index](2026-10-20-transcript-geometry-spec.md#children), [query scaling](2026-10-18-transcript-query-scaling-spec.md), and [paint checkpoints, TPC-1/TPC-2](2026-10-20-transcript-paint-checkpoints-spec.md) | Preserve source-row continuity, geometry invalidation, publication rollback, and existing performance gates. Read these owners before controller findings. |
| Reasoning presentation | [Rendering index, Scope and split](2026-10-20-session-rendering-spec.md#scope-and-split) | Follow the regions and copy children before assessing reasoning controls or body ownership. |

For thinking and skin classes, also read
[thinking chroma](../docs/spec_thinking_chroma_gradient.md) and
[skin palette](../docs/project_skin_palette_spec.md). Discover further owners
through the project concept map. Record missing or conflicting ownership;
do not combine conflicting contracts. Apply the project history rule and
name the chosen owner and the conflicting document.

No new shared vocabulary or lifecycle contract is proposed here. If an
assessment needs one, record its proposed scope and decisions in the report.
Concept amendments require explicit authorization.

## Inventory method and record format

The census uses static Python syntax, not imports or runtime construction.
This avoids executing application startup during discovery.

1. Record `git rev-parse HEAD`, branch, relevant worktree changes, Python
   version, and the exact source-file manifest.
2. Enumerate tracked Python files under `hermes_cli/tui/` with
   `git ls-files -- ':(glob)hermes_cli/tui/**/*.py'`. Compare with
   `rg --files hermes_cli/tui -g '*.py'`; record ignored, untracked, generated,
   or linked-source differences explicitly.
3. Parse every included file with Python `ast.parse`. Visit every `ClassDef`,
   including nested and function-local definitions. Record lexical qualified
   names, bases, decorators, and source spans. A parse failure blocks census
   completion; it does not silently remove the file.
4. Use `module:qualified_name` as the stable class ID. Keep line numbers as
   evidence only. Group classes by contract owner and frontend surface.
5. Follow package exports, import aliases, registrations, factories, launch,
   output, and streaming call sites. Record imported external classes and
   dynamic class construction in a supplemental boundary list. Class aliases
   reference their defining row rather than inflate the definition count.
6. Add frontend adapter definitions from the scoped files. For each remaining
   class in a mixed CLI module, record an exclusion reason. Follow newly
   discovered frontend adapters until no unexplained boundary remains.
7. Assign every class one disposition: `retain`, `simplify`, `measure`, or
   `defer`. A retained class needs evidence; a deferred class needs a reason,
   consequence, and revisit condition. No blank disposition counts as done.
8. Reconcile class IDs, file coverage, duplicate IDs, parse failures, boundary
   exclusions, and disposition totals. Preserve the manifest with the report.

Each class row records: ID; source revision and location; owner clause;
exports and callers; shared utilities; mutable state and independent state
dimensions; resource and cancellation owner; existing tests; evidence;
disposition; candidate ID or retain/defer reason; and unresolved questions.
Record helper functions that explain a class's behavior in that row.

Group report sections by transcript/window, capture/ingress, output/streaming,
tools/renderers, composer/overlays, motion/startup, and application/adapters.
Adjust groups to actual ownership after discovery. These groups create no
new runtime abstraction. Store the future report and manifest under
`specs/tui-simplification-assessment/`; this draft creates no census results.

## Assessment procedure

Assess `TranscriptWindowController` first, after the census and owner reads.
Trace page selection, placement, live tail, geometry estimates, seek
publication/rollback, and paint compensation through real callers. Map each
state field to its writers, readers, generation, resource charge, and cleanup.
Record ownership before recommending an extraction.

For each proposed boundary, name inputs, outputs, mutation authority,
ordering, stale-result rejection, cancellation, and teardown. Reject a
mechanical file split without a bounded interface and lifecycle evidence.
Keep state dimensions independent. Use one state value only when its states
are mutually exclusive. Check the known rapid-resize failure against every
paint-layer candidate; isolated success does not establish stability.

Apply the same checks to all other classes. Search for repeated parsing,
layout, allocation, database work, invalidation, duplicate facts, unnecessary
state, and unused abstractions. Check exports, registrations, dynamic users,
tests, and history before declaring code unused. A cache proposal must name
its finite capacity, key, invalidation owner, retained charges, and measured
benefit. Preserve the current memory contract pending an authorized change.

Each candidate records the problem at a verified source location, exact
bounded change, owning criterion, baseline entry point and command, expected
result, paired measurement method, dependencies, risk, verification cost,
rollback, and evidence. Use stable IDs `TSA-C001`, `TSA-C002`, and onward.
Do not promote an unmeasured performance hypothesis to a verified finding.

Rank candidates by measured or explicitly estimated benefit, behavior risk,
dependencies, and verification cost. List estimates separately from measured
results. Prefer bounded behavior-preserving changes with direct evidence.
Architectural experiments form a separate list. Commit volume and class size
can guide inspection; neither determines priority without behavior evidence.

## Separate scope: archive-prose experiment

`TSA-X1` evaluates a `ScrollView.render_line` model for archive prose without
one widget subtree per archive entry. The scope starts only after explicit
experiment authorization, controller analysis, and protocol review. It does
not replace live-tool widgets, the composer, or the primary frontend.

Set a four-hour active-work budget for prototype and comparison. Start the
monotonic budget at the first prototype edit, include measurement time, and
record interruptions separately. Do not extend the budget without a decision.
Before editing, freeze the fixture, baseline revision, metrics, comparison
order, and minimum useful improvement. Reuse existing memory limits and
performance gates; name any additional experiment threshold as a proposal.

Exercise copy of unloaded source, reasoning/code toggles, keyboard focus,
accessible controls, selection across unloading, live tools and their fixed
placement, source anchors, cold paging, rapid resize, cancellation, stale
publication, and memory bounds. Measure visible-row paint work, layout calls,
allocations, retained charges, and implementation complexity against the
current model. Run timing without allocation tracing; measure allocations
separately. Use identical fixtures, terminal settings, and observation hooks.

Stop on the time budget, a required contract violation without a bounded
repair inside that budget, an unenforceable resource limit, or evidence that
the proposed useful improvement cannot be met. Preserve failed evidence.
Report `reject`, `inconclusive`, or `propose a separate migration spec`, with
reasons. No prototype result authorizes migration or closes series acceptance.

## Verification protocol and resource limits

This documentation task uses local link, structure, and whitespace checks.
It runs no runtime tests, benchmarks, provider calls, or native matrix.
Full-suite baseline and renewal are excluded because no executable code
changes. No single-test run applies because no test changes.

Before later runtime work, read the owning spec's current acceptance and
test commands. Run baseline and renewal once per authorized bounded code
scope. Between them, run a changed regression by its full node ID. Preserve
all failures, skips, errors, timeouts, and resource-limit stops. Apply WR-009
before a third full run. The rendering goal's read and repeat-run waivers
are not assumed to extend to this new assessment.

Use `scripts/run_tests.sh` with `HERMES_TEST_WORKERS=0` for one serial
process, one test file per invocation. The wrapper owns timeouts and
environment settings. Preflight its existing dependencies; install none.
Select tests from each candidate's actual callers and the project mapping.
Controller candidates start with `test_transcript_window.py`,
`test_transcript_frame_continuity.py`, and `test_archive_stream_effects.py`
under `tests/tui/`, plus the owning invariant selection.

The retained failure's exact target is:

```bash
HERMES_TEST_WORKERS=0 scripts/run_tests.sh 'tests/tui/test_transcript_frame_continuity.py::test_rapid_expand_resize_keeps_mapped_reader_visible[True]'
```

This command is a future focused check, not a result or permission to repeat.
Never run the full TUI directory. Follow project rules for any required
non-TUI default suite and record exclusions explicitly.

Before a large run, record CPU affinity, available RAM, and swap. Use the
I33 comparison limits: two CPUs, 6 GiB maximum RAM, zero added swap,
nice level 15, and idle I/O priority. Leave at least two other logical CPUs
and 4 GiB available RAM for desktop work; if unavailable, stop the large run
and record incomplete evidence. Verify actual cgroup CPU, memory, and swap
settings and process priority before testing. An unsupported limit blocks
the run; a requested setting alone is not verification. Track memory events
and peak use. Use the existing resource procedure from the
[I33 record](session-presentation-verification/integration/i33-projection-batches.json)
as evidence input, then verify it on the current host.

Run long processes through Hermes terminal background mode when available.
Do not use shell backgrounding. Record an unavailable execution facility as
a blocker rather than substitute an unverified process wrapper.

For native evidence, record the supported launch path, OS, terminal type,
Textual version, dimensions, effects setting, revision, fixture, and loaded
source hashes. Cover 80×24 and 160×48 with effects off and on when relevant.
Pilot checks cannot prove driver ordering, native resize, or terminal copy.
Retain raw records locally; commit only sanitized evidence without user data.

## Acceptance criteria

These criteria assess the future assessment output. Drafting alone passes
none of them; runtime readiness remains with the existing owners.

| ID | Input and action | Observable result and failure condition | Verification and evidence |
| --- | --- | --- | --- |
| TSA-AC1 | At the frozen revision, run the census through the inventory procedure. | Every included class has one row and a disposition; no unexplained file, duplicate ID, parse failure, or adapter boundary remains. | Manifest reconciliation and owner-grouped report in the assessment evidence directory. |
| TSA-AC2 | For each inventoried class, trace its callers against complete affected contracts. | Each row names clauses, state/resource owners, tests, and disposition evidence. Any guessed behavior or unresolved owner blocks that row. | Source/caller/history references in the report; conflicts retain an explicit resolution or blocker. |
| TSA-AC3 | Trace controller entry points for all seven responsibilities listed above. | Each boundary has explicit lifecycle, publication, cancellation, and cleanup ownership. Every proposed simplification preserves the contracts. | Controller responsibility map and candidate records; known resize failure remains visible. |
| TSA-AC4 | Rank all retained candidates using their checked baselines and owners. | Every candidate has benefit, risk, dependencies, cost, acceptance, exact checks, resource controls, and recovery. Unknown benefit stays labeled. | Ranked report and owner-linked proposed child specs; no unsupported low-risk claim. |
| TSA-AC5 | Evaluate the separately authorized experiment using its frozen protocol, or record that authorization is absent. | An executed experiment reports all required interactions, measurements, and stop outcome. Without authorization, mark this criterion unverified; no migration claim. | Separate TSA-X1 report with revision, budget, results, failures, and decision. |

## Execution order

This is the only assessment task list. Implementation tasks belong to future
bounded specs and require explicit authorization.

| Task ID | Criterion or owner | Depends on | Bounded work | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TSA-T0 | Handover planning deliverable | None | Draft this plan, inventory method, and index links. | complete | Local links, IDs, task states, scope, and whitespace agree; runtime work stays pending. | Drafting checks below pass; this task's documentation commit owns the result. |
| TSA-T1 | TSA-AC1 | TSA-T0; assessment authorization | Freeze source and build the class census and adapter boundary list. | pending | Manifest and class IDs reconcile with zero unexplained omissions. | Run the inventory procedure; request a read-scope waiver before exceeding project limits. |
| TSA-T2 | TSA-AC2 | TSA-T1 | Read contracts and map ownership and tests by class group. | pending | Every row has a clause and evidence or an explicit unresolved owner. | Obtain original critique; verify retained claims without blocking independent inventory. |
| TSA-T3 | TSA-AC3 | TSA-T2 | Assess controller responsibilities and interfaces first. | pending | All seven responsibilities have lifecycle and resource maps. | Trace callers and retained resize evidence before proposing boundaries. |
| TSA-T4 | TSA-AC2 | TSA-T3 | Assess every remaining class by owner group. | pending | No blank dispositions; retain/defer rows carry evidence and reasons. | Check repeated work, facts, state, and abstractions. |
| TSA-T5 | TSA-AC4 | TSA-T4 | Rank candidates and define bounded implementation scopes. | pending | Each candidate has a complete verification and recovery record. | Separate verified findings, hypotheses, and architectural experiments. |
| TSA-T6 | TSA-AC5 | TSA-T3; explicit experiment authorization | Freeze and review TSA-X1 protocol, then run within its budget. | pending | Protocol, interactions, measurements, and stop outcome are recorded. | Keep pending until authorized; absence leaves AC5 unverified. |
| TSA-T7 | TSA-AC1–AC5 | TSA-T5; disposition of TSA-T6 | Reconcile assessment evidence and present implementation choices. | pending | Each criterion has passed, failed, unverified, or user-authorized deferred evidence. | Recommend one bounded first scope; leave implementation unstarted. |

## Verification evidence

The draft records no assessment or performance acceptance.

Drafting checks on 2026-10-24 use the source revision above plus this plan,
the presentation-index link, and the catalog row. A local Python validator
checks 1,168 link paths across those files, including URL decoding, and 22
anchors in this plan. All pass. Criterion and task IDs, draft scope, and
`git diff --check` pass. The first path check omits URL decoding and reports
one encoded catalog path; the corrected check finds no missing path.
Runtime tests and benchmarks are skipped for this documentation-only change.
Skill and memory writes are skipped because tracked owners contain the facts.

| Criterion | Result | Revision and environment | Procedure and evidence | Skipped checks and next action |
| --- | --- | --- | --- | --- |
| TSA-AC1 | unverified | Draft source revision above; local checkout | Inventory method only; no census runs. | Execute TSA-T1 after assessment authorization. |
| TSA-AC2 | unverified | Same | Selected contract clauses read for planning; class-wide tracing absent. | Execute TSA-T2 and TSA-T4. |
| TSA-AC3 | unverified | Same | Controller entry points located; responsibility analysis absent. | Execute TSA-T3. |
| TSA-AC4 | unverified | Same | Candidate format defined; no candidate ranking asserted. | Execute TSA-T5. |
| TSA-AC5 | unverified | Same | Experiment protocol proposed; no prototype or comparison runs. | Resolve experiment authorization before TSA-T6. |

## Review, recovery, and open decisions

A focused review of this draft is recommended before starting the assessment.
Drafting starts no review loop. Later implementation specs require review
under the project approval convention and explicit implementation authority.
Approval of this plan alone authorizes no runtime change or experiment.

No deployment, durable data change, or runtime rollout occurs during drafting
or source assessment. Recover by reverting only this task's documentation
commit. Future runtime scopes name their own rollout, recovery, operational
checks, and evidence renewal. A prototype stays outside the production launch
path and must not modify a real session archive.

The original critique remains unavailable. Assessment execution and TSA-X1
remain unauthorized by this drafting request. The assessment selects the
experiment fixture, useful-improvement threshold, and comparison order before
prototype work. Existing resize stability, wider performance gates, and
series acceptance remain with their current owners and are unverified here.

Before committing this draft, check local links, task and criterion IDs,
scope, whitespace, and the diff for personal data. Skill and memory additions
are skipped when this plan introduces no reusable fact absent from its
tracked owners. No dependency or TUI implementation file changes.
