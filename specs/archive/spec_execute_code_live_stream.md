# tools + cli — execute_code live per-line streaming (ECO-2-LOCAL) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** ECO-2-LOCAL (live per-line stdout/stderr streaming for local `execute_code`, parity with `terminal`). Remote-backend live streaming is explicitly excluded — see Non-goals.
**Test file:** `tests/tui/test_execute_code_live_stream.py` (+ targeted edits to `tests/tui/test_execute_code_output_render.py` for the ECO-1 AST gate flip)
**Estimated tests:** 13

---

## Summary

After ECO-1, `execute_code` stdout reaches the TUI body only at completion
(via the JSON blob parser in `_on_tool_complete`). This spec restores
parity with `terminal`: stdout and stderr lines appear incrementally in
the `ExecuteCodeBlock` `OutputSection` as the script runs, not after exit.

Four sites:

1. `tools/terminal_tool.py` exposes a public
   `get_streaming_callback()` helper. New cross-module consumers
   (`code_execution_tool.py`) import via that public name instead of
   the private `_streaming_line_callback` ContextVar.
2. `tools/code_execution_tool.py:_drain_head_tail` (stdout) and the
   sibling `_drain` (stderr) are modified to read line-by-line (with the
   existing chunk buffer wrapping a line splitter) and invoke the
   captured callback per complete line, while keeping the existing
   head/tail byte buffering for the final JSON blob.
3. Status-marker lines (timeout `⏰`, interrupted, truncation notice)
   are pushed through the same callback after status determination, so
   the user sees them in the TUI without the completion branch needing
   to re-append.
4. `cli.py` re-adds `"execute_code"` to the `set_streaming_callback`
   registration tuple that ECO-1 narrowed, and the completion branch
   becomes: `_result_lines = None` (the live stream covered
   everything). The ECO-1 helper call path is dropped from the TUI
   branch; the headless path was already short-circuited earlier
   (`_was_streaming = False` when `tui is None` because
   `_active_stream_tool_ids.add` runs only in TUI mode at cli.py:12197,
   so the elif is never reached in headless and no "headless fallback"
   exists to preserve).

The remote backend (`_execute_remote`) is intentionally not modified;
its file-RPC transport has no live channel, and adding one is a
protocol-level change deferred to a separate ECO-3 spec.

---

## ECO-2-LOCAL-A — Line-buffered stdout reader with live callback

### Problem

`tools/code_execution_tool.py:1203` `_drain_head_tail` reads 4096-byte
chunks straight into head/tail byte buffers with no invocation of
`_streaming_line_callback.get(None)`. The TUI gets the finalized blob
only via `cli.py:_on_tool_complete`'s blob parser.

### Fix

**Step 1 — public callback accessor (tools/terminal_tool.py).**

Add a public helper next to the existing `set_streaming_callback` /
`reset_streaming_callback` pair (terminal_tool.py:254/261):

```python
def get_streaming_callback() -> "Callable[[str], None] | None":
    """Return the currently registered streaming line callback, or None.

    Callers in worker threads should call this from the thread that
    inherits the ContextVar (the tool worker thread), capture the
    return value into a local, then pass that local into reader
    sub-threads — `threading.Thread` does NOT propagate ContextVars.
    """
    return _streaming_line_callback.get(None)
```

The private `_streaming_line_callback` symbol stays private — cross-
module access goes through this accessor.

**Step 2 — `_drain_head_tail` line-callback wiring (tools/code_execution_tool.py:1203).**

Wrap the chunk reader with a line-splitter that fires the callback
once per complete line while still accumulating head/tail byte
buffers. Buffer incomplete trailing fragments across chunk boundaries.

