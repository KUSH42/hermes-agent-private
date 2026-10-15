# cli + tools — execute_code TUI output render Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** ECO-1 (stdout dropped from execute_code TUI block; covers the guardrail-suffix JSON-parse failure mode and the post-fix dead duplicate-avoidance branch as part of the same edit window)
**Test file:** `tests/tui/test_execute_code_output_render.py`
**Estimated tests:** 9

---

## Summary

`execute_code` tool calls render an empty body in the TUI even when the
script produced stdout or a return-value print. The streaming-callback
contract is half-wired: `cli.py:12180` registers a per-invocation callback
for `execute_code` on the assumption that the tool will stream lines live
(like `terminal`), but `tools/code_execution_tool.py` never invokes that
callback — its child-process reader (`_drain_head_tail`, line 1203) drains
the pipe straight into head/tail byte buffers and only surfaces the bytes in
the final JSON blob. The remote path (`_execute_remote`, line 809) likewise
returns a single blob via file RPC with no live channel. The completion
path at `cli.py:12499–12515` then sees `_had_output_stream_cb=True` and
intentionally drops `_output` to avoid the duplication that would happen
*if* streaming had actually fired, leaving the ExecuteCodeBlock with no
output at all (only `stderr`/`error`, when present).

Fix: stop pretending execute_code streams. Drop it from the streaming-
callback registration so the existing completion-path branch
(`elif function_name == "execute_code"`) sends `output + stderr` as
`result_lines` to `close_streaming_tool_block`, matching the SEARCH/WEB
blob path that already works. While the branch is being edited, also (a)
strip the guardrail-warn/halt suffix before `json.loads` (otherwise a
guardrail-flagged execute_code call hits `JSONDecodeError` and silently
drops output, reproducing the bug class under a different trigger) and (b)
delete the now-unreachable `if _had_output_stream_cb` arm so the next
reader doesn't have to re-derive that it can never fire. Live-stream
parity with `terminal` is intentionally out of scope (see Non-goals).

---

## ECO-1 — execute_code stdout never reaches the TUI body

### Problem

Three-site mismatch:

1. `cli.py:12180` registers a streaming callback for `execute_code`:

```python
if function_name in ("terminal", "execute_code"):
    try:
        from tools.terminal_tool import set_streaming_callback as _set_cb
        token = _set_cb(
            lambda line, _tid=tool_call_id: tui.call_from_thread(
                tui.append_tool_output, _tid, line
            )
        )
        self._stream_callback_tokens[tool_call_id] = token
```

2. `tools/code_execution_tool.py:1203` reads child stdout via `_drain_head_tail`,
   which never calls `_streaming_line_callback.get()`. The only consumer of
   that ContextVar is `tools/terminal_tool.py:2029`. The remote path
   (`_execute_remote`, line 809) returns a final blob from a file-RPC
   transport with no per-line emit (see Non-goals on why this isn't fixed
   here).

3. Completion in `cli.py:12499–12515`:

```python
elif function_name == "execute_code" and isinstance(function_result, str):
    try:
        import json as _json
        _exec_data = _json.loads(function_result)
        _output = (_exec_data.get("output") or "").rstrip()
        _error = (_exec_data.get("error") or _exec_data.get("stderr") or "").rstrip()
        # Streaming callback already fed stdout live — only append
        # stderr/error that wasn't streamed to avoid duplicating output.
        if _had_output_stream_cb:
            _combined = _error
        else:
            _combined = _output + ("\n" + _error if _error else "")
        if _combined.strip():
            _result_lines = _combined.splitlines()
```

`_had_output_stream_cb` is True (callback was registered), so `_combined =
_error`. With no stderr, no `result_lines` flow to
`close_streaming_tool_block`, `_pending` is empty, `_flush_pending` writes
nothing. The ExecuteCodeBlock collapses with code visible and stdout
silently absent. The script's return-value print, `print(...)` output, and
matplotlib `MEDIA:` lines (which drive inline-image rendering) all vanish.

