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
**Estimated tests:** 16 functional cases and a controlled PTY launch check.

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
| `hermes_cli/main.py` public dispatch | Choose interactive Textual startup without blocking on external discovery |
| `HermesCLI` | One process-local initial-discovery job and readiness gate before agent construction |
| `tools/mcp_tool.py` | Existing connection, retry, timeout, registration, status, and shutdown behavior |
| `HermesApp._run_startup` and existing services | UI-thread presentation of worker results and progress |
| `TranscriptService` | Archive preflight, selected-session binding, and admission barriers |

The [launch selection spec](2026-10-17-startup-launch-selection-spec.md)
retains whole-launch measurement and performance acceptance. This child
does not satisfy its gate by moving a wait after takeover. Report local
interactive readiness and tool readiness as separate milestones, including
first-turn wait time.

The [resume-readiness spec](2026-10-18-transcript-resume-readiness-spec.md)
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

For interactive Textual startup, perform only required local dispatch and
configuration checks before application construction. Start the existing
MCP discovery operation once on a worker after local widgets and archive
preflight can publish progress. Never await it from the event loop or block
terminal takeover on its result. Keep discovery's existing retry/timeout
policy; changing that policy is a separate MCP task.

Show **Connecting tools…** while initial discovery is pending. Use existing
status/chrome ownership and worker-to-loop delivery; add no transcript entry
for each retry, busy-poll loop, frame timer, or model-generated status.
No configured MCP servers means immediate tool readiness without a visible
connection wait. Unconfigured and disabled servers start no connections.

The startup banner, composer editing, archive scroll/search/copy, resize,
and exit remain usable while discovery waits. Network work does not lock
the whole composer or clear typed text. This change does not require model
credentials merely to browse an already readable archive.

Keep noninteractive and non-Textual discovery order unchanged, including
query mode, oneshot, scheduled tasks, and administration paths. Verify actual
dispatch predicates rather than assuming that all `chat` invocations are
interactive. Do not change or select Ink.

### Acceptance criteria

**SU-AC1:** Launch the production `hermes` Textual entry point in a scratch
profile whose synthetic MCP handshake stays held until the harness releases
it. At 80×24 and 160×48, require a painted composer, connection status, and
usable saved-history viewport before handshake completion. Type and clear
synthetic text, scroll, resize, and exit while held. Local readiness must occur
within the SLL-1 harness's unchanged 30-second trial deadline; any dependency
on handshake release or dropped input fails. Record command, dispatch,
milestones, terminal cells, and measured local/agent-ready times in PTY evidence.

### Tests (5 cases)

- `test_interactive_dispatch_paints_before_mcp_handshake_finishes` — two
  terminal sizes; the held handshake cannot block local presentation.
- `test_pending_mcp_leaves_composer_and_history_usable` — input, browsing,
  and resize remain local operations.
- `test_disabled_or_absent_mcp_has_no_startup_wait` — two configurations;
  no connection job for disabled or absent servers.

## SU-2 — Gate the first turn on one discovery result

### Problem

Moving discovery alone can create a race: `HermesCLI._init_agent` at
`cli.py:5223` builds agent tools while registration still changes. The current
eager path avoids that race by blocking every user action before the UI.
Background discovery needs a distinct readiness gate rather than an implicit
empty registry or a second discovery attempt.

### Fix

Give `HermesCLI` one synchronized initial-discovery job and result for its
process lifecycle. States are `pending`, `ready`, `ready_with_failures`, and
`failed`. Pending includes connecting or waiting to begin. The job result
decides the next state:

| Job result | State |
| --- | --- |
| No enabled configured server | `ready`, without starting a job |
| `discover_mcp_tools()` returns; every enabled configured server is in `_servers` | `ready` |
| `discover_mcp_tools()` returns; one or more enabled configured servers are absent, including all of them | `ready_with_failures` |
| `discover_mcp_tools()` raises, including the 120 s outer timeout in `register_mcp_servers` | `failed` |

Existing MCP status supplies server results; the CLI must not copy retry or
connection state machines.