```python
def _drain_head_tail(pipe, head_chunks, tail_chunks, head_bytes, tail_bytes,
                    total_ref, on_line=None):
    """Drain stdout keeping both head and tail data.

    When ``on_line`` is provided, also invoke it per complete line
    (stripped trailing newline) as the data arrives. Partial trailing
    lines are buffered across chunk boundaries and flushed when a
    newline arrives or at EOF.
    """
    head_collected = 0
    from collections import deque  # preserved: existing function-local import
    tail_buf = deque()
    tail_collected = 0
    line_buf = bytearray()  # incomplete trailing fragment between chunks
    try:
        while True:
            data = pipe.read(4096)
            if not data:
                break
            total_ref[0] += len(data)

            # Live-line callback path (parallel to byte buffering — must
            # not interfere with it).
            if on_line is not None:
                line_buf.extend(data)
                while True:
                    nl = line_buf.find(b"\n")
                    if nl < 0:
                        break
                    line_bytes = bytes(line_buf[:nl])
                    del line_buf[: nl + 1]
                    try:
                        on_line(line_bytes.decode("utf-8", errors="replace"))
                    except Exception:
                        # Callback faults must not break the byte drain.
                        # Use warning (not debug): a broken callback
                        # silently drops every line, which is too quiet.
                        logger.warning(
                            "execute_code on_line callback raised",
                            exc_info=True,
                        )

            # Existing head/tail buffering (unchanged).
            if head_collected < head_bytes:
                keep = min(len(data), head_bytes - head_collected)
                head_chunks.append(data[:keep])
                head_collected += keep
                data = data[keep:]
                if not data:
                    continue
            tail_buf.append(data)
            tail_collected += len(data)
            while tail_collected > tail_bytes and tail_buf:
                oldest = tail_buf.popleft()
                tail_collected -= len(oldest)
    except (ValueError, OSError):
        # Pre-existing: pipe closed or invalid; pass-through.
        # No log: this fires on normal subprocess teardown.
        pass

    # EOF: flush any trailing partial line through the callback.
    # Use debug here: EOF flush of a partial line happens on
    # well-behaved processes that don't emit a trailing newline; it is
    # not an error condition.
    if on_line is not None and line_buf:
        try:
            on_line(bytes(line_buf).decode("utf-8", errors="replace"))
        except Exception:
            logger.debug(
                "execute_code on_line EOF flush raised", exc_info=True,
            )

    tail_chunks.extend(tail_buf)
```

**Step 3 — reader thread wiring (line 1238).**

```python
# was:
stdout_reader = threading.Thread(
    target=_drain_head_tail,
    args=(proc.stdout, stdout_head_chunks, stdout_tail_chunks,
          _STDOUT_HEAD_BYTES, _STDOUT_TAIL_BYTES, stdout_total_bytes),
    daemon=True
)

# becomes:
from tools.terminal_tool import get_streaming_callback
_on_line = get_streaming_callback()
stdout_reader = threading.Thread(
    target=_drain_head_tail,
    args=(proc.stdout, stdout_head_chunks, stdout_tail_chunks,
          _STDOUT_HEAD_BYTES, _STDOUT_TAIL_BYTES, stdout_total_bytes),
    kwargs={"on_line": _on_line},
    daemon=True,
)
```

### Threading note

`get_streaming_callback()` is invoked inside the execute_code worker
thread. The callback ContextVar was set by `_on_tool_start` at
`cli.py:12209` *before* `agent/tool_executor.py:307` does
`ctx = contextvars.copy_context(); executor.submit(ctx.run, _run_tool, ...)`,
so the worker thread inherits the value. The reader thread is then
spawned via plain `threading.Thread`, which does **not** propagate
ContextVars — that is why we capture into the local `_on_line` and
pass it as a `kwargs` argument instead of re-reading the ContextVar
from inside the reader.

The captured callable itself (a `lambda line: tui.call_from_thread(
tui.append_tool_output, _tid, line)`) is thread-safe; Textual's
`call_from_thread` is the documented multi-thread entry to the
event loop.

### Tests (4)

1. `test_drain_head_tail_invokes_on_line_per_complete_line` — feed a
   stub pipe (`io.BytesIO`) returning `b"a\nb\nc\n"` in one read; call
   with a recording `on_line`; assert it received `["a", "b", "c"]`
   and head_chunks + tail_chunks bytes recombine to `b"a\nb\nc\n"`.

2. `test_drain_head_tail_buffers_partial_line_across_chunks` — use a
   stub pipe whose `.read(n)` returns one queued chunk per call
   (`b"hel"` then `b"lo\nworld\n"` then `b""`). Assert `on_line`
   received `["hello", "world"]`.

3. `test_drain_head_tail_flushes_trailing_partial_line_on_eof` — stub
   pipe streams `b"complete\nincomplete"` then EOF. Assert `on_line`
   received `["complete", "incomplete"]`.