Precondition: this branch runs only `if _was_streaming and not
_diff_display_lines` (`cli.py:12489`). `_was_streaming` is True whenever
`_start_tool_call` ran (`cli.py:12167` unconditionally adds the id to
`_active_stream_tool_ids` after delegating to `tui.start_tool_call`), which
is every execute_code call in TUI mode. The headless path returns early at
`cli.py:12147` (`tui is None`) before the callback is registered, so
`_had_output_stream_cb` is False there and the existing fallback (writing
the JSON blob to stdout) is unchanged. **The fix only affects TUI mode.**

### Fix

Three edits, all in `cli.py`.

**Edit 1 (line 12180): drop execute_code from the streaming-callback tuple.**

```python
# was:
if function_name in ("terminal", "execute_code"):
# becomes:
if function_name in ("terminal",):
```

**Edit 2 (line ~12499–12514): extract a pure helper, strip guardrail
suffix before `json.loads`, and collapse the dead duplicate-avoidance
arm.**

After Edit 1 the `if _had_output_stream_cb` arm in the execute_code branch
is unreachable (the callback is only registered for `terminal`, and the
`elif` is gated on `function_name == "execute_code"`), so delete it along
with its now-misleading comment. Factor the parse+concat into a tiny
module-level helper so the unit tests can call production code directly
instead of replicating its logic (mitigates the Rule-9 "tests should pin
intent, not behavior" concern).

New helper inserted at module-top of `cli.py` (alongside the existing
small string-helper functions like `_strip_ansi_bg` at line 210; pick a
location near other `_parse_*` helpers such as `_parse_reasoning_config`
at line 487 for cohesion):

```python
def _parse_execute_code_result(raw: str) -> "list[str] | None":
    """Parse an execute_code tool result blob into body lines.

    Strips the optional guardrail warn/halt suffix, decodes the JSON,
    concatenates ``output`` and ``error``/``stderr``, and returns
    ``splitlines()`` of the result — or ``None`` when the combined body
    is empty or the payload is malformed.

    Pure (no I/O, no globals). Tests call this directly; the caller in
    ``_on_tool_complete`` is one line.
    """
    import json as _json
    from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE
    try:
        payload = _GUARDRAIL_SUFFIX_RE.sub("", raw)
        data = _json.loads(payload)
    except Exception:
        # Caller logs; helper stays pure and silent.
        return None
    output = (data.get("output") or "").rstrip()
    error = (data.get("error") or data.get("stderr") or "").rstrip()
    combined = output + ("\n" + error if error else "")
    if not combined.strip():
        return None
    return combined.splitlines()
```

Updated branch in `_on_tool_complete`:

```python
# was:
elif function_name == "execute_code" and isinstance(function_result, str):
    try:
        import json as _json
        _exec_data = _json.loads(function_result)
        _output = (_exec_data.get("output") or "").rstrip()
        _error = (_exec_data.get("error") or _exec_data.get("stderr") or "").rstrip()
        # Streaming callback already fed stdout live — only append
        # stderr/error that wasn't streamed to avoid duplicating output.
        if _had_output_stream_cb:
            _combined = _error
        else:
            _combined = _output + ("\n" + _error if _error else "")
        if _combined.strip():
            _result_lines = _combined.splitlines()
    except Exception:
        pass

# becomes:
elif function_name == "execute_code" and isinstance(function_result, str):
    _parsed = _parse_execute_code_result(function_result)
    if _parsed is None and function_result.strip():
        # Helper returned None on malformed payload (vs intentional empty).
        # Log loudly so a malformed result is diagnosable instead of
        # silently producing an empty body widget.
        logger.warning(
            "execute_code result parse failed for %s", tool_call_id,
        )
    _result_lines = _parsed
```

Notes on Edit 2:

- The original bare `except Exception: pass` is replaced with a single
  `logger.warning(...)` at the call site. cli.py is not under IL-EX-1
  scope (gate is `_TUI_ROOT`-only at
  `tests/tui/test_invariants.py:2949–2989`), so no `il-ex-1-exempt` tag
  is needed or added. The change exists only to honor the project-wide
  exception-handling rule in CLAUDE.md. `warning` is the correct
  severity per CLAUDE.md severity guide: parse failure is recoverable
  but leaves UI state inconsistent (no body). The helper's own
  `except Exception: return None` carries a comment explaining the
  silent return is delegated to the caller, satisfying the
  "explicit-comment" clause of CLAUDE.md's exception-handling rule.
- `exc_info=True` is intentionally omitted on the caller-side
  `logger.warning` because the helper has already swallowed the
  exception; only the malformed-payload event is interesting at the
  call site. If a stack trace is later wanted, change the helper to
  raise + caller catches with `exc_info=True`.
- A logger instance is already in scope at module top of `cli.py` at
  line 39 (`logger = logging.getLogger(__name__)`). The new
  `logger.warning` call needs no additional import.
- The helper imports `_GUARDRAIL_SUFFIX_RE` and `json` lazily inside its
  body. This matches the established lazy-import pattern in cli.py for
  `hermes_cli.tui.*` modules (e.g. the lazy `_GS_RE2 = _GUARDRAIL_SUFFIX_RE`
  import in the SEARCH/WEB branch above). Hoisting either lazy import
  to module top is a separate cleanup and out of scope.
- The existing `_GS_RE2` alias in the SEARCH/WEB branch is left
  unchanged. See Non-goals.
- Side benefit of Edit 1 (worth noting for future readers): with the
  ContextVar callback no longer set during execute_code runs, any
  nested subprocess inside the sandbox that imports `terminal_tool`
  can no longer accidentally inherit the parent invocation's streaming
  callback. Not a known bug today — a defensive consequence.
- The unused local `_had_output_stream_cb` (still assigned at
  `cli.py:12211`) is intentionally retained: removing it would expand
  the diff slightly to its declaration site, and it has one remaining
  semantically valid future reader (a terminal-only branch that might
  later want to know whether streaming was active). Not flagged by the
  project's `ruff F841` gate because that gate is `_TUI_ROOT`-scoped
  (`tests/tui/test_invariants.py` baseline) and cli.py is at repo
  root. If the implementor prefers, deleting line 12211 alongside
  Edit 2 is acceptable scope creep — one extra line, no test impact.

**Edit 3 (two stale comments).**

a) `cli.py:12179`:

