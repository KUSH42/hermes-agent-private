# Pre-existing TUI Test Failures

Two tests fail on `feat/textual-migration` (commit `bbec0be2`) before any of
today's changes. Both share the same root cause and are **not regressions**.

---

## 1. `tests/tui/test_ansi_rendering.py::test_visible_cap_omitted_marker_written_once`

**File:** `tests/tui/test_ansi_rendering.py:262`
**Module:** `hermes_cli/tui/tool_blocks.py` — `StreamingToolBlock._flush_pending`

### What it tests

After appending `_VISIBLE_CAP + 5` lines to a `StreamingToolBlock` and calling
`_flush_pending()`, the cap marker text `"showing first"` should appear exactly
once in the body `CopyableRichLog`.

### Assertion

```python
log = block._body.query_one(CopyableRichLog)
all_texts = ["".join(seg.text for seg in strip) for strip in log.lines]
marker_matches = [t for t in all_texts if "showing first" in t]
assert len(marker_matches) == 1
```

### Failure

```
assert 0 == 1
got 0 matches — log.lines is empty
```

### Root cause

`CopyableRichLog` inherits from Textual's `RichLog`. In headless tests
(`app.run_test()`), the widget never receives a `Resize` event, so
`_size_known` stays `False`. Every `write()` / `write_with_source()` call
inside `_flush_pending` is enqueued to `_deferred_renders` instead of being
committed to `log.lines`. The deferred renders only flush during an actual
render cycle, which never fires in headless mode.

`_flush_pending` correctly calls `log.write_with_source(...)` and sets
`_cap_marker_written = True`, but the content sits in `_deferred_renders`
and `log.lines` stays empty.

### Likely fix

After `_flush_pending()`, force a layout/render pass so deferred renders
commit. Options:

- Call `await pilot.pause()` followed by `block.refresh(layout=True)` and
  another `await pilot.pause()` to trigger the render cycle.
- Or assert against `log._deferred_renders` / `block._cap_marker_written`
  instead of `log.lines` content (test the state, not the render output).
- Or patch `CopyableRichLog` to commit deferred renders eagerly when called
  from a test context.

### Code path

```
test calls block.append_line("line N")     → appends to self._pending
test calls block._flush_pending()           → drains pending
  → log.write_with_source(Text.from_ansi(raw), plain)
    → RichLog.write() sees _size_known=False
    → enqueues to _deferred_renders (never rendered)
  → _cap_marker_written = True              ← state is correct
  → log.lines = []                          ← render never happened
```

---

## 2. `tests/tui/test_streaming_tool_block.py::test_lines_visible_in_richlog`

**File:** `tests/tui/test_streaming_tool_block.py:154`
**Module:** `hermes_cli/tui/tool_blocks.py` — `StreamingToolBlock._flush_pending`

### What it tests

After appending one line to a `StreamingToolBlock` and calling
`_flush_pending()`, the body `CopyableRichLog` should contain at least 1 line,
and `_all_plain` should have the plain text.

### Assertion

```python
log = block._body.query_one(CopyableRichLog)
assert len(log.lines) >= 1
assert block._all_plain == ["hello streaming"]
```

### Failure

```
assert 0 >= 1
log.lines is empty
```

### Root cause

Same as test #1 — `RichLog._size_known = False` in headless tests.
`_flush_pending` calls `log.write_with_source()` which goes to
`_deferred_renders`. `log.lines` is never populated.

The `_all_plain` assertion would likely pass (content is stored in the
`StreamingToolBlock` instance, not the RichLog), but the test fails on the
first assertion before reaching it.

### Likely fix

Same as test #1. The test needs either:
- A render cycle after `_flush_pending()` to flush deferred renders
- Or assertions against `_all_plain` and `_visible_count` (instance state)
  instead of `log.lines` (render output)

---

## Summary

| Test | File | Line | Root cause |
|------|------|------|------------|
| `test_visible_cap_omitted_marker_written_once` | `test_ansi_rendering.py` | 262 | `RichLog._size_known=False` in headless → deferred renders never flush |
| `test_lines_visible_in_richlog` | `test_streaming_tool_block.py` | 154 | Same |

Both tests assert `log.lines` content after `_flush_pending()` in headless
mode. The underlying code works correctly — `_flush_pending` writes to the
RichLog and sets instance state (`_cap_marker_written`, `_all_plain`,
`_visible_count`) — but the RichLog never renders in headless tests, so
`log.lines` stays empty.

This is a **test infrastructure issue**, not a code bug. The `StreamingToolBlock`
functions correctly in live TUI where render cycles flush deferred writes.
