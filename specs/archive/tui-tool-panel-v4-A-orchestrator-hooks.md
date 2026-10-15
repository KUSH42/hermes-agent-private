# Sub-spec A — Orchestrator Hooks Contract

**Status:** Draft 1 — 2026-04-19
**Parent:** `tui-tool-panel-v4-spec.md`
**Blocks phases:** P3 (streaming microcopy), P4 (error affordances/retry), P7 (`/tools` overlay + MCP errors). Also feeds B (MCP registration events) and D (panel_id stability).
**Elaborates:** v4 §3, §6, §9.1, §9.3, §9.5, §16.4, §16.10, §16.12, §16.13, §16.14.

---

## §0 v3 post-mortem — MANDATORY review criterion (quoted from v4 §13.5)

A sub-spec or PR that drifts toward any of these patterns must be **rejected, not patched**:

1. **ToolAccent left rail** — v4 bans rails.
2. **TurnPhase state machine** — no global reactive sequencing tool lifecycle.
3. **ResultPill chrome** — single compact line only.
4. **Mandatory Header/Body/Footer tree** — mount optional widgets lazily.
5. **Reparenting tool panels mid-turn** — only ToolGroup creation at group-moment; no mid-stream moves.
6. **Big-bang landing** — one behavior per phase, independent flag.

**Reviewer heuristic:** reject any hook that requires TUI to subscribe to turn-level reactives, reparent panels on event, or depend on cross-panel coupling.

---

## §1 Scope

Defines the **boundary contract** between `hermes_agent` orchestrator core and `hermes_cli/tui/` for v4. Hooks only; no widget changes.

**In scope:**
- Streaming progress callbacks (lines / bytes / status / total / matches).
- MCP server registration, disconnect, reconnect events.
- MCP typed error kinds (`timeout | auth | disconnect | exception`).
- Partial-args finalize event.
- Retry-last-tool-call action hook.
- Panel ↔ tool_call_id correlation.

**Out of scope:**
- ToolSpec schema (→ sub-spec B).
- Result parsing (→ sub-spec C).
- ToolGroup reparenting (→ sub-spec D).
- `/tools` overlay rendering (→ sub-spec E) — but export schema (§16.4) is in scope here because overlay depends on orchestrator-emitted data.

---

## §2 Identity — `tool_call_id` and `panel_id`

All hooks are keyed by `tool_call_id: str` — a stable id minted by the orchestrator when the tool call starts. The TUI stores `ToolPanel.tool_call_id` (new attribute) on creation and uses it as the key for all subsequent updates.

**Invariants:**
- `tool_call_id` is immutable once assigned.
- Orchestrator never reuses an id within a session.
- `panel_id` (TUI-internal DOM id) is derived: `f"tool-{tool_call_id}"`. Used for CSS selectors; not sent back upstream.
- If a panel is not yet mounted when a hook fires (race), the event is queued on `HermesApp._pending_tool_events: dict[str, list[_PendingEvent]]` keyed by `tool_call_id`; drained in `ToolPanel.on_mount`. TTL 5s measured from **queue-entry time** (`_PendingEvent.queued_at = time.monotonic()`) — after which the event is dropped with a warning log, not an error (matches v2 resilience). The drain path checks `time.monotonic() - entry.queued_at > 5.0` before processing each queued event.
  ```python
  # hermes_cli/tui/app.py (or pending_events.py) — NEW helper
  from dataclasses import dataclass, field
  import time
  @dataclass
  class _PendingEvent:
      event: object
      queued_at: float = field(default_factory=time.monotonic)
  ```
- **Review (sonnet iter-1):** Original text said `list[Event]` with no TTL clock reference. Ambiguity: TTL must be queue-entry-relative, not emit-relative, to handle slow-mounting panels correctly. Added `_PendingEvent` wrapper with `queued_at`. FIXED-INLINE.
- **Review (sonnet iter-2):** `_PendingEvent` was referenced in prose but never formally defined — implementor would have had to invent the class. Added the dataclass definition inline above. FIXED-INLINE.

---

## §3 Event bus — `ToolEvents`

