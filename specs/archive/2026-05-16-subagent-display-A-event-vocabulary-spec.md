# Delegate Tool — Subagent Event Vocabulary Spec (A)

**Status:** IMPLEMENTED
**Date:** 2026-05-16 (impl 2026-05-17, worktree `spec-a-subagent-events`)
**Branch base:** `feat/textual-migration`
**Addresses:** Child agent reasoning / tool calls not shown in TUI (`tools/delegate_tool.py:797` drops `TASK_TOOL_COMPLETED`; `run_agent.py` `tool_progress_callback` sites do not thread `tool_call_id` / `error_kind`).
**Test files:** `tests/test_delegate_subagent_events.py`, `tests/test_run_agent_tool_callback_kwargs.py`
**Estimated tests:** 13

---

## Summary

Expand the event vocabulary emitted by `_build_child_progress_callback` and the kwargs emitted by `AIAgent.tool_progress_callback` so a downstream consumer (CLI / TUI / gateway) has enough information to reconstruct the child's full activity tree:

- Per-tool start + complete with correlated `tool_call_id`.
- Reasoning open / delta / close span events (alongside retained legacy `subagent.thinking` for gateway/ACP backward compat).
- `error_kind` on completion sites.

The child's final response text is **not** emitted as a new event — the existing `subagent.complete` already carries a `summary` field (`tools/delegate_tool.py:1761`). Spec C consumes it from there.

Consumers (cli.py, TUI service, gateway, ACP) are not changed in Spec A.

---

## SAEV-1 — Relay `subagent.tool_complete` upstream

### Problem

`tools/delegate_tool.py:797–798`:

```python
if event == DelegateEvent.TASK_TOOL_COMPLETED:
    return
```

Child tool completions are dropped at the relay layer. Downstream cannot mark a nested tool block as COMPLETED, attach a duration, or surface `is_error` / `error_kind`.

### Fix

Replace the early `return` with a forward-relay. The replacement must forward `**kwargs` verbatim so all completion fields (`is_error`, `duration`, `error_kind`, `tool_call_id` after SAEV-2) reach `parent_cb`.

```python
if event == DelegateEvent.TASK_TOOL_COMPLETED:
    _close_reasoning_span_if_open()  # SAEV-3 helper — flush any open reasoning first
    _relay("subagent.tool_complete", tool_name, preview, args, **kwargs)
    return
```

Note `**kwargs` (not the cleaned-up subset). `_relay` already injects identity kwargs (`subagent_id`, `parent_id`, `depth`, …) via `_identity_kwargs()`; caller kwargs win on conflict because `payload.update(kwargs)` runs after identity injection (already true at line 745).

### Behavior table

| Incoming child event                                          | Old behavior | New behavior                                          |
|---------------------------------------------------------------|--------------|-------------------------------------------------------|
| `tool.completed` (legacy str)                                 | dropped      | relayed as `subagent.tool_complete`                   |
| `delegate.tool_completed`                                     | dropped      | relayed as `subagent.tool_complete`                   |
| `DelegateEvent.TASK_TOOL_COMPLETED` (enum)                    | dropped      | relayed as `subagent.tool_complete`                   |
| above + open reasoning span                                   | dropped      | reasoning_close relayed first, then tool_complete     |

(Behavior table row for "THINKING, subagent.complete" appears in SAEV-3 below — kept there because it owns the reasoning-span semantics.)

### Tests (4) — in `tests/test_delegate_subagent_events.py::TestSAEV1ToolComplete`

- `test_tool_complete_relayed_legacy_string` — child emits `("tool.completed", "x", None, None, is_error=False, duration=1.2)`; assert `parent_cb` called once with `event_type="subagent.tool_complete"`.
- `test_tool_complete_relayed_enum` — same with `DelegateEvent.TASK_TOOL_COMPLETED`.
- `test_tool_complete_forwards_all_kwargs` — kwargs `is_error=True, duration=1.2, error_kind="EACCES", tool_call_id="abc"` all appear in `parent_cb`'s call kwargs verbatim.
- `test_tool_complete_no_relay_when_parent_cb_absent` — `parent_cb=None, spinner=Mock()`; emit completion; assert `spinner.print_above` NOT called (no spinner side-effect for completion today) AND no exception.

---

## SAEV-2 — Thread `tool_call_id` and `error_kind` through `tool_progress_callback`

### Problem

Four sites in `run_agent.py` emit `tool.started` / `tool.completed` without `tool_call_id`. Verified by inspection 2026-05-17:

| Site (line) | Event           | Currently emits                                                                  | Missing kwargs                            |
|-------------|-----------------|----------------------------------------------------------------------------------|-------------------------------------------|
| 11139       | `tool.started`  | `tool_progress_callback("tool.started", name, preview, args)`                    | `tool_call_id=tc.id`                      |
| 11363       | `tool.completed`| `tool_progress_callback("tool.completed", function_name, None, None, duration=, is_error=)` | `tool_call_id=`, `error_kind=`     |
| 11548       | `tool.started`  | `tool_progress_callback("tool.started", function_name, preview, function_args)`  | `tool_call_id=tool_call.id`               |
| 11813       | `tool.completed`| `tool_progress_callback("tool.completed", function_name, None, None, duration=, is_error=)` | `tool_call_id=`, `error_kind=`     |

Without `tool_call_id`, SAEV-1's tool-complete cannot be correlated with a prior tool-start at the consumer (Spec C indexes nested ChildPanels by `tool_call_id`). Without `error_kind`, error glyphs in `SubAgentPanel` headers cannot render.

### Fix

At each of the four sites, append the missing kwargs. For the `tc.id` / `tool_call.id` variable name, match the local in scope at the site (verified by reading enclosing block).

```python
# 11139 (inside `for tc, name, args, ... in parsed_calls:`)
self.tool_progress_callback("tool.started", name, preview, args, tool_call_id=tc.id)

# 11363 (inside the per-call completion path; need to thread tc.id down)
self.tool_progress_callback(
    "tool.completed", function_name, None, None,
    duration=tool_duration, is_error=is_error,
    tool_call_id=tc.id,
    error_kind=_classify_error_kind(function_result) if is_error else None,
)

# 11548 (sequential path; `tool_call.id` in scope)
self.tool_progress_callback("tool.started", function_name, preview, function_args, tool_call_id=tool_call.id)

# 11813 (sequential completion)
self.tool_progress_callback(
    "tool.completed", function_name, None, None,
    duration=tool_duration, is_error=_is_error_result,
    tool_call_id=tool_call.id,
    error_kind=_classify_error_kind(function_result) if _is_error_result else None,
)
```

`_classify_error_kind` — a new helper defined at module scope in `run_agent.py` near other error-classification utilities. **There is no existing `classify_tool_error` to delegate to** (`agent/error_classifier.py` only exposes `classify_api_error`); the helper is self-contained:

```python
import re as _re

# Ordered from most specific to most general; first match wins.
_TOOL_ERROR_KIND_PATTERNS: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    ("ENOENT",  _re.compile(r"\b(no such file|enoent|file not found)\b", _re.I)),
    ("EACCES",  _re.compile(r"\b(permission denied|eacces|not permitted)\b", _re.I)),
    ("ENOTDIR", _re.compile(r"\b(not a directory|enotdir)\b", _re.I)),
    ("EINVAL",  _re.compile(r"\b(invalid argument|einval|invalid input)\b", _re.I)),
    ("TIMEOUT", _re.compile(r"\b(timed?\s*out|timeout|deadline exceeded)\b", _re.I)),
)

def _classify_error_kind(result_text: str | None) -> str | None:
    """Heuristic classifier for tool error text → error_kind taxonomy in concept v3.7.

    Returns None when no pattern matches. The taxonomy is intentionally small:
    five values matching the `error_kind` field consumed by tool block headers
    (see concept.md § "Error recovery contract"). Heuristic by design — exact
    classification belongs in the tool result schema, not a regex.
    """
    if not result_text:
        return None
    for kind, pattern in _TOOL_ERROR_KIND_PATTERNS:
        if pattern.search(result_text):
            return kind
    return None
```

Note: the taxonomy values are already used by `body_renderers/` and `SubAgentPanel`'s `error_glyph` (see `tool_result_parse.py`). The helper is heuristic; tools that already produce structured error_kind in their result schema do not depend on it.

### Tests (4) — in `tests/test_run_agent_tool_callback_kwargs.py`

- `test_started_emits_tool_call_id_parsed_path` — parsed/concurrent path (site 11139). Mock `tool_progress_callback`, drive a tool call. Assert kwargs contain `tool_call_id`.
- `test_completed_emits_tool_call_id_and_error_kind_parsed_path` — site 11363. Force an error; assert `tool_call_id` and `error_kind` in kwargs.
- `test_started_emits_tool_call_id_sequential_path` — site 11548.
- `test_completed_emits_tool_call_id_and_error_kind_sequential_path` — site 11813.

