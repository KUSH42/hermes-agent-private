# Native tools — Registry, execution, and settings

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, vocabulary, lifecycle,
NT-I1, NT-I2, NT-I6, NT-I7
**Addresses:** NT-R; NT-I1, NT-I2, NT-I6, NT-I7; NT-F1, NT-F2, NT-F3
**Test file:** `tests/native_tools/test_registry.py`
**Tests:** Original 24 cases; repaired coverage is recorded in the
[repair report](native-tools-verification/repairs/registry/report.md).

## Summary

Give native tool calls one selection, execution, and status boundary. Keep host
and environment results separate.

## Scope and owners

Own the proposed `hermes_cli/native_tools/` API, backend descriptors, settings
validation, and `hermes native status`. Use `hermes_cli/main.py` for command
dispatch and `hermes_cli/config.py:507` for `DEFAULT_CONFIG`. Consumer specs
reference this API. Do not transfer an existing owner until the concept and this
spec are approved.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. Concept v0.6 is APPROVED. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-R — Registry, execution, and settings

### Problem

`tools/file_operations.py:616` caches command availability locally.
`tools/file_operations.py:584` accepts a shell command string in `_exec`;
`docs/native-tools-concept.md:252` proposes one registry without a concrete
execution adapter. A host cache cannot represent two remote environments.

### Fix

Define synchronous `Registry.call(capability, request, context)` and
`Registry.status(context)` as the consumer interfaces. Consumers dispatch calls
to workers. Neither interface schedules UI publication. Before any probe or
execution, reject a call on the Textual event-loop thread with
`wrong_thread`; rejection starts no child. Consumers own publication checks.

The shared contract has the following fields. Capability payload schemas stay
with the concept's capability table and the relevant consumer spec. Registry
validation rejects unsupported capability, plane, backend, or payload combinations
before execution; consumer migration requires its payload contract to be approved.

| Structure | Required fields and meaning |
| --- | --- |
| Context | `plane` (`host` or `environment`), `session_id`, `cwd` (absolute path in that plane), `generation` (consumer request token), `executor`, and a cancellation token. |
| Session identity | The host uses one process-local token. Each environment owner allocates a new opaque token when its execution session is created or replaced, even for a reused container name. Cwd and generation do not change session identity. |
| Request | `payload` (capability-specific input), `backend` (`None` for configured selection or a registered exact-backend override). The override is for bench evaluation; it never changes configuration. |
| Success | `ok=True`, typed `value`, capability, plane/session, generation, selected descriptor identity, and ordered attempt diagnostics. A valid no-match result is success with an empty value. |
| Failure | `ok=False`, no value, capability, plane/session, generation, and ordered attempt diagnostics. `reason` is one of `invalid_request`, `wrong_thread`, `unsupported_executor`, `cancelled`, `unavailable`, or `exhausted`. |
| Attempt diagnostic | Descriptor identity and outcome: `missing`, `demoted`, `launch_error`, `timeout`, `output_limit`, `parse_error`, `exit_error`, `unsupported_executor`, or `success`. Include exit code when known; exclude input contents and captured output from logs. |

Each descriptor owns its executable, capability and plane support, argv builder,
parser, accepted exit codes, and resource limits. A capability has one ordered
backend list, owned by the registry; descriptors do not own competing orders.
The consumer owns capability-specific result conversion and terminal output.
OSC 52 stays with its serialized terminal writer; registry code never writes
terminal control bytes. Python fallbacks run through registered adapters.

Key probes by plane, session identity, and executable. Cache every probe outcome
except `cancelled` until explicit refresh; concurrent callers share one probe.
Probe exceptions finish that shared probe as unavailable with a diagnostic,
rather than leaving waiters blocked. Count failed capability invocations by
plane, session identity, and descriptor identity. A probe is not an invocation:
no probe failure, fresh or cached, increments counters, and its outcome stays a
visible diagnostic. Missing probes, invalid requests, and cancellation do not
increment counters. Launch, timeout, output, parse, and rejected-exit failures
of an invocation increment once per invocation. Success does not reset the count. At three failures, demote only that
key. Process restart clears all state. Explicit bench refresh clears probe and
demotion state only for the measured capability's executables and descriptors
in the requested session. `release_session(plane, session_id)` closes that
identity under the registry lock before clearing its stores. Closed identities
remain closed until process restart; refresh cannot reopen them. Admission,
probe registration, and final dispatch use the same lock. Registered operations
receive a cancellation token whose `is_set()` combines caller cancellation and
registry closure without changing the caller's token. Python adapters receive
this derived token in their context and must observe it during work. Release
cancels active probes and operations; late results cannot recreate state.
Closed calls return `cancelled`; closed status starts no work and reports every
row unavailable with `degraded_reason=cancelled`. Allocate a new opaque identity
for a new session. Consumers retain responsibility for UI publication.

