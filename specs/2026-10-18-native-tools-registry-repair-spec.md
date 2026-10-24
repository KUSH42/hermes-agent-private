# Native tools — Registry lifecycle and executor repairs

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `f85f557acbeddcd7eeff5ac3883a4c3093159c19`
**Concept owners:** `docs/native-tools-concept.md` NT-I2, NT-I6, NT-I7,
NT-F1, NT-F3; model responsibilities and lifecycle
**Addresses:** NTR-1 through NTR-5
**Test file:** `tests/native_tools/test_registry.py`
**Estimated tests:** 22 test functions

## Summary and scope

Bound managed resolution, preserve PATH fallback, and make session state agree
with actual work. Correct the executor's cleanup claim before consumers rely on
it. The [review index](2026-10-18-native-tools-review.md) owns observations and
cross-child order. The [registry spec](2026-10-18-native-tools-registry-spec.md)
remains the API owner. This repair changes that API's enforcement. Consumer
migration, bench support, and real environment adapters remain outside scope.
NT-F7 and the install matrix now record the approved unclaimed-host behavior.

## NTR-1 — Bound managed lookup

### Problem

`registry.py:175-186` calls `managed_lookup` directly in its probe thread.
`pins.py:91-100` reads and validates the manifest synchronously. `_probe` waits
on the slot without a deadline. A stalled lookup exceeds NT-I6 and NT-R-AC2;
the review observes 0.25 seconds with a 0.1-second probe budget.

### Fix

Keep one outer monotonic deadline from probe start through cleanup. Execute
managed metadata lookup through a cancellable, bounded isolation boundary;
returning from a timed thread join while its thread keeps running is not a fix.
Cover manifest reads, validation, home resolution, and platform resolution. The
manifest and `get_hermes_home` remain their current owners; do not copy pin or
profile rules into the registry. Run `pins.managed_lookup` in a helper process
that the NTR-2 executor launches, contains, and stops. The `managed_lookup`
constructor seam becomes a callable that returns the helper argv for one
executable; tests inject fixture-script argv in place of lambdas. The registry
spec defines that seam in the NTR-T2 change, including the helper's output
encoding and exit codes for a pair, no record, and failure; the install spec's
`host_platform` import note moves with it. A bounded result carries only a
managed path/version pair or a stable failure code. No record means no managed
candidate. A lookup exception, invalid manifest, or helper failure records
`launch_error`; a helper deadline records `timeout`. Cancellation and
`unsupported_executor` stay terminal. Release the last waiter only after the
lookup work has stopped. Use the executor guarantee resolved under NTR-2.

### Acceptance criteria and tests

**NTR-1-AC1:** On Linux, inject a helper fixture that stalls managed lookup for
at least one second beyond the probe budget unless cancellation stops it. Then
call `Registry.call` with an exact native override and unavailable PATH. Expect
`unavailable` with a timeout diagnostic. NTR-3-AC1 owns PATH success after a
managed stall. Each probe completes within the outer probe budget plus a
0.2-second test scheduling allowance, measured from probe start. Start no probe
work after the outer deadline. Assert helper liveness through the containment
membership that NTR-2 records; a helper remaining live fails acceptance. Repeat
with last-waiter cancellation and two waiters, only one cancelled. Verify
through the canonical runner and record elapsed time and helper liveness.

Proposed cases explain the resource guarantee:

- `test_stalled_managed_lookup_cannot_outlive_probe_budget`.
- `test_last_waiter_cancellation_stops_managed_lookup`.
- `test_cancelled_waiter_preserves_other_waiters_managed_lookup`.

## NTR-2 — Prove descendant cleanup

### Problem

`execution.py:48-50` advertises bounded cleanup for every POSIX host.
Lines 111-127 return success and kill only the original process group.
A descendant can call `setsid`, close inherited pipes, and survive. The review
observes a live escaped child while `cleaned_up` is true. This violates the
registry executor contract and NT-I6, including staged installer probes.

### Fix

Treat cleanup support as a proved execution capability, not an OS-name check.
`HostExecutor.bounded_cleanup` is true only on a claimed platform. When it is
false, the registry admits the context but skips every native descriptor without
probing; Python reference adapters still run under NT-I1. Calls record attempt
outcome `unsupported_executor` for each skipped native descriptor and fall
through under configured selection. An exact native override returns
`unsupported_executor`. Status rows for native descriptors report
`degraded_reason` `unsupported_executor`. The registry spec adds that attempt
outcome in the NTR-T1 change. Before spawn, establish a containment mechanism
that owns descendants across session changes and parent exit. If the host cannot
establish that guarantee, return `unsupported_executor` before any child starts.
On every completion path, stop contained work, reap the direct child, and verify
no live owned descendant remains before reporting cleanup success. Include setup
and cleanup in the original deadline. Process-group signaling or a sampled
process-tree walk alone does not prove containment across reparenting races.

