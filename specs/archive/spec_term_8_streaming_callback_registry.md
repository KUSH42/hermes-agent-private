# tools — TERM-8 Streaming Callback Registry Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TERM-8 (audit `terminal_tool_audit_2026_05_20.md`), MEMORY note "Known limit: concurrent execute_code in one batch collide (single-slot ContextVar; pre-existing for terminal too)."
**Test file:** `tests/tui/test_streaming_callback_registry.py`
**Estimated tests:** ~21

---

## Summary

Replace the single-slot `_streaming_line_callback` `ContextVar` in
`tools/terminal_tool.py:249` with a **per-`tool_call_id` registry**.
The current design assumes a stack-discipline ContextVar (one tool at
a time), but `agent/tool_executor.py:183-190` invokes
`tool_start_callback` for ALL parallel tools sequentially on the
agent thread **before** any worker is dispatched (line 303-308). The
last `set_streaming_callback` wins; every worker's
`contextvars.copy_context()` captures the SAME last-set callback;
all parallel `terminal`/`execute_code` subprocesses' live stdout is
routed to the last block. This spec swaps the ContextVar for a
thread-safe `{tool_call_id: callback}` dict and threads `tool_call_id`
into the consumer sites so each worker resolves its own callback.

---

## TERM-8 — Per-tool-id streaming callback registry

### Problem

`tools/terminal_tool.py:249-274` (ContextVar block at lines 249-274):

```python
_streaming_line_callback: contextvars.ContextVar[
    "Callable[[str], None] | None"
] = contextvars.ContextVar("terminal_streaming_line_callback", default=None)

def set_streaming_callback(cb) -> "contextvars.Token":
    return _streaming_line_callback.set(cb)

def get_streaming_callback():
    return _streaming_line_callback.get(None)
```

`cli.py:12243-12267` (inside `_on_tool_start`):

```python
if function_name in ("terminal", "execute_code"):
    def _cb(line: str, _tid: str = tool_call_id) -> None: ...
    token = _set_cb(_cb)
    self._stream_callback_tokens[tool_call_id] = token
```

`agent/tool_executor.py:183-190` runs all `tool_start_callback` calls
sequentially on the agent thread, then `tool_executor.py:303-308`
dispatches workers. Each worker captures the agent thread's Context
**after** all `set_streaming_callback` calls have completed:

```python
for tc, name, args, ... in parsed_calls:           # line 183
    agent.tool_start_callback(tc.id, name, args)   # set_cb(cb_A), set_cb(cb_B), set_cb(cb_C)

with concurrent.futures.ThreadPoolExecutor(...):   # line 303
    for ...:
        ctx = contextvars.copy_context()           # snapshots cb_C for ALL workers
        executor.submit(ctx.run, _run_tool, ...)
```

Consumers (`tools/terminal_tool.py:2040-2043`,
`tools/code_execution_tool.py:1341-1343`) call
`_streaming_line_callback.get(None)` / `get_streaming_callback()`
inside the worker; all parallel workers receive **cb_C**. Tool A's
subprocess output appends to tool C's block in the TUI body.

Reset order (`_on_tool_complete`) makes it worse: completions arrive
asynchronously; `reset(token_A)` may restore to a stale value because
token_A's "previous" snapshot was `None` (or some earlier tool's
callback). The ContextVar contract assumes nested set/reset; we have
interleaved set/set/set/reset/reset/reset.

This affects every concurrent batch where ≥2 of `{terminal,
execute_code}` co-occur — common case for "run these three
benchmarks in parallel".

### Fix