Test fixtures use the existing `_FakeTransport` stub used elsewhere in `tests/test_run_agent_*` (one tool call cycle, mocked tool result string).

---

## SAEV-3 — Reasoning span vocabulary with dual-emit for backward compat

### Problem

Child reasoning currently arrives as a single batched event (`reasoning.available` or `_thinking`). For Spec C the TUI needs an open/delta/close envelope so reasoning is visually scoped to a span inside `SubAgentPanel` body. The existing event name `subagent.thinking` is asserted by `tests/agent/test_subagent_progress.py:160` (`assert parent_cb.call_args.args[0] == "subagent.thinking"`); replacing it would break that regression test. The gateway (`tui_gateway/server.py:1566`) forwards every `subagent.*` event generically via a `startswith` branch — both new and legacy events flow through unchanged. SAEV-3 dual-emits to preserve the regression test without expanding behaviour beyond what the gateway already passes through.

### Fix

In `_build_child_progress_callback`, add closure state at top:

```python
_reasoning_open = [False]  # list-of-one for closure mutation; False = no open span

def _close_reasoning_span_if_open() -> None:
    """If a reasoning span is open, relay close and flip flag back to False."""
    if _reasoning_open[0]:
        _reasoning_open[0] = False
        _relay("subagent.reasoning_close")
```

Replace the `TASK_THINKING` branch (currently lines 786–795) with:

```python
if event == DelegateEvent.TASK_THINKING:
    text = preview or tool_name or ""
    # 1. Backward-compat: emit legacy single-shot event AND new delta envelope.
    #    External gateway/ACP consumers continue to receive `subagent.thinking`.
    _relay("subagent.thinking", preview=text)
    # 2. Spinner side-effect: preserve existing per-delta print behaviour to
    #    avoid a CLI UX regression. Span gating applies only to the relay path.
    if spinner:
        short = (text[:55] + "...") if len(text) > 55 else text
        try:
            spinner.print_above(f' {prefix}├─ 💭 "{short}"')
        except Exception as e:
            logger.debug("Spinner print_above failed: %s", e)
    # 3. Open span on first delta of run; emit delta unconditionally.
    if not _reasoning_open[0]:
        _reasoning_open[0] = True
        _relay("subagent.reasoning_open")
    _relay("subagent.reasoning_delta", preview=text)
    return
```

Call `_close_reasoning_span_if_open()` at the top of every non-reasoning branch in `_callback`:

- `subagent.complete` (line 768) — flushes any in-flight span before terminal event
- `TASK_PROGRESS` (line 800)
- `TASK_TOOL_STARTED` body (after enum normalization at line 779, before the `_tool_count` increment at line 822)
- `TASK_TOOL_COMPLETED` (already added in SAEV-1)

Not added on `subagent.start` — that event is the first relayed for a child, no span can be open (verified by tracing: `subagent.start` is emitted at `delegate_tool.py:1446` before the child agent runs, so no `TASK_THINKING` precedes it).

`_close_reasoning_span_if_open()` flips the flag back to False, so a subsequent `TASK_THINKING` after a tool span re-opens cleanly.

### Behavior table

| Event sequence                                            | Relayed sequence                                                                                   |
|-----------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| THINKING                                                  | thinking, reasoning_open, reasoning_delta                                                          |
| THINKING × 3                                              | (thinking, ro, rd) → (thinking, rd) → (thinking, rd)                                              |
| THINKING, TOOL_STARTED                                    | thinking, ro, rd, reasoning_close, then tool_start relay                                           |
| THINKING, TOOL_STARTED, THINKING                          | thinking, ro, rd, rc, tool_start, thinking, ro, rd  (span re-opens)                                |
| THINKING, subagent.complete                               | thinking, ro, rd, rc, then complete                                                                |
| TOOL_STARTED only (no reasoning)                          | tool_start                                                                                         |
| THINKING with parent_cb=None, spinner=Mock                | spinner.print_above once; no relays (_relay short-circuits at line 742 when parent_cb is None)     |

### Tests (5) — in `tests/test_delegate_subagent_events.py::TestSAEV3Reasoning`

`parent_cb` call signature (verified): `parent_cb(event_type, tool_name=None, preview=text, args=None, **payload)`. Tests assert via `parent_cb.call_args_list` and extract `event_type` from `call.args[0]`, `preview` from `call.kwargs["preview"]` (or `call.args[2]` depending on how `_relay` invokes).