```python
# was:
# Register streaming callback for terminal/execute_code only
# becomes:
# Register streaming callback for terminal only
```

b) `cli.py:12487` (preceding the per-tool result-lines computation —
execute_code now lands here too):

```python
# was:
# For SEARCH/WEB tools the result arrives as a single blob (no
# streaming callback), so compute result lines before closing.
# becomes:
# For tools whose streaming callback never fires per-line
# (SEARCH/WEB/MCP/UNKNOWN/execute_code) the result arrives as a single
# blob, so compute result lines before closing.
```

The wording "streaming callback never fires per-line" rather than
"non-streaming tools" is deliberate: execute_code is still gated by
`_was_streaming=True` (a streaming block was opened); only the per-line
callback was vestigial.

The comment at the old line 12505–12506 (`# Streaming callback already
fed stdout live …`) is deleted along with the `if _had_output_stream_cb`
arm it described.

### Behavior table

| Scenario | `_had_output_stream_cb` (before) | TUI body (before) | TUI body (after) |
|---|---|---|---|
| `print("hi")` | True → `_combined = ""` | empty | `"hi"` |
| `print("a"); sys.stderr.write("b")` | True → `_combined = "b"` | `"b"` only | `"a\nb"` |
| script raises (stderr-only) | True → `_combined = err` | `err` | `err` (unchanged) |
| script raises with prior stdout (Python exception after `print`) | True → `_combined = err` | `err` only (stdout lost) | `stdout + err` both rendered; `is_error=True` chrome unchanged |
| no output, exit 0 | empty `_combined`, no result_lines | section hidden by `complete()` at `_total_received == 0` | same (section hidden) |
| matplotlib `print("…"); plt.show()` (MEDIA in stdout) | True → MEDIA dropped | no image | image rendered via existing inline-media handler |
| `print("…")` truncated >50KB | True → truncation notice + body dropped | empty | head + truncation notice + tail all rendered |
| guardrail warn-suffixed result (loop-cap hit) | True; `json.loads` fails too → bare except → `_result_lines=None` | empty | suffix stripped, output renders, banner still fires via TLW-1 path |
| guardrail halt-suffixed result | same as warn | empty | same; halt banner unaffected |

