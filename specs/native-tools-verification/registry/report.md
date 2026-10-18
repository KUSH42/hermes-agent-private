# Registry implementation evidence

The shared registry checks pass. The repository suite retains baseline failures
and skips. Environment adapters and consumer migrations remain separate work.

## Scope and revision

This report covers NT-R-AC1, NT-R-AC2, and NT-R-AC3 from the
[registry spec](../../2026-10-18-native-tools-registry-spec.md).
`results.json` records the check time, platform, Python version, revision, dirty
files, suite summaries, and failure identities. The branch is `dev`.
Other work changes this shared checkout during verification. The recorded
revision anchors the evidence; it does not identify an isolated snapshot of all
unrelated files. The baseline revision recorded during its run is `065d5f92326`;
the final-run revision recorded during its run is `8995a53a166`.

The changed registry files are `hermes_cli/native_tools/*.py`,
`hermes_cli/config.py`, `hermes_cli/main.py`, and
`tests/native_tools/test_registry.py`. No TUI production file changes belong to
this task. Descriptor payload adapters remain under their consumer specs.
Default descriptors expose status probes; calls reject unapproved payloads.
`registry_enabled` remains false. The installer will supply managed paths and
manifest versions through the registry's `managed_lookup` adapter.

## Commands and results

The following checks run on Linux x86_64 with Python 3.11.13 and Textual 8.2.8.
Logs remain local because raw suite output can contain unrelated workspace data.
The tracked `results.json` retains failure identities and aggregate results.

| Check | Exact command or procedure | Result |
| --- | --- | --- |
| Baseline | `timeout 1200 scripts/run_tests.sh --ignore=tests/tui` | 25,808 passed; 168 failed; 13 errors; 73 skipped. |
| Final broad check | `timeout 1200 scripts/run_tests.sh --ignore=tests/tui` | 25,833 passed; 167 failed; 13 errors; 73 skipped. No new failure identities. |
| Registry verification | `scripts/run_tests.sh tests/native_tools/test_registry.py` | All 24 parameterized cases pass; no skips. |
| Focused checks | `scripts/run_tests.sh tests/native_tools/test_registry.py::<test_name>` for each of the ten named tests | All focused cases pass. The consumer-path assertion first used a basename where completion returns an absolute path; the corrected assertion passes. |
| Syntax | `python3 -m py_compile hermes_cli/native_tools/*.py tests/native_tools/test_registry.py` | Passed. |
| Lint | `ruff check --select F hermes_cli/native_tools tests/native_tools/test_registry.py --output-format concise` | Passed. |
| Diff | `git diff --check` restricted to task paths | Passed. |
| Host status | Run `venv/bin/python -m hermes_cli.main native status` with a temporary `HERMES_HOME` | Exit 0; 16 rows; no `bin` directory. Sanitized rows: `host-status.json`. |

The project prohibits a full TUI directory run. Both broad runs therefore exclude
`tests/tui`. The canonical runner also excludes integration and end-to-end tests.
The mounted Textual worker criterion runs inside the registry test file.
The existing 73 skips remain skips; this report makes no full-suite success claim.
No third broad run occurs. No dependency is added or changed.

## Acceptance

Each passing result applies to the registry boundary and its tested host runner.
Fake executors do not prove Docker, SSH, Modal, or other environment support.

| Criterion | Result and evidence |
| --- | --- |
| NT-R-AC1 | Passed. Plane/session isolation, concurrent single probe, cancellation with one remaining waiter, abandoned-probe retry, failed shared probes, scoped demotion/refresh/release, and mounted Textual worker assertions pass. `worker-trace.json` records distinct loop and execution thread IDs. |
| NT-R-AC2 | Passed. Real hanging, oversized stdout/stderr, inherited-pipe, and cancelled children are killed and reaped. Tests assert no remaining process group. Reference order, empty PATH, no-match success, exact overrides, rejected adapters, counters, and private exception text checks pass. |
| NT-R-AC3 | Passed for this child's scope. The real CLI parser checks valid, invalid, null, numeric, and unknown-key settings. Fresh status has zero counters and null actual selection. Concurrent settings updates preserve the active backend; the next call uses its new setting. Invalid config writes preserve bytes. A sentinel proves the unchanged completion path stays outside registry routing through false/true/false settings. Consumer enablement and real migrated-route recovery remain under consumer acceptance. |

## Limits and hygiene

The shared suite retains 180 failure/error identities already present in the
baseline. One compression failure is absent from the final run. This task makes
no claim about those unrelated failures or the concurrently changed TUI.

The host runner owns a POSIX process group. Environment executors must declare
and prove bounded cleanup before migration. Interactive jobs stay excluded.
Status performs probes only and never installs, benchmarks, or executes a
capability job. Runtime cache/counters belong to the current process.

Existing immediate `except ...: pass` blocks remain unchanged: 20 in
`hermes_cli/config.py` and 79 in `hermes_cli/main.py`. These counts identify
pre-existing silent catches, not a review of every enclosing error path.
New catches re-raise, log a traceback, or explain the accepted failure.

Skill hygiene: skipped. No matching user-owned native registry skill exists
under the required skill roots; docs-writer has no new reusable domain fact.
Memory hygiene: skipped for project, feedback, user, and reference entries.
The tracked spec, source, tests, and this report own the decisions and evidence.
No TUI production change requires a tui-development skill update.
