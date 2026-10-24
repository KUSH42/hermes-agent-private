# AOD watchdog correction and completion — 2026-10-19

AOD scoped acceptance passes. Commit `65e237df36c` contains the remaining
archive-only source and 44 permitted mock stub additions, plus the approved
thinking-label flag deletion. The invariant is committed separately as
`9f7d6a0fc80`. Nothing is pushed. Full repository suites and real-provider
behavior remain unverified; project policy excludes whole-TUI suite runs.

## Approval and harness result

The user approves `PYTEST_PLUGINS=aod_watchdog`, a rerun of file 73, and
continuation through file 82. `hermes_cli.main` reads `-p` as a profile
before module imports. File 73 passes after removing pytest's plugin
argument and loading the same watchdog through the environment. Original
failure evidence remains in [the capacity report](../capacity-20261019/SUMMARY.md).
`run.py` records the corrected invocation. The 30-second test timeout and
45-second protocol watchdog remain unchanged.

## Comparison and acceptance evidence

`comparison.json` combines retained earlier results with corrected file 73
and files 74–82. All 82 file identities have results: 1,893 passed, 99 failed,
four errors, and 17 skipped. No failure is new against the AOD-T4 reference.
No expected reference identity is missing. The old spacing identity is
superseded by its two parameterized regressions. Four historical watchdog
exits remain recorded; this continuation adds none. Existing failure,
error, and skip counts remain explicit; this is not an all-passing suite.

This is incremental evidence across the approved import, spacing, and
capacity repairs. Earlier files precede those repairs; this is not a fresh
final-tree run of all 82 files. Each repair has its separate affected-file
verification. The user's approved continuation preserves this scope.

`changed-tests-check.json` confirms all 50 mapped stub nodes pass.
`test-diff-check.json` confirms 44 stub additions, the approved thinking-label
removal, and no other test changes in the source commit. The separate
invariant commit preserves AOD-T2 ownership. `final-source-check.json`
confirms all 32 recorded source/test hashes match the tested tree and the
committed blobs. These checks establish AOD-1-AC1..AC4 together with the
retained flag-invariant run and mapped test table. The historical AOD-2 and
AOD-3 comparisons and renewed regressions remain in the linked
[renewal report](../renewal-20261019/SUMMARY.md).

`static-checks.json` records an empty transcript-enabled test scan. Ruff
reports 34 existing errors, against 35 in the earlier pending report; no
new diagnostic identity appears. Vulture adds no finding. Both commands
retain nonzero exits. Initial lookup under `venv/bin` fails because those
executables are on the host PATH; the completed checks use the installed
host commands. No dependency is installed or changed.

## Documents and terminal checks

AOD-T6 adds the OHM follow-up owner pointer and removes the obsolete
`LiveOutput` reservation sentence from the skill reference. Its dated
changelog records the removal. `document-scan.txt` contains only permitted
history and OHM follow-up matches. The completion plan and handover point
to this report.

`terminal.py` reuses the existing PTC and ORD procedures with separate output
paths. PTC at 120×40 passes startup visibility, first-turn order, resume,
raw-escape checks, and the pre-capture-drop log check (`ptc/live-result.json`).
ORD at 160×48 has 86 captures, 72 during argument streaming, and 67 header
captures. Both paragraphs precede the tool header in every checked capture;
zero order violations occur (`ord/result.json`). The 22,880-byte argument
stream finishes. Both terminal procedures run against the exact runtime
hashes confirmed after the source commit. The fixtures use local synthetic
providers and isolated temporary homes; real-provider behavior is unverified.

## Resource checks and exclusions

`limits-check.txt` records effective cgroup values: `cpu.max=200000 100000`,
`memory.high=4294967296`, `memory.max=6442450944`, `memory.swap.max=0`, and
`pids.max=256`. Each file runs serially in a fresh service with Nice 15,
idle I/O priority, and a 600-second service deadline. No service reports a
resource-limit stop. Live file-81 sampling reports zero service swap.
Host preflight reports 28 CPUs, 21 GiB available RAM, and 28 GiB used swap.
Desktop responsiveness is unmeasured. Terminal checks use the same limits.

No new test is written in this continuation; the single-new-test check is
therefore skipped. Full repository and whole-TUI suites do not run because
this task uses the authorized targeted continuation. THQ-D2 remains paused;
THS remains unstarted. AOD completion does not close the full placement plan.

## Hygiene and recovery

The canonical TUI skill records the pytest/profile option conflict and the
removed reservation route. `agents-links check` and `git diff --check` pass.
No new memory entry or index synchronization is required: tracked owners and
the existing handover pointer contain the durable facts. Feedback and user
memory updates are skipped because no new lasting preference is introduced.
No concept, dependency, schema, or durable-format change occurs. Existing
exception catches retain their documented swallow reasons or traceback logs;
this continuation adds no production exception block.

The source commit leaves unrelated report SVGs and older evidence untouched.
Revert the AOD commits in reverse order to restore earlier behavior; child
specs own their rollback. No deployment or shared service change occurs.
Retained evidence replaces personal home prefixes and hostnames. Two text
artifacts remove trailing whitespace for the repository whitespace check;
XML statuses and failure identities remain unchanged. Logs are
compressed after all services stop. Temporary ORD home contents remain local
and are excluded from the committed evidence.