The truncation-notice case is covered by the per-line `splitlines()`
path in the helper — the notice already contains `\n` separators
(`code_execution_tool.py` truncation-notice construction in the
`_STDOUT_HEAD_BYTES`/`_STDOUT_TAIL_BYTES` assembly site), so each line
writes as a normal output line with no special handling. The `\n\n`
padding around the notice produces blank visual rows on either side;
this is pre-existing terminal-output formatting and is not a regression
of this spec. No dedicated test pins the segment count — the
truncation row is documented for behavior parity but not gated by a
test, because the notice format is owned by `code_execution_tool.py`
and any change there should be tested in that module's test file
rather than from the cli.py-side parser.

### Tests (9)

Numbering follows the same order as the test classes in the Test file
layout section.

1. `test_regression_eco_1_execute_code_not_in_streaming_callback_tuple` —
   AST gate over `cli.py`. Walk `ast.Module`, find every `ast.If` whose
   body (recursively) contains a `Call` whose `func` matches the alias
   `_set_cb` used at the registration site (the import `from
   tools.terminal_tool import set_streaming_callback as _set_cb` is local
   to the `try` block, so the `Call.func.id` will be `_set_cb` in practice;
   the gate also accepts `set_streaming_callback` as a name or attribute
   reference, in case the import is later hoisted). For each such `If`,
   walk its `test` and collect the set of string `Constant` values
   appearing in any `In`/`==` comparison. Assert the set equals
   `{"terminal"}`. Accepts both `in ("terminal",)` and a future
   `== "terminal"` refactor. Anchoring on the call (not on the import
   statement) survives an import hoist; anchoring on the registered
   function name (not on tuples containing `"terminal"`) avoids false
   positives from the unrelated `_build_tool_label` region (around the
   tuple `("terminal", "bash")` elsewhere in the file).

2. `test_regression_eco_1_helper_strips_suffix_then_parses` —
   AST gate over `cli.py`. Two anchors, both in one test:

   (a) **Branch anchor.** Walk to the `elif function_name ==
   "execute_code"` branch (identify the `If` whose `test` is a
   `BoolOp(And)` containing `Compare(Name("function_name"), [Eq],
   [Constant("execute_code")])`). Within its body assert
   `_parse_execute_code_result(function_result)` appears as a `Call`
   whose `func.id == "_parse_execute_code_result"` and whose first
   positional arg is `Name("function_result")`. Also assert
   `_had_output_stream_cb` does not appear anywhere in the branch
   body — the dead duplicate-avoidance arm stays deleted.

   (b) **Helper anchor.** Walk to the `FunctionDef` named
   `_parse_execute_code_result` at module top of `cli.py`. Within its
   body assert the following structural sequence (use
   `ast.unparse(child)` substring matching — names are distinctive
   enough not to collide):
   1. `ImportFrom` of `_GUARDRAIL_SUFFIX_RE` from
      `hermes_cli.tui.guardrail_signal`;
   2. a call of the form `_GUARDRAIL_SUFFIX_RE.sub("", raw)` whose
      result is assigned (the helper parameter is named `raw`);
   3. `_json.loads(<the assigned name>)` (i.e. consuming the strip's
      output, not the raw input).

   The two-anchor structure pins both the refactor (caller goes via
   helper) and the helper's correctness (strip happens before parse,
   not after). Tests 3–8 call the helper directly so they verify
   behavior; this gate verifies structure.

Tests 3–8 import and call the new helper directly:
`from cli import _parse_execute_code_result`. No replication of production
logic in test code; Test 2's AST gate is no longer needed to keep them
honest (it remains useful as a structural pin against accidental dead-
arm reintroduction).

3. `test_helper_parses_stdout_only` —
   `_parse_execute_code_result(json.dumps({"output": "hello\nworld",
   "exit_code": 0})) == ["hello", "world"]`.

4. `test_helper_concats_stdout_and_stderr` —
   `output="a"`, `stderr="b"` → result `["a", "b"]`.

5. `test_helper_empty_output_yields_none` —
   `output=""`, no stderr → result `None`.

