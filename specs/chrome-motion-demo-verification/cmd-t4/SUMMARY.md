# CMR-T1 and CMD-T4 evidence

**Date:** 2026-10-24
**Revision:** working tree on `453f0ce5c10`, branch `dev`.
**Environment:** Linux 6.8.0-147-generic, Python 3.11.13, Textual 8.2.8,
tmux 3.4, xterm-256color PTY on a dedicated tmux socket.

## Results

The final targeted set passes 164 tests, with zero skips and zero failures.
CMR-1-AC1 and CMD-3-AC2 pass. The tmux portion of CMD-3-AC3 passes;
graphical-terminal glyph appearance remains unverified. CMD-1-AC1/AC2,
CMD-2-AC1/AC2, and CMD-3-AC4 pass again after the report and retirement work.

The unchanged CMD-T3 final set provides the 158-test baseline. Final
results are 16 CHROME, 24 STREAM demo, 63 nameplate, 29 nameplate-thinking,
and 32 polish-animation tests. Each added test passes alone between the
baseline and final checks. The expanded CSS comparison passes five cases.
No test is skipped or xfailed.

Use `scripts/run_tests.sh <target> -q --junitxml=<local result path>` for
each of the host spec's five files, one file at a time. All runs use
`HERMES_TEST_WORKERS=1`, `systemd-run --user --wait --pipe`,
`--expand-environment=no`, CPUQuota=100%, MemoryMax=4G, MemorySwapMax=0,
Nice=19, and IOSchedulingClass=idle. The cgroup checks from CMD-T3 verify
CPU `100000 100000`, memory `4294967296`, and swap `0`. Before the final
run, available memory is 16824 MiB and the host reports 28 CPUs.

After the first 164-test pass, a contract check adds per-handle eligibility
and a gate revision to report samples. The focused policy test then passes,
and the affected CHROME file passes all 16 tests again. The other four
files exercise unchanged behavior and retain their passing results. The
local final CHROME XML contains the renewed evidence. Raw XML files remain
untracked; the linked JSON files contain the selected evidence.

`ruff check --select F841,F821,F811,F401` and `git diff --check` pass.
The document check resolves 42 local links and matches all eight runtime
criterion/evidence pairs across the host and report.
The full repository suite does not run: project rules forbid the whole TUI
directory and the approved host spec selects the five-file set.

## Policy observations

[Policy matrix](policy-matrix.json) records all nine fields for six mounted
rows across 20 cases: five scenes, each with default-budget reduced motion
on, default-budget reduced motion off, budget 1 off, and budget 1 on.
The report retains eight distinct production violations under V1, V2,
and V3. The status-streaming row reports undeclared channel/tier,
ungated start, unverified gate, registration not applicable, and V1 D-8.
The status cadence row keeps compliance unverified.

Synthetic records verify V1 through V6 and exact expected row/rule pairs.
An allowed thinking-label query followed by a subscription, then a denied
repeat query, updates the gate without another start or false V1. A V5
comparison cannot span an intervening allowed interval. Samples retain at
most four entries per row and each handle's eligibility. Recorder tests
also check keyword gate arguments, unchanged service types, unchanged gate
results, and unchanged channel accounting after a query. Required STREAM
text survives denied decoration. Thinking's mounted acceptance belongs to
the separate thinking child; this task adds no thinking flag or widget.

## Retirement and failure observations

[Resource counts](resources.json) records the Idle baseline and final
snapshot. The baseline has one nameplate error-set hook, one error-clear
hook, and the production SHIMMER registration. Demo counts are one driver,
zero debounce timers, zero required bytes, and zero pane bytes. Counts
return to the baseline after replacement, hiding/restoring, resize,
injected failure, recovery, budget 2, Streaming, and explicit Idle.

The normal quit snapshot is empty against an empty mount baseline, so it
prints no leak line. A separate injected Input-owned clock handle prevents
replacement: the container stays absent, controls and bindings stay
disabled, and `q` exits zero. Its quit snapshot prints the retained owner
and callback; the demo does not remove that leak before measuring it.
Retired nameplate callbacks cannot change the replacement's output.

Injected host errors log a traceback and show a static failure notice.
The first error selects Idle once; F2 clears the notice and enters
Reasoning. Two failures stop the driver, and a later user scene selection
restarts it. Budget 2 remains effective. Production policy state is never
cleared to conceal a resource leak.

## Terminal observations

[Terminal captures](terminal-captures.json) preserves 37 named ANSI pane
captures. The dedicated tmux run selects every scene at 80x24 and 160x48,
then resizes through both sizes. It sends each key separately and waits
0.5 seconds after Escape. Matching headless geometry supplies the input,
status, and title rows.

The checks pass for full scene/title/status labels, one spinner during
Reasoning and Tool, one `demo_tool` label, absent spinner in other scenes,
the Idle placeholder, changed title styles one second apart, and glitch
output in four 50 ms samples. The reduced-motion/budget-1 case matches all
retained row fields against the headless host. Typed input appears, quit
returns zero, and `stty -g` matches its pre-launch value. The restored-shell
capture is excluded from the artifact; the recorded exit/settings results
retain its assertions without storing shell paths.

The first terminal check exposes missing clipboard-warning CSS: its child
covers the status render. The demo now copies production hidden/active
selectors, and the CSS comparison checks both against `hermes.tcss`.
Another focused assertion crosses the production five-second active-label
hold; the test accepts either complete production label during that
handoff. The report changes no production timing.

Graphical-terminal glyph rendering does not run. CMD-3-AC3 therefore stays
unverified; this evidence establishes PTY behavior, not production
performance or complete visual acceptance.

## Maintenance and recovery

The canonical TUI skill and frame reference record the wrappers, repeated
thinking queries, per-handle samples, asynchronous quit, removal race,
clipboard CSS, and tmux procedure. `agents-links check` passes. Project,
feedback, user, and reference memory writes are skipped: code, specs,
this report, the skill, and git history retain the facts without another
owner. No dependency, concept, or production motion module changes.
Existing exception blocks in the changed script explain their expected
rejections; all new unexpected-error paths log full tracebacks.

No deployment or durable-data migration occurs. CHROME remains opt-in.
The temporary profile is removed after teardown. Recovery can revert the
demo/report integration while preserving ordinary STREAM mode.