Before an agent-tool schema is built, the requesting thread waits for that
shared job. The gated paths are the chat turn's `_init_agent` call
(`cli.py:14749`), including retries and model-route changes, and
`/background`, which builds `AIAgent` with `enabled_toolsets` directly
(`cli.py:10917`). `/btw` passes no toolsets and does not wait. The chat turn
waits on the `process_loop` turn thread (`cli.py:17466`). The UI shows
**Waiting for tools…** for a queued send while continuing local browsing.
Preserve the exact queued prompt and attachments, and dispatch them once
after readiness. No provider request, new user-message persistence, or
partially constructed agent begins while initial registration remains
pending. Do not infer readiness from `agent is None` or from the number of
registered tools.

On ready, build the schema from the settled registry. On
ready_with_failures, show **Some tools are unavailable** with failed server
names in details, then allow the queued turn using successfully connected
tools and existing unavailable-tool semantics. Do not silently advertise a
failed server as available. This is the same partial-discovery outcome the
eager path supports, with visible status.

On failed, keep the queued input available and show **Tool setup failed ·
/reload-mcp to retry**. Send no provider request. In this state,
`/reload-mcp` creates one replacement discovery job under the same gate;
repeated commands share it. No new control is added. An empty but successful
configured tool list is `ready`, not a failure.

Tool readiness is process-local, while queued sends belong to a session and
operation token. A session switch, canceled send, or exit invalidates queued
input publication. Initial discovery can finish for the process after a
session switch; it must not submit the old prompt. Existing serialized turn
rules still govern concurrent sends.

### Acceptance criteria

**SU-AC2:** With discovery held pending, submit one synthetic prompt and
request concurrent agent construction through the chat turn and
`/background`. Verify
one discovery, zero provider calls, and zero premature user-message writes.
Release a ready or partial-success result and require one dispatched prompt
with the final registry schema. Cancel the send or change sessions before
release and require zero old-session dispatches. Any duplicate job, early
schema snapshot, lost prompt, or stale delivery fails. Verify with gated
worker fixtures, temporary storage, provider stubs, and mounted UI assertions.

### Tests (6 cases)

- `test_first_turn_waits_for_one_settled_tool_registry` — concurrent
  consumers share one initial job and obtain the complete schema.
- `test_pending_send_persists_and_dispatches_once_after_tools_ready` — prompt
  and attachments survive the wait without early storage or provider work.
- `test_partial_discovery_shows_failures_and_uses_connected_tools` — partial
  setup does not advertise failed tools or block local work.
- `test_canceled_pending_send_never_dispatches_after_discovery` — two cases:
  explicit cancellation and session switch.
- `test_initial_discovery_failure_retains_prompt_for_one_retry` — repeated
  retry actions share one replacement job.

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

Serialize initial discovery with `_reload_mcp`, so all three entries share
one order. While initial discovery is pending, a reload waits for it, then
runs once. Keep each entry's existing confirmation, schema-cache
invalidation, and the watcher's 30 s join; background initialization does
not authorize an automatic reload on every agent construction.

Use `shutdown_mcp_servers` on exit, with its existing 15 s close wait and
5 s loop-thread join. The UI must stop publishing startup callbacks
immediately after retirement. A discovery job still pending at exit must
register no server after cleanup starts and must not extend those waits.
Report incomplete cleanup instead of waiting for network retries. Do not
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
existing reload cache behavior. Close while pending and require no callback
into the retired app, no server registered after cleanup starts, and no wait
beyond the 15 s close and 5 s join. A leaked owned worker is a non-daemon
thread or Textual worker that keeps the process alive after exit. Dispatch
query, oneshot, and management fixtures and compare discovery/consent order
with the unchanged baseline. Any overlap, late callback, leaked owned worker,
unreported cleanup failure, or changed noninteractive order fails. Record
functional results and PTY shutdown evidence without real service calls.

### Tests (5 cases)

- `test_initial_discovery_and_reload_are_serialized` — pending startup
  cannot overlap `_reload_mcp`; each entry keeps its confirmation behavior.
- `test_exit_retires_discovery_callbacks_within_existing_deadline` — late
  worker results cannot target removed widgets or queue a turn.
- `test_noninteractive_discovery_order_remains_unchanged` — query and
  oneshot variants preserve eager tool readiness.
- `test_management_dispatch_keeps_lazy_discovery_and_consent` — inspection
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