6. `test_helper_strips_guardrail_suffix_before_json_parse` —
   build literal suffix; assert `_GUARDRAIL_SUFFIX_RE.search(suffix) is
   not None` first (self-check against regex evolution); then
   `_parse_execute_code_result(json.dumps({"output": "x", "exit_code": 0})
   + suffix) == ["x"]`. Pre-fix HEAD: helper does not exist; this test
   provides the regression pin once the helper lands.

7. `test_helper_preserves_media_line` —
   `output="MEDIA: /tmp/x.png\n"` → `"MEDIA: /tmp/x.png" in result`.
   Inline-image mounting itself is covered by `test_inline_media.py`.

8. `test_helper_non_duplicating_on_stdout_plus_exception` —
   `output="result: 42\n"`, `error="Traceback ..."` → result contains
   both, with `Counter(result) == Counter(expected_lines)`. Scope: pins
   the helper's concat. Cross-channel end-to-end duplication is in
   Non-goals.

9. `test_regression_eco_1_stdout_renders_in_execute_code_block` —
   block-level test using the established mount pattern from
   `tests/tui/test_execute_code_block.py`: a headless Textual `App`,
   `OutputPanel.new_message()._mount_nonprose_block(block)`. Standalone
   mount is not supported — `_flush_pending` queries
   `app.query_one("#output-panel")` at `execute_code_block.py:457`, so
   an OutputPanel ancestor is required.

   Test body:
   1. Mount an `App` containing an `OutputPanel`; create a message via
      `output.new_message()` and a new `ExecuteCodeBlock`; attach via
      `msg._mount_nonprose_block(block)`.
   2. In the pilot, call `block.append_line("hello")` then await
      `pilot.pause()` to flush the message pump.
   3. Query the `OutputSection`'s `CopyableRichLog`; assert its `lines`
      attribute contains a line whose plain text equals `"hello"`.

   This is the minimum end-to-end pin that the `result_lines` →
   `append_line` → `OutputSection` plumbing still works post-spec.
   `close_streaming_tool_block` itself is already verified by
   `test_tool_call_state_machine.py`; re-asserting it here is out of
   scope. Test name carries `eco_1` for grep-ability per CLAUDE.md
   regression-test convention.

### Invariant baseline

No baseline change required. The IL-EX-1 gate is scoped to
`hermes_cli/tui/` (verified at `tests/tui/test_invariants.py:2949–2989`);
cli.py at repo root is not covered. Edit 2 does not add an
`il-ex-1-exempt` tag — the file is not gated; the change to
`logger.warning(...)` (without `exc_info=True` — see Edit 2 note on
why) exists only to honor the repo-wide rule in CLAUDE.md. No IL-8 or other gate references the lines being
touched.

### Pre-fix test sweep

The following greps return no hits against current HEAD (verified during
spec authoring; implementor should re-run before the edit to catch any
drift):

```
grep -rn "_had_output_stream_cb" tests/
grep -rn "execute_code.*set_streaming_callback" tests/
grep -rn "execute_code.*append_tool_output" tests/
grep -rn "execute_code.*_result_lines" tests/
grep -rn "function_name.*execute_code" tests/tui/
grep -rn "ExecuteCodeBlock.*append_line" tests/
```

No existing test pins the current (broken) registration or the dead
duplicate-avoidance branch. The fix can land without deleting or
updating prior tests.

---

## Non-goals

These are intentionally excluded from this spec and are documented here so
the next reader can see what was considered and deferred.

1. **Live per-line streaming for execute_code** (would give parity with
   `terminal`). Requires (a) a line-buffered split layer in
   `_drain_head_tail` calling `_streaming_line_callback.get(None)` per
   complete line while preserving head/tail buffering, and (b) a
   new live transport for `_execute_remote` (file-RPC has no live
   channel; needs sidecar pipe, tail-poll on a growing `output.log`,
   or a protocol bump). Deferred because ECO-1 closes the no-output-
   at-all regression with one logic edit and a regex strip; live
   streaming is incremental UX over a now-functional pipe. If picked
   up, draft as a separate spec post-ECO-1.

