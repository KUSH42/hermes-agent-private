# Handover index

**Updated:** 2026-10-24

Current task: the CMD-R3 review loop of the CHROME CMD-3 amendment stops
after pass A5 on the user's instruction "finish this pass, no next pass,
handover when current pass fixed". CMD-T1 and CMD-T2 are complete
(`97f70f9249f`, `34f02847fbb`). The host, the new policy report child, and
the index stay DRAFT. No code changes in this task. CHROME runtime
acceptance for CMD-3, CMR-1, and the thinking child remains unverified.

### CHROME CMD-3 review checkpoint — 2026-10-24

The user agreed to amend CMD-3 before CMD-T3 and to review the amendment.
After pass A2 the report moved to the
[policy report child](../specs/2026-10-24-chrome-motion-demo-report-spec.md)
(CMR-1). The [index](../specs/2026-10-24-chrome-motion-demo-spec.md) review
section owns the CMD-R3 row and the pass table. Findings per pass: A1 23,
A2 30, A3 28, A4 18, A5 10. All findings are fixed and none rejected. The
A5 fixes are unreviewed. A3 found at least as many issues as A1, so a later
pass reviews only the last fix diff plus shared contracts and approves at
no HIGH or MEDIUM finding. Five of ten initial passes remain. A2 to A5 used
the high-effort reviewer at the user's request.

Next, only on user request: run pass A6 on `git diff 62eaacbef3d HEAD --
specs/` plus shared contracts. At approval, set the host, report child, and
index to APPROVED. Then implement, with implementation authority, CMD-T3
(layout and controls), CMR-T1 (report), CMD-T4 (retirement, failure, and
tmux), and the thinking child, in that order. The host task table owns the
targeted test command and the baseline rule.

Out-of-scope findings need user approval: the motion concept D-9 entry
cites stale nameplate lines (`:204` is now `:210`, `:530` is now `:561`),
and `AGENTS.md` lists motion concept v0.6 while the document is v0.7.
Stay on `dev`; no push runs. Skill updates are skipped because no TUI code
changes. Memory writes are skipped because the specs and git history own
these facts.

### CHROME preparation checkpoint — 2026-10-24

The implementation request supersedes the earlier stop before CHROME.
SDE-T4 is complete, and `6377fc0d1cb` fixes pane readiness. The host's old
SDE blocker is stale and is replaced with the current preparation evidence.
No executable demo or production file changes in this session. The user
requests handover before CHROME host implementation starts.

The [baseline repair report](../specs/chrome-demo-verification/preexisting-repair.md)
owns the four stale assertions, baseline failures, focused checks, and final
results. The unchanged production contracts select a resolved thinking label
effect, create an SDF baker on the first frame, and warn on shorthand hex.
Each repaired test passes alone. The final serial selection passes 24 STREAM
demo, 63 nameplate, 29 nameplate/thinking, and 32 animation-polish tests.
Ruff and whitespace checks pass. The canonical TUI skill records the test
contracts; `agents-links check` passes. Memory writes are skipped because
source, tests, specs, and git history retain these facts.

Continue from CMD-T1 in the
[host spec](../specs/2026-10-24-chrome-motion-demo-host-spec.md).
Use its existing execution table and the verified baseline. Implement the
isolated optional host, then phase scenes, then policy/cleanup/terminal
acceptance. Add the
[thinking child](../specs/2026-10-24-thinking-motion-demo-spec.md) after CMD-T3.
The approved scope observes and reports production policy defects; the
separate DRAFT repair specs remain outside implementation authority.
Motion concept M-1/M-2/M-3/M-9 and the standalone dependency map govern
host setup. Parse flags and isolate the profile before configuration imports.
Do not construct an agent, CLI, provider, archive, or HermesApp instance.

The baseline uses one CPU, 4 GiB RAM, zero added swap, Nice 19, idle I/O,
serial files, `HERMES_TEST_WORKERS=0`, and unchanged wrapper timeouts.
The verified cgroup values are recorded in the repair report. Use
`systemd-run --user --expand-environment=no` with an explicit working
directory: its default argument expansion otherwise consumes shell loop
variables, and its default working directory does not locate the test runner.
Hermes terminal tools are unavailable in this harness; tracked exec sessions
run the bounded checks. `venv/bin/python -m ruff` is unavailable; the native
`ruff` command works. No dependency installation runs.

The user approves up to 15 additional file reads beyond the initial
25-file scope. Preserve unrelated untracked files and older evidence.
Stay on `dev`; no push or branch change runs. The earlier STREAM sections
below retain historical evidence and stop instructions, not current status.

### STREAM crash repair checkpoint — 2026-10-24

The [repair evidence](../specs/stream-demo-verification/rebuild-fix/SUMMARY.md)
owns the current source hashes and renewed results. A mounted pane can exist
before deferred restart creates its input and reservation. `_run_ready`
blocks arrivals until all panes initialize. The new mounted regression
reproduces the exact `NoneType.resize` exception before the fix and passes
afterward. The final bounded selection passes 348 cases without failures or
skips. The reported four-effect CLI survives real rebuild/restart keys,
continues through virtual time 100.48 seconds, and exits zero. Terminal
settings restore and the shell accepts input. The earlier twelve-cell
terminal matrix covers the preceding source revision and is not repeated.
The full repository suite and production performance remain unverified.
No CHROME implementation or host baseline runs. No branch change or push
runs. Preserve unrelated untracked files and older evidence directories.
Skill entries capture readiness and the regression fixture. Memory writes
are skipped because source, tests, and git retain these facts.

### STREAM implementation checkpoint — 2026-10-24

The [STREAM evidence](../specs/stream-demo-verification/SUMMARY.md) records
324 baseline passes, 346 combined final passes, and passing strengthened
focused checks. No failure or skip remains. The twelve-cell real-terminal
matrix and focused xterm cursor-blink check pass. Terminal settings restore;
channel, subscription, and ledger counts return to zero. Xterm's selected
font lacks the emoji fixture glyph; combining accents and CJK render.
The default full repository suite and SEA-3 performance remain unverified.
The canonical TUI skill records shared-clock admission and refusal fallback.
Memory writes are skipped because source, specs, and evidence own the facts.
Stay on `dev`; preserve unrelated untracked files. No push is authorized.

## STREAM and CHROME demo handover — 2026-10-24

The task snapshot is `937b03db579` on `dev`. The tracked working tree is
clean before this handover. Preserve unrelated untracked files, including
older verification directories. No branch change or push runs in this task.

### Commits and scope

These commits record the completed work. All four are absent from the local
`private/dev` tracking history. The branch is 30 commits ahead before this
handover commit. No fetch or push runs; live remote state is unverified.

| Commit | Result |
| --- | --- |
| `e08a94363b6` | Approves the CHROME index, host, and thinking contracts. |
| `64efa2dd1f0` | Records the first STREAM review and zero-finding shimmer review. The later STREAM loop supersedes its provisional approval record. |
| `cf167d27345` | Implements shimmer continuity, tests, skill notes, and terminal evidence. |
| `937b03db579` | Approves STREAM after five review passes. |

`ShimmerEffect` anchors elapsed travel at source mutations. It samples
against the preceding source length before append, prefix removal, or
phase-preserving clear. Stable anchors prevent accumulated frame-sampling
rounding from choosing opposite sides of a wrap. The reset starts outside
the text; the initial paint can contain no effect spans. Classic terminal
movement retains its existing algorithm.

The [shimmer evidence](../specs/chrome-motion-demo-verification/shimmer/SUMMARY.md)
owns commands, limits, source hashes, results, and exclusions. The bounded
baseline passes 359 cases. The first final run finds one stale initial-span
assertion; its six focused cases pass after correction. The user authorizes
a third bounded run, which passes 364 cases without failures or skips.
Five new shimmer cases cover arrivals, wrap, jitter, clear, and prefix removal.
A real 160x48 truecolor tmux run shows growth and wrap with repeat disabled;
terminal input settings restore. The first grayscale run is not color evidence.
No result proves SEA-3 performance or other terminal dimensions.

### Approval and stop instructions

STREAM review counts by pass are 2, 2, 1, 1, and 1. Pass 5 finds no HIGH
or MEDIUM issue and one LOW duplicated-count issue. The user directs:
"if no high or medium: fix and approve, no pass 6". The LOW issue is fixed;
STREAM is APPROVED with no unresolved finding. Do not start pass 6.
The final user instruction is "stop", followed by "handover". Do not
interpret this document request as permission to resume implementation.

The STREAM fixes define production integer rate resolution, arrival admission
before the shared frame call, retained-owner budget admission, and canonical
reconstruction after partial decoder refusal. Required-content validation and
reserved capacity use the production assembler; `Text.from_ansi` is unsuitable
because its newline and unfinished-control behavior differs. These are
approved contracts, not implemented demo behavior.

### Resume order and remaining verification

After an explicit resume, use the owners' task tables instead of a second
implementation checklist:

1. Implement [STREAM SDE-T1 through SDE-T4](../specs/2026-10-24-stream-effects-demo-spec.md#implementation-order).
   The library SPL-T2, gradient STE-GF-T1, and shimmer STE-SH-T1 prerequisites
   are complete. The demo still uses its old direct renderer loop.
2. Implement [CHROME CMD-T1 through CMD-T3](../specs/2026-10-24-chrome-motion-demo-host-spec.md#implementation-order)
   after SDE-T4 passes. Keep profile isolation, real production owners,
   real-time controls, and accurate policy-violation reports.
3. Implement [thinking TMD-T1 and TMD-T2](../specs/2026-10-24-thinking-motion-demo-spec.md#implementation-order)
   after CMD-T3. Keep thinking retirement separate from STREAM identity.

All eight STREAM and eleven combined CHROME/thinking runtime criteria remain
unverified. Their proposed demo test files do not exist. The shimmer-only
observation launcher exists under the verification directory; it is not the
STREAM or CHROME implementation. Production CHROME policy-repair drafts stay
outside this implementation scope.

Use targeted serial test files through `scripts/run_tests.sh`. Check CPU,
RAM, swap, and effective cgroup limits before a large run. Prior shimmer
limits are one CPU, 4 GiB RAM, zero added swap, Nice 19, and idle I/O.
Keep existing test timeouts. Do not run the whole TUI directory. A new
implementation needs its own baseline, focused checks, final checks, and
specified real-terminal matrix; the shimmer results do not replace them.
The prior third-run permission covered the corrected shimmer set only.

The user authorizes reading more than 25 files for the combined shimmer,
STREAM, and CHROME scope. Stay on `dev`; commit verified work, push only
when asked, and preserve configured Git identity without AI attribution.
Read the matching concept owners before code changes. Canonical TUI skill
changes belong in `skills/tui-development/`; shared paths link there.

### Worktree and handover checks

This handover corrects SDE-T1 to pending because no implementation began.
CMD-T1 remains blocked on the approved but unimplemented SDE-T4 prerequisite.
The handover changes only this index and those two tracking records.
Runtime tests are skipped because these changes affect documents only.
Whitespace, links, task states, source hashes, and local commit presence
are checked before the handover commit. No runtime or review work resumes.

Skill updates are skipped because this handover changes no API or TUI
behavior. Memory writes are skipped because specs, evidence, and git history
retain the facts. This updates the date, task commit list, workstream row,
open work, and affected owner records. Archive moves and unrelated historical
workstreams are skipped because the combined demo work remains open.

Previous task, 2026-10-21 (approved SPR-T4 owner renewal): the third
nine-target selection finishes with 343 passed, three failed, zero errors,
and zero skips. Two failures match baseline. The new delayed-paint case
`test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`
fails because an eligible paint lacks `print(106)` at row 0. Its cause
stays unverified; the same node passed both earlier owner selections.
Stop further runs under WR-009 and investigate this failure before renewal.

All 47 geometry cases, the repaired scroll integration case, all 31 query
scaling cases, and the startup-cycle import check pass. Source hashes match
before and after; every memory-event counter is zero. The verified runner
uses one CPU, 2 GiB RAM, zero swap, and serial files.

Four renewed PTY settings and three timing cases retain their passes.
The maximum gap is 40.792421001242474 ms against 43.09423398808576 ms;
the separate 33 ms gate stays open. SPR-T4 and TG-AC2 through TG-AC4
retain partial acceptance. TG-2 runtime changes stay uncommitted on `dev`.
The [range report](../specs/session-presentation-verification/geometry/range/SUMMARY.md)
owns results, exclusions, and the next investigation. The
[series plan](../specs/2026-10-20-session-presentation-index.md)
owns execution. Startup stays DRAFT; the 100×32 resize gap belongs to
SPR-T6. Startup, integration, earlier paint gates, providers, clean-checkout
checks, fallback causes, SPR-T3 spacers, recovery, resize causation, and full
suites remain unverified. No branch switch, push, delegation, or task
process remains.

## Earlier handover records

The entries below record earlier sessions. Use the linked series plan for
current lifecycle state.

Current task, 2026-10-20 (geometry review): the user asked for a review loop
on the geometry spec after confirming that only the rendering child has
implementation. The loop stopped at its ten-pass limit. The spec is split
into the [geometry index](../specs/2026-10-20-transcript-geometry-spec.md),
the [hints child](../specs/2026-10-20-transcript-geometry-hints-spec.md),
and the [range child](../specs/2026-10-20-transcript-geometry-range-spec.md).
All three stay DRAFT. The index review record owns pass counts and results.
Pass 10 fixes are applied but not reviewed. A continuation allows at most
five more passes. No code or tests change in this task. The rendering
continuation below is unchanged.

Current task, 2026-10-20: the approved rendering index is implemented and
repaired, but not accepted. The runtime work is uncommitted. The
[implementation handover](../specs/2026-10-20-session-rendering-implementation-handover.md)
records owners, changes, causes, commands, evidence, and workspace boundaries.
The [series index](../specs/2026-10-20-session-presentation-index.md)
retains the only execution list. SPR-T2 and SPR-T2-COPY remain in progress.
Geometry and startup remain DRAFT and untouched.

The five failures of the second full selection pass as focused nodes with a
new regression test; the four-case PTY matrix passes. Next: the third full
selection, which needs user approval under WR-009; the handover gives its
command. Then run the cross-session root-ID check and the SR-2 review. No task
process remains. Do not commit the runtime work as verified or close the spec.
Preserve the earlier timer, test-host, skill, runner, SVG, and evidence changes.

The earlier storage repair and timer handovers below remain historical.

Current task, 2026-10-20: the reported blank resumed transcript and
`History storage pending; input paused` share one cause. An eager archive
extent read raises `ArchivePreparing` before the reader can prepare the
index, leaving the panel cleared and the transition gated. The repair waits
for the reader, then reads extent in a worker inside the binding error
handler. The [repair plan](../specs/2026-10-20-resume-storage-repair-plan.md)
is complete; the [verification report](../specs/resume-storage-repair-verification/SUMMARY.md)
records 61 baseline passes, four focused passes, and 65 final passes, with
zero skips in those checks. Mounted regressions cover empty and 129-entry
archives at both terminal sizes, visible history, one queued message, user
echo, assistant output, and archive ownership. Restart Textual to load the
repair and resume the saved session. Stored data needs no migration.
Live-provider dispatch and the full repository suite remain unverified.
The prior timer-paint continuation below remains unchanged and incomplete;
its pending terminal and five-file checks do not run during this repair.
Existing runtime, test, runner, skill, SVG, and raw-evidence changes remain
untouched. The canonical TUI skill records the resume preparation rule;
new memories are skipped because source, plan, report, and history own it.
The earlier handover below describes the separate timer work.

Current task, 2026-10-20 (handover requested): the bounded timer-to-paint
[follow-up plan](../specs/2026-10-20-transcript-timer-paint-plan.md) owns this
continuation. `_HermesScreen._update_timer` disables skipped deadlines on
Textual's existing screen timer. A controlled reproduction fails twice on
the old setting and passes twice after the repair. The diagnostic records
a 33.241 ms sleep while dirty updates wait. Window test hosts now use the
production screen. Three independent untraced timing runs pass all six
cycles; the largest gap is 30.342 ms against unchanged THQ-D6. No runtime
or benchmark source changed during those runs or the completed matrix.

The matrix finishes at `2026-10-20T12:25:13.039534Z`: 32 passed, zero
skips, zero failures, and zero errors. Its five recorded source/helper
hashes match before, after, and the current tree. The completed unit is
`hermes-timer-matrix.service` (exec session 77640 is closed). Its log is
`specs/transcript-paint-checkpoints-verification/timer-matrix/0.log`.
Terminal and final five-file functional checks remain unverified. Use the
prepared `terminal.py` with `venv/bin/python`, then use `run.py` for the
five scoped files. The runner now enables full frame/event files for
functional checks; benchmark controls stay unchanged. No commit or push
has run for the runtime changes. The handover documentation has its own
commit at this stopping point. Earlier raw evidence and unrelated SVG
changes remain untouched. The matrix's observed peak is 3,102,498,816 bytes,
with zero cgroup swap and zero cgroup memory-limit or OOM events.
No task-created process remains.

TPC-F1 stays open. The unchanged baseline passes 431 cases and fails the
effects-disabled 160×48 delay case. It reports one bad frame, event sequence
1297, and missing `print(84)` at eligible row zero. Short pytest rendering
truncates the dictionary, and this baseline lacks full frame files. No
unchanged retry runs and no eligible-row repair is claimed. The
[timer report](../specs/transcript-paint-checkpoints-verification/SUMMARY.md#timer-to-paint-continuation)
owns diagnosis, controls, and timing results. Full repository suites,
affected parent acceptance closure, and real-provider checks remain
unverified. THQ-D14 and motion D-11 stay open; THQ-D12 stays undecided.
The canonical TUI skill and frame-scheduling reference are updated.
Skill links, syntax, local Markdown links, Ruff on changed runtime/tests
and the diagnostic helper, and whitespace checks pass. Memory writes are
skipped because source, spec, report, and history own the facts.
The earlier handover below is historical.

### Resume this continuation

Stay on `dev`. The tested base is
`f36027452ffc5a492dce416cc6f0a2732e1122eb` plus the uncommitted runtime,
test, runner, diagnostic-helper, and skill changes. Runtime and benchmark
hashes stay fixed through all three passing timing runs and the matrix.
Do not repeat those runs unless their source changes.

1. Reuse the completed matrix evidence in `timer-matrix/0.log`,
   `timer-matrix/command.json`, and the 32 files in `timer-matrix/timing/`.
   All 32 cases pass; the before/after/current source hashes match.
   Do not repeat the matrix unless its source changes. The `--collect`
   option removes the completed unit.
2. Check host CPU, RAM, and swap. Run the four terminal settings from the
   repository root with the venv interpreter:

   ```bash
   systemd-run --user --unit=hermes-timer-terminal --same-dir --wait --collect --pipe \
     -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 \
     -p Nice=15 -p IOSchedulingClass=idle --setenv=PATH="$PATH" \
     venv/bin/python specs/transcript-paint-checkpoints-verification/terminal.py
   ```

   This wrapper launches Textual directly and checks child resource limits.
   Its `specs/transcript-paint-checkpoints-verification/terminal/` output
   root does not exist at handover. Preserve raw child logs and terminal
   bytes. Check source, anchor, follow, resize, and cleanup results.
3. Run one final five-file functional selection with the existing
   30-second controls. Use a fresh label if `timer-final` already exists:

   ```bash
   systemd-run --user --unit=hermes-timer-final --same-dir --wait --collect --pipe \
     -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 \
     -p Nice=15 -p IOSchedulingClass=idle --setenv=PATH="$PATH" \
     /usr/bin/python3 specs/transcript-paint-checkpoints-verification/run.py timer-final \
     tests/tui/test_frame_scheduler.py tests/tui/test_transcript_window.py \
     tests/tui/test_transcript_frame_continuity.py tests/tui/test_transcript_resources.py \
     tests/tui/test_invariants.py
   ```

   Expect 434 cases and 32 benchmark deselections, with zero skips. This is
   an expected count, not a passing result. The runner stops after a failed
   file. If necessary, run only unexecuted files once in a separate remaining
   invocation. Preserve an eligible-row failure and its new `frames/`
   artifacts; do not run unchanged retries. Report new failures and stop
   before a third broad selection.
4. Check recorded before/after hashes against the final tree. Update the
   plan, report, and handover for every criterion. Preserve local raw
   evidence and prepare portable evidence if useful. Run skill/memory
   hygiene before committing verified remaining work. Keep TPC-F1 open;
   passing checks do not explain its cause.

Current task, 2026-10-20 (latest): the intermittent eligible-row failure does
not reproduce in isolation or in file order. The unchanged node passes with
106 captured paints. Its unchanged file-order trace has 102 paints without
a mismatch. Baseline and final each pass 405 tests, zero skips, and 32 benchmark
deselections. These results do not explain or replace the original failure.
The delay-flow assertion now reports the first complete bad frame and the
bad-frame count. Its focused check and synthetic failure-message check pass.
Runtime source stays unchanged; no repair is claimed. TPC-F1 in the
[approved spec](../specs/2026-10-20-transcript-paint-checkpoints-spec.md) stays
blocked on a reproducing frame. The
[failure investigation report](../specs/transcript-paint-checkpoints-verification/SUMMARY.md#failure-investigation-continuation)
owns the commands, limits, hashes, and results. Raw `failure-*` evidence stays
local. The canonical TUI skill records the diagnostic details; memory updates
are skipped because source, spec, report, and history own the facts. The
failed 33 ms gate still stops the performance candidate. Matrix, terminal,
affected parent, full-suite, and real-provider renewal remain unverified.
The local commit uses subject
`test(tui): report offending transcript paint frames`.
Nothing is pushed. No task-created process remains; unrelated edits stay
untouched. The earlier handover below is historical.

Earlier task, 2026-10-20: pinned temporary-anchor capture and exact
source-byte checks are complete. Acceptance fails. The six untraced maximum
paint gaps are 33.908/34.480, 33.086/33.496, and 34.421/34.418 ms; all exceed
the unchanged 33 ms limit. Matrix, parent terminal, affected parent acceptance,
full repository suites, and real-provider checks remain unverified. TPC-AC5
stops this candidate. No further runtime fix, review loop, or concept edit runs.

The [approved spec](../specs/2026-10-20-transcript-paint-checkpoints-spec.md)
owns execution state: TPC-T3 complete, TPC-T4 and acceptance closure blocked.
The [continuation report](../specs/transcript-paint-checkpoints-verification/SUMMARY.md)
owns commands, hashes, resources, failures, and the separate diagnostic.
The runtime change lets `capture_anchor(store=False)` capture the displayed
source while pinned; storing callers retain their early return. All eight
changed focused cases and all 38 TPC cases pass. Renewed checkpoint, follow,
and destination-compensation mutations fail at their intended assertions.

The corrected baseline records 402 passed, one Ruff skip, and 32 benchmark
deselections. Final files total 404 passed, one unexplained intermittent
eligible-row failure, zero skips, and 32 deselections. The failed effects-enabled
80×24 delay case passes both unchanged isolated retries. Do not call the
selection clean. No third broad selection or third isolated retry runs.
The two initially unexecuted files run once in a separate remaining-files
invocation. Ruff 0.15.4 passes the invariant through an explicit host PATH;
the tracked 0.15.10 dependency is not exercised. Functional timeout controls
are 30 seconds; only benchmarks use the authorized 600-second override.

All three independent timing cases complete 200 movements and pass policy
p95. The diagnostic records 2,740 batches, maximum 20.769 ms, all below
the accepted gap. Its largest 34.414 ms gap has zero batch ownership and no
controller layout; the next timer paint arrives after a no-op timer update.
This points to the post-work timer-paint handoff. It does not explain the
intermittent eligible-row failure. Further runtime work needs revised scope
under TPC-AC5. THQ-D14 and motion D-11 stay open; THQ-D12 stays undecided.

The local continuation commit uses subject
`fix(tui): capture displayed source for pinned seeks`. Nothing is pushed.
The canonical TUI skill and output-history reference record the capture,
barrier, byte-check, and trace-variable details. New memory entries are
skipped because source, spec, report, and history own the facts; no stale
TPC memory entry is found. Source hashes remain fixed through verification.
The compressed continuation evidence retains command, timing, and diagnostic
records; raw local logs, XML, and retry frames stay outside the commit.
No task-created process remains. Unrelated SVG changes and earlier evidence
stay untouched. The earlier handover below is historical.

Earlier task, 2026-10-20: transcript paint checkpoints are partially
implemented. The user requests a handover after the renewed four-file
selection. Runtime and tests are committed locally as `22b0679bbfd` on
`dev`; nothing is pushed. The
[approved spec](../specs/2026-10-20-transcript-paint-checkpoints-spec.md)
owns the execution list. Read its implementation gap and the
[implementation report](../specs/transcript-paint-checkpoints-verification/SUMMARY.md)
before changing source.

The renewed selection reports 402 passed, one existing Ruff skip, 32 benchmark
deselections, zero failures, and zero errors. All 36 new parameter cases pass;
all six committed source/test hashes match the recorded tree. These are scoped
assertion results. The runner incorrectly sets the functional SIGALRM limit
to 600 seconds through `HERMES_TEST_TIMEOUT_SECONDS`, despite `--timeout=30`.
The longest case is 9.457 seconds. The runner now clears that override for
functional tests, but that correction has static checks only. Corrected
control evidence remains unverified. Do not report final acceptance from
these selections.

Resume TPC-T3: `capture_anchor(store=False)` still returns the stored anchor
when PINNED. Capture the displayed source in that non-storing path, preserve
storing callers, and add the pinned cold-seek preparation/cleanup regression
specified in the owner. Add exact retained-source byte equality after
settlement to the named reading/pinned tests. Then renew TPC-T4 with corrected
timeout controls, three final untraced timing cases, the split timing/memory
matrix, and all parent terminal settings. The prepared terminal wrapper has
not executed. Keep the accepted 33 ms limit unchanged. No candidate latency
measurement exists; the baseline gaps are 55.414/59.129 ms and both fail.
THQ-D14 and motion D-11 remain open; THQ-D12 stays undecided.

The canonical TUI skill and its output-history reference record the APIs,
cleanup guard, timeout gotcha, and remaining gap. Skill links, local Markdown
links, whitespace, syntax, compressed evidence, and source-hash checks pass.
New memories are skipped: source, spec, evidence, and history own the facts;
existing project indexes contain no stale TPC state. No task-created process
remains. Unrelated SVG changes and earlier evidence stay untouched. Full
repository suites and real-provider behavior remain unverified. This
handover does not authorize another review loop or a concept change.

Earlier task, 2026-10-20: THQ-D16 diagnosis is complete. The user
keeps the accepted 33 ms gap and authorizes focused diagnosis. The unchanged
baseline reproduces gaps of 59.080/58.388 ms. Callback tracing passes with
gaps of 61.442/61.700 ms; detailed tracing passes with 67.708/65.736 ms.
All three cases complete 200 movements without skips. The detailed trace
records 1,714 batches, all below 33 ms, but short slices accumulate before
the final group-reveal and anchor layouts, with no intervening paint.
All 20 largest retained gaps contain both layouts. Collections account for
3.128 ms of the largest 67.709 ms gap. The final `_end_paint_slice` call
uses `group=False`, so it does not run the forced-paint check. The
[diagnosis](../specs/transcript-query-scaling-verification/thq-d16-20261020/SUMMARY.md)
owns the timeline, commands, boundaries, limitations, and proposed next
scope. Next: authorize a bounded paint-checkpoint design and fix, with
explicit requested-anchor and pinned first-paint guards. No production
fix is authorized by the diagnosis. THQ-D14 and D-11 remain open; THQ-D12
latency targets stay undecided. Runtime source and tests remain unchanged;
earlier acceptance evidence stays valid. No review pass or push runs.
Full repository suites and real-provider behavior remain unverified.

Earlier task, 2026-10-20: THQ-D4, THQ-P1, and THQ-T3 are complete
on runtime source `daa1ffb9b90`. All five THQ acceptance criteria pass their
scoped checks. The matrix has 32 passes; the one combined selection has
736 passes, 32 benchmark deselections, zero skips, and zero failures.
The one harness-only log retry passes: one startup freeze, 490 `PASS-END`
lines, zero errors or tracebacks, and an unfiltered 42,316-byte log.
The first renewed parent setting fails because the probe checks its causal
trace before reconciliation finishes. The user authorizes the diagnosis
and one corrected four-setting selection. The probe now waits for the
post-delivery reconcile within the existing five-second resize budget;
every frame and causal assertion stays. All four corrected settings pass
source, anchor, resize, pinned-follow, resource, and cleanup checks, with
zero child-log errors. No task-created process remains. Runtime source and
tests stay unchanged. The local harness retains the pre-teardown log patch.
[Retry and parent evidence](../specs/transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/SUMMARY.md)
owns commands, raw logs, the initial failure, the process-monitor correction,
and the tmux child resource-scope correction. THQ-D14 stays blocked: the
matrix's largest untraced frame gap is 70.155 ms against 33 ms.
THQ-D12 targets stay undecided. Next: user decision on those two separate
gates. No review pass runs; the spec stays `DRAFT`, implementation partial,
acceptance passed for its five criteria. Full repository suites and
real-provider behavior remain unverified. Nothing is pushed.

Earlier THQ-D14 checkpoint, 2026-10-20: THQ-D14 code and regressions are complete; its accepted frame-gap check fails, so the task is `blocked`. Review pass 15 is the final pass: 0 HIGH, 1 MEDIUM, 1 LOW, both fixed, fixes unreviewed (`7deb6206c27`). No further review runs. The spec remains `DRAFT` under the user's recorded implementation authorization. The pre-change probe passes its gate: 400 sums, median 4.196 ms, maximum 14.000 ms. The final transcript selection reports 606 passed, 32 opt-in benchmark skips, zero failures. Each new regression counts one full and one visible reflow; removing immediate follow fails the pinned first-paint guard. Three focused timing cases pass p95; their largest frame gaps are 59.571, 50.813, and 65.249 ms, above the accepted 33 ms (THQ-D6). Code is retained, and D-11 stays open. Next: user decision on the gap result. [THQ-D14 evidence](../specs/transcript-query-scaling-verification/thq-d14-20261020/SUMMARY.md) owns commands, results, and the pinned resize-request correction. THQ-D4 remains pending; its row permits the matrix, one combined selection, and real-session freeze check after the code and p95 pass, independently of the gap result. These checks did not run in this THQ-D14 continuation. THQ-D12 targets remain undecided and do not block THQ-D14. Full repository suites, parent terminal frames, and real-provider behavior remain unverified. Nothing is pushed. The paragraph below is the earlier state.

Current task, 2026-10-20: THQ-D8 is blocked on user decisions. THQ-D10 (`22c37d8f74d`) is complete. The [THQ-D8 profile](../specs/transcript-query-scaling-verification/thq-d8-20261020/SUMMARY.md) finds that the history benchmark times paints while `tracemalloc` runs, which makes them about four times slower: untraced, cold 160×48 active-bash p95 is 143.1/143.7 ms and the largest frame gap 66.8/75.0 ms (traced 666.7/682.6 and 183.7/196.1). The gap still fails the 33 ms limit. Untraced gaps come from generation 2 garbage collections (about 28 ms each, one in each of the 12 largest gaps) and the reconcile pass end (about 18 ms per gap). Open user decisions, in that summary's "Open decisions": (1) time p95 and gaps without `tracemalloc` and keep memory checks traced; (2) a generation 2 collection policy (`gc.freeze()`, threshold, or idle collection); (3) how to split the pass end without a paint before the restore. A spacer styles-cache patch (`spacer-cache.patch`) helps only traced runs and is not committed. Store reads (about 100 ms traced, p95 only) stay deferred. After the decisions: implement, then renew the THQ-D4 matrix. Product direction: [product vision](../docs/product-vision.md). The paragraph below is the earlier state.

Current task, 2026-10-19: THQ-D4 stays blocked; THQ-D5 (lexer cache) and
THQ-D6 (group reveal, `2c51154c965`) are complete in the
[THQ spec](../specs/2026-10-18-transcript-query-scaling-spec.md). Focused cold
160×48 active-bash p95 is 666.1/645.1 ms
([THQ-D6 runs](../specs/transcript-query-scaling-verification/thq-d6-20261019/SUMMARY.md)).
The user set a 100 ms group interval and a 33 ms accepted frame gap (first
values; may be tightened later). The largest frame gap is 274.8/278.1 ms and
fails 33 ms. Open user decision: apply `frame-paint-window.patch` from that
directory (gap 164.7/161.5 ms, about +100 ms p95) and split work units longer
than one frame. Then renew the THQ-D4 matrix.
The [matrix](../specs/transcript-query-scaling-verification/thq-d4-20261019/SUMMARY.md)
passes 15 of 16 cases: cold 160×48 active-bash fails at p95 1,309.9 ms against
1,300 ms. Alone in a fresh process it passes at 1,257.4/1,282.1 ms
([isolated run](../specs/transcript-query-scaling-verification/thq-d4-isolate-20261019/SUMMARY.md)).
The user keeps the 1,300 ms target as a pre-alpha regression guard (UX target
later; see the comment in `transcript/policy.py`) and rejects a bisect against
the 2026-10-09 calibration. The
[profile](../specs/transcript-query-scaling-verification/thq-d4-profile-20261019/SUMMARY.md)
shows about 27 slice-end layout passes per cold movement, each followed by a
full compositor map rebuild. The user agrees to a lexer cache (THQ-D5) and
approves the group-reveal idea (THQ-D6). THQ-D6 must not hold Textual's
app-wide batch longer than one slice: the batch stops gradient and other
animation paints. Open user decisions: the group interval and the accepted
animation frame gap. Do not drop the proposed layout/paint separation rule
in the THQ spec "Open decisions" section; it targets `docs/motion-concept.md`
and needs explicit approval. The one approved combined run is not used yet.
THQ-D3 is complete. The user
approved a 600-second case budget for
`test_history_workloads_meet_local_latency_targets` (marker and
`HERMES_TEST_TIMEOUT_SECONDS`). With it, cold 160×48 mixed-session and
active-bash both pass THQ-AC3 ([budget summary](../specs/transcript-query-scaling-verification/budget-600-20261019/SUMMARY.md)).
See the THQ-D4 row in the [THQ spec](../specs/2026-10-18-transcript-query-scaling-spec.md). Earlier context:
[AOD capacity continuation](#aod-capacity-continuation--2026-10-19).
AOD is IMPLEMENTED with scoped acceptance passed. The user-approved harness
correction completes all 82 file results with no new failure or missing
reference identity. Existing 99 failures, four errors, and 17 skips remain.
PTC and ORD terminal checks pass. THQ-D2 is blocked: the
[renewal](../specs/transcript-query-scaling-verification/renewal-20261019/SUMMARY.md)
passes SQL, preparation, and PTY checks, but two cold 160×48 resource cases
fail THQ-AC3. THQ-D3 diagnoses the cause (see above). THS is unstarted.
Full suites and real-provider behavior remain unverified. Nothing is pushed.

Updated: 2026-10-19 (THQ-D4 profiled; THQ-D5 and THQ-D6 complete; frame gap open; layout/paint rule proposed).
Repo: `~/.hermes/hermes-agent`. Current branch: `dev`.
Commit `16696116be3` owns the import and spacing repairs. Commit
`1b60bea25c1` owns the capacity repair, regression, skill update, and evidence. Start with the section below.

Local synchronization: `dev` fast-forwards from `a5480d27d26` to cloud commit
`fe443235839` on `private/dev`. The cloud spec revisions are authoritative.
Specs and plans live in `specs/`; archived material lives in `specs/archive/`.
The redundant outer `~/.hermes/HANDOVER.md` matches the pre-pull snapshot
and is removed. The outer `spec-template.md` exactly matches
`docs/spec-template.md` and is also removed. Memory pointers use the tracked
owners. Local-only
commits and unrelated outer-workspace changes remain intact.
Verification: expected cloud commit and clean agent worktree confirmed before
local documentation maintenance. TGI pass 7 reports 1 HIGH, 0 MEDIUM, and
0 LOW. The HIGH is applied; TGI-2 is split to TRL. Passes 8-10 then reviewed
both specs; the 10-pass limit is reached and the pass-10 fixes are
unreviewed (see "Drafting state"). No production code, tests, or runtime checks run. Local
follow-up commits use subjects `docs(repo): reconcile cloud specs and lifecycle review`
and `docs(repo): remove relocated handover and template copies`; find them
with `git log --grep` in the agent and outer repositories. All remain local;
no push runs. Latest completed review commit: `5be9a33ef48`,
`docs(repo): approve identity concept and inline review limits`. The concept
is APPROVED; its header and review log own the results. `AGENTS.md` now
states review limits directly and records the approved concept in its map.

ORD code: `84f64d00fc5` in the agent repository. ORD spec/runner/evidence: `c3c974b` in the outer workspace repository. Both commits remain local. Completion memory-index commit: `a46f88e5e29` in the agent repository, local and unpushed. The outer plan/handover commit uses `docs(repo): record completion gap inventory and spec map`; find it with `git log --grep="record completion gap inventory"`. Existing unrelated workspace edits are preserved.

Local state: `feat/textual-migration` is pushed to `private` up to `6e09df89e5c` (2026-10-12). Later commits, including transcript repair `ddd847290d4`, remain local; list them with `git log private/feat/textual-migration..`. Push only when the user asks, and only to `private`, never `origin`.

The local model-guidance follow-up uses commit subject
`docs(repo): clarify handover model guidance`; find the commit in the outer
workspace repository with `git log --grep="clarify handover model guidance"`.

## AOD capacity continuation — 2026-10-19

The user grants approval to repair the new teardown capacity failure and
continue the remaining 47 files. The [AOD spec](../specs/spec_archive_only_display.md)
owns AOD-C1 and AOD-C2 execution state. The previous
[continuation summary](../specs/aod-verification/continuation-20261019/SUMMARY.md)
retains the 35-file stop and earlier repair evidence.

`TranscriptService.finish_close` now finishes the writer with interrupted
capture state when parser projection runs out of resident capacity. The
raw admitted source remains recoverable. The corrected deterministic
regression fails before the repair and passes after it. The affected-file
verification has 34 passes and no skips; see
`specs/aod-verification/capacity-20261019/final.xml`.

The user approves loading the watchdog through `PYTEST_PLUGINS`, rerunning
file 73, and continuing files 74–82. File 73 now passes. All 82 file
identities have results: 1,893 passed, 99 reference failures, four reference
errors, and 17 skips. No new failure or missing reference identity remains.
The four retained watchdog exits belong to the earlier selection; this
continuation adds none. Evidence is incremental across approved repairs.
Read the [completion report](../specs/aod-verification/profile-20261019/SUMMARY.md).

AOD-T5, AOD-T6, and AOD-T7 are complete. `9f7d6a0fc80` commits the invariant;
`65e237df36c` commits the remaining AOD source and permitted test changes.
All 32 recorded hashes match the tested tree and committed blobs. The
PTC 120×40 terminal procedure passes; ORD 160×48 has 67 header captures and
zero order violations. The OHM pointer and skill route are corrected.

Preserve unrelated SVG/evidence changes. THQ-D2 stays paused and THS stays
unstarted. AOD completion does not close P1–P5 or authorize a THQ run.
Full repository suites and real-provider behavior remain unverified.
Nothing is pushed.

The following sections preserve historical checkpoints and approval states.

## AOD third-selection checkpoint — 2026-10-19

The user approves the third selection after the low-priority and resource-limit
proposal. The run uses serial fresh-file processes, a two-CPU quota, a 6 GB
memory ceiling, zero swap, and low CPU and I/O priority. Effective limits are
verified. Commit `2ddb5aed077` adds the requested project instruction.

The run stops after 16 of 82 file invocations: 361 passed, 17 reference
failures, and one new collection error. `test_aud4_st_fixes.py` imports
`widgets.prose` first, exposing its circular import with `widgets.renderers`.
Those three files match HEAD. A separate HEAD reproduction is unverified.
The remaining 66 files and 18 uncollected nodes remain unverified. All 28
pending source/test hashes match the prior handover.

Read the [third-selection summary](../specs/aod-verification/serial-20261019/SUMMARY.md).
AOD-T5 step 3 requires a user decision before continuing runtime work outside
the permitted mock stubs. No test rerun or source commit follows this stop.
AOD-T6 and AOD-T7 remain pending. THQ-D2 does not resume; TVR-AC3 stays
unverified; THS stays unstarted. Nothing is pushed. The following section
records the earlier handover and its historical approval state.

## AOD verification handover — 2026-10-19

The user requests a handover instead of approving the third AOD targeted
selection. The [AOD spec](../specs/spec_archive_only_display.md) owns task
state. The [renewal summary](../specs/aod-verification/renewal-20261019/SUMMARY.md)
owns commands, results, decisions, and remaining checks. Read those two
files before changing source. No AOD source commit or push occurs.

PTC and ATM are implemented and accepted. `370b5d19463` already contains
AOD-2 and AOD-3. The pending production diff removes the transcript flag.
This session adds 44 permitted mock stub lines for 50 parameterized nodes
in eight test files. All 50 nodes pass focused checks. The spacing failure
reproduces on HEAD. Eight new integration setup timeouts pass in isolation.
No production, spacing, or paging fix occurs.

The completed 82-file discovery records 1,867 passed, 113 failed, 15 errors,
and 16 opt-in benchmark skips. It precedes the last two stubs and is not
corrected-tree acceptance. Its window/frame cases pass all 77 tests. PTC
startup/order/resume terminal checks and ORD's 69 header captures pass.
`handover-source-manifest.json` confirms that the terminal runtime hashes
match all 18 pending production files. Ten test files remain modified,
including the invariant and thinking-label edits present at session start.

The next agent must obtain approval for the third AOD selection. The
proposed run uses fresh file processes and serial file execution. The
normal test timeout stays unchanged; the evidence-only protocol watchdog
bounds non-yielding mock consumers. The renewal summary explains its use.
Finish AOD-T5, AOD-4 documents, and AOD-T7 before committing AOD source.
Preserve both modified report SVGs and all unrelated untracked evidence.

The THQ-D2 renewal ran on 2026-10-19; its summary, linked above, owns the
results. The 723-test combined result predates
`65ba1e23ba0`. No fourth THQ combined run is authorized. TVR-AC3 stays
unverified under the recorded exception. THQ acceptance remains partial;
THS stays unstarted.

## Transcript history remediation — 2026-10-18

Continuation, 2026-10-19: `65ba1e23ba0` fixes warm archive-body eviction.
The focused active-bash benchmark passes at p95 131.96/133.53 ms against
350 ms. All 77 window/frame checks pass before this AOD session. The
723-test combined result predates that fix and is stale as final-tree
acceptance. THQ-D2 still needs the full resource matrix, renewed SQL and
preparation lock evidence, and parent terminal acceptance. See the
[continuation evidence](../specs/transcript-query-scaling-verification/continuation-20261019/SUMMARY.md).

The current instruction requires AOD completion and commit before THQ-D2.
The latest user request stops at the handover above. Do not run a fourth
THQ combined selection, start THS, or push. Earlier push authorization is
superseded by the current no-push instruction.

Both [THQ](../specs/2026-10-18-transcript-query-scaling-spec.md) and
[THS](../specs/2026-10-18-transcript-history-search-spec.md) are APPROVED.
THQ implementation and acceptance remain partial. THS implementation
has not started. THS-T1 still requires THQ acceptance. Do not start THS under
this continuation. The user explicitly permits THQ to proceed with TVR-AC3's
historical resize evidence gap retained. The user also approves inspection
beyond 25 files for both implementation scopes.

Current THQ work adds a derived selected-order index, persisted preparation
cursors, a previous/new selection journal, revision geometry, receipt-validated
read tokens, and batched mount keys. Only current navigation uses this index;
explicit fixed-cutoff queries retain the historical oracle. Preparation keeps
the current viewport and retains worker reservations through cancellation.
The owning THQ task/evidence tables track completion; do not infer acceptance
from this description.

Baseline: 128 passed in 13.55 s, no skips. Focused checks pass for lineage
cutoffs, idempotent receipts, failed commits, interrupted/repeated builds,
journal cleanup, duplicate identity rejection, stale read tokens, bounded SQL
work, mounted local/inherited navigation, and held-worker cancellation.
The first mounted fixture used the wrong return-to-live method; all six
size/lineage cases pass after correcting that fixture.

The combined selection reports 708 passed and four failed. All four corrected
failures and two mounted recovery cases pass in a six-case focused run.
Two migration/receipt cases and three final edge cases also pass individually.
The final fixes cover one-record preparation progress, capture-state labels,
and explicit older revisions after migration. No third combined run occurs.

The resource gate does not pass. A separate 30-second alarm in
`tests/conftest.py` first interrupts mixed-session after 196/200 movements.
With `HERMES_TEST_TIMEOUT_SECONDS=300`, that case passes in 31.94 s. The renewed
warm active-bash case completes 200 movements but fails the warm latency gate:
p95 is 1,080.95 ms and 1,082.49 ms. Stop runtime work at that failure.
No new latency limit or speculative runtime fix is added.

Read the [THQ checkpoint](../specs/transcript-query-scaling-verification/SUMMARY.md)
and [manifest](../specs/transcript-query-scaling-verification/manifest.json).
They retain failed/interrupted logs, resource samples, final source hashes,
and every unverified item. The final edge fixes require renewed functional,
SQL-work, resource, and parent TVV frame/PTY evidence before acceptance.
Request approval before a third combined run under WR-009. Benchmark commands
need both the opt-in flag and the 300-second global alarm override, with one
worker. Do not start THS. Do not deploy or migrate a live database here.

Commit and push only the THQ checkpoint and this handover to `private/dev`.
Preserve unrelated dirty changes, including transcript-service edits from
another workstream; stage only the two-line THQ preparation call there.
Canonical TUI skill guidance and output-history references are updated.
Model-origin benchmark-alarm feedback is saved, with pointers in the project
memory indexes and mirrors. Project/user/reference entries are skipped because
tracked owners contain the remaining facts. No dependency or concept change
belongs to this checkpoint.

## TVV implementation handover — 2026-10-18

### Authorized runtime follow-up

Pass 7 approves batched geometry compensation and app-context mounting at
`e47bc43c877`. The user authorizes runtime fixes and separately approves the
third scoped run on 2026-10-18. The user keeps the 25-file read limit.
Runtime work stays on `dev`; unrelated changes remain untouched.

The boundary fixes compile. Five new cases fail before implementation:
two removal, two range/control, and one forced context-free mount. All five
pass after the fixes. The latest core selection has 22 passed and no skips:

```bash
TVV_TRACE_DIR=/tmp/tvv-runtime-followup/focused-final scripts/run_tests.sh tests/tui/test_transcript_frame_continuity.py -k 'not investigation and not stream_growth'
```

The two anchored-growth baseline cases fail before the fixes. The user then
authorizes the candidate-page fix and one final pass. Pass 8 finds one HIGH
fallback exemption conflict; the scope limits the new safeguard to exact
mapped old content. The correction has no subsequent fresh review, as the
user requests one last pass. No review finding remains unresolved.

The candidate page now starts at the located source segment and must retain
the exact old source row before committing. Source-free, endpoint, and
unmappable fallback anchors retain their old behavior. Both 120-line growth
cases pass, as do failed locator and omitted-source assertions. The original
upstream context-loss trigger remains unknown.

The approved third scoped run completes once: 643 passed, 3 failed, and 16
benchmark skips across 662 cases. All 40 frame-continuity cases pass. The
exception invariant passes alone after three comments document existing full
redacted traceback logging. Two scroll tests fail on archive startup preflight
with a redacted `ValueError`; their unchanged baseline is unverified. Their
file is not read because the 25-file limit is reached. No fourth suite runs.

The renewed PTY procedure exits 0. It asserts every anchored-growth frame,
exact source bytes, rejoin, resize, and cleanup. Evidence and commands live
in `specs/tvv-verification/runtime-followup/SUMMARY.md`. Runtime behavior
stays unchanged after the scoped run; only the exception comments follow it.
Syntax, links, criterion rows, task IDs, whitespace, and skill links pass.
Complete investigation-trace review and terminal payload publication scans
remain unverified. The spec is APPROVED, implementation partial, acceptance
failed. Runtime changes remain uncommitted with their earlier prerequisites;
remaining ownership diffs cannot be read within the limit. Tracking can be
committed separately; do not stage unreviewed terminal payloads. No push runs.
The historical snapshots below do not revoke the new authorizations.

### Diagnostic continuation

The user requests `continue` after review pass 5, then permits diagnostic
artifact reads beyond 25 files. Six bounded probes retain runtime behavior.
The [diagnostic report](../specs/tvv-verification/diagnostic-followup/SUMMARY.md)
owns results, commands, environment, sanitized traces, and provenance limits.

Assistant growth moves `print(93)` one row when the top spacer grows from
60 to 61 rows before restoration. Reasoning refill removes an entry above
the reader and paints two missing-marker frames before compensating scroll.
Both measurements start anchored. A forced mount-only context control
reproduces `NoActiveAppError` in code-control composition; two unforced runs
complete with valid context. The original upstream trigger remains unknown.

The TVV spec returns to DRAFT for concrete geometry and mounting-context
proposals. Implementation remains partial and acceptance remains failed.
Review those proposals before runtime edits. Third scoped-suite approval
remains pending; no scoped suite or PTY rerun executes. The TUI skill records
the reusable details. Memory writes are skipped because tracked owners contain
the findings. Existing runtime and test edits remain uncommitted.

Diagnostic tracking is committed locally at `47266d6280c`. A supplemental
commit includes six sanitized process logs excluded by the repository's log
ignore rule. The corrected file-type-aware scan passes for the committed
prose and compressed evidence. No push runs.

### Implementation snapshot before diagnostic continuation

The user authorizes `impl`, then requests `handover`. Stop runtime work here.
The checkout stays on `dev`; HEAD remains `14aa2214873`. No commit or push
runs. [The TVV spec](../specs/2026-10-18-transcript-visibility-viewport-spec.md)
is now DRAFT, Implementation partial, Acceptance failed. The original review
ends at zero issues after three passes. New investigation findings are
unreviewed; the original review does not approve their runtime fixes.

### Preserve the worktree

The implementation starts with 20 pre-existing changed files. Its binary
diff fingerprint is
`8925bfac14ae790e221bf32e65a76fb2b9af9b6a71a8a2de9e8f002320ec4604`.
Preserve all unrelated edits and the startup measurement directories.
`specs/stream-effects-verification/live_terminal/probe/sitecustomize.py`
also appears changed later; this session does not edit it.

This task changes these runtime and test owners:

- `hermes_cli/tui/transcript/anchor.py`: add `include_end=True`; use
  half-open exact matching only in `resolve_anchor`. Copy defaults stay
  inclusive.
- `hermes_cli/tui/transcript/replay.py`: staged construction plus `stage`
  and `activate`. Hidden candidates defer runtime retry ownership.
- `hermes_cli/tui/transcript/window.py`: hidden region preparation, revision
  and host checks, synchronous display/mapping commit, saved pending
  retirements, serialized cleanup, and retry on reconciliation and close.
  Clone mounted archive descendants; retain live tool placement.
  Reject non-`ok` replacement pages. Preserve same-revision mounted caches.
- `hermes_cli/tui/services/transcript.py`: this task adds only the two lines
  that await `controller._retirement_task` after `controller.close()` in
  `finish_close`. Other changes in this file predate this task. The original
  service diff is saved at `/tmp/tvv-preexisting-service.patch`; do not stage
  the full file without separating ownership.
- `tests/tui/test_transcript_anchor.py`: six new parameterized cases.
- `tests/tui/test_transcript_frame_continuity.py`: compositor recorder,
  revision/fault/region/cleanup checks, anchored growth, and four investigation
  scenarios. The settings matrix uses one app per pytest case.

Tracking changes are this handover, the spec, the canonical TUI skill, and
`specs/tvv-verification/`. No concept document changes.

### Verification and evidence

Evidence lives in `specs/tvv-verification/`. The directory retains 27 logs,
121 compressed frame traces, terminal bytes, metadata, and source checks.
Read traces with `gzip -dc PATH.jsonl.gz`. The recorder writes uncompressed
JSONL when rerun. `invocations.json` records the original baseline commands;
run the commands below from the repo root. Logs replace machine-specific
home and checkout paths with aliases.

| Check | Result | Retained evidence |
| --- | --- | --- |
| Scoped baseline | 208 passed, 1 failed, 16 opt-in benchmark skips | `logs/tvv-baseline.log` |
| Shared-boundary regressions before fix | All three fail | `logs/tvv-anchor-before.log` |
| Anchor file after fix | 15 passed | `logs/tvv-anchor-after.log` |
| Unchanged roundtrip after fix | 2 passed | `logs/tvv-roundtrip-after.log` |
| First replacement selection | 12 passed | `logs/tvv-replacement-after.log` |
| First scoped final | 212 passed, 3 failed, 16 benchmark skips | `logs/tvv-final.log` |
| Two introduced regressions after correction | 2 passed | `logs/tvv-regressions-fixed.log` |
| Latest focused core selection | 17 passed; no skips | `logs/tvv-core-final.log`, `core-final/` |
| Four-flow baseline with isolated apps | 14 passed, 2 effects/paging timeouts | `logs/tvv-baseline-isolated.log`, `baseline-isolated/` |
| Four-flow after-fix matrix | 14 passed, 2 effects timeouts | `logs/tvv-investigation-after.log`, `investigation-after/` |
| Bounded effects diagnosis | 1 passed, 1 failed | `logs/tvv-investigation-diagnosis.log`, `investigation-diagnosis/` |
| Expanded anchored page | Both channels fail | `logs/tvv-anchor-page-after.log`, `anchored-page-after/` |
| Real PTY procedure | Exact source retained; wheel/rejoin/resize and cleanup recorded; intermediate movement remains | `terminal-final/` |

The baseline failure is
`test_regression_live_user_message_keeps_its_text_when_the_page_moves_on`.
The first final adds failures in
`test_warmed_fence_target_reuses_nearest_source_page_and_row_index` and
`TestYieldAndUnload::test_detached_tool_body_rechecks_owner_during_admission[True]`.
Both added failures pass focused corrections. No broad run verifies those
corrections yet.

The third scoped-suite approval request remains unanswered. WR-009 requires
that approval after the failed final run. Do not treat elapsed time or the
handover request as approval. The user separately approves reads beyond the
25-file limit for this implementation's callers, logs, and terminal checks.

Scoped command used before and after implementation:

```bash
scripts/run_tests.sh tests/tui/test_transcript_anchor.py tests/tui/test_transcript_copy.py tests/tui/test_transcript_window.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_panel_integration.py tests/tui/test_archive_stream_effects.py tests/tui/test_transcript_resources.py
```

Latest focused command:

```bash
TVV_TRACE_DIR=specs/tvv-verification/core-final scripts/run_tests.sh tests/tui/test_transcript_frame_continuity.py -k 'not investigation and not stream_growth'
```

Terminal command:

```bash
PYTHONPATH=. venv/bin/python specs/tvv-verification/terminal_probe.py --output specs/tvv-verification/terminal-final
```

Use a new output directory for a repeat; existing readiness files would make
waits invalid. The terminal script pins the interpreter and imports the
supported `HermesApp` directly. It uses a synthetic provider through app
entry points, never Ink. Failed `terminal/` and `terminal-verified/` attempts
remain separate. The final source check selects the assistant source by
`source_type`; flushing empties `_display_sources`.

### Open findings and next actions

The 120-line anchored-growth cases expose movement beyond the fixed shared
boundary. In the assistant trace, `print(93)` disappears at frame 29 while
its byte offset 930 remains inside active revision 120's source range
250–1220. This is a layout/anchor-restoration lead, not confirmed source loss
or page eviction. A trial pre-retirement restoration does not resolve it;
that trial code is removed. The latest core run excludes these two failing
expanded cases explicitly.

The effects diagnosis waits in `restore_anchor` while Textual raises
`NoActiveAppError` during `HistoricalEntry.compose`, at the code controls'
`Horizontal.__enter__`. The context-loss mechanism remains unconfirmed.
The spec records a proposed mounting-context investigation and named test.
Do not implement that proposed fix before review.

Resume with these actions:

1. Read the spec's new investigation findings and inspect the first bad
   frames. Separate pending page-refill geometry from revision replacement.
2. Reproduce the context failure with bounded task diagnostics. Confirm the
   owner before approving a fix.
3. Review the concrete follow-up scope. The spec must be approved before
   additional runtime changes. This handover starts no review loop.
4. Obtain the pending third-suite approval, then run the scoped verification
   after any authorized corrections. Preserve all baseline failures and skips.
5. Repeat the large-page and real-terminal frame checks. Final source bytes
   and a pinned final screen do not prove frame acceptance.
6. Complete the criterion evidence, skill notes, and ownership-safe commit
   only after verification. Push only on an explicit user request.

All test and terminal processes started by this task have finished. The
canonical `skills/tui-development/SKILL.md` records the new APIs and gotchas.
`~/.agents/bin/agents-links check` passes. Memory and feedback additions are
skipped: the existing memory index already points to this handover, and the
spec owns these unfinished findings. No new role, preference, or external
reference needs storage.

## K3 product-gap fixes — 2026-10-17

MARKDOWN-OFF-1, COPY-FLASH-1, and REASONING-LAG-1 are fixed in
`transcript/parser.py`, `transcript/copy.py`, `transcript/replay.py`, and
`services/transcript.py`. Four regression tests fail on the old code and pass
now. Five legacy tests and `tests/tui/_non_archive.py` are deleted. `make_live`
uses a real store (decided 2026-10-17). ATM-T3 passes: 662 passed, no skip or xfail
(`specs/aod-verification/atm-t3-final.log`). ATM-AC4 passes (192 unique rows). ATM is accepted. Next: AOD-T1.
Detail: `specs/aod-verification/test-migration.md`.

## ACC — closed 2026-10-18

ACC is IMPLEMENTED (`a1111e3990e`, `d30a64696e8`) and its scoped acceptance passes at `7d56ba3dcf6`.
Affected-file run: 478 passed, 1 failed (`specs/acc-verification/final-head.log`). The failure,
`test_regression_live_user_message_keeps_its_text_when_the_page_moves_on`, is a flake: it fails
6 of 10 alone at the ACC parent `128f49c5bb3` and 9 of 10 at `7d56ba3dcf6`. It has no owner yet.
Tmux check: 8 of 8 pass (`specs/acc-verification/terminal-head.log`). Provider and CLI-launch
integration stay untested. Owner: [ACC spec](../specs/spec_archive_code_controls.md).

## Maintenance rule (every session must follow)

After each milestone, update this file before you report. A milestone is a commit, a verification run, a decision by the user, a push, or a closed or new open item. Update these items in the same turn:

1. The "Updated" date, the unpushed-commit list, and the workstream status table.
2. The open items and the verification line of the affected workstream. Delete finished items. Do not keep history here.
3. Every reference to the changed fact: the memory file for the workstream (none is open for test cleanup), the owner document of the workstream, and `docs/` pages or `MEMORY.md` lines that cite it. Search with grep for the old value, then fix each hit.
4. If a workstream finishes, move its detail to `archive/` and leave a 3-line summary here. Do not create a new dated handover file.

Report in the final message which of these you updated and which you skipped.

## Workstreams

| Workstream | Status | Owner document |
|---|---|---|
| Startup TTE timing | Implementation complete; acceptance failed. Locked TTE 0.14.0 gate: 17 pass. Regression: 741 pass, same 37 baseline failures. Real tmux starts take 7.25 s / 7.20 s and hit max_wall_s; the second start regenerates. D-1 requires a revised spec before changing rate. Local commit subject: `fix(tui): align startup TTE generation and playback timing`; unpushed. STP investigation is IMPLEMENTED with passed acceptance: 18 terminal starts across TTE 0.14.0 and 0.14.2 all hit max_wall_s; hero misses and logo hits on every second start. Composition and pacing consume the producer budget; callback stalls remain unattributed. No production optimization is selected. Next: sampled startup profile with garbage-collection timing. Archival remains open. | [STT spec](../specs/2026-10-16-startup-tte-timing-spec.md); [evidence](../specs/startup-tte-verification/SUMMARY.md); [STP spec](../specs/2026-10-16-startup-tte-performance-spec.md); [STP evidence](../specs/startup-tte-performance-verification/SUMMARY.md) |
| Transcript history remediation | THQ is APPROVED and partially implemented. THQ-D2 renewal: 14 of 16 resource cases pass; cold 160×48 mixed-session and active-bash fail THQ-AC3. THQ-D3 measures the cause (per-view layouts and renders); the approved slice paint batch makes mixed-session pass, and active-bash passes with the user-approved 600-second case budget, so THQ-D3 is complete. The THQ-D4 matrix passes 15 of 16 cases; cold 160×48 active-bash fails at p95 1,309.9 ms. The combined run has not run. THS stays APPROVED and unstarted. Nothing is pushed. | [THQ](../specs/2026-10-18-transcript-query-scaling-spec.md); [Evidence](../specs/transcript-query-scaling-verification/SUMMARY.md); [THQ-D3](../specs/transcript-query-scaling-verification/cold-diagnosis-20261019/SUMMARY.md), [paint batch](../specs/transcript-query-scaling-verification/paint-batch-20261019/SUMMARY.md), [budget](../specs/transcript-query-scaling-verification/budget-600-20261019/SUMMARY.md); [THS](../specs/2026-10-18-transcript-history-search-spec.md) |
| STREAM and CHROME demos | Resumed by the user on 2026-10-24. Shimmer and STREAM are complete with scoped acceptance passed. CHROME host and thinking are APPROVED and unimplemented; their runtime acceptance remains unverified. User stops before CHROME implementation after the verified STREAM crash repair. | [Current handover](#stream-and-chrome-demo-handover--2026-10-24); [shimmer evidence](../specs/chrome-motion-demo-verification/shimmer/SUMMARY.md) |
| Streaming text effects | STE-T1 configuration, STE-T2 TTE retirement, STE-T3 pacing, and STE-T7 nameplate preparation are complete. SET/SEN are IMPLEMENTED with passed scoped acceptance. SET passes both real PTY sizes; SEN passes four mounted checks and all 18 benchmark cells, with 90% fewer constructions at ten consumers. Bounded run: 376 passed / 12 failed; nine match baseline, three new annotation failures pass focused corrections; no skips. STE-T4 headless checks now pass; its bounded run has 468 passes / 8 failures, with four baseline IDs and four corrected by focused checks. STE-T4 commit: `c41ae30e7bc`. STE-T5 is complete: `transcript/presentation.py` is wired through the window controller, and 21 SEA cases pass; SEA-1-AC2 gaps are listed in archive.md. STE-T6 is complete: active-tail bound, style-run merging, and single-pass record render; 34/34 paired targets pass against `5a098579d6c`, with STE-T5 parity for unstyled settled renders (see rendering.md). STE-T8 is blocked (no valid run); state, review passes, and next steps are in "STE-T8 fixes: review-loop handover" below. Terminal acceptance remains unverified. Local renderer commit subject: `fix(tui): sample stream effects from elapsed time`. Local, unpushed SET: `b5efdf88aaa`; SEN commit subject: `perf(tui): reuse prepared nameplate frames across title rules`. | [Execution plan](../specs/2026-10-16-streaming-text-effects-plan.md); [SET evidence](../specs/stream-effects-verification/tte.md); [SEN evidence](../specs/stream-effects-verification/nameplate.md); [SEA evidence](../specs/stream-effects-verification/archive.md) |
| Startup optimization (composition SBC, launch SLL) | SOP-T1..T3 complete: prepared-strip compositor committed `9e7af9513c1` (local, unpushed); 758 passed, 37 baseline failures, no new IDs; 12 of 12 terminal starts pass on TTE 0.14.0 and 0.14.2; 74.2% lower median composition time. Launch delay does not reproduce (30 starts, about 1 s takeover); callback cause unresolved. SOP-T4 waits for a reproduced delay (user decision 2026-10-17): measured owner is the AST scan in `discover_builtin_tools` (0.137 s, about 13% of takeover); it cannot meet the 70% target; user chose 2026-10-17 to wait until the delay reproduces, so no launch change is selected. Open: SOP-T4/T5 resume only on a reproduced delay, SOP-T5 (needs explicit user authorization), SOP-T6 (combined acceptance). Raw run data in `startup-launch-verification/{runs,verified-runs,attribution-runs,overlap-runs}` (34 MB) is untracked by choice. Acceptance unverified. | [Plan](../specs/2026-10-16-startup-optimization-plan.md); [composition evidence](../specs/startup-composition-verification/SUMMARY.md); [launch evidence](../specs/startup-launch-verification/SUMMARY.md) |
| Agentic workflow assessment | Template/workflow review complete: pass 2 reports zero issues after two MEDIUM fixes. Link and catalog checks pass. Other reviews remain stopped. Automated evidence checks, CI alignment, and runtime acceptance remain open | `docs/reports/2026-10-15-agentic-workflow-gaps.md` |
| Stale TUI test cleanup | Done; detail archived | `archive/2026-10-11-stale-tui-test-cleanup-handover.md` |
| Markdown branch triage | Done; detail archived | `archive/2026-10-11-markdown-branch-triage-handover.md` |
| Stale branch cleanup | Done 2026-10-11; 8 local branches deleted | Section below |
| Upstream gap and dropped-commit recovery | Active; hard fork, no upstream merge | `2026-10-10-upstream-gap-handover.md` and `2026-10-11-code-recovery-ledger.md` |
| Textual pipeline (stream isolation A, Frame B, animation workers C1a/C1b/C2) | A, B, C1a implemented and pushed. C1b amendment P implemented at `98c76ed3650` (pushed to `private`; snapshot of spec, handover, and benchmark record in `.handoff/c1b/` at `c0d23acb32f`); amendment P failed the direct render gate (I6r); amendment Q (`fe33f02c3c6`, review fixes to `8c6c800c8e3`) passes all seven fixtures and was IMPLEMENTED 2026-10-12 (`77b274c`, acceptance partial); parent spec stays APPROVED; production on rows mode; 28 adapters disabled; C2 DRAFT and DEFERRED by the user 2026-10-12 (10 review passes, not converged; pass 10 fixes unreviewed). Frame B amendment GC (`2e78ad5`, `c73ab82a80b`) excludes collection time from the decoration overrun; three local benchmark runs pass with 0 suspensions; the user approved the C1a limit values 2026-10-12 (limit part of the adapter gate only; adapters stay disabled). Headless I7 (p95 1.2-1.5 ms) and 30 s CPU measured 2026-10-12; live-tty paint and input latency unmeasured. **Animation-worker series DEFERRED 2026-10-12 by the user:** the Drawbraille engines are optional and can be turned off; no further C1a/C1b/C2 work, adapter enabling, or worker measurements unless the user reopens the series | `2026-10-10-textual-pipeline-handover.md` |
| Tool rendering remediation | All specs IMPLEMENTED (parent spec header set 2026-10-12): L-A1 `970ae9a38f0`, L-A2 `3cf1e1fa2b6`, callback failures (2 tests). Acceptance on a live terminal is unverified. Open: the normalization spec's deferred read/search items are drafted 2026-10-15 as FRI (`spec_file_tool_result_interpretation.md`, IMPLEMENTED, pass 8: 0/0/0, implementation verified in 96 automated cases, acceptance passed after the RFB-1 re-run on 2026-10-17; D1-D4 resolved 2026-10-15 by user recommendation acceptance). The October 6 envelope draft is SUPERSEDED by FRI; plan row A10, order 3a | `2026-10-08-tool-rendering-lifecycle-approval-spec.md`; `2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md`; report `2026-10-11-approval-preview-investigation.md`; handover `2026-10-09-tool-rendering-handover.md` |
| Composer concept user view | Doc and queue/send-now implemented. Runtime, guidance, drift, and live checks remain open; completion plan A5–A9 owns the inventory. Detail below | `docs/composer-concept.md` v1.8 |
| Transcript panel integration | Repair and follow-up complete. Latest owner evidence: 564 passed, 32 opt-in benchmark skips, zero failures at `bcce09b1817`; both terminal sizes pass. Historical provenance stays unknown after bounded investigation. Not rerun here | `2026-10-13-transcript-panel-open-items-spec.md`, Implementation evidence; `docs/reports/2026-10-13-transcript-panel-open-items.md`; prior repair detail in `archive/transcript-panel-integration-handover.md` |
| Windowed transcript live defects | Reader-follow window and live preview at `e190e3fcd0a`; CLI stream paragraph order at `5d884286ade`; preview blank row at `5ab17e67418` (2026-10-13; not pushed). Verified in tmux with a fake server; a real model run is unverified. `docs/streaming-concept.md` names `LiveTail` at `cac945a51da`. 26 stream test failures fixed at `af00fdde893` (OSC 8 image link target) and `0ab5e0536b2` (stale stubs). Open: slow page mount; partial-flush scoped acceptance passes in order-3 evidence | memory `project_stream_reasoning_open_items.md`; harness `tui-e2e-harness/README.md` |
| Tool placement and ordering (ORD, GRP, GPR, OHM, SLI, PDD) | Concept v3.11 committed `806642340d7`. OHM IMPLEMENTED at `88586b71624` (acceptance partial: real-start e2e not run); GRP IMPLEMENTED 2026-10-15 (`7e14212429c` GRP-1/2, `f9cdd173102` GRP-3; acceptance partial: no live-terminal gutter capture; 3 pre-existing `test_lp_gutter_philosophy.py` failures and 152 other per-file failures in 62 grouping-related test files are not from GRP); GPR IMPLEMENTED 2026-10-15 at `9e072d3ec3b` (23 tests pass; targeted set 118 failed = baseline, no new failures; acceptance partial: headless only; ingress-side generation records and `selected_generation` sending now implemented by ORD-3). SLI IMPLEMENTED 2026-10-15 (`d96cd9ea5e3` SLI-3, `aa33242c958` SLI-2, `f1357b27e2d` SLI-1; 23 named tests pass; scoped set 36 failed = baseline 35 + 1 stub defect fixed in `aa33242c958`; acceptance partial: ORD integration passes; SLI blocked-call live-terminal check remains); SLI delivery-failure follow-up `ad814b8e3a8` verifies continuation in 12 cases, no production fix; ORD now implemented. OHM was APPROVED at pass 5; GRP at pass 3; GPR at pass 7. ORD IMPLEMENTED 2026-10-15 at `84f64d00fc5`; scoped acceptance passed: 608 targeted cases, no failures or skips, one existing RuntimeWarning; 69 tmux captures preserve both paragraphs above the write_file header. See `ord-verification/SUMMARY.md`. PDD (patch dedupe removal, terminal cleanup, count owner) IMPLEMENTED 2026-10-15 (`45d7a6882b8` PDD-3, `445695f140e` PDD-4, `84b26abccbf` PDD-5, `422872cf44c` PDD-1, `e8758f757a0` PDD-2; 14 tests pass; targeted set 128 failed = baseline 136 minus 8, no new failures; acceptance partial: headless only, the tmux live check was not run). Local, unpushed. Completion remains open: plan P1–P5, not spec 6 alone. P1/P2 specs drafted 2026-10-15: TGI, TRL, TGP, TRB, TRF. TGI and TRL IMPLEMENTED 2026-10-15 after user approval (gate override) and an implementation request; scoped acceptance passes (975 tests, zero failures or skips). TGP, TRB, TRF and the FU-2 amendment are IMPLEMENTED with scoped acceptance passed. Order-2 evidence records 1,697 broad-run passes, one baseline failure, and one comment-specificity failure corrected by its passing focused check. Both final tmux fixtures pass; real-provider behavior and FU-1 remain unverified. Shared identity concept APPROVED at `5be9a33ef48`; shared ownership reconciled; synthetic identity integration passes; real-provider behavior unverified; TGI/TRL passes 8-13 run 2026-10-15; other spec reviews remain stopped. See "Drafting state" below | `tool-placement-completion-plan.md`; section below; `spec_tool_blocked_slot_identity.md`; `spec_tool_patch_dedupe_removal.md`; SLI evidence `slot-identity-verification/SUMMARY.md` |
| Web renderers Markdown, footer wrap, output copy | Markdown and footer APPROVED; output copy DRAFT since 2026-10-15 (clipboard-receipt acceptance added; WR-O1 and WR-C1 behavior changed in review passes 11-12; split recommended, see "Drafting state"). Footer wrap implemented at `e922af5cf2c`; Markdown implemented at `deb502127a5` (concept amendments `c2d84454e0b`). Output copy not implemented. Markdown/footer acceptance is partial; output-copy acceptance is unverified. Width floors split 2026-10-15 into WFR, WG-1, WH, and WG-2; clipboard receipt in WCR; all DRAFT, not implemented; see "Drafting state" below. "Copy output" keeps archive-source payloads. Resolver/concept COMPACT and TRACE footer drift is flagged in the output-copy spec. | Markdown: `2026-10-13-web-renderers-markdown-spec.md`; footer: `2026-10-13-web-renderers-footer-wrap-spec.md`; output copy: `2026-10-13-web-renderers-output-copy-spec.md`; floors: `spec_tool_panel_width_floor_resolver.md` (WFR), `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1), harness: `spec_web_output_test_harness.md`, browser receipt: `spec_web_native_link_receipt.md`, clipboard receipt: `spec_web_native_clipboard_receipt.md` |

## Completion inventory, implementation order, and model guidance

Template/workflow review (2026-10-15): the user requests a review-fix loop
for the templates and workflow guidance in `4276f1ee5e6`.
[Review execution and evidence](../docs/reports/2026-10-15-agentic-workflow-gaps.md#template-and-workflow-review)
owns the pass results and static checks. Pass 2 reports zero issues after
two MEDIUM fixes: acceptance aggregation and behavioral amendments to
implemented specs. Post-fix checks confirm all 1,052 local links and catalog
metadata for 948 tracked documents. Runtime tests, builds, formatting,
skill/memory updates, and archival are skipped for the report's stated
reasons. The local commit uses subject
`docs(repo): clarify template acceptance and amendment rules`; no push runs.
Other review loops remain stopped. CI alignment, the automated evidence
checker, and runtime acceptance remain open.

Template/navigation follow-up (2026-10-15):
[concept template](../docs/concept-template.md),
[spec execution/evidence format](../docs/spec-template.md#implementation-order),
workflow guidance, and tracked discovery links are ready.
[Follow-up evidence](../docs/reports/2026-10-15-agentic-workflow-gaps.md#follow-up-evidence)
records the checks and task dispositions. The catalog lists all tracked
Markdown paths under `specs/`; missing headers and unmatched historical names
stay explicit. All files changed in this follow-up remain in the repository.
The local commit uses subject
`docs(repo): add concept and execution templates with tracked links`.
Runtime tests, builds, skill/memory writes, archival, and push are skipped for
the reasons in the report. CI alignment and runtime acceptance remain open.
No existing concept changes, approvals, or review passes run.

Workflow assessment (2026-10-15):
[assessment and evidence](../docs/reports/2026-10-15-agentic-workflow-gaps.md)
records the existing execution owners and remaining workflow gaps. Global
instructions now require durable tasks linked to requirements and evidence.
The completion plan keeps ownership of P1–P5, A1–A9, and implementation order.
The assessment does not authorize implementation or restart review loops.
Static checks cover links and whitespace; runtime tests and hosted settings
are unverified. Skill and memory writes are skipped because no qualifying
knowledge exists outside the tracked findings. Archival and push are skipped.
The local assessment commit uses subject
`docs(repo): record execution and verification workflow gaps`; find it with
`git log --grep="record execution and verification workflow gaps"`.

The user requests a gap inventory and spec map on 2026-10-15, including
recommended implementation order and model guidance. Planning does not
approve detailed specs or authorize implementation.

Owner: [Tool placement completion plan](../specs/tool-placement-completion-plan.md).
Read its P1–P5 placement gaps, A1–A9 adjacent gaps, spec outlines, model
profiles, implementation order, and final acceptance checklist before the
next drafting or implementation task. Spec 6 covers archive-only deletion;
it does not close every open gap.

Drafting state (2026-10-15). TGI and TRL are IMPLEMENTED with scoped
acceptance passed. TGP, TRB, TRF, and the FU-2 amendment are IMPLEMENTED
with scoped acceptance passed. The one baseline failure, full-suite
exclusion, and real-provider limit remain explicit in order-2 evidence.
FRI is IMPLEMENTED after the user implementation request; acceptance passed in the 2026-10-17 re-run after RFB-1.
The other unimplemented specs below remain DRAFT.
FRI implementation checkpoint (user request 2026-10-15), order 3a. The user accepted the
recommendations for D1-D4 on 2026-10-15; the spec records them. The user
requested a review-fix loop on 2026-10-15; the spec review log records each
pass. The user resumes the loop with "continue plan/handover" after pass 6.
Pass 8 reports zero issues at `cba5ad77be9`; FRI then receives implementation
authorization. FRI is now IMPLEMENTED; the first acceptance run failed on the raw read body, and the re-run after RFB-1 passes.
Implementation is authorized by the user on 2026-10-15. All 96 automated
FRI cases pass in an isolated checkout; FRI-4-AC4 fails on the existing
raw read body in archive and legacy modes. Read-body changes are excluded.
[FRI evidence](../specs/fri-verification/SUMMARY.md) records the comparison
and captures. Code is integrated. The baseline default suite reports 2,987 failures and 166
errors. The post-change default suite times out at 98% after 1,200 seconds;
the full comparison remains unverified. Full console logs now have durable
copies; incremental result capture passes a forced-timeout probe. The
[FRI evidence](../specs/fri-verification/SUMMARY.md#incremental-result-capture)
owns the capture procedure. The targeted comparison adds no failure: 559 passed, 3 existing failures, and 1 existing skip.
The eight review commits through `cba5ad77be9` remain local. The approval
commit uses subject `docs(specs): approve FRI after review pass 8`.
Static checks pass: 33 local Markdown link targets and 18 unique test names.
The user explicitly requests FRI implementation; other unimplemented specs
remain outside this request.
Order 3 partial-flush integrity (SFP) is IMPLEMENTED, with all six scoped
criteria passed. Initial review pass 1 reports zero issues. The 18 named
tests expand to 34 cases; the final comparison has 567 passes and 16
skipped opt-in benchmarks. [Order-3 evidence](../specs/order-3-verification/SUMMARY.md)
owns runtime results, terminal captures, and remaining verification limits.
The checkout's `specs/` directory owns these documents. Each spec header
owns its review log, pass count, and recommended profile.

| Spec | Scope | Plan row | Last pass (H/M/L, all applied unless noted) | Split |
|---|---|---|---|---|
| `spec_tool_generation_identity_contract.md` (TGI) | Identity schema and producers | P1, P2; order 1 | Pass 13 (with TRL): 0/2/4, all applied; passes 11-12 0/2/6, 0/2/9; fixes not re-reviewed; user said "do not start a pass 14" (2 of 5 continuation passes unused) | TGI-2 split to TRL |
| `spec_tool_response_identity_lifecycle.md` (TRL) | Response state, threading, and serialized delivery | P2; order 1 with TGI | Pass 13 (with TGI); shared count above; fixes not re-reviewed | Done |
| `spec_tool_generation_identity_projection.md` (TGP) | CLI identity selection, selector `exact_only` | P1; order 2 | Joint pass 8: 0/0/0; IMPLEMENTED, scoped acceptance passed | No |
| `spec_tool_response_boundaries.md` (TRB) | Response-closed notification, CLI retirement | P2; order 2 | Joint pass 8: 0/0/0; IMPLEMENTED, scoped acceptance passed | No |
| `spec_tool_response_close_failures.md` (TRF) | Close-delivery failure handling (split from TRB) | P2; order 2 | Joint pass 8: 0/0/0; IMPLEMENTED, scoped acceptance passed | No |
| `spec_stream_partial_flush_integrity.md` (SFP) | Raw Textual assistant source and ordered flushes | A1; order 3 | Initial pass 1: 0/0/0; IMPLEMENTED; scoped acceptance passed | No |
| `spec_file_tool_result_interpretation.md` (FRI) | Read summary size; `search_files` files/count/empty/truncated summary and body | A10; order 3a, complete; order 4 AOD is IMPLEMENTED | Pass 8: 0/0/0; IMPLEMENTED; loop complete after 8 passes; 96 FRI cases pass; acceptance passed after RFB-1 (re-run 2026-10-17); post-change full suite times out at 98%, full comparison unverified; D1-D4 resolved | No (18 tests, two owners) |
| `spec_archive_only_display.md` (AOD) | Spec 6 index: delete `enabled`, live output route, `evict_old_turns` | P3; order 4 | IMPLEMENTED; scoped acceptance passed after approved harness correction; 82 files, no new failure; PTC/ORD terminal checks pass; see the profile completion summary | Split into PTC and ATM at drafting |
| `spec_archive_pre_turn_capture.md` (PTC) | Archive pre-turn output as `status` entries; logged drop before capture | P3; order 4, first | IMPLEMENTED 2026-10-17; seven runtime criteria passed; 11 focused cases and live startup/order/resume pass; final broad regression comparison unverified at user request; `ptc-verification/results.json` owns evidence | No |
| `spec_archive_only_test_migration.md` (ATM) | Move about 190 tests off the non-archive path | P3; order 4, second | APPROVED; IMPLEMENTED; acceptance passed 2026-10-17 (AC1..AC4: 662 tests pass, 192 classified rows). `make_live` uses a real store; `_non_archive.py` is deleted. See `specs/aod-verification/test-migration.md`. | No |
| `spec_tool_panel_width_floor_resolver.md` (WFR) | Resolver floor decisions (split from WG-1) | A3; order 7 | Split after WG-1 pass 5; no own pass yet | No |
| `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1) | Panel presentation of floors | A3; order 7 | Pass 6: 2/6/5; finding 9 rejected | Candidate (see below) |
| `spec_web_output_test_harness.md` (WH) | Harness and native capture scene | FU-3 | Pass 3: 0/1/1 | No |
| `spec_web_native_link_receipt.md` (WG-2) | Native browser receipt | A3 | Pass 5: 1/4/2 | No |
| `2026-10-13-web-renderers-output-copy-spec.md` | WR-O1 semantic default, WR-C1 copy control | A4; order 8 | Pass 12: 2/9/6 (passes 13-15 of the extension unused) | Recommended (see below) |
| `spec_web_native_clipboard_receipt.md` (WCR) | Native clipboard receipt gate for WR-C1 | FU-4 | Pass 3: 0/4/3 | No |

Review policy (2026-10-15): TGI/TRL's loop stops before pass 14 by user
instruction. The later authorized TGP/TRB/TRF loop ends at pass 8 with
zero findings. Every pass uses a fresh subagent without earlier review
context. TGP/TRB/TRF are IMPLEMENTED; other unimplemented spec reviews remain
stopped. A new review or implementation needs a user request.

Split state and candidates (requested by the user):
- Output copy, recommended: move WR-O1's replay loading (eligibility,
  `replace_web_body`, source-byte and widget reservations, capacity
  fallback) to its own spec. In pass 12, 6 findings were WR-O1 loading,
  7 were WR-C1, and the rest were mixed; both HIGH counts stayed at 2 since
  pass 11.
- TGI, done after pass 7: TGI-2 moves to
  `spec_tool_response_identity_lifecycle.md` (TRL). The pass-7 HIGH concerns a
  delayed generation that can clear a later turn's slots. TRL serializes
  delivery and retirement with a reentrant response lock; the fix is not
  re-reviewed. The split preserves the original pass allowance.
- WG-1, candidate: move restore semantics (Fix step 16, criteria 2-3) apart
  from floor application. Both pass-6 HIGH findings were in restore.
- No split recommended for TGP, TRB, TRF, WFR, WH, WG-2, or WCR.

Approval gate (user permission 2026-10-15, adopted): a spec may move to
APPROVED when one fresh review pass reports 0 HIGH and 0 MEDIUM. Its LOW
findings are applied or recorded in the spec's review log. This replaces the
`CLAUDE.md` rule "stop at zero remaining issues of any severity" for these
specs only; the 10-pass limit and the "+5 passes per request" rule still
apply.

Concept review result (user instruction, 2026-10-15):
[Shared identity concept](../docs/tool-call-identity-concept.md) is APPROVED
v0.1 at `5be9a33ef48` (v0.2 adds argument deltas to IC-D3, user decision 2026-10-15). Its review log owns the two-pass result and three
MEDIUM fixes; zero issues remain. The concept bounds the pairing guarantee,
preserves ORD-3's failed-projection boundary, and links stable invariants
and user scenarios to named checks. All 27 concept links and heading anchors
resolve; whitespace and prose-wrap checks pass. Runtime acceptance remains
unverified; no implementation or tests run.

Ownership reconciliation (2026-10-15 continuation): the concept owns shared
vocabulary, responsibilities, lifecycle intent, and delivery invariants.
Its [reconciliation record](../docs/tool-call-identity-concept.md#ownership-reconciliation-record)
maps concrete schema, matcher, lock behavior, emission sites, bookkeeping,
and acceptance checks to TGI, TRL, TGP, TRB, and TRF. The plan's IR tasks own
document verification. That reconciliation changed no spec approval or review allowance; current
status is recorded in the headers and table above. FU-1 stays open and unaccepted; FU-2's document gate now passes. Retirement,
failure integration, cross-owner lock ordering, and full identity-path UI
verification remain unverified. No implementation or new review pass runs.

TGI/TRL review (user request 2026-10-15, "run the TGI/TRL review passes"):
passes 8-10 ran with fresh `spec-reviewer` subagents. Counts across both
files (H/M/L): pass 8 0/6/6, pass 9 0/6/6, pass 10 1/4/6. Pass 8 confirmed
the pass-7 RLock fix. Pass 10's HIGH was a task-table cycle (TRL-T1 tests
needed TGI-3/4 code); TRL-T1 is now split into TRL-T1 (code) and TRL-T2
(verification). All findings are applied except the location part of
pass-10 finding 5. The spec headers own the per-pass detail. The original
10-pass limit is reached. The pass-10 fixes are not re-reviewed, so both
specs stay DRAFT. Plan row FU-8 gates TGP approval on TGP-1's shutdown
liveness (TRL "Delivery and retirement"). Open user decision: FU-1 known
limits. FU-9 decided 2026-10-15 (option B): concept v0.2 IC-D3 covers
argument deltas. By user request the guard is folded into TGI-3 step 5
(TGI-3-AC4/AC5, 2 tests, 17 total); concept and plan owner pointers
updated, no concept version change. Passes 11 (0/2/6) and 12 (0/2/9) ran
with fresh reviewers; all findings applied, none rejected. After
"continue handover", pass 13 ran (0/2/4): TGI-3-AC2's legacy test now
covers all three producers; the TGI regression set adds every
`run_conversation(` caller under `tests/agent/` and `tests/run_agent/`
plus `tests/tui/test_tool_blocked_slot_identity.py`; TRL gains a "Scope
and owners" section; the plan points to the spec review logs. All
findings applied, none rejected. The user said "do not start a pass 14";
2 of the 5 requested passes remain unused, and the pass-13 fixes are not
re-reviewed. Passes 11-13 each found 0 HIGH and 2 MEDIUM; the MEDIUM
findings were test-setup precision, not design. The user then approved
both specs ("approve", 2026-10-15) as an override of the 0 HIGH / 0 MEDIUM
gate; both spec review logs record the basis and the unreviewed pass-13
fixes.
Review-loop scope (user decision 2026-10-15): loops may edit tracking plans
when a finding requires it; concept edits need a user approval request.
`AGENTS.md` "Specs" owns the rule.

Order 1 and order 2 are IMPLEMENTED with scoped acceptance passed.
[Order-2 evidence](../specs/order-2-verification/SUMMARY.md) records the
exact commands, criteria, and final terminal captures. The final broader
comparison has 1,697 passes, the pre-existing
`test_T5_last_file_tool_block_cleared_on_turn_end` failure, and one new
comment-specificity failure fixed by a passing focused check. The only
post-comparison production edit changes that comment; runtime ASTs stay
identical. Both final synthetic Anthropic tmux fixtures pass at 120x40
with `TERM=xterm-256color`. Full-suite and real-provider checks do not run.
FU-2's reviewed amendment and FU-8's runtime liveness check pass. Review
counts and stopped loops stay unchanged.

Order 3 is implemented with [scoped acceptance passed](../specs/order-3-verification/SUMMARY.md).
Order 4 is implemented with scoped acceptance passed. PTC, ATM, and AOD
are IMPLEMENTED. AOD source is `65e237df36c`; the separate invariant commit
is `9f7d6a0fc80`. All 82 files have results with no new failure or missing
reference identity. The result retains 99 reference failures, four errors,
and 17 skips. Terminal PTC startup/resume and ORD order checks pass against
matching committed hashes. Evidence remains incremental across approved
repairs. Read [the current handover](#aod-capacity-continuation--2026-10-19)
and its completion report. The AOD review log retains its 11 passes;
no new review loop starts. D1 remains closed.
FU-1's missing/late/empty provider-ID limits still need the user decision.
Full-suite and real-provider checks remain unverified.
Order 2 does not close the whole completion plan.
Other spec review loops remain stopped.

User decisions 2026-10-15 (do not reopen):
- Approval gate: 0 HIGH and 0 MEDIUM in one fresh pass (see above).
- Clipboard receipt stays in scope; WCR owns it; WR-C1 criterion 4 gates on
  WCR `Acceptance: passed`.
- Specs may be split when that helps (WG → WFR/WG-1/WH/WG-2; TRB → TRF; WR-C1
  criterion 4 → WCR).
- FU-2 option A: after TGP and TRB reach APPROVED, return GPR-2 and GPR-3 to
  DRAFT, add a supersession clause, and re-review GPR to zero issues before
  identity implementation.
- Concept edits approved. Applied: `docs/concept.md` v3.12 "Multi-block
  rhythm" matches `hermes.tcss` LP-RHYTHM-1 (`AGENTS.md` and
  `.claude/CLAUDE.md` version lines updated; the version change restarts the
  tool-block convergence clock). Pending: `docs/renderers-concept.md` "Swap
  semantics", applied together with WFR Fix step 6 so the doc never
  describes unimplemented code.

Concept ownership: the approved concept owns shared rules after document
reconciliation. TGI remains the split index; TRL owns lifecycle mechanics.
Concrete schemas, matching algorithms, locking details, emission sites, and
acceptance tests stay in the specs. The tracked `docs/concept-template.md`
and `docs/spec-workflow.md` own template and workflow guidance.

Open items: plan rows FU-1 (identity limits for streams without a provider
call ID; user decision), FU-8 (approval gate resolved; runtime liveness check unverified), FU-9
(argument-delta guard; folded into TGI-3 step 5, no separate spec), FU-6 (child-panel own width floors; no spec
yet), and FU-7 (scroll position across a width floor; no spec yet). FU-5 (silent catch at `conversation_loop.py:3383-3386`) is report-only.
Archive-only deletion (spec 6) follows verified identity and
response-boundary behavior. Implementation of any spec needs an explicit
user request after approval.

Verification of this drafting work: specs and docs only; no tests, builds,
or terminal checks ran. Reviewer findings were checked against the code with
grep and line reads.

The following summary cites the profiles and assignments owned by the
[completion plan's model guidance](../specs/tool-placement-completion-plan.md#recommended-implementation-order-and-model-guidance).

| Profile | Model and reasoning | Anthropic equivalent | Use |
| --- | --- | --- | --- |
| H | `gpt-6.1-sol`, high | `claude-opus-5-5`, effort `high` | Spec design, identity (TGI, TGP), response boundaries (TRB, TRF), partial-flush integrity, archive-only removal, performance, width floors (WFR, WG-1, WG-2), the output-copy spec (WR-O1 changes shared replay ownership), and composer lifecycle |
| M | `gpt-6.1-sol`, medium | `claude-opus-5-5`, effort `medium` | Bounded cleanup, the WH harness, the WCR clipboard-receipt check, code-copy presentation, guidance, fixture migration, and established acceptance checks |
| E | `gpt-6-astra`, high | `claude-opus-5-5`, effort `max` | Escalation when H cannot resolve ownership across components, recovery semantics, scheduling tradeoffs, or conflicting evidence |

The assignments are engineering recommendations, not repository benchmark
results. The plan owns the detailed order and escalation rules. Model access
depends on the account and client. Model guidance does not change settings,
approve specs, authorize implementation, or authorize subagents.

Verification: 14 unique inventory gaps, local links, table structure, and
three identical master memory indexes pass static checks. Whitespace checks
pass. Document/source cross-check only; no test, benchmark, terminal,
clipboard, browser, or real-provider acceptance runs. Existing runtime evidence
keeps its owner and date. No gap closes from planning alone.
Housekeeping: workstream memories and all five memory indexes point to the
plan. Skill and feedback writes are skipped: no reusable implementation
finding or new user correction. Archival is skipped because the placement
workstream remains open. No push is authorized.

Model-guidance update: the handover summary matches the plan's H/M/E profiles;
the official model source, new local link, and whitespace are checked.
Tests and runtime acceptance are not run because this update changes only
documentation. Workstream statuses and open gaps stay unchanged. Skill,
memory, and index writes are skipped: existing pointers already cite the
owner, and this update adds no reusable implementation finding or correction.

## Stale TUI test cleanup

Done 2026-10-11. All listed stale tests fixed (io, arc2, streaming, aud2, minimap, nav markers, flush cadence, panel order); `docs/concept.md` binary wording corrected. ruff count 39 under the pin of 46.
Stop rules: do not run `python -m pytest tests/tui/`. Do not raise `_APP_INLINE_IMPORT_LIMIT` without a reason. Detail: `archive/2026-10-11-stale-tui-test-cleanup-handover.md`.

## Markdown branch triage

Done 2026-10-11. Five branches triaged (`feat/markdown-stateful-blocks`, `pr-4582`, `pr-5084`, `kush42/pr5084-followup`, `pr-4513`). No real regression. Two ports: `TestFormatResponseResetSuffix` tests and the `/markdown` toggle (`003ae370729`).
Do not port stale tests. Do not change `agent/rich_output.py`. Detail: `archive/2026-10-11-markdown-branch-triage-handover.md`.

## Stale branch cleanup

Done 2026-10-11. Deleted: `feat/crl-clear`, `fix/output-scroll-lock`, `feat/reasoning-block-rendering`, `fix/npm-ci-install`, `feat/markdown-block-rendering-v2`, `feat/theme-markdown-diff`, `feat/theme-skin-engine`, `feat/theme-syntax`. All content is in HEAD, superseded, or obsolete (context-pressure bar removed by `fe12042e50c`). The CRL gate `TestCRLClearContract` already exists in `tests/tui/test_invariants.py`.
Kept: `docs/webhook-github-guide` (wording not diffed against `website/docs/guides/webhook-github-pr-review.md`) and `feat/textual-migration-v3-archive` (archive; fork remote exists).
Restore a branch with `git branch <name> <tip>` while the reflog or objects exist. Tips: crl-clear `60180c0e464`, output-scroll-lock `6522baa6924`, reasoning-block-rendering `1d458995b2a`, npm-ci-install `4ddfc3a0a96`, markdown-block-rendering-v2 `af30bb7dc5c`, theme-markdown-diff `739c07197be`, theme-skin-engine `9a6f24a415e`, theme-syntax `2c37e76d1bb`.

## Upstream gap: next open ledger items

Closed 2026-10-11: `e9898e72220` (gutter, timing hooks; high-contrast dropped), `eb1050359b0`, `104921b3246`, `3e55688b501`, `7d6bf1764ac`, picker rollback, `3b27726d195`. Batch 1 of the 29 (messaging menus) closed 2026-10-11 (one new test, `test_picker_command_enter_submit.py`). `test_slash_command_overlays.py` repaired (all pass; Esc double-handling fixed in `HermesInput.on_key`). `5f234d4057` skin hardening closed as moot 2026-10-11 (YAML skins removed). Non-UI (`4aec25bc44` done in `645b10a949c`) and `cli.py` (`054f568578` classic CLI present) re-checked; destructive slash confirm for the Textual app closed as deferred (spec kept as is, not tracked here). `ebf2ea584a` docker_extra_args recovered 2026-10-11 (`5528c001073`). `display.timestamps` recovered (user echo bullet; assistant header already timed). Remaining batches: skin (`test_skin_engine.py` user-skin tests rewritten for DESIGN.md skins, 3 of 4 failures fixed; the stale charizard completion-menu test (`50158a60f9`) was deleted: no `completion_menu_*` tokens exist in DESIGN.md skins or the Textual TUI, only classic prompt_toolkit; all other skin test files pass; `6b09df39be` closed as moot, 2 stale `_pt_style` tests deleted). Skin batch done, banner (update-check commits excluded by user; YOLO banner line `b6e07417c5` recovered). Stash checks all closed. Of the 29 upstream candidates, the 7 classic-CLI "moot (candidate)" commits were verified 2026-10-11 (see ledger): all moot for Textual; `7696ddc59e` (paste TOCTOU) ported 2026-10-11. All `tests/tui/*banner*.py` tests pass (13 stale tests repaired 2026-10-11).  `test_renderer_swap.py` and `test_feedback_service.py` repaired 2026-10-11 (all pass).

Historical recovery baseline (2026-10-11): the nine failures in the old memory pass; `test_io_boundary.py` and `test_sdf_morph.py` repaired 2026-10-11. Flaky: `test_reasoning_panel.py::test_reasoning_prose_and_code_keep_stream_order_across_multiple_fences` (passed 5 of 5 alone on 2026-10-11; fails only under load or order, cause unknown). Later GRP/GPR/PDD/SLI evidence records overlapping pre-existing failures; see completion-plan P5. Do not treat this historical recovery baseline as a current clean TUI baseline.

## Composer concept user view

Done 2026-10-12. `docs/composer-concept.md` is v1.8 (see step 1). It had a new "User view" section (sigils, completion-list empty states, keys by state, Ctrl+C order) and drift §18. Factual fixes: ASSIST rows now match `AssistKind` and `_resolve_assist()`; BASH trigger is `!\w`; drift §8 is reopened because BASH does not explicitly suppress slash commands. Every table row comes from a code reading. Nothing ran in the live app. No tests ran (docs only).

Implementation record:

(Done 2026-10-12) Part 1 `2026-10-12-composer-locked-interrupt-text-spec.md` implemented: locked legend is `Esc close`, placeholder is `locked  ·  Esc to close`; `docs/composer-concept.md` is v1.7. Acceptance partial: live display per state is unverified. Part 2 `2026-10-12-composer-queue-send-now-spec.md` IMPLEMENTED 2026-10-13 (`5de43496152`; concept v1.8 `a5e7bb3d843`): Enter queues while an agent runs; Ctrl+Enter and Ctrl+S send now (`/steer` keeps interrupt-then-queue; send-now runs after queued messages; user decisions 2026-10-13). Acceptance partial: 8 new tests pass (both keys pass through `pilot.press`, so both bindings are verified in Pilot); live-terminal delivery (kitty protocol, Ctrl+S flow control) is unverified. Record: TUI default is queue while the classic CLI `busy_input_mode` defaults to interrupt; the dequeue lifecycle is untraced (the queue path skips `ThinkingWidget.activate()` and `_reset_turn_state()`); `/steer` injection in the TUI is unverified; `/background` and `/bg` now queue and their `Backgrounding prompt…` flash is misleading; programmatic `action_submit()` callers (skill picker, config overlay) now queue; website docs (`cli.md:242,249-277`, `quickstart.md:220`, `tui.md`) still say Enter interrupts and `cli.md` (near line 236) calls Ctrl+Enter a newline key; older `tui-queue-btw-fix-spec.md` is superseded for the `agent_running` branch and was not edited. Open drift: §19 (status bar and keymap help still say Ctrl+C interrupt) and §20 (possible stuck lock after the undo prompt). Duplicate string: `tests/tui/test_input_mode_safety.py:85` still copies the old placeholder; left unchanged by design. Stale wording left in names and docstrings: `test_composer_single_hint.py` docstrings say "streaming"; `test_input_status_plan_ux.py::test_compact_locked_input_still_shows_interrupt_legend` says "interrupt".

Live checks remain for the rows marked "Not yet stated" or "expectation": where `!` command output appears (`_svc_bash`), the non-printable keys in the Locked column, and the auto-close delay of an empty completion list. Update the doc tables from the result.

Legend mocks and the BASH MODE row match `LEGEND_ENTRIES` (`⌃C`, space notation).
The completion plan owns future order and drift triage, including whether
section 8 needs a BASH guard or remains a structural constraint.

Stop rules: new clauses in `docs/composer-concept.md` need user approval (project rule). Do not run `python -m pytest tests/tui/`.

## Web renderers spec: review-loop handover

Review artifacts are committed locally at `17e9ca9` in the `~/.hermes`
repository on `docs/custom-provider-spec-review-2026-10-10`; not pushed.
The review-state row and section are committed; this commit pointer is local.

Review result (2026-10-13): all three specs reached APPROVED, with zero
remaining findings at Markdown pass 14, footer pass 8, and output-copy pass 6.
Markdown and footer implementations now have mounted evidence and partial
acceptance; output copy remains unimplemented and is DRAFT again since
2026-10-15 for its new clipboard-receipt gate. Their spec headers and reports
own exact counts and evidence limits. The width-floor follow-up
`2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1, split 2026-10-15
from WH and WG-2) is DRAFT and unimplemented;
its review loop is paused under the 2026-10-15 review policy (see "Drafting
state"; header owns the log). Its width-floor issue
requires code, not only a live check.
The current resolver permits COMPACT footers; the older hiding description in `docs/concept.md`
remains flagged in the output-copy spec.

Decided by the user 2026-10-13: keep Rich `Markdown`; `ResponseFlowEngine` is a rejected alternative. "Copy output" keeps the archive-source payload (raw envelope when the archive is enabled).

Next steps:
1. Footer wrap (`e922af5cf2c`) and Markdown (`deb502127a5`) are implemented.
2. Output copy: review passes are stopped by the user after pass 12 (see
   "Drafting state", including the recommended WR-O1 split). It needs no
   concept amendment. Implementation needs approval and an explicit
   request; follow the spec's verification gates.

## Tool placement and ordering: review-loop handover

Started 2026-10-15 from the audit "tool blocks mount before earlier prose".
Goal: a tool block appears after the prose written before it and never moves
after placement (`docs/concept.md` v3.11, UX guarantee 8).

Specs (in `specs/`; original OHM/GRP/GPR/PDD/SLI/ORD implemented;
GPR-2/3 identity amendment IMPLEMENTED with scoped acceptance passed):

| Spec | Issues | Tests | Notes |
|---|---|---|---|
| `spec_output_history_single_mode.md` (OHM) | OHM-1..4 | 8 | removes `legacy` and `paged` settings; adds `tests/tui/_non_archive.py` test route; follow-up spec (delete the non-archive code path) not written |
| `spec_tool_group_adjacency.md` (GRP; filename historical) | GRP-1..3 | 7 | removes tool grouping entirely; GRP-2 reserves the ToolPanel gutter column |
| `spec_tool_mount_order.md` (ORD) | ORD-2, 3, 5, 6 | 29 | IMPLEMENTED; 35 definitions / 47 cases including SLI and defensive checks; ORD-1 and ORD-4 withdrawn |
| `spec_tool_generation_pairing.md` (GPR) | GPR-1..5; FU-2 amendment | 23 unchanged | Original implementation retained; identity amendment IMPLEMENTED; scoped acceptance in order-2 evidence |
| `spec_tool_blocked_slot_identity.md` (SLI; spec 5) | SLI-1..3 | 24 | IMPLEMENTED 2026-10-15 (acceptance partial); ordered blocked callback, shared CLI slot consumption, generation-only ingress cancellation; ORD integration test passes; SLI live-terminal check remains |
| `spec_tool_generation_identity_contract.md` (TGI; this checkout's `specs/`) | TGI-1/3/4 | 17 | IMPLEMENTED 2026-10-15; scoped acceptance passed; P1/P2 vocabulary and producers; TGI-2 moved to TRL; review state in "Drafting state" |
| `spec_tool_response_identity_lifecycle.md` (TRL; this checkout's `specs/`) | TGI-2 (retained ID) | 6 | IMPLEMENTED 2026-10-15; scoped acceptance passed; response state and serialized delivery; inherits original review allowance |
| `spec_tool_generation_identity_projection.md` (TGP; this checkout's `specs/`) | TGP-1..3 | 14 | IMPLEMENTED 2026-10-15; scoped acceptance passed; CLI identity selection and selector `exact_only`; review state in "Drafting state" |
| `spec_tool_response_boundaries.md` (TRB; this checkout's `specs/`) | TRB-1..3 | 18 | IMPLEMENTED 2026-10-15; scoped acceptance passed; response-closed callback and CLI retirement; review state in "Drafting state" |
| `spec_tool_response_close_failures.md` (TRF; this checkout's `specs/`) | TRF-1 | 3 | IMPLEMENTED 2026-10-15; scoped acceptance passed; split from TRB-1; close-delivery failure end states; review state in "Drafting state" |
| `spec_tool_patch_dedupe_removal.md` (PDD) | PDD-1..5 | 14 | IMPLEMENTED 2026-10-15 (acceptance partial); D1 decided (option A). Deleted the `cli.py` patch dedupe, deletes the then-orphaned `remove_streaming_tool_block` path, restores the active-block release on cancel and preemption (lost in merge `b87c8140590`), makes `_active_streaming_blocks` the only open-call count, deletes two unused `_terminalize_tool_view` parameters |

User decisions 2026-10-15 (do not reopen):
- One output-history mode (archive display); `legacy` and `paged` removed,
  including the rollback that output-history spec C kept. Maintaining one
  path is the goal, so the non-archive code must be deleted in a follow-up.
- Tool grouping removed entirely (no container, header, rollup, overflow
  chip, stall coalescing, or rail groups). Per-tool collapse stays.
- A placed tool block never moves; concept edits approved.
- GPR-4: parallel top-level calls render flat (no `_agent_stack` nesting).

Concept v3.11 is committed at `806642340d7` (`docs/concept.md`, `AGENTS.md`). `.claude/CLAUDE.md` (version line) is not tracked by git.

Review state 2026-10-15: fresh reviewers report zero issues for OHM at
pass 5, GRP at pass 3, and GPR at pass 7; those reviews approved the specs.
ORD reached APPROVED at pass 12; all six foundation specs are now IMPLEMENTED. Pass 11 found 2 HIGH and 1 MEDIUM issues.
The dependency and documentation fixes applied in pass 11; a missed
raw-retention insertion was corrected during pass 12. After an interrupted
review resumed, the reviewer checked the saved revision and reported
0 HIGH, 0 MEDIUM, and 0 LOW. Both passes checked OHM, GRP, GPR, SLI, and the
cited concept contracts. No findings were rejected. The user stopped the
loop after pass 12; no pass 13 ran. SLI was APPROVED at pass 2 and is now IMPLEMENTED.
Each spec header owns its detailed review log.

Verification: ORD passes 608 targeted cases, with zero failures or skips and
one existing RuntimeWarning. The baseline passes 555 cases plus 6 store cases.
The first verification exposes a concurrent `_entry_turn` iteration race in
`track_message`; a synchronized regression reproduces it, and the capture lock
fixes it. The user authorizes the final verification after both focused tests
pass. The ORD tmux gate passes in 69 captures at 160x48 during a 22,871-byte
argument stream. File execution stops at approval; no real model request runs.
Evidence: `ord-verification/SUMMARY.md` and
`docs/reports/2026-10-15-tool-mount-order.md`.

SLI's ORD anchor/reload integration gate passes. SLI acceptance stays partial
because its blocked-call live-terminal check has not run. Provider streams
with missing generation events or changed call order still need a provider
generation identifier; that limit is outside ORD.

Next step: TGI/TRL passes 8-13 ran on 2026-10-15; the user stopped the
loop before pass 14 and approved both specs (gate override). The user
then requested implementation; order 1 is complete with scoped acceptance
passed (see the evidence linked in "Drafting state"). "Drafting state" owns the
sequence and remaining gates. No further review starts without a new user request. The user
decides the remaining split candidates. Identity limits for streams without a provider call ID stay open
(TGI "Known limits"; plan row FU-1). Spec 6 remains the bounded archive-only deletion
follow-up. OHM's Follow-up section owns its deletion boundary. Preserve startup
output and ArchiveParser's ResponseFlowEngine base.

Recommended future implementation order and model guidance live only in
[the completion plan](../specs/tool-placement-completion-plan.md#recommended-implementation-order-and-model-guidance).
The completed foundation is OHM → GRP → GPR → PDD → SLI → ORD. Spec 6 stays
after the pairing and archive-ordering foundation. Its completion alone does
not close provider identity limits, rejected-response gaps, or adjacent work.

PDD result 2026-10-15: IMPLEMENTED in five commits (order PDD-3, PDD-4,
PDD-5, PDD-1, PDD-2). Baseline before the first change: 136 failed, 1055
passed in 45 targeted files (list: the spec's targeted set plus the
migration and map-seed greps). After PDD-2: 128 failed, 1063 passed with the
new 14-test file; no new failure at any commit. Of the 8 baseline failures
that left the failing list, 4 are fixed (the 4 PDD-3 tests named in the spec)
and 4 are deleted by PDD-2 (they drove `remove_streaming_tool_block`).
Spec prediction that was wrong:
`test_axis_bus_sweep.py::TestAB2NoPostStateWrites::test_terminalize_writes_is_error_before_state`
does not pass after PDD-5; it fails with `AttributeError` (its view stub has
no `attempt`). Pre-existing, out of scope. Stubs changed for PDD-3: shape 1
`test_tool_block_med_spec.py::TestM5PreemptionRaceLoserFlash._terminalize`;
shape 2 `test_apv_f_reasoning_routing.py::_make_service_with_msg`; shape 3
`test_custom_renderer_hardening.py::_make_svc` (binds the real helper).
Fixture fix: `test_cancel_started_tool_marks_plan_cancelled_and_decrements`
seeds its block. PDD-4: 80 count writes deleted in 30 test files; two sites
needed a synthetic map entry (`test_tools_lifecycle_hygiene.py` H9 test,
`test_tool_call_system_audit_followup.py::test_cancel_started_tool_marks_plan_cancelled`);
no test needed the "more than one assertion depends on count 0" listing.
Acceptance greps return no lines (PDD-4: both greps; PDD-5: only
`test_tool_call_axis_bus_round3.py:183-184`, the `assert kwargs[...]` pair
in the pre-existing failing class). `ruff --select=F841,F821,F811` count is
37 before and after; the invariant gate passes (247 passed in `test_invariants.py`).
`vulture --min-confidence 80`: no hit in code this work changed. Not run: the
tmux live checks of PDD-1 and PDD-3 (two `patch` calls on one file; `c` on the
running plan row). Skill changelog entry appended to
`~/.claude/skills/tui-development/SKILL.md`; both `gotchas.md` copies updated.

SLI delivery-failure check 2026-10-15: the existing outer exception handler in
`agent/conversation_loop.py` fills unanswered tool results before the interrupt
ends the turn. Twelve new regression cases pass through the real conversation
loop and a strict mock provider on the next request. The test fails when that
repair is disabled in memory. No production fix is required. Broader comparison:
4830 passed, 8 unchanged failures, 3 unchanged skips across `tests/agent/` and
`tests/run_agent/`; no new failures. Evidence:
`slot-identity-verification/SUMMARY.md`. Local follow-up commit: `ad814b8e3a8`; not pushed. ORD integration is now verified.
SLI acceptance remains partial: the blocked-call live-terminal check remains.

Each implementation must follow its owner spec's test and acceptance gates.
Approval of a spec does not establish runtime acceptance. ORD is implemented
and its scoped gates pass. The 12 specs in "Drafting state" are drafted
(TGI/TRL and TGP/TRB/TRF IMPLEMENTED; others DRAFT); the other new detailed specs remain unwritten. The completion plan records their
outlines, dependencies, and follow-up items. Drafting, review loops,
and implementation each follow the project's authorization rules.

Stop rules: do not run `python -m pytest tests/tui/`. Production code changed
for OHM, GRP, GPR, PDD, SLI, and ORD.


Local synchronization and pass-7 maintenance (2026-10-15): the current
handover, TGI/TRL owner specs, dependent citations, and completion plan are
updated. The two handover-reference memories, two placement memories, and
five memory indexes point to tracked owners. Spec-location feedback records
the user correction and supersedes the old parent-directory rule. The three
master indexes match. Skill changelog writes are skipped: no reusable
implementation finding qualifies. Runtime tests, a single-test run, builds,
and terminal acceptance are skipped because the task changes documents only.
Workstream archival is skipped because placement remains open. No push runs.
Final static checks cover local links, DRAFT headers, test-requirement counts,
single TGI-2 ownership, identical master memory indexes, and whitespace.
The user explicitly stops further review passes; pass 7 is the last pass.


Identity review handover update (2026-10-15): this index, completion plan,
TGI concept note, development guide, and workflow report reflect concept
approval at `5be9a33ef48`. Dependent spec review counts and approval gates
are unchanged. Static checks cover updated local links, status consistency,
and whitespace. Runtime tests, baseline and single-test runs, builds,
formatting, and terminal acceptance are skipped for document-only changes;
the repository defines no format script. No further review runs.
Skill and memory writes are skipped: no reusable implementation finding or
fact absent from the documents and git history qualifies. Existing memory
pointers already lead to the plan and handover. Archival is skipped because
placement remains open. No push runs. The local handover commit uses subject
`docs(repo): synchronize identity concept handover`.
Reference drift resolved (2026-10-15): the development guide, workflow,
catalog, and edited assessment/renderer entry points now use tracked owners.
The workflow report owns verification and unresolved historical names.


Identity ownership continuation (2026-10-15): shared ownership is reconciled
across the approved concept and five DRAFT specs. The completion plan's
"Identity ownership reconciliation" section owns tasks and evidence; its
record cites the tested base `499a756f047` plus this documentation diff.
Navigation and this handover reflect the same owners. The concept's approved
behavior, all spec acceptance criteria, named tests, review counts, and
implementation gates are preserved. Static checks pass: all 17 added or
edited local links resolve; acceptance criteria, 55 named planned tests,
review logs, metadata, and code blocks are unchanged. Ownership-reference
searches and whitespace checks pass. Runtime baseline/full-suite,
single-test, build, and terminal checks are skipped for Markdown-only work.
Formatting is skipped because no format script exists. Skill and memory
writes are skipped because no qualifying finding or fact exists outside
documents and history; existing pointers still name the owners. Archival is
skipped because placement stays open. No review pass or push runs.

Default development branch: `dev`. User confirmation, 2026-10-15:
"merge to dev; dev is default development branch". New development branches
use `dev` as their base unless the user names another base.

Local merge: `docs/identity-ownership-reconciliation` fast-forwards into
`dev`, including reconciliation commit `e730f05e45c` and the handover update
with subject `docs(repo): record dev integration and branch convention`.
`dev` contains 12 commits above `private/dev`: the ten existing commits from
`377e030b468` through `499a756f047`, plus these two documentation commits.
Use `git log private/dev..HEAD` for the exact list. Ancestry, included commits,
clean worktree, and whitespace are checked. Runtime tests are skipped because
the merge changes documentation only. No push runs. The existing branch-base
feedback memory records the user correction; its index pointers stay valid.
Skill updates and archival are skipped because no reusable domain finding
qualifies and placement remains open.


Order-2 review continuation (2026-10-15): checkout branch
`docs/order-2-identity-review`, based on `dev` at `59afec5aadc`.
Unpushed commits: the nine existing commits in `private/dev..59afec5aadc`;
the review adds one local commit with subject
`docs(repo): approve order-2 identity specs after joint review`. Use
`git log private/dev..HEAD` for the exact current list of ten commits.
Only TGP/TRB/TRF, their tracking plan, and this handover change. No code, tests, concepts, or runtime acceptance runs.
Skill/memory writes are skipped: the findings are recorded in source and
specs; existing memory pointers still name these owners. No archival or
push runs because the workstream stays open and no push is authorized.

Order-2 review verification (2026-10-15): all three specs' local links,
new tracking links and anchors, test counts, approval/status consistency,
unchanged reviewed body tokens, and whitespace pass static checks.
The specs, completion plan, and this handover are updated. Runtime baseline,
full-suite, single-test, build, live checks, formatting commands, skill/memory
writes, archival, and push are skipped for the reasons recorded in the plan.
Existing memory pointers still name the owners. No concept, code, test,
catalog, or GPR amendment changes in this review.


Order-2 maintenance (2026-10-15): branch `feat/order-2-tool-identity`,
based on `973a3644f44`. The implementation commit uses subject
`feat(tui): preserve tool identity across response boundaries`; find its ID
with `git log --grep="preserve tool identity across response boundaries"`.
After that commit, `private/dev..HEAD` contains 14 local commits. No push
runs. Updated: TGP/TRB/TRF and GPR metadata, completion plan, this handover's
status and next action, catalog, evidence, TUI skill and gotchas, workstream
memories, and their index mirrors. Concept contracts and review counts stay
unchanged. New feedback/user/reference memories are skipped because no
separate lasting fact needs an owner outside the source and skill notes.
Archival stays skipped because placement remains open. Full-suite, build,
formatter, and real-provider checks are excluded; the evidence records
why. The final broad run keeps one pre-existing coroutine warning and the
baseline failure. Its additional comment-only failure passes its focused
correction. The final live fixtures pass on the implementation's runtime
AST. Next actions remain in "Drafting state" and the completion plan.

Order-3 drafting continuation (2026-10-15): SFP is DRAFT against source
`15234c51c19`, with six unverified acceptance criteria and 18 named planned
tests. The [drafting record](../specs/archive/tool-placement-completion-records.md#order-3-drafting-record)
owns document evidence and skipped checks. The local commit uses subject
`docs(specs): draft stream partial-flush integrity`; after that commit,
`private/dev..HEAD` contains 15 local commits. No push runs. Updated: SFP,
the completion plan, this handover, catalog, and the existing stream
workstream memory. Its memory index entry remains valid. Skill writes and
new memory entries are skipped because no new runtime behavior or distinct
lasting fact exists outside the source and draft. Archival is skipped
because A1 and placement remain open. Runtime checks are skipped for this
documentation-only task. Static checks pass: 11 added local links and
anchors, six criteria, 18 named tests, catalog paths/counts, handover state,
and whitespace. No concept edits, review passes, production code, or test
changes run. Order 2 retains its scoped closure and recorded limits.


Order-3 implementation continuation (2026-10-15): the user authorizes
implementation after initial pass 1 approves SFP with zero issues. All six
scoped acceptance criteria pass. The final user-authorized bounded run has
567 passes, zero failures, and 16 skipped opt-in performance cases. Real
`hermes` entry-point checks pass against an isolated synthetic provider:
preview before a newline, complete headings/table, tool order, resize, and
process restart. The [evidence index](../specs/order-3-verification/SUMMARY.md)
retains development failures, final logs, file hashes, and terminal frames.
The full suite and real-provider behavior remain unverified. The spec,
completion plan, catalog, TUI skill, and existing stream memory reflect the
scoped result. New memories and archival are skipped. No push runs.

## STE-T8 fixes: review-loop handover

The user requests handover on 2026-10-17. Work is stopped. No reviewer,
test runner, live probe, Hermes child, or fake server remains running.
The user previously authorizes review to APPROVED, then implementation,
without another approval. Preserve each spec's review count.

Completed work: key order is IMPLEMENTED after pass 4 closes under the
trend rule. Twelve new cases pass. The final bounded run has 110 passes
and the same 11 baseline failures, with zero skips. Live acceptance passes
40/40 attempts in an anchored streaming pane. A first fixed-200-ms capture
samples stale state/paint; the corrected bounded probe records exact
composer and pane agreement. Its maximum observed delay is 368 ms; the
separate SEA-3 latency target remains open. Owner and evidence:
`specs/2026-10-17-composer-key-order-spec.md` and
`specs/composer-key-order-verification/SUMMARY.md`.

TLL is IMPLEMENTED after fresh pass 4 reports zero issues. Its final
bounded run has 539 passes and nine failures: eight match baseline, and
one stale fixture passes its focused correction. No third bounded run
occurs; no tests skip. Live acceptance passes: Connecting disappears in
the same 50 ms sample as reasoning at 4.105814 s, before five seconds.
Two earlier fixture attempts fail readiness or omit reasoning display;
both remain in evidence. Owner: `specs/2026-10-16-thinking-label-liveness-spec.md`.
Evidence: `specs/thinking-label-verification/liveness.md`.

HUP code and tests are complete after fresh pass 7 reports zero issues.
The spec records IMPLEMENTED; acceptance remains failed. The new regression
fails before the fix and passes afterward: forced exit waits for its logging
worker, then for cleanup within one monotonic deadline. All 33 cases in
both HUP test files pass. Five affected watchdog methods pass individually.
The user authorizes one third broad CLI run: 933 passed, 87 failed, one
warning. All 66 non-stream failures match baseline; 21 stream failures
remain consistent with the recorded module-reset defect. The isolated
stream module passes all 34 cases. No fourth broad run occurs.
Owner: `specs/2026-10-17-tui-hangup-exit-spec.md`.
Evidence: `specs/tui-hangup-verification/SUMMARY.md`.

HUP live evidence remains 60 clean hangups passed and one failed forced
trial (5.026 s, missing forcing log). The unit-verified logging fix has no
new live evidence. The user defers live trials on 2026-10-17; eight active
Hermes processes prevent shared-log isolation. Leave those processes running.
Resume recovery remains unverified. Preserve the 60 clean trials; run five
forced retries and resume when live verification resumes. Findings 5 and 7
still need the recorded live diagnostic traces before their fixes can be
specified. SEA-3 remains blocked.

The local continuation commit uses subject
`fix(cli): bound hangup shutdown and preserve forced-exit logging`.
It includes the previously unfinished HUP runtime/tests, the bounded-join
fix, and current owner/evidence/skill/handover records. Existing `AGENTS.md`
edits and untracked startup launch data remain outside the commit.
Skill and existing STE-T8 memory are updated. Existing memory-index pointers
remain valid; no new memory, index rewrite, or archive is needed.
Syntax, linked-skill, whitespace, and local-link checks pass. The existing
128 pass-only exception blocks in `cli.py` remain unchanged. No live run,
full repository suite, process cleanup, or push occurs.

This continuation adds a local commit on `dev` with subject
`fix(tui): preserve editing order and show agent activity`.
The commit includes the completed KO/TLL code, specs, evidence, skill notes,
and handover records. KO/TLL terminal checks run with the initial HUP
worktree patch present; that patch stays uncommitted. The commit excludes
incomplete HUP runtime/tests, existing
`AGENTS.md` changes, and untracked startup launch data. The branch has
86 commits above `private/dev` after the HUP continuation commit; use
`git log private/dev..HEAD` for the exact list. No push runs.

SEA-3 remains blocked on findings 5 and 7, plus control-run input latency
P95 140–374 ms against 100 ms. The latency blocker has no spec or cause.
Run 4 waits until findings 5 and 7 are fixed and a short live pair passes.

| Open finding | Owner | Next action |
| --- | --- | --- |
| 5 Esc abort anchors | `specs/2026-10-17-esc-abort-live-follow-spec.md` (DRAFT) | Capture the `pinned`→`anchored` writer stack at Esc, then write Step 2. Diag1 does not reproduce it. |
| 6 hangup leak | `specs/2026-10-17-tui-hangup-exit-spec.md` (IMPLEMENTED; acceptance failed) | User defers live trials; next: five forced retries and resume verification. |
| 7 rejoin fails | `specs/2026-10-17-scroll-rejoin-pinned-downward-spec.md` (APPROVED 2026-10-17; SRJ-1 implemented, AC1/AC2/AC4 passed, AC3 live run open; SRJ-2 Space-resume diagnosis open) | SRJ-1-T3 needs 10 live tmux repetitions. SRJ-2 needs the live Space-resume trace. SL-1 is DRAFT (amended); restore it to IMPLEMENTED after SRJ-1-AC3. |

Maintenance: owner specs, catalog, live-terminal findings, this handover,
TUI skill, and the existing STE-T8 memory are updated. Existing index
pointers remain valid in all five memory indexes. New memory entries are
skipped because no separate durable fact needs another owner. Archival is
skipped because SEA-3 remains open. Three task-created TLL scratch homes
are removed; raw logs and HUP run data stay local. Existing pass-only
exception blocks remain unchanged: 128 in `cli.py`, 15 in `services/tools.py`;
widget catches retain their rationale comments. Ruff retains 36 baseline
errors in the bounded TLL source check. Handover work runs static checks
only; no runtime check resumes after the user stop. Status, local-link,
staged-whitespace, protected-file exclusion, scratch cleanup, and linked-skill
checks pass. The personal-path/credential scan passes on added lines; an
initial whole-file scan only matches unchanged path references. The HUP worker reports
38 counted files read during its earlier diagnosis; it exceeds the 25-file
gate without the required pause. Further work must enforce that gate.

Finding 7 spec drafted 2026-10-17: `specs/2026-10-17-scroll-rejoin-pinned-downward-spec.md`
owns the fix, tests, and SL-1 amendment; the outline below is its source. One review pass ran and the user approved it on 2026-10-17. The fix and 4 tests landed the same day.

Finding 7 cause (diag1, `~/.hermes/ste-t8-verification/diag1`, `samples.scroll`): after a wheel
tick pins the pane, later ticks of the same group move down 3 rows while the stream has already
added more (for example `scroll_y` 379, `max_scroll_y` 385). `OutputPanel.watch_scroll_y`
(`output_panel.py:256-260`) then sets `ANCHORED`, as row 60 of the SL-1 table in
`specs/2026-10-10-output-pane-scroll-lock-spec.md` (IMPLEMENTED) requires. Spec outline: a
downward user scroll from `PINNED` keeps `PINNED` (`elif self.scroll_state == ScrollState.PINNED
or (self._at_live_edge() and self._in_bottom_zone())`); amend SL-1 row 60 to "from `ANCHORED`
or `JUMPED`" through that spec's change control; tests in the style of
`tests/tui/test_scroll_integration.py`. This changes approved SL-1 behavior: tell the user.
Unexplained part: in a forced run, the Space resume (`action_pause_scroll`) also failed for 15 s;
the probe now traces `_resume_follow_at_bottom` (`kind: "resume"`), so capture it before
writing a fix.

Rules for the loops: fresh `spec-reviewer` per pass; fix HIGH, MED, LOW; stop at zero issues or
10 passes; set `APPROVED` at zero. Do not run hermes or tests on the host while a matrix runs;
check `free -g` and leftover `hermes_cli.main` processes first (see memory
`project_ste_t8_live_matrix.md`).

