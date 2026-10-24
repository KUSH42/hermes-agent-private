# AOD capacity repair and continuation — 2026-10-19

The capacity repair passes 34 checks and is committed as `1b60bea25c1`.
AOD remains incomplete: verification stops at file 73 on one new profile
loading failure. Nine files, the proposed harness correction, and the
AOD-T6/AOD-T7 document and terminal checks remain unverified. Nothing is
pushed. Earlier AOD source and test edits remain uncommitted.

## Approved work and repair

The user grants approval to repair the teardown capacity failure and
continue the remaining 47 files. [The AOD owner](../../spec_archive_only_display.md)
tracks AOD-C1 and AOD-C2. [The repair report](REPAIR.md) records the cause,
baseline, regression, final checks, and recovery behavior. The repair
retains raw admitted source, marks unfinished projection interrupted,
finishes the writer, and releases its workspace/cache reservations.

The baseline has 30 passes and the reported teardown failure. The corrected
new regression reproduces the metadata reservation failure. The repaired
regression passes alone. The final affected selection has 34 passes,
zero failures, and zero skips.

Five repair XML files receive an evidence-only redaction correction after
the repair commit: `host` replaces a raw angle-bracket hostname marker
that made XML attributes invalid. Every corrected XML parses; statuses and
counts remain unchanged. Logs retain the recorded failures.

## Continuation result and stop

Files 36–73 finish serially in fresh systemd user services. `comparison.json`
combines the retained earlier selection, repaired file 35, and these 38
files. It records 1,715 passed, 79 failed, four errors, and 17 skipped.
Exactly one failure is new against the AOD-T4 reference. The other
78 failures and four errors retain reference failure identities. Four
watchdog results remain from the earlier selection; this continuation
adds none. No expected reference identity through file 73 is missing.
The earlier spacing test identity is superseded by its two parameterized
regressions. The two added import regressions remain separately reported
in the earlier repair evidence.

The new failure is:

`tests/tui/test_transcript_sessions.py::test_failed_resume_preserves_current_reading_state`

Its reference passes. Importing `hermes_cli.main` raises `SystemExit: 1`
after `FileNotFoundError: Profile 'aod_watchdog' does not exist`. The
likely cause is CLI profile parsing of pytest's `-p aod_watchdog` option.
This cause and its correction remain unverified. No isolated rerun, test
change, or production repair follows the stop.

AOD-T5 step 3 requires: “the user decides before work continues.” Proposed
next action: load the watchdog through `PYTEST_PLUGINS=aod_watchdog`,
remove its `-p` argument, rerun file 73, then resume files 74–82. Preserve
the watchdog and normal test timeouts. This invocation change requires
the user's next decision. The runner remains unchanged at this stop.

`comparison.json` lists the nine unverified files. AOD-T6 and AOD-T7 stay
pending. Earlier terminal evidence predates the three production repairs
and needs renewal. THQ-D2 remains paused and THS remains unstarted.

## Resources and source coverage

The preflight verifies effective cgroup values: `cpu.max=200000 100000`,
`memory.high=4294967296`, `memory.max=6442450944`,
`memory.swap.max=0`, and `pids.max=256`. Every file service uses Nice 15,
idle I/O priority, and a 600-second service deadline. The normal test
timeout stays at 30 seconds; the evidence watchdog stays at 45 seconds.
Host preflight reports 28 CPUs, 22 GiB available RAM, and 29 GiB used swap.
The live sample in `limits-check.txt` reports zero service swap. No service
reports a resource-limit stop. Desktop responsiveness is unmeasured.

`run.py`, `resume-manifest.json`, `results.json`, per-file XML/logs, and
per-node JSONL journals retain invocations, limits, results, and UTC times.
`source-manifest.json` records 32 source/test hashes.
`final-source-check.json` confirms they stay unchanged after repair commit
`1b60bea25c1`. Earlier files precede the repair; the combined result is
incremental evidence, not a fresh final-tree run of all 82 files.

`changed-tests-check.json` confirms all 50 mapped stub tests pass in this
selection. Pending stub-file diffs contain only the permitted assignments;
the separately owned invariant and thinking-label edits remain.
`static-checks.json` records an empty transcript-enabled test scan and only
the permitted history/absence-assertion residency matches. AOD-1-AC4 stays
partial until AOD-T5 and its required source commit complete.

Full repository and TUI-directory suites are excluded by project policy.
AOD-T6 and AOD-T7 do not run after the new stop. No THQ or THS checks run.

## Hygiene

The canonical TUI skill records the repair and deterministic fixture.
`agents-links check` passes. The existing handover reference memory points
to the current section; memory index targets stay unchanged. New project,
feedback, and user entries are skipped because tracked owners already
record the reusable facts and decisions. No dependency, concept, schema,
or durable format changes occur. Existing documented exception catches
remain. Unrelated SVGs and older untracked evidence stay untouched.

Retained evidence replaces the personal home prefix, temporary-test
username, and hostname. Logs are compressed after the controller stops.
All test services are inactive at this checkpoint.
