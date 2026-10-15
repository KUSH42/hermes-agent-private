# Subagent Event TUI Routing Spec (B)

**Status:** IMPLEMENTED
**Date:** 2026-05-16 (impl 2026-05-17, commits 34ed12528 + fd07fdb14 on feat/textual-migration)
**Branch base:** `feat/textual-migration`
**Depends on:** Spec A (SAEV-1..3)
**Test file:** `tests/tui/test_subagent_event_routing.py`
**Estimated tests:** 14

---

## Summary

Wire `cli.py:_on_tool_progress` to forward `subagent.*` events to a new method `ToolRenderingService.handle_subagent_event`. Spec B is the dispatch layer only — it routes events to a stub. Spec C fills in the stub body.

The current handler at `cli.py:11211–11307` accepts only `tool.started` / `tool.completed`; every `subagent.*` event silently falls off the bottom.

`cli.py` is **not** inside the ILCFT-1 widened scope (`tests/tui/test_invariants.py:5071` scopes `sessions/`, `app.py`, `media/`, `session_manager.py`). The existing handler already uses raw `tui.call_from_thread(...)` (e.g. `cli.py:11338`). Spec B matches that pattern — no `safe_call_from_thread` wrapper required for invariant compliance. The thread-safety contract is identical to the existing tool.started/tool.completed dispatch.

---

## SAER-1 — Add subagent event dispatch in `_on_tool_progress`

### Problem

`cli.py:11211–11307` ignores every event whose `event_type` starts with `subagent.`. Per Spec A's "Appendix — full set of `subagent.*` events emitted" the 11 events are: `subagent.spawn_requested` (`delegate_tool.py:1144`), `subagent.start`, `subagent.complete`, `subagent.thinking` (legacy retained), `subagent.reasoning_open`, `subagent.reasoning_delta`, `subagent.reasoning_close`, `subagent.tool`, `subagent.tool_complete`, `subagent.progress`, `subagent_progress` (legacy underscore form from grandchild relay).

### Fix

Insert dispatch immediately after the docstring of `_on_tool_progress`, **before** the `if event_type == "tool.completed":` branch on line 11226. Voice-mode logic at line 11295 is skipped because the function `return`s after dispatch.

```python
SUBAGENT_EVENTS = frozenset({
    "subagent.spawn_requested",
    "subagent.start", "subagent.complete",
    "subagent.thinking",
    "subagent.reasoning_open", "subagent.reasoning_delta", "subagent.reasoning_close",
    "subagent.tool", "subagent.tool_complete",
    "subagent.progress", "subagent_progress",
})
if event_type in SUBAGENT_EVENTS:
    tui = _hermes_app
    if tui is None:
        return  # PT mode: no nested rendering
    svc = getattr(tui, "_svc_tools", None)
    if svc is None:
        return
    # Defensive copy of kwargs so service mutation cannot leak back to caller frame.
    payload = dict(kwargs)
    try:
        tui.call_from_thread(
            svc.handle_subagent_event,
            event_type,
            function_name,   # passed positionally as tool_name on the service
            preview,
            function_args,   # may be None — service handles
            payload,
        )
    except RuntimeError as exc:
        # App is shutting down — Textual App.call_from_thread raises
        # RuntimeError("App is not running") when _loop is None.
        # This is the only expected RuntimeError here; log and swallow.
        logger.debug("Subagent dispatch dropped during shutdown: %s", exc)
    return
```

`function_name` becomes `tool_name` at the service boundary (the service is tool-agnostic). `function_args` may be `None`; the service tolerates it. `payload` is positional `dict` to match SAER-2 stub signature.

### Behavior table (full enumeration)

| event_type                 | `_hermes_app` | `_svc_tools` | dispatch                                    |
|----------------------------|---------------|--------------|---------------------------------------------|
| `subagent.spawn_requested` | not None      | not None     | service called via `call_from_thread`       |
| `subagent.start`           | not None      | not None     | service called via `call_from_thread`       |
| `subagent.complete`        | not None      | not None     | service called via `call_from_thread`       |
| `subagent.thinking`        | not None      | not None     | service called via `call_from_thread`       |
| `subagent.reasoning_open`  | not None      | not None     | service called via `call_from_thread`       |
| `subagent.reasoning_delta` | not None      | not None     | service called via `call_from_thread`       |
| `subagent.reasoning_close` | not None      | not None     | service called via `call_from_thread`       |
| `subagent.tool`            | not None      | not None     | service called via `call_from_thread`       |
| `subagent.tool_complete`   | not None      | not None     | service called via `call_from_thread`       |
| `subagent.progress`        | not None      | not None     | service called via `call_from_thread`       |
| `subagent_progress`        | not None      | not None     | service called via `call_from_thread`       |
| any `subagent.*`           | None          | —            | return silently (PT mode)                   |
| any `subagent.*`           | not None      | None         | return silently (TUI mid-init)              |
| `tool.started`             | any           | any          | existing branch unchanged                   |
| `tool.completed`           | any           | any          | existing branch unchanged                   |

