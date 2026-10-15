# Approval — Denial Retry Policy Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** APV-D § Out-of-scope — after a user denies a tool, the agent often immediately re-attempts the same call (or a near-identical call), forcing the user to deny repeatedly. No reasoning is produced to explain the agent's interpretation of the denial.
**Test file:** `tests/tui/test_denial_retry_policy.py`
**Estimated tests:** ~16

---

## Summary

Denial is a user signal, not a tool failure. Today the agent treats a
denied tool the same as a failed tool: it sees an error result and
retries. This spec adds a denial-aware retry suppression at the agent
loop boundary:

1. Denied tool calls carry a `[DENIED_BY_USER]` sentinel prefix in
   the tool-result content string.
2. The agent loop suppresses re-issuing a tool call whose `(name, args
   fingerprint)` was denied within the last N turns (default N=3).
3. When suppression fires, a synthetic tool-result is injected:
   `"[SUPPRESSED] User denied '<tool>' earlier. Try a different approach."`
   No TUI reasoning channel is used — the message appears in the
   model's context as tool feedback.

This is a behavioural policy at the agent control plane, not a TUI
surface. The TUI side is just the denial-marker plumbing (see
`spec_apv_denied_marker.md`) which this spec depends on.

---

## DRP-1 — Denial signal via synthetic tool-result content

### Problem

There is no field in the tool-result content distinguishing denial from
error. Both surface as text content returned from `handle_function_call`
(in `model_tools.py`). The agent loop appends these as
`{"role": "tool", "name": ..., "content": ..., "tool_call_id": ...}`
dicts to the messages list (see `run_agent.py:11079-11083`).

### Fix

No new dataclass field is needed. The denial signal is carried as a
**sentinel prefix** in the tool-result content string:

```
"[DENIED_BY_USER] User denied this tool call."
```

When `_write_approval_callback` (cli.py:12536) returns `"deny"`, the
terminal_tool layer already returns a tool-result string to the agent.
Thread a `deny_marker=True` kwarg through that path so the returned
content string is prepended with `[DENIED_BY_USER]`. DRP-3 checks
for this prefix in the result before dispatching.

### Tests (4)

- `test_denial_content_has_denied_prefix`
- `test_denial_callback_injects_denied_prefix`
- `test_normal_failure_leaves_no_denied_prefix`
- `test_allow_result_has_no_denied_prefix`

---

## DRP-2 — Per-session denied call cache on AIAgent

### Problem

No structure tracks which tool calls were denied in recent turns.
Note: `OrchestratorState` does not exist in this codebase. The
`AIAgent` class (`run_agent.py:1130`) is the correct owner.

### Fix

Add to `AIAgent.__init__`:
```python
self._recent_denials: deque[tuple[str, str, int]] = deque(maxlen=self._denial_window * 8)
self._suppressed_forever: set[tuple[str, str]] = set()
```

`_denial_window` defaults to 3 (from config `agent.denial_window`).
`args_fingerprint` = `sha1(json.dumps(args, sort_keys=True).encode())[:16]`
using `hashlib.sha1` (appropriate for session-local deduplication, not security).

Also add:
```python
self._suppression_counts: dict[tuple[str, str], int] = {}
```
Tracks consecutive suppression count per `(name, fingerprint)`. Reset
to 0 when the model calls a different tool; incremented each time the
same `(name, fingerprint)` is suppressed consecutively.

`is_recently_denied(name, args, current_turn) -> bool` on `AIAgent`:
checks if `(name, fingerprint)` in `_suppressed_forever` OR
(`(name, fingerprint)` matches any entry in `_recent_denials`
AND `current_turn - entry_turn <= _denial_window`).

### Tests (5)

- `test_recent_denials_appends_on_deny`
- `test_recent_denials_fingerprint_normalizes_arg_order`
- `test_is_recently_denied_within_window`
- `test_is_recently_denied_outside_window`
- `test_recent_denials_deque_bounded`

---

## DRP-3 — Agent loop suppression + reasoning gate

### Problem

Agent loop in `agent/loop.py` (verify path) calls tools without
consulting denial history.

### Fix

Before dispatching any tool call (inside `_execute_tool_calls_sequential`
and `_execute_tool_calls_concurrent` at `run_agent.py:11484` / `11066`):

1. Call `self.is_recently_denied(name, args, current_turn)`.
2. If true: increment `_suppression_counts[(name, fingerprint)]` by 1,
   then inject a **synthetic tool-result dict** directly into the
   messages list (no dispatch, no TUI reasoning channel):
   ```python
   {"role": "tool", "name": name, "tool_call_id": call_id,
    "content": f"[SUPPRESSED] User denied '{name}' earlier. Try a different approach."}
   ```
   Do NOT call `_stream_reasoning_delta` (TUI-only method; agent code
   must not cross that boundary). The synthetic content appears in the
   model's context as tool feedback.
3. After **2 consecutive suppressions** (tracked in `_suppression_counts`):
   add `(name, fingerprint)` to `_suppressed_forever` so the next call
   passes through (dispatched normally, gets real tool error). Remove
   from `_recent_denials` deque so `is_recently_denied` returns False.
   This prevents infinite suppression loops — the real error gives the
   model new signal to change approach.

### Tests (5)

- `test_recently_denied_call_suppressed`
- `test_suppression_injects_synthetic_result_content`
- `test_suppression_injects_synthetic_failure`
- `test_two_consecutive_suppressions_then_passthrough`
- `test_normal_call_not_suppressed`

---

## DRP-4 — User config: `denial_window`

### Problem

Hardcoded N=3 may not fit all users.

### Fix

Add `agent.denial_window: int = 3` to the agent config section in
`hermes_cli/config.py:DEFAULT_CONFIG["agent"]` (same section as
`max_turns`, `gateway_timeout`). Read in `AIAgent.__init__` via:
```python
self._denial_window = max(0, cfg.get("agent", {}).get("denial_window", 3))
```
0 = disabled (suppression skipped). Negative = clamp to 0 with
`_log.warning` call.

### Tests (2)

- `test_denial_window_default_3`
- `test_denial_window_zero_disables_suppression`

---

## Out of scope

- Cross-session denial memory. Denials clear when the session does.
- Denial reason from user (free-text "why denied"). UI cost is high;
  reasoning-line approach already gives the model a signal.
- Fuzzy fingerprinting (similar args denied → near-identical
  suppressed). Exact-match only; let the model reason about variation.
- DRP integration with `spec_apv_denied_marker.md`'s TUI surface —
  separate spec, separate PR.

---

## Implementation order

1. DRP-1 first — data plumbing.
2. DRP-2 — state structure, no behaviour change yet.
3. DRP-3 — visible behaviour change.
4. DRP-4 — config knob.

---

## Dependencies

- `spec_apv_denied_marker.md` (APV-DM-1) provides the denial signal on
  the TUI side; this spec is the agent-side consumer. DRP can land
  independently if `_write_approval_callback` is wired to set
  `denial_reason` even without the TUI marker.
