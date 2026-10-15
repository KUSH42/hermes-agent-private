# cli — terminal completion-blob fallback for non-streaming backends (TERM-LIVE) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TERM-1 (non-local terminal backends show empty TUI body — `_use_streaming` is False AND no completion-blob fallback exists)
**Test file:** `tests/tui/test_term_completion_fallback.py`
**Estimated tests:** 5

---

## Summary

`tools/terminal_tool.py` only takes the `execute_streaming` path when
`env_type == "local"` AND `env` has `execute_streaming`
(terminal_tool.py:2041–2045). For docker, ssh, modal, singularity,
and any local env missing the method, the tool falls back to
`env.execute(command, ...)` and returns a JSON blob — but cli.py's
completion path has NO `elif function_name == "terminal"` branch
that populates `_result_lines` from that blob (the SEARCH/WEB branch
at cli.py:12532 excludes terminal because terminal is `ToolCategory.SHELL`).
Result: TUI body is empty for every non-local terminal call. Same
regression class ECO-1 closed for execute_code.

Fix: add a `elif function_name == "terminal"` branch in cli.py's
completion-path result-lines computation that parses the JSON blob
when `_had_output_stream_cb` is False (no live stream fired). Mirror
the helper pattern from `_parse_execute_code_result`.

---

## TERM-1 — terminal body empty on non-streaming backends

### Problem

`tools/terminal_tool.py:2041–2045`:

```python
_on_line = _streaming_line_callback.get(None)
_use_streaming = (
    _on_line is not None
    and env_type == "local"
    and hasattr(env, "execute_streaming")
)
```

When any condition is False, `env.execute(...)` is used and the result
is serialised as `json.dumps({"output": ..., "exit_code": ..., "error":
...})` (lines 2141–2151). cli.py's completion-path SEARCH/WEB branch
(line 12532) gates on `_cat in (_TC.SEARCH, _TC.WEB, _TC.MCP, _TC.UNKNOWN)`
— terminal is `_TC.SHELL`, so it's excluded. The execute_code branch
post-ECO-2 is a `pass`. No other branch populates `_result_lines` for
terminal. `close_streaming_tool_block(result_lines=None, ...)`
appends nothing, and the StreamingToolBlock's body stays empty.

### Fix

**Edit 1** — new pure helper `_parse_terminal_result` near
`_parse_execute_code_result` in `cli.py`:

```python
def _parse_terminal_result(raw: str) -> "list[str] | None":
    """Parse a terminal tool result blob into body lines.

    Strips the optional guardrail warn/halt suffix, decodes the JSON,
    concatenates ``output`` and ``error``, and returns ``splitlines()``
    of the result — or ``None`` when the combined body is empty or the
    payload is malformed.

    Pure (no I/O, no globals). Used by the cli.py completion-path
    elif branch for terminal when the live stream did not fire.
    """
    import json as _json
    from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE
    try:
        payload = _GUARDRAIL_SUFFIX_RE.sub("", raw)
        data = _json.loads(payload)
    except Exception:
        # Caller logs; helper stays pure and silent (mirrors
        # _parse_execute_code_result at cli.py:519).
        return None
    output = (data.get("output") or "").rstrip()
    error = (data.get("error") or "").rstrip()
    combined = output + ("\n" + error if error else "")
    if not combined.strip():
        return None
    return combined.splitlines()
```

**Edit 2** — add a per-tool stream-line counter so we can detect
whether the live stream *actually fired*, not just whether the
callback was *registered*. `_had_output_stream_cb` cannot serve as
the gate: terminal always registers the callback at cli.py:12213
regardless of backend, so `not _had_output_stream_cb` is False on
docker/ssh/modal/singularity (where the body is in fact empty). We
need a real "stream fired" signal.

**Edit 2a** — at cli.py:3063 (init of `_stream_callback_tokens`),
add a parallel counter:

```python
self._stream_callback_tokens: dict[str, object] = {}
# TERM-1: per-tool count of stream callback invocations. Used by
# _on_tool_complete to distinguish "callback registered but never
# fired" (non-local terminal backends → need blob fallback) from
# "callback fired live" (local backend → body already rendered).
self._stream_lines_emitted: "dict[str, int]" = {}
```

**Edit 2b** — at cli.py:12217, instrument the lambda to bump the
counter on each line:

```python
# was:
token = _set_cb(
    lambda line, _tid=tool_call_id: tui.call_from_thread(
        tui.append_tool_output, _tid, line
    )
)

# becomes:
def _cb(line: str, _tid: str = tool_call_id) -> None:
    self._stream_lines_emitted[_tid] = (
        self._stream_lines_emitted.get(_tid, 0) + 1
    )
    tui.call_from_thread(tui.append_tool_output, _tid, line)
token = _set_cb(_cb)
```

**Edit 2c** — at cli.py:12244, derive a `_stream_fired_live` flag
and clean up the counter alongside the token:

```python
_had_output_stream_cb = tool_call_id in self._stream_callback_tokens
_stream_fired_live = self._stream_lines_emitted.pop(tool_call_id, 0) > 0
```

