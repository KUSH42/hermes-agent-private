# Startup readiness — show the UI before network discovery

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`; line references rechecked at `56e56b4323c`
**Concept owners:** `docs/composer-concept.md`, MODE and Keys by state;
`docs/motion-concept.md`, BANNER, M-3, M-5, and D-10 (DRAFT);
`docs/output-history-c.md`, Contract owners.
**Addresses:** SU-1 blank launch; SU-2 first-turn readiness; SU-3 failure lifecycle.
**Test files:** proposed `tests/hermes_cli/test_startup_readiness.py`;
existing `tests/hermes_cli/test_startup_plugin_gating.py` and
`tests/tui/test_startup_prelaunch.py`.
**Estimated tests:** 23 functional cases; the SU-1 paint test is the controlled PTY launch check.

## Summary

Make local Textual startup and archive browsing independent of remote MCP
handshakes. Show connection progress after the UI appears. Keep the first
model turn behind one explicit tool-readiness gate, with safe failure,
cancellation, reload, and shutdown behavior.

## Scope and owners

The [series index](2026-10-20-session-presentation-index.md) owns execution
and the observed 60-second discovery interval. This child addresses network
discovery in interactive Textual startup. It does not declare all startup
delays explained or optimize banner effects.

| Owner | Responsibility |
| --- | --- |
| `hermes_cli/main.py` public dispatch | Skip eager discovery only for the SU-1 deferred-launch predicate |
| `HermesCLI` | One process-local tool-readiness gate, its initial-discovery job, and waits before agent construction |
| `tools/mcp_tool.py` | Existing connection, retry, timeout, registration, and status behavior; SU-3's shutdown change for pending connections |
| `cli.py` `_run_cleanup` | SU-3's `final=True` exit call |
| `HermesApp._run_startup` and existing services | UI-thread presentation of gate state and progress |
| `hermes_cli/banner.py` and `tui/_banner_data_cache.py` | MCP banner section and cached status while the gate is pending |
| `TranscriptService` | Archive preflight, selected-session binding, and admission barriers |

The [launch selection spec (SLL-2)](2026-10-17-startup-launch-selection-spec.md)
retains whole-launch measurement and performance acceptance. This child
does not satisfy its gate by moving a wait after takeover. Report local
interactive readiness and tool readiness as separate milestones, including
first-turn wait time.

The [resume-readiness spec (THR)](2026-10-18-transcript-resume-readiness-spec.md)
retains complete model-context restoration and its consumer inventory.
Startup progress must not decode full history merely to show a recap. Do not
implement that DRAFT proposal through this child; integrate its readiness
gate only after separate approval and implementation. Existing context
semantics remain until then, with the remaining cost reported separately.

This change adds a readiness boundary shared by dispatch, CLI, tools, and UI.
Recommend a runtime-readiness concept for local presentation, tool discovery,
context restoration, gating, and retirement, with explicit owners for each
dimension. Those states must remain independent. No new composer MODE or
animation channel is required. This draft changes no concept file.

## SU-1 — Start local presentation before external handshakes

### Problem

`hermes_cli/main.py:13165–13177` calls `discover_mcp_tools()` synchronously
before command dispatch reaches `cli.main`. `tools/mcp_tool.py:3190` owns
registration; `discover_mcp_tools` at line 3285 delegates to it.
The runtime log records failed Firecrawl connections while Textual has not
started. An off-thread banner worker cannot remove work that blocks before
`HermesApp` exists.

### Fix

Public dispatch skips the eager `discover_mcp_tools()` call only when all
of these hold: `args.command` is `None` or `"chat"`; `args.oneshot`,
`args.query`, and `args.image` are unset; neither `--tui` nor
`HERMES_TUI=1` selects Ink (`hermes_cli/main.py:1351`); and `textual`
imports, the same check as `HermesCLI.run` (`cli.py:15624–15628`). Every
other launch keeps eager discovery in its current order, including query
and image queries, oneshot, Ink, scheduled tasks, administration paths, and
the prompt_toolkit fallback that a failed `textual` import selects. A deferred launch passes
`defer_mcp_discovery=True` to `cli.main`; the keyword defaults to `False`
for every other caller.

For a deferred launch, `HermesCLI.run` starts the initial-discovery job on a
daemon thread before its `_tui_app is not None` branch (`cli.py:17838–17839`),
so the job also starts when the `HermesApp` import fails (`cli.py:17835–17836`).
The job therefore starts before `_start_prelaunch_banner_worker()` and the
banner cache refresh (`cli.py:17840–17844`). In the `HermesApp`
import-failure fallback, `HermesCLI.run` waits for the gate to settle before
it starts prompt_toolkit. A `failed` result there logs at debug level and
continues with the registered tools, as eager discovery does today
(`hermes_cli/main.py:13172–13177`). After that wait, the fallback applies
no SU-2 rule: `/background`, `/reload-mcp`, and chat turns behave as on an
eager launch. The job calls the
existing `discover_mcp_tools()` once. Never await it from the event loop or
block terminal takeover on its result. `HermesApp._run_startup` reads the
gate state once; later state changes reach the app through
`safe_call_from_thread` while the app runs. Keep discovery's existing
retry/timeout policy; changing that policy is a separate MCP task.

SU-2's status table owns the visible gate messages. Add no transcript
entry for each retry, busy-poll loop, frame timer, or model-generated
status. No configured MCP servers means immediate tool readiness without a
visible connection wait. Unconfigured and disabled servers start no
connections. `HermesCLI` passes the gate state to the banner build. While
it is `pending`, the banner's MCP section shows each enabled configured
server as connecting, whether or not the banner cache has an entry. That
process's banner cache refresh saves its other fields without
`mcp_status`; a later cache hit therefore shows no MCP section. The banner
is not redrawn after the gate settles.

The startup banner, composer editing, archive scroll/search/copy, resize,
and exit remain usable while discovery waits. Network work does not lock
the whole composer or clear typed text. This change does not require model
credentials merely to browse an already readable archive.

Do not change or select Ink.

### Acceptance criteria

**SU-AC1:** Launch the production `hermes` Textual entry point in a scratch
profile whose synthetic MCP handshake stays held until the harness releases
it. At 80×24 and 160×48, require a painted composer, connection status, and
usable saved-history viewport before handshake completion. Type and clear
synthetic text, scroll, resize, and exit while held. Local readiness must occur
within the unchanged 30-second trial deadline of the
[SLL-1 launch measurement harness](2026-10-16-startup-launch-latency-spec.md); any dependency
on handshake release or dropped input fails. Record command, dispatch,
milestones, terminal cells, and measured local/agent-ready times in PTY evidence.

### Tests (5 cases)

- `test_interactive_dispatch_paints_before_mcp_handshake_finishes` — 2
  cases, 80×24 and 160×48; this is the controlled PTY launch check, and the
  held handshake cannot block local presentation.
- `test_pending_mcp_leaves_composer_and_history_usable` — 1 case: input,
  browsing, and resize stay local, with no model credentials configured.
- `test_disabled_or_absent_mcp_has_no_startup_wait` — 2 cases, disabled and
  absent;
  no connection job for disabled or absent servers.

## SU-2 — Gate the first turn on one discovery result

### Problem

Moving discovery alone can create a race: `HermesCLI._init_agent` at
`cli.py:5223` builds agent tools while registration still changes. The current
eager path avoids that race by blocking every user action before the UI.
Background discovery needs a distinct readiness gate rather than an implicit
empty registry or a second discovery attempt.

### Fix

Give `HermesCLI` one synchronized tool-readiness gate for its process
lifecycle. States are `pending`, `ready`, `ready_with_failures`, and
`failed`. With `defer_mcp_discovery=False`, the gate is `ready` at
construction, starts no job, and reports no failures; eager and dispatch-free
callers keep today's tool set. With `defer_mcp_discovery=True` and no enabled
configured server, the gate is also `ready` and starts no job. With
`defer_mcp_discovery=True` and at least one enabled configured server, the
gate is `pending` at construction. The job result decides the next state:

| Job result | State |
| --- | --- |
| `discover_mcp_tools()` returns; no enabled configured server failed | `ready` |
| `discover_mcp_tools()` returns; one or more enabled configured servers failed, including all of them | `ready_with_failures` |
| `discover_mcp_tools()` raises, including the 120 s outer timeout in `register_mcp_servers` | `failed` |

A new `tools/mcp_tool.py` function returns the enabled configured server
names and the failed ones. It owns the enabled rule (`_parse_boolish` on
`enabled`) and uses the same connected rule as `get_mcp_status`
(`session is not None`); disabled servers are never failures. The gate, the
status messages, and SU-3 cite that function. The CLI must not copy retry or
connection state machines.

| State | Status surface and text | Clears when |
| --- | --- | --- |
| `pending`, no send waiting | New `HermesApp.tool_readiness` reactive, shown by the status bar: **Connecting tools…** | The gate leaves `pending` |
| `pending`, send waiting | Same reactive: **Waiting for tools…** | The gate leaves `pending` or the wait ends |
| `ready_with_failures` | `set_status_error`: **Some tools are unavailable: \<names\>** | A later job or reload yields `ready` |
| `failed` | `set_status_error`: **Tool setup failed · /reload-mcp to retry** | The gate leaves `failed` |

The gate clears `status_error` only while it still holds the gate's own
message.

Each `/reload-mcp` and each replacement job maps to one action:

| Gate state at request | Action | Next gate state |
| --- | --- | --- |
| `pending` | Wait for the current job, then apply the settled-state row below; if retirement ends the wait, return without `_reload_mcp`, a replacement job, or a status message | — |
| `ready` or `ready_with_failures` | Run `_reload_mcp` once with the entry's existing confirmation | Recomputed from the function above |
| `failed` | Run one replacement job with `discover_mcp_tools()`, not `_reload_mcp`; repeated requests share it | `pending`, then the job table |

Before an agent-tool schema is built, the requesting thread waits for that
shared job. The only agent-schema path that waits is the chat turn's
`_init_agent` call (`cli.py:14749`), including a model-route change that
resets the agent; `/reload-mcp` waits as the reload table states. Every
job, initial or replacement, runs on its own daemon thread; a requester
never runs a job on its own thread.
`/background` builds `AIAgent` with `enabled_toolsets` directly
(`cli.py:10917`); while the gate is `pending` or `failed`, it prints
**Cannot start background task: tools are not ready** before its credential
check (`cli.py:10899`) and returns. `/btw` passes no toolsets and does not
wait. The chat turn waits at the start of `chat()`, before
`_ensure_runtime_credentials()` (`cli.py:14735`), on the `process_loop`
turn thread (`cli.py:17466`); the prompt and attachments stay in that call.
The app's existing `agent_running` state is set before `chat()`, so Enter
queues later prompts and other slash commands in `_pending_input`, as the
"agent running" rules in `docs/composer-concept.md` (Keys by state)
describe. Commands that `handle_tui_command` accepts run first
(`keys.py:627`). Three actions replace the session or conversation during
the wait and set the tool-wait cancel event before they act: `handle_clear_tui` before
`new_session` (`commands.py:847`), `switch_to_session` before its index write
(`sessions.py:299`), and `resume_session` before `_handle_resume_command`
(`sessions.py:665`). A guard that returns before the named point keeps the
wait, such as `switch_to_session` to the active session (`sessions.py:302`).
If an action fails or changes nothing after that point, the held prompt is
still dropped; its text remains in composer history, and its
attachments are dropped. Opening an
overlay does not cancel. `/new` and its aliases queue behind the held prompt
after confirmation (`commands.py:421–428`) and do not cancel. `/undo` and `/retry`
keep their `agent_running` refusal (`commands.py:2099`, `:2151`) and do not
cancel. `/model <name>` and the config overlay's model selection submit a
`/model` command that queues behind the held prompt. `/reload-mcp` follows
the reload table. Send-now (Ctrl+Enter, Ctrl+S) and `/steer` find no agent
to interrupt (`keys.py:692–694`); they queue the message behind the held
prompt and do not cancel the wait. The `/steer` hint text stays unchanged.
This send-now and `/steer` behavior differs from the composer concept's
"agent running" rules; recommend a concept update for the tool wait. The interrupt keys in `hermes_cli/tui/services/keys.py` act only when
`cli.agent` is set (`keys.py:253`, `:335`); while the turn thread waits for
tools, Esc and Ctrl+Shift+C instead set a tool-wait cancel event that the
waiting `chat()` watches. Dispatch the held prompt and attachments once
after readiness. No provider request, credential refresh, new user-message
persistence, or
partially constructed agent begins while initial registration remains
pending. Do not infer readiness from `agent is None` or from the number of
registered tools.

On ready, build the schema from the settled registry. On
ready_with_failures, allow the waiting turn using successfully connected
tools and existing unavailable-tool semantics. Do not silently advertise a
failed server as available. This is the same partial-discovery outcome the
eager path supports, with visible status.

On failed, the chat turn keeps waiting with its prompt. Send no provider
request. The reload table above owns retry. No new control is
added. An empty but successful configured tool list is `ready`, not a
failure.

Tool readiness is process-local. App retirement is the start of
`HermesApp.on_unmount` (`hermes_cli/tui/app.py:1241`), before `App.run`
returns and joins Textual's thread workers. Retirement ends every gate wait,
including a Textual `/reload-mcp` worker's wait (`commands.py:1190`). The
cancel event or retirement ends a chat turn's wait without dispatch; the
composer is not refilled. Existing serialized turn
rules still govern concurrent sends.

### Acceptance criteria

**SU-AC2:** With discovery held pending, submit `/background` and then one
synthetic prompt. Verify
one discovery, zero provider calls, and zero premature user-message writes.
Require the `/background` not-ready message with no credential check.
Release a ready or partial-success result and require exactly one
dispatched chat prompt with the final registry schema. Release a failed
result and require zero dispatches and the retained chat wait. Cancel the
wait with each cancel key and each of the three cancel actions before
release and require zero dispatches and zero credential refreshes. Send-now, `/steer`,
`/undo`, confirmed `/new`, and a switch to the active session during the wait
must not cancel it. Any
duplicate job, early schema snapshot, lost prompt outside the cancel keys
and the three cancel actions, or stale delivery fails. Verify with gated
worker fixtures, temporary storage, provider stubs, and mounted UI assertions.

### Tests (10 cases)

- `test_first_turn_waits_for_one_settled_tool_registry` — 1 case: the chat
  turn and `/reload-mcp` share one initial job; the turn gets the complete
  schema and `/background` reports not ready.
- `test_pending_send_persists_and_dispatches_once_after_tools_ready` — 1 case: prompt
  and attachments survive the wait without early storage or provider work.
- `test_partial_discovery_shows_failures_and_uses_connected_tools` — 1 case: partial
  setup does not advertise failed tools or block local work.
- `test_canceled_pending_send_never_dispatches_after_discovery` — 5 cases:
  Esc and Ctrl+Shift+C without a constructed agent, `/clear` handled
  directly, `switch_to_session`, and a direct `resume_session` call whose
  stubbed `_handle_resume_command` changes nothing and still drops the prompt.
- `test_queued_actions_do_not_cancel_tool_wait` — 1 case: send-now,
  `/steer`, `/undo`, confirmed `/new`, and a switch to the active session leave the held prompt to dispatch
  first.
- `test_initial_discovery_failure_retains_prompt_for_one_retry` — 1 case:
  repeated retries share one replacement job.

## SU-3 — Preserve discovery lifecycle and other entry points

### Problem

`discover_mcp_tools` is idempotent for connected servers but can retry missing
servers on another call. Three entries reach `HermesCLI._reload_mcp`
(`cli.py:12399`): classic `/reload-mcp` through `_confirm_and_reload_mcp`,
which confirms; Textual `/reload-mcp` through `handle_reload_mcp`
(`hermes_cli/tui/services/commands.py:1162`), which does not confirm; and the
config watcher `_check_config_mcp_changes`, which runs in `process_loop` and
joins its reload thread for 30 s. Any of them can overlap a startup job.
`shutdown_mcp_servers` closes only servers already in `_servers`, so a
pending connection survives its snapshot. Worker callbacks can also arrive
after the application closes.

### Fix

SU-2's reload table serializes all three `/reload-mcp` and watcher entries
with the gate and keeps each entry's confirmation and schema-cache
invalidation. `_check_config_mcp_changes` returns before reading the config
while the gate is `pending` and records no mtime. It detects the change on
its first 5 s check after the gate settles while no agent runs. Background
initialization does not authorize an automatic reload on every agent
construction.

Use `shutdown_mcp_servers` on exit. The UI must stop publishing startup
callbacks immediately after app retirement (SU-2). Exit does not wait for
a job's daemon thread to settle. `tools/mcp_tool.py` owns the shutdown change;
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

Keep administrative startup's existing lazy discovery and consent boundaries.
Test noninteractive dispatch with spies rather than live remote endpoints.
Retain existing hook registration, credential validation before provider use,
and enabled-server configuration. This child adds no connection workaround,
provider call, credential write, or Runpod action.

### Acceptance criteria

**SU-AC3:** Hold initial discovery, request an authorized reload, then release
or fail the initial job. Require ordered, nonoverlapping operations and the
existing reload cache behavior. Close while pending, without a signal, and
require no callback into the retired app. If `_shutdown` finishes inside
the 15 s wait, then when the `final=True` call returns, both claims hold:
no connection of the pending job is open (no-open-connection claim), and a
stdio child that keeps running after stdin closes is gone with its process
group, which the unchanged SDK teardown terminates (no-surviving-child
claim). In every
case the call takes at most 23 s: the existing 15 s, 5 s, and 2 s waits
plus 1 s tolerance. A leaked owned worker is a non-daemon thread or Textual
worker that keeps the process alive after exit. Dispatch query, image,
oneshot, Ink, and management fixtures and compare discovery/consent order
with the unchanged baseline. Any overlap, late callback, leaked owned
worker, failed applicable claim, unreported cleanup failure, or changed
noninteractive order fails. Record
functional results and PTY shutdown evidence without real service calls.

### Tests (8 cases)

- `test_initial_discovery_and_reload_are_serialized` — 1 case: pending
  startup cannot overlap `_reload_mcp` or a watcher reload; each entry keeps
  its confirmation behavior.
- `test_exit_retires_discovery_callbacks_within_existing_deadline` — 1 case:
  late worker results cannot target removed widgets or queue a turn.
- `test_exit_closes_pending_stdio_connection` — 1 case: a real
  `stdio_client` starts a synthetic child that never answers `initialize`,
  keeps running after stdin closes, and starts a grandchild in its process
  group. Neither remains as a non-zombie process when the `final=True` call
  returns, and a control process that the test starts before the
  connection is still alive. Evidence records one run of the same check
  at the pre-change revision, calling `shutdown_mcp_servers()` without the
  keyword; that run must find a surviving process.
- `test_noninteractive_discovery_order_remains_unchanged` — 4 cases: query,
  image, oneshot, and Ink keep eager tool readiness.
- `test_management_dispatch_keeps_lazy_discovery_and_consent` — 1 case: inspection
  commands do not gain network work or prompts.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T5 and SPR-T6. The startup change can proceed independently of saved
geometry after review and explicit implementation authorization.

## Verification evidence

All proposed behavior remains unverified. The source and observed log explain
one startup stall; the existing 59-test baseline does not prove this child.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| SU-AC1 | unverified | Not implemented | Controlled stalled-handshake PTY launch and local input | Causal before/after proof |
| SU-AC2 | unverified | Not implemented | First-send, final schema, partial setup, cancellation, and session guards | Shared readiness implementation |
| SU-AC3 | unverified | Not implemented | Reload ordering, exit deadline, and other entry points | Lifecycle and dispatch regression checks |

Use the existing SLL-1 harness milestones and record local readiness,
discovery completion, queued-send release, and first provider-call stub
separately. A faster first paint alone is not agent readiness. Use Linux,
recorded terminal type, both sizes, exact Python/Textual versions, revision,
resource ceilings, and fixture behavior. Store sanitized evidence under
`specs/session-presentation-verification/startup/`. Preserve existing timeouts;
do not wait for a real provider or spend model tokens for these checks.

## Rollout and recovery

No durable data or configuration migration belongs here. First verify the
held/failing server fixtures and eager-entry-point regressions. Recover by
reverting only dispatch/readiness changes and returning to eager discovery.
Preserve saved prompts, session data, MCP configuration, and credentials.

## Open decisions

The readiness behavior above is the proposed contract. The recommended
runtime-readiness concept needs explicit authorization before creation.
Whole-launch performance acceptance remains with SLL-2; this spec supplies
new causal evidence, not closure of that older gate. Eager model-context
restoration remains an independent known startup cost until THR is approved
and implemented.

## Change control

Follow the spec workflow. New readiness behavior after approval returns this
child to DRAFT and invalidates affected lifecycle evidence. Approval does not
authorize implementation or external service changes.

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