### Tests (12) — in `tests/tui/test_subagent_event_routing.py::TestSAER1CliDispatch`

Stub shape: `_FakeApp` is a `SimpleNamespace` exposing `call_from_thread=Mock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))` (executes synchronously so the service mock receives the call), plus `_svc_tools=Mock()`.

For `test_function_args_is_passed_by_reference`, the service mock mutates the `function_args` dict (which IS passed by reference through `**` unpacking on the receiving side but is the same object on the caller side):
```python
caller_args = {"file": "/tmp/x"}
mock_svc.handle_subagent_event.side_effect = (
    lambda et, tn, p, fa, kw: fa is not None and fa.update({"injected": True})
)
cli._on_tool_progress("subagent.tool", "read_file", None, caller_args, tool_call_id="tc1")
# After dispatch, caller_args is intentionally mutable — this test documents
# the contract (no defensive copy on function_args). If a future change adds
# a defensive copy, this test flags it.
assert caller_args.get("injected") is True
```
The pass-2 test (`test_payload_is_defensive_copy`) was removed: Python's `**kwargs` already creates a fresh dict at the call boundary, so the previous test asserted a guarantee Python already gives — it could never fail meaningfully.

- `test_subagent_start_routed_to_service` — assert `svc.handle_subagent_event` called once with `event_type="subagent.start"` and all kwargs.
- `test_each_subagent_event_routes` — parametrised over all 11 event names (including `subagent.spawn_requested`); each fires once.
- `test_dispatch_uses_call_from_thread` — assert `call_from_thread` invoked, not direct service call.
- `test_no_tui_returns_silently` — `_hermes_app=None`; no exception, no AttributeError.
- `test_no_service_returns_silently` — `_svc_tools=None`; no exception.
- `test_existing_tool_started_unchanged` — `tool.started` still updates spinner text.
- `test_existing_tool_completed_unchanged` — `tool.completed` in `"all"` mode still produces scrollback line.
- `test_kwargs_propagated_verbatim` — kwargs `{tool_call_id="abc", model="opus", subagent_id="s1"}` reach service.
- `test_function_args_none_safe` — `function_args=None` does not raise.
- `test_function_args_is_passed_by_reference` — documents the no-defensive-copy contract on `function_args` (see test code above).
- `test_runtime_error_during_shutdown_swallowed` — `call_from_thread` raises `RuntimeError`; no propagation; one debug log line.
- `test_voice_beep_not_played_for_subagent_events` — `_voice_mode=True`; `subagent.tool` dispatched; voice beep thread NOT started.


---

## SAER-2 — Stub `handle_subagent_event` in `ToolRenderingService`

### Problem

Spec B needs a single entry point on the service so Spec C can replace its body without re-touching cli.py.

### Fix

In `hermes_cli/tui/services/tools.py`, inside `ToolRenderingService` (alongside `open_reasoning` etc.):

```python
def handle_subagent_event(
    self,
    event_type: str,
    tool_name: str | None,
    preview: str | None,
    args: dict | None,
    kwargs: dict,
) -> None:
    """Entry point for subagent.* events relayed from delegate_tool.

    Spec B stub — logs and returns. Spec C dispatches to nested rendering.
    Must wrap dispatch body in try/except + ``logger.exception`` once Spec C
    fills it in (per CLAUDE.md fail-loud rule).
    """
    logger.debug("subagent event (stub): %s tool=%s subagent_id=%s",
                 event_type, tool_name, kwargs.get("subagent_id"))
```

Also extend `ToolRenderingService.__init__` to initialise dict state that Spec C will use (so Spec C's init patch becomes purely a documentation step — the actual fields exist from Spec B):

```python
# In __init__, alongside existing self._subagent_panels = {}:
self._nested_child_panels_by_tool_call_id: dict[str, Any] = {}
```

(`self._subagent_panels` already exists at `services/tools.py:249`; only the new dict is added.)

### Tests (2) — in `tests/tui/test_subagent_event_routing.py::TestSAER2ServiceStub`

- `test_handle_subagent_event_signature` — method present, accepts `(event_type, tool_name, preview, args, kwargs)`.
- `test_handle_subagent_event_safe_on_minimal_args` — `event_type="subagent.start", tool_name=None, preview=None, args=None, kwargs={}`; no exception; one debug log line.

---

## Implementation order

1. **SAER-2** — service stub + init field (so cli.py import resolves).
2. **SAER-1** — cli.py dispatch.

Single PR.

---

## Test file layout

```python
# tests/tui/test_subagent_event_routing.py
class TestSAER1CliDispatch:   ...   # 12 tests
class TestSAER2ServiceStub:   ...   # 2 tests
# Total: 14 tests
```

No real Textual app run. `_FakeApp` is a `SimpleNamespace` with `call_from_thread` set to a `Mock` whose `side_effect` invokes the callable synchronously. `_svc_tools` is `Mock()`.
