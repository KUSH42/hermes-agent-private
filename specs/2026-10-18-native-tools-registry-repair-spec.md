# Native tools — Registry lifecycle and executor repairs

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `f85f557acbeddcd7eeff5ac3883a4c3093159c19`
**Concept owners:** `docs/native-tools-concept.md` NT-I2, NT-I6, NT-I7,
NT-F1, NT-F3; model responsibilities and lifecycle
**Addresses:** NTR-1 through NTR-5
**Test file:** `tests/native_tools/test_registry.py`
**Estimated tests:** 17 cases

## Summary and scope

Bound managed resolution, preserve PATH fallback, and make session state agree
with actual work. Correct the executor's cleanup claim before consumers rely on
it. The [review index](2026-10-18-native-tools-review.md) owns observations and
cross-child order. The [registry spec](2026-10-18-native-tools-registry-spec.md)
remains the API owner. This draft proposes bounded changes to that API's
enforcement; it does not enable consumer migration, bench support, or real
environment adapters. No concept change is required.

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
Cover manifest reads, validation, home resolution, and platform resolution.
The manifest and `get_hermes_home` remain their current owners; do not copy pin
or profile rules into the registry. A bounded result carries only a managed
path/version pair or a stable failure code. Release the last waiter only after
the lookup work has stopped. Use the executor guarantee resolved under NTR-2.

### Acceptance criteria and tests

**NTR-1-AC1:** In a Linux synthetic executor fixture, stall managed lookup for
at least one second beyond the probe budget unless cancellation stops it,
then call `Registry.call`. Return timeout/fallback diagnostics within the outer
probe budget plus a 0.2-second test scheduling allowance. Start no late probe
or capability work after timeout. A helper remaining live fails acceptance.
Repeat with last-waiter cancellation and two waiters, only one cancelled.
Verify through the canonical runner and record elapsed time and helper liveness.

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
Before spawn, establish a containment mechanism that owns descendants across
session changes and parent exit. If the host cannot establish that guarantee,
return `unsupported_executor` before any child starts. On every completion
path, stop contained work, reap the direct child, and verify no runnable owned
descendant remains before reporting cleanup success. Include setup and cleanup
in the original deadline. Process-group signaling or a sampled process-tree
walk alone does not prove containment across reparenting races.

