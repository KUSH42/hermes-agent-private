# CopyableRichLog.clear() Contract + Producer Audit (SPEC-CRL-CLEAR)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** STR-CRL-CLEAR, STR-CRL-CONTRACT, STR-EXTRACTOR-RESET
**Priority:** P1
**Test files:** new `tests/tui/test_prose_log_reflow.py`, `tests/tui/test_partial_json.py` (extend), `tests/tui/test_invariants.py` (new IL gate)
**Estimated tests:** 6

---

## Summary

`CopyableRichLog.clear()` (`widgets/renderers.py:366-370`) resets `_plain_lines`, `_line_links`, and `_plain_replay_index` but leaves `_source_ops` and `_rendered_max_width` populated. Two production callers depend on clear+rewrite being safe — they aren't:

1. `response_flow.py:965` `_apply_write_to_log` (clear + per-line `write_with_source` loop).
2. `write_file_block.py:310` `_rehighlight_body` (clear + `log.write(renderable)`).

Both append to `_source_ops` on rewrite. `_do_reflow` on a narrow resize then replays the doubled set — visible duplicate lines on width-shrink.

Independently, `PartialJSONCodeExtractor.reset()` (`write_file_block.py:163` calls it under `hasattr` guard) does not exist on the class. The call is a silent no-op. After adoption with extractor reuse, `_buf`/`_state`/`_escape_next`/`_unicode_buf` carry over.

---

## CRL-1 — `clear()` resets all 5 fields

### Problem

`widgets/renderers.py:366-370` does:
```python
def clear(self) -> "CopyableRichLog":
    self._plain_lines.clear()
    self._line_links.clear()
    self._plain_replay_index = 0
    return super().clear()
    # MISSING: self._source_ops.clear()
    # MISSING: self._rendered_max_width = 0
```

`_source_ops` and `_rendered_max_width` are left populated. After a caller does `log.clear()` then re-appends via `write_with_source`, `_source_ops` grows to N×old + N×new entries. A subsequent `_do_reflow` replays all of them, producing duplicate visible lines.

Notes:
- `_plain_replay_index` is not declared in `__init__`; it is initialized lazily (via `getattr(self, "_plain_replay_index", 0)` in `write()`) and set explicitly in `clear()`. The fix preserves this pattern.
- The fix must call `self._source_ops.clear()` (list in-place clear, matching style of `_plain_lines.clear()`) and assign `self._rendered_max_width = 0`, before `return super().clear()` — matching the existing order where own-field resets precede the super call.

### Fix

```python
def clear(self) -> "CopyableRichLog":
    self._plain_lines.clear()
    self._line_links.clear()
    self._plain_replay_index = 0
    self._source_ops.clear()
    self._rendered_max_width = 0
    return super().clear()
```

### Tests (2)

- `tests/tui/test_prose_log_reflow.py::TestClearContract::test_clear_resets_source_ops` — after `write_with_source` populates `_source_ops`, call `clear()`, assert `len(obj._source_ops) == 0`
- `tests/tui/test_prose_log_reflow.py::TestClearContract::test_clear_resets_rendered_max_width` — after `write_with_source` sets `_rendered_max_width > 0`, call `clear()`, assert `obj._rendered_max_width == 0`

---

## CRL-2 — IL gate for `clear()` callers in `widgets/{renderers,prose}.py`

### Problem

Future regressions to CRL-1 are silent. If `clear()` is ever modified to skip `_source_ops` or `_rendered_max_width`, producers immediately append to stale ops and `_do_reflow` doubles content silently.

### Fix

Add to `tests/tui/test_invariants.py`:

```python
class TestCRLClearContract:
    def test_clear_resets_all_five_fields(self):
        """ILCRL-1: CopyableRichLog.clear must reset _plain_lines, _line_links,
        _plain_replay_index, _source_ops, _rendered_max_width.
        Memory: feedback_copyable_rich_log_clear.md.
        """
        import inspect
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        src = inspect.getsource(CopyableRichLog.clear)
        for field in ("_plain_lines", "_line_links", "_plain_replay_index",
                      "_source_ops", "_rendered_max_width"):
            assert field in src, f"clear() does not reset {field}"
```

Use bare pytest class (no `unittest.TestCase` inheritance) and `assert` statements — matching the convention used throughout `test_invariants.py`. Import `inspect` and `CopyableRichLog` locally inside the test method, consistent with how other heavy imports are done in that file.

### Tests (1)

- `tests/tui/test_invariants.py::TestCRLClearContract::test_clear_resets_all_five_fields`

---

## CRL-3 — `_apply_write_to_log` ImageSpan loss is documented as accepted; no code change required

### Problem (original claim)

The original draft claimed that `_apply_write_to_log`'s clear+rewrite path cannot replay `ImageSpan` objects (which require `write_inline`), and that ISPD-1 emoji-tolerant dedup at `response_flow.py:937` triggers `_apply_write_to_log` for inline-emoji lines, causing images to vanish on next reflow.

