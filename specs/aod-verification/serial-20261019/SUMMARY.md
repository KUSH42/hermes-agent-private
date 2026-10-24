# AOD third selection — 2026-10-19

AOD remains partially implemented and partially accepted. The approved third
selection stops at a new collection error after 16 of 82 file invocations.
The result is 361 passed, 17 failed, and one collection error. All 17 test
failures match failed reference identities. The remaining 66 files and
18 nodes in the collection-error file are unverified. No production or test
source changes occur. THQ-D2 stays paused; THS stays unstarted. Nothing is
pushed.

## Approval and execution

The user says “ok go” after the proposal to use low CPU priority, one
worker, and CPU and memory limits. The user also requests that the project
`AGENTS.md` record this rule. Commit `2ddb5aed077` contains only that rule.

[AOD-T5](../../spec_archive_only_display.md) owns acceptance. The earlier
[renewal summary](../renewal-20261019/SUMMARY.md) owns the reference results.
`run.py` reads the same 82-file selection from `final-command.json`.
`manifest.json` records the revision and exact properties. Each file runs
serially in a fresh systemd user service through `scripts/run_tests.sh`.
The two mock-consumer files use one xdist worker; other files use zero xdist
workers, which executes tests in one process. Neither mock-consumer file
is reached before the stop.

The verified service properties are `CPUQuota=200%`, `MemoryHigh=4G`,
`MemoryMax=6G`, `MemorySwapMax=0`, `Nice=15`, idle I/O priority, and
`TasksMax=256`. Each file has a 600-second service deadline. The existing
30-second test timeout and evidence-only 45-second protocol watchdog stay
unchanged. `limits-check.txt` records effective limits on a running file.
A separate live sample records about 500 MB RAM and zero swap for file 5;
this sample is not a whole-run peak. Systemd retires successful units before
some metric reads, so `[not set]` is not zero resource use. No service reports
a resource-limit or watchdog stop. Desktop responsiveness is not measured.

The 16 invocations total 167.04 seconds. File 16 exits with code 2;
`run.py` stops before file 17. Per-file compressed logs, XML, node journals, command
arrays, exit codes, and available service metrics remain in this directory.
`summarize.py` produces `comparison.json` against the recorded reference.
No test rerun occurs after this stop.

## Collection failure

`tests/tui/test_aud4_st_fixes.py:15` imports `InlineProseLog` from
`hermes_cli.tui.widgets.prose`. That module imports `widgets.renderers` at
line 27. `widgets.renderers` imports `InlineProseLog` back from the partially
initialized `widgets.prose` at line 1369. Collection raises `ImportError`.
See `16-test_aud4_st_fixes.log.gz` and `.xml`.

`git diff --quiet HEAD -- tests/tui/test_aud4_st_fixes.py
hermes_cli/tui/widgets/prose.py hermes_cli/tui/widgets/renderers.py` exits 0.
The test and both modules match HEAD. Earlier combined collection reaches
all 18 nodes, while this fresh-file invocation cannot collect them. A
separate isolated HEAD reproduction and the root-cause repair remain
unverified. No import workaround or production repair is applied.

`source-check.json` confirms that all 18 pending production hashes and all
ten pending test hashes match the handover manifest. Existing PTC and ORD
runtime evidence therefore retains its source match, but AOD-T7 and overall
AOD acceptance remain incomplete.

## Stop and next decision

AOD-T5 step 3 requires a stop for a new failure outside the permitted mock
stubs: “Any other new failure stops AOD-T5. Record a finding; the user decides
before work continues.” This collection failure is outside those stubs.
The next decision is whether to diagnose the isolated import failure and
continue the remaining 66 file invocations. No fourth full selection is
proposed. AOD-T6 document cleanup and AOD-T7 reconciliation remain pending.

## Hygiene

The canonical TUI skill records the fresh-file collection failure. The
project instruction owns the new test-resource rule. New memory entries
are skipped because the rule and findings have tracked owners; the existing
handover pointers remain valid. No dependency, concept, schema, deployment,
or durable user-data change occurs. Full repository and whole-directory TUI
runs remain excluded by project policy. No new exception handler is added.

Evidence removes personal home prefixes and machine hostnames. Command arrays
use `~` for the home directory; expand that prefix before reuse. The retained
failed services are stopped; no test service remains active at handover.