Introduce a thread-safe registry keyed on `tool_call_id` and thread
the id into both consumers. ContextVar is retained as a **shim** for
backwards compatibility (single-slot fallback for any external
caller that doesn't pass a tool_call_id).

#### 1. New registry module surface (`tools/terminal_tool.py`)

Existing AST gate
`test_no_direct_import_of_streaming_line_callback_outside_terminal_tool`
(in `tests/tui/test_execute_code_live_stream.py:282-340`) continues to
enforce that no module outside `terminal_tool.py` touches the private
`_streaming_line_callback` ContextVar — i.e. the shim is internal-only.

Replace the ContextVar accessors with a registry, keep
ContextVar-based fallback. **All four existing public symbols
(`set_streaming_callback`, `reset_streaming_callback`,
`get_streaming_callback`, and the `_streaming_line_callback`
ContextVar object) remain importable** — internal callers move to
the new id-keyed API; external callers keep working in single-tool
mode.

```python
# tools/terminal_tool.py — replace lines 246-274

import threading

# Per-tool-id registry. Set by cli._on_tool_start at the agent thread,
# read by tool workers (terminal_tool foreground path /
# code_execution_tool reader threads) which know their own tool_call_id.
_streaming_callbacks: dict[str, "Callable[[str], None]"] = {}
_streaming_callbacks_lock = threading.Lock()

def register_streaming_callback(
    tool_call_id: str,
    cb: "Callable[[str], None]",
) -> None:
    """Register a streaming line callback for a specific tool invocation.

    Thread-safe. Replaces any prior callback for the same id (idempotent
    on retry). Pair with ``unregister_streaming_callback(tool_call_id)``
    in tool_complete.
    """
    with _streaming_callbacks_lock:
        _streaming_callbacks[tool_call_id] = cb

def unregister_streaming_callback(tool_call_id: str) -> None:
    """Remove the callback for a tool invocation. Idempotent."""
    with _streaming_callbacks_lock:
        _streaming_callbacks.pop(tool_call_id, None)

def get_streaming_callback_for(
    tool_call_id: str | None,
) -> "Callable[[str], None] | None":
    """Return the registered callback for ``tool_call_id``, or fall back
    to the single-slot ContextVar (backwards-compat for external callers
    that haven't been migrated)."""
    if tool_call_id is not None:
        with _streaming_callbacks_lock:
            cb = _streaming_callbacks.get(tool_call_id)
        if cb is not None:
            return cb
    return _streaming_line_callback.get(None)

# --- Backwards-compat shim (unchanged signature, marked deprecated) ---
_streaming_line_callback: contextvars.ContextVar[
    "Callable[[str], None] | None"
] = contextvars.ContextVar("terminal_streaming_line_callback", default=None)

def set_streaming_callback(cb):
    """DEPRECATED — single-slot, collides under parallel tool calls.
    Prefer register_streaming_callback(tool_call_id, cb)."""
    return _streaming_line_callback.set(cb)

def reset_streaming_callback(token) -> None:
    """DEPRECATED — see set_streaming_callback."""
    _streaming_line_callback.reset(token)

def get_streaming_callback():
    """DEPRECATED — single-slot. Prefer get_streaming_callback_for(id).
    Returns the ContextVar value (unchanged semantics for legacy)."""
    return _streaming_line_callback.get(None)
```

#### 2. cli.py — register by id

`cli.py:12243-12267` becomes:

```python
if function_name in ("terminal", "execute_code"):
    try:
        from tools.terminal_tool import register_streaming_callback as _reg_cb

        def _cb(line: str, _tid: str = tool_call_id) -> None:
            emitted = getattr(self, "_stream_lines_emitted", None)  # cli.py:3097
            if emitted is None:
                emitted = {}
                self._stream_lines_emitted = emitted
            emitted[_tid] = emitted.get(_tid, 0) + 1
            tui.call_from_thread(tui.append_tool_output, _tid, line)
        _reg_cb(tool_call_id, _cb)
        # No token to stash — unregister is by tool_call_id at complete time.
    except Exception:
        logger.exception(
            "Failed to register streaming callback for %s", function_name
        )
```

`cli.py:12298-12306` `_on_tool_complete` block becomes:

```python
if tui is not None and _was_streaming:
    try:
        from tools.terminal_tool import unregister_streaming_callback
        unregister_streaming_callback(tool_call_id)
    except Exception:
        logger.warning(
            "Failed to unregister streaming callback for %s",
            tool_call_id, exc_info=True,
        )
```

The `_stream_callback_tokens` dict on `self` is no longer needed.
Delete:

- its `__init__` initialization,
- the `.pop` in `_on_tool_complete`,
- the read at `cli.py:12288`
  (`_had_output_stream_cb = tool_call_id in self._stream_callback_tokens`)
  — `_had_output_stream_cb` is unused after this and the assignment goes
  with it,
- the stale comment reference at `cli.py:12607`.

Keep `_stream_lines_emitted` (TERM-LIVE) — it's already keyed by
tool_call_id, so it's unaffected.

#### 3. Consumer — `tools/terminal_tool.py` foreground path

The consumer needs to learn its own `tool_call_id`. terminal_tool's
foreground path runs inside `_run_tool` (`agent/tool_executor.py`),
which receives `tc` (ToolCall) with `.id`. Plumb it through:

- `agent/tool_executor.py:_run_tool` — set a **new** ContextVar
  `_current_tool_call_id: ContextVar[str | None]` (already exists
  precedent: `_current_tool_id_var` per MEMORY APV-C). Set it right
  before invoking the tool function, so the function and any thread
  it spawns (via `copy_context`) see its own id, NOT the
  last-registered one.
- `tools/terminal_tool.py:2040-2043` becomes:

```python
# inside terminal_tool.py — _current_tool_call_id and
# get_streaming_callback_for are module-level symbols already in scope
from tools.redact_stream import make_safe_on_line
_on_line = make_safe_on_line(
    get_streaming_callback_for(_current_tool_call_id.get(None))
)
```

The ContextVar `_current_tool_call_id` is **per-worker** (each worker
has its own copied Context from the agent thread, and `_run_tool`
sets it inside that worker's Context before dispatching to the tool
function). This is exactly the propagation discipline that
`copy_context()` already supports.

#### 4. Consumer — `tools/code_execution_tool.py`

`tools/code_execution_tool.py:1341-1343` becomes:

```python
from tools.terminal_tool import (
    _current_tool_call_id,
    get_streaming_callback_for,
)
from tools.redact_stream import make_safe_on_line
_on_line = make_safe_on_line(
    get_streaming_callback_for(_current_tool_call_id.get(None))
)
```

The reader sub-threads (`stdout_reader`, `stderr_reader`) still
capture `_on_line` into a local before spawning — `threading.Thread`
doesn't propagate ContextVars, but `_on_line` is already a plain
callable by then, so the existing ECO-2-LOCAL discipline holds.

#### 5. `_current_tool_call_id` ContextVar — where it's defined

Place it in `tools/terminal_tool.py` next to the registry so the
consumers can import it from one module:

```python
_current_tool_call_id: contextvars.ContextVar[str | None] = \
    contextvars.ContextVar("current_tool_call_id", default=None)
```

`agent/tool_executor.py:_run_tool` (entry point) sets it:

```python
def _run_tool(i, tc, name, args):
    from tools.terminal_tool import _current_tool_call_id
    _current_tool_call_id.set(tc.id)  # token discarded — worker Context is throwaway
    ...
```

The worker Context (`ctx = copy_context()` at line 306) is unique
per submit, so no reset is needed — the Context dies with the worker.

### Behavior table

| Scenario | Pre-fix | Post-fix |
|---|---|---|
| 1 terminal call | Streams to its block | Streams to its block |
| 2 parallel terminal calls | Both stream to last-registered block | Each streams to its own block |
| 2 parallel execute_code calls | Both stream to last-registered block | Each streams to its own block |
| 1 terminal + 1 execute_code parallel | Both stream to whichever was registered last | Each streams to its own block |
| External caller using `set_streaming_callback(cb)` (single-tool mode) | Works (ContextVar) | Still works (compat shim) |
| Retry within a single tool | Suppressed by `_streamed_once` (TERM-4) | Same — registry unaffected |
| Tool exception mid-stream | `_on_tool_complete` resets ContextVar | `unregister_streaming_callback` called; idempotent |

### Tests (~21)

`tests/tui/test_streaming_callback_registry.py`:

- **Registry mechanics (5)**
  - `test_register_and_get_returns_callback`
  - `test_register_two_ids_returns_independent_callbacks`
  - `test_unregister_removes_entry`
  - `test_unregister_unknown_id_is_noop`
  - `test_register_is_thread_safe` — 50 threads each register a
    **unique** `(id, cb)` pair, then concurrently read back. Assert
    every read returns the exact callback for its own id (no
    overwrite, no cross-id leak, no `None` returned for a registered
    id), and final dict size equals the number of registered ids
    before unregistration.
- **Fallback shim (4)**
  - `test_get_for_unknown_id_falls_back_to_contextvar`
  - `test_get_for_none_id_returns_contextvar_value`
  - `test_get_for_none_id_when_contextvar_unset_returns_none` — pins
    the `None → None` (no-op) case explicitly.
  - `test_legacy_set_streaming_callback_still_works`
- **End-to-end collision (4)** — fixture: 2 fake tool_call_ids,
  register cb_A and cb_B, simulate consumer call from worker:
  - `test_consumer_with_tool_id_a_gets_cb_a`
  - `test_consumer_with_tool_id_b_gets_cb_b`
  - `test_workers_in_parallel_each_see_their_own_cb` — uses real
    ThreadPoolExecutor + `copy_context` to mirror tool_executor
  - `test_regression_term_8_parallel_terminal_calls_dont_collide`
    — pinning test, must fail against pre-fix HEAD
- **cli wiring (3)** — `_on_tool_start` / `_on_tool_complete`:
  - `test_on_tool_start_registers_by_id`
  - `test_on_tool_complete_unregisters_by_id`
  - `test_on_tool_complete_idempotent_on_unknown_id`
- **ContextVar plumbing (3)**
  - `test_current_tool_call_id_set_in_run_tool_ast_gate` — AST gate:
    parse `agent/tool_executor.py`, walk for the `_run_tool`
    `FunctionDef`, assert its body contains a `Call` to
    `_current_tool_call_id.set(...)` (i.e. an `Attribute` access
    `_current_tool_call_id.set` invoked as a Call). Static, no runtime
    needed.
  - `test_current_tool_call_id_propagates_via_copy_context`
  - `test_current_tool_call_id_default_none_outside_run_tool`
- **Invariant gates (2)**
  - `test_streaming_line_callback_get_set_reset_confined_to_shim` —
    AST gate: parse `tools/terminal_tool.py`, find every
    `Attribute` access whose value is the `Name`
    `_streaming_line_callback` and whose attr is one of
    `{"get", "set", "reset"}`; assert each such access lies within
    the line range of one of the three shim accessor functions
    (`set_streaming_callback`, `reset_streaming_callback`,
    `get_streaming_callback`) **or** the ContextVar definition site
    itself. Any other in-file reference is a fail. No other module
    references it (existing import-ban gate covers the cross-module
    case).
  - `test_streaming_line_callback_not_referenced_outside_terminal_tool`
    — re-uses the existing
    `test_no_direct_import_of_streaming_line_callback_outside_terminal_tool`
    semantic; this entry is a cross-link, not a new test.

---

## Non-goals

1. **Remote-backend collision.** `_use_streaming` is False for
   docker/ssh/modal (TERM-1 territory). The registry is still
   populated, but completion-blob fallback (TERM-LIVE) is the only
   path producing output. No collision possible.
2. **Sequential reentrance from external callers.** Anyone outside
   this codebase calling `set_streaming_callback(cb)` retains
   single-slot behaviour via the compat shim. Migrating them is
   out of scope.
3. **Background terminal.** `function_args.get("background")` short-
   circuits in `_on_tool_start:12225-12226` before the registry
   write — unchanged.
4. **`_streamed_once` retry semantics (TERM-4).** Already handled
   per-tool inside the foreground path; the registry change doesn't
   touch retry logic.
5. **`make_safe_on_line` wrapping.** Unchanged — still wraps the
   resolved callback at the consumer site. Tests pin that wrapping
   still occurs.
6. **`_stream_lines_emitted` TERM-LIVE counter.** Already keyed by
   `tool_call_id`; unaffected.
7. **PT (non-TUI) mode.** `_hermes_app is None` short-circuit at
   `cli.py:12210-12211` runs before the registry write — unchanged.
8. **Re-entrant tool invocations on the same worker.** Not expected
   for `terminal` / `execute_code` — both are leaf tools that don't
   recurse into the agent, so a single worker never registers two
   callbacks for itself. No re-entrancy handling is required.
9. **Compat shim removal.** Keep the shim (no risk, single function);
   deprecate in docstring; no external repos depend on this. Removal
   is not in scope for this spec.

---

## Implementation order

1. Add `_current_tool_call_id` ContextVar + `_run_tool` set — no
   behavioural change yet; enables the registry to work.
2. Add registry (`register_/unregister_/get_streaming_callback_for`)
   alongside the existing ContextVar accessors. Compat shim retained.
3. Migrate `cli._on_tool_start` to `register_streaming_callback`.
4. Migrate `cli._on_tool_complete` to `unregister_streaming_callback`.
5. Migrate `terminal_tool` foreground consumer (line 2040-2043).
6. Migrate `code_execution_tool` consumer (line 1341-1343).
7. Drop `_stream_callback_tokens` field + init in cli.py, **and** the
   read at `cli.py:12288` (`_had_output_stream_cb = tool_call_id in
   self._stream_callback_tokens`) plus the stale comment reference at
   `cli.py:12607`.
8. Run targeted tests + invariant gates.

Each step is independently revertable except 3↔4 (must land
together) and 5↔6 (consumer migration should follow registry
landing).

---

## Test file layout

```python
# tests/tui/test_streaming_callback_registry.py

class TestRegistryMechanics: ...        # 5 tests
class TestFallbackShim: ...             # 4 tests
class TestEndToEndCollision: ...        # 4 tests (incl. TERM-8 regression)
class TestCliWiring: ...                # 3 tests
class TestCurrentToolCallIdContextVar:  # 3 tests (incl. AST gate)
class TestInvariantGates: ...           # 2 tests (incl. shim-confinement AST gate)
# Total: 21 tests
```

All tests use targeted mocks (`types.SimpleNamespace` for the CLI
instance, real `ThreadPoolExecutor` for the parallel collision test).
No full app runs.

---

## Resolved questions

1. **`_current_tool_call_id` lives in `tools/terminal_tool.py`** alongside
   the existing `_streaming_line_callback` shim ContextVar. Rationale:
   it's the smallest blast radius; existing consumers already import
   from this module. Refactor to a dedicated module if a third tool
   surfaces the same need.