Use the concept's binary resolution and selection order. Snapshot the setting
and backend order at call entry; configuration changes affect the next call.
A configured unavailable or demoted backend falls through to reference, then
remaining eligible descriptors in their registered order. Under `auto`, exclude
backends rejected by the bench eligibility owner. With no eligible report, use
the concept's reference and first-available order. Try each descriptor at most
once per call. Exhaustion returns failure with diagnostics, never empty success.
An exact-backend override runs only that descriptor, bypasses ranking and
configured preference, and disables fallback. It still obeys availability,
resource, and cancellation checks. Public failure reasons follow this table;
execution details remain in attempt diagnostics.

| Condition | Failure reason |
| --- | --- |
| Invalid request, wrong thread, unsupported adapter, or cancelled call | `invalid_request`, `wrong_thread`, `unsupported_executor`, or `cancelled`, respectively; no fallback. |
| Exact override is missing, demoted, or fails probing before invocation | `unavailable`; preserve `missing`, `demoted`, or the probe failure outcome in its diagnostic. |
| Exact override starts but fails | `exhausted`; record the execution outcome. |
| Configured/auto selection has no successful backend | `exhausted`, including when all backends are missing or demoted. |

A demoted backend needs explicit bench refresh before measurement. Preserve actual backend identity in every success result.

Add lowercase capability keys under `native_tools` in `DEFAULT_CONFIG`, each
with default `auto`. Accept only `auto` or a backend registered for that
capability. Reject unknown keys and non-string values. Invalid initial values
use `auto` and report an error; invalid runtime updates keep the last valid
value. A settings update never mutates a running call. The registry imports the
bench eligibility check when bench support exists; until then one registry-owned
no-report adapter returns no ranking. Bench replaces that adapter; registry code
must not introduce a second report validator or import a missing module.

Define limits in the descriptor defaults: 1 second and 64 KiB per stream for
probes; 2 seconds and 8 MiB per stream for noninteractive jobs. These are proposed
defaults, not measurements. A descriptor override requires a linked consumer
criterion. Start one monotonic probe deadline before resolution; it includes
resolution, version execution, pipe draining, and cleanup. Cache resolution
timeout as unavailable with a `timeout` diagnostic; invocation does not run.
A cancelled probe returns `cancelled` and is not cached when its last waiter
leaves. Start each invocation deadline before spawn. Bound stdout and stderr
separately while reading; reaching either cap before EOF fails without parsing
partial output. Stop on cancellation, timeout, or overflow: kill the owned child
and its owned descendants, close pipes, and reap the child. Reserve the final
100 milliseconds of the deadline for cleanup. On unclaimed host executors, skip native descriptors with attempt outcome
`unsupported_executor` without probing and retain Python reference adapters.
An exact native override returns `unsupported_executor`. Each spawn must
establish containment again before target execution. A claimed executor's setup
failure is terminal, with no child launch or fallback. Cleanup verification or
cleanup deadline failure raises `ExecutionError("unsupported_executor")`,
overriding success, timeout, and cancellation. Start no further native work for
that call. Log a sanitized traceback with descriptor and original stable outcome.
Linux hosts require writable cgroup v2 delegation, `cgroup.kill`, and verified
empty membership after cleanup. Session changes and parent exit do not leave
that containment. Other hosts remain unclaimed. Cancellation returns
`cancelled` without fallback; cancellation of one waiter does not cancel a probe
still needed by another waiter. Log execution failures with traceback. Interactive
jobs remain outside this runner under the interactive child's lifecycle contract.

`Registry(managed_lookup=...)` accepts an argv-builder callable for one
executable; `None` disables managed lookup. The default builder runs
`pins.managed_lookup` in a contained Python helper. That function owns manifest,
profile, and platform resolution; `pins.host_platform` remains shared with the
installer. The helper writes an ASCII-encoded JSON array `[absolute_path,
version]` and exits 0 for a pair, exits 1 with no record, or exits 2 on failure.
Malformed output and other helper failures become `launch_error`. Helper timeout
becomes `timeout`; cancellation and unsupported cleanup remain terminal.