4. `test_drain_head_tail_on_line_none_bytes_identical_to_callback_path` —
   feed the same stub-pipe content twice: once with `on_line=None`,
   once with a recording callback. Assert the head/tail byte buffers
   are byte-for-byte identical between the two runs. Pins that adding
   `on_line` does not perturb the byte-buffering path.

   **Sub-case:** also assert identity in the mid-chunk head-fill +
   tail-spill case (`head_bytes=3`, `tail_bytes=10`,
   data=`b"a\nb\nc\n"` (6 bytes) → forces the `data = data[keep:]`
   branch in the new `_drain_head_tail` to run alongside the callback
   path). Callback must still receive `["a", "b", "c"]` and the
   head+tail recombine to the original 6 bytes. This catches any
   future refactor that accidentally consumes `data` in the callback
   path before the byte buffer sees it.

---

## ECO-2-LOCAL-B — Mirror live streaming for stderr

### Problem

`tools/code_execution_tool.py:1190` `_drain` (stderr reader) also
chunks bytes without firing the callback. After ECO-2-A, stdout
streams live but Python tracebacks appear only at completion via the
JSON blob — UX asymmetry.

### Fix

Add an `on_line` parameter to `_drain` mirroring the `_drain_head_tail`
pattern (line splitting + EOF flush + per-line callback). Wire it in
the stderr reader thread spawn using the same captured `_on_line` value.

```python
def _drain(pipe, chunks, max_bytes, on_line=None):
    """Drain pipe bytes into ``chunks`` up to ``max_bytes``.

    When ``on_line`` is provided, also invoke it per complete line
    (mirrors _drain_head_tail's line-callback behavior).
    """
    total = 0
    line_buf = bytearray()
    try:
        while True:
            data = pipe.read(4096)
            if not data:
                break
            if on_line is not None:
                line_buf.extend(data)
                while True:
                    nl = line_buf.find(b"\n")
                    if nl < 0:
                        break
                    line_bytes = bytes(line_buf[:nl])
                    del line_buf[: nl + 1]
                    try:
                        on_line(line_bytes.decode("utf-8", errors="replace"))
                    except Exception:
                        logger.warning(
                            "execute_code stderr on_line raised", exc_info=True,
                        )
            if total < max_bytes:
                keep = max_bytes - total
                chunks.append(data[:keep])
            total += len(data)
    except (ValueError, OSError) as e:
        logger.debug("Error reading process output: %s", e, exc_info=True)
    if on_line is not None and line_buf:
        try:
            on_line(bytes(line_buf).decode("utf-8", errors="replace"))
        except Exception:
            logger.debug(
                "execute_code stderr EOF flush raised", exc_info=True,
            )
```

Wiring (line 1244):

```python
stderr_reader = threading.Thread(
    target=_drain,
    args=(proc.stderr, stderr_chunks, MAX_STDERR_BYTES),
    kwargs={"on_line": _on_line},
    daemon=True,
)
```

### Behavior note: stderr labeling and interleaving

Both pipes stream through the same callback without a "stderr:"
prefix. This matches `terminal` (which merges stderr→stdout at the
subprocess level via `stderr=STDOUT` in most call sites) and avoids
extending the `_streaming_line_callback` signature.

Inter-pipe ordering is best-effort. Each reader thread submits via
`tui.call_from_thread(...)`, which enqueues onto the Textual event
loop; relative ordering between stdout-thread and stderr-thread
submissions is **not** guaranteed under contention. A traceback
(stderr) followed by a `print` (stdout) in the script may appear in
the TUI as `print` first, then traceback. This is the same risk a
multi-thread reader has anywhere — terminal_tool sidesteps it by
merging streams at subprocess level, but execute_code intentionally
keeps stdout/stderr separate so the LLM-bound JSON blob preserves
the distinction. Accepting the TUI-side ordering risk avoids reverting
that design.

### Tests (2)

5. `test_drain_invokes_on_line_per_complete_line_for_stderr` — stub
   stderr pipe with `b"err1\nerr2\n"`; assert `on_line` receives
   `["err1", "err2"]` AND `chunks` contains the bytes (callback must
   not consume the data from byte buffering).

6. `test_drain_on_line_none_bytes_identical_to_callback_path` —
   pipe stub with content; assert chunks identical between
   `on_line=None` and recording-callback runs. Mirrors Test 4 for the
   stderr drain.

---

## ECO-2-LOCAL-C — Stream status-marker lines

### Problem

After ECO-2-A+B, real stdout/stderr lines stream live. But status
markers (timeout `⏰`, interrupted) and the head/tail truncation
notice are appended to `result["output"]` post-reader-join at
`tools/code_execution_tool.py:1283–1289` and `1323–1346`. They never
reach the live callback, so the TUI body misses them unless the
completion path re-appends `output` (which would duplicate the
already-streamed real lines).

