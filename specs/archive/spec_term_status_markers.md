# tools — terminal status-marker live streaming (TERM-MARKERS) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TERM-3 (timeout / interrupted / truncation markers appended to the JSON blob but never streamed live; TUI body misses them)
**Test file:** `tests/tui/test_term_status_markers.py`
**Estimated tests:** 6

---

## Summary

`tools/terminal_tool.py` and `tools/environments/local.py` inject
status messages directly into the `output` field of the final result
dict:

- `local.py:653` — `"\n[Command interrupted]"` appended when
  interrupt fired.
- `local.py:664` — `"\n[Command timed out after {N}s]"` appended on
  deadline.
- `terminal_tool.py:2122–2126` — head/tail truncation notice
  injected into output when length > `MAX_OUTPUT_CHARS`.
- `terminal_tool.py:2061–2065` — when the env raises a "timeout"
  exception, the tool returns immediately with `"error": f"Command
  timed out after {N} seconds"` and never reaches the streaming
  return path; no marker reaches the live stream.

None of these reach `_streaming_line_callback`. The TUI body shows
whatever live lines were streamed up to the abort point and then
stops — no banner explaining why. After TERM-LIVE lands, non-local
backends fall back to the blob and the user sees the markers in body
text; but local-streaming users see nothing.

Fix: route the same markers through the captured `on_line` callback
at the moment they would have been appended to `output`.

---

## TERM-3 — Status markers don't reach the live stream

### Problem

Three sites need to emit markers live:

**Site A** (`local.py:649–657`) — interrupted:

```python
if is_interrupted():
    self._kill_process(proc)
    reader.join(timeout=2)
    result = {
        "output": "".join(output_chunks) + "\n[Command interrupted]",
        "returncode": 130,
    }
```

**Site B** (`local.py:658–668`) — deadline timeout:

```python
if time.monotonic() > deadline:
    self._kill_process(proc)
    reader.join(timeout=2)
    partial = "".join(output_chunks)
    result = {
        "output": partial + f"\n[Command timed out after {effective_timeout}s]",
        "returncode": 124,
    }
```

**Site C** (`terminal_tool.py:2061–2065`) — env-raised timeout:

```python
if "timeout" in error_str:
    return json.dumps({
        "output": "",
        "exit_code": 124,
        "error": f"Command timed out after {effective_timeout} seconds"
    }, ensure_ascii=False)
```

**Site D** (`terminal_tool.py:2118–2126`) — truncation notice
synthesised post-execute (already-completed run, so no live-stream
window; documented as a Non-goal but considered for completeness).

### Fix

**Step 1** — `tools/environments/local.py:execute_streaming` accepts
the on_line callback and so can emit markers itself. Modify Sites A
and B to invoke `on_line` when set:

```python
# Site A (interrupted) — was:
if is_interrupted():
    self._kill_process(proc)
    reader.join(timeout=2)
    result = {
        "output": "".join(output_chunks) + "\n[Command interrupted]",
        "returncode": 130,
    }
    self._update_cwd(result)
    return result

# becomes:
if is_interrupted():
    self._kill_process(proc)
    reader.join(timeout=2)
    if on_line is not None:
        try:
            on_line("[Command interrupted]")
        except Exception:
            # Marker emit is best-effort; the JSON-blob path still
            # carries the same string for the LLM.
            # Uses module-level `logger` already defined at local.py:20.
            logger.warning(
                "execute_streaming interrupted marker stream raised",
                exc_info=True,
            )
    result = {
        "output": "".join(output_chunks) + "\n[Command interrupted]",
        "returncode": 130,
    }
    self._update_cwd(result)
    return result
```

Site B (deadline timeout) — same shape, marker
`f"[Command timed out after {effective_timeout}s]"`. Use module-level
`logger` (already at local.py:20), not an inline `import logging`.

**Step 2** — `tools/terminal_tool.py:2061–2065` Site C is in the
outer foreground path; the callback is in scope as `_on_line` (set
at line 2040). Add a marker emit before the early return:

```python
# was:
if "timeout" in error_str:
    return json.dumps({
        "output": "",
        "exit_code": 124,
        "error": f"Command timed out after {effective_timeout} seconds"
    }, ensure_ascii=False)

# becomes:
if "timeout" in error_str:
    if _on_line is not None:
        try:
            _on_line(f"⏰ Command timed out after {effective_timeout} seconds")
        except Exception:
            logger.warning(
                "terminal_tool env-timeout marker stream raised",
                exc_info=True,
            )
    return json.dumps({
        "output": "",
        "exit_code": 124,
        "error": f"Command timed out after {effective_timeout} seconds"
    }, ensure_ascii=False)
```

