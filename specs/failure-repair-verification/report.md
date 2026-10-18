# Reported failure repair verification

All 32 reported failures pass. The affected-file gate passes 684 tests,
including all 149 native-tools cases, without skips. Repository-wide
acceptance remains partial: the final default run stops with three existing
failures. Tests beyond that stopping point remain unverified.

## Repairs

The repair restores the missing PyPI update helpers and the no-git fallback.
The status formatter reads compression count before either width branch.
Discord skill name collisions now increment the hidden count and log the
conflicting names. The shared test fixture resets provider health between
tests. Banner, progress, alias, and path tests use explicit inputs instead
of active skin state, registry capacity assumptions, or one quote style.
The context-warning fixture supplies the current startup lifecycle state.

The local ACP package changes from 0.8.1 to the existing tracked pin, 0.9.0.
Dependency declarations and the lockfile remain unchanged.

## Evidence

[Results](results.json) records case identities, source hashes, environment,
and limitations. [Reported cases](reported-cases.json) owns the exact
32-case selection from the earlier registry report. The
[execution plan](../2026-10-19-reported-failures-plan.md) owns progress.

| Check | Result |
| --- | --- |
| Default baseline | Console: 507 failed, 28,582 passed, 76 skipped, 13 errors; xdist internal error after 1,048.24 seconds. |
| Targeted baseline | 24 failed, 215 passed; no skips. |
| Exact reported cases | 32 passed; no failures or skips. |
| Individual new and fixture checks | 6 passed; no failures or skips. |
| Affected-file regression gate | 684 passed; no failures or skips. Includes 149 native-tools cases. |
| Final default run, `scripts/run_tests.sh --maxfail=1` | 3 failed, 13,465 passed, 14 skipped; incomplete after 185.46 seconds. |
| Ruff | All nine checked files pass. |
| Python compilation | `cli.py`, `hermes_cli/banner.py`, and `hermes_cli/commands.py` pass. |
| Whitespace and skill links | `git diff --check` and `agents-links check` pass. |

The baseline XML includes additional synthetic worker records: its case
counts are 28,584 passed and 14 errors. The console summary above counts
28,582 passes and 13 errors. Neither record proves full baseline coverage.

The final run reports these failures; all three also fail in the baseline:

- `tests/cli/test_cli_file_drop.py::TestNonFileInputs::test_long_slash_command_does_not_raise`
- `tests/hermes_cli/test_opencode_go_flat_namespace.py::test_deepseek_v4_flash_stays_on_opencode_go`
- `tests/plugins/web/test_web_search_provider_plugins.py::TestBundledPluginsRegister::test_all_seven_plugins_present_in_registry`

No new failure appears before the final stopping point. Worker scheduling
allows three failures despite `--maxfail=1`. No third default run occurs.
Integration and end-to-end directories remain excluded by the canonical
runner. Unexecuted tests and the 14 final skips remain outside acceptance.

## Source and scope limits

The initial revision is `beb5833b291` on `dev`. Other work changes TUI files
and adds commits through `da7a0f2aef4` during this session. These changes limit
broad-suite attribution. Source hashes describe working-tree files, including
existing unrelated CLI edits. The repair preserves that work and commits only
its own source, tests, skill note, plan, and summarized evidence. Raw local
logs and XML remain uncommitted because they contain machine-specific paths.

No deployment or durable data migration occurs. A separate revert can undo
the source repair after authorization.

## Hygiene

The TUI skill records the fixture and status formatter details. Memory and
feedback updates are skipped: no lasting fact remains outside source,
tracked evidence, or existing history. No direct dependency is added.

Existing pass-only handlers without inline reasons remain unchanged:
`cli.py` has 112, `hermes_cli/banner.py` has 3,
`hermes_cli/commands.py` has 11, and `tests/conftest.py` has 12.
The added network error handler logs its traceback.
