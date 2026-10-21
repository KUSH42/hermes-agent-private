# Startup readiness review index

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `b1c9d77fd76`
**Concept owners:** Listed in each child.
**Addresses:** SU-1 through SU-4; shared startup review and integration.

## Scope and children

This index owns links, review history, unresolved findings, and implementation
order. The children own requirements and acceptance. The split responds to
repeated SU-3 exit-cleanup findings in passes 11–15. It preserves the existing
review count. The user authorizes both implementations on 2026-10-21;
synthetic acceptance passes on 2026-10-22.

| Child | Scope and criteria | Dependencies |
| --- | --- | --- |
| [Local startup readiness](2026-10-21-startup-local-readiness-spec.md) | SU-1 / SU-AC1 local presentation; SU-2 / SU-AC2 turn gating; SU-4 / SU-AC4 reload, retirement, and entry points | Exit cleanup before deferred discovery is enabled |
| [MCP exit cleanup](2026-10-21-mcp-exit-cleanup-spec.md) | SU-3 / SU-AC3 pending-connection teardown at exit | SU-2 retirement and SU-4 callback and worker checks for integrated acceptance |

SU-4 / SU-AC4 retain the reload, app-retirement, and dispatch requirements
previously grouped with SU-3 / SU-AC3. SU-3 / SU-AC3 retain the exit-cleanup
requirements. No requirement has two owners. The proposed named cases total
23: 22 local-readiness cases and one exit integration case.

## Shared contracts and integration

The local-readiness child's SU-2 owns gate states, the discovery-result
function, job threads, cancellation, and app retirement. Its SU-4 owns reload
serialization and callback refusal. The exit child's SU-3 owns the terminal
exit flag, admission ordering, tracked tasks, and teardown deadline.

Review both sides of retirement-to-cleanup ordering and the unchanged
`final=False` reload path before approval. SPR-T6 supplies integrated runtime
acceptance; spec approval supplies no runtime evidence. The existing concept
recommendation remains with the local-readiness child.

## Implementation order