Orchestrator emits via a single protocol object. TUI consumes via `HermesApp.post_message(...)`; orchestrator never touches DOM.

```python
# hermes_agent/tool_events.py — NEW module
from dataclasses import dataclass
from typing import Literal, Protocol

@dataclass(frozen=True)
class ToolStart:
    tool_call_id: str
    name: str
    args_partial: dict          # may be incomplete during streaming-args
    start_monotonic: float
    cwd: str | None = None      # working directory at call start; consumed by sub-spec C §7.1

@dataclass(frozen=True)
class ToolArgsFinalized:
    tool_call_id: str
    args: dict

@dataclass(frozen=True)
class ToolStreamProgress:
    tool_call_id: str
    lines_received: int
    bytes_received: int
    total_lines: int | None = None
    total_bytes: int | None = None
    last_status: str | None = None         # "200 OK", "still running"
    matches_so_far: int | None = None

@dataclass(frozen=True)
class ToolComplete:
    tool_call_id: str
    exit_code: int | None
    duration_ms: int
    is_error: bool
    error_kind: Literal["timeout", "auth", "disconnect", "exception"] | None
    raw_result: str | dict

@dataclass(frozen=True)
class MCPServerRegistered:
    server: str                 # "github"
    icon_nf: str | None         # nerd-font glyph, e.g. ""
    icon_ascii: str             # "G"
    tools: tuple[dict, ...]     # tool metas for sub-spec B consumption
    # **Review (sonnet iter-1):** `list[dict]` is mutable and causes `TypeError` when Python
    # tries to hash a frozen dataclass instance (e.g., storing in a set or as a dict key).
    # Changed to `tuple[dict, ...]`. Callers pass `tuple(tool_metas)`. Sub-spec B must accept
    # a tuple, not a list (backward-compatible: `list(event.tools)` at consumption site).

@dataclass(frozen=True)
class MCPServerDisconnected:
    server: str
    reason: str

@dataclass(frozen=True)
class MCPServerReconnected:
    server: str

class ToolEventSink(Protocol):
    def emit(self, event: object) -> None: ...
```

**TUI side:** `HermesApp` owns a `ToolEventSink` implementation that translates each dataclass into a `textual.message.Message` and `post_message`s it. Orchestrator imports the Protocol only; never imports Textual.