### Invalidation

Code audit shows this is already covered and consciously accepted:

1. `response_flow.py:1698-1701` contains an explicit comment: "rewrite fallback in `_apply_write_to_log` uses write_with_source and would lose ImageSpans; acceptable since no current late-arriving callback updates an inline-emoji line (audit confirms `_mount_emoji` is mount-only)."

2. The ISPD-1 dedup path at `response_flow.py:929-942` calls `_apply_write_to_log` only when `norm_last == norm_incoming` (same content modulo trailing emoji). At that point the incoming line is plain text (not an ImageSpan line) — `_write_prose_inline_emojis` is the emoji-bearing path and it is called from a separate branch that handles its own update via `prose_log.write_inline(spans)` at line 1697.

3. The emoji-suffix decoration path at `response_flow.py:1692-1695` does call `_apply_write_to_log(prev_idx, rich_text)`, but `prev_idx` refers to the most-recently committed **prose** line (tracked by `_last_prose_idx`), not an ImageSpan line. ImageSpan lines are written via `write_inline` at line 1697 (the `else` branch), which appends the line to `_log_texts`/`_log_plains` after the image is mounted; subsequent emoji-suffix updates target that plain-text index.

**No production code change is required for CRL-3. The original fix schema (extending `_log_texts` tuples to carry a `kind` tag) is rejected** because `_log_texts` holds only `Text` objects (not tuples), and `source_op` is a field of `_WriteOp` inside `CopyableRichLog._source_ops` — a completely separate structure from `_log_texts`. The schema change would require invasive refactoring across all 4+ append sites in `response_flow.py` with no benefit given the accepted-by-design limitation.

If a future caller does write ImageSpan lines that need idempotent updates, that caller must use a dedicated update path (not `_apply_write_to_log`). Document this constraint via a comment addition to `_apply_write_to_log`'s docstring in `response_flow.py`:

```python
def _apply_write_to_log(self, logical_index: int, new_text: "Text") -> None:
    """R-B1 idempotency helper for late-arriving writes.

    If logical_index is in range, replace the entry in _log_texts/_log_plains
    and rewrite the prose log via clear+rewrite (Textual's RichLog.write
    renders Text into Strip segments, so mutating _log_texts[i] in place is
    not visible — only clear+rewrite updates the displayed content).

    CONSTRAINT: This method replays all entries via write_with_source. Lines
    originally written via write_inline (ImageSpan lines) will lose their
    inline images on rewrite. Callers MUST NOT route inline-image lines
    through this method. See response_flow.py:1698-1701 for the audit rationale.
    """
```

### Tests (0)

No new tests — the audit confirms no regression exists; the constraint comment is documentation-only.

---

## CRL-4 — `PartialJSONCodeExtractor.reset()` is a real method

### Problem

`write_file_block.py:163-167`:
```python
if self._extractor is not None and hasattr(self._extractor, "reset"):
    try:
        self._extractor.reset()
    except Exception:
        _log.debug("WriteFileBlock.reset_partial_state: extractor.reset() failed", exc_info=True)
```

`PartialJSONCodeExtractor` has no `reset()` method. `hasattr` returns `False`. `reset()` is never called. After adoption with extractor reuse, `_buf`/`_state`/`_escape_next`/`_unicode_buf` carry over stale parsing state.

### Fix

**Step 1: Add `reset()` to `partial_json.py`.**

The method resets the 4 incremental-parse fields back to their `__init__` values. `_field` and `_seek_needle` are construction-time constants and must NOT be reset (they define which JSON field to extract).

```python
def reset(self) -> None:
    """Reset incremental parse state. Safe to call mid-stream.

    Resets _buf, _state, _escape_next, _unicode_buf to their __init__
    values. Does NOT reset _field or _seek_needle — those are
    construction-time constants.

    Used by WriteFileBlock.reset_partial_state() when a new file path is
    adopted before the previous extraction reached end-of-string.
    """
    self._buf = ""
    self._state = "seek"
    self._escape_next = False
    self._unicode_buf = ""
```

**Step 2: Simplify `write_file_block.py:163-167`.**

Now that `reset()` is guaranteed to exist, drop the `hasattr` guard. Keep the `try/except` with logging because `reset()` could theoretically raise (defensive caller contract — `write_file_block.py` should not crash if the extractor implementation is later changed):

```python
if self._extractor is not None:
    try:
        self._extractor.reset()
    except Exception:
        _log.debug("WriteFileBlock.reset_partial_state: extractor.reset() failed", exc_info=True)
```

### Behavior table

| Scenario | Before fix | After fix |
|----------|-----------|-----------|
| `reset()` called on fresh extractor | no-op (hasattr=False) | resets to initial state (already clean, safe) |
| `reset()` called mid-stream (state="in_string") | no-op; next feed continues stale parse | _state="seek", _buf="", fresh extraction |
| `reset()` called after state="done" | no-op; extractor permanently done | _state="seek"; extractor can extract next field |