### Fix

Push the markers through the same captured `_on_line` callback before
serialising the JSON. The callback is no-op if not registered.

Insert after the head/tail truncation notice computation
(around line 1289, immediately after `stdout_text` is assembled):

```python
# ECO-2-LOCAL-C: surface the head/tail truncation notice via the
# live stream so the TUI body matches the LLM-visible blob.
if _on_line is not None and total_stdout > MAX_STDOUT_BYTES and stdout_tail:
    try:
        _on_line(truncated_notice.strip())
    except Exception:
        logger.warning(
            "execute_code marker stream (truncation) raised", exc_info=True,
        )
```

Insert after status branch (around line 1346, just before
`return json.dumps(result, ensure_ascii=False)`):

```python
# ECO-2-LOCAL-C: surface terminal status markers via the live stream.
if _on_line is not None:
    if status == "timeout":
        try:
            _on_line(f"⏰ {timeout_msg}")
        except Exception:
            logger.warning(
                "execute_code marker stream (timeout) raised", exc_info=True,
            )
    elif status == "interrupted":
        try:
            _on_line("[execution interrupted — user sent a new message]")
        except Exception:
            logger.warning(
                "execute_code marker stream (interrupted) raised", exc_info=True,
            )
```

The `--- stderr ---` separator that the JSON-blob path injects at
line 1345 is **not** streamed. Rationale: in the JSON blob, stderr is
appended as a contiguous block after stdout, so the separator is
informative. In live mode stderr is interleaved with stdout (see
ECO-2-LOCAL-B), so a trailing `--- stderr ---` after the script
finishes would be a confusing label with no following content.
Existing stderr lines are surfaced live via ECO-2-LOCAL-B; the
separator is a JSON-blob layout convention only.

### Tests (1)

Test 7 (and the two split-out sub-tests 7a, 7b) drive the two
extracted helpers directly with list recorders. Parametrise as three
distinct test functions for clarity per CLAUDE.md Rule 9 (one intent
per test):

7. `test_stream_status_marker_emits_timeout_marker` — call
   `_stream_status_marker(recorder.append, "timeout", "Script timed
   out after 1s and was killed.")`; assert recorder ==
   `["⏰ Script timed out after 1s and was killed."]`.

7a. `test_stream_status_marker_emits_interrupted_marker` — call
   with `status="interrupted"`; assert recorder ==
   `["[execution interrupted — user sent a new message]"]`.

7c. `test_stream_status_marker_emits_exit_code_marker` — call with
   `status="error", exit_code=2`; assert recorder ==
   `["[exited with code 2]"]`. Also call with
   `status="error", exit_code=0`; assert no emit (sanity guard
   against false-positive markers).

7b. `test_stream_truncation_marker_emits_notice_when_provided` —
   call `_stream_truncation_marker(recorder.append, "...
   [OUTPUT TRUNCATED - 100 chars omitted out of 60_100 total] ...")`;
   assert recorder receives the stripped notice. Then call with
   `truncated_notice=""`; assert no-op.

Real-subprocess timeout testing is intentionally avoided: it requires
sandbox prerequisites (`check_sandbox_requirements()` at
`tools/code_execution_tool.py:144`), adds 1–3s wall time per test,
and risks flake on loaded CI. The split helpers keep tests as pure
function calls.

Estimated-tests count updates: the original Test 7 split into 7 +
7a + 7b + 7c yields **13 tests total**, not 10. Test file layout
below reflects this.

   Two small helpers extracted (one per concern, no skip-arm anti-pattern):