The [series index](2026-10-20-session-presentation-index.md#implementation-order)
owns the only execution list. Review both children under SPR-T1, implement
exit cleanup under SPR-T5-EXIT, then enable deferred startup under SPR-T5.
SPR-T6 verifies the complete series. Each implementation task requires explicit
implementation authorization and approval of its owning child.

## Verification evidence

Both children are implemented and pass synthetic acceptance. Their evidence
tables own each criterion's result. The
[startup report](session-presentation-verification/startup/SUMMARY.md)
records before/after connection teardown, original-dispatch baselines,
four candidate native cases, and the approved final owner renewal.
The broader series remains partial under SPR-T6. Real providers, clean
checkout, recovery, and the post-turn `/quit` diagnostic remain unverified.

## Review result and allowance

Pass 16 finds zero HIGH, MEDIUM, and LOW issues in the split, pass-15 fixes,
and shared contracts. No unresolved findings remain. The startup index and
both children become APPROVED at that pass. Pass 16 supplies no runtime
evidence; the later implementation evidence appears above. The review loop
stops after one pass of the user's continuation.

The user requests the split and continued review on 2026-10-21. Passes 16–20
share one five-pass allowance; the split resets no counter. The scoped
zero-issue result ends that continuation without using passes 17–20.
Implementation requires a separate instruction.

## Review record

| Pass | Date | Reviewer | HIGH / MEDIUM / LOW | Result |
| --- | --- | --- | --- | --- |
| 1 | 2026-10-21 | Single review, current session | 4 / 3 / 1 | All fixed: `/background` gate, state table, three reload entries, pending discovery at exit, named deadlines and turn thread, `/reload-mcp` retry, line-reference revision. Status stays DRAFT; approval needs a pass with zero issues. |
| 2 | 2026-10-21 | Fresh reviewer, loop | 6 / 5 / 2 | All fixed: dispatch skip predicate and job start site, gate settled on eager launches, failed-state wait and `/reload-mcp` job, cancellation via composer agent-running keys, `mcp_tool.py` shutdown owner, banner pending state, failure-name source, watcher deferral, dispatch counts, cleanup log, IDs on links. |
| 3 | 2026-10-21 | Fresh reviewer, loop | 3 / 9 / 2 | All fixed: image and Ink launches stay eager, `defer_mcp_discovery` signal, gate state and status tables, one reload action table, tool-wait cancel event, wait before credential refresh, `mcp_tool.py` readiness function and cleanup log, cached banner skip, watcher timing, new tests for uncovered rules, explicit case counts. Count rose from pass 1 (8), so later passes cover the last fix diff and shared contracts. |
| 4 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 4 / 5 / 1 | All fixed: gate `pending` at construction and job start before banner threads, `/background` refuses before credentials instead of waiting, directly handled session and history commands cancel the wait, one shutdown rule, cache keeps non-MCP fields, `tool_readiness` reactive and guarded `status_error` clear, `ready` gate without dispatch discovery, incomplete-cleanup definition, line reference. Loop stopped by the user after this pass; no zero-issue pass, so status stays DRAFT. |
| 5 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 2 / 4 / 1 | All fixed: job starts before the `HermesApp` branch so a failed import cannot leave the gate pending without a job, `/undo` and `/retry` keep their refusal and do not cancel, named cancel points replace the command list, send-now and `/steer` queue without cancelling, Ctrl+Shift+C cancellation case, close rule for unregistered connections, no-server construction state moved out of the job table. User-requested continuation; status stays DRAFT. |
| 6 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 1 / 5 / 1 | All fixed: `HermesApp` import-failure fallback waits for the gate before prompt_toolkit, cancel points drop the prompt even when the action fails (prompt stays in history), `/new` queues without cancelling, send-now and `/steer` concept difference recorded as a recommendation, SU-AC2 and tests cover resume cancel and non-cancelling actions, no surviving stdio child at exit, fallback naming. Status stays DRAFT. |
| 7 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 1 / 1 / 1 | All fixed: import-failure fallback continues after a `failed` gate as eager discovery does, and the `failed` chat wait applies only under `HermesApp`; cancel test covers `switch_to_session` and a no-op resume; unrecorded stdio child identified by its connection, with a new SU-3 case; attachments and cancel-term wording. Status stays DRAFT. |
| 8 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 1 / 2 / 1 | All fixed: import-failure fallback applies no SU-2 rule after its settle wait, early guards keep the wait and the no-op resume test is a direct call, pending connection tasks are cancelled so `stdio_client` exit ends the child, SU-AC2 names all cancel keys and actions. Status stays DRAFT. |
| 9 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 2 / 3 / 1 | All fixed by restructuring the SU-3 shutdown rule: `tools/mcp_tool.py` tracks started but unregistered `MCPServerTask` objects and closes them through the existing `shutdown()` for every transport inside the existing 15 s wait; the unrecorded-child claim is removed; the test uses the real `stdio_client` with a synthetic child; SU-AC2 lists the active-session switch. Count rose from pass 7 (3); later passes stay scoped. Status stays DRAFT. |
| 10 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts | 1 / 2 / 1 | All fixed, not re-reviewed: exit cleanup is defined by the exit call only and blocks new connections and later discovery, task tracking has start and end points, pending run tasks are cancelled directly inside the 15 s wait, SDK teardown is stated as unchanged, test deadline starts at the exit call. Initial 10-pass allowance reached without a zero-issue pass; status stays DRAFT. |
| 11 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts; pass 1 of the user's 5-pass continuation | 1 / 6 / 1 | All fixed: `final` exit flag passed only by `_run_cleanup`, function-level refusal in `register_mcp_servers`, `start` ends with its run task, SU-AC3 uses the defined exit-cleanup term, one 22 s child bound from the existing 15 s, 5 s, and 2 s waits, tracked-task error classification, control process in the stdio test, actor wording. Count rose from pass 9 (6); later passes stay scoped. Status stays DRAFT. |
| 12 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts; pass 2 of the continuation | 2 / 4 / 1 | All fixed by restructuring the exit rule: every new step applies only to `final=True`, one `_lock` orders the exit flag, snapshot, `start`, and `_ensure_mcp_loop`, the unprovable job-settle claim is replaced by no publication and no wait for the daemon job thread, signal exits keep their existing limits, SU-AC3 checks at the call's return with a stated tolerance, and the stdio test needs a grandchild so it fails before the change. Count rose from pass 10 (4); later passes stay scoped. Status stays DRAFT. |
| 13 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts; pass 3 of the continuation | 1 / 3 / 1 | All fixed: the stdio test child ignores stdin close so the SDK group kill applies, and SU-AC3 limits its process claim to that case; the before-change proof runs today's call; tracking and `_servers` transfer share the flag's `_lock` section; SU-AC3 applies only when `_shutdown` finishes inside 15 s, with the OSV check named as a known timeout cause; the duplicate no-publication bullet is removed. Count fell from pass 11 (8). Status stays DRAFT. |
| 14 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts; pass 4 of the continuation | 1 / 2 / 4 | All fixed: retirement ends every gate wait, including the Textual `/reload-mcp` worker, which then takes no action; SU-AC3 names its two conditional claims and keeps the 23 s bound unconditional; tracked tasks are cancelled first and awaited with registered shutdowns in one gather; line reference; one term for tracked tasks; non-zombie check and pre-change evidence run. Count equals pass 12 (7); later passes stay scoped. Status stays DRAFT. |
| 15 | 2026-10-21 | Fresh reviewer, scoped to last diff and shared contracts; pass 5 of the continuation | 1 / 3 / 1 | All fixed, not re-reviewed: app retirement is defined as the start of `HermesApp.on_unmount`, before Textual joins thread workers; the waiting-path sentence names `/reload-mcp`; every job runs on its own daemon thread; a reload ended by retirement publishes no status; SU-AC3 joins both claims under one condition and every tracked-set change holds `_lock`. The 5-pass continuation ends without a zero-issue pass; status stays DRAFT. |
| 16 | 2026-10-21 | Fresh reviewer without prior conversation; split, pass-15 fixes, and shared contracts only | 0 / 0 / 0 | No findings or rejected findings. The reviewer checks both children, the index, the series dependency boundary, cited concepts, and runtime owners against the working split at base `b1c9d77fd76`. The startup index and both children become APPROVED. Implementation and acceptance remain unverified; the loop stops. |

Pass-16 final sizes: index 88 lines; local readiness 407 lines; exit cleanup 172 lines.
