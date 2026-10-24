# Session presentation repair index

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** partial
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** Listed in each child.
**Addresses:** Resumed rendering, misplaced controls, scrolling, saved size
hints, and startup stalls reported on 2026-10-20.

## Scope

This index owns links, dependencies, execution order, and diagnostic evidence.
The children own all proposed behavior and acceptance criteria. The user authorizes
rendering implementation and continuation on 2026-10-20. Review and
implementation remain separate actions. Startup review passes at pass 16.
The user authorizes implementation of both approved startup children on
2026-10-21. SPR-T5-EXIT precedes SPR-T5; SPR-T6 retains integrated acceptance.
Both startup children pass synthetic acceptance on 2026-10-22. The broader
series retains partial implementation and acceptance under SPR-T6.

The [current acceptance audit](session-presentation-verification/integration/SUMMARY.md#integration-acceptance-audit-2026-10-23)
maps all twelve child criteria to their records. The
[2026-10-24 continuation](session-presentation-verification/integration/SUMMARY.md#authorized-local-verification-2026-10-24)
passes all targeted writer controls and one real localhost lifecycle.
Earlier native observations retain failed setup drains. The
[I33 writer repair](session-presentation-verification/integration/SUMMARY.md#bounded-projection-transactions-2026-10-24)
passes the current four-setting native matrix with unchanged deadlines.
Historical causation and rapid-resize stability remain unverified. The user
excludes Runpod. Earlier exclusions retain their owners.

The [explicit fallback observation](session-presentation-verification/integration/SUMMARY.md#explicit-fallback-observation-2026-10-24)
passes four synthetic live/resume cases at both sizes. Ordinary text, Python,
and reasoning produce no fallback. Oversized controls retain explicit fallback
and recover later prose formatting. Native acceptance remains partial.

Three children separate presentation, geometry storage, and external-service
readiness. Each can be reviewed and recovered separately. Geometry depends
on the rendering contract because a wrong panel tree gives wrong size hints.
Startup diagnosis can proceed independently.

| Child | Owns | Estimated functional cases |
| --- | --- | --- |
| [Resumed rendering](2026-10-20-session-rendering-spec.md) | Presentation and reasoning-copy children; shared review count and integration | 32 |
| [Saved geometry and scrolling](2026-10-20-transcript-geometry-spec.md) | Reusable size hints; range estimates; stable source anchors and scrollbar movement | 47 |
| [Startup readiness](2026-10-20-startup-readiness-spec.md) | Local-readiness and MCP-exit children; shared review history and integration | 23 |

## Goal verification authorization

On 2026-10-24, the user states: "approval granted" for the prepared native
comparison pair, then "goal-scoped waiver granted" for repeat-run approval.
This goal permits repeated local verification without separate approval for
each run. This authorization supersedes earlier per-attempt WR-009 approval
boundaries for this goal. It preserves fixed deadlines, resource limits,
failure records, and the Runpod exclusion. The global rule remains unchanged.
The waiver does not establish acceptance or erase earlier failed evidence.
On 2026-10-24, the user also permits reads beyond 25 files for this
rendering continuation: "Allow reads needed for this rendering continuation."

## Existing owners and dependencies

The [TUI simplification assessment plan](2026-10-24-tui-simplification-assessment-plan.md)
owns the separate planning follow-up from the rendering handover. It remains
DRAFT. Drafting starts no assessment, experiment, or implementation and closes
no series acceptance gate.

The [remediation index](2026-10-18-transcript-history-remediation-index.md)
continues to own its earlier work. This index does not copy its tasks.

| Existing owner | Boundary |
| --- | --- |
| [Query scaling](2026-10-18-transcript-query-scaling-spec.md) | Selected-order index, archive preparation, policy limits, and navigation performance gates |
| [Viewport visibility](2026-10-18-transcript-visibility-viewport-spec.md) | View replacement and source-anchor continuity; new geometry checks extend coverage without replacing its acceptance |
| [Paint checkpoints](2026-10-20-transcript-paint-checkpoints-spec.md) | Frame continuity and outstanding timer/paint evidence; no gate is relaxed here |
| [Resume readiness](2026-10-18-transcript-resume-readiness-spec.md) | Separate archive browsing from complete model-context restoration; remains DRAFT |
| [Launch selection](2026-10-17-startup-launch-selection-spec.md) | Whole-launch attribution and performance selection; the MCP fix cannot close that owner's readiness or improvement gate |
| [Resume storage repair](2026-10-20-resume-storage-repair-plan.md) | Completed preparation-order fix; its checks do not establish presentation correctness |

## Diagnostic evidence

The three supplied screenshots show repeated reasoning continuation labels,
plain-text fallback, inconsistent controls, and one correctly framed final
reasoning panel. The screenshots establish visible faults. They do not prove
source loss or identify a scroll race.

Read-only archive inspection finds 23 reasoning roots, 342 prose entries,
eight code entries, and no missing parent identities in the reported session.
Of the prose entries, 317 use the reasoning channel and 12 record formatting
fallback. The archive has two captures. These counts identify a replay case;
they do not authorize rewriting saved projections or model messages.

The local startup log records plugin discovery completion at
`2026-10-20T12:37:01.184Z`, Firecrawl MCP retry warnings at
`12:37:21.184Z` and `12:37:41.668Z`, discovery completion at
`12:38:01.336Z`, and the TTE mount wait at `12:38:03.849Z`.
The log's local UTC+02:00 timestamps are converted to UTC here. The 60.152 s
discovery interval precedes Textual startup. Source inspection places
discovery synchronously in public dispatch. A controlled PTY reproduction
must still prove this cause and the repair without using the real service.

### Checks before the user requests specs

The unchanged runtime passes 92 tests across `test_transcript_replay.py`,
`test_transcript_capture.py`, and `test_transcript_window.py`. Separate startup
checks pass 59 tests across `test_startup_plugin_gating.py` and
`test_startup_prelaunch.py`. Both selections have zero skips and failures.

A temporary three-case regression uses 300 entries with reasoning root 1
outside the latest page. Both terminal-size cases find zero reasoning panels.
The unchanged-page case records scroll position changing from 325 to 308.
These checks fail before the prototype changes. The root failure and scroll
change need separate fixes; common causation is unverified.

Raw local evidence lives under
`specs/transcript-paint-checkpoints-verification/` in `rendering-baseline/`,
`startup-rendering-baseline/`, and `rendering-regression-before/`. Each run
records commands, source hashes, limits, results, and XML. The runner verifies
CPUQuota=200%, MemoryMax=6G, MemorySwapMax=0, Nice=15, and idle I/O before
serial files. The default 30-second test timeout remains unchanged.
The first wrapper attempts fail before pytest: `.venv` is absent, and scope
units reject `Nice=`. The successful wrapper uses `venv/bin/python`,
`nice -n 15`, and `ionice -c 3` within the limited scope.

The incomplete runtime prototype and temporary test are removed after the
user selects spec-first work. No production repair or passing acceptance
follows from these diagnostics. Existing timer, test, skill, runner, and SVG
working changes remain outside this series.

## Implementation order

This table is the only execution list for the three children. Every task
starts after its child's approval and explicit implementation authorization.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T1 | All child open-decision sections | None | Review the child contracts and integration boundaries | complete | Resolve behavior and ownership; keep unrun acceptance unverified | Rendering index and both resulting children APPROVED after pass 6 on 2026-10-20. Geometry index and both children APPROVED after pass 13 on 2026-10-20. Each review record owns its pass counts. Startup review passes 1–15 on 2026-10-21 fix 8, 13, 14, 10, 7, 7, 3, 4, 6, 4, 8, 7, 5, 7, and 5 findings; the initial 10 passes and the first user-requested 5-pass continuation end without a zero-issue pass, and the pass-15 fixes were not reviewed at that stopping point. The user requests a split and continuation: the startup index now links local-readiness and MCP-exit children. Passes 16–20 share one allowance. Pass 16 finds zero issues in scope, so the startup index and both children become APPROVED; the loop stops. The startup review record owns the counts. No startup implementation or acceptance follows from approval. |
| SPR-T2 | Rendering presentation SR-AC1 through SR-AC3 | SPR-T1 rendering review | Repair replay grouping, controls, and fallback presentation | complete | Named mounted and PTY checks pass across captures and pages | Final selection: 562 passed across 12 serial files, zero failures, errors, or skips; matching source hashes and zero memory events. All four renewed PTY settings pass. Equal-ID source identity, focused reveal, inherited body paging, and code-first controls pass. See [verified report](session-presentation-verification/rendering/SUMMARY.md) and [handover](2026-10-20-session-rendering-implementation-handover.md). |
| SPR-T2-COPY | Rendering copy RC-AC1 | SPR-T2 | Connect complete reasoning-source copy and frozen export through the existing snapshot owner | complete | Root-only and descendant-only actions copy exact selected source bytes; cutoffs and failure rules hold | Exact-byte snapshots, complete fences and unloaded fragments, frozen cutoffs and export, source-session separation, capacity, and cancellation pass in the final selection and four PTY settings. Evidence: [verified report](session-presentation-verification/rendering/SUMMARY.md). |
| SPR-T3 | Geometry TG-AC1 | SPR-T2 | Implement the hints child's items, as the geometry index's Children table lists them | complete | TG-AC1 passes: stale inputs miss; caps and the error table hold | All 22 geometry cases pass. Renewed owner selection: 288 passed, two unchanged baseline failures, zero errors or skips; matching hashes and zero memory events. See the [report](session-presentation-verification/geometry/SUMMARY.md). Spacers retain existing estimates at this stopping point; their separate acceptance and recovery checks remain unverified. |
| SPR-T4 | Geometry TG-AC2 through TG-AC4 | SPR-T3 | Add the slot table and its preparation worker; apply estimates to spacers, `_spacer_target`, and scrollbar drag | complete | Before TG-2 code, on the baseline revision: the TG-AC3 causal reproduction, which can stop this task, and the TG-AC4 gap baseline. Then TG-AC2 through TG-AC4 pass: unmounted exact hits avoid body reads; every eligible painted frame keeps its source | SPR-T4-MIX3 passes the amended TG-AC4 rule, the nine-target owner selection, and the four-setting native PTY matrix. See the [renewal](session-presentation-verification/geometry/range/SUMMARY.md#tg-ac4-renewal-and-owner-and-pty-checks-2026-10-21). Commit `2f2de081610` contains the TG-2 runtime. The separate 33 ms gate stays open; SPR-T4-MIX4 owns the +9.6% CPU cost. |
| SPR-T5-EXIT | [Exit cleanup SU-AC3](2026-10-21-mcp-exit-cleanup-spec.md#acceptance-criteria) | SPR-T1 startup review | Close pending MCP connections at process exit | complete | Synthetic stdio process group closes; existing deadlines and reload behavior hold | The real SDK case closes both synthetic processes in 2.113 s and preserves the control process. Pending HTTP/stdio, final admission, error/timeout records, and default reload checks pass. [Report](session-presentation-verification/startup/SUMMARY.md). |
| SPR-T5 | [Local readiness SU-AC1, SU-AC2, SU-AC4](2026-10-21-startup-local-readiness-spec.md) | SPR-T1 startup review, SPR-T5-EXIT | Move network discovery off local launch; gate first turn once | complete | Held MCP fixture leaves local UI usable; no early provider call or lost prompt | Both original-dispatch cases miss the 30 s deadline; all four renewed native cases pass, with local readiness at 2.870–2.994 s. The approved third owner selection records 654 passed, the same 12 baseline failures, zero errors or skips; all 31 startup cases and 248 invariants pass. Hashes match; memory events remain zero. [Report](session-presentation-verification/startup/SUMMARY.md). |
| SPR-T6 | All child criteria | SPR-T2, SPR-T2-COPY, SPR-T4, SPR-T5-EXIT, SPR-T5 | Verify integration and record handover | in-progress | Resume, resize, scrolling, pending discovery, and failure checks pass with explicit exclusions | The 2026-10-22 continuation below owns bounded integration checks. Real providers, earlier geometry exclusions, and separate performance gates retain their owners. |

### Series integration continuation, 2026-10-22

The user requests continuation after startup commit `aa7df028fd2`. This
continuation verifies local integration without real provider requests.
Clean snapshots use tracked Git content and the existing virtual environment;
they do not change the working branch. Recovery runs only in a scratch copy.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I1 | SU-AC2/SU-AC4; SPR-T6 | SPR-T5 | Isolate post-turn `/quit` admission and command dispatch | complete | Retain stream identity and command traces; reproduce with native input and distinguish fixture behavior from runtime failure | The native `/status` echo retains the closed turn ID while the current turn is `None`; session, capture, and generation match. Admission rejects the echo before dispatch. Local evidence: `integration/commands-before-status/80x24-send/markers.json`. |
| SPR-T6-I1R | SU-AC4; output-history C Contract owners | SPR-T6-I1 | Bind the serialized command reader after the prior stream prefix drains | complete | The native regression fails before repair and passes after it; late provider readers remain stale | The native single test fails with `stale` before repair and passes after it; the existing late-reader isolation test passes. A timed fixture attempt remains recorded. The bounded repair uses the policy drain deadline and `bind_turn`. |
| SPR-T6-I2 | All child criteria; SPR-T6 | SPR-T6-I1R | Verify relevant integration from tracked clean content | complete | Serial owner files and native resume, scroll, resize, held discovery, turn, and exit checks pass with explicit baseline failures | The approved fresh-tree renewal passes 446 cases with zero failures, errors, or skips. All 12 native settings have passing coverage. The initial geometry matrix and first isolated rerun retain the known setup timeout; the second observed rerun passes. No further matrix rerun occurs. Source hashes match; memory events stay zero. [Report](session-presentation-verification/integration/SUMMARY.md). |
| SPR-T6-I3 | Startup recovery; SPR-T6 | SPR-T5 and the bounded candidate tree | Exercise complete startup recovery in an isolated snapshot | complete | Reverse the complete startup commit, verify tracked bytes against its parent, and run bounded launch and cleanup checks | All 9,270 tracked files match `6485677acd1` after reversing startup and the command repair. The native launch paints nothing during the held 30 s handshake, paints after release at 32.302 s, and exits 0. Public `--help` prints usage and exits 0. User profiles and the current branch remain untouched. |
| SPR-T6-I4 | SPR-T6 | SPR-T6-I1 through SPR-T6-I3 | Record integration evidence, limits, and handover | complete | Source hashes, counts, links, whitespace, and hygiene checks agree with the report | The [report](session-presentation-verification/integration/SUMMARY.md), sanitized record, and handover preserve every failed attempt and exclusion. Compilation, 146 local links, whitespace, new-file Ruff, and skill links pass; four unchanged CLI encoding findings remain. Skill notes are updated; memory writes are skipped because tracked owners contain the facts. |
| SPR-T6-I5 | TG-AC3; SPR-T6; motion M-9 | SPR-T6-I2; current continuation | Isolate the extra 100×32 pane-resize gap; separate timer ownership if the collision reproduces | complete | The controlled collision fails before repair while its negative control passes. All six new cases and four native size/skin settings pass after repair | HermesApp now owns `_app_resize_timer`; Textual retains `_resize_timer`. Final owner selection: 343 passed, the same 21 baseline failures, one unchanged Ruff skip, zero errors. Native app, screen, and pane delivery pass at 100×32 and return. The historical failure's exact event order remains unverified. See the [resize report](session-presentation-verification/integration/SUMMARY.md#resize-delivery-repair-2026-10-22). SPR-T6-I6 and earlier exclusions remain open. |
| SPR-T6-I6 | TG-AC2 through TG-AC4; SPR-T6 | SPR-T6-I2; SPR-T6-I6-RUN1 approval | Capture the writer state at the five-second setup failure | complete | Retain pending and committed operation numbers, failure state, and writer stacks when the original drain returns false | The approved observed run reproduces the failure and captures 300 pending operations, a live writer with failure false, and the writer inside SQLite commit. The [observed report](session-presentation-verification/integration/SUMMARY.md#observed-writer-timeout-2026-10-22) distinguishes successful capture from failed native acceptance. Cumulative commit cost, disk latency, and scheduling remain unverified. No further repetition is authorized. |
| SPR-T6-I6-PREP | SPR-T6-I6 diagnostic boundary | SPR-T6-I6; current continuation | Inspect writer and fixture ordering; prepare an opt-in failure observer without repeating the native case | complete | Six controlled cases preserve drain results; five failed returns retain writer state under its condition lock. Scope restoration and successful artifact suppression pass | The [preparation report](session-presentation-verification/integration/SUMMARY.md#writer-observer-preparation-2026-10-22) records the source analysis, controlled checks, and opt-in command. One CPU, 2 GiB RAM, zero added swap, Nice 15, idle I/O; zero memory-limit events. No native repetition runs. SPR-T6-I6 remains pending under WR-009; its historical cause and series acceptance remain unverified. |
| SPR-T6-I6-RUN1 | SPR-T6-I6 diagnostic boundary | SPR-T6-I6-PREP; user approval on 2026-10-22 | Run one observed 160×48 effects-on native case; retain its result and stop | complete | The single run fails at the original five-second drain assertion and retains its snapshot; no second repetition runs | Revision `22465c03194`; 2026-10-22T13:13:01.353830Z through 2026-10-22T13:13:10.500995Z. Two CPUs, 6 GiB RAM, zero added swap, Nice 15, idle I/O; four source hashes match and memory-limit events remain zero. The [record](session-presentation-verification/integration/writer-observed-run.json) and [snapshot](session-presentation-verification/integration/writer-observed/160x48-1/writer-timeout.json) retain the evidence. Navigation, resize, and timing acceptance do not run. |
| SPR-T6-I7-PREP | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I6-RUN1; current continuation | Prepare bounded cumulative writer-phase measurements without repeating the exhausted native case | complete | Six existing controls, 11 phase controls, and three intercepted forwarding checks pass; original deadlines, exceptions, rollback, and patch restoration hold | The [cost report](session-presentation-verification/integration/SUMMARY.md#cumulative-writer-cost-preparation-2026-10-22) records eight matching source hashes, verified limits, zero memory events, and the prepared native command. The single 256-operation control pair takes 151.529 ms baseline and 188.765 ms observed; native overhead and the delay's cause remain unverified. No native repetition runs. WR-009 requires approval for the next observed attempt. |
| SPR-T6-I7-RUN1 | SPR-T6-I6 diagnostic boundary | SPR-T6-I7-PREP; user approval on 2026-10-22 | Run one 160×48 effects-on native cost observation and stop | complete | The single case passes all four navigation phases, 60 eligible paints, late hint/body checks, pinned resize, and complete source bytes; no failed snapshot exists | Revision `9e010257c28`; 2026-10-22T21:52:58.955617Z through 2026-10-22T21:53:14.207649Z. All eight hashes match, verified resource limits hold, and memory events remain zero. The [observed report](session-presentation-verification/integration/SUMMARY.md#approved-native-cost-observation-2026-10-22) retains the passing result and its causal limits. The delay's cost, native overhead, separate child exit status, and series acceptance remain unverified. The approved attempt is consumed; no second run occurs. |
| SPR-T6-I8-PREP | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I7-RUN1; current continuation | Retain bounded drain costs on success and failure without another native attempt | complete | The 20 baseline controls and all 29 final controls pass; first-failure retention, two-sample bound, database isolation, exceptional restoration, and separate child status hold | The [preparation report](session-presentation-verification/integration/SUMMARY.md#successful-drain-observation-preparation-2026-10-23) owns commands and results. Eight source hashes match; verified limits hold and memory events stay zero. Cost observation adds a five-second exit grace and requires unforced exit 0 plus the summary. Setup deadlines stay unchanged. Native delivery, child shutdown, writer-delay cause, and series acceptance remain unverified. The prepared single native case requires WR-009 approval. |
| SPR-T6-I8-RUN1 | SPR-T6-I6 diagnostic boundary | SPR-T6-I8-PREP; user approval on 2026-10-23 | Run one 160×48 effects-on native observation with successful-drain costs and child status, then stop | complete | All four navigation phases and 50 eligible paints pass; late hint/body, pinned resize, and complete source checks pass. Two successful drain samples and inactive final counters are retained. Parent and unforced child exit 0 | Revision `b466a4dd3ac`; 2026-10-23T01:25:18.364944Z through 2026-10-23T01:25:34.807567Z. All eight hashes match; verified resource limits hold and memory events stay zero. The first drain takes 4,885.004 ms and leaves 114.834 ms. The [observed report](session-presentation-verification/integration/SUMMARY.md#approved-successful-drain-observation-2026-10-23) owns phase costs and interpretation. No failed snapshot exists. The historical cause, native overhead, performance gates, and series acceptance remain unverified. This approved attempt is consumed; no second run occurs. |

### Isolated writer attribution continuation, 2026-10-23

The current continuation analyzes the retained successful drain, then profiles
an isolated synthetic writer workload. It starts no native PTY and changes no
runtime, durability, workload owner, deadline, or acceptance threshold.
The storage boundary remains owned by
[output history A](../docs/output-history-a.md#owners-and-behavior).

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I9-ANALYZE | SPR-T6-I6 diagnostic boundary | SPR-T6-I8-RUN1; current continuation | Reconcile retained operation counts and identify writer-body callers | complete | The first drain completes 2,053 append operations. `TranscriptService.project` stages revisions, segments, and publication separately; `SessionDB.transcript_append` owns each transaction | Native elapsed phases do not distinguish storage, scheduling, and observer overhead. No repair follows from phase totals alone. |
| SPR-T6-I9-REPLAY | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I9-ANALYZE | Capture production-generated synthetic operations and replay identical records in isolated baseline/observed controls plus one writer-thread profile | complete | All five replays pass 2,059 contiguous receipts and complete 5,532-byte source checks; nine source hashes match, SQLite settings agree, and memory-limit events stay zero | The four unprofiled runs take 2.004–2.215 s. The profile records 1.057 s in SQLite execution and 0.743 s in commits. The [report](session-presentation-verification/integration/SUMMARY.md#isolated-writer-attribution-2026-10-23) separates profile elapsed time from worker CPU time. No native repetition runs. |
| SPR-T6-I9-RECORD | SPR-T6 | SPR-T6-I9-REPLAY | Record evidence, causal limits, next action, handover, and skill hygiene | complete | Evidence and tracking retain the isolated result without explaining the historical timeout or bounding native observer overhead | Next diagnostic target: writer CPU versus elapsed time at native drain boundaries without per-operation hooks. Native repetition retains WR-009 authorization rules; series acceptance stays partial. |

### Writer CPU observation preparation, 2026-10-23

This continuation prepares boundary-only writer CPU measurements. Output
history A owns transactions and durable receipts. The diagnostic changes
no runtime, deadline, SQLite setting, or acceptance threshold. Native
execution remains subject to WR-009.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I10-PREP | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I9-RECORD; current continuation | Prepare opt-in writer CPU and elapsed samples at drain boundaries, without per-operation hooks | complete | All 29 baseline controls, 21 new controls, and 29 compatibility controls pass. Busy and blocked cases distinguish CPU work from elapsed waiting; six source hashes match and memory events stay zero | The [preparation report](session-presentation-verification/integration/SUMMARY.md#writer-cpu-observation-preparation-2026-10-23) owns counter resolution, sampling envelopes, causal limits, and the single prepared native command. Native delivery, overhead, historical causation, and series acceptance remain unverified. |
| SPR-T6-I10-RUN1 | SPR-T6-I6 diagnostic boundary | SPR-T6-I10-PREP; user continuation on 2026-10-23 | Run one 160×48 effects-on native case with boundary-only CPU observation, then stop | complete | Retain CPU deltas, elapsed time, operation counts, and child status; report native assertions separately | The single attempt fails at the unchanged setup drain: 4,999.927019 ms elapsed, 1,790 ms writer CPU, and 244 pending operations. Cleanup drains the queue; the summary arrives and the child exits 0 without forced termination. All nine source hashes match; limits hold and memory events stay zero. Navigation, resize, and complete-source checks do not run. The [observed report](session-presentation-verification/integration/SUMMARY.md#native-writer-cpu-observation-2026-10-23) owns evidence and causal limits. The approved attempt is consumed; no second run occurs. Historical causation, observer overhead, performance gates, and series acceptance remain unverified. |

### Writer scheduler attribution preparation, 2026-10-23

This continuation prepares scheduler measurements at the existing drain
boundaries. Output history A retains transaction and receipt ownership.
The diagnostic changes no production code, deadline, SQLite setting, kernel
setting, or acceptance threshold. Another native attempt requires WR-009
approval after preparation.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I11-PREFLIGHT | SPR-T6-I6 diagnostic boundary | SPR-T6-I10-RUN1; current continuation | Check Linux scheduler counter semantics and host capability without changing kernel settings | complete | Official kernel sources and controlled same-CPU contention establish that task runqueue counters advance independently of `sched_schedstats` | Host uses Linux 6.8.0-147-generic with CONFIG_SCHED_INFO=y; kernel.sched_schedstats=0. Focused processes each record about 250 ms runtime and 249–250 ms runqueue wait. Native repetition does not run. |
| SPR-T6-I11-PREP | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I11-PREFLIGHT | Extend the existing boundary observer with task runtime, runqueue wait, and task-lifetime validation | complete | All 21 CPU and 29 compatibility baseline controls pass. All 37 final scheduler/CPU controls and 29 compatibility controls pass with current matching source hashes and zero memory events | The [preparation report](session-presentation-verification/integration/SUMMARY.md#writer-scheduler-attribution-preparation-2026-10-23) owns commands, controlled measurements, limits, and the prepared native command. Accounting boundaries prevent an exact storage remainder. Native attribution, overhead, historical causation, and series acceptance remain unverified. |
| SPR-T6-I11-RUN1 | SPR-T6-I6 diagnostic boundary | SPR-T6-I11-PREP; user approval on 2026-10-23 | Run one prepared 160×48 effects-on native observation and stop | complete | The single attempt fails at the unchanged five-second setup drain. It retains 1,712.627 ms runtime, 5.664 ms completed runqueue wait, 20,073 timeslices, and 212 pending operations. Cleanup drains the queue; the child exits 0 without forced termination | The [observed report](session-presentation-verification/integration/SUMMARY.md#native-writer-scheduler-observation-2026-10-23) owns commands, verified limits, nine matching source hashes, zero memory events, and causal limits. Navigation, resize, and complete-source checks do not run. Recorded scheduler wait does not account for the delay; storage, locks, interpreter waits, overhead, historical causation, and series acceptance remain unverified. The approved attempt is consumed; no second run occurs. |

### Isolated blocking attribution, 2026-10-23

This continuation compares identical synthetic writer operations with an idle
process and a Python CPU competitor. Output history A retains transaction and
receipt ownership. System-call traces cover isolated writers only. No native
repetition, runtime repair, deadline change, or acceptance renewal occurs.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I12-BASE | SPR-T6-I6 diagnostic boundary | SPR-T6-I11-RUN1; current continuation | Verify the unchanged isolated replay before adding controlled contention | complete | All five replays preserve 2,059 contiguous receipts and complete source bytes; limits hold and memory events stay zero | The [baseline record](session-presentation-verification/integration/writer-blocking-baseline.json) retains 1.848–2.152 s drains. Runtime and pytest tests remain unchanged; full-suite runs are excluded. |
| SPR-T6-I12-ISOLATE | SPR-T6-I6 diagnostic boundary; output-history A transaction owner | SPR-T6-I12-BASE | Compare isolated idle and Python-competitor replays; retain writer-only system-call durations and observer limits | complete | All six cases preserve identical operations, SQLite settings, receipts, source bytes, and writer cleanup | The [record](session-presentation-verification/integration/writer-blocking-verified.json) retains the traced thread case's failed five-second drain and successful cleanup. Untraced idle, thread, and process drains take 1.836 s, 4.385 s, and 1.913 s. Writer-lifetime trace totals do not identify a particular lock or prove native causation. |
| SPR-T6-I12-STACK | SPR-T6-I6 diagnostic boundary | SPR-T6-I12-ISOLATE | Attribute isolated writer synchronization calls through bounded C stack traces | complete | The single attempt fails its unchanged cleanup drain and writes no child result; no retry runs | The [failed record](session-presentation-verification/integration/writer-blocking-stack-failed.json) retains exit 1, zero memory events, and three trace hashes. `take_gil` resolves in local traces, but writer identity, receipts, source bytes, and per-writer attribution remain unverified. Narrow observation before repetition. |
| SPR-T6-I12-RECORD | SPR-T6 | SPR-T6-I12-ISOLATE; SPR-T6-I12-STACK | Record results, causal limits, handover, and skill hygiene | complete | Nine I12 source hashes, local links, report anchors, whitespace, compilation, Ruff, and skill links pass | The [report](session-presentation-verification/integration/SUMMARY.md#isolated-writer-blocking-attribution-2026-10-23) preserves both the failed drain with successful cleanup and the failed stack attempt. I13 later changes diagnostic code; historical native causation and series acceptance stay unverified. |

### Diagnostic failure retention, 2026-10-23

This continuation repairs the isolated diagnostic's missing failure result.
It changes no runtime or deadline and repeats no native or stack trace.
Output history A retains transaction and receipt ownership.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I13-BASE | SPR-T6-I6 diagnostic boundary | SPR-T6-I12-STACK; current continuation | Reproduce lost cleanup-failure evidence with controlled drain results | complete | A successful child writes its result; an injected cleanup failure omits it before repair | The [baseline](session-presentation-verification/integration/writer-blocking-retention-baseline.json) uses sixteen real-store operations, original finish logic, verified limits, and zero memory events. No tracing or native run. |
| SPR-T6-I13-FIX | SPR-T6-I6 diagnostic boundary | SPR-T6-I13-BASE | Retain bounded writer identity, drain state, and failure type before child exit; preserve failed parent results | complete | Original assertions still raise; atomic child results and failed parent records retain state without source text or exception messages | Original deadlines, receipt checks, and exception propagation remain. Failed child exits reach the parent record before `check_returncode` raises. |
| SPR-T6-I13-CONTROLS | SPR-T6-I6 diagnostic boundary | SPR-T6-I13-FIX | Verify success, initial false drain, cleanup failure, final shutdown failure, and failed child forwarding | complete | All seven controls pass; successful cases verify receipts and complete bytes; injected failures retain their stage and propagate | The [verified record](session-presentation-verification/integration/writer-blocking-retention-verified.json) retains nine matching hashes, verified limits, and zero memory events. Pytest is skipped because runtime and pytest tests remain unchanged. |
| SPR-T6-I13-RECORD | SPR-T6 | SPR-T6-I13-CONTROLS | Record repaired diagnostic behavior, stale hashes, next action, and skill hygiene | complete | Tracking, nine current hashes, local links, report anchors, compilation, Ruff, privacy, and skill links pass | Prior six-case results retain their historical script hash; native cause and series acceptance remain unverified. No native or stack repetition runs. |

### Bounded writer stack observation, 2026-10-23

This continuation verifies a fixed syscall bound on sixteen real-store
operations, then on the full isolated workload. It retains the writer native
ID, receipts, complete source, and shutdown. It repeats no native case or
unlimited stack replay.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I14-PREP | SPR-T6-I6 diagnostic boundary | SPR-T6-I13-CONTROLS | Prepare a 256-syscall stack cap with strict parser controls | complete | Seven parser controls distinguish interpreter-lock frames, other frames, incomplete calls, and frame truncation | The first probe exposes early tracer exit; `-D` retains actual child status. A delayed exit-7 control passes. Runtime and deadlines stay unchanged. |
| SPR-T6-I14-CONTROL | SPR-T6-I6 diagnostic boundary | SPR-T6-I14-PREP | Compare one sixteen-operation baseline with one capped thread-contention trace | complete | Both children preserve receipts, source, and shutdown; select trace by retained writer native ID and verify the cap | The corrected control passes with 256 complete calls and one incomplete boundary call; 65 of 92 writer calls resolve `take_gil`. Native causation remains unverified. |
| SPR-T6-I14-FULL | SPR-T6-I6 diagnostic boundary | SPR-T6-I14-CONTROL | Apply the verified syscall cap to one full isolated workload pair | complete | Both cases preserve 2,059 receipts, complete source, actual child exit 0, and writer shutdown | The [verified record](session-presentation-verification/integration/writer-stack-bound-verified.json) retains eight matching hashes, verified limits, and zero memory events. Drains take 3.077 s and 3.049 s; 59 of 90 writer call records resolve `take_gil`. Neither case reproduces the native timeout. |
| SPR-T6-I14-RECORD | SPR-T6 | SPR-T6-I14-FULL | Record evidence, attribution limits, next action, and skill hygiene | complete | Eight source hashes, three raw trace hashes, twelve-frame bounds, 267 local links, new anchors, compilation, Ruff, privacy, and skill links pass | The [report](session-presentation-verification/integration/SUMMARY.md#bounded-writer-stack-observation-2026-10-23) retains the failed launch-control attempt and both passing comparisons. Native writer targeting still needs preparation; native cause and series acceptance remain unverified. |

### Writer-targeted stack preparation, 2026-10-23

This continuation attaches the capped observer to the selected database's
writer thread. Output history A keeps transaction and receipt ownership.
Preparation must preserve deadlines, child status, and exception propagation.
No native repetition runs before separate WR-009 approval.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I15-BASE | SPR-T6-I6 diagnostic boundary | SPR-T6-I14-FULL | Run existing scheduler and forwarding controls before changing diagnostic dispatch | complete | Existing controls pass before and after the dispatch change under verified resource limits | The [preparation record](session-presentation-verification/integration/writer-targeted-prepared.json) retains both runs. Default pytest does not exercise standalone diagnostics; runtime and pytest tests remain unchanged. |
| SPR-T6-I15-PREP | SPR-T6-I6 diagnostic boundary | SPR-T6-I15-BASE | Attach only the selected writer with a temporary exact-tracer permission; retain bounded stacks and cleanup state | complete | Task attachment, database isolation, background initialization, permission revocation, and exception propagation have passing controlled evidence | Reuse I14's cap and parser; explicit observer-detach EOF handling passes ten parser controls and five retained traces. Five intercepted dispatch checks pass. No kernel setting or production code changes. |
| SPR-T6-I15-CONTROLS | SPR-T6-I6 diagnostic boundary | SPR-T6-I15-PREP | Verify task selection, cleanup, exceptions, bounded trace delivery, and PTY flag forwarding without native acceptance | complete | Seven writer controls and five forwarding checks pass after user approval on 2026-10-24 | [I19 evidence](session-presentation-verification/integration/writer-targeted-verified.json) closes the earlier verification gap. The two failed attempts remain historical evidence; native cause and overhead remain unverified. |
| SPR-T6-I15-RECORD | SPR-T6 | SPR-T6-I15-PREP; partial SPR-T6-I15-CONTROLS evidence | Record evidence, concrete native command, limits, next action, and skill hygiene | complete | Eleven current hashes, 276 local links, new anchors, compilation, Ruff, privacy, and skill links pass | The report separates preparation, partial runtime evidence, and unrun native acceptance. Request one third controlled run, with a native attempt only if separately or conditionally authorized and all controls pass. Memory additions are skipped because tracked owners contain the facts. |

### Independent installation verification, 2026-10-23

This continuation checks the tracked lock in a fresh source snapshot and
virtual environment. It uses the installer's `--extra all --locked` route,
first with local configuration, then without configuration in a separate
scratch process.
It leaves the pending third writer verification and native attempt stopped.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I16-INSTALL | SPR-T6 independent-installation exclusion | SPR-T6-I4 clean-source evidence | Install the tracked locked dependencies into new snapshot-local virtual environments | complete | Configuration-neutral `uv sync --extra all --locked` passes; keep local failure separate | The [record](session-presentation-verification/integration/independent-installation.json) retains local cutoff/build-policy resolution failure, passing neutral lock check, and successful `--no-config` install. Both 9,328-file source snapshots remain unchanged. No dependency update or fallback resolution. |
| SPR-T6-I16-CHECK | SPR-T6 independent-installation exclusion; durable capture owner | SPR-T6-I16-INSTALL | Check dependency consistency, isolated imports, and one archive-store owner file in the fresh environment | complete | All 116 installed distributions match the lock; isolated imports resolve inside the snapshot; six owner tests pass with zero failures, errors, or skips | Python 3.11.13; Textual 8.2.8; TTE 0.14.0; MCP 1.26.0. Dependency consistency passes. Tests use the snapshot's wrapper and one worker; no writer diagnostic or native acceptance repeats. |
| SPR-T6-I16-RECORD | SPR-T6 | SPR-T6-I16-INSTALL; SPR-T6-I16-CHECK | Record evidence, limits, remaining exclusions, handover, and hygiene | complete | Both 9,328-file snapshots, four input hashes per snapshot, six log hashes, 285 local links, new anchors, privacy, whitespace, and skill links pass | The [report](session-presentation-verification/integration/SUMMARY.md#independent-installation-verification-2026-10-23) separates neutral installation from local configuration failure. Installation alone does not prove full series acceptance. Memory additions are skipped because tracked evidence owns the facts. |

### Integration acceptance audit, 2026-10-23

This audit maps the twelve child criteria to their evidence and identifies
the work still required by SPR-T6. It changes no requirement or acceptance
threshold and starts no review loop or runtime repetition.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I17-AUDIT | All twelve child criteria; SPR-T6 | SPR-T6-I16 | Inspect child criteria, recorded checks, and current source provenance | complete | Twelve criteria have unique leaf owners and recorded synthetic acceptance; six evidence records are inspected | The [audit record](session-presentation-verification/integration/acceptance-audit.json) preserves failures and revision limits. No current runtime renewal occurs. Production source is unchanged since `c810f68e741` and matches both passing and failed writer-observation revisions. |
| SPR-T6-I17-SCOPE | SPR-T6 | SPR-T6-I17-AUDIT | Separate integration blockers, historical diagnoses, and requirements owned outside this series | complete | Final targeted controls, authorized native observation, and real-provider lifecycle remain integration gaps | The [audit report](session-presentation-verification/integration/SUMMARY.md#integration-acceptance-audit-2026-10-23) maps owners and next actions. Historical diagnoses, external performance gates, live-profile recovery, and local-config install failure retain their prior states. Writer rerun approval remains pending under WR-009. |
| SPR-T6-I17-RECORD | SPR-T6 | SPR-T6-I17-AUDIT; SPR-T6-I17-SCOPE | Record the audit and current stopping boundary in the handover and evidence report | complete | Twelve unique criterion owners, six evidence records, source-provenance checks, 237 local links, new anchors, privacy, and whitespace pass | Series completion remains unproven. This audit changes no requirement or child acceptance state. Skill and memory additions are skipped because existing guidance, records, and Git history own the facts. |

### Configured-provider prerequisites, 2026-10-23

This continuation checks the configured provider before attempting the
remaining real-provider lifecycle evidence. It exposes no credential or
endpoint identity and changes no infrastructure or shared configuration.
The pending writer reruns remain stopped.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I18-AVAILABLE | SPR-T6 real-provider lifecycle | SPR-T6-I17-SCOPE | Query the configured provider's model catalogue without inference or retries | complete | Both catalogue checks return HTTP 404, including production provider resolution; Runpod confirms the configured pod is stopped | The [record](session-presentation-verification/integration/provider-prerequisites.json) retains authenticated read-only control-plane evidence. Availability fails; lifecycle acceptance remains unverified. No credential or endpoint identity is retained. |
| SPR-T6-I18-RECORD | SPR-T6 | SPR-T6-I18-AVAILABLE | Record the actual prerequisite state and the next required action | complete | Provider-source hash, sanitized fields, 243 local links, new anchors, privacy, and whitespace pass | The [report](session-presentation-verification/integration/SUMMARY.md#configured-provider-prerequisites-2026-10-23) records the stopped pod, $1.19/hour compute rate, 60 GB network volume, and unverified data paths. Writer approval and provider availability/startup authorization are the remaining runtime prerequisites. No infrastructure mutation or inference runs. Skill and memory additions are skipped because existing guidance and tracked evidence own these facts. |

### Approved owner renewal, 2026-10-21

The user approves the third nine-target SPR-T4 owner selection under WR-009.
The saved command finishes in `run-u14628.service`, with one CPU, 2 GiB RAM,
zero swap, and serial files. Result: 343 passed, three failed, zero errors,
and zero skips. The new delayed-paint failure prevents acceptance renewal.
Source hashes match, and memory events stay zero. The range report owns
failure details; raw evidence stays in
`session-presentation-verification/geometry/range-approval-verification/`.

Read-only continuation identifies one mismatched paint during layout, after
reconciliation ends. The capacity notice disappears, and the scroll maximum
drops by three rows. The following paint restores all eligible code rows.
The earlier paint-checkpoint report records the same node and assertion
failing before range geometry; a shared cause remains unverified. The
[saved-frame diagnosis](session-presentation-verification/geometry/range/SUMMARY.md#saved-frame-diagnosis)
records the evidence and next check. SPR-T4 remains in progress. Further
test runs require WR-009 approval; no runtime change follows this inspection.

### Approved capacity-removal diagnostic, 2026-10-21

The user grants one controlled diagnostic under WR-009. It runs the existing
effects-enabled 80×24 delay node once through the canonical wrapper. The
30-second timeout, assertions, one CPU, 2 GiB RAM, zero swap, and priorities
stay unchanged. Observation adds no waits or forced layout calls. This
diagnostic does not authorize another owner selection or a runtime repair.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-CAP1 | TG-AC4; SPR-T4 | Saved-frame diagnosis and current approval | Trace capacity clearing, batch ownership, scroll clamps, and compositor maps in one mounted delay case | complete | One passed, zero failures, errors, or skips; 134 paints and one visible clearing. The trace confirms notice removal outside a batch, full reflow before a three-row scroll clamp, and stale geometry through the first subsequent paint. The unchanged eligibility check misses that delayed reveal. See the [controlled diagnostic](session-presentation-verification/geometry/range/SUMMARY.md#controlled-capacity-removal-diagnostic). The earlier assertion failure remains unexplained; acceptance does not renew. |

Evidence uses the fresh `range-capacity-removal-diagnostic` directory.
Source hashes match before and after; memory-event counters stay zero.
The prior failed renewal and all open acceptance gates retain their state.
No second test run or runtime repair follows this diagnostic. Skill history
records the stale-geometry check; memory additions are skipped because the
report and source history own the new facts.

### Independent source-row investigation, 2026-10-21

The continuation prepares an independent source-row check from retained
evidence. It runs no mounted test and changes no runtime owner. The
[range report](session-presentation-verification/geometry/range/SUMMARY.md)
owns the procedure and results. The earlier failure remains unexplained.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-CAP2 | TG-AC4; TVF-AC1; SPR-T4 | SPR-T4-CAP1 | Derive expected rows from retained source order, a pre-removal painted marker, and scroll displacement; run one approved unchanged-runtime mounted check | complete | The approved mounted diagnostic fails as expected: three absent markers and 14 displaced markers in frame 104; all 17 rows pass in frames 105 and 106. The original scenario and source-byte assertion pass. Source hashes match; memory events stay zero. The [mounted result](session-presentation-verification/geometry/range/SUMMARY.md#approved-mounted-source-row-result-2026-10-21) owns evidence. Historical assertion causation remains unverified; no runtime repair or owner renewal follows. |

The user grants WR-009 approval on 2026-10-21 for the prepared single-node
`capacity_probe.py --source-rows` diagnostic. The run records zero passed,
one failed, zero errors, and zero skips. SPR-T4-CAP2 completes as a diagnostic;
SPR-T4 and all acceptance gates retain their states. The WR-009 stop remains.
No runtime repair, owner renewal, or other mounted run follows this approval.

### Capacity-removal repair continuation, 2026-10-21

The user requests continuation from this index and the handover. This request
authorizes the next bounded notice-removal repair and its targeted checks.
The earlier failed renewal remains historical evidence. The controller's
existing geometry transaction owns compensation; no concept changes occur.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-CAP3 | TVF-AC1/AC2; TG-AC4; SPR-T4 | SPR-T4-CAP2 and current continuation | Clear the notice within the existing controller geometry transaction | complete | The independent baseline fails on three missing and 14 displaced rows. After repair, the isolated node passes all 17 rows in its first and next two paints, with exact source bytes. Both owner selections record 169 passed, the same two baseline failures, zero errors, and zero skips. Source and raw-input hashes match; memory events stay zero. The [range report](session-presentation-verification/geometry/range/SUMMARY.md#capacity-removal-repair-continuation-2026-10-21) owns evidence and exclusions. Broader renewal remains pending. |

The [range report](session-presentation-verification/geometry/range/SUMMARY.md)
owns commands, source hashes, and results. Use fresh evidence directories,
one CPU, 2 GiB RAM, zero swap, Nice=15, idle I/O, and serial files. Preserve
the default 30-second timeout. The whole repository suite is excluded under
the project's targeted TUI rule. A new failed final check stops renewal.
The broader nine-target selection, timing, PTY, startup, and recovery checks
remain outside this bounded repair. Earlier range evidence becomes stale
for the changed controller; passing targeted checks alone cannot close SPR-T4.

### Range renewal after capacity repair, 2026-10-21

The user requests continuation from this index and the implementation
handover. SPR-T4-CAP3 supplies the repaired controller and passing independent
source-row check. This continuation renews the remaining SPR-T4 evidence on
that candidate. It preserves the two recorded baseline failures and all
assertions, timeouts, and performance thresholds. A new failed check stops
renewal under WR-009. No runtime change is planned.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-RENEW1 | TG-AC2 through TG-AC4; SPR-T4 | SPR-T4-CAP3 | Renew the nine-target owner selection in a fresh evidence directory | complete | 344 passed, the same two baseline failures, zero errors, and zero skips. Source hashes match; memory events stay zero. The earlier delayed-paint node passes. Evidence: `range/renewal.json`. |
| SPR-T4-RENEW-BASE | TG-AC3 and TG-AC4; SPR-T4 | SPR-T4-RENEW1 without new failures | Repeat the scroll reproduction and three gap cases without TG-2, retaining the committed notice repair | complete | The corrected scroll probe passes four cases: ten unchanged-page passes and twelve equal anchors. Three baseline timing cases pass. The range report owns the renewed maximum and the initial missing-output-setting failure. |
| SPR-T4-RENEW2 | TG-AC4; SPR-T4 | SPR-T4-RENEW1 and SPR-T4-RENEW-BASE | Renew three fresh-process gap cases and the four-setting native PTY matrix | blocked | Six paired timing cases pass p95 checks, but the candidate maximum exceeds the renewed baseline. The range report owns exact values. PTY renewal does not run; WR-009 stops further checks. |
| SPR-T4-RENEW3 | TG-AC2 through TG-AC4; SPR-T4 | SPR-T4-RENEW1 and the SPR-T4-RENEW2 failure | Record the failed gate, update criterion evidence and hygiene, and commit evidence only | complete | Criterion results, sanitized measurements, handover, and new skill notes are recorded. Seven Markdown files pass 120 local link checks; whitespace and skill links pass. Inherited runtime changes stay outside the evidence commit. |

The [range report](session-presentation-verification/geometry/range/SUMMARY.md)
owns commands, source hashes, results, and exclusions. Owner checks use one
CPU and 2 GiB RAM. Timing and PTY checks use two CPUs and 6 GiB RAM. All
checks use zero swap, Nice=15, idle I/O, and serial test execution. The whole
repository and whole TUI suites remain excluded under the targeted TUI rule.
Startup remains DRAFT; SPR-T5 and SPR-T6 retain their pending states.
TG-AC3 requires both pre-code checks again because the committed notice
repair changes another runtime path. The earlier 43.09423398808576 ms
baseline stays historical; SPR-T4-RENEW-BASE supplies the current comparison.
The failed final gap check limits SPR-T4-RENEW3 to evidence and tracking.
No range runtime commit, PTY renewal, or further mounted check follows.

### Gap attribution continuation, 2026-10-21

The user requests continuation from this index and the handover. The failed
TG-AC4 comparison remains the acceptance result. Retained measurements have
aggregate paint gaps but no interval timestamps or work attribution. This
continuation records one instrumented candidate case and one baseline case
from the existing comparison snapshot. It changes no runtime, assertions,
timeouts, or thresholds. Instrumented results cannot renew acceptance.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-GAP1 | TG-AC4; SPR-T4 | SPR-T4-RENEW2 failed comparison and current continuation | Attribute measured paint intervals to synchronous layout, geometry work, garbage collection, and asynchronous pass spans in one candidate and one baseline case | complete | Both cases pass: 400 movements, zero failures, errors, or skips. Probe max, p99, and dropped-frame counts exactly match the benchmark. Each run has generation-2 collection in 15 of its 20 largest gaps. Source hashes match; memory events stay zero. The [range report](session-presentation-verification/geometry/range/SUMMARY.md#gap-attribution-continuation-2026-10-21) records limits and causal limits. |
| SPR-T4-GAP2 | TG-AC4; SPR-T4 | SPR-T4-GAP1 | Record findings, next bounded action, and evidence without changing acceptance | complete | Sanitized measurements and complete probe traces pass archive, raw-hash, resource, result, and privacy checks. Seven added links, Ruff, whitespace, and skill links pass. Both services exit. The failed comparison and every open acceptance gate remain unchanged; inherited runtime edits remain outside this evidence commit. |

### Paint-pipeline continuation, 2026-10-21

The user requests continuation from this index and the handover. This scope
records callback boundaries, timer deadlines, and batch depth under
`docs/motion-concept.md`, M-9, and the existing THQ-D14/THQ-D16 owners.
It changes diagnostic instrumentation only. The failed TG-AC4 comparison
remains the acceptance result; traced timings cannot renew that comparison.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-PIPE1 | TG-AC4; M-9; THQ-D14/THQ-D16 | SPR-T4-GAP2 and current continuation | Observe event-loop callbacks, screen timer deadlines, batch transitions, layout, collection, and paints in one candidate and one baseline case | complete | Both cases pass all 400 movements, zero failures, errors, or skips. Every paint has a containing callback; max, p99, and dropped-frame aggregates equal the benchmark. Source hashes match; memory events and CPU throttling stay zero. Observer retention limits causal use: collection overlaps all twenty largest gaps in both runs. |
| SPR-T4-PIPE2 | TG-AC4; SPR-T4 | SPR-T4-PIPE1 | Record causal findings, remaining uncertainty, evidence, and the next bounded action | complete | The [pipeline report](session-presentation-verification/geometry/range/SUMMARY.md#paint-pipeline-continuation-2026-10-21) records callback coverage and observer limits. Raw hashes, the selected-window archive, privacy checks, 119 local links, Ruff, compilation, whitespace, and skill links pass. All three services exit. The evidence commit excludes inherited edits. A bounded scalar observer must precede further causal tracing; runtime repair and acceptance renewal remain unsupported. |

### Bounded observer continuation, 2026-10-21

This continuation replaces retained diagnostic object graphs with fixed-capacity
scalar buffers before one candidate and one baseline case. M-9 and
THQ-D14/THQ-D16 retain ownership. The failed TG-AC4 comparison remains the
acceptance result. Runtime, collection policy, assertions, and thresholds stay
unchanged. Traced timings cannot renew acceptance.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-SCALAR1 | TG-AC4; M-9; SPR-T4 | SPR-T4-PIPE2 and current continuation | Replace observer retention with fixed scalar buffers; check capacity, round-trip values, and overflow rejection without mounting | complete | Exact nested values, booleans, and nulls round-trip. A 20,000-row check adds no retained object graph; bytearrays are untracked. Capacity and long-label overflow reject completeness. Ruff and compilation pass. |
| SPR-T4-SCALAR2 | TG-AC4; SPR-T4 | SPR-T4-SCALAR1 passes | Run one candidate and one baseline case with identical probe bytes and unchanged runtime snapshots | complete | Both cases pass all 400 movements, zero failures, errors, or skips. No buffer overflows; every paint has a containing callback; max, p99, and dropped-frame aggregates match exactly. Source hashes match; memory events and CPU throttling stay zero. |
| SPR-T4-SCALAR3 | TG-AC4; SPR-T4 | SPR-T4-SCALAR2 | Record diagnostic limits, source hashes, selected-window evidence, and hygiene | complete | The [bounded observer report](session-presentation-verification/geometry/range/SUMMARY.md#bounded-observer-continuation-2026-10-21) records scalar capacity and attribution limits. Candidate and baseline maxima are 45.675 and 36.093 ms. All 127 local links, Ruff, compilation, whitespace, privacy, and skill links pass. Acceptance stays failed; consecutive reconciliation layouts need retained-boundary analysis before any runtime repair. |

The range report owns commands, measurements, and exclusions. Both mounted
cases use two CPUs, 6 GiB RAM, zero swap, Nice=15, idle I/O, and serial
execution through the existing wrapper. Keep the benchmark's 600-second
timeout. Full suites, acceptance renewal, PTY, deployment, and recovery stay
outside this diagnostic scope.

### Retained-boundary analysis, 2026-10-21

The user requests continuation from this index and the handover. This scope
analyzes the existing scalar traces without mounting the app. Motion M-9
and THQ-D14/THQ-D16 retain ownership. The failed TG-AC4 comparison remains
the acceptance result. No runtime repair follows incomplete timer identity.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-BOUND1 | TG-AC4; M-9; THQ-D14/THQ-D16 | SPR-T4-SCALAR3 and current continuation | Relate retained callbacks, batches, timer deadlines, and consecutive layouts in the largest candidate and baseline gaps | complete | Archive and raw hashes, exact selected-window equality, callback nesting, and interval partitions pass. Both candidate layouts occupy one 30.626 ms callback across the next nominal timer deadline. Timer readiness and call sites remain unverified. The [boundary report](session-presentation-verification/geometry/range/SUMMARY.md#retained-boundary-analysis-2026-10-21) owns evidence. |
| SPR-T4-BOUND2 | TG-AC4; SPR-T4 | SPR-T4-BOUND1 | Record evidence, limits, next bounded action, and hygiene | complete | The boundary report and handover record the missing timer state and call sites. Offline checks, 132 local links, Ruff, compilation, privacy, whitespace, and skill links pass. Memory writes are skipped because tracked owners contain the facts. The commit includes evidence and new skill notes only. |

Full suites, mounted runs, acceptance renewal, PTY, deployment, and recovery
remain outside this analysis. Existing source hashes identify the recorded
runtime; offline evidence does not prove current runtime acceptance.

### Timer-state continuation, 2026-10-21

This continuation extends the bounded observer under motion M-9 and
THQ-D14/THQ-D16. It identifies the screen timer, its suspended state,
layout callers, and compositor callers. TG-AC4 remains failed. Diagnostic
timings do not renew acceptance. Runtime owners, assertions, and thresholds
remain unchanged.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-TIMER1 | TG-AC4; M-9; THQ-D14/THQ-D16 | SPR-T4-BOUND2 and current continuation | Extend scalar snapshots with timer identity, active/waiter/sleep/deadline state, layout call sites and scroll arguments, and paint callers | complete | The installed Textual 8.2.8 timer passes sleeping, ready, paused, and completed task checks. Caller and timer fields round-trip; retention and overflow checks, Ruff, and compilation pass. Buffers retain scalar values only. |
| SPR-T4-TIMER2 | TG-AC4; SPR-T4 | SPR-T4-TIMER1 passes | Run one candidate and one baseline diagnostic with identical observer bytes | complete | The initial pair passes 400 movements but stops caller selection at a forwarding method. The corrected pair passes another 400 movements, zero failures, errors, or skips. Hashes, aggregates, callback coverage, timer identity, and caller fields pass; buffer overflow, memory events, and CPU throttling stay zero. The 600-second timeout and verified resource limits stay unchanged. |
| SPR-T4-TIMER3 | TG-AC4; SPR-T4 | SPR-T4-TIMER2 | Record timer and caller evidence, causal limits, next action, and hygiene | complete | The [timer report](session-presentation-verification/geometry/range/SUMMARY.md#timer-state-continuation-2026-10-21) records both pairs and the offline caller repair. Corrected maxima are 38.386 / 43.000 ms; both snapshots show the same geometry and queued-paint path. Archive, raw/source hashes, aggregates, overflow, resource, privacy, Ruff, compilation, 142 local links, whitespace, and skill links pass. Historical causation and a safe repair remain unverified. Acceptance stays failed; the commit excludes inherited edits. |

### Geometry publication boundary assessment, 2026-10-21

The user continues from the timer handover. This task inspects retained
traces and source offline before selecting a scheduling repair. The
[paint-checkpoint contract](2026-10-20-transcript-paint-checkpoints-spec.md#tpc-1--paint-between-accumulated-short-work-units)
owns safe publication; THQ-D14 retains its indivisible final transaction.
No mounted run, runtime edit, concept amendment, or acceptance renewal
belongs to this assessment.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-PUB1 | TG-AC4; TPC-1/TPC-2; THQ-D14/THQ-D16 | SPR-T4-TIMER3 and current continuation | Inspect retained geometry callers and Textual queued compositor publication; identify a compatible scheduling boundary or a concrete contract blocker | complete | Raw provenance and source-boundary checks pass. Both snapshots record 400 queued compositor calls in a later slice. Controlled installed-Textual checks and seven guards pass. The [publication report](session-presentation-verification/geometry/range/SUMMARY.md#geometry-publication-boundary-assessment-2026-10-21) recommends existing checkpoints before reasoning commit and before the next slice; mounted safety and latency remain unverified. |
| SPR-T4-PUB2 | TG-AC4; SPR-T4 | SPR-T4-PUB1 | Record the bounded repair recommendation, verification limits, and hygiene | complete | The report, handover, and offline result record source hashes, the next mounted regressions, and the bounded repair. Offline checks, seven guards, Ruff, compilation, 153 local links, whitespace, and skill links pass. Memory writes are skipped because tracked owners contain the facts. TG-AC4 stays failed; inherited edits remain outside this task. |

### Reasoning publication repair, 2026-10-21

This continuation tests the bounded recommendation from SPR-T4-PUB1.
[TPC-1/TPC-2](2026-10-20-transcript-paint-checkpoints-spec.md) own paint
service, source compensation, and request validation. Motion M-9 and
THQ-D14 retain the frame owner and indivisible final transaction. Historical
TG-AC4 evidence stays failed until renewed. The candidate fails mounted
reading-source safety and is removed. The retained runtime matches the
continuation baseline; candidate results do not renew earlier acceptance.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-PUBFIX1 | TPC-AC1–AC4; TG-AC3 | SPR-T4-PUB2; current continuation | Record the unchanged-runtime owner baseline and reproduce missing reasoning publication checkpoints in mounted regressions | complete | Baseline: 455 passed, four failed, one Ruff-path skip. The final eleven-case explicit diagnostic fails before repair, including two source-only cases independent of missing paint service. See the [mounted report](session-presentation-verification/geometry/range/SUMMARY.md#mounted-publication-safety-blocker-2026-10-21). |
| SPR-T4-PUBFIX2 | TPC-AC1–AC4; TG-AC3 | SPR-T4-PUBFIX1 | Add the existing checkpoint before reasoning commit and before the following slice, preserving validation and geometry transactions | blocked | Candidate: seven passed, four reading-source failures, zero errors or skips. Both reading sizes publish displaced source rows; the inherited runtime does too. Candidate removed; both runtime files equal their inherited bytes. Next: explain intermediate extent reduction before choosing a safe publication repair. |
| SPR-T4-PUBFIX3 | TG-AC4; SPR-T4 | SPR-T4-PUBFIX2 safety result | Record the stopped candidate, verification limits, handover, and skill hygiene | complete | The [record](session-presentation-verification/geometry/range/publication-mounted.json) preserves all attempts and the paired source-only observations. Timing, PTY, and another owner selection do not run after reading safety fails. TG-AC4 stays failed; all earlier exclusions remain open. |

### Reading extent investigation, 2026-10-21

This continuation follows SPR-T4-PUBFIX2's removed candidate. TPC-2 owns
source-row preservation; TPC-1 and THQ-D14 retain both geometry transactions.
The current request authorizes a bounded diagnosis and a repair only if the
existing contracts cover it. No timing or PTY renewal precedes reading safety.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-EXTENT1 | TPC-AC2; TG-AC3 | SPR-T4-PUBFIX2; current continuation | Trace old and staged body extents, anchor resolution, and layout bounds in the two existing source-only cases | complete | Both corrected diagnostic cases reproduce the known failure. Region height falls from 45 to 26 rows with equal segments, then returns to 45. The existing `_order_children` adds 19 paragraph gaps only in the final transaction. See [extent evidence](session-presentation-verification/geometry/range/extent.json). The first probe fails on an incorrect anchor field; it supplies no causal evidence. |
| SPR-T4-EXTENT2 | TPC-AC1–AC4; TG-AC3 | SPR-T4-EXTENT1 | Apply `_order_children` to hidden staged regions before commit; reuse the two publication checkpoints outside existing transactions | complete | Both permanent regressions fail before repair and pass after repair. All eleven publication diagnostics pass. Final owner selection: 458 passed, four unchanged failures, zero errors or skips; matching hashes and zero memory events. The baseline geometry-ledger failure does not repeat; its cause stays unverified. Four identical git-poll teardown errors occur before and after repair. See the [extent report](session-presentation-verification/geometry/range/SUMMARY.md#reading-extent-repair-2026-10-21). |
| SPR-T4-EXTENT3 | SPR-T4 | SPR-T4-EXTENT2 result | Record evidence, exclusions, handover, and skill hygiene; commit only this continuation | complete | Source and archive hashes, resource limits, 170 local file links, Ruff, whitespace, privacy, source-row traces, and skill links pass. Memory writes are skipped because tracked owners contain the facts. The selective commit excludes inherited edits. TG-AC4 remains failed until separate renewal. |

### Renewal after publication repair, 2026-10-21

This continuation refreshes the pre-TG-2 comparison with the committed notice
and publication repairs. TG-AC3 owns the repeated scroll reproduction and
three baseline gap cases. TG-AC4 owns the three candidate cases and their
maximum-gap comparison. Assertions, workloads, timeouts, and thresholds stay
unchanged. Instrumented timings cannot supply acceptance.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-POST1 | TG-AC3; SPR-T4 | SPR-T4-EXTENT3; current continuation | Refresh the comparison snapshot without TG-2; verify imports, committed repairs, source hashes, and unchanged test bytes | complete | Snapshot imports its three runtime modules from `11379ac4493`; committed repairs remain present and TG-2 stays absent. Shared test and fixture hashes match. Initial preparation checks required the untracked venv link and corrected the notice assertion's receiver; neither starts pytest. |
| SPR-T4-POST2 | TG-AC3/TG-AC4; SPR-T4 | SPR-T4-POST1 | Renew baseline scroll reproduction and three fresh-process gap cases, then three candidate gap cases | complete | Baseline scroll: four passed, zero failures, errors, or skips; twelve equal anchors and ten unchanged-page passes. All six timing cases pass p95, but the maximum-gap comparison fails. See the [renewal report](session-presentation-verification/geometry/range/SUMMARY.md#renewal-after-publication-repair-2026-10-21). |
| SPR-T4-POST3 | TG-AC2–TG-AC4; SPR-T4 | SPR-T4-POST2 passes | Renew affected owner checks and the four-setting native PTY matrix | blocked | The renewed gap comparison fails TG-AC4. WR-009 stops runtime checks; owner and PTY renewal do not run. Next: attribute the excess on the repaired publication path before renewal. |
| SPR-T4-POST4 | SPR-T4 | Results from preceding tasks | Record evidence, criterion states, exclusions, and hygiene; commit only this continuation | complete | Source, shared-fixture, archive, raw-input, resource, and privacy checks pass; memory events stay zero. All 146 local links, Ruff on the collector, whitespace, and shared skill links pass. Task services exit. Evidence and tracking record the failed gate and unrun checks; the evidence commit excludes inherited edits. |

Use the existing bounded runners with serial execution, zero swap, Nice=15,
and idle I/O. Timing uses two CPUs and 6 GiB RAM; owner checks use one CPU
and 2 GiB RAM. This evidence-only continuation excludes production edits,
the whole repository and TUI suites, startup, deployment, and recovery.
No added or changed test requires an isolated test run.

### Interleaved gap diagnostic, 2026-10-21

The user selects one interleaved WR-009 diagnostic. It tests whether the
SPR-T4-POST2 excess is a real shift or run-order noise. It cannot renew
TG-AC4 and changes no runtime, test, workload, or threshold.

| Task | Owner | Dependency | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| SPR-T4-MIX1 | TG-AC4; SPR-T4 | SPR-T4-POST4; user selection | Run eight baseline and eight candidate gap cases in `BCCB` order with unchanged limits; compare by exact permutation tests | complete | All sixteen pass p95 with zero failures, errors, or skips; hashes match; memory events and throttling stay zero. Candidate run maxima are +2.1 ms by mean (p = 0.052); p99 is unchanged; CPU time is +10.9% (p = 0.0002). The literal largest-value rule passes this sample. See the [interleaved report](session-presentation-verification/geometry/range/SUMMARY.md#interleaved-gap-diagnostic-2026-10-21). |
| SPR-T4-MIX2 | TG-AC4; SPR-T4 | SPR-T4-MIX1; user approval of the amendment | Amend TG-AC4: replace the largest-value comparison with a noise-robust rule | complete | The user approves the amendment on 2026-10-21; the [range spec](2026-10-20-transcript-geometry-range-spec.md) TG-AC4 owns the rule. The [geometry review record](2026-10-20-transcript-geometry-spec.md#review-record) records the approval without a review pass. The range child stays APPROVED because geometry identity and accounting do not change. SPR-T4-MIX1 chose the rule, so it cannot renew TG-AC4. |
| SPR-T4-MIX3 | TG-AC2–TG-AC4; SPR-T4 | SPR-T4-MIX2 approved | Renew TG-AC4 with a fresh 16-run interleaved sample under the amended rule, then the nine-target owner selection and the four-setting native PTY matrix | complete | All sixteen gap runs pass p95; the candidate median run maximum is +0.719 ms over baseline; the largest is 38.850 ms. The owner selection has two baseline failures and two setup-timeout flakes that each pass two isolated reruns. All four PTY settings pass after one setup flake passes two reruns. See the [renewal](session-presentation-verification/geometry/range/SUMMARY.md#tg-ac4-renewal-and-owner-and-pty-checks-2026-10-21) and [record](session-presentation-verification/geometry/range/mix3.json). |
| SPR-T4-MIX4 | SPR-T4 (optimization; not an acceptance gate) | SPR-T4-MIX1; WR-009 approval | Profile CPU in one baseline and one candidate run to locate the +10.9% cost | pending | A per-function CPU difference names the TG-2 path. Unverified guesses: the slot preparation worker or weighted scrollbar mapping. Can run in parallel with SPR-T4-MIX3; it does not block acceptance. |

## Integration and acceptance

Rendering, persisted-hint, and range geometry acceptance pass; startup
remains unverified. The
final series integration check uses
a synthetic saved session with long reasoning, mixed prose and code, fallback
segments, and an MCP server held pending. Browse and resize before discovery
settles; move between old and new transcript pages; then submit one prompt.
Verify the child's source, geometry, readiness, and cancellation criteria
together. Use Textual and a real PTY; no provider request is required for the
synthetic check. Real-provider behavior stays explicitly unverified until run.

## Open decisions

Child documents state the recommended behavior. Existing DRAFT concept
clauses and resume-readiness proposals retain their status. A missing concept
does not block review; conflicting ownership or unresolved behavior does.
No concept amendment, production change, or data migration is authorized by
this index.

## Drafting verification

The four new documents have the required DRAFT, not-started, and unverified
headers. All 20 relative file/anchor links pass the local checker.
`git diff --check` and `agents-links check` pass. The canonical TUI skill
records the outside-page-root fixture and unchanged-scroll checks. Project,
feedback, user, and reference memory updates are skipped because this task
adds no fact absent from the source, specs, evidence, or recorded history.

The retained changes are documentation only. No final runtime suite or PTY
acceptance runs after the user selects drafting; there is no retained runtime
change to verify. The whole repository suite is also excluded under the
project's targeted TUI test rule. The earlier baseline and diagnostic
failures remain recorded above. No approval or production readiness follows
from document checks.

## Rendering continuation verification, 2026-10-20

SPR-T2 and SPR-T2-COPY pass their child criteria. The
[verified report](session-presentation-verification/rendering/SUMMARY.md)
records the baseline, intermediate failures, corrected paging diagnostic,
final owner selection, four-setting terminal matrix, and exclusions.
The earlier drafting-only record above remains historical evidence.
At the rendering stopping point, geometry, startup, SPR-T6, earlier paint
gates, clean-checkout verification, real providers, and historical fallback
causes remain unverified. The geometry continuation below updates that scope.

## Geometry continuation, 2026-10-20

The user authorizes SPR-T3 continuation and reads beyond 25 files for geometry
implementation and verification. The approved hints child owns TG-AC1.
The start tree is `7f5064a7277`; prior rendering and timer repairs are committed.
The baseline runs six owner files serially through the canonical test wrapper.
The runner verifies CPUQuota=100%, MemoryMax=2G, MemorySwapMax=0, Nice=15,
and idle I/O before starting tests. Existing untracked evidence stays local.
SPR-T4's causal reproduction and gap baseline must precede its production code.
The baseline records 265 passed and two failed, with zero skips; both failures
also fail individually. The first final selection stops at a new immediate
close-ledger assertion. The corrected test waits for the existing hint writer,
as the pending-worker contract requires. Its isolated check and the held-write
check pass. The user authorizes a third owner selection under WR-009 on
2026-10-20. That selection passes all 22 geometry cases and records 288 passed,
two unchanged baseline failures, and zero errors or skips. Source hashes match;
memory events stay zero. SPR-T3 is complete with TG-AC1 passed. The
[report](session-presentation-verification/geometry/SUMMARY.md) preserves
earlier results and exclusions. SPR-T4 is the next approved scope; its causal
reproduction and three-run gap baseline remain unrun. Startup, SPR-T6,
earlier paint gates, providers, clean-checkout checks, fallback causes, the
SPR-T3 spacer-state check, and recovery procedures remain unverified.

## Range pre-code continuation, 2026-10-20

The user requests SPR-T4's scroll reproduction and gap baseline. The baseline
revision is `a47f64b9baa`, with no TG-2 runtime change. SPR-T4's table row owns
these steps and their order. Reconstruct the recorded 300-entry reasoning
page, fix the selected page, and observe repeated reconciliation at both
terminal sizes. Record scroll, extent, source anchor, range totals, and
restoration calls. If the causal path lies outside estimates, stop SPR-T4
under TG-AC3 and return the cause to its owner. Record three fresh-process
THQ-D14 gap cases before TG-2 code, without diagnostic instrumentation.
Use the existing bounded runner with two CPUs, 6 GiB RAM, zero swap,
Nice=15, idle I/O, and one serial test worker. Keep the benchmark's existing
600-second timeout and latency thresholds. Production code, archive data,
and dependencies stay unchanged in this baseline task. Full-suite checks
are excluded because this task changes no production code and project rules
require targeted TUI checks. Record the results in the geometry evidence
folder, then update the range evidence table and this handover.

The first gap case fails before measurement: the shared `setup_window`
fixture lacks `pinned()`, which reasoning-region retirement calls. Both
cycles have null timing values. The user authorizes the prepared fixture
repair and all three gap measurements. Before the repair, the shared window
owner file passes 65 tests with zero skips. The repair binds the production
`TranscriptService.pinned` method and supplies `service.app`; it changes no
production code. Four strengthened scroll cases pass individually before
that repair. Window-only cases have six unchanged passes with equal scroll,
height, and source anchors. The full-app 160×48 probe can change pages;
those passes keep their source but are excluded from unchanged-page evidence.
All three repaired gap cases pass p95 with zero skips. Their largest frame
gap is 43.09423398808576 ms, the raw TG-AC4 comparison baseline. THQ-D6
retains its separate 33 ms gate; it stays open. Final verification passes 69 tests with zero failures, errors, or skips.
Source hashes match the timing runs, and memory events remain zero. The [range baseline report](session-presentation-verification/geometry/scroll-baseline/SUMMARY.md)
owns the command, measurements, and exclusions. Next: TG-2 slot estimates
and correction inputs; no production implementation belongs to this baseline.

### SPR-T4 implementation continuation

The user requests continuation from `c79cc1a380b` on 2026-10-20. The
[range child](2026-10-20-transcript-geometry-range-spec.md) owns TG-AC2
through TG-AC4. The approved scope adds charged slot estimates,
descriptor-only preparation, guarded corrections, weighted scrollbar
mapping, and drag deferral. Existing restoration owns source compensation.
The slot table is memory only; no archive migration or deployment runs.

The fresh continuation baseline passes 87 tests with zero skips. Discovery
records 336 passed, eight failed, and zero skips. Six failures are new;
their focused repairs pass. Correction-only passes now retain the selected
page and request. Foreground-task completion and table-bound publication
prevent early preparation. Unchanged spacer content causes no extra layout.

The second nine-target owner selection ends on 2026-10-21 with 341 passed,
three failed, and zero skips. Source hashes match before and after; every
memory-event counter is zero. Two failures match the continuity baseline.
One scroll integration test still fails. It also fails alone; traces pass
and do not prove its cause. The trace records only foreground extent calls,
so evidence does not support the suspected optional-caller fixture conflict.

Two added regressions fail before repair. An unpublished entry constructs
an invalid hint key. A pass that starts pinned receives an unpin during its
held read, then changes estimates without a reading anchor. Preparation
now leaves unpublished slots on the existing missing-value average. Before
applying pending estimates, the full pass captures the reader if the user
unpins. Both regressions and the original integration node pass after repair.
The geometry file now has 47 cases, including these two implementation
regressions. The earlier 45-case result predates these final repairs.

All three renewed timing runs pass p95 after the final repairs; their
largest gap is 40.792421001242474 ms.
The raw comparison limit remains 43.09423398808576 ms; the independent
33 ms paint gate remains open. The three repair-confirmation nodes and all four renewed PTY settings pass
with zero skips. Their source hashes match the current tree. The [range report](session-presentation-verification/geometry/range/SUMMARY.md)
owns commands, source hashes, compressed frames, failures, and exclusions.

SPR-T4 completes on 2026-10-21. The [renewal](session-presentation-verification/geometry/range/SUMMARY.md#tg-ac4-renewal-and-owner-and-pty-checks-2026-10-21) owns the passing
TG-AC4 sample, owner selection, and PTY matrix. The delayed-paint failure
from the third owner selection passes in all later selections; its cause
stays unverified. Assertions, timeouts, and performance thresholds stay
unchanged.

An extra 100×32 native resize changes app size without delivering an
output-pane resize. SPR-T6 owns that shared-app investigation; its cause
remains unverified. The required range matrix is 80×24 ↔ 160×48.
Startup review passes at pass 16; implementation awaits explicit authorization.
Series integration, earlier paint gates, providers, clean-checkout checks,
historical fallback
causes, the SPR-T3 spacer state, recovery, and full suites remain unverified.

## Authorized local verification, 2026-10-24

The user approves the pending writer checks and supplies localhost for real
provider verification. Runpod is excluded. Existing acceptance owners and
deadlines remain unchanged. Provider inference can take up to ten minutes;
this operational bound does not replace a product acceptance threshold.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I19-CONTROLS | SPR-T6-I15-CONTROLS | User approval on 2026-10-24 | Run the third targeted writer verification once | complete | Seven writer controls and five forwarding checks pass | [Targeted record](session-presentation-verification/integration/writer-targeted-verified.json); prior failures remain recorded. |
| SPR-T6-I19-NATIVE | SPR-T6-I6 diagnostic boundary | SPR-T6-I19-CONTROLS | Run one 160×48 effects-on case with targeted stacks and CPU observations | complete | The five-second setup drain fails with 77 pending operations; cleanup completes and targeted observation passes | [Targeted record](session-presentation-verification/integration/writer-targeted-verified.json); the approved attempt is consumed. Navigation and resize checks do not run. |
| SPR-T6-I19-PROVIDER | SPR-T6 real-provider lifecycle | User localhost instruction | Verify a real local-provider turn through public Textual startup in an isolated profile | complete | One real API call completes in 71.151 s; exact response is saved and visible after return to live; `/status` and `/quit` pass | [Local record](session-presentation-verification/integration/local-provider-verified.json). The first attempt retains a viewport-assumption failure after successful inference. No Runpod action. |
| SPR-T6-I19-RECORD | SPR-T6 | SPR-T6-I19-NATIVE; SPR-T6-I19-PROVIDER | Record evidence, limits, remaining gaps, and hygiene | complete | Sanitized records, source hashes, links, compilation, focused Ruff, skill links, and whitespace pass | [Report](session-presentation-verification/integration/SUMMARY.md#authorized-local-verification-2026-10-24). Writer acceptance remains failed. Memory additions are skipped because code and tracked records own the facts. |

## Explicit fallback observation, 2026-10-24

The continuation follows the attached recommendation to check fallback before
further writer work. SR-AC3 in the [regions child](2026-10-20-session-rendering-regions-spec.md#sr-3--preserve-projection-semantics-and-explicit-fallback)
owns fallback behavior. `docs/streaming-concept.md` I-1 and I-2 own archive
delivery boundaries. This diagnostic preserves parser admission and stored
projections. It uses synthetic temporary archives and mounted Textual checks;
it does not repeat the consumed native writer attempt or call a provider.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I20-PROBE | SR-AC3; SPR-T6 | SPR-T6-I19 | Observe parser fallback entry, stored markers, and resumed presentation for ordinary and oversized inputs | complete | All four cases and 52 body visits pass; ordinary streams have zero fallback events, segments, or notices; oversized controls enter fallback at 8,305 bytes against the 8,192-byte bound | [Verified record](session-presentation-verification/integration/fallback-verified.json) preserves hashes and limits. Both sizes preserve painted bold, syntax colors, complete reasoning copy, assistant source, prose recovery, and immutable resumed projections. |
| SPR-T6-I20-RECORD | SPR-T6 | SPR-T6-I20-PROBE | Record current evidence, exclusions, source hashes, and hygiene | complete | Final diagnostic, preparation history, compilation, Ruff, local links, whitespace, and skill links pass | [Report](session-presentation-verification/integration/SUMMARY.md#explicit-fallback-observation-2026-10-24) separates four failed probe preparations from final passing evidence. Historical fallback causes, effects-on native rendering, and writer acceptance retain their previous states. Further native repetition needs WR-009 approval. Memory additions are skipped because tracked owners contain all new facts. |

## Retained writer trace attribution, 2026-10-24

This read-only continuation quantifies the existing I19 trace. It does not
repeat native acceptance or change the parser, writer, observer, or deadline.
Existing stack and duration parsers remain the classification owners.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I21-TRACE | SPR-T6-I6 diagnostic boundary | SPR-T6-I19-NATIVE | Verify the retained raw trace hash and aggregate recorded syscall duration by existing stack classification | complete | All 256 complete calls match I19; 218 calls with interpreter-lock frames total 86.609 ms; all calls total 2,557.252 ms, including a leading 2,016.435 ms wait | [Aggregate record](session-presentation-verification/integration/writer-trace-attribution.json). The lifetime cap and absent per-call timestamps prevent drain alignment or whole-drain attribution. |
| SPR-T6-I21-RECORD | SPR-T6 | SPR-T6-I21-TRACE | Record reproducible analysis, source provenance, and attribution limits | complete | Input hashes, counters, duration sums, source provenance, local links, whitespace, privacy, and skill links pass | [Report](session-presentation-verification/integration/SUMMARY.md#retained-writer-trace-attribution-2026-10-24) identifies drain-aligned trace timing and observer-cost separation as missing evidence. No runtime repair or native repetition follows. Memory additions are skipped because tracked owners contain the facts. |

## Writer timing preparation, 2026-10-24

I21 identifies absent call timestamps as a concrete attribution gap. This
preparation changes only standalone diagnostics. It records epoch timestamps
with bracketed monotonic anchors at attachment and selected drain boundaries.
The existing stack parser remains the classification owner. Existing deadlines,
syscall/frame caps, task selection, permission revocation, and failure
propagation remain required. Native observer cost and cause remain unverified.
No native repetition is authorized by this preparation.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I22-BASE | SPR-T6-I15-CONTROLS | SPR-T6-I21 | Run unchanged writer and forwarding controls before diagnostic changes | complete | Seven writer controls and five forwarding checks pass under the existing verified resource boundary | [Prepared record](session-presentation-verification/integration/writer-timing-prepared.json). Default pytest does not exercise standalone diagnostics. |
| SPR-T6-I22-PREP | SPR-T6-I6 diagnostic boundary | SPR-T6-I22-BASE | Add timestamp normalization and bracketed boundary anchors without changing native dispatch | complete | Fifteen controls reject malformed timestamps, preserve stack parsing, identify clock-offset changes, and keep mapping uncertainty explicit | `writer_timing.py` owns epoch decoding and clock mapping; the existing stack parser retains classification. Raw traces remain local. |
| SPR-T6-I22-VERIFY | SPR-T6-I15-CONTROLS | SPR-T6-I22-PREP | Verify timed synthetic traces and existing controlled writer cases once | complete | All 29 controls pass: fifteen timing cases, seven writer cases, five forwarding checks, actual CPU nesting, and injected drain failure | [Prepared record](session-presentation-verification/integration/writer-timing-prepared.json). No public app or native geometry case runs; memory-limit events stay zero. |
| SPR-T6-I22-RECORD | SPR-T6 | SPR-T6-I22-VERIFY | Record evidence, stale historical diagnostic hashes, next approval boundary, and hygiene | complete | Source hashes, limits, controls, compilation, Ruff, links, privacy, and skill hygiene pass | [Report](session-presentation-verification/integration/SUMMARY.md#writer-timing-preparation-2026-10-24). Native overhead and historical cause stay unverified. Memory additions are skipped because tracked owners contain all new facts. |
| SPR-T6-I22-NATIVE | SPR-T6-I6 diagnostic boundary; SPR-T6 | SPR-T6-I22-VERIFY; goal verification authorization | Run one 160×48 effects-on pair without observers and with prepared CPU/stack timing | complete | Both cases pass setup, four navigation phases, resize, delayed reads, and source checks; the timed writer drains in 3.897 s and exits cleanly | All 256 timed calls precede the setup drain; tracer exit is zero at drain entry. The unobserved harness omits child-exit evidence; I23 closes that gap. A single pair does not establish an overhead distribution or historical causation. |

## Native shutdown evidence repair, 2026-10-24

The first unobserved case passes runtime checks, but the harness discards
child-exit status and permits immediate termination. The observed path
already permits a five-second cleanup grace. This diagnostic-only repair
applies that existing grace and exit assertion to every mode. The writer's
five-second drain deadline remains unchanged.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I23-EXIT | SPR-T6 integrated lifecycle | SPR-T6-I22-NATIVE | Retain and assert actual child exit for unobserved native cases | complete | The renewed case fails the original five-second setup drain, records child exit zero without parent termination, and preserves parent failure exit one | Five forwarding checks, Ruff, and whitespace pass. The diagnostic repair preserves failure instead of labeling cleanup as acceptance. Native acceptance fails; navigation does not run. |
| SPR-T6-I23-RECORD | SPR-T6 | SPR-T6-I23-EXIT | Record both original native cases, trace coverage limits, renewed exit evidence, and hygiene | complete | Three outcomes retain artifact hashes, resources where recorded, exact child status, and source provenance | [Native comparison](session-presentation-verification/integration/writer-native-comparison.json). The timed trace finishes before the setup drain. The renewed unobserved failure proves that observer presence is not required for this delay. Native memory-event counters were not retained. |

## First-drain trace preparation

I23 reproduces the five-second setup failure without writer observers. I22's
timestamped trace exhausts its cap before that drain. Move the next bounded
trace to the first selected drain so the trace covers the relevant interval.
Count attachment time inside the caller's unchanged deadline; do not extend
the timeout. Keep the current task-selection, syscall/frame caps, permission,
exception, and shutdown contracts. The goal verification waiver applies.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I24-PREP | SPR-T6-I6 diagnostic boundary | SPR-T6-I23 | Prepare optional attachment at the first selected drain | complete | All 36 controls pass, including exact caller-deadline preservation, CPU nesting, receipts, source, permission failure, missing drain, and cleanup | A negative control exposes cleanup under a held condition; cleanup now runs after patch restoration and condition release. A fixture assumption about short competitor lifetime is corrected; constructor-mode interpreter-lock checks remain. No production change. |
| SPR-T6-I24-NATIVE | SPR-T6-I6 diagnostic boundary; SPR-T6 | SPR-T6-I24-PREP | Observe one native first-drain interval after controls pass | complete | Native setup, navigation, resize, delayed reads, source, and child exit pass. Attachment takes 32.205 ms within the original deadline; the inner drain takes 4,600.180 ms and empties 2,054 pending operations | [Observed record](session-presentation-verification/integration/writer-drain-observed.json). Captured calls overlap the drain for 641.124 ms; 144 interpreter-lock calls total 117.022 ms of syscall time. The trace does not cover the whole drain. Both source hashes and zero memory events pass; historical cause and overhead remain unverified. |

## Main-thread setup profiling

The first-drain trace now covers the correct interval but remains a capped
sample. Before choosing a runtime repair, identify which main-thread work
competes with the writer during setup. The existing display callback already
coalesces updates; condition notifications require separate evidence.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I25-PROFILE | SPR-T6-I6 diagnostic boundary | SPR-T6-I24-NATIVE | Profile main-thread CPU only during the original setup drain in the synthetic native case | complete | Eight forwarding checks pass. The profile retains 6,095,405 calls and 3,823.189 ms of main-thread CPU; the unchanged setup assertion fails with 1,206 operations pending, followed by clean child exit | [Profile record](session-presentation-verification/integration/writer-setup-profile.json). Layout and compositor work dominate the sampled main-thread paths. Raw profiles stay local and worker execution is absent from the profile. This is not latency acceptance or historical-cause proof. |

## Partial-commit notification experiment

The profiled setup spends most main-thread work in required geometry and
paint paths. TPC-1 still requires those checkpoints. A narrower candidate
is `ArchiveWriter._run` waking drain waiters after every partial commit,
although `drain` returns only when the queue empties. This experiment
suppresses those partial writer notifications only in the synthetic setup.
It does not establish safe producer backpressure or authorize a production
change. Preserve failure, stopping, and final-empty notifications.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I26-NOTIFY | SPR-T6-I6 diagnostic boundary | SPR-T6-I25-PROFILE | Measure a synthetic setup with partial commit notifications suppressed | complete | Five notification controls pass. Forward comparison: quiet 3.819 s, baseline 4.270 s. Reverse comparison: baseline fails at five seconds with four pending, quiet passes at 4.148 s. All actual child exits are zero without termination | [Comparison record](session-presentation-verification/integration/writer-notification-comparison.json). Quiet cases suppress 2,050 and 2,056 notifications. Producer-capacity safety remains unverified for the diagnostic; I27 preserves that contract in production. |

## Writer condition notification repair

Two comparison orders favor suppressing partial-commit wakeups: 3.819 s
versus 4.270 s, then 4.148 s versus a failed five-second baseline with four
operations pending. The diagnostic does not preserve producer-capacity
notifications and must not become the production implementation. Preserve
that behavior with a count of submitters waiting on the writer condition.
Notify after a partial commit when submitters wait; otherwise notify when
the queue empties. Admission, durable receipts, deadlines, retry, failure,
and stopping behavior retain their existing owners in `ArchiveWriter`.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I27-BASE | SPR-T6 writer integration; existing capture/resource contracts | SPR-T6-I26-NOTIFY | Run serial owner baseline before production changes | complete | Three serial files report 132 passed, zero failures/errors, and 32 skipped | All skips are opt-in local latency and retained-allocation acceptance cases. Targeted TUI files follow project workflow; the full default selection is excluded. |
| SPR-T6-I27-REPAIR | SPR-T6 writer integration | SPR-T6-I27-BASE | Avoid partial-commit notifications without blocked submitters | complete | The regression first fails on notifications at queue sizes 2, 1, and 0. After repair, both focused regressions pass: only the empty queue notifies drainers without blocked submitters; a blocked producer gets a partial-commit capacity notification | `ArchiveWriter._submit_waiters` counts blocked submitters under the condition and balances through `finally`. Retry, failure, stopping, admission, receipts, and all other notifications remain unchanged. |
| SPR-T6-I27-VERIFY | SPR-T6 writer integration | SPR-T6-I27-REPAIR | Run focused regressions, serial owner renewal, and native verification | complete | Owner renewal reports 134 passed, zero failures/errors, and 32 opt-in skips. All four native setup drains meet five seconds; three cases pass fully | The 160×48 effects-on case fails one moving-drag row assertion. Old-source and repaired-source isolated cases pass. Keep that failure and producer-capacity coverage; I28 investigates recorder eligibility before further native acceptance. Experimental suppression is disabled in runtime verification. I33 later groups small projections and passes all four native settings; earlier failed matrices remain failed. |

## Display recorder eligibility repair

I27's first native matrix passes all four setup drains. One moving-drag
assertion fails on a saved frame; the old writer and repaired writer both
pass isolated follow-up cases. That historical mismatch remains unexplained.
Independent source inspection finds that `FrameRecorder.display` records
calls that Textual `App._display` ignores for a null payload or active batch.
Those calls cannot prove a completed display update. Preserve every assertion
for eligible updates and keep the original failed evidence.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I28-RECORDER | TG-AC4 verification; TPC-1 paint eligibility | SPR-T6-I27-VERIFY | Exclude null-payload and batched display attempts from frame records | complete | Baseline: 55 passed, four failed. The new regression fails before repair and passes after repair. Renewal: 58 passed, two pre-existing failures; no skips. The recorder delegates every call | Evidence: `integration/i28-baseline/`, `i28-red/`, and `i28-focused/` under the verification directory. Frame renewal is retained in `i28-final/`. Two baseline frame assertions pass in renewal. The reasoning-growth case logs a missing live-anchor move target at `window.py:1680`; the reasoning-region case has no child IDs before its frame checks. These pre-existing gaps remain open. Native renewal passes three cases and fails the 80×24 effects-on moving-drag assertion. All four setup drains meet five seconds. The [renewal record](session-presentation-verification/integration/i28-native.json) retains matching old/new scroll-versus-geometry snapshot patterns; runtime scheduling versus recorder timing remains unverified. Keep both failed matrices and valid-update assertions. |


The recorder repair is complete; owner and native acceptance remain partial.
The [renewal report](session-presentation-verification/integration/SUMMARY.md#writer-notifications-and-recorder-renewal-2026-10-24)
retains both failed matrices and the two pre-existing reasoning failures.
I27 frame 55 and I28 frame 41 pair newer scroll state with preceding
compositor geometry; the next frames show the expected rows. This pattern
does not establish runtime or recorder causation. No assertion is removed.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I29-PAYLOAD | TG-AC4; TPC-1 paint eligibility | SPR-T6-I28-RECORDER | Compare delivered display payloads, compositor geometry, and scroll state at one boundary | complete | A bounded control distinguishes an ignored display call, a valid paint of preceding geometry, and a completed scroll-layout paint without changing existing assertions | Start from the matching snapshots in `integration/i28-native.json`. Identify the displayed coordinate owner before another runtime change. The two pre-existing reasoning failures remain separate gaps. |


I29's bounded control distinguishes ignored calls, delivered preceding geometry,
and completed scroll layout. Two observed 80×24 effects-on native cases pass;
57 and 41 complete watched-marker writes match recorder rows. One earlier
case fails its wheel assertion without the observer; another fails setup.
The [payload record](session-presentation-verification/integration/i29-payload.json)
retains all attempts. No acceptance assertion changes. Cached full geometry
can be invalidated while the visible map omits off-screen controls.
`Compositor.find_widget` can then arrange through `full_map` when the recorder
reads those controls' `region` properties.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I30-OBSERVER | TPC-1 observer fidelity; TG-AC4 evidence | SPR-T6-I29-PAYLOAD | Remove layout-triggering reads of off-screen debug geometry from frame recording | complete | A mounted regression fails before repair and passes after it; serial frame renewal preserves every eligible-row assertion; native observation retains actual payloads | Baseline: 57 passed, three failed. The new regression records one arrangement before repair and none after repair; focused renewal passes. Read only existing maps for the four debug widgets and record unavailable geometry explicitly. Final frame renewal: 57 passed, four pre-existing failures, zero skips. The additional code-row failure also appears in I28 baseline. A 160×48 effects-on attempt fails setup before recorder installation; its retry passes with 84 payload/recorder marker checks and no contradictions. Setup takes 4.622 s. Both children exit zero; the first parent remains failed. [Evidence](session-presentation-verification/integration/i30-observer.json). Series acceptance remains partial. |


On 2026-10-24, the user asks to fix code-row failures next. Writer setup
improves in earlier matrices but remains unresolved: I29 and I30 each retain
a failed five-second setup attempt. A successful retry does not clear those
failures. The two reasoning gaps remain separate.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I31-CODE | SEA-1-AC1 handoff; SR-AC3 source fidelity; TPC-AC3 per-paint rows | SPR-T6-I30-OBSERVER | Diagnose and repair duplicate or missing code rows across a growing revision | complete | Reproduce `test_existing_code_rows_survive_each_revision_paint[True-size0-assistant]` with frame traces, repair its owning source transition, and preserve every existing assertion | The publication regression fails before repair and passes after it. The original code-row case passes. Renewal: 146 passed, two known reasoning failures, zero errors or skips. [Evidence](session-presentation-verification/integration/i31-code-handoff.json). The next agent fixes reasoning, then resumes writer setup. |


I31's first focused trace passes; its next trace reproduces frame 8 with
`print(101)` at rows 7 and 9. The deterministic
`test_code_publication_retires_covered_preview_before_geometry_paints` fails before
repair: its first publication boundary retains both the archive view and
covered preview. SEA-1 in
`2026-10-16-stream-effects-archive-spec.md` owns the invariant: replace covered
preview ranges in the same reconciliation and never show a range twice.

The bounded repair uses `_release_painted_tail_for_view` inside existing
geometry transactions when first admission, group reveal, cached admission,
or replacement exposes a view. Release covered bytes before the transaction
can paint. Keep the existing helper's attachment, visibility, source-range,
and presentation checks. Add no extra layout, wait, source copy, or new
handoff owner. Verify the new regression and existing code-row cases, then
renew frame, window, and archive-effect owner files serially. I30 final owns
the frame baseline; `integration/i31-owner-baseline/` owns the other two.


I31 owner baseline passes 65 window cases and 21 archive-effect cases.
The expanded publication regression fails before repair with both
`print(101)` and `print(102)` overlapping their previews. It passes after
the helper moves inside publication transactions. The original row assertion passes. Serial renewal reports 60 passed and two
pre-existing reasoning failures in the frame file, 65 window cases passed,
and 21 archive-effect cases passed, with zero errors or skips. All eight
code-revision cases and both rapid-resize cases pass. Earlier resize failures
remain recorded; this run does not prove their historical cause. Source edits add no await, layout,
or source-range copy; replacement records retirement before releasing its
preview coverage.


### Handover order, 2026-10-24

The user asks to finish the current code-row work and hand over. The user
sets the next agent's order: reasoning failures first, then writer setup.
Keep I27's writer acceptance open while following that order. Do not treat a
passing native retry as a repair of the five-second setup failures.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I32-REASONING | SPR-T6 reasoning integration; TPC-AC3 | SPR-T6-I31-CODE | Diagnose and repair the two reasoning failures before their frame assertions | complete | Reproduce each case alone, identify the missing source-read or child-entry transition, preserve existing assertions, then renew relevant owners | `test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]` finds no matching source reads; `test_reasoning_region_commit_preserves_children_controls_and_live_tool` finds no child IDs. Both fail in I31 final and predate the current repair. Diagnose before choosing runtime edits. |
| SPR-T6-I33-WRITER | SPR-T6 writer integration; I27 acceptance | SPR-T6-I32-REASONING | Group small projection records within existing writer bounds and verify setup | complete | Small projections use one receipt; multi-slice and oversized envelopes retain bounded stages. Full-queue admission and producer wakeups pass. All four native settings meet the unchanged setup deadline | The first pair falls from 4.890 s to 3.070 s; operations fall from 2,059 to 1,033. Matrix drains take 1.805–2.580 s. Writer owners: 138 passed, 32 opt-in skips. Rendering owners: 123 passed, one known resize failure. The new queue case and resize case pass alone. [Evidence](session-presentation-verification/integration/i33-projection-batches.json). Historical cause, resize stability, and series acceptance remain unverified. |


I31 closes its bounded code-row repair with 146 passing cases and two known
reasoning failures. The [handoff record](session-presentation-verification/integration/i31-code-handoff.json)
owns exact commands, source hashes, limits, and exclusions. Runtime source and
acceptance assertions stay unchanged during renewal. No native matrix or
writer-setup acceptance renewal runs for this repair. The user requests
handover now; I32 and then I33 remain the next agent's order.


I32 continuation starts on `1ef098c415a`. First reproduce both cases alone
under verified resource limits. Trace source-read facades and controller-owned
reasoning regions before selecting a repair. Preserve per-paint row assertions
and live-tool placement. Run affected owner files serially before and after
changes; the goal waiver permits local repetitions. I33 remains blocked until
both reasoning cases pass. No provider or Runpod action belongs to this work.

I32 baseline on `1ef098c415a` records 181 passed, three failed, zero errors
or skips across frame continuity, panel integration, and session rendering.
Both reasoning cases repeat their pre-frame failures. Rapid resize with
effects off also fails; earlier I30/I31 records retain this failure class.
Evidence: `integration/i32-baseline/command.json` and its three XML results.
The wrapper verifies two CPUs, 6 GiB RAM, zero added swap, Nice 15, idle I/O,
and zero memory-limit events. No full TUI suite runs under project policy.
The first launch fails before Python starts because `.venv` is absent; the
fallback `venv` runs the recorded checks. Individual reproduction is next.

Both I32 cases fail alone before repair. The isolated effects-off resize
case passes; its failed baseline remains recorded. The reasoning-region
case passes after using the controller-owned region and excluding passive
regions from the live-sibling comparison. The first class-level read hook
filters out owned anchors because their source session is implicit; that
focused attempt fails both growth variants. After resolving the implicit
session through the viewing store, both growth variants pass alone.
All original cursor, row, control, charge, and live-tool assertions remain.
No runtime source changes. Evidence: `integration/i32-isolated/`,
`i32-focused/`, and `i32-focused-corrected/`. Serial owner renewal is next.

I32 owner renewal reports 182 passed, two failed, zero errors or skips.
Both reasoning cases pass. The effects-on rapid-resize case fails a painted
row check; the reader-position case fails its five-second writer drain.
The effects-off resize fails in baseline and passes alone. Keep every result;
renewal does not prove resize or writer acceptance. The two remaining cases
run alone next, without repeating an owner file.

I33 first measures the unchanged native setup with boundary-only CPU
observation. The candidate then groups projection stage, segment, and publish
records into bounded existing writer operations. Output history A retains
transaction and receipt ownership. Preserve source ranges, revisions, queue
capacity, Retry, Stop, and deadlines. Reuse I32 panel renewal as its pre-change
baseline; run capture and resource owners before production edits. Add a
small-projection receipt regression and an oversized multi-operation control.
Verify both alone, then renew affected owner files and native settings.

Both remaining I32 failures pass alone. The [I32 record](session-presentation-verification/integration/i32-reasoning.json)
owns commands, counts, limits, and every failed attempt. I32 is complete;
writer and resize stability remain unverified. No runtime change belongs
to this repair. Skill notes are updated; memory additions are skipped because
tracked owners contain the facts.

I33 native baseline passes all 160×48 effects-on assertions. The unchanged
setup drain takes 4,890.089 ms, commits operation 2,059, and records
1,860 ms writer CPU. Parent and unforced child exit zero. The small remaining
budget motivates fewer commits, not a longer deadline. Exact command and
verified limits: `integration/i33-projection-batches.json`, `native_before`; raw CPU samples remain
in `/tmp/hermes-spr-i33-native-before/160x48-1/`.

The bounded candidate groups only projections that fit one existing text
slice and row slice. Build the existing stage, segment, and publish records,
then submit them together only when their full operation envelope fits the
writer batch limit. Check and submit under the writer condition. If the
envelope does not fit, submit the original separate operations. Larger
projections retain streaming stages and bounded workspace. Add no cache,
transaction owner, record type, dependency, timer, or deadline.

I33 capture/resource baseline reports 53 passed, zero failures/errors, and
32 opt-in benchmark skips. Two small-projection cases fail before repair
with three operations each. The multi-slice control passes. The first
metadata-limit control uses two text slices and fails its expected count;
a one-slice correction passes before repair. All four corrected cases pass
after repair. Both existing producer-wakeup controls also pass.

The candidate looks ahead through two bounded `projection_slices` results;
the existing slicer remains the text/row owner. It groups at most one
segment with its stage and publication, after checking the complete envelope
under the writer condition. Multi-slice projections and oversized combined
envelopes keep separate operations. No exception handler changes.

The first repaired 160×48 effects-on native case passes every assertion.
Setup falls from 4,890.089 ms to 3,069.714 ms in this pair (37.2% lower);
committed operations fall from 2,059 to 1,033. Writer CPU falls from 1,860 ms
to 1,320 ms. Both parents and unforced children exit zero. This single pair
does not establish a latency distribution or historical causation. Commands
and hashes: `integration/i33-projection-batches.json`, `native_before` and
`native_after`.
Serial writer-owner renewal is in progress; per-paint and native settings
remain to verify before claiming I33 acceptance.

I33 closes its bounded writer work after the full-queue admission case and
all four native settings pass. Native setup drains take 2,095.612 ms,
2,580.373 ms, 1,804.998 ms, and 2,255.720 ms in the existing matrix order.
Every parent and unforced child exits zero. Source hashes match and all
memory-limit events stay zero. The first comparison preserves the same
complete-source hash and reduces elapsed setup time by 37.2%. This is one
comparison, not a latency distribution or proof of historical causation.

Writer-owner renewal reports 138 passed, zero failures/errors, and 32 opt-in
benchmark skips. Rendering-owner renewal reports 123 passed, one known
effects-on rapid-resize failure, zero errors or skips. Both reasoning cases
pass. The added grouped-queue case passes alone on the same runtime source.
The rapid-resize case passes its second isolated rerun in this continuation;
no further resize repetition runs. Keep both failed owner results.

The [I33 record](session-presentation-verification/integration/i33-projection-batches.json)
owns commands, source hashes, counts, native results, controls, recovery, and
exclusions. Small projection grouping changes no schema or record type.
Reverting the production change restores separate operations without a data
migration. The TUI skill notes capture bounded lookahead and envelope checks;
memory additions are skipped because tracked owners contain the facts.
Historical setup causation, rapid-resize stability, broader performance gates,
and series acceptance remain unverified.


### Next planning task: frontend simplification, 2026-10-24

The user requests handover instructions to create a plan for checking all TUI
frontend classes for low-risk optimizations and simplifications. The
[handover](2026-10-20-session-rendering-implementation-handover.md#next-task-plan-the-tui-simplification-assessment)
owns the requested scope and assessment instructions. The supplied critique
is review input; its counts and conclusions remain unverified against the
output-history specs. Preserve existing contracts while evaluating simpler
owners and measured reductions in work. Keep a rendering-model experiment
separate from behavior-preserving changes.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T6-I34-PLAN | User request, 2026-10-24; owning TUI concepts and output-history contracts | SPR-T6-I32-REASONING; SPR-T6-I33-WRITER | Create the durable plan and inventory method for a supported TUI frontend class assessment | pending | The plan covers all frontend classes and adapters, contract checks, risk ranking, bounded implementation scopes, evidence, and a separate rendering-model experiment | Follow the handover instructions. The assessment and implementation have not run. The known rapid-resize failure remains retained evidence. |