- `test_reasoning_open_fires_once_per_span` — three consecutive THINKING → exactly one `event_type=="subagent.reasoning_open"`, three `"subagent.reasoning_delta"`, no `"subagent.reasoning_close"`.
- `test_reasoning_close_on_tool_start_then_reopen_on_next_thinking` — THINKING, TOOL_STARTED, THINKING → relays include `reasoning_close` between tool_start and the second `reasoning_open`.
- `test_reasoning_close_on_subagent_complete` — THINKING then `subagent.complete` → final relay sequence ends `reasoning_close, subagent.complete`.
- `test_legacy_thinking_still_emitted` — single THINKING → exactly one `parent_cb` call has `args[0] == "subagent.thinking"` (gateway backward compat). Assert via filter on `parent_cb.call_args_list`.
- `test_spinner_prints_per_delta` — three consecutive THINKING with `spinner=Mock()` → `spinner.print_above` called exactly three times (per-delta behaviour preserved; span gating applies only to relay path).

---

## Implementation order

1. **SAEV-2** — emit `tool_call_id`/`error_kind` at the four `run_agent.py` sites.
2. **SAEV-1** — relay `subagent.tool_complete`; relies on SAEV-2 for `tool_call_id` field.
3. **SAEV-3** — reasoning span vocabulary + legacy dual-emit.

SAEV-1 and SAEV-2 should land in a single PR — SAEV-1's `test_tool_complete_forwards_all_kwargs` requires SAEV-2's kwargs to be present. SAEV-3 may ship in the same or separate PR.

---

## Test file layout

```python
# tests/test_delegate_subagent_events.py
class TestSAEV1ToolComplete:  ...   # 4 tests
class TestSAEV3Reasoning:     ...   # 5 tests
# Subtotal: 9 tests

# tests/test_run_agent_tool_callback_kwargs.py
class TestSAEV2CallerKwargs:  ...   # 4 tests
# Subtotal: 4 tests
```

Total = 13 tests. Mocks: `_FakeTransport` (existing `tests/test_run_agent_*` fixture), `MagicMock()` for `parent_cb`, plain `Mock()` for spinner. No real subagent spawn.

Backward-compat verified by inspection 2026-05-17: `tui_gateway/server.py:1566` uses a generic `event_type.startswith("subagent.")` branch to forward every subagent event; new `reasoning_*` and `tool_complete` events flow through without code change. The legacy `subagent.thinking` event is dual-emitted solely to satisfy `tests/agent/test_subagent_progress.py:160`.

---

## Appendix — full set of `subagent.*` events emitted (post-Spec A)

For cross-spec reference by Specs B and C. **Bold** = added by Spec A; the rest are pre-existing relays in `tools/delegate_tool.py`.

| Event                           | Source line                       | Carries                                          |
|---------------------------------|-----------------------------------|--------------------------------------------------|
| `subagent.spawn_requested`      | `delegate_tool.py:1144`           | `preview=goal`                                   |
| `subagent.start`                | `delegate_tool.py:765, 1446`      | `preview=goal_label`, identity kwargs            |
| **`subagent.thinking`** (legacy)| SAEV-3                            | `preview=text`                                   |
| **`subagent.reasoning_open`**   | SAEV-3                            | identity kwargs only                             |
| **`subagent.reasoning_delta`**  | SAEV-3                            | `preview=text`                                   |
| **`subagent.reasoning_close`**  | SAEV-3                            | identity kwargs only                             |
| `subagent.tool`                 | `delegate_tool.py:842`            | `tool_name`, `preview`, `args`, `tool_call_id`   |
| **`subagent.tool_complete`**    | SAEV-1                            | as above plus `is_error`, `duration`, `error_kind` |
| `subagent.progress`             | `delegate_tool.py:846, 853`       | `preview=batched summary`                        |
| `subagent_progress`             | `delegate_tool.py:816`            | grandchild relay (legacy underscore form)        |
| `subagent.complete`             | `delegate_tool.py:769, 1536, 1786, 1798` | `summary`, `status`, `duration_seconds`, …  |

Spec B's SUBAGENT_EVENTS frozenset must include every event in this table.

---

## Notes on dropped SAEV-4

A previous revision included SAEV-4 ("`subagent.response_text` event"). Dropped because `tools/delegate_tool.py:1761` already includes `summary` (capped 500 chars) in `complete_kwargs` passed to `subagent.complete`. Spec C SANR-4 consumes `kwargs["summary"]` directly. If the 500-char cap becomes a UX problem, raise the cap at line 1761 — not a vocabulary expansion.
