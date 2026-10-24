# AOD continuation and two repairs — 2026-10-19

The import cycle and same-type bootstrap spacing defect are repaired.
Their final checks pass: 20 import/collection checks and 12 layout checks,
with no skips. AOD acceptance fails its no-new-failure criterion at file
35. The remaining 47 files are unverified. Nothing is pushed.

## Approval and execution

The user says “approve and continue”, then clarifies “oh i meant for u to
fix the import error”. The user later says “fix spacing”. The owning
[AOD spec](../../spec_archive_only_display.md) records the execution tasks.
The original 16-file run remains intact. This continuation covers files
17–35 of the same 82-file selection. Each file runs serially in a fresh
systemd user service with the existing watchdog and test timeouts.

`limits-check.txt` confirms `CPUQuota=200%`, `MemoryHigh=4G`,
`MemoryMax=6G`, `MemorySwapMax=0`, `Nice=15`, idle I/O priority,
`TasksMax=256`, and a 600-second service deadline. A preflight cgroup probe
also verifies the effective CPU, memory, swap, and process ceilings. The
host preflight has 28 CPUs, 22 GiB available RAM, and 29 GiB used swap.
The live file-18 service sample has zero swap. Desktop responsiveness is
not measured. No service reports a resource-limit stop.

The controller pauses for each repair. File 18 is already running during
the import repair. File 33 finishes while its controller is paused for the
spacing repair. Controller elapsed times include these pauses and are not
pure test runtimes. The short import checks overlap file 18; the main
selection has one file service at a time. `repair-source.json` records
source hashes and coverage phases. Earlier evidence does not establish
post-repair source coverage.

## Import repair

`widgets.prose` imports its base from `widgets.renderers`, whose eager
compatibility re-export imports the unfinished prose module. The modules
and failing file match HEAD before repair. Prose-first fails in a fresh
process; renderers-first succeeds.

`widgets.renderers.__getattr__` now resolves the two prose class exports
on first access and caches their identities, following the widgets
package's PEP 562 convention. A type-checking import keeps static exports
visible. No import preload or test-order workaround occurs.

`tests/tui/test_prose_imports.py` checks both import orders in fresh
subprocesses, compatibility class identity, the base class, and unknown
attribute behavior. `import-baseline.xml` has one expected failure and one
pass. `import-single.xml` has one pass. `import-final.xml` has 20 passes:
two import cases and all 18 original file-16 tests. The collection failure
is resolved.

## Spacing repair

The empty response block has a trailing bootstrap spacer. A subsequent
same-type block formerly mounts after that spacer, leaving an extra blank
row between the blocks. `MessagePanel._bootstrap_type_gap` now retains
that spacer as the insertion boundary for consecutive same-type blocks.
Different-type gaps, direct child order, and mount acknowledgements remain.
Tool CSS rhythm stays owned by `docs/concept.md` “Multi-block rhythm”.

The mounted regression covers both empty and populated prose. The populated
case uses `write_with_source(Text(...), plain)` because a zero-width archive
placeholder need not record plain lines through `write`. The baseline has
one expected failure and one pass; the repaired empty case passes alone.
`spacing-final.xml` records 12 passed, zero failed, zero skipped for the
complete layout file. Its two parameterized cases supersede the old
reference identity in `comparison.json`.

File 32 first stops on the previously approved spacing finding. The
assertion matches `renewal-20261019/spacing-reference.xml` exactly.
`supplemental-reference.json` records only that HEAD-proven reference gap.
The later repair replaces file 32 in the aggregate; its original failing
XML remains as evidence.

## Selection result and stop

`comparison.json` combines original files 1–15, repaired file 16,
continuation files 17–35, and repaired file 32. It records 924 passed,
28 failed, four errors, and one skipped. All expected reference nodes are
accounted for, including the superseded spacing identity. The two new
import regression cases are reported separately above.

Four watchdog exits retain known failing reference identities. Other
reference failures remain unchanged. The one new failure is
`tests/tui/test_output_panel.py::test_queue_backpressure_does_not_crash`.
Its reference result is passed. The capacity assertion in the test runs,
but teardown raises `CapacityError: Output capacity reached` when
`TranscriptService.finish_close` finishes a parser and reserves entry
metadata. The underlying cause and repair are unverified. The failure
uses a real app, so AOD-T5's permitted mock stubs do not apply.

AOD-T5 step 3 states: “Any other new failure stops AOD-T5. Record a finding;
the user decides before work continues.” The controller stops before file
36. A decision to diagnose, repair, and resume files 36–82 is requested.
No new capacity repair or test rerun occurs.

AOD-T6 remains pending. AOD-T7's terminal evidence predates both production
repairs and requires renewal or reconciliation. THQ-D2 remains paused and
THS remains unstarted. Full repository and whole-directory TUI commands do
not run because project policy requires targeted TUI tests.

## Hygiene

The canonical TUI skill records both repairs and their testing patterns.
`agents-links check` passes. New memory entries are skipped because the
causes, choices, and evidence have tracked owners; no new external
constraint or lasting user preference needs a separate memory. No dependency,
concept, schema, or durable-data format changes occur. No exception handler
is added. Existing best-effort catches in the two changed widget modules
remain unchanged. The earlier pending AOD source and test changes remain
separate from these repairs; unrelated SVGs and evidence remain untouched.

Retained text replaces the personal home prefix and machine hostname.
Raw logs are compressed after the controller stops. Failed services are
inactive; no test service remains running at this checkpoint.