The user approves the full cleanup guarantee in the
[decision record](2026-10-18-native-tools-review.md#decision-approval). Selecting
and proving the concrete mechanism remains engineering work. Linux cgroup v2
is a candidate; delegated access and bounded cleanup remain unverified. This
draft does not authorize system configuration, privileges, a new dependency,
or weaker cleanup wording. Existing process-tree helpers in
`tools/process_registry.py` and process-group helpers in
`tools/environments/local.py` are candidates for reuse, not accepted proof.

### Behavior table

These outcomes apply to resolution, version probes, and capability subprocesses.

| Condition | Required outcome |
| --- | --- |
| Containment unavailable before launch | `unsupported_executor`; zero child launches |
| Parent exits; descendant changes session | Stop descendant before return; never report false cleanup success |
| Cancellation, timeout, overflow, or parse failure | Preserve failure identity; stop all owned work within the deadline |

### Acceptance criteria and tests

**NTR-2-AC1:** Through `HostExecutor.run` and `Registry.call` on each claimed
host platform, launch synthetic children that detach their session or outlive
their parent. Exercise success, timeout, cancellation, and output overflow.
Every returned cleanup success must leave no runnable fixture descendant;
assert direct-child reaping separately. If containment is unavailable, a spawn
sentinel must remain unused. Record process identities, elapsed times, and the
platform mechanism; mocks alone cannot pass this criterion.

Proposed cases cover the missing lifecycle:

- `test_detached_descendant_cannot_survive_successful_cleanup`.
- `test_detached_descendant_cannot_survive_failed_job`, parameterized over
  timeout, cancellation, and overflow.
- `test_unsupported_containment_rejects_before_spawn`.

## NTR-3 — Preserve PATH fallback

### Problem

`registry.py:178-218` resolves managed metadata outside candidate-local failure
handling. A lookup exception exits the probe, and any managed timeout breaks
the candidate loop. Neither case tries PATH, even when time remains. This
conflicts with the installation spec's managed-then-PATH resolution clause.

### Fix

Handle managed lookup and managed execution failures at their source boundary.
Reserve half the usable outer probe interval for PATH when a managed source
exists. Derive that interval from the execution owner's probe and cleanup
constants; do not add another copied default. Bound managed lookup and version
execution together by the managed subdeadline. After a managed failure, try
PATH within the original outer deadline. Preserve terminal cancellation and
unsupported-executor results; they do not trigger fallback. Log a sanitized
failure with traceback, without manifest contents or request data.

### Behavior table

The stage deadline preserves fallback without extending the total probe budget.

| Managed source result | Required next action |
| --- | --- |
| Valid matching or differing version | Use managed binary; preserve existing pin-status rules |
| Missing, invalid manifest, launch failure, bad version, nonzero exit, or managed subdeadline | Try PATH with remaining outer budget |
| Cancellation or unsupported containment | Return the terminal failure; start no PATH work |
| Outer deadline exhausted | Return timeout; start no late PATH work |

### Acceptance criteria and tests

**NTR-3-AC1:** Through `Registry.call` and fresh status, provide a valid PATH
binary and a managed lookup exception, missing path, failed parser, or hanging
probe. Select PATH as unpinned within the NTR-1 timing threshold. Preserve
configured selection and run one capability job only after a successful probe.
Cancellation and unsupported containment must leave the PATH resolver unused.
Verify on Linux through the canonical runner with executable fixtures.

Proposed cases protect the fallback contract:

- `test_invalid_managed_metadata_preserves_path_backend`.
- `test_managed_probe_timeout_leaves_budget_for_path_backend`.
- `test_cancelled_managed_probe_never_starts_path_fallback`.

## NTR-4 — Separate probe and invocation failures

### Problem

`registry.py:305-314` increments failure counters when callers consume a cached
probe error. Three calls therefore demote a descriptor without any capability
invocation. The registry spec mixes "invocation failures" and "per attempt";
the current tests cover invocation failures only. This is a contract ambiguity
with observable behavior. The user-approved interpretation below resolves
the wording; the runtime repair remains pending.

### Fix

The user approves capability-invocation-only counters in the
[decision record](2026-10-18-native-tools-review.md#decision-approval). Cached probe
failures remain visible diagnostics and do not increment demotion counters.
A later successful probe still obeys the once-per-session cache contract until
explicit refresh. Keep existing per-capability descriptor keys, session scope,
threshold, and non-resetting success behavior. Clarify the owning registry
spec after approval; do not redefine the counter in two documents.

### Acceptance criteria and tests

**NTR-4-AC1:** Given a cached timeout or parse failure, call `Registry.call`
three times and inspect status. Expect zero jobs, zero invocation failures,
and no demotion. Then refresh and fail three real capability invocations;
expect existing demotion behavior. Verify both paths through the canonical
runner, including the existing success-does-not-reset case.

Proposed cases make the counter's meaning explicit:

- `test_cached_probe_failure_cannot_count_as_failed_invocation`, parameterized
  over timeout and parse failure.
- `test_three_real_invocation_failures_still_demote_after_probe_refresh`.

## NTR-5 — Prevent state after session release

### Problem

`registry.py:237-244` removes session stores, but in-flight calls retain their
context. Lines 343-357 later write counters or last selection into those stores.
The review releases a session during a blocked adapter and observes `_last`
recreated. The existing release test has no in-flight work.

### Fix

Mark the released session closed under the registry lock before clearing its
stores. Cancel its active shared probes and calls through registry-owned
cancellation state; do not mutate another request's cancellation token.
Guard every late state write with that closed-session state. Return
`cancelled` for an in-flight call after release and for a later call using the
closed identity; status must not reprobe it. A new session requires a new opaque
identity. Preserve normal independent waiter cancellation within a live session.
The registry owns closure; consumers still own UI publication checks.

### Acceptance criteria and tests

**NTR-5-AC1:** With event-controlled probe, native-job, and Python-adapter
fixtures, release the session before each operation completes. Calls return
`cancelled`; status and late calls start no work; stores stay empty after
completion. A different session remains usable. Verify all three controlled
races through public calls and status; inspect stores only to assert no leak.

Proposed cases prevent late state publication:

- `test_session_release_cannot_recreate_state_after_probe`.
- `test_session_release_cannot_recreate_state_after_native_job`.
- `test_session_release_cannot_recreate_state_after_python_adapter`.

## Implementation order

The following tasks are this child's only execution list. Approval and explicit
implementation authorization remain prerequisites for every pending task.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NTR-T1 | NTR-2-AC1 | None | Correct containment and support reporting. | blocked | Canonical runner, proposed NTR-2 identities; no surviving owned work. | Full guarantee approved; select and prove a conforming mechanism. |
| NTR-T2 | NTR-1-AC1 | NTR-T1 | Bound managed lookup and shared wait completion. | pending | Canonical runner, proposed NTR-1 identities; budget and cancellation hold. | Review draft, then authorize implementation. |
| NTR-T3 | NTR-3-AC1 | NTR-T2 | Reserve PATH budget and isolate source failures. | pending | Canonical runner, proposed NTR-3 identities; PATH works after managed failure. | Review managed subdeadline proposal. |
| NTR-T4 | NTR-4-AC1 | None | Clarify and enforce invocation-only counters. | pending | Canonical runner, proposed NTR-4 identities; cached errors do not demote. | Interpretation approved; review the draft, then authorize implementation. |
| NTR-T5 | NTR-5-AC1 | None | Close session lifecycle against in-flight state writes. | pending | Canonical runner, proposed NTR-5 identities; released stores stay empty. | Review draft, then authorize implementation. |

## Verification evidence

Every repair criterion remains unverified. The review index records current
failures and the 105 passing existing cases, which do not prove these repairs.
Save future per-criterion logs, timing, and liveness evidence under
`specs/native-tools-verification/repairs/registry/`, with the tested revision,
source hashes, environment, exact command, and skipped checks.

| Criterion | Result | Revision/environment | Procedure | Evidence and next action |
| --- | --- | --- | --- | --- |
| NTR-1-AC1 | unverified | No repaired revision | Proposed NTR-1 tests, Linux | Implement after approval; record timing and helper liveness. |
| NTR-2-AC1 | unverified | No repaired revision | Proposed NTR-2 tests, each claimed platform | Resolve containment; record real descendant cleanup. |
| NTR-3-AC1 | unverified | No repaired revision | Proposed NTR-3 tests and fresh status, Linux | Record PATH selection and outer deadline. |
| NTR-4-AC1 | unverified | No repaired revision | Proposed NTR-4 tests, Linux | Counter interpretation approved; implement and record jobs and counters. |
| NTR-5-AC1 | unverified | No repaired revision | Proposed NTR-5 tests, Linux | Record controlled races and empty stores. |

After implementation, run changed tests individually between required baseline
and final checks. Renew NT-R-AC1 through NT-R-AC3 and installer probe acceptance
with `scripts/run_tests.sh tests/native_tools/test_registry.py tests/native_tools/test_install.py`.
Follow project rules for the broader regression gate; never run the complete
TUI directory. No default-suite run occurs for this specification-only change.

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
before claiming executor support. Concrete design and host evidence remain
incomplete; the draft still needs review. No concept edit is requested.
This review is one implementation pass, not a spec review loop. Required behavior
changes after approval return this child to DRAFT and invalidate affected
criterion evidence. Implementation requires a separate instruction.
