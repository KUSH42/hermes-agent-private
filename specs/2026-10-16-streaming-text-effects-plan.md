# Streaming text effects: specification index and execution plan

**Status:** DRAFT
**Implementation:** not started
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
| [Effect rendering](2026-10-16-stream-effects-rendering-spec.md) | F5, F6, F7 | SER-1, SER-2, SER-3 | 12 |
| [Configuration](2026-10-16-stream-effects-config-spec.md) | F8, F9 | SEC-1, SEC-2 | 8 |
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
| [Motion concept](../docs/motion-concept.md) | M-1 through M-3, M-5 through M-7 | Proposed policy boundaries; this concept remains DRAFT |
| [Frame scheduling reference](../skills/tui-development/references/frame-scheduling.md) | Scheduling and failure/measurement rules | Shared clock, eligibility, budgets, GC accounting, refresh coalescing |

The motion concept needs an authorized amendment before adopting changed
shared contracts: M-6's two-character-interval catch-up statement conflicts
with SEP-1's frame-aware bound. Its STREAM owner table also omits archive
presentation. Recommend recording SER-3's elapsed-time/frame-demand contract
and SEC-1's parameter owner there. No concept file changes in this task.
These decisions concern shared ownership and lifecycle, so splitting does
not resolve them. Each affected child records the approval dependency.

The streaming concept already names `_paint_tail` as the only preview writer.
SEA-1 retains that writer and the archive as content owner. This series adds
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

## Execution plan

This is the only execution task list for the six children. Review remains
pending. The user requested drafts, not a review loop or implementation.

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| STE-D1 | Audit F1–F10; child map above | None | Draft the index and six children. | complete | Each finding has one owner and named acceptance checks. | Source trace at `5a098579d6c`; unrelated checkout changes remain outside this task. |
| STE-D2 | Document structure and links | STE-D1 | Check links, IDs, coverage, and whitespace. | complete | Static document checks and `git diff --check` pass. | Six child schemas, F1–F10 ownership, 19 criterion/evidence pairs, 48 test names, and 37 links checked. No runtime acceptance claim. |
| STE-R1 | All child open decisions | STE-D2 | Review drafts and resolve shared-contract approval. | pending | Review records contain no unresolved behavior or ownership. | Not requested; keep every status DRAFT. |
| STE-T1 | SEC-1-AC1, SEC-1-AC2, SEC-2-AC1 | STE-R1 | Repair config test imports, then centralize parameter validation. | pending | Run SEC commands; all eight named tests pass, including restored F9 assertions. | Record a fresh targeted baseline before test or code changes. |
| STE-T2 | SET-1-AC1, SET-1-AC2, SET-2-AC1 | STE-R1 | Retire inline and suspended playback producers. | pending | Run SET commands and terminal cancellation procedure. | Record blocked-iterator evidence and terminal ownership restoration. |
| STE-T3 | SEP-1-AC1, SEP-1-AC2 | STE-R1 | Correct pacer deadline accounting and bounded catch-up. | pending | Run SEP commands; fake-time rate and stall bounds pass. | Resolve motion M-6 recommendation before implementation. |
| STE-T4 | SER-2-AC1, SER-3-AC1, SER-3-AC2 | STE-T1 | Stabilize glyph geometry and elapsed-time/frame-demand behavior. | pending | Run SER correctness tests, including Generator waiting work. | Keep performance changes separate until correctness passes. |
| STE-T5 | SEA-1-AC1, SEA-1-AC2, SEA-2-AC1 | STE-T1, STE-T3, STE-T4 | Wire archive presentation and repair legacy multiline alignment. | pending | Run SEA functional checks; canonical text, ordering, and source ranges remain exact. | Resolve archive motion ownership recommendation before implementation. |
| STE-T6 | SER-1-AC1, SER-1-AC2 | STE-T4 | Compact settled state and style runs. | pending | Run SER benchmarks against a same-host baseline. | Preserve correctness evidence from STE-T4; renew it after renderer changes. |
| STE-T7 | SEN-1-AC1, SEN-1-AC2 | STE-T4 | Prepare one nameplate frame for all visible title rules. | pending | Run SEN checks; frame construction and cache bounds pass. | Measure fan-out before considering traversal changes. |
| STE-T8 | SEA-3-AC1; all child evidence tables | STE-T2, STE-T5, STE-T6, STE-T7 | Run combined terminal acceptance and reconcile every criterion. | pending | Run SEA-3 terminal matrix; all criteria have passing evidence. | Terminal performance and cancellation races remain unverified. |

## Recommended implementation order

Use STE-T1 first: restore F9 assertions before changing F8 configuration.
Address F2 producer retirement in STE-T2 next because stale work can corrupt
replacement playback and terminal ownership. Then fix pacing (STE-T3) and
renderer geometry/time (STE-T4) before wiring archive presentation (STE-T5).
This order gives the supported archive path verified dependencies.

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
| SEC-2's four import repairs only | `gpt-6-luna` / medium | Small, bounded test change with exact assertions |
| SEC-1 schema and SEN cache | `gpt-6.1-sol` / medium | Coordinated config and invalidation behavior |
| SEP pacing and SER rendering | `gpt-6.1-sol` / high | Deadline arithmetic, Unicode geometry, and state bounds |
| SET lifecycle and SEA archive wiring | `gpt-6.1-sol` / high | Thread retirement, terminal ownership, source-range handoff |
| Grouped specification review and integration review | Current permitted model / xhigh, if supported | Cross-document contradictions and missing lifecycle behavior |
| Benchmark collection | Current permitted model / medium | Execute deterministic probes; compare raw samples with code |

Keep one reviewer for three related specs within a review pass. Recommend
group A: SEA archive, SEP pacing, and SER rendering. Give that reviewer SEC's
schema contract as a dependency. Recommend group B: SEC configuration, SET
TTE lifecycle, and SEN nameplate preparation. Give that reviewer the index
and group A's shared contracts. Each reviewer checks its three specs and
their integration, not three disconnected documents.

For a requested pass, start a fresh reviewer without conversation history.
Provide the exact files, owning concept clauses, source revision, and review
scope. The reviewer returns findings only. The current session applies fixes
in severity order. A later pass needs a fresh reviewer; do not reuse the
same agent across passes. Review shared contracts across both groups before
approval. Follow AGENTS.md pass limits if a loop is explicitly requested.
This task records the recommended grouping; no review pass has run.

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
