# tools — terminal retry deduplication + hygiene (TERM-RETRY) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TERM-4 (retry re-streams lines), TERM-5 (bare except in transform_terminal_output hook), TERM-6 (plugin output replacement doesn't reach TUI body — documented as Non-goal)
**Test file:** `tests/tui/test_term_retry_hygiene.py`
**Estimated tests:** 4

---

## Summary

`tools/terminal_tool.py` foreground execution retries up to 3 times
on transient errors (lines 2032–2074). Each retry calls
`env.execute_streaming(command, ..., on_line=_on_line)` — so the
first attempt's lines have already streamed to the TUI when the
retry happens, and the retry streams them all again. User sees
duplicated body.

Plus two small hygiene items in the same code path: bare
`except Exception: pass` at line 2113 (the `transform_terminal_output`
hook swallow) and a known divergence where plugin output
replacements run AFTER live streaming so the TUI body never sees
them.

This spec bundles the three because they all live in the same ~70
lines of `terminal_tool.py` and the retry fix needs to know about
the hook side effects to avoid double-application.

---

## TERM-4 — Retry re-streams lines into the TUI body

### Problem

`tools/terminal_tool.py:2047–2074`:

```python
while retry_count <= max_retries:
    try:
        execute_kwargs = {"timeout": effective_timeout}
        if workdir:
            execute_kwargs["cwd"] = workdir
        if _use_streaming:
            result = env.execute_streaming(
                command, **execute_kwargs, on_line=_on_line
            )
        else:
            result = env.execute(command, **execute_kwargs)
    except Exception as e:
        error_str = str(e).lower()
        if "timeout" in error_str:
            return json.dumps(...)
        # Retry on transient errors
        if retry_count < max_retries:
            retry_count += 1
            wait_time = 2 ** retry_count
            logger.warning(...)
            time.sleep(wait_time)
            continue
        ...
    break
```

If `env.execute_streaming` partially completes (streams 5 lines)
then raises a transient error, the retry passes the same `_on_line`
to a fresh subprocess. Five lines stream again. TUI body shows
duplicates.

### Fix

After the first stream-and-fail, suppress the callback on retries.
The user has already seen the partial output once; the retry's
output appearing in the JSON blob is enough for the LLM, and the
TUI doesn't need a duplicate (or worse, a partial-then-full pair).

```python
# was (lines 2040–2074):
_on_line: "Callable[[str], None] | None" = _streaming_line_callback.get(None)
_use_streaming = (
    _on_line is not None
    and env_type == "local"
    and hasattr(env, "execute_streaming")
)

while retry_count <= max_retries:
    try:
        execute_kwargs = {"timeout": effective_timeout}
        if workdir:
            execute_kwargs["cwd"] = workdir
        if _use_streaming:
            result = env.execute_streaming(
                command, **execute_kwargs, on_line=_on_line
            )
        else:
            result = env.execute(command, **execute_kwargs)
    except Exception as e:
        ...
        if retry_count < max_retries:
            retry_count += 1
            wait_time = 2 ** retry_count
            logger.warning(...)
            time.sleep(wait_time)
            continue
        ...

# becomes:
_on_line: "Callable[[str], None] | None" = _streaming_line_callback.get(None)
_use_streaming = (
    _on_line is not None
    and env_type == "local"
    and hasattr(env, "execute_streaming")
)
_streamed_once = False  # TERM-4: gate live callback on retries

while retry_count <= max_retries:
    try:
        execute_kwargs = {"timeout": effective_timeout}
        if workdir:
            execute_kwargs["cwd"] = workdir
        if _use_streaming:
            # Pass on_line only on the first attempt. Retries re-run
            # the command but the user has already seen partial
            # output; duplicating it would be confusing.
            cb = _on_line if not _streamed_once else None
            if _on_line is not None and _streamed_once:
                # Surface that retry output is suppressed from TUI.
                try:
                    _on_line(f"[retry {retry_count}: streaming suppressed; LLM-bound output below]")
                except Exception:
                    # Broad catch is correct here: _on_line is a
                    # user-installed callback that may raise anything;
                    # a faulty notice must not crash the retry path.
                    logger.debug(
                        "terminal_tool retry-suppress notice raised",
                        exc_info=True,
                    )
            # Set flag BEFORE the call so a raising attempt still
            # counts as "streamed once" — otherwise the next retry
            # would re-pass _on_line and the user sees duplicates.
            _streamed_once = True
            result = env.execute_streaming(
                command, **execute_kwargs, on_line=cb
            )
        else:
            result = env.execute(command, **execute_kwargs)
    except Exception as e:
        ...
```

### Tests (2)

