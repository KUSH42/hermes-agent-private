# Local startup readiness and discovery gating

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`; line references rechecked at `56e56b4323c`
**Concept owners:** `docs/composer-concept.md`, MODE and Keys by state;
`docs/motion-concept.md`, BANNER, M-3, M-5, and D-10 (DRAFT);
`docs/output-history-c.md`, Contract owners.
**Addresses:** SU-1 blank launch; SU-2 first-turn readiness; SU-4 reload and entry-point lifecycle.
**Test files:** proposed `tests/hermes_cli/test_startup_readiness.py`;
existing `tests/hermes_cli/test_startup_plugin_gating.py` and
`tests/tui/test_startup_prelaunch.py`.
**Estimated tests:** 22 functional cases; the SU-1 paint test is the controlled PTY launch check.

## Summary

Make local Textual startup and archive browsing independent of remote MCP
handshakes. Show connection progress after the UI appears. Keep the first
model turn behind one explicit tool-readiness gate, with safe failure,
cancellation, and reload behavior. The exit-cleanup child owns MCP teardown.

## Scope and owners

The [series index](2026-10-20-session-presentation-index.md) owns execution
and the observed 60-second discovery interval. This child depends on the
[exit-cleanup child](2026-10-21-mcp-exit-cleanup-spec.md) for safe process
exit. It addresses network discovery in interactive Textual startup. It does not declare all startup
delays explained or optimize banner effects.

| Owner | Responsibility |
| --- | --- |
| `hermes_cli/main.py` public dispatch | Skip eager discovery only for the SU-1 deferred-launch predicate |
| `HermesCLI` | One process-local tool-readiness gate, its initial-discovery job, and waits before agent construction |
| `tools/mcp_tool.py` | Existing connection, retry, timeout, registration, and status behavior; [exit-cleanup child](2026-10-21-mcp-exit-cleanup-spec.md) |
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
(`session is not None`); disabled servers are never failures. The gate and the status messages cite that function. The CLI must not copy retry or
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

## SU-4 — Preserve reload and other entry points

### Problem

`discover_mcp_tools` is idempotent for connected servers but can retry missing
servers on another call. Three entries reach `HermesCLI._reload_mcp`
(`cli.py:12399`): classic `/reload-mcp` through `_confirm_and_reload_mcp`,
which confirms; Textual `/reload-mcp` through `handle_reload_mcp`
(`hermes_cli/tui/services/commands.py:1162`), which does not confirm; and the
config watcher `_check_config_mcp_changes`, which runs in `process_loop` and
joins its reload thread for 30 s. Any of them can overlap a startup job.
Worker callbacks can also arrive after the application closes.
The exit-cleanup child owns pending-connection teardown.

### Fix

SU-2's reload table serializes all three `/reload-mcp` and watcher entries
with the gate and keeps each entry's confirmation and schema-cache
invalidation. `_check_config_mcp_changes` returns before reading the config
while the gate is `pending` and records no mtime. It detects the change on
its first 5 s check after the gate settles while no agent runs. Background
initialization does not authorize an automatic reload on every agent
construction.

The UI must stop publishing startup callbacks immediately after app
retirement (SU-2). Exit does not wait for a discovery job's daemon thread.
The [exit-cleanup child](2026-10-21-mcp-exit-cleanup-spec.md) owns
`shutdown_mcp_servers(final=True)` and its deadline.

Keep administrative startup's existing lazy discovery and consent boundaries.
Test noninteractive dispatch with spies rather than live remote endpoints.
Retain existing hook registration, credential validation before provider use,
and enabled-server configuration. This child adds no connection workaround,
provider call, credential write, or Runpod action.

### Acceptance criteria

**SU-AC4:** Hold initial discovery, request an authorized reload, then release
or fail the initial job. Require ordered, nonoverlapping operations and the
existing reload cache behavior. Close while pending, without a signal, and
require no callback into the retired app. A leaked owned worker is a
non-daemon thread or Textual worker that keeps the process alive after exit.
Dispatch query, image, oneshot, Ink, and management fixtures and compare
discovery/consent order with the unchanged baseline. Any overlap, late
callback, leaked owned worker, or changed noninteractive order fails.
Record functional results and PTY shutdown evidence without real service calls.
SU-AC3 in the exit-cleanup child supplies the MCP-close acceptance.

### Tests (7 cases)

- `test_initial_discovery_and_reload_are_serialized` — 1 case: pending
  startup cannot overlap `_reload_mcp` or a watcher reload; each entry keeps
  its confirmation behavior.
- `test_exit_retires_discovery_callbacks_within_existing_deadline` — 1 case:
  late worker results cannot target removed widgets or queue a turn.
- `test_noninteractive_discovery_order_remains_unchanged` — 4 cases: query,
  image, oneshot, and Ink keep eager tool readiness.
- `test_management_dispatch_keeps_lazy_discovery_and_consent` — 1 case: inspection
  commands do not gain network work or prompts.

## Implementation order

Execution lives in the [series index](2026-10-20-session-presentation-index.md#implementation-order),
SPR-T5 and SPR-T6. The startup change can proceed independently of saved
geometry after review and explicit implementation authorization.

## Verification evidence

Synthetic acceptance passes on 2026-10-22. The
[startup report](session-presentation-verification/startup/SUMMARY.md)
owns commands, source hashes, resource limits, environment, and exclusions.
Both original-dispatch cases miss the 30-second held-handshake deadline.
All four candidate native cases pass; local readiness takes 2.870–2.994 s.
The renewed owner selection has 654 passed, 12 unchanged baseline failures,
zero errors, and zero skips. All 31 startup cases and 248 invariant cases pass.

| Criterion | Result | Revision and environment | Procedure and evidence | Missing check |
| --- | --- | --- | --- | --- |
| SU-AC1 | passed | Candidate based on `6485677acd1`; Linux, xterm-256color, both sizes | Original-dispatch held-handshake comparison; native saved history, typing, clearing, scrolling, resize, and exit. [Evidence](session-presentation-verification/startup/verified.json). | Whole-launch improvement, real providers, and clean-checkout acceptance remain outside this check. |
| SU-AC2 | passed | Same candidate and recorded environment | Shared discovery; retained prompt and attachments; no early echo, credentials, or schema; one provider-stub request; partial results; five cancel paths; queued actions; shared retry. [Evidence](session-presentation-verification/startup/verified.json). | Real provider lifecycle remains SPR-T6. |
| SU-AC4 | passed | Same candidate and recorded environment | Reload serialization; watcher deferral; retired callbacks and waiters; eager query, image, oneshot, and dispatch-selection spies; management consent boundary; native exit. [Evidence](session-presentation-verification/startup/verified.json). | Twelve baseline widget failures remain. The later [SPR-T6 integration](session-presentation-verification/integration/SUMMARY.md) repairs and verifies the post-turn command-reader cause. |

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
reverting dispatch/readiness changes and returning to eager discovery before
reverting the exit-cleanup dependency. The exit-cleanup child owns its
separate recovery checks.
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

## Review tracking

The [startup index review record](2026-10-20-startup-readiness-spec.md#review-record)
owns the shared pass count and unresolved findings. This child has no
independent pass allowance.