```python
def _stream_truncation_marker(on_line, truncated_notice):
    """Emit the head/tail truncation notice through the live callback.
    No-op when on_line is None or notice is empty."""
    if on_line is None or not truncated_notice:
        return
    try:
        on_line(truncated_notice.strip())
    except Exception:
        logger.warning(
            "execute_code marker stream (truncation) raised", exc_info=True,
        )


def _stream_status_marker(on_line, status, timeout_msg, exit_code=0):
    """Emit terminal-status markers (timeout / interrupted / non-zero
    exit) through the live callback. No-op when on_line is None or
    status has no marker."""
    if on_line is None:
        return
    if status == "timeout":
        try:
            on_line(f"⏰ {timeout_msg}")
        except Exception:
            logger.warning(
                "execute_code marker stream (timeout) raised", exc_info=True,
            )
    elif status == "interrupted":
        try:
            on_line("[execution interrupted — user sent a new message]")
        except Exception:
            logger.warning(
                "execute_code marker stream (interrupted) raised", exc_info=True,
            )
    elif status == "error" and exit_code != 0:
        # When the JSON blob path also emits `result["error"] =
        # f"Script exited with code {exit_code}"` (stderr-less error),
        # surface it live so TUI users with empty stderr aren't left
        # wondering why the block flashed red.
        try:
            on_line(f"[exited with code {exit_code}]")
        except Exception:
            logger.warning(
                "execute_code marker stream (exit-code) raised", exc_info=True,
            )
```

To avoid duplicating the truncation predicate
(`total_stdout > MAX_STDOUT_BYTES and stdout_tail`) between the
JSON-blob path and the live-stream path, compute `truncated_notice`
once in a local at the existing assembly site
(`tools/code_execution_tool.py:1283–1289`) and pass the (possibly
empty) string into both consumers — the live emit and the existing
`stdout_text = stdout_head + truncated_notice + stdout_tail`. The
helper then needs only the precomputed notice; predicate divergence
becomes impossible.

The two insertion sites in `execute_code` are clean:

```python
# After truncation-notice computation (line ~1289):
_stream_truncation_marker(_on_line, truncated_notice)

# After status branch (line ~1346, just before json.dumps):
_stream_status_marker(
    _on_line, status,
    timeout_msg if status == "timeout" else "",
    exit_code=exit_code,
)
```

Both helpers are internal (underscore-prefixed); not exported.

---

## ECO-2-LOCAL-D — cli.py re-registration and completion-branch simplification

### Problem

After ECO-1, `cli.py:12210` registers the streaming callback only for
`("terminal",)`. ECO-2 needs `execute_code` in the tuple so the
ContextVar is set before `tools/code_execution_tool.py:execute_code`
runs. The completion branch must also stop calling the
`_parse_execute_code_result` helper — otherwise everything streams
live *and* the helper re-appends the blob at completion, doubling
the body.

The "headless fallback" framing from an earlier draft of this spec
was incorrect: in headless mode `tui is None` and `_on_tool_start`
returns at `cli.py:12176` before adding the id to
`_active_stream_tool_ids`, so `_was_streaming` is False at completion
and the `elif function_name == "execute_code"` branch is never
reached. There is no headless path through this branch to preserve.

The remaining edge case is registration failure: the
`try/except Exception: logger.debug(...)` wrapping `set_streaming_callback`
at `cli.py:12219` silently swallows registration faults, leaving
`_had_output_stream_cb=False` with `_was_streaming=True`. This is
rare and best-handled by accepting an empty body (matches what
`terminal` does in the same failure mode — `terminal` has no
completion-branch helper at all).

### Fix

Three sub-edits in `cli.py`:

**Edit D1** — re-add execute_code to the streaming-callback tuple at
the registration site (reverses ECO-1's Edit 1):

```python
# was (post-ECO-1):
if function_name in ("terminal",):
# becomes:
if function_name in ("terminal", "execute_code"):
```

**Edit D2** — replace the execute_code completion branch body with a
no-op (the live stream covered everything; registration-failure mode
gets an empty body, matching `terminal`):

```python
# was (post-ECO-1):
elif function_name == "execute_code" and isinstance(function_result, str):
    _parsed = _parse_execute_code_result(function_result)
    if _parsed is None and function_result.strip():
        logger.warning(
            "execute_code result parse failed for %s", tool_call_id,
        )
    _result_lines = _parsed

# becomes:
elif function_name == "execute_code" and isinstance(function_result, str):
    # Live stream covered output, stderr, and status markers (see
    # tools/code_execution_tool.py ECO-2-LOCAL-A/B/C).
    # _result_lines stays None so close_streaming_tool_block doesn't
    # duplicate the body. The ECO-1 _parse_execute_code_result helper
    # is kept in the module — still used by direct callers and pinned
    # by its own tests — but no longer invoked from this branch.
    pass