**Thread rules:**
- `emit()` is safe to call from any thread.
- TUI impl: always `self.app.call_from_thread(self.app.post_message, msg)` — safe on-loop and off-loop in Textual 8.x (`call_from_thread` schedules via the event loop's thread-safe queue; when already on-loop it still works correctly and does not block).
- **Review (sonnet iter-1):** Original phrasing "when caller is off-loop, else direct post" introduced an ambiguous branch. `call_from_thread` is always safe in Textual 8.x and preferred unconditionally. FIXED-INLINE.

---

## §4 Streaming microcopy plumbing (elaborates §16.4)

### §4.1 Who sets what

| Field | Source | Notes |
|---|---|---|
| `lines_received` | orchestrator line-counter on stdout stream | monotonic, never decreases |
| `bytes_received` | orchestrator byte-counter on raw stream | includes stderr iff `stream_mode=combined` |
| `total_lines` | tool adapter (e.g. `read_file` reads `wc -l`-equivalent from file header) | `None` when unknown |
| `total_bytes` | tool adapter (file stat, HTTP `Content-Length`) | `None` when unknown |
| `last_status` | adapter-specific: HTTP status line for WEB, `"still running"` for SHELL after 2s no-output | free-form str |
| `matches_so_far` | SEARCH adapters only (grep/search_files); `None` for others | incremented per match emit |

### §4.2 Emission cadence

- `ToolStreamProgress` emitted **at most every 100ms** per `tool_call_id`. Orchestrator coalesces faster updates.
- Guaranteed emit on: every `total_*` discovery, every `last_status` change, terminal event.
- No emit when nothing changed.
- **Bypass-event timer reset mechanism:** `total_*` discovery and `last_status` change are bypass events — they emit immediately regardless of the cap timer. After a bypass emit, the orchestrator records `_last_emit_time[tool_call_id] = time.monotonic()`. Subsequent counter-only updates restart their 100ms window from this new baseline. Concretely: `if time.monotonic() - _last_emit_time[tool_call_id] >= 0.1: emit(); _last_emit_time[...] = now`. Bypass path skips the `>= 0.1` check but still sets `_last_emit_time`.
- **Review (sonnet iter-1):** Conflict between cap and guarantee resolved; bypass events defined. FIXED-INLINE.
- **Review (sonnet iter-2):** Bypass mechanism was named but not concretely specified — implementor had no guidance on how/where to reset the timer. Added `_last_emit_time` dict pattern with concrete pseudocode above. FIXED-INLINE.

### §4.3 TUI consumption

`StreamingToolBlock` stores last `ToolStreamProgress` as `self._last_progress`. `StreamingMicrocopy.line(spec, state)` (v4 §3.1) reads from it. Missing fields render `"?"` per v4 §16.4.

No TUI-side counters. Orchestrator is the sole source of truth — prevents drift if the TUI line-splitter and orchestrator's stream parser disagree.

### §4.4 Fallback for adapters that don't emit

An adapter that emits nothing between `ToolStart` and `ToolComplete` → microcopy row never appears (per v4 §3.3 `elapsed_s < 0.5` guard naturally covers fast tools). For slow tools without adapter support, a **heartbeat event** fires every 2s from the orchestrator: `ToolStreamProgress(tool_call_id, lines_received=0, bytes_received=0, last_status="still running")`. Adapter opt-in flag `emit_heartbeat: bool = False` on the ToolSpec (sub-spec B).

---

## §5 MCP error kinds (elaborates §16.10)

### §5.1 Source

MCP bridge (`hermes_agent/mcp_client.py` — assumed present; verify in sub-spec B) classifies transport/RPC errors into one of four kinds **before** emitting `ToolComplete`:

```python
def _classify_mcp_error(exc: Exception, response: dict | None) -> Literal["timeout", "auth", "disconnect", "exception"]:
    if isinstance(exc, asyncio.TimeoutError): return "timeout"
    if isinstance(exc, (ConnectionError, BrokenPipeError)): return "disconnect"
    if response and response.get("error", {}).get("code") in (-32001, -32002): return "auth"
    return "exception"
```

### §5.2 Contract

- `error_kind` is set **only** when `is_error = True`.
- `error_kind = "exception"` is the default for any error without a specific classification (including `isError: true` from the MCP response body per §16.10).
- TUI **never** parses `raw_result` for error type. If `error_kind` arrives as `None` with `is_error=True`, TUI treats as `"exception"`.

### §5.3 Non-MCP tools

`error_kind` may be set by non-MCP adapters too:
- SHELL: `"timeout"` iff adapter timeout fired.
- WEB: `"timeout"` iff HTTP timeout; `"auth"` iff HTTP 401/403; else `"exception"`.
- All others: always `"exception"` on error.

This lets v4 §4 chip logic branch on `error_kind` uniformly; no MCP-specific TUI code.

---

## §6 MCP server lifecycle (elaborates §9.1, §9.5)

### §6.1 Registration

Orchestrator emits `MCPServerRegistered` once per server at bridge-connect. Sub-spec B consumes the `tools` **tuple** (`tuple[dict, ...]` — call `list(event.tools)` at consumption site if a list is needed) to register ToolSpecs. TUI caches `{server → (icon_nf, icon_ascii)}` for chip rendering (v4 §9.4).

**Review (sonnet iter-2):** Prose still said "tools list" after iter-1 changed the dataclass field to `tuple[dict, ...]`. Updated to match. FIXED-INLINE.

### §6.2 Disconnect mid-session

`MCPServerDisconnected` fires when transport drops. TUI reaction:
- Any **in-flight** tool call for that server: receives synthesized `ToolComplete(is_error=True, error_kind="disconnect")`. Orchestrator, not TUI, synthesizes this to keep single-source-of-truth.
- **New** calls to a disconnected server: orchestrator rejects at dispatch time with `ToolComplete(error_kind="disconnect")` and no preceding `ToolStart`. Panel is still created (simplest path — otherwise TUI has no panel to show the error on) by a synthetic `ToolStart` emitted atomically before the complete event.
- **Reconnect action**: `[reconnect]` button calls `orchestrator.mcp_reconnect(server)` (see §8).

### §6.3 Reconnect

`MCPServerReconnected` fires after successful reconnect. TUI clears any "disconnected" persistent microcopy on existing panels for that server. Does not retry previously-failed calls (retry is user-driven per §7).

---

## §7 Retry hook (elaborates §16.13)

### §7.1 Signature

```python
# hermes_agent/agent.py — existing module, new method
def retry_last_tool_call(self, tool_call_id: str) -> bool:
    """Re-dispatch the tool call with identical args.
    Returns True if retry was dispatched, False if unavailable
    (e.g. session ended, agent busy, category unretryable)."""
```

### §7.2 Availability matrix (v4 §16.13)

| Category | Retryable | Notes |
|---|---|---|
| SHELL | ✓ | |
| CODE | ✓ | |
| SEARCH | ✓ | |
| WEB | ✓ | |
| MCP | ✓ | requires server connected; else returns False |
| FILE | ✗ | destructive; button hidden |
| AGENT | ✗ | non-actionable; button hidden |

### §7.3 Unavailable-at-landing fallback

If P4 lands before `retry_last_tool_call` is implemented: TUI detects via `hasattr(agent, "retry_last_tool_call")` at construction. If absent, `[retry]` buttons render inert (visible, dim, click shows toast `"retry not available"` per v4 §16.13). No silent no-op.

### §7.4 Thread rules

`retry_last_tool_call` is called from the Textual event loop. Orchestrator must not block; dispatches asynchronously and returns immediately. New `ToolStart` for the retried call gets a **new** `tool_call_id` (retries are distinct panels, not in-place updates).

---

## §8 Action hooks — `[copy err]`, `[edit cmd]`, `[reconnect]`, `[open first]`, `[copy paths]`, `[copy body]`, `[copy json]`, `[open url]`

| Action | Orchestrator hook | Notes |
|---|---|---|
| `[copy err]` | none | TUI-local clipboard via existing OSC52 path |
| `[edit cmd]` | none | TUI-local: populates `HermesInput.value` per v4 §16.14 |
| `[retry]` | `agent.retry_last_tool_call(tool_call_id)` | §7 |
| `[reconnect]` | `agent.mcp_reconnect(server: str) -> bool` | returns True if reconnect initiated; False if server unknown / disabled |
| `[open first]` | none | TUI-local: `os.startfile` / `xdg-open` via existing path |
| `[copy paths]` | none | TUI clipboard |
| `[copy body]` | none | TUI clipboard |
| `[copy json]` | none | TUI clipboard |
| `[open url]` | none | TUI-local: `webbrowser.open` |

**Only two new orchestrator methods:** `retry_last_tool_call`, `mcp_reconnect`. Everything else is TUI-local.

**Threading for `mcp_reconnect`:** Same rules as `retry_last_tool_call` (§7.4): called from the Textual event loop; must not block; dispatches async reconnect and returns immediately. Return value `bool` reflects whether reconnect was _initiated_, not whether it succeeded. Result arrives via `MCPServerReconnected` or a second `MCPServerDisconnected` event.

**Review (sonnet iter-1):** §7.4 covered threading for `retry_last_tool_call` but §8 had no equivalent thread rule for `mcp_reconnect`. FIXED-INLINE.

---

## §9 Partial-args finalize (elaborates §16.12)

### §9.1 Event

`ToolArgsFinalized(tool_call_id, args)` fires **exactly once** per tool call, after JSON-args streaming completes and before `ToolStreamProgress`/`ToolComplete`. If args are non-streaming (single blob), it fires immediately after `ToolStart`.

### §9.2 TUI reaction

ToolPanel header renders `primary_arg` preview only after this event (v4 §16.12). Before: raw tool name + spinner. On finalize: `self._header.refresh()`.

### §9.3 Ordering guarantee

Orchestrator guarantees: `ToolStart → ToolArgsFinalized → (ToolStreamProgress × N) → ToolComplete`. No out-of-order. If the orchestrator cannot guarantee (e.g. legacy adapter), it must not emit `ToolArgsFinalized` at all — TUI treats absence as "args were complete at start" and renders the preview immediately on `ToolStart`.

---

## §10 Export schema for `/tools` overlay (elaborates §8.4)

Orchestrator exposes a per-turn accessor for overlay export:

```python
def current_turn_tool_calls(self) -> list[dict]:
    """Returns list of dicts matching v4 §8.4 JSON schema for current (or last-completed) turn."""
```

Each dict:
```json
{"tool_call_id": "...", "name": "read_file", "category": "file",
 "start_s": 0.0, "dur_ms": 12, "is_error": false, "error_kind": null,
 "args": {...}, "primary_result": "...", "mcp_server": null}
```

`mcp_server` is `None` for non-MCP tools; server name string otherwise.

**`start_s` zero-anchoring:** `start_s` is relative to the _first `ToolStart` emitted in the current turn_ (the turn's t=0), not to an absolute epoch. This matches the `/tools` timeline x-axis (§16.17). Orchestrator records turn-start monotonic at first `ToolStart` and computes `start_s = tool_start_monotonic - turn_start_monotonic` for each call.

**In-progress calls:** When the turn is still running, `dur_ms` is `None` for calls not yet completed. Sub-spec E must handle `dur_ms=None` (render as `…` in the timeline bar, minimum 1-cell bar using elapsed time instead). Open question §14 Q4 is now documented here as a schema rule.

**`tool_call_id` in export:** This field is added here (sub-spec A) but absent from the v4 master §8.4 JSON example. The master §8.4 example is illustrative; sub-spec A is authoritative for the full schema. Sub-spec E must use `tool_call_id` from this schema for panel focus resolution on `Enter`.

`mcp_server` is `None` for non-MCP tools; server name string otherwise.

Overlay (sub-spec E) reads this once at overlay-open; not reactive.

**Thread-safety (shallow copy):** `current_turn_tool_calls()` must return a **shallow copy** of the internal list (`list(self._turn_calls)`), not a live reference. Sub-spec E's `action_refresh()` iterates the returned list from the Textual event loop; the orchestrator may append to the backing list from a worker thread concurrently. A live reference would cause `RuntimeError: list changed size during iteration`. The copy cost is O(N) on call count — negligible for any realistic turn.

**Dict value safety:** Each dict in `_turn_calls` is constructed fresh when a `ToolComplete` event is processed (a new `dict(...)` literal per call). Sub-spec E must not mutate the returned dicts; it may read any field freely. The orchestrator never holds a reference back to these dicts after insertion, so concurrent mutation from the orchestrator side is not possible. Shallow copy is therefore sufficient.

**Review (sonnet iter-2):** The shallow-copy guarantee covered list-resize safety but left dict-value mutability unaddressed — a reader could worry the orchestrator holds live references to these dicts. Added clarification that dicts are fresh-constructed snapshots. FIXED-INLINE.

**Review (sonnet iter-1):** Three schema gaps identified and resolved inline: `start_s` zero-anchor rule, `dur_ms=None` contract for in-progress calls, and `tool_call_id` presence vs master §8.4 example discrepancy. FIXED-INLINE.

---

## §11 Back-compat

v2 currently has no typed event bus — `cli.py` drives the TUI via `tui.call_from_thread(tui.<method>, ...)` calls. The actual call surface (verified in `cli.py` ~L7047–L7410) is:
- `tui.open_streaming_tool_block(tool_call_id, label, function_name)` — creates `StreamingToolBlock`.
- `tui.close_streaming_tool_block(tool_call_id, duration_s, is_error)` — finalizes.
- `tui.close_streaming_tool_block_with_diff(tool_call_id, ...)` — finalizes with diff attachment.
- `tui.remove_streaming_tool_block(tool_call_id)` — removes without completing (error/abort path).
- `tui.mount_tool_block(kind, display_lines, plain, function_name, ...)` — mounts static `ToolBlock`.

v4 wraps this: `LegacyToolBridge` translates these TUI-method calls into `ToolEvents` by intercepting at the `HermesApp` method level. No change to `cli.py` required for P0 landing.

**Review (sonnet iter-1):** Original §11 incorrectly listed `panel.append_line` and `panel.complete` as the call surface. Actual call surface is TUI-level `open_/close_/remove_/mount_` methods (verified against `cli.py`). The shim must wrap these five TUI methods, not panel-level methods. FIXED-INLINE.

- Adapters progressively migrate to emit `ToolEvents` directly in later phases.

**P3 gate:** at least SHELL + FILE adapters emit `ToolStreamProgress` directly. Others keep using shim (no regression; just no microcopy until migrated).

---

## §12 Testing

~25 tests under `tests/orchestrator/test_tool_events.py` + `tests/tui/test_tool_event_bus.py`:

- Event dataclass construction + hashability.
- `ToolEventSink` protocol conformance.
- Coalescing: 10 `ToolStreamProgress` within 100ms → ≤2 emits.
- Heartbeat fires after 2s of silence when `emit_heartbeat=True`.
- MCP error classifier — 4 cases + default.
- Synthetic `ToolStart` on disconnected-server dispatch.
- `tool_call_id` uniqueness across 1000 starts.
- Pending-event queue: event for unmounted panel is drained on mount.
- TTL: event for unmounted panel >5s old is dropped with log.
- `retry_last_tool_call` availability detection (`hasattr` + inert button).
- Ordering guarantee: reject `ToolComplete` before `ToolStart` in tests.
- `current_turn_tool_calls` schema round-trip to overlay export.

---

## §13 Migration sequencing

| Order | What | Where |
|---|---|---|
| 1 | Add `hermes_agent/tool_events.py` dataclasses + Protocol | orchestrator |
| 2 | Add `LegacyToolBridge` shim + wire in `HermesApp` | tui |
| 3 | Add `tool_call_id` to `ToolPanel`; plumb pending-event queue | tui |
| 4 | Add `retry_last_tool_call` + `mcp_reconnect` to `agent.py` (may be stubs) | orchestrator |
| 5 | Add MCP classifier + server lifecycle events | orchestrator (sub-spec B consumer) |
| 6 | Migrate SHELL/FILE adapters to emit `ToolStreamProgress` directly | orchestrator |

Steps 1–4 land in the P3 prelude PR — no user-visible change. Sub-spec B consumes steps 5–6.

---

## §14 Open questions

1. **`tool_call_id` format** — ~~orchestrator currently uses what? Need to inspect before sub-spec B commits a format.~~ **RESOLVED** (verified in `acp_adapter/tools.py::make_tool_call_id`): format is `"tc-{uuid4().hex[:12]}"` — e.g. `"tc-a3b4c5d6e7f8"`. 14-char string, always starts with `"tc-"`. Sub-spec B may treat this as an opaque `str` — no format dependency needed. The `panel_id` derivation `f"tool-{tool_call_id}"` (§2) produces valid CSS id `"tool-tc-a3b4c5d6e7f8"`. OPEN-QUESTION-RESOLVED.
2. **`mcp_reconnect` semantics** — sync dispatch returning `bool` (current draft) vs async `asyncio.Task`. Draft picks sync for simplicity; revisit if MCP bridge is fundamentally async.
3. **Heartbeat opt-in location** — on `ToolSpec` (per tool) vs orchestrator global. Draft picks ToolSpec per tool; sub-spec B owns the field.
4. **Turn boundary for `current_turn_tool_calls`** — ~~what exactly is "current turn" when a turn is still running? Verify overlay (sub-spec E) handles None.~~ **RESOLVED** in §10: in-progress calls return `dur_ms=None`; sub-spec E must render these with a `…` placeholder bar using `elapsed_s` for minimum width. OPEN-QUESTION-RESOLVED.
5. **Back-compat shim lifetime** — when can `LegacyToolBridge` be removed? Proposal: after all P0 adapters migrate to direct emit. Non-blocking for v4 landing.

---

## Sonnet Review — Iter 1

| # | Issue | Disposition |
|---|-------|-------------|
| 1 | `MCPServerRegistered.tools: list[dict]` in `frozen=True` dataclass causes `TypeError` on hash (unhashable mutable field). | FIXED-INLINE — changed to `tuple[dict, ...]`. |
| 2 | `emit()` thread rule: "off-loop, else direct post" was ambiguous and could lead to incorrect detection. | FIXED-INLINE — simplified to always use `call_from_thread` (safe in Textual 8.x on or off loop). |
| 3 | Coalescing cap (§4.2): "100ms cap" and "guaranteed emit on every `total_*` discovery" conflicted when two discoveries arrive within 100ms. | FIXED-INLINE — `total_*` discovery and `last_status` change are now declared bypass events that emit immediately and reset the cap timer. |
| 4 | Pending-event TTL (§2): no `queued_at` timestamp meant TTL clock was unanchored; ambiguous whether clock starts at emit or queue-entry. | FIXED-INLINE — changed `list[Event]` to `list[_PendingEvent]` with `queued_at: float`; drain path checks `time.monotonic() - entry.queued_at > 5.0`. |
| 5 | Back-compat shim (§11): incorrectly named `panel.append_line` / `panel.complete` as the call surface. Actual surface (verified in `cli.py`) is five TUI-level methods. | FIXED-INLINE — §11 rewritten with correct method names from `cli.py`. |
| 6 | `mcp_reconnect` had no thread-safety rule, unlike `retry_last_tool_call` (§7.4). | FIXED-INLINE — thread rule appended to §8. |
| 7 | `current_turn_tool_calls` schema (§10): `start_s` zero-anchor undefined, `dur_ms=None` for in-progress undocumented, `tool_call_id` presence vs master §8.4 example unexplained. | FIXED-INLINE — three schema clarifications added to §10. |
| 8 | Open question §14 Q1: `tool_call_id` format unverified — stated as a blocker for sub-spec B. | OPEN-QUESTION-RESOLVED — verified `"tc-{uuid4().hex[:12]}"` in `acp_adapter/tools.py`. |
| 9 | Open question §14 Q4: `dur_ms=None` contract was only mentioned in open questions, not in the schema definition. | OPEN-QUESTION-RESOLVED — now documented in §10 with sub-spec E guidance. |
| 10 | §13.5 compliance check: no rail, no TurnPhase, no ResultPill, no cross-panel coupling found. | PASS — no v3 anti-patterns detected. |

---

## Sonnet Review — Iter 2

| # | Issue | Disposition |
|---|-------|-------------|
| 1 | §6.1 prose said "Sub-spec B consumes the `tools` **list**" — residual from iter-1 that changed the dataclass to `tuple[dict, ...]` but did not update the §6.1 consumption-site description. Reader would see conflicting terminology (tuple in dataclass, list in prose). | FIXED-INLINE — §6.1 updated to say "tuple" with explicit guidance to call `list(event.tools)` at the consumption site. |
| 2 | §4.2 bypass-event timer reset was named ("cap timer resets on each bypass-event emit") but the reset mechanism was not concretely specified — no guidance on the data structure (`_last_emit_time` dict), no pseudocode. An implementor had to invent the mechanism. | FIXED-INLINE — §4.2 now specifies `_last_emit_time[tool_call_id]` dict pattern with concrete pseudocode showing both the cap-check path and the bypass path. |
| 3 | `_PendingEvent` was referenced throughout §2 (as a type annotation and with attribute `queued_at`) but never formally defined — no dataclass, namedtuple, or equivalent. Implementor would have had to invent the class definition including field types. | FIXED-INLINE — §2 now includes the `_PendingEvent` dataclass definition inline. |
| 4 | §10 shallow-copy guarantee addressed list-resize safety but left dict-value mutability unaddressed. A careful implementor reading sub-spec E could worry whether returned dicts are live references into orchestrator state that the orchestrator could mutate concurrently. | FIXED-INLINE — §10 now explicitly states that dicts are fresh-constructed snapshots and the orchestrator holds no back-reference to them after insertion. |
| 5 | `cwd: str | None = None` on `ToolStart` — `None` is the correct default (unknown/not-applicable). `ToolArgsFinalized` does not need `cwd` (CWD is call-start state, not args-finalization state). §13.5 compliance: no v3 anti-patterns found. | PASS — no changes needed. |

**GATE PASSED — iter 2**