### Tests (3)

- `tests/tui/test_partial_json.py::TestReset::test_reset_clears_buffer` — populate `_buf` and `_state` via `feed()`, call `reset()`, assert `extractor._buf == ""` and `extractor._state == "seek"`
- `tests/tui/test_partial_json.py::TestReset::test_reset_mid_string_state` — feed partial JSON until `_state == "in_string"`, call `reset()`, assert all four fields are at initial values (`_buf=""`, `_state="seek"`, `_escape_next=False`, `_unicode_buf=""`)
- `tests/tui/test_partial_json.py::TestReset::test_post_reset_decodes_fresh_json` — feed one complete JSON chunk (reaching `state="done"`), call `reset()`, then feed a fresh JSON chunk and assert `feed()` returns the new field content (not empty, not a continuation of the previous parse)

---

## CRL-5 — Document `_apply_write_to_log` constraint in `response_flow.py`

### Fix

The constraint comment in CRL-3's Fix section (above) is the only documentation change required. No additional changes to `response_flow.py` are needed — the existing comment at lines 1698-1701 already documents the accepted limitation; the CRL-3 fix text extends it to the docstring to make it discoverable at the call-site entry point.

No test required; documentation only.

---

## Implementation order

1. **CRL-4 first** — independent of CRL-1/CRL-2; adds `reset()` to `partial_json.py` and removes `hasattr` guard in `write_file_block.py`.
2. **CRL-1 second** — fixes `CopyableRichLog.clear()`. Must precede CRL-2 or the IL gate will fail on the old code.
3. **CRL-2 third** — adds ILCRL-1 invariant gate. Depends on CRL-1 passing.
4. **CRL-3/CRL-5 last** — documentation-only additions to `_apply_write_to_log` docstring. No code prerequisites.

---

## Test file layout

```python
# tests/tui/test_prose_log_reflow.py

class TestClearContract:           # 2 tests
    test_clear_resets_source_ops
    test_clear_resets_rendered_max_width

# Total: 2 tests
```

```python
# tests/tui/test_invariants.py  (additions)

class TestCRLClearContract:        # 1 test
    test_clear_resets_all_five_fields

# Addition total: 1 test
```

```python
# tests/tui/test_partial_json.py  (extensions)

class TestReset:                   # 3 tests
    test_reset_clears_buffer
    test_reset_mid_string_state
    test_post_reset_decodes_fresh_json

# Addition total: 3 tests
```

```python
# tests/tui/test_response_flow_rb1.py — no new tests (CRL-3 rejected)
```

All tests use direct instantiation or `types.SimpleNamespace` stubs. No full app
runs unless the widget requires a mounted DOM. `CopyableRichLog` tests must avoid
mounting (use attribute inspection; mock `super().clear()` if needed to isolate
field resets from Textual internals).

**Grand total: 6 new tests** (2 + 1 + 3).

---

## Success criteria

1. `CopyableRichLog.clear()` zeros all 5 fields (`_plain_lines`, `_line_links`, `_plain_replay_index`, `_source_ops`, `_rendered_max_width`).
2. ILCRL-1 invariant gate passes: `inspect.getsource(CopyableRichLog.clear)` contains all 5 field names.
3. `PartialJSONCodeExtractor.reset()` exists and is callable; calling it on a mid-stream extractor returns the extractor to `_state="seek"` with empty `_buf`.
4. `write_file_block.py::reset_partial_state` calls `_extractor.reset()` unconditionally (no `hasattr` guard); confirmed by code read.
5. `_apply_write_to_log`'s docstring includes the ImageSpan constraint warning, discoverable at the method definition in `response_flow.py`.
6. After `clear()` + rewrite on a `CopyableRichLog` instance, `len(_source_ops)` equals the number of lines written in the rewrite only (not doubled from pre-clear ops).

## Rejected alternatives

- **Replace `_log_texts` with a typed dataclass carrying a `kind` tag (CRL-3 original).** `_log_texts` holds only `Text` objects, not tuples. Extending it to `(text, source_op, kind)` tuples would touch all 4+ append sites and break existing parity assertions (`I-2`). The accepted-by-design limitation (no ImageSpan replay via `_apply_write_to_log`) already has a code comment; adding a docstring constraint is sufficient.
- **Make `clear()` cheaper by skipping `_source_ops` reset.** That's exactly the regression we're closing.
- **Delete `_apply_write_to_log` and force every dedup case to be in-place.** Loses ISPD-1's late-arriving idempotent-update path.
- **Remove the `try/except` from `reset_partial_state`.** Rejected: callers of `reset()` should not crash `reset_partial_state` if the extractor implementation is later replaced by a class whose `reset()` can raise. Logging with `_log.debug` is the correct defensive posture here.