2. **Cross-channel duplication audit for `is_error=True`.** When a
   script raises with prior stdout, both `_result_lines` (now containing
   stdout + traceback after ECO-1) and `summary.stderr_tail` (consumed
   by the error-body picker at `services/tools.py:1654–1657`) are
   populated. Test 8 pins the cli.py-side guarantee that
   `_result_lines` has no internal duplication, but does not verify
   the error-body picker doesn't separately re-emit stderr into the
   same widget. Constructing that end-to-end fixture (real
   `ToolSummary` + full `close_streaming_tool_block` plumbing + body
   widget read) is a half-day of fixture work that hasn't surfaced as a
   real-world bug. If the picker is later observed to double-render,
   reopen as a follow-up.

3. **`_GS_RE2` rename in the SEARCH/WEB branch.** The new code uses
   `_GUARDRAIL_SUFFIX_RE` directly; the adjacent SEARCH/WEB branch
   retains the `_GS_RE2` alias. Inconsistent but localized — renaming
   would expand the diff into an unrelated branch. Accept-scope until
   a future cleanup naturally touches that region.

4. **Pre-existing bare `except Exception: pass`** at `cli.py:~12515`
   (outer `try` wrapping the spec_for + branch dispatch). Touching it
   would expand the diff into the SEARCH/WEB and MCP branches. Out of
   scope.

5. **Bare `except Exception: pass` debt at `cli.py:12513–12514` and
   `cli.py:12515–12516`.** Pre-existing repo-root-cli swallows that no
   gate (IL-EX-1 is `_TUI_ROOT`-scoped) currently flags. Edit 2 removes
   the inner one (12513–12514) as a side effect of the new helper
   factoring. The outer one at 12515–12516 remains. Tracked here as
   follow-up debt, not regression — the gate that would catch them is
   cli.py-scoped, and adding that gate is a separate hygiene spec.

---

## Implementation order

1. Edit 1 (`cli.py:12180` tuple narrowing).
2. Edit 2: add `_parse_execute_code_result` helper near other `_parse_*`
   helpers, then replace the body of the `elif function_name ==
   "execute_code"` branch with the helper call (`cli.py:12499–12515`).
3. Edit 3 (the two comment updates at `cli.py:12179` and `cli.py:12487`).
4. Write 9 tests in `tests/tui/test_execute_code_output_render.py`.
5. Targeted test run per `.claude/CLAUDE.md`:
   - new test file
   - `test_tool_call_state_machine.py`
   - `test_tool_call_lifecycle_regression.py`
   - `test_invariants.py`
   - syntax-only check of cli.py:
     `python3 -c "import ast; ast.parse(open('cli.py').read())"`
     (avoid `import cli` from the shell probe — that triggers heavy
     module-level side effects unrelated to this spec; tests that need
     the helper still use `from cli import _parse_execute_code_result`
     in the standard way, which is fine inside pytest where module
     init has already happened).

---

## Test file layout

```python
# tests/tui/test_execute_code_output_render.py

class TestSourcePins:              # 2 tests (Test 1: AST anchor on
                                   #          set_streaming_callback Call;
                                   #          Test 2: AST anchor on execute_code
                                   #          branch sequence)
class TestCompletionPathRouting:   # 5 tests (Tests 3–7: output, output+stderr,
                                   #          empty, guardrail-suffix, MEDIA
                                   #          pass-through)
class TestErrorPathCoexistence:    # 1 test  (Test 8: stdout + Python exception,
                                   #          no dup)
class TestRegressionEco1Block:     # 1 test  (Test 9: block-level append_line →
                                   #          OutputSection via headless Textual
                                   #          run_test)
# Total: 9 tests
```

Mocking strategy: `TestSourcePins` uses `ast.parse(Path("cli.py").read_text())`.
`TestCompletionPathRouting` and `TestErrorPathCoexistence` use direct
`json.dumps` payloads + the same regex + parse logic the production code
runs (no `_on_tool_complete` invocation; the logic is a pure string
transform after Edit 2). `TestRegressionEco1Block` uses headless Textual
`App` + `run_test()` pilot per the tui-development skill pattern,
instantiating `ExecuteCodeBlock` directly (no service fixture).
