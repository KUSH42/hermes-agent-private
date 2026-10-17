# Startup timing acceptance repair — 2026-10-17

STT-3-AC3 passes on both tested TTE versions. This report records the repair against the
unchanged STT-3-AC3 requirements; it does not close the composition or launch
specifications.

## Scope and cause

The existing prepared-compositor integration removes repeated static strip
conversion. Initial terminal pairs still expose timing failures: local TTE
0.14.2 takes 6.80/6.66 seconds. Equal-size banner frames also force layout.
A layout-only repair passes the local pair at 6.33/6.45 seconds but the locked
cached run still takes 6.61 seconds. Generator completion and cache hits alone
do not satisfy playback timing.

`StartupBannerWidget.set_frame` now repaints equal measured visual geometry.
Changed height, changed width, Rich text, and static preload retain layout.
The first visible layout establishes width; hidden widgets have zero width.
Mounted tests check stable height, final Rich text height, changed visual
height, resize, and preload invalidation.

Textual 8.2.8 `Timer._run` skips late deadlines by default. The startup timer
consumes one frame per callback, so skipped deadlines extend playback.
The repair sets `Timer._skip=False` on the timer returned by `set_interval`.
The public method has no skip argument. This private API dependency needs
verification during a Textual upgrade. The resolved rate remains 60 fps;
the effect parameters, budgets, post-fade, and frame cache format remain fixed.
Every generated frame still receives its normal playback callback.

## Revision and environment

[Environment and source hashes](environment.json) identify the tested code.
The base revision is `a9017a15853c2e4dfc8c37472d884a4e57f08fca` on `dev`.
Tests include the pre-existing uncommitted prepared compositor and its
integration in `cli.py`. This repair commits only its own changes; acceptance
therefore describes the recorded working tree, not the base revision alone.
Linux 6.8.0-146-generic x86_64, Python 3.11.13, Textual 8.2.8, tmux 3.4,
140 columns by 45 rows, `TERM=xterm-256color`, and `COLORTERM=truecolor`.
TTE 0.14.0 loads from the scratch target; local TTE is 0.14.2. Module paths
and versions come from a separate interpreter with the same environment.
Same-process module-path proof remains outside this timing repair.

## Automated evidence

The existing STT-3-T3 list owns the bounded regression set; add
`tests/tui/test_startup_tte_timing.py` and the new
`tests/tui/test_startup_banner_layout.py` to that set.

| Check | Result |
| --- | --- |
| Bounded baseline before this repair | 758 passed, 37 failed, 54.34 s |
| Layout-only bounded verification | 760 passed, 37 failed, 55.17 s |
| Final bounded verification after timer repair | 760 passed, 37 failed, 56.35 s |
| Failure ID comparison | Same 37 IDs; no new or removed failures |
| Locked TTE 0.14.0 acceptance module | 17 passed, no skips, 7.39 s |
| Individual changed timing test | 1 passed |
| Individual mounted tests | Each passes by its node ID |

[Failure comparison](failure-comparison.json) preserves every failure ID.
Raw `baseline.log`, `regression.log`, `regression-final.log`, and
`locked-acceptance.log` remain local. The first mounted test initially assumes
a hidden widget already has width; its corrected setup establishes visible
layout before checking repeated frames. No regression failure remains new.
The full repository suite is not run because project instructions exclude the
full TUI suite and require bounded owner tests. No executed test skips or
xfails. Existing silent catches in `cli.py` remain unchanged. This repair adds
no error handler and changes no dependency.

## Real terminal evidence

Run the existing `startup-composition-verification/runtime.py::trial` through
its public launcher. Use one empty-cache first/second pair per package version,
with separate scratch profiles and caches. Capture each start every 0.1 seconds
for 14 seconds. No test, profiler, or import hook runs concurrently.
The public command is `hermes chat --provider custom --model synthetic-model`;
it reaches Textual without the Ink flag. The synthetic provider uses loopback
port 9 and receives no model request.

Before-repair results are in [runtime.json](runtime.json). Layout-only results
are in [runtime-after.json](runtime-after.json). Final results are in [runtime-final.json](runtime-final.json). Each result retains startup logs, cache outcomes,
white redraw capture indexes, and the original pass predicate.

| TTE | Start | Frames | Elapsed | Stop | Hero/logo cache hit | White redraw captures |
| --- | --- | --- | --- | --- | --- | --- |
| 0.14.0 | first | 357 | 6.45 s | exhausted | False/False | 5 |
| 0.14.0 | second | 357 | 5.93 s | cache | True/True | 3 |
| 0.14.2 | first | 348 | 6.25 s | exhausted | False/False | 3 |
| 0.14.2 | second | 348 | 5.81 s | cache | True/True | 3 |

All four runs report 60 fps and contain no producer stop warning.
The second starts prove completed hero cache writes and both cache hits.
Final capture files use the `runtime-<version>-3-<state>-captures.json.gz` names.

The composition specification's three pairs per version and same-process
package attribution remain separate gates. Passing this timing pair does not
claim those gates, launch-latency acceptance, or a terminal paint rate.

## Recovery and maintenance

Revert this repair to restore unconditional banner layout and Textual's default
timer behavior. No durable user data or cache format changes. Scratch caches
isolate each terminal pair; production caches remain untouched.
The canonical TUI skill records visual geometry and timer skip behavior.
The project memory and its index mirrors record the remaining scope limits. Feedback and user/reference
memory updates are skipped because this task adds no lasting user correction,
preference, or external pointer. No push runs.
