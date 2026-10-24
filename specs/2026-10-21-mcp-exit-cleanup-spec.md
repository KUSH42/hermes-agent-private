# MCP exit cleanup for pending discovery

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-21
**Branch base:** `dev`
**Source revision:** `b1c9d77fd76`
**Concept owners:** No existing concept owns process-final MCP teardown.
SU-2 in the local-readiness child owns app retirement.
**Addresses:** SU-3 exit cleanup; extracted from startup review passes 1–15.
**Test file:** proposed `tests/hermes_cli/test_startup_readiness.py`
**Estimated tests:** 1 stdio integration case; additional transport and race
checks must prove SU-3's shared contract.

## Summary

Close pending MCP connections on process exit without extending existing waits.
Keep reload and gateway calls on their current shutdown behavior.

## Scope and owners

`tools/mcp_tool.py` owns connection admission, tracked tasks, and MCP teardown.
`cli.py::_run_cleanup` owns the only `final=True` call. This child depends on
the [local-readiness child](2026-10-21-startup-local-readiness-spec.md),
SU-2 and SU-4, for app retirement, gate-wait cancellation, and callback refusal.
The MCP teardown can be implemented first against controlled pending tasks;
the complete startup acceptance needs both children.

The [startup index](2026-10-20-startup-readiness-spec.md) owns review tracking.
The [series index](2026-10-20-session-presentation-index.md#implementation-order)
owns execution. No connection retry policy, gateway behavior, remote resource,
credential, persistent data, or process-wide PID snapshot changes belong here.
The runtime-readiness concept recommendation remains in the local-readiness
child; this split adds no shared vocabulary that needs another concept.

## SU-3 — Close pending connections at process exit

### Problem

`shutdown_mcp_servers` (`tools/mcp_tool.py:3458`) snapshots only `_servers`.
A task waiting in `MCPServerTask.start` (`:1662`) has not entered that mapping
(`:3171–3172`). Stopping the loop can leave its connection or stdio process
group open. `_run_cleanup` (`cli.py:1051`) currently uses the same shutdown
call as reload.

### Fix

Use `shutdown_mcp_servers` on exit. App retirement and stopping UI callbacks
belong to SU-2 and SU-4 in the
[local-readiness child](2026-10-21-startup-local-readiness-spec.md).
That child also owns ending gate waits without joining discovery threads.
`tools/mcp_tool.py` owns the shutdown change;
`_run_cleanup` in `cli.py` owns its one call change.

`shutdown_mcp_servers` gains `final: bool = False`. Only the `_run_cleanup`
call (`cli.py:1051`) passes `final=True`; exit cleanup starts at that call.
Calls with `final=False` keep today's behavior: `_reload_mcp`
(`cli.py:12416`), `gateway/run.py:12988` and `:18129`, and
`tui_gateway/server.py:4214`. These rules apply only to exit cleanup:

- `tools/mcp_tool.py` keeps a set of tracked `MCPServerTask` objects. A
  task joins it at `start` (`tools/mcp_tool.py:1662`) and leaves it when it
  enters `_servers` or its `_task` ends. Every change to the set holds
  `_lock`.
- Under `_lock`, the `final=True` call sets an exit flag and snapshots
  `_servers` and the tracked set. Under the same lock, `start` and
  `_ensure_mcp_loop` check the flag and raise `RuntimeError` instead of
  creating a `_task` or a loop. `start` adds its task to the tracked set in
  the same `_lock` section as that check. A task leaves the tracked set in
  the same `_lock` section that adds it to `_servers`
  (`tools/mcp_tool.py:3171–3172`).
- Inside the existing 15 s `future.result` wait, `_shutdown` cancels the
  `_task` of each tracked `MCPServerTask`, for every transport. It then
  awaits those tasks together with the registered-server shutdowns in one
  `asyncio.gather`. The fast path applies only when the snapshot has no
  server and no tracked task.
- The 5 s loop join in `_stop_mcp_loop`, the SDK `stdio_client` teardown,
  and `_kill_orphaned_mcp_children` with its 2 s wait stay unchanged.
  Shutdown takes no process-wide PID diff.

A signal exit keeps its existing grace and cleanup limits
(`cli.py:1028–1029`); SU-AC3's close case covers the non-signal exit. If
`_shutdown` does not finish inside the 15 s wait, SU-AC3's no-open-connection
and no-surviving-child claims do not apply. One known cause is the
synchronous Open Source Vulnerabilities (OSV) malware check on the MCP loop
thread (`tools/mcp_tool.py:1272`).

Incomplete cleanup is a per-server close exception or the existing 15 s
close timeout. A tracked task's expected `CancelledError` is not a close
exception; any other exception from it is one. Close exceptions keep their
`logger.error` record; the timeout's existing `logger.warning` record also
names each registered or tracked server that did not close. Do not
terminate unrelated processes or remote resources. Unexpected worker failures
log full tracebacks and publish the defined failure state while the UI is
active.

### Behavior table

| Call or state | Result owner |
| --- | --- |
| `final=False`, including reload and gateway | Existing `shutdown_mcp_servers` behavior |
| `final=True`, registered or tracked work | SU-3 locked snapshot and concurrent teardown above |
| `final=True`, empty snapshot | SU-3 fast path above |
| Admission after the exit flag | SU-3 refusal in `start` and `_ensure_mcp_loop` above |
| Close exception or 15 s timeout | SU-3 incomplete-cleanup logging above |
| Signal exit | Existing signal limits; excluded from SU-AC3's non-signal close check |

### Acceptance criteria

**SU-AC3:** Hold initial discovery and close while pending, without a signal,
through `_run_cleanup`. If `_shutdown` finishes inside
the 15 s wait, then when the `final=True` call returns, both claims hold:
no connection of the pending job is open (no-open-connection claim), and a
stdio child that keeps running after stdin closes is gone with its process
group, which the unchanged SDK teardown terminates (no-surviving-child
claim). In every
case the call takes at most 23 s: the existing 15 s, 5 s, and 2 s waits
plus 1 s tolerance. Any failed applicable claim, unreported cleanup failure,
or exceeded deadline fails. Verify on Linux with synthetic connections and the real SDK
stdio client; record command, revision, Python and SDK versions, timings,
and process states under `specs/session-presentation-verification/startup/`.
SU-AC4 in the local-readiness child supplies the retired-app and worker checks.

### Tests (1 named integration case)

- `test_exit_closes_pending_stdio_connection` — 1 case: a real
  `stdio_client` starts a synthetic child that never answers `initialize`,
  keeps running after stdin closes, and starts a grandchild in its process
  group. Neither remains as a non-zombie process when the `final=True` call
  returns, and a control process that the test starts before the
  connection is still alive. Evidence records one run of the same check
  at the pre-change revision, calling `shutdown_mcp_servers()` without the
  keyword; that run must find a surviving process.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T5-EXIT, SPR-T5, and SPR-T6. Complete exit cleanup before enabling deferred
discovery. Review approval does not authorize implementation.

## Verification evidence

Synthetic acceptance passes on 2026-10-22. The
[startup report](session-presentation-verification/startup/SUMMARY.md)
owns exact source hashes, commands, versions, limits, timings, and exclusions.
The pre-change real-SDK case leaves two synthetic processes alive. The final
case closes both, preserves the control process, and returns in 2.113 s.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| SU-AC3 | passed | Candidate based on `6485677acd1`; Linux and recorded Python/MCP versions | Real SDK stdio before/after; pending HTTP and stdio cancellation; final admission refusal; close-error and timeout logging; unchanged reload checks. [Evidence](session-presentation-verification/startup/verified.json). | Signal exits and over-deadline no-survivor claims retain the criterion's exclusions. Integrated recovery remains SPR-T6. |

## Rollout and recovery

No durable data or configuration migration applies. Verify pending-connection
cleanup and unchanged reload behavior before enabling deferred discovery.
Disable or revert deferred discovery first. Then revert this child's teardown
change and its `_run_cleanup` keyword together. Check eager launch, reload,
and non-signal exit. Preserve MCP configuration and credentials.

## Open decisions

None beyond findings in the shared startup review record. The known blocking
OSV check and signal-exit limits remain explicit acceptance exclusions in SU-3.

## Change control

A behavior change after approval returns this child to DRAFT and invalidates
affected cleanup evidence. Approval does not authorize implementation.

## Review tracking

The [startup index review record](2026-10-20-startup-readiness-spec.md#review-record)
owns the shared pass count and unresolved findings. This child has no
independent pass allowance.