At probe start, read `execution.PROBE_SECONDS` and `execution.CLEANUP_SECONDS`.
When managed lookup is enabled, managed lookup, version execution, and cleanup
share the first half of the outer budget. PATH lookup, version execution, and
cleanup share the remaining half. Each stage reserves the cleanup interval.
If the probe budget is at most twice that interval, cache `timeout` without
starting work. Sequential operations retain their stage's absolute deadline.
Try PATH after nonterminal managed failure only after managed work stops.
If PATH is missing, retain the managed failure; otherwise PATH's outcome wins.
Without managed lookup, PATH receives the whole outer budget.

The executor contract is `resolve(executable, deadline, cancel)` and
`run(argv, cwd, stdin_bytes, deadline, stdout_limit, stderr_limit, cancel)`.
`resolve` searches the target plane only and must honor the shared probe
deadline and cancellation token. Reject unsupported adapters before resolution.
The registry uses `run` for the version probe and invocation. `run` returns separate byte streams, exit code, and cleanup
outcome. It must not use a shell or decode before applying byte limits. The
existing environment owner supplies the adapter; `tools/environments/base.py:787`
currently accepts a shell string. Do not stringify argv into `_exec` and claim
NT-I6 compliance. Until an environment has an approved conforming adapter,
`Registry.call` returns `unsupported_executor` without spawning anything;
consumers retain their existing path. Fake adapters prove the registry boundary,
not real environment support. Real adapter approval and acceptance remain an
external migration prerequisite, not part of this child's implementation claim.

`Registry.status` resolves and probes all registered noninteractive descriptors
for its supplied context in a worker; it never executes capability jobs, installs
tools, or runs a benchmark. Report one row per capability/descriptor with
plane/session, requested setting, prospective selection, path, version, pin
state, availability, failure count, demotion flag, and degraded reason. Use
`unknown` for version/pin state when unavailable; path and prospective selection
are null when absent. Include `last_actual_backend`, null before a successful
call, separately from prospective selection. Unsupported contexts report
`unsupported_executor` without probing. Counts and last selection describe
this registry process only. The CLI command `hermes native status` uses a fresh
host context; it does not report a live TUI's counters or remote sessions.
Status prints all rows and exits 0 despite missing binaries; invalid settings
print diagnostics and exit 2. Register `native` in the main parser and its
`_BUILTIN_SUBCOMMANDS` set. Calls do not require status to run first.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Two concurrent calls, one environment | One probe; each call receives its own result. |
| Same executable, different environment sessions | Separate probe results and failure counters; three failures in one session do not demote another. |
| Backend times out or exceeds either output cap | Terminate and reap child; log traceback; try next backend once. |
| No available backend | Try the registered Python fallback when defined; otherwise return `exhausted` with reasons. |
| Exact override fails | Return that failure; run no fallback and retain configured selection. |
| Cancelled request or call on the event loop | Return `cancelled` or `wrong_thread`; publish no result and run no fallback. |
| Unsupported environment adapter | Return `unsupported_executor`; existing consumer path stays active. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-R-AC1:** With fake host and container executors, call `Registry.call`
  concurrently for the same executable. Assert one probe per context and no
  cross-context result. Any host-to-container cache reuse fails. Verify with the
  registry test file. Assert three failures in one session do not demote another.
  Record probe and invocation thread IDs during a mounted Textual worker call;
  neither may equal the event-loop thread. Direct calls from that thread must
  fail before execution. Save traces under the evidence directory. Evidence:
  `specs/native-tools-verification/registry/`.
- **NT-R-AC2:** With a hanging child, an oversized-output child, and an empty
  PATH, call `Registry.call`. Assert child cleanup, bounded buffers, exact
  fallback order, and visible failures. Assert exact overrides never fall back
  or change configuration; cancellation returns no fallback and no live child.
  Any live child or empty-success substitution fails. Verify on Linux with the registry test file and process
  traces. Evidence: `specs/native-tools-verification/registry/`.
