# tools — TUI live-stream redaction + ANSI strip (TERM-STREAM-SAFE) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TERM-2 (TUI live stream shows raw output that LLM never sees — secrets and ANSI escapes leak to user's screen). Applies to BOTH `terminal` and `execute_code`.
**Test file:** `tests/tui/test_stream_safe_redact.py`
**Estimated tests:** 8

**Security/privacy:** the TUI body can show credentials, API keys, and
ANSI control sequences that the LLM-bound JSON correctly strips and
redacts. In session recordings or screen-shares, this is a leak path
the user cannot mitigate without source-level changes.

---

## Summary

In TUI mode, every line that flows through `_streaming_line_callback`
reaches the TUI body un-redacted and un-ANSI-stripped:

- `tools/environments/local.py:635` (in `execute_streaming`) — calls
  `on_line(raw_line.rstrip("\n"))` with the raw subprocess stdout.
- `tools/code_execution_tool.py:_drain` / `_drain_head_tail` (post-ECO-2,
  `_drain` at line 1000 with the decode call at line 1022;
  `_drain_head_tail` at line 1042 with the decode call at line 1075) —
  both call `on_line(line_bytes.decode(...))` directly.

Both tools then run `strip_ansi(output)` and
`redact_sensitive_text(output)` on the FINAL output before serialising
the JSON blob to the LLM (terminal_tool.py:2131/2135;
code_execution_tool.py:1432/1434). The LLM sees a clean payload; the
user sees the raw one — including ANSI cursor moves that may scramble
the panel layout and any secrets matched by the redactor's regexes.

Fix: apply `strip_ansi` + `redact_sensitive_text` per line BEFORE
invoking `on_line`. Two call sites in
`tools/code_execution_tool.py` (stdout + stderr drains) and one in
`tools/environments/local.py` (the foreground streaming reader).
Centralise the per-line transform in a small helper so both tools use
identical logic.

---

## TERM-2 — TUI live stream is un-redacted and un-ANSI-stripped

### Problem

Three call sites stream raw bytes to the TUI:

1. `tools/environments/local.py:635`:

```python
def _reader():
    for raw_line in proc.stdout:
        output_chunks.append(raw_line)
        if on_line:
            on_line(raw_line.rstrip("\n"))   # raw bytes-as-str, no strip/redact
```

2. `tools/code_execution_tool.py:_drain` (post-ECO-2, around line 1022):

```python
on_line(line_bytes.decode("utf-8", errors="replace"))   # raw
```

3. `tools/code_execution_tool.py:_drain_head_tail` (post-ECO-2, around line 1075):

```python
on_line(line_bytes.decode("utf-8", errors="replace"))   # raw
```

Meanwhile the final JSON-blob path runs:

```python
# terminal_tool.py:2131–2135
output = strip_ansi(output)
output = redact_sensitive_text(output.strip()) if output else ""

# code_execution_tool.py:1426-1428 strip_ansi (final blob);
# 1435-1436 redact_sensitive_text:
stdout_text = redact_sensitive_text(stdout_text)
stderr_text = redact_sensitive_text(stderr_text)
```

The LLM sees stripped + redacted output. The user sees raw output in
the TUI body.

### Fix

**Step 1** — add `tools/redact_stream.py` (small module, single
responsibility):

```python
"""Per-line ANSI strip + redaction for live-stream callbacks.

Pure functional layer over tools.ansi_strip.strip_ansi and
agent.redact.redact_sensitive_text so the per-line live stream
applies the same hygiene the final JSON blob does.
"""
from __future__ import annotations

from typing import Callable, Optional


def make_safe_on_line(
    cb: "Callable[[str], None] | None",
) -> "Callable[[str], None] | None":
    """Wrap ``cb`` so each line is ANSI-stripped and redacted before
    being passed to ``cb``. Returns None when ``cb`` is None.

    The wrapped callable preserves the original signature
    (``Callable[[str], None]``) so all existing call sites keep
    working without changes beyond swapping the captured callback for
    the wrapped one.
    """
    if cb is None:
        return None
    # Imports kept lazy: the strip/redact dependencies pull in
    # compiled regex tables we don't want to pay for in non-streaming
    # callers.
    from tools.ansi_strip import strip_ansi
    from agent.redact import redact_sensitive_text

    def _safe(line: str) -> None:
        # strip_ansi first (redaction regexes don't account for ANSI
        # escapes interrupting a secret).
        clean = strip_ansi(line)
        clean = redact_sensitive_text(clean)
        cb(clean)
    return _safe
```

**Step 2** — wire at the three call sites:

a) `tools/code_execution_tool.py` (post-ECO-2 capture site, before
spawning reader threads — around line 1340):

```python
# was (post-ECO-2):
_on_line = get_streaming_callback()

# becomes:
from tools.redact_stream import make_safe_on_line
_on_line = make_safe_on_line(get_streaming_callback())
```

The reader threads already take `kwargs={"on_line": _on_line}`; no
change to their wiring needed.

b) `tools/terminal_tool.py` (line 2040, the existing capture site
inside the foreground path):