```

`pass` (or a no-op assignment `_result_lines = _result_lines`) keeps
the branch live as a placeholder so future changes have a slot to
extend without churn. Pick `pass` — semantically equivalent and one
fewer line.

Note on `_had_output_stream_cb` (line 12241): the flag is still
computed every completion. ECO-2's D2 stops reading it from the
execute_code branch, but the flag still serves as a useful signal
for any future terminal-only branch that needs to know whether the
stream was active. Keep it. No edit at 12241.

**Edit D3** — update the two comments ECO-1 updated:

```python
# cli.py:12209 (the "# Register streaming callback for terminal only" line)
# — was (post-ECO-1):
# Register streaming callback for terminal only
# becomes:
# Register streaming callback for terminal and execute_code
# (live per-line streaming via _streaming_line_callback ContextVar;
# get_streaming_callback() is the public accessor used by
# code_execution_tool.py).
```

```python
# cli.py:12517 — was (post-ECO-1):
# For tools whose streaming callback never fires per-line
# (SEARCH/WEB/MCP/UNKNOWN/execute_code) the result arrives as a single
# blob, so compute result lines before closing.
# becomes:
# For tools whose streaming callback never fires per-line
# (SEARCH/WEB/MCP/UNKNOWN) the result arrives as a single blob, so
# compute result lines before closing. (execute_code now streams live
# via _streaming_line_callback; the elif branch below is a no-op.)
```

### Tests (3)

8. `test_regression_eco_2_execute_code_in_streaming_callback_tuple` —
   AST gate, replaces ECO-1 Test 1's assertion. Walks `cli.py` for
   every `If` whose body contains a `Call` to `_set_cb`/
   `set_streaming_callback`. **Asserts exactly one such `If` exists**
   (uniqueness), then asserts the set of string constants in its
   `test` equals `{"terminal", "execute_code"}`. If a future edit
   ever adds a second registration site, the test fails loudly
   rather than silently checking the wrong one.

9. `test_regression_eco_2_completion_branch_is_no_op` —
   AST gate over `cli.py`. Walk to the `elif function_name ==
   "execute_code"` branch; assert its body contains no `Call` to
   `_parse_execute_code_result` and no assignment to `_result_lines`.
   Pins that ECO-2's D2 stays in place against accidental re-
   introduction of the blob parser path.

10. `test_no_direct_import_of_streaming_line_callback_outside_terminal_tool` —
    AST gate. Walk every `.py` under the repo root (excluding
    `tests/`, `tools/terminal_tool.py` itself, and
    `.claude/worktrees/`). For each `ImportFrom` whose module ends
    with `.terminal_tool` or equals `terminal_tool`, assert no
    imported name is `_streaming_line_callback`. Additionally, walk
    every `Attribute` node and reject any whose dotted chain ends in
    `terminal_tool._streaming_line_callback` (e.g. `tools.terminal_tool
    ._streaming_line_callback` reached via `import tools.terminal_tool`).
    The private symbol must be reached via the public
    `get_streaming_callback()` helper. Self-test exemption: the file
    `tools/terminal_tool.py` itself is excluded from the walk.

### Test updates from ECO-1

The ECO-1 AST gate
`test_regression_eco_1_execute_code_not_in_streaming_callback_tuple`
in `tests/tui/test_execute_code_output_render.py` asserts the
registration tuple constants equal `{"terminal"}`. ECO-2 flips this
to `{"terminal", "execute_code"}`. Delete the ECO-1 test in the same
commit (Test 8 above subsumes it).

The ECO-1 AST gate
`test_regression_eco_1_helper_strips_suffix_then_parses` asserts the
execute_code branch contains exactly the helper call and no
`_had_output_stream_cb` reference. ECO-2's Edit D2 removes the
helper call entirely; the branch becomes a `pass`. Update the test:

```python
# was:
assert "_parse_execute_code_result(function_result)" in body_src, ...
assert "_had_output_stream_cb" not in body_src, ...