- **NT-R-AC3:** With one valid and one invalid native_tools setting, invoke
  `hermes native status` through the real CLI parser. Assert the active call
  keeps its backend, the next valid call changes backend, and invalid input
  changes no selection. Use one registry instance for update assertions; invoke
  the CLI separately to verify fresh host counters, null last selection, missing
  binaries, invalid-setting exit 2, and no downloads or capability execution.
  Verify the default migration switch and recovery procedure below. Save output.
  Evidence:
  `specs/native-tools-verification/registry/`.

### Tests (10)

The proposed test file exercises public adapters and consumer entry points.

- `test_plane_identity_prevents_host_probe_leak` — A missing container binary
  cannot inherit host availability.
- `test_concurrent_requests_share_one_probe` — Concurrent callers execute one
  probe for one cache key; a blocked resolver respects the probe deadline and
  cancellation without starting an invocation.
- `test_timeout_and_output_overflow_kill_child` — A failed backend releases
  resources and selects a fallback.
- `test_three_failures_demote_backend` — Three failed invocations demote the
  backend only in its session until scoped refresh; success does not reset it.
- `test_invalid_setting_preserves_last_valid_selection` — Invalid configuration
  cannot change an active call.
- `test_explicit_backend_skips_bench_ranking` — An explicit backend wins while
  available; failures remain visible.
- `test_status_runs_without_optional_binaries` — Status reports missing tools
  without downloads or capability execution; a fresh process has no last selection.
- `test_empty_path_preserves_reference_behavior` — Missing binaries preserve the
  capability reference or its declared exception.
- `test_event_loop_rejection_keeps_native_work_in_workers` — Record thread IDs;
  reject direct event-loop calls before spawn.
- `test_disabled_migration_restores_existing_consumer_path` — Default and disabled
  routing preserve the old entry point, including next-call recovery.

The exact-override test also asserts failure never times a fallback and checks
every public failure-reason mapping above. The child cleanup test covers
cancellation, both stream caps, and inherited pipes.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-R-AC1 | passed | Registry implementation on `dev`; concurrent-worktree limits in report | Linux x86_64; Python 3.11.13; Textual 8.2.8 | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus focused and real CLI checks | [Implementation evidence](native-tools-verification/registry/report.md); 24 registry cases pass | Broad suite retains baseline failures and skips. Real environment adapters and consumer migrations remain separate prerequisites. |
| NT-R-AC2 | passed | Registry implementation on `dev`; concurrent-worktree limits in report | Linux x86_64; Python 3.11.13; Textual 8.2.8 | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus focused and real CLI checks | [Implementation evidence](native-tools-verification/registry/report.md); 24 registry cases pass | Broad suite retains baseline failures and skips. Real environment adapters and consumer migrations remain separate prerequisites. |
| NT-R-AC3 | passed | Registry implementation on `dev`; concurrent-worktree limits in report | Linux x86_64; Python 3.11.13; Textual 8.2.8 | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus focused and real CLI checks | [Implementation evidence](native-tools-verification/registry/report.md); 24 registry cases pass | Broad suite retains baseline failures and skips. Real environment adapters and consumer migrations remain separate prerequisites. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Add `native_tools.registry_enabled: false` to `DEFAULT_CONFIG`; this registry
spec owns the key. This Boolean controls migrated consumer routing in both
planes; it does not disable status or bench evaluation. Consumers check it at
call entry. False uses the unchanged entry point; true uses the registry only
when that consumer's spec and executor acceptance pass. Running calls keep their
route. Reject non-Boolean values and retain the last valid value, or false at
startup. Exclude this reserved key from capability-key validation.

Enable one accepted consumer at a time. Stop rollout on output drift, leaked
children, or event-loop execution. Set the key false through the existing config
path and reload the consumer configuration; the next request must use its old
entry point. Verify with a sentinel executor that the next request does not
enter the registry, while an in-flight call finishes on its captured route.
Keep diagnostic evidence without request data. No durable user data migration
belongs to this child.

## Open decisions

No proposal decisions remain. The user approves the NT-I2 session and bench
refresh clarification on 2026-10-18; concept v0.5 records it. The three-pass
review ends with zero findings, so this child is APPROVED and NT-REGISTRY-1 is
complete. Concept v0.6 is APPROVED after its separate full review.
Implementation still requires explicit user instruction.

Environment migration additionally requires a conforming adapter owned by the
environment execution code, with real cleanup evidence for each supported
backend. The registry must report unsupported adapters honestly. The search
child owns the unresolved NT-I5 decision for failing fzf; do not enable that
consumer until its contract passes review. Candidate versions and platform
claims remain outside this child's acceptance.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 10 proposed cases in `tests/native_tools/test_registry.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.