```python
# was:
_on_line: "Callable[[str], None] | None" = _streaming_line_callback.get(None)

# becomes:
from tools.redact_stream import make_safe_on_line
_on_line: "Callable[[str], None] | None" = make_safe_on_line(
    _streaming_line_callback.get(None)
)
```

c) `tools/environments/local.py:execute_streaming` — `on_line` is
passed in by the caller (terminal_tool.py at line 2054). After (b),
terminal_tool already wraps before passing in, so local.py needs no
edit. **But:** if any other caller of `execute_streaming` exists,
they must wrap too. Audit: `grep -rn "execute_streaming(" tools/
agent/ hermes_cli/` to confirm terminal_tool is the only caller.

### Tests (8)

1. `test_make_safe_on_line_returns_none_when_cb_is_none` — sanity.

2. `test_make_safe_on_line_strips_ansi` — wrap a recorder; pass
   `"\x1b[31mERROR\x1b[0m"`; assert recorder received `"ERROR"`
   (no ANSI).

3. `test_make_safe_on_line_redacts_secret_patterns` — wrap a
   recorder; pass a string containing a known
   `redact_sensitive_text`-matched pattern (e.g. `OPENAI_API_KEY=sk-...
   <fake-but-matching>`); assert recorder received the redacted form.
   Use whatever fixture pattern the existing `agent/redact.py` tests
   use to avoid encoding a real key in the test.

4. `test_make_safe_on_line_strips_then_redacts` — pass
   `"\x1b[32mkey=sk-fake\x1b[0m"`; assert recorder receives the
   redacted form with no ANSI. Pins the order (strip before redact)
   so a future refactor can't reverse it (redacting ANSI-laced text
   silently fails if a secret straddles an escape).

5. `test_drain_head_tail_streams_safe_after_wrap` — integration
   between `make_safe_on_line` + `_drain_head_tail`: feed a stub
   pipe with `b"\x1b[31merror\x1b[0m\n"`; assert recorder received
   `"error"` (un-ANSI), bytes preserved in head/tail.

6. `test_drain_stderr_streams_safe_after_wrap` — mirror Test 5 for
   `_drain`.

7. `test_terminal_tool_wraps_callback_before_passing_to_execute_streaming` —
   AST gate over `tools/terminal_tool.py`. Find the assignment
   `_on_line = ...` near the `_use_streaming` block; assert the RHS
   contains a Call to `make_safe_on_line`.

8. `test_code_execution_tool_wraps_callback` — AST gate parallel to
   Test 7 over `tools/code_execution_tool.py`. Find the
   `_on_line = ...` assignment near the reader-thread spawn site;
   assert the RHS contains a Call to `make_safe_on_line`.

### Behavior table

| Input line (raw from subprocess) | pre-spec TUI body | LLM-bound JSON (unchanged) | post-spec TUI body |
|---|---|---|---|
| `"hello"` | `"hello"` | `"hello"` | `"hello"` |
| `"\x1b[31mERROR\x1b[0m"` | red `ERROR` (ANSI rendered) | `"ERROR"` (stripped) | `"ERROR"` (stripped) |
| `"OPENAI_API_KEY=sk-abc123..."` | shown verbatim | `"OPENAI_API_KEY=<redacted>"` | `"OPENAI_API_KEY=<redacted>"` |
| `"\x1b[2J"` (clear screen) | scrambles the panel layout | `""` (stripped) | `""` (stripped) |
| binary blob with replacement chars | shown verbatim | passed through | passed through (no security-relevant change) |

The post-spec TUI body matches the LLM-bound JSON for every text
input. Binary noise (rare; bytes that fail UTF-8 decode become
replacement chars) is unchanged — neither strip nor redact handles
binary specially.

---

## Non-goals

1. **Strip-only or redact-only modes** for users who want to see ANSI
   (e.g. progress bars). The fix prioritises consistency with the
   LLM view; if a user wants raw ANSI in the TUI, add a separate
   config gate in a follow-up.
2. **Streaming hygiene for `transform_terminal_output` plugin
   replacements.** Plugins run AFTER live streaming finishes
   (terminal_tool.py:2098–2113); their output never reaches the TUI
   body. Documented in TERM-RETRY spec, not here.
3. **Per-line metadata** (e.g. "this line was redacted") — would
   require a callback signature change. Out of scope.

---

## Implementation order

1. New module `tools/redact_stream.py` + Tests 1–4.
2. Edit `tools/code_execution_tool.py` capture site + Test 5 + Test 8.
3. Edit `tools/terminal_tool.py` capture site + Test 6 + Test 7.
4. Audit `grep -rn "execute_streaming(" tools/ agent/ hermes_cli/`
   for other callers; wrap each if found.
5. Targeted regression: new file + existing ECO-1/ECO-2 test files +
   `test_invariants.py`.

---

## Test file layout

```python
# tests/tui/test_stream_safe_redact.py

class TestMakeSafeOnLine:           # 4 tests (1–4)
class TestDrainWithSafeCallback:    # 2 tests (5–6)
class TestSourcePins:               # 2 tests (7–8)
# Total: 8 tests
```
