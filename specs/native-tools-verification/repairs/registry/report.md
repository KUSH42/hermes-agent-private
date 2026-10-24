# Registry repair verification

The five repair criteria pass on Linux x86_64 with writable cgroup v2
delegation. Overall acceptance remains partial: the broader test run fails
outside the repaired files and stops before full coverage.

## Source and environment

The tested base is `9a00a162119` on `dev`, plus this repair. Python is 3.11.13.
[Results](results.json) records final production and test source hashes, case
durations, process identities, containment membership, stage deadlines, and
helper stop assertions. [Runtime results](runtime.json) records the same
production hashes and real core-tool results. Timestamps use UTC RFC 3339.

## Checks and limits

The following commands define the verification scope.

| Check | Command or procedure | Result |
| --- | --- | --- |
| Native baseline | `scripts/run_tests.sh tests/native_tools/test_registry.py tests/native_tools/test_install.py --junitxml=/tmp/native-registry-baseline.xml` | 105 passed; no skips. |
| Default baseline | `scripts/run_tests.sh --junitxml=/tmp/native-registry-full-baseline.xml` | Interrupted after 11 failures, 2,805 passes, and 8 skips. |
| Final native gate | `scripts/run_tests.sh tests/native_tools/test_registry.py tests/native_tools/test_install.py -o junit_logging=all --junitxml=/tmp/native-registry-final.xml` | 149 passed; no failures or skips. |
| Broad regression gate | `scripts/run_tests.sh --maxfail=11 --junitxml=/tmp/native-registry-full-final.xml` | 32 failures, 9,321 passes, 14 skips; incomplete. Worker scheduling exceeds the failure threshold. |
| Static checks | `ruff check hermes_cli/native_tools/execution.py hermes_cli/native_tools/registry.py hermes_cli/native_tools/pins.py tests/native_tools/test_registry.py tests/native_tools/test_install.py` | Passed with the existing host executable; Ruff is absent from the virtual environment. |
| Import syntax | `venv/bin/python -m compileall -q hermes_cli/native_tools` | Passed. |
| Whitespace | `git diff --check` | Passed. |

The broader run confirms all 11 baseline failures. The other 21 failures occur
in gateway progress, CLI status/context warnings, banner helpers, command
aliases, skill warnings, and file quoting. The interrupted baseline did not
reach those cases. Their baseline state remains unverified; no repair-related
failure appears in the native gate. Failure identities are in `results.json`.
The broader run precedes the final launcher isolation and encoding edits;
the final native gate renews the affected paths. The default suite remains
unverified beyond the recorded tests. No third broad run occurs.

## Criterion evidence

The repair spec owns the requirements; this table records their results.

| Criterion | Result and evidence |
| --- | --- |
| NTR-1-AC1 | Passed: real contained helpers exceed their stage budget unless stopped; last-waiter cancellation stops them, while one cancelled waiter preserves another. Timed assertions and helper identities are in `results.json`. |
| NTR-2-AC1 | Passed on the claimed Linux mechanism: detached descendants stop after success, timeout, cancellation, and overflow through both executor and registry. Tests assert empty containment and direct-child reaping. Setup rejection starts no target; injected cleanup uncertainty overrides success and cancellation without fallback. Startup hooks cannot run before containment. |
| NTR-3-AC1 | Passed: failed metadata, missing paths, invalid versions, nonzero exits, stalled lookup, and stalled version execution preserve PATH. Fresh status agrees. Stage observations preserve original deadlines; insufficient budgets start no work. |
| NTR-4-AC1 | Passed: fresh and cached probe errors leave invocation counts at zero. Three real failed invocations still demote; success does not reset counts. |
| NTR-5-AC1 | Passed: controlled probe, native success/error, Python adapter, status, and dispatch races return cancellation after closure and leave stores empty. Cleanup uncertainty remains terminal after release. Other sessions remain usable. |
| NT-R-AC1 through NT-R-AC3; NT-IN-AC1 | Renewed through the final 149-case gate. |
| NT-IN-AC2 | Renewed through installer fixtures and the real-host procedure below; other operating-system runtimes remain unverified. |

## Real-host procedure

The procedure uses temporary isolated storage and synthetic input.

1. Set `HERMES_HOME` to a temporary directory. Run `Installer().install(tool)`
   for each `load_manifest()['core']` identity, using production HTTPS transport.
2. Create `native-evidence.txt` with synthetic text. Through exact
   `Registry.call` overrides, run `rg --files CORPUS`, `fd --type f . CORPUS`,
   and `fzf --filter native-evidence` with `native-evidence.txt` on stdin.
   Require successful results containing the filename.
3. Run a fresh `venv/bin/python -m hermes_cli.main native status` process.
   Require available, pinned core rows. Remove the temporary home afterward.

All three installs and calls pass: rg 14.1.1, fd 10.5.0, and fzf 0.74.5.
The native gate separately verifies that unclaimed containment preserves
installed bytes and keeps registered Python reference adapters.

## Rollout and recovery

Consumer migration remains disabled. The executor creates temporary cgroups
inside existing delegation; it changes no system configuration or privileges.
The isolated launcher joins before target execution. Cleanup uses `cgroup.kill`,
reaps the direct child, verifies empty population, and removes the group.
Unclaimed hosts skip native descriptors. Setup or cleanup uncertainty on a
claimed host is terminal. No durable format changes or deployment occur.
Reverting the repair requires authorization and restores documented defects.

## Hygiene

No dependency changes or uncommented silent catches occur. Skill updates are
skipped because this repair changes no matching user-authored Codex skill
domain or TUI code. Memory updates are skipped because code and tracked
contracts own the lasting facts. Unrelated working-tree changes remain outside
this repair, including the existing concept comparison-table edits.