1. `test_retry_passes_none_on_line_after_first_attempt` — stub
   `env.execute_streaming` to raise transient error twice then
   succeed; assert it was called 3 times with `on_line=` matching
   the captured callback the first time and `on_line=None` the
   second + third times.

2. `test_retry_streams_suppression_notice_on_second_attempt` —
   stub env to fail once then succeed; capture the recorder; assert
   it received the `"[retry 1: streaming suppressed; ...]"` notice
   between the first attempt's lines and the (suppressed) second
   attempt.

---

## TERM-5 — Bare except in transform_terminal_output hook

### Problem

`tools/terminal_tool.py:2098–2113`:

```python
try:
    from hermes_cli.plugins import invoke_hook
    hook_results = invoke_hook(
        "transform_terminal_output",
        command=command,
        output=output,
        returncode=returncode,
        task_id=effective_task_id or "",
        env_type=env_type,
    )
    for hook_result in hook_results:
        if isinstance(hook_result, str):
            output = hook_result
            break
except Exception:
    pass
```

Project rule: every `except` must re-raise, log with `exc_info=True`,
or carry an explicit-comment exemption. This block does none.

### Fix

```python
except Exception:
    # transform_terminal_output is a fail-open seam (the comment
    # above says so); a broken plugin must not crash terminal_tool.
    # But silent swallow hides plugin bugs from the operator.
    logger.warning(
        "transform_terminal_output hook raised; using untransformed output",
        exc_info=True,
    )
```

### Tests (1)

3. `test_transform_hook_failure_logs_warning_and_keeps_untransformed_output` —
   patch `invoke_hook` to raise; assert logger.warning was called
   with `exc_info=True` and the untransformed `output` survives
   into the result blob.

---

## TERM-6 (Non-goal documentation, not implementation)

`transform_terminal_output` hook results never reach the TUI body
because plugins run AFTER `execute_streaming` returns (and the live
stream has already fed the unfiltered output). A plugin that strips
or modifies output is effectively LLM-only.

This is documented behavior in the hook contract ("plugins receive
the full output string before default truncation and may only
replace it by returning a string"). Fixing would require running
plugins per line (high overhead; many plugins do whole-output
analysis), or running the plugin twice (once per line for TUI, once
on the full string for LLM — wasteful). Out of scope; one Non-goal
sentence in the spec preserves the institutional knowledge.

---

## TERM-RETRY-COMBINED — Final test (1)

4. `test_regression_term_4_5_combined_path` — set up a transient
   failure that exercises both the retry-suppress and the hook
   warning path in the same call. Assert: TUI received first
   attempt's lines, then suppression notice, no duplicate lines.
   For the hook warning, filter by message substring — the retry
   path also calls `logger.warning` (terminal_tool.py:2071 on each
   transient retry), so a `call_count == 1` check would fail. Use
   `assert any("transform_terminal_output hook raised" in (c.args[0]
   if c.args else "") for c in logger.warning.mock_calls)`. The
   retry-suppress notice uses `logger.debug`, not warning, so it
   doesn't enter this set.

---

## Behavior table

| Scenario | pre-spec TUI body | post-spec TUI body | LLM result (unchanged) |
|---|---|---|---|
| no retry, no hook failure | live lines | live lines | redacted output |
| 1 transient error → succeed | live lines (partial) + live lines (full retry) — duplicates | live lines (partial) + "[retry 1: …]" notice | redacted output |
| hook raises, no retry | live lines (untransformed) | live lines (untransformed) | untransformed output (hook silently swallowed) |
| hook raises (post-spec) | live lines (untransformed) | same | logger.warning fires; untransformed output |

---

## Invariant baseline

No change. terminal_tool.py is outside `_TUI_ROOT`. The new
`logger.warning(..., exc_info=True)` honors the project-wide rule.

---

## Implementation order

1. TERM-4 retry gate + Tests 1, 2.
2. TERM-5 logger.warning replacement + Test 3.
3. Combined Test 4.
4. Targeted regression.

---

## Test file layout

```python
# tests/tui/test_term_retry_hygiene.py

class TestRetryStreamSuppression:    # 2 tests (1, 2)
class TestHookFailureLogging:        # 1 test  (3)
class TestRegressionTerm4_5:         # 1 test  (4)
# Total: 4 tests
```

---

## Cross-spec note

This spec depends on **TERM-STREAM-SAFE** landing first if both are
on the same PR sequence: TERM-STREAM-SAFE wraps `_on_line` in a
`make_safe_on_line(...)` call, and TERM-RETRY's suppression notice
("[retry 1: …]") would also be ANSI-stripped/redacted by that
wrap (no-op; the notice has no ANSI and no secrets). If
TERM-STREAM-SAFE has not landed when TERM-RETRY is implemented, the
suppression notice still reaches the TUI as-is. Either order works;
calling out the dependency for the implementer.
