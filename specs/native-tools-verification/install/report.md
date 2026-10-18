# Native installer verification

The targeted installer and registry checks pass. Real Linux x86_64 installation,
status, core capability calls, and retained-binary recovery pass. The final broad
run has five new failure identities. Overall acceptance remains partial because
that regression gate is unresolved. Other platforms have fixture evidence only.

## Scope and environment

This report covers NT-IN-AC1 through NT-IN-AC4 in the
[installation spec](../../2026-10-18-native-tools-install-spec.md).
The branch is `dev`. `results.json` records UTC check time, source hashes,
revision, dirty paths, and suite failure identities. The shared checkout contains
unrelated TUI edits; this task leaves those edits outside its commit.

The implementation adds `hermes native install [tool]`, host-managed lookup,
manifest validation, bounded HTTPS downloads, archive inspection, process locks,
prepared and committed receipts, durable recovery generations, and the recovery
API. Installation changes no live registry cache or environment-plane state.
The pin manifest owns exact asset identities. Tirith remains report-only under
NT-D5. Consumer migration and bench adoption remain separate tasks.

## Checks

The canonical runner uses Python 3.11.13, four workers, UTC, and credential
removal on Linux x86_64. Logs remain local because broad output contains
unrelated workspace data. Sanitized results are tracked.

| Check | Command or procedure | Result |
| --- | --- | --- |
| Baseline | `timeout 1200 scripts/run_tests.sh --ignore=tests/tui --junitxml=specs/native-tools-verification/install/baseline.xml` | 167 failed, 13 errors, 25,833 passed, 73 skipped. |
| Focused discovery | `scripts/run_tests.sh tests/native_tools/test_install.py tests/native_tools/test_registry.py` | One test used an entry limit that still allowed its single entry. The corrected entry-limit case passes alone. |
| Focused fixes | Runner with `test_interrupted_install_never_exposes_partial_executable`, `test_process_lock_preserves_publication_and_recovery_state`, and the entry-limit case | All four parameterized cases pass. |
| CLI and receipt checks | Runner with `test_cli_failure_preserves_fallback_and_cleans_staging`, `test_sigint_cleans_active_staging_and_stops_batch`, the process-lock test, and the unrecognized-receipt test | All 12 cases pass. |
| Approved parser and platforms | Runner with `test_upstream_revision_suffix_keeps_exact_release_version` and `test_unsupported_platform_preserves_existing_fallback` | All 11 cases pass. |
| Targeted final | `scripts/run_tests.sh tests/native_tools/test_install.py tests/native_tools/test_registry.py` | 105 passed; no failures or skips. |
| Final broad | `timeout 1200 scripts/run_tests.sh --ignore=tests/tui` | 172 failed, 13 errors, 25,909 passed, 73 skipped. Five new failure identities; none are installer tests. |
| Isolated vision | Runner with the two new `TestVisionDispatchLoopSafety` identities | Both pass alone. Their broad-run cause remains unverified. |
| Syntax | `python3 -m py_compile hermes_cli/native_tools/*.py tests/native_tools/test_install.py` | Passed. |
| Lint | `ruff check --select F hermes_cli/native_tools tests/native_tools --output-format concise` | Passed. |
| Package inclusion | `setuptools.find_packages` with the configured include list; inspect the native package-data entry | Native package, manifest, and license data are included. No wheel build runs. |
| Diff | `git diff --check` for task paths | Passed before evidence finalization; repeat before commit. |

The full default suite does not run because project rules prohibit the complete
TUI directory run. Both broad checks exclude `tests/tui`; the wrapper excludes
integration and end-to-end tests. The 73 baseline skips remain explicit.
No third broad run occurs without user approval.

## Real host procedure

Use a temporary `HERMES_HOME`; run `venv/bin/python -m hermes_cli.main native
install`, then `native status` in a fresh process. Create `corpus/sample.txt`
with synthetic text. Run managed `rg --files CORPUS`, `fd --type f . CORPUS`, and
`fzf --filter native-evidence` with matching synthetic stdin. Require exit 0 and
the expected file or matched text. Require pinned status for every core binary.

For each manifest record, query GitHub's exact-tag release API, select the literal
asset URL, download its bytes, and compare SHA-256 with the manifest and upstream
checksum. Inspect the exact tar member and mode without extracting. Retrieve the
release-tag license and compare bundled and installed bytes. `real-host.json`
records all three successful checks without copying manifest pin values.

Reinstall rg in the isolated root, read its committed previous-generation digest,
and call `Installer(root=ROOT).recover("rg", generation)`. Require a successful
managed `rg --files CORPUS` and fresh pinned status. Remove the temporary root
when the procedure ends. No default user installation changes.

## Acceptance

Each result applies to the supported Linux x86_64 boundary and named fixtures.
Unit fault injection proves operation ordering; it does not prove physical
power-loss behavior.