**Edit 2d** — add the terminal branch in `_on_tool_complete` next to
the execute_code branch (around cli.py:12535):

```python
elif function_name == "terminal" and isinstance(function_result, str):
    # TERM-1: live stream fires only for local backends with
    # execute_streaming (tools/terminal_tool.py:2041). Non-local
    # backends (docker/ssh/modal/singularity) register the callback
    # but it never fires — fall back to parsing the JSON blob so the
    # TUI body renders. We gate on `_stream_fired_live` (real fire),
    # NOT `_had_output_stream_cb` (registration), because every
    # terminal call registers.
    if not _stream_fired_live:
        _parsed = _parse_terminal_result(function_result)
        if _parsed is None and function_result.strip():
            logger.warning(
                "terminal result parse failed for %s", tool_call_id,
            )
        _result_lines = _parsed
    # When _stream_fired_live is True the live stream already covered
    # the body; _result_lines stays None.
```

**Edit 3** — extend the preamble comment at cli.py:12520 (do NOT
overwrite — preserve the SEARCH/WEB/MCP/UNKNOWN rationale):

```python
# For tools whose streaming callback never fires per-line
# (SEARCH/WEB/MCP/UNKNOWN) the result arrives as a single blob,
# so compute result lines before closing. (execute_code now
# streams live via _streaming_line_callback; the elif branch
# below is a no-op.)
# TERM-1: terminal also has an elif branch — its callback always
# registers but only fires for local backends; non-local backends
# return a blob that the branch parses via _parse_terminal_result.
```

### Behavior table

| Backend / fire state | pre-spec TUI body | post-spec TUI body |
|---|---|---|
| local, stream fired (≥1 line) | live stream (unchanged) | live stream (unchanged) |
| local, stream fired 0 lines (empty output) | empty | blob fallback (likely empty too — consistent with LLM view) |
| docker/ssh/modal/singularity (callback registered, fired 0 lines) | empty | output + error from blob, parsed at completion |
| local missing `execute_streaming` (test stub) | empty | blob fallback |
| callback registration faulted (rare) | empty | blob fallback |
| headless (`tui is None`) | branch never reached (no streaming block opened) | unchanged |

### Tests (5)

1. `test_parse_terminal_result_parses_output` —
   `_parse_terminal_result(json.dumps({"output": "hello\nworld",
   "exit_code": 0})) == ["hello", "world"]`.

2. `test_parse_terminal_result_concats_output_and_error` —
   `output="a", error="b" → ["a", "b"]`.

3. `test_parse_terminal_result_strips_guardrail_suffix` — mirrors
   ECO-1's analogous test for execute_code's helper.

4. `test_regression_term_1_terminal_branch_routes_blob_when_stream_did_not_fire` —
   AST gate over cli.py. Walk the `FunctionDef` named
   `_on_tool_complete`; locate an `If`/`elif` whose `test` compares
   `function_name` to `Constant("terminal")` (exact match — NOT
   `"execute_code"`); assert its body contains an `If` whose `test`
   is `UnaryOp(Not, Name("_stream_fired_live"))` AND a `Call` to
   `_parse_terminal_result(function_result)` inside that `If`. Scope
   the search to `_on_tool_complete`'s body so the existing
   `execute_code` branch cannot satisfy a too-loose query.

5. `test_regression_term_1_blob_renders_in_terminal_block` —
   block-level test mirroring ECO-1's Test 9 (which used
   `_mount_nonprose_block`). Mount a `StreamingToolBlock` (terminal
   uses the generic streaming block) via either
   `output.current_message._mount_nonprose_block(StreamingToolBlock(...))`
   or `tui.mount_tool_block("output", display_lines, plain, ...,
   "terminal")` — whichever the existing tests use; pass a simulated
   `function_result` blob through the close path with the counter
   left at 0 (no live fire); assert the body renders the parsed lines.

### Non-goals

1. **Adding live streaming to non-local backends** (ssh, docker,
   modal, singularity). Each needs its own transport-level work; out
   of scope. TERM-1 only adds the blob fallback so the body isn't
   silently empty.

2. **Routing terminal through `_parse_execute_code_result`** instead
   of a new helper. The two payload shapes differ —
   execute_code's blob has `stderr` separate from `error`, terminal
   has them merged — and unifying would require schema work in
   either tool. Keep them as parallel helpers; cleanup is cheap.

3. **Pre-existing bare `except Exception: pass`** at the outer try
   (cli.py:12544). Already noted as debt in ECO-1 Non-goals.

---

## Implementation order

1. Edit 1: helper.
2. Edit 2: branch + Edit 3: comment.
3. Tests (5).
4. Targeted run: new file + `test_execute_code_output_render.py` (to
   ensure ECO-1 gates still pass) + `test_tool_call_state_machine.py` +
   `test_tool_call_lifecycle_regression.py` + `test_invariants.py`.

---

## Test file layout

```python
# tests/tui/test_term_completion_fallback.py

class TestHelperBehavior:        # 3 tests (1, 2, 3)
class TestSourcePins:            # 1 test  (4)
class TestRegressionTerm1Block:  # 1 test  (5)
# Total: 5 tests
```