The user approves the full cleanup guarantee in the
[decision record](2026-10-18-native-tools-review.md#decision-approval).
The implementation uses Linux cgroup v2 with writable delegation and an
isolated launcher. The linked verification report proves the tested host. This
repair authorizes no system configuration, privileges, new dependency, or
weaker cleanup wording. Existing process-tree helpers in
`tools/process_registry.py` and process-group helpers in
`tools/environments/local.py` are candidates for reuse, not accepted proof.

### Behavior table

These outcomes apply to resolution, version probes, and capability subprocesses.

| Condition | Required outcome |
| --- | --- |
| Containment unavailable before launch | `unsupported_executor`; zero child launches |
| Parent exits; descendant changes session | Stop descendant before return; never report false cleanup success |
| Cancellation, timeout, overflow, or parse failure; cleanup verified | Preserve failure identity; stop all owned work within the deadline |
| Cleanup cannot be verified, including cleanup deadline exhaustion | Return `unsupported_executor`, overriding any execution outcome; start no further native work for this call |

If cleanup verification fails, return no `ExecutionResult` and raise
`ExecutionError("unsupported_executor")`. The registry returns that terminal
reason without fallback, including during cancellation or session release.
Log a sanitized traceback naming the descriptor and the original stable outcome;
exclude input, captured output, and process command lines. Never mark uncertain
cleanup successful. Each spawn repeats the containment check; keep no cached
support mark, and never infer support from an earlier successful setup. A probe
that ends in `unsupported_executor` stays cached for the session under NT-I2;
explicit refresh or a new session probes again.

### Acceptance criteria and tests

A claimed platform is one whose containment mechanism this child proves. On
every other platform, `HostExecutor` returns `unsupported_executor` before
launch. The concept owns the NT-F7 edit and the install spec owns the
platform-matrix edit; both land in the NTR-T1 change.

**NTR-2-AC1:** Through `HostExecutor.run` and `Registry.call` on each claimed
platform, launch synthetic children that detach their session or outlive their
parent. Exercise success, timeout, cancellation, and output overflow. Every
returned cleanup success must leave no live fixture descendant; assert
direct-child reaping separately. On an unclaimed host with
`bounded_cleanup=False`, a spawn sentinel remains unused, and a configured call
returns the Python reference result. On a claimed host, inject per-spawn
containment setup failure; expect terminal `unsupported_executor`, zero child
launches, and no fallback. Record process identities, elapsed times, and the
platform mechanism; mocks alone cannot pass this criterion. Separately inject cleanup-verification
failure and cleanup deadline exhaustion after success, timeout, and
cancellation. Expect terminal `unsupported_executor`, no cleanup success, and no
subsequent fallback launch. Injection verifies precedence only; it does not
replace real descendant-cleanup evidence.

Proposed cases cover the missing lifecycle:

- `test_detached_descendant_cannot_survive_successful_cleanup`.
- `test_detached_descendant_cannot_survive_failed_job`, parameterized over
  timeout, cancellation, and overflow.
- `test_unsupported_containment_rejects_before_spawn`.
- `test_unclaimed_host_skips_native_and_keeps_python_reference`.
- `test_unverified_cleanup_prevents_fallback_and_overrides_job_outcome`.

## NTR-3 — Preserve PATH fallback

### Problem

`registry.py:178-218` resolves managed metadata outside candidate-local failure
handling. A lookup exception exits the probe, and any managed timeout breaks
the candidate loop. Neither case tries PATH, even when time remains. This
conflicts with the installation spec's managed-then-PATH resolution clause.

### Fix

Handle managed lookup and managed execution failures at their source boundary.
When managed lookup is configured on the host plane, split the outer probe
budget into two equal stages before lookup, even if lookup finds no candidate.
Let `P` be probe start, `B = PROBE_SECONDS`, `C = CLEANUP_SECONDS`,
`D = P + B`, and `M = P + B / 2`. Read both constants from the `execution`
module at probe start, the same values `check_deadline` reads; tests patch only
`execution.PROBE_SECONDS` and `execution.CLEANUP_SECONDS`. When managed lookup
is configured and `B <= 2 * C`, return a cached timeout diagnostic before
starting work.
Managed lookup, managed version execution, and their helper cleanup share
absolute deadline `M`; PATH resolution, PATH version execution, and their
cleanup share absolute deadline `D`. Each stage stops ordinary work at its
deadline minus `C` and uses the remaining `C` for cleanup. Sequential operations
within a stage use its unchanged deadline; they never receive another budget.
PATH starts only after managed helpers stop. Without managed lookup, PATH uses
`D` directly. After a managed failure, try PATH within the original outer
deadline. If PATH reports `missing`, the probe keeps the managed failure
outcome; otherwise the PATH outcome wins. Preserve terminal cancellation and
unsupported-executor results; they do not trigger fallback. Log a sanitized
failure with traceback, without manifest contents or request data.

### Behavior table

The stage deadline preserves fallback without extending the total probe budget.

| Managed source result | Required next action |
| --- | --- |
| Valid matching or differing version | Use managed binary; preserve existing pin-status rules |
| Missing, invalid manifest, launch failure, version parse failure, nonzero exit, or managed subdeadline | Try PATH with remaining outer budget |
| Cancellation or unsupported containment | Return the terminal failure; start no PATH work |
| Outer deadline exhausted | Return timeout; start no late PATH work |

### Acceptance criteria and tests

**NTR-3-AC1:** Through `Registry.call` and fresh status, provide a valid PATH
binary and a managed lookup exception, missing path, failed parser, or hanging
probe. Select PATH as unpinned within the NTR-1 timing threshold. Preserve
configured selection and run one capability job only after a successful probe.
Cancellation and unsupported containment must leave the PATH resolver unused.
Verify on Linux through the canonical runner with executable fixtures.
Force managed work to its stage cutoff; record `P`, `M`, `D`, operation start
and stop times, and helper liveness. Assert PATH resolution, version execution,
and cleanup finish by `D`. At `B <= 2 * C`, assert no helper or resolver starts.

Proposed cases protect the fallback contract:

- `test_invalid_managed_metadata_preserves_path_backend`.
- `test_managed_probe_timeout_leaves_budget_for_path_backend`.
- `test_cancelled_managed_probe_never_starts_path_fallback`.
- `test_managed_stage_reserves_path_resolution_version_and_cleanup`.
- `test_insufficient_probe_budget_starts_no_work`.

## NTR-4 — Separate probe and invocation failures

### Problem

`registry.py:305-314` increments failure counters when callers consume a cached
probe error. Three calls therefore demote a descriptor without any capability
invocation. The registry spec mixes "invocation failures" and "per attempt";
the current tests cover invocation failures only. This is a contract ambiguity
with observable behavior. The user-approved interpretation below resolves
the wording; the runtime repair remains pending.

### Fix

The [decision record](2026-10-18-native-tools-review.md#decision-approval)
states "Counters measure failed capability invocations". A probe is not a
capability invocation, so no probe failure, fresh or cached, increments demotion
counters; probe failures remain visible diagnostics. Every probe outcome except
`cancelled` stays cached under NT-I2 until explicit refresh. Keep existing
per-capability descriptor keys, session scope, threshold, and non-resetting
success behavior. Clarify the owning registry spec's counter and probe-cache
wording in the NTR-T4 change; do not redefine the counter in two documents.

### Acceptance criteria and tests

**NTR-4-AC1:** Given a probe that fails with timeout or parse failure, call
`Registry.call` three times with an exact native override and inspect status.
The first call runs the failing probe; later calls consume its cached failure.
Expect zero jobs, zero invocation failures, and no demotion. Then refresh and
fail three real capability invocations; expect existing demotion behavior.
Verify both paths through the canonical runner, including the existing
success-does-not-reset case.

Proposed cases make the counter's meaning explicit:

- `test_probe_failure_cannot_count_as_failed_invocation`, parameterized
  over timeout and parse failure.
- `test_three_real_invocation_failures_still_demote_after_probe_refresh`.

## NTR-5 — Prevent state after session release

### Problem

`registry.py:237-244` removes session stores, but in-flight calls retain their
context. Lines 343-349 later write counters or last selection into those stores.
The review releases a session during a blocked adapter and observes `_last`
recreated. The existing release test has no in-flight work.

### Fix

Mark the released session closed under the registry lock before clearing its
stores. Admission, operation registration, and the final dispatch gate must
linearize against closure under that same lock. If closure wins, register and
launch no probe, native job, or Python adapter. If dispatch wins, register its
cancellation state before work starts so release cannot miss the operation.
Apply this rule to `call`, `status`, and `refresh`; refresh never reopens a
closed identity. Cancel the released session's active shared probes and calls
through registry-owned cancellation state; do not mutate another request's
cancellation token. Adapters and executors receive a registry-derived
cancellation event that either the caller's token or session closure sets. This
changes the registry spec's adapter contract; the registry spec owns that
wording. Guard every late state write with that closed-session state. A later
call using the closed identity returns `cancelled`. An in-flight call returns
`cancelled` when cleanup succeeds; NTR-2 owns cleanup-failure precedence.
Closed-session status probes nothing and reports each row unavailable with
`degraded_reason` `cancelled`. The registry keeps closed identities until
process restart, outside the per-session caches, counters, and last selection. A
new session requires a new opaque identity. Preserve normal independent waiter
cancellation within a live session. The registry owns closure; consumers still
own UI publication checks.

### Acceptance criteria and tests

**NTR-5-AC1:** With event-controlled probe, native-job, and Python-adapter
fixtures, release the session before each operation completes. Calls return
`cancelled`; status and late calls start no work; stores stay empty after
completion. Pause separately before probe registration, native-job dispatch, and
Python-adapter dispatch; let closure win, then resume. Expect zero new launches
and `cancelled` calls. When dispatch wins, prove release reaches the registered
cancellation state. Refresh after release reopens nothing and starts no work. A
different session remains usable. Verify each race above through public calls
and status; inspect stores only to assert no leak.

Proposed cases prevent late state publication:

- `test_session_release_cannot_recreate_state_after_probe`.
- `test_session_release_cannot_recreate_state_after_native_job`.
- `test_session_release_cannot_recreate_state_after_python_adapter`.
- `test_session_closure_before_probe_registration_starts_no_work`.
- `test_session_closure_before_native_dispatch_starts_no_work`.
- `test_session_closure_before_python_adapter_dispatch_starts_no_work`.
- `test_session_release_after_dispatch_cancels_registered_operation`.

## Implementation order

The following tasks are this child's only execution list. Approval and explicit
implementation authorization remain prerequisites for every pending task.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NTR-T1 | NTR-2-AC1 | None | Correct containment and support reporting; skip native descriptors on unclaimed hosts; edit NT-F7, the install matrix, and the registry attempt outcomes. | complete | Canonical runner, proposed NTR-2 identities; no surviving owned work. | [Final evidence](native-tools-verification/repairs/registry/report.md); scoped criteria pass. Broad acceptance remains partial. |
| NTR-T2 | NTR-1-AC1 | NTR-T1 | Bound managed lookup through a contained helper; define the helper seam in the registry spec. | complete | Canonical runner, proposed NTR-1 identities; budget and cancellation hold. | [Final evidence](native-tools-verification/repairs/registry/report.md); scoped criteria pass. Broad acceptance remains partial. |
| NTR-T3 | NTR-3-AC1 | NTR-T2 | Reserve PATH budget and isolate source failures. | complete | Canonical runner, proposed NTR-3 identities; PATH works after managed failure. | [Final evidence](native-tools-verification/repairs/registry/report.md); scoped criteria pass. Broad acceptance remains partial. |
| NTR-T4 | NTR-4-AC1 | None | Clarify and enforce invocation-only counters. | complete | Canonical runner, proposed NTR-4 identities; cached errors do not demote. | [Final evidence](native-tools-verification/repairs/registry/report.md); scoped criteria pass. Broad acceptance remains partial. |
| NTR-T5 | NTR-5-AC1 | None | Close session lifecycle against in-flight state writes; define derived adapter cancellation in the registry spec. | complete | Canonical runner, proposed NTR-5 identities; released stores stay empty. | [Final evidence](native-tools-verification/repairs/registry/report.md); scoped criteria pass. Broad acceptance remains partial. |

## Spec review loop

The user requests this loop on 2026-10-18. Review only this child and its
shared contracts; runtime implementation remains outside the request.
Fresh reviewers return findings; the current session fixes HIGH, MEDIUM,
then LOW findings. Stop at zero issues or the initial ten-pass limit.

| Task ID | Owner | Depends on | Bounded work | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| NTR-REVIEW-1 | NTR-1 through NTR-5 | None | Review requirements and shared contracts; fix findings within this child. | complete | Fresh pass 6 finds zero remaining issues within the last fix diff and shared contracts; local link targets and whitespace pass. | Resumed on 2026-10-19. Pass 5 fixed 1 MEDIUM issue; pass 6 reports zero findings. Runtime acceptance stays unverified. |

| Pass | Findings before fixes | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 1 | 2 HIGH, 2 MEDIUM, 0 LOW | Fixed stage deadlines, cleanup-failure precedence, admission races, and PATH assertions. No finding rejected. | 341 |
| 2 | 2 HIGH, 8 MEDIUM, 2 LOW | Fixed cleanup-mark scope, probe-only counter exclusion, probe timing, lookup injection, failure precedence, constant scope, live-descendant checks, claimed platforms, closed-session status and cancellation, and stale wording. No finding rejected. | 357 |
| 3 | 2 HIGH, 7 MEDIUM, 5 LOW | Fixed lookup helper seam, NTR-1 and NTR-3 split, admission check, unsupported-probe caching, lookup outcomes, constant patch point, exact override, race tests, installer renewal and matrix owner edit, and wording. No finding rejected. Pass 3 is not below pass 1, so later passes cover the fix diff and shared contracts. | 376 |
| 4 | 1 HIGH, 8 MEDIUM, 3 LOW (scoped) | Fixed helper protocol owner, terminal helper outcomes, liveness observation, counter citation, probe-cache owner edit, refresh race, NT-IN-AC2 procedure, test count, and wording. The user resolved the NT-F7 conflict on 2026-10-19 (native off, Python on). No finding rejected. | 394 |
| 5 | 0 HIGH, 1 MEDIUM, 0 LOW (scoped) | Resumed after the stop. Restricted Python-fallback acceptance to unclaimed hosts; claimed-host setup failure stays terminal. No finding rejected. | 397 |
| 6 | 0 HIGH, 0 MEDIUM, 0 LOW (scoped) | Fresh reviewer finds no issues in the pass 5 fix and shared contracts. Review ends under the convergence rule; set APPROVED. | 399 |

## Verification evidence

The five repair criteria pass on the tested Linux cgroup v2 host.
[Final evidence](native-tools-verification/repairs/registry/report.md) records
149 passing native cases, real core installs and calls, source hashes, timing,
and helper liveness. Overall acceptance stays partial: the broader run has
32 failures, 14 skips, and incomplete coverage. The stopped baseline confirms
11 failures; the other 21 baseline outcomes remain unverified.

| Criterion | Result | Environment and procedure | Evidence |
| --- | --- | --- | --- |
| NTR-1-AC1 | passed | Linux; contained helper budgets and independent waiters | [Results](native-tools-verification/repairs/registry/results.json) |
| NTR-2-AC1 | passed | Linux cgroup v2; detached descendants, reaping, uncertainty precedence | [Results](native-tools-verification/repairs/registry/results.json) |
| NTR-3-AC1 | passed | Linux; managed/PATH deadlines and fresh status | [Results](native-tools-verification/repairs/registry/results.json) |
| NTR-4-AC1 | passed | Canonical runner; probe and invocation counter cases | [Results](native-tools-verification/repairs/registry/results.json) |
| NTR-5-AC1 | passed | Canonical runner; controlled release and dispatch races | [Results](native-tools-verification/repairs/registry/results.json) |

After implementation, run changed tests individually between required baseline
and final checks. Renew NT-R-AC1 through NT-R-AC3 and NT-IN-AC1 probe acceptance
with `scripts/run_tests.sh tests/native_tools/test_registry.py
tests/native_tools/test_install.py`. Renew NT-IN-AC2 with its real-host
procedure, which the install spec owns. Follow project rules for the broader
regression gate; never run the complete TUI directory. The final native gate
renews these paths. The broader failure-limited run is incomplete; the report records its failures and stale coverage.

## Rollout and recovery

Keep consumer migration disabled. Test containment support before enabling a
host executor; unsupported hosts must report the failure without launching.
The installer must preserve current bytes when its probe cannot run. Stop on
leaked work, deadline overrun, or altered fallback. Roll back the repair commit
only with authorization; a rollback restores the known defects documented here.
No durable format or environment-adapter migration belongs to this child.

## Open decisions and change control

The user approves invocation-only counters and the full cleanup guarantee on
2026-10-18; the linked decision record preserves that approval. No user choice
remains on either behavior. Select and prove a conforming containment mechanism
before claiming executor support. The user authorizes implementation on
2026-10-19. The repair uses delegated Linux cgroup v2 containment and records scoped passing evidence. Broader
repository acceptance remains partial. The review ends on 2026-10-19 with zero
scoped findings in pass 6.

On 2026-10-19, the user chooses "Native off, Python on" for unclaimed hosts,
such as macOS: skip native descriptors as `unsupported_executor`, keep Python
reference adapters, and update NT-F7 and the install matrix to match. That
choice approves the NT-F7 concept edit, which NTR-T1 carries. The spec review
loop above authorizes no implementation. Required behavior changes after
approval return this child to DRAFT and invalidate affected criterion evidence.
The user gives that implementation instruction on 2026-10-19.