# becomes:
# ECO-2: branch is a pass; helper still exists but is no longer
# called from the branch. The helper's structural correctness is
# pinned by the second anchor below.
assert "_parse_execute_code_result" not in body_src, ...
```

The helper-structure anchor (part b of the original Test 2) stays —
the helper still exists in the module for direct callers and is
covered by Tests 3–8 of ECO-1 (which call it directly via
`from cli import _parse_execute_code_result`). Those tests continue
to pass without change.

Both updates land in the same commit as the ECO-2 implementation so
the test suite stays green at every commit.

---

## Behavior table

| Mode | stdout `print` | stderr `print` | Python exception | timeout | matplotlib `MEDIA:` | truncated stdout (>50KB) |
|---|---|---|---|---|---|---|
| TUI mode (callback registered) — pre-ECO-2 (post-ECO-1) | full body at completion | full body at completion | full body at completion | full body + ⏰ marker at completion | rendered via inline-media after completion blob | head + notice + tail at completion |
| TUI mode — post-ECO-2 | live per line during exec | live per line during exec (interleaved with stdout, ordering best-effort) | live per line during exec; stderr lines reach TUI before completion | live per line; ⏰ marker streamed when status flips | inline image mounts at completion via `_try_mount_media` over `_all_plain` (live `MEDIA:` lines accumulate there via `append_line`) | every byte streams live as the line is produced; the JSON blob's head+notice+tail truncation is independent and only affects the LLM-bound result. TUI sees no truncation. Synthesized truncation notice also streamed at end-of-run before status markers (so the user knows the LLM saw a truncated view). |
| TUI mode with registration failure (rare; `set_streaming_callback` raised and was swallowed at cli.py:12219) | empty body | empty body | empty body | empty body | not rendered | empty body |
| Headless (tui is None) | never enters this branch; full JSON blob flows to stdout unchanged | same | same | same | same | same |

The "truncated tail not streamed" cell is a real divergence from the
JSON blob (which contains head + notice + tail). Future ECO-3 work
could stream the tail at end-of-run after the notice; the current
spec accepts the divergence because the LLM still sees the full
head+tail+notice in the JSON, and the TUI user can scroll back
through the live-streamed head.

The "registration failure" row matches `terminal`'s behavior in the
same failure mode (terminal has no completion-branch helper at all);
accepting an empty body here keeps execute_code consistent.

---

## Invariant baseline

No baseline change required. The IL-EX-1 gate is scoped to
`hermes_cli/tui/` and does not cover `tools/code_execution_tool.py`,
`tools/terminal_tool.py`, or `cli.py`. New `except Exception:` blocks
in the modified `_drain*` functions and the `_stream_status_markers`
helper use `logger.warning(..., exc_info=True)` (callback failure on
the hot path — too important to lose to debug) or `logger.debug(...,
exc_info=True)` (EOF flush, where partial-line failure is benign).

---

## Non-goals

1. **Remote-backend live streaming (ECO-3).** `_execute_remote` uses
   file-RPC with no live channel. Adding one requires a sidecar pipe,
   a polled `tail` on a growing `output.log`, or a protocol bump —
   bigger surface than the local fix. Out of scope.

2. **stderr-vs-stdout labelling in TUI.** Both stream through the
   same callback without per-line metadata. Matches `terminal` and
   avoids extending the `_streaming_line_callback` signature.

3. **Strict stdout/stderr interleaving order in TUI.** Two reader
   threads each submit via `tui.call_from_thread`; relative ordering
   between them is best-effort under contention. The JSON blob sent
   to the LLM preserves the stdout/stderr distinction; TUI users see
   approximate ordering. Accepted to keep stdout/stderr separation
   for the LLM.

4. **Cancellation-mid-stream guarantee.** If the user interrupts
   mid-script, lines already in flight via `tui.call_from_thread`
   may still flush. Pre-existing Textual behavior; not in scope.

5. **TUI-vs-blob divergence under stdout/stderr truncation.** All
   bytes from the child stdout/stderr pipes flow through the live
   callback in real time — there is no "tail held back from
   streaming" by the line readers. The divergence is in the JSON
   blob the LLM sees:
   - stdout: when total bytes exceed `MAX_STDOUT_BYTES`, the blob
     keeps only the first 40% (head) + a synthesized notice + the
     last 60% (tail), omitting the middle.
   - stderr: when stderr bytes exceed `MAX_STDERR_BYTES`, the blob
     truncates similarly (cap at `max_bytes` in `_drain`).
   The TUI user sees more (every line as it arrived) than the LLM
   for both pipes; the JSON blob still includes the synthesized
   stdout-truncation notice and the LLM-bound head/tail. Accepted as
   net positive for TUI UX (no missing context for the user); LLM's
   view is unchanged from pre-ECO-2.

6. **Streaming the `--- stderr ---` separator** that the JSON blob
   path injects at code_execution_tool.py:1345. In live mode stderr
   is interleaved with stdout, so a post-hoc separator is misleading;
   stderr lines surface via ECO-2-LOCAL-B without a label.

7. **Per-tool-call callback isolation when multiple execute_code calls
   run in the same parsed batch.** `_streaming_line_callback` is a
   ContextVar mutated by `_on_tool_start` in the agent thread. The
   batch loop at `agent/tool_executor.py:183–190` runs every
   `tool_start_callback` *before* the executor.submit loop at lines
   304–308 takes `contextvars.copy_context()` snapshots — so all
   workers in the batch inherit the *last* registered callback. With
   two concurrent execute_code calls, both subprocesses stream into
   the second tool_call_id's block; the first block stays empty live
   and (post-ECO-2-D2) renders an empty body at completion. This is a
   pre-existing limitation of the `_streaming_line_callback`
   single-slot design and equally affects `terminal` (just rarer in
   practice). Fixing it requires switching to a tool_call_id-keyed
   callback registry in `terminal_tool.py` and is out of scope here.

8. **Reader-thread lifetime past `.join(timeout=3)`** at
   `tools/code_execution_tool.py:1274–1275`. If a child process holds
   stdout open past the join window, the reader thread keeps firing
   `on_line` after `complete_tool_call` has transitioned the view to
   a terminal state. The TUI side is benign — `append_tool_output`
   drops late chunks with a debug log once the view is terminal —
   but the reader continues to spam `tui.call_from_thread`. Not in
   scope: shared-stop-event plumbing is a bigger change touching
   both readers and the parent's lifecycle. Tracked.

9. **MEDIA: line live rendering.** The matplotlib auto-capture
   snippet at `tools/code_execution_tool.py:122–135` writes
   `MEDIA: /path/to/png` lines to the child's stdout after `plt.show()`
   calls. Post-ECO-2 these lines stream live via the same callback as
   any other stdout line, end up in `StreamingToolBlock._all_plain`
   (via `append_line`'s population at
   `hermes_cli/tui/tool_blocks/_streaming.py:395`), and the existing
   `_try_mount_media` scan at completion (`_streaming.py:620, 667`)
   still finds them — so inline-image rendering is unchanged. **No
   spec edit needed for MEDIA; verified the live path preserves
   it.** Documented here so future readers don't re-investigate.

---

## Implementation order

1. ECO-2-LOCAL-A — `get_streaming_callback()` accessor in
   terminal_tool.py; `_drain_head_tail` line-callback wiring; reader
   thread kwargs. Tests 1–4.
2. ECO-2-LOCAL-B — `_drain` (stderr) parallel wiring. Tests 5–6.
3. ECO-2-LOCAL-C — `_stream_truncation_marker` and
   `_stream_status_marker` helpers + two call sites.
   Test 7.
4. ECO-2-LOCAL-D — `cli.py` D1/D2/D3 + ECO-1 test updates. Tests
   8–10.
5. Targeted test run per `.claude/CLAUDE.md`:
   - new test file `tests/tui/test_execute_code_live_stream.py`
   - updated `tests/tui/test_execute_code_output_render.py` (ECO-1
     gate flip + helper-call-removed assertion)
   - `tests/tui/test_tool_call_state_machine.py`
   - `tests/tui/test_tool_call_lifecycle_regression.py`
   - `tests/tui/test_invariants.py`
   - syntax probe: `python3 -c "import ast;
     ast.parse(open('cli.py').read());
     ast.parse(open('tools/code_execution_tool.py').read());
     ast.parse(open('tools/terminal_tool.py').read())"`

---

## Test file layout

```python
# tests/tui/test_execute_code_live_stream.py

class TestDrainStdoutLineCallback:    # 4 tests (Tests 1–4)
class TestDrainStderrLineCallback:    # 2 tests (Tests 5–6)
class TestStatusMarkerStreaming:      # 4 tests (Tests 7, 7a, 7b, 7c; drive
                                      #          _stream_status_marker and
                                      #          _stream_truncation_marker)
class TestCliRegistrationAndGate:     # 3 tests (Tests 8–10; AST gates
                                      #          including the private-import ban)
# Total: 13 tests
```

Mocking strategy: `TestDrain*` uses a stub pipe class wrapping
`collections.deque[bytes]` whose `.read(n)` pops one queued chunk
per call (no real `subprocess`). `TestStatusMarkerStreaming` calls
the extracted `_stream_status_markers` helper directly with a list
recorder. `TestCliRegistrationAndGate` uses `ast.parse` over file
contents (no module import for the private-import ban so the gate
walks source files even if they have heavy import-time side effects).