## Review record

The user requests a review loop for this child only on 2026-10-18. Review
checks behavior, ownership, and acceptance coverage against
`docs/native-tools-concept.md` NT-I1, NT-I2, NT-I6, NT-I7, and its selection
and lifecycle clauses. Each pass uses a fresh reviewer. Fix HIGH, then
MEDIUM, then LOW findings; stop at zero findings or the project pass limit.
The central task NT-REGISTRY-1 tracks progress. No implementation is authorized.

Pass 1 reports 2 HIGH, 3 MEDIUM, and 0 LOW findings against the 189-line
proposal. Fixes define session-scoped counters, the shared API and exact bench
mode, status observation, event-loop acceptance, and a named recovery switch.
No findings are rejected. The proposal also states bounded cleanup, unsupported
adapters, and the no-report bench dependency explicitly. Runtime acceptance
remains unverified. Pass 2 reviews the revised proposal and shared contracts.

Pass 2 reports 1 HIGH, 1 MEDIUM, and 0 LOW findings against 300 lines. Fixes
bound executable resolution with the probe deadline and cancellation token,
and define public failure reasons for exact overrides and exhaustion. No
findings are rejected. Pass 3 checks the revised proposal and shared contracts.

Pass 3 reports 0 HIGH, 0 MEDIUM, and 0 LOW findings against 323 lines. The
loop ends after three passes. No findings remain in the proposal. Status stays
DRAFT because the concept clarification under Open decisions requires its
owner's approval outside this child's review scope. NT-REGISTRY-1 is blocked;
implementation and all three runtime criteria remain unverified.

Document evidence: Linux checkout, branch `dev`, base revision
`1cce9692c0dc38d9083635d513f2b9d12c64359b`, with only this child and the index
changed by this review. `git diff --check` passes for both edited files. A
`python3` document check resolves every local Markdown link, checks anchors
between edited files, retains both DRAFT headers, matches the three unique
criterion IDs to unverified evidence rows, and counts ten proposed tests.
The earlier draft check remains historical evidence; these checks renew the
edited links and IDs but do not certify other children or runtime behavior.

Baseline, focused tests, and the full suite are skipped because this review
changes no production code or tests. Skill and memory updates are skipped:
all review decisions and reusable contract details are tracked here. The
spec-only scope excludes unrelated skill, memory, and concept edits.

On 2026-10-18, the user approves the NT-I2 clarification. Concept v0.5 records
that approval without approving the rest of the concept. This resolves the
wording blocker above; the child transitions to APPROVED and NT-REGISTRY-1 to
complete. Implementation stays not started; acceptance stays unverified.
Environment adapter acceptance remains a migration prerequisite.

Clarification checks use base `e53e999cce4` on Linux, branch `dev`, plus the
concept, this child, the index, and the catalog edits. `git diff --check` and a
Python document check pass: NT-I2 names process, plane, session, and explicit
bench refresh; the lifecycle cites NT-I2; child/catalog status is APPROVED;
NT-REGISTRY-1 is complete; local link targets exist; all three runtime criteria
remain unverified. Runtime tests are skipped for this documentation-only change.
Skill and memory updates are skipped because the approved decision is tracked.

## Implementation record

The user authorizes registry implementation first on 2026-10-18. The shared API,
POSIX host executor, descriptor registration, settings validation, and real
`native status` dispatch are implemented. Ten named tests produce 24 passing
cases. [Implementation evidence](native-tools-verification/registry/report.md)
records all three criteria, baseline/final comparison, and scope limits.
The broad suite retains existing failures and skips; no new failure identity
appears. Consumer routing remains disabled by default. Real environment
adapters, consumer payloads, installation, and bench support remain with their
separate owners. Earlier review-only evidence above remains historical.

On 2026-10-19, NTR-T4 of the
[registry repair spec](2026-10-18-native-tools-registry-repair-spec.md)
clarifies the counter and probe-cache wording above under NTR-4. The user
approved invocation-only counters on 2026-10-18. The repair spec owns the
runtime change and its NTR-4-AC1 evidence, which remains unverified.
The change-control return to DRAFT does not apply: the user approved this
behavior through NTR-4 and kept this spec IMPLEMENTED on 2026-10-19.