| Criterion | Result and evidence |
| --- | --- |
| NT-IN-AC1 | Passed. Real CLI dispatch uses an injected local HTTP artifact server. Valid, corrupt, truncated, unsafe, wrong-version, hanging, nonzero, and oversized probes preserve complete bytes or the prior binary. Compressed, member, entry, and time limits pass. Every handled path cleans staging. A transport regression covers urllib closing its stream at EOF. |
| NT-IN-AC2 | Passed. All platform rows have unsupported fixtures where required; real supported installs pass. Tests cover unchanged PATH bytes, unchanged process environment, unknown names, extra arguments, mixed batch results, and actual SIGINT exit 130. Real core install/status/capability results are in `real-host.json`. |
| NT-IN-AC3 | Passed. Tests reject invalid record fields, missing fields, duplicate records, unknown core identities, floating versions, bad hashes, unsafe URLs/member paths, unsupported formats/platforms, and runtime dependencies. Repeated exact-tag upstream asset/checksum/license checks pass. NT-D5 has no changed code. |
| NT-IN-AC4 | Passed. Separate real CLI processes prove lock serialization, bounded lock timeout, release after SIGKILL, and cleanup of abandoned staging. Fault injection interrupts both sides of every observed flush, rename, replacement, and receipt-deletion boundary for first and replacement installs. Retry reconciles absent/old/new states. Unknown destination bytes preserve preparation and return `recovery_required`. Retained-generation recovery, fresh status, and a real capability call pass. |

## Broad regression gate

Overall acceptance remains partial. The final run preserves all 180 baseline
failure/error identities and adds these five failures:

- `tests/test_hermes_state.py::TestSchemaInit::test_schema_version`
- `tests/test_hermes_state.py::TestSchemaInit::test_migration_from_v2`
- `tests/test_hermes_state.py::TestFTS5ToolCallMigration::test_v10_to_v11_upgrade_backfills_tool_fields`
- `tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_vision_dispatch_keeps_loop_alive`
- `tests/test_model_tools_async_bridge.py::TestVisionDispatchLoopSafety::test_two_consecutive_vision_dispatches`

The schema failures report `assert 12 == 11`. `hermes_state.py` changes during
this task and now defines `SCHEMA_VERSION = 12`; it is outside this commit.
The vision failures pass a dict to `json.loads`, which expects JSON text. Both
vision identities pass in one isolated targeted invocation after the broad run.
Their broad-run cause remains unverified; no flake or regression attribution is
claimed. No third broad run occurs, and no unrelated test or production file is
changed to suppress these failures. Next action: resolve concurrent schema/test
state and the vision suite context before another authorized broad comparison.

## Limits and hygiene

The user's 2026-10-18 approval allows rg's optional hexadecimal revision suffix.
Exact parsed-version matching remains required. The first real install exposes
that strict-parser incompatibility; the approved change and focused tests resolve
it. The first real transfer also exposes urllib's closed stream at EOF; a focused
regression and real successful downloads verify its correction.

The implementation adds no Python runtime dependency. Existing
`setuptools>=61.0` remains an unpinned build requirement. Existing optional
`hermes-agent[...]` self references remain unchanged. Native records have exact
pins and no runtime dependencies; no lockfile tool is added. Historical version
examples remain in `docs/native-tools-concept.md`; those measurements and local
installation observations do not define installer pins.

`hermes_cli/main.py` has 81 pre-existing immediate `except` bodies containing
`pass`, counted with Python AST inspection. This task changes only its native
parser registration. The changed registry, descriptors, and native CLI have no
pre-existing immediate pass catches. New recoverable install failures log a
sanitized error code with a traceback; captured process output and URLs stay out
of those logs.

Skill hygiene is skipped: no user-authored native-install skill owns this domain.
Project-memory updates are skipped: contracts, test regressions, and the approval
record are in code, specs, and Git history. Feedback updates are skipped because
this task adds no lasting correction absent from those owners. User/reference
memory updates are skipped because no new preference or external pointer needs
another owner. No TUI implementation or skill file changes belong to this task.


## Schema follow-up — 2026-10-18

The three schema failures are repaired by importing `hermes_state.SCHEMA_VERSION`
in the test expectations. Historical v2/v10 fixture versions and migration
content/search checks remain unchanged. No production schema code belongs to
this follow-up. The original broad counts above remain historical evidence.

The exact three identities first fail, then all pass after the patch. They also
pass against the committed schema-11 source through a temporary preload plugin,
so this test commit does not require the concurrent schema-12 edits to ship.
The wider state/native/isolated-vision check reports 318 passed, two failed, and
no skips. Both tool-count failures are present in the earlier broad baseline;
they are left unchanged. No broad suite repeats for this test/document-only
patch. The earlier 73 broad skips and two vision broad-context failures remain
explicit; overall acceptance stays partial.

[Follow-up results](schema-followup.json) and the
[handover](../../2026-10-18-native-tools-handover.md) record commands, remaining
work, and the commit/push procedure. Raw follow-up logs remain local.


## Tool-count follow-up — 2026-10-18

The two remaining state failures are stale March 7 expectations. The April 20
counter owner and its dedicated tests count call entries plus result entries,
while keeping tool results out of `message_count`. Equal test-file coverage
makes WR-004.7's newer-definition rule decisive. The two tests now follow that
contract and assert unchanged chat-message counts. Production counter behavior
is preserved; the counter name is not a unique-execution metric.

Both focused cases pass. The wider state/counter/native/isolated-vision check
passes all 323 cases without skips. The earlier broad results stay unchanged;
no repository-wide health claim follows from this targeted repair. See the
[handover](../../2026-10-18-native-tools-handover.md#counter-ownership-decision)
and [structured results](tool-count-followup.json) for the selection evidence
and remaining limits.

The counter-repair broad baseline reports 172 failed, 13 errors, 25,909 passed, 73 skipped.
That run collects before the test-only edit and includes the two stale
expectations. The 323-case targeted run is the post-fix verification. No final
broad run occurs because production code is unchanged.