(The `⏰` prefix mirrors the execute_code timeout marker for visual
consistency in the TUI.)

**Step 3** — `tools/terminal_tool.py:2118–2126` Site D (truncation):
the live stream has already finished by the time output is truncated
post-execute. Emit the marker at the end of the foreground path
just before the final JSON return:

```python
# after line 2126 (post-truncation):
if _on_line is not None and "[OUTPUT TRUNCATED" in output:
    try:
        # Reuse the same truncated_notice string but strip the
        # surrounding \n\n padding so it renders as a single line.
        _on_line(truncated_notice.strip())
    except Exception:
        logger.warning(
            "terminal_tool truncation marker stream raised",
            exc_info=True,
        )
```

Note: `truncated_notice` is local to the `if` arm that synthesises
it. Hoist to function scope (init `truncated_notice = ""` before
line 2118) so the marker emit below sees it.

### Behavior table

| Scenario | pre-spec TUI body | post-spec TUI body |
|---|---|---|
| script runs to completion | live lines | live lines |
| interrupt during exec | live lines so far, then silence | live lines + `"[Command interrupted]"` |
| deadline timeout during exec | live lines so far, then silence | live lines + `"[Command timed out after Ns]"` |
| env raises timeout (Site C) | empty body, just error chrome | `"⏰ Command timed out after N seconds"` |
| output > MAX_OUTPUT_CHARS | live lines (full); no notice | live lines + truncation notice at end |

### Tests (6)

1. `test_execute_streaming_streams_interrupted_marker` — patch
   `is_interrupted` to return True after the first chunk; run
   `LocalEnvironment.execute_streaming` (or its smallest mock-able
   subset) with a recording `on_line`; assert recorder receives
   `"[Command interrupted]"` after the streamed lines.

2. `test_execute_streaming_streams_deadline_timeout_marker` —
   mirror Test 1 for the deadline-timeout branch.

3. `test_terminal_tool_streams_env_timeout_marker` — patch
   `env.execute_streaming` to raise an exception whose `str(e)`
   contains `"timeout"`; assert the captured `_on_line` recorder
   receives `"⏰ Command timed out after N seconds"`.

4. `test_terminal_tool_streams_truncation_marker_when_output_oversized` —
   patch `get_max_bytes` to return 100; feed a 500-byte output;
   assert the recorder receives the truncation notice after the
   live-streamed content. **Patch target:** the import is local to
   the function body (`from tools.tool_output_limits import
   get_max_bytes`); patch `tools.tool_output_limits.get_max_bytes`,
   not `tools.terminal_tool.get_max_bytes` (no such module binding).
   **Setup:** register `_on_line` through
   `_streaming_line_callback.set(recorder)` so the foreground path
   reaches the truncation arm with a live callback.

5. `test_no_marker_streamed_when_callback_is_none` — same setup as
   tests 1–4 but with `_on_line=None`; assert no exception and the
   JSON blob path still produces the marker in `output`/`error`.

6. `test_regression_term_3_status_markers_streamed_in_order` —
   integration-style: assert that for an interrupted run, the
   recorder's final entry is `"[Command interrupted]"` (markers
   arrive AFTER the last real line, not interleaved with it).

### Invariant baseline

No change. Both files (`local.py`, `terminal_tool.py`) are outside
`_TUI_ROOT`. New `except Exception:` blocks use `logger.warning(...,
exc_info=True)` per project rule.

---

## Non-goals

1. **Streaming for non-local backends.** ssh/docker/modal don't have
   live transport (their `execute` returns blobs). After TERM-LIVE
   lands the markers will appear in the body via blob-fallback. No
   separate work needed here.

2. **Cross-pipe ordering** of stderr markers vs stdout lines.
   Pre-existing concern (terminal_tool merges stderr→stdout most
   places; markers are stdout-side). Out of scope.

3. **Reusing the execute_code `_stream_status_marker` helper.**
   Marker strings differ (`⏰ Script timed out` vs `[Command timed
   out after Ns]`); the two tools have separate UX conventions
   already. Don't unify until a future cleanup decides on one form.

---

## Implementation order

1. Site A (local.py interrupted) + Test 1.
2. Site B (local.py deadline) + Test 2.
3. Site C (terminal_tool env-timeout) + Test 3.
4. Site D (terminal_tool truncation) + Test 4.
5. Tests 5 + 6.
6. Targeted regression.

---

## Test file layout

```python
# tests/tui/test_term_status_markers.py

class TestLocalStreamingMarkers:    # 2 tests (1, 2)
class TestTerminalToolMarkers:      # 2 tests (3, 4)
class TestNoCallbackPath:           # 1 test  (5)
class TestRegressionTerm3:          # 1 test  (6)
# Total: 6 tests
```
