# Streaming Renderer — H2 Heading Rule Split Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue A (`2026-05-09-streaming-render-audit.md`)
**Test file:** `tests/tui/test_response_flow_heading_wrap.py`
**Estimated tests:** 8

---

## Summary

When a markdown heading (ATX `## …`) is followed immediately by a `---`
thematic rule in the model's output, the heading text and the rule appear as
two separate `write_with_source` calls to `CopyableRichLog`. Because
`StreamingBlockBuffer` holds every plain line for one-tick setext/table
lookahead, the `---` is delayed: the heading is emitted on one tick and the
rule on the next. When the heading text visually wraps (or the model emits the
heading content across multiple lines), this manifests as the rule appearing
*between* portions of the heading rather than below all of them.

**Observed in screenshots from the audit** (`2026-05-09-streaming-render-audit.md`,
§A):
```
🔥 Hacker News (where ppl who think theyre smart hang
─────────────────────────────────────────────────────
out)
─────────────────────────────────────────────────────
```

Fix: stash a pending ATX heading write inside the engine; when `_emit_rule` is
next called, combine heading + rule into **one** `write_with_source` call so
Textual cannot interleave them. If a turn ends with no following rule, drain the
stash in `flush()`.

This spec **does not** restore setext lookahead in the assistant flow. The
flush-per-line decision in `ReasoningFlowEngine.process_line`
(`response_flow.py:1786–1800`) stays.

---

## R-A1 — ATX heading + rule must be a single `write_with_source` call

### Problem

`hermes_cli/tui/response_flow.py`

`StreamingBlockBuffer._handle_line` (priority 4, `agent/rich_output.py:2168–2170`)
buffers every plain line for setext/table lookahead:

```python
old = self._pending
self._pending = line
return old   # None when buffer was empty
```

For the sequence `## Long heading` → `---`:

1. `process_line("## Long heading")` → `_block_buf.process_line` stores the
   heading in `_pending`; returns `None`; nothing is written yet.
2. `process_line("---")` → `StreamingBlockBuffer` checks the setext path:
   `_SETEXT_H2_RE.match("---")` is `True`, but
   `_is_heading_candidate("## Long heading")` returns `False`. The implementation
   at `agent/rich_output.py:1560` is:
   ```python
   return apply_block_line(pending) is pending
   ```
   `apply_block_line("## Long heading")` returns a **new** ANSI-styled string
   object, so the identity check (`is`) fails and `_is_heading_candidate`
   returns `False`. The setext branch takes the else path: returns
   `"## Long heading"` and sets `_pending = "---"`. `_dispatch_prose` receives
   the heading text and writes it via `write_with_source`.
3. The next `process_line` call → `_block_buf` returns `"---"` →
   `_is_horizontal_rule` fires → `_emit_rule()` → second `write_with_source`
   for the rule.

The two writes are separated by at least one streaming tick. When the heading
text visually wraps (viewport narrower than heading width) or the model emits
the heading content across multiple lines, the rule appears between content
segments rather than below them all.

There are **four** call sites where `_is_horizontal_rule` triggers `_emit_rule`
after a prose write:

| Call site | Method | Lines |
|-----------|--------|-------|
| CS-1 | `_dispatch_normal_state` | 1009–1010 |
| CS-2 | `_dispatch_prose` | 1212–1213 |
| CS-3 | `_emit_prose_line` | 1725–1726 |
| CS-4 | `_flush_block_buf` | 1761–1762 |

All four share the same pattern: heading text written in the `else` branch,
then `_emit_rule()` called on the NEXT tick (when the buffered `"---"` finally
surfaces).

### Fix

The fix adds a **deferred heading state** (`_pending_heading`) to
`ResponseFlowEngine` so that a heading write and its immediately following rule
write are collapsed into one `write_with_source` call.

**Step 1 — add state** in `_init_fields` (where all other engine fields are
initialised, near line 655):

```python
self._pending_heading: "tuple[Text, str] | None" = None
# (rich_text, plain) — stashed ATX heading awaiting possible rule merge
# String-quoted because response_flow.py has no `from __future__ import annotations`
# and Text is imported under TYPE_CHECKING.
```

Also add `_MD_HEADING_RE` at module level in `response_flow.py` alongside
`_HR_RE` (line 90):

```python
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)")  # mirrors agent.rich_output._MD_HEADING_RE
```

This follows the same local-copy pattern as `_HR_RE` — cross-importing a
private symbol from another module is fragile; defining locally keeps the
module self-contained.

**Step 2 — add `_flush_pending_heading`** (new private method on
`ResponseFlowEngine`):

```python
def _flush_pending_heading(self) -> None:
    """Write any stashed heading when the next write is not a rule."""
    if self._pending_heading is not None:
        rt, plain = self._pending_heading
        self._pending_heading = None
        self._sync_prose_log()    # refresh log reference before write
        self._write_prose(rt, plain)
```

`_sync_prose_log()` is called first so the write lands in the current prose
section, not the section that was active at stash time.

**Step 3 — add `_stash_or_commit_prose`** (new private method, for CS-2/CS-3/CS-4
which use `_commit_prose_line`):

```python
def _stash_or_commit_prose(
    self,
    block_result: str,   # raw markdown from StreamingBlockBuffer — BEFORE apply_block_line
    inline_ansi: str,    # post-apply_block_line ANSI string (for _commit_prose_line)
    rich_text: "Text",   # styled Text for the stash tuple
    plain: str,          # plain text
) -> None:
    """Stash if block_result is an ATX heading; otherwise flush+commit.

    In the heading branch, any *prior* stash is flushed first (preventing two
    consecutive ATX headings from silently discarding the first). In the
    non-heading branch, the prior stash is likewise flushed before committing
    prose — so either path leaves _pending_heading == None on exit.

    CONTRACT: block_result is the pre-apply_block_line() string. For streaming
    paths (CS-2/CS-3), this is the raw markdown returned by
    StreamingBlockBuffer.process_line(). For the flush path (CS-4), this is
    the output of StreamingBlockBuffer.flush().splitlines(). Setext-promoted
    headings and rendered table lines from flush() begin with ESC (ANSI-
    rendered by the buffer) — those do NOT match _MD_HEADING_RE and pass
    through to _commit_prose_line as prose. Plain ATX headings and plain
    prose lines come out of flush() as raw markdown and MAY match
    _MD_HEADING_RE — that is the intended stash trigger for CS-4.
    """
    if _MD_HEADING_RE.match(block_result):
        self._flush_pending_heading()   # drain any prior stash before replacing
        self._pending_heading = (rich_text, plain)
    else:
        self._flush_pending_heading()
        self._commit_prose_line(inline_ansi, plain)
```

CS-1 (`_dispatch_normal_state`) uses `_write_prose` directly (not
`_commit_prose_line`) — it does not participate in InlineCodeFence buffering.
CS-1's heading detection is inlined rather than using this method (see Step 5,
CS-1).

**Step 4 — update `_emit_rule`** (lines 1746–1750). Replace with:

```python
def _emit_rule(self) -> None:
    self._sync_prose_log()
    rule = _make_rule(self._prose_log)
    if self._pending_heading is not None:
        rt, plain = self._pending_heading
        self._pending_heading = None
        combined = rt.copy()
        combined.append("\n")          # newline inherits no explicit style (acceptable: invisible)
        combined.append_text(rule)     # adds dim rule Text with its style preserved
        self._commit_to_log(combined, plain + "\n---")
    else:
        self._commit_to_log(rule, "---")   # no stashed heading — emit rule standalone
```

`_commit_to_log` (line 730) maintains `_log_texts`, `_log_plains`, and `_logical_index` in
parallel with each write (R-B1 contract). Calling `self._prose_log.write_with_source` directly
would skip that tracking and cause index drift for late-arriving callbacks. Both branches must
go through `_commit_to_log`.

`rt.copy()` preserves all Rich `Style` spans from the heading. `.append("\n")`
inherits the Text's base style (if any); since the character is invisible, this
is acceptable. `.append_text(rule)` appends the dim rule with its own style.

Note: `_sync_prose_log()` is called at the top (existing pattern). The rule
width is computed at emit time from the then-current prose log. If
`_sync_prose_log()` returns a different section than when the heading was stashed,
the heading's `rich_text` (computed at stash time) lands in the new section.
This is a pre-existing limitation shared by all prose writes and is not a
regression introduced by this spec.

Test note: tests that patch `engine._prose_log.write_with_source = MagicMock()`
still work correctly — `_commit_to_log` delegates to `self._prose_log.write_with_source`
internally, so the mock is called exactly once for the combined write. Call-count
assertions (`mock.call_count == 1`) remain valid.

**Step 5 — wire the stash at all four call sites**

The heading detection must always use the **pre-`apply_block_line`** string.

- **CS-1** (`_dispatch_normal_state`, lines 1009–1015): CS-1 uses `_write_prose`
  (not `_commit_prose_line`), so inline the check rather than using
  `_stash_or_commit_prose`. Replace the `else` branch (lines 1011–1015) with:
  ```python
  else:
      block_ansi = apply_block_line(block_result)
      inline_ansi = apply_inline_markdown(block_ansi)
      plain = _strip_ansi(inline_ansi)
      rich_text = Text.from_ansi(_normalize_ansi_for_render(inline_ansi))
      if _MD_HEADING_RE.match(block_result):
          self._flush_pending_heading()
          self._pending_heading = (rich_text, plain)
      else:
          self._flush_pending_heading()
          self._write_prose(rich_text, plain)
  ```

- **CS-2** (`_dispatch_prose`, lines 1230–1245 approx.): The current code at the
  end of `_dispatch_prose` (after `apply_block_line` → `apply_inline_markdown`
  → `plain` → `rich_text` are computed) is:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._commit_prose_line(inline_ansi, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  Replace the inner `_commit_prose_line` call while preserving the emoji guard:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._stash_or_commit_prose(block_result, inline_ansi, rich_text, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  `block_result` is the value returned by `_block_buf.process_line(raw)` near
  the top of `_dispatch_prose` (line 1212 area), before `apply_block_line` is
  called.

- **CS-3** (`_emit_prose_line`, lines 1725–1734): Same structure as CS-2. The
  current end of `_emit_prose_line` is:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._commit_prose_line(inline_ansi, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  Replace the inner call while preserving the emoji guard:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._stash_or_commit_prose(block_result, inline_ansi, rich_text, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  `block_result` is the value returned by `_block_buf.process_line(raw)` at
  the top of `_emit_prose_line` (line 1719 area).

- **CS-4** (`_flush_block_buf`, lines 1761–1784): The loop iterates `lines_out`
  (from `_block_buf.flush()`); `line` is the pre-`apply_block_line` string.
  The current end of the loop body is:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._commit_prose_line(inline_ansi, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  Replace:
  ```python
  if not self._write_prose_inline_emojis(rich_text, plain):
      self._stash_or_commit_prose(line, inline_ansi, rich_text, plain)
  else:
      self._flush_code_fence_buffer()
  ```
  `line` (the loop variable, from `_block_buf.flush()`) is passed as
  `block_result`. Pre-rendered setext ANSI strings (which begin with ESC, not
  `#`) will not match `_MD_HEADING_RE` — they pass through to
  `_commit_prose_line` as prose, which is correct.

**Step 6a — `_flush_pending_heading` guards in non-stash write paths**

Add `self._flush_pending_heading()` immediately before the first
`write_with_source` (or `write_prose`) call in each site below, to prevent a
stashed heading from being emitted after content that should follow it:

- `_render_cite_dim` (def line 905) — also covers `_drain_cite_partial` calls,
  since `_drain_cite_partial` delegates to `_render_cite_dim`
- `_render_footnote_section` (def line 1527)
- `_flush_code_fence_buffer` (def line 1683, before the fence buffer loop)
- `_write_prose_inline_emojis` (def line 1328): add `self._flush_pending_heading()`
  before the `prose_log.write_inline(spans)` call at line 1372, which is after
  the `if not found_image: return False` guard at line 1366–1367. The guard only
  fires when an emoji image is actually being written (i.e., `found_image` is
  True). This handles the case where a heading line with inline emoji images
  takes the emoji path (CS-4's `_write_prose_inline_emojis` returning `True`)
  instead of `_stash_or_commit_prose`
- `_dispatch_normal_state` inline-label path (line 1086): add
  `self._flush_pending_heading()` immediately before `self._write_prose(...)` in
  the inline-label branch. This branch calls `_flush_block_buf()` at line 1081
  (which may stash via CS-4) then writes prose at line 1086:
  ```python
  self._flush_block_buf()
  label = f"{inline_label[0]}:"
  block_ansi = apply_block_line(label)
  inline_ansi = apply_inline_markdown(block_ansi)
  plain = _strip_ansi(inline_ansi)
  self._flush_pending_heading()          # ← add this guard
  self._write_prose(Text.from_ansi(_normalize_ansi_for_render(inline_ansi)), plain)
  ```
- `_emit_complete_code_block` (def line 1808): add `self._flush_pending_heading()`
  at the top of the method, before `_open_code_block` is called. The
  `was_pending_code_intro` path in `_dispatch_normal_state` calls
  `_flush_block_buf()` at line 988 (which may stash a heading via CS-4) then
  immediately calls `_emit_complete_code_block` at line 989. Without a guard,
  the heading write lands in the prose log AFTER the code block widget is
  mounted, which inverts the intended document order.
- `_flush_math_block` (def line 1571): add `self._flush_pending_heading()` before
  the first synchronous `_commit_to_log` call (lines 1585 / 1595)
  — `_flush_math_block` is always preceded by a `_flush_block_buf()` call that
  may stash a heading via CS-4; the async worker path (`_mount_math_unicode`)
  arrives after `flush()` has already drained `_pending_heading` and needs no
  additional guard

**Step 6b — drain `_pending_heading` in `flush()`**

The full `flush()` end sequence (lines 1487–1496) is:

```python
self._flush_block_buf()                         # first call (line 1487)
if self._pending_source_line is not None:       # lines 1488–1491
    pending = self._pending_source_line
    self._pending_source_line = None
    self._emit_prose_line(pending)
# Flush any prose pending in StreamingBlockBuffer (setext, tables)
self._flush_block_buf()                         # second call (line 1493)
self._flush_code_fence_buffer()                 # line 1494
self._drain_cite_partial()                      # line 1495
self._render_footnote_section()                 # line 1496
```

Insert `_flush_pending_heading()` immediately after the **second**
`_flush_block_buf()` call (line 1493) and before `_flush_code_fence_buffer()`:

```python
self._flush_block_buf()                         # first call
if self._pending_source_line is not None:
    pending = self._pending_source_line
    self._pending_source_line = None
    self._emit_prose_line(pending)
self._flush_block_buf()                         # second call
self._flush_pending_heading()                   # drain heading stashed with no following rule
self._flush_code_fence_buffer()
self._drain_cite_partial()
self._render_footnote_section()
```

This placement (before `_flush_code_fence_buffer`) also precedes
`_drain_cite_partial` and `_render_footnote_section`, so a single drain covers
all subsequent non-stash write paths in `flush()`. The guards added in Step 6a
to `_render_cite_dim` and `_render_footnote_section` provide defence-in-depth
but the drain in `flush()` is the primary mechanism for turn-end draining.

Without this, a heading that is the **last line of a turn** (no `---` following
it) is stashed by CS-4 during the final `_flush_block_buf`, then silently
dropped.

**Subclass note:** `ReasoningFlowEngine._emit_rule` (lines 1900–1901) is:

```python
def _emit_rule(self) -> None:
    super()._emit_rule()
```

It delegates entirely to the base class `_emit_rule`, which now handles
`_pending_heading`. No change to `ReasoningFlowEngine`.

The setext-as-two-prose-lines regression for `ReasoningFlowEngine` is covered
by the pre-existing `test_reasoning_engine_setext_renders_as_two_prose_lines`
in `test_streaming_engine_safety.py` (not in this spec's 8 tests).

### Behaviour table

| Input sequence (ResponseFlowEngine unless noted) | Expected outcome |
|--------------------------------------------------|------------------|
| `"## Short"` → `"---"` → any line               | 1 `_commit_to_log` call (1 `write_with_source` when tested via patch): combined `Text` with `"Short"` before `"─"` |
| `"## " + "x " * 40` → `"---"` → any line        | 1 `_commit_to_log` call — heading + rule in same payload |
| `"---"` alone (no preceding heading) → any line  | 1 `_commit_to_log` call: `_make_rule` width of `"─"` chars; no `"\n"`; `_pending_heading is None` |
| `"## H1"` → `"## H2"` → `"---"` → any line      | H1 flushed standalone (1 write); H2 + rule combined into 1 write |
| `"## Final"` → `engine.flush()` (no `---`)       | 1 `write_with_source` call: heading text only, no `"─"` chars (drain via 6b) |
| `"## Heading :fire:"` → `"---"` (heading with inline emoji) | 2 separate writes: `_write_prose_inline_emojis` returns `True` for the heading, bypassing `_stash_or_commit_prose` — heading is emitted directly; rule is emitted separately on the next tick. **Known limitation**: inline-emoji headings are not merged with their following rule. The Step 6a guard in `_write_prose_inline_emojis` only flushes a prior stash; it does not stash the current emoji-heading. |
| `"## Heading\n======"` (setext, ReasoningFlowEngine) | Unchanged: `ReasoningFlowEngine` per-line flush causes setext to render as two separate prose lines; `_pending_heading` not set — setext-promoted string from `StreamingBlockBuffer` begins with ESC, not `#`, so `_MD_HEADING_RE` does not match |

**Rule width**: standalone `---` continues to use `_make_rule(self._prose_log)`
width. The heading-width cap is out of scope for this spec.

### Tests (8)

Tests in `TestHeadingRuleGrouping` (except
`test_setext_in_base_engine_promotes_to_single_write_no_stash`) patch
`engine._prose_log.write_with_source` with `MagicMock()` to capture calls.
`test_setext_in_base_engine_promotes_to_single_write_no_stash` uses the live
`_prose_log` stub's `_plain_lines` accumulator and does NOT patch
`write_with_source`. `ReasoningFlowEngine` tests use `_make_reasoning_engine()`
from `test_streaming_engine_safety.py`; `engine._prose_log` is a
`_DimRichLogProxy` — patching its `write_with_source` intercepts calls at the
proxy level before dim-italic wrapping; `styled` (positional arg 0) is the
pre-wrap `Text` assembled in `_emit_rule`.

For `ResponseFlowEngine`, the `"---"` is delayed by one tick. Tests must supply
a third line to trigger the rule emit:

```python
engine.process_line("## Short")   # buffered in StreamingBlockBuffer
engine.process_line("---")        # → heading returned; stashed; "---" buffered
engine.process_line("next")       # → "---" returned → _emit_rule fires
```

---

**`test_h2_short_emits_single_grouped_write`**

Arrange: `make_engine()`; patch `engine._prose_log.write_with_source = MagicMock()`.  
Act: `process_line("## Short")` → `process_line("---")` → `process_line("x")`.  
Assert after all three calls: `mock.call_count == 1` (the `"x"` line is still
buffered in `StreamingBlockBuffer` and has not produced a write);
`mock.call_args_list[0][0][0]` (first positional arg of first call) is a `Text`
whose `.plain` contains `"Short"` before `"─"`.

---

**`test_h2_wrapping_emits_single_grouped_write`**

Same setup, heading = `"## " + "x " * 40` (320 chars, wider than any test
viewport).  
Act same three-call sequence.  
Assert after all three calls: `mock.call_count == 1`;
`mock.call_args_list[0][0][0].plain` contains the heading text substring and
`"─"`, in that order.

---

**`test_h2_grouped_write_text_contains_rule_below_text`**

Arrange + act same as `test_h2_short_emits_single_grouped_write`.  
Assert:

```python
payload: Text = mock_write.call_args_list[0][0][0]
assert "\n" in payload.plain, "newline must separate heading from rule"
newline_pos = payload.plain.index("\n")
rule_pos = payload.plain.index("─")       # U+2500; _make_rule (response_flow.py:259)
                                           # produces Text("─" * w, style="dim")
assert newline_pos < rule_pos, "rule chars must be after the newline"
assert "─" not in payload.plain[:newline_pos], "no rule chars before the newline"
```

---

**`test_hr_alone_unchanged`**

Arrange: `make_engine()`; patch `_prose_log.write_with_source = MagicMock()`.  
Act: `process_line("---")` → `process_line("x")`. Do NOT call `engine.flush()`.  
`"---"` is buffered by `StreamingBlockBuffer` during `process_line("---")`.
During `process_line("x")`, `StreamingBlockBuffer` returns `"---"` →
`_emit_rule()` fires. `"x"` is buffered but not yet written.  
Assert after both calls: `mock.call_count == 1`;
`mock.call_args_list[0][0][0].plain` consists entirely of `"─"` chars, no
`"\n"`; `engine._pending_heading is None`.

---

**`test_setext_in_base_engine_promotes_to_single_write_no_stash`**

Arrange: `make_engine()`. Do NOT patch `write_with_source`.  
Act:

```python
engine.process_line("Heading")   # buffered for setext lookahead
engine.process_line("=====")     # setext H1 — promoted to one styled write
engine.flush()
```

Assert: `log._plain_lines` (the `CopyableRichLog` stub returned as the second
element by `make_engine()`) has exactly 1 entry containing `"Heading"` (the
promoted setext heading); no entry contains `"====="`;
`engine._pending_heading is None`. The setext-promoted string from
`StreamingBlockBuffer` begins with ESC, not `#`, so `_MD_HEADING_RE` does not
match and `_pending_heading` is never set.

(`log._plain_lines` is the idiomatic access pattern in
`test_response_flow.py` — use the `log` return value from `make_engine()`,
not `engine._prose_log._plain_lines`, though they refer to the same object.)

---

**`test_h2_rule_triggered_by_flush_emits_single_grouped_write`**

This test verifies that `engine.flush()` triggers `_emit_rule` via
`_flush_block_buf`, producing a merged write. The drain of an orphaned heading
(heading with no rule) is covered by `test_heading_at_turn_end_no_rule_is_emitted`.

Arrange: `make_engine()`; patch `_prose_log.write_with_source = MagicMock()`.  
Act:

```python
engine.process_line("## End heading")   # buffered in StreamingBlockBuffer
engine.process_line("---")              # buffer returns heading → CS-2 (_dispatch_prose) stashes it;
                                        # "---" buffered in StreamingBlockBuffer
engine.flush()                          # first _flush_block_buf() (line 1487) returns "---" → _emit_rule merges stash
```

Assert: `mock.call_count == 1`;
`mock.call_args_list[0][0][0].plain` contains `"End heading"` before `"─"`.

---

**`test_heading_at_turn_end_no_rule_is_emitted`**

Arrange: `make_engine()`; patch `_prose_log.write_with_source = MagicMock()`.  
Act:

```python
engine.process_line("## Final heading")   # buffered
engine.flush()                            # _flush_block_buf stashes heading;
                                          # flush() calls _flush_pending_heading()
```

Assert: `mock.call_count == 1`;
`mock.call_args_list[0][0][0].plain` contains `"Final heading"` and does NOT
contain `"─"` (heading emitted alone, no rule merged).

---

**`test_reasoning_engine_h2_uses_same_grouped_write`**

Arrange: duplicate the `_make_reasoning_engine()` helper from
`test_streaming_engine_safety.py` into the new test file (copy the MagicMock
wiring, do not import across test modules). Patch `engine._prose_log.write_with_source = MagicMock()`.  
Act: In `ReasoningFlowEngine`, every `process_line` is followed by
`_flush_block_buf`, so only two calls needed:

```python
engine.process_line("## Reason heading")   # → flushed immediately → stashed
engine.process_line("---")                 # → "---" flushed → _emit_rule
```

Assert: `mock.call_count == 1`;
`mock.call_args_list[0][0][0].plain` contains `"Reason heading"` before `"─"`.

---

## Implementation order

1. Add `_pending_heading` state in `_init_fields`; add module-level
   `_MD_HEADING_RE = re.compile(...)` (local copy, no behaviour change yet).
2. Add `_flush_pending_heading` (with `_sync_prose_log()` call) and
   `_stash_or_commit_prose` methods.
3. Update `_emit_rule` to merge `_pending_heading` when present.
4. Wire CS-2 (`_dispatch_prose`) — primary streaming path; run
   `test_h2_short_emits_single_grouped_write`.
5. Wire CS-4 (`_flush_block_buf`); run
   `test_h2_rule_triggered_by_flush_emits_single_grouped_write`.
6. Wire CS-1 (`_dispatch_normal_state`, inlined) and CS-3 (`_emit_prose_line`).
7a. Add `_flush_pending_heading` guards in: `_render_cite_dim`,
    `_render_footnote_section`, `_flush_code_fence_buffer`,
    `_write_prose_inline_emojis`, `_emit_complete_code_block`.
7b. Add `_flush_pending_heading()` drain in `flush()` after the second
    `_flush_block_buf()` call (before `_flush_code_fence_buffer`); run
    `test_heading_at_turn_end_no_rule_is_emitted`. This placement precedes
    `_drain_cite_partial` and `_render_footnote_section`, covering all
    subsequent non-stash write paths in `flush()`.
8. Run all 8 new tests + existing targeted suite
   (`test_response_flow.py`, `test_streaming_engine_safety.py`,
   `test_response_flow_refactor.py`).

---

## Test file layout

```python
# tests/tui/test_response_flow_heading_wrap.py

class TestHeadingRuleGrouping:   # 7 tests
    test_h2_short_emits_single_grouped_write
    test_h2_wrapping_emits_single_grouped_write
    test_h2_grouped_write_text_contains_rule_below_text
    test_hr_alone_unchanged
    test_setext_in_base_engine_promotes_to_single_write_no_stash
    test_h2_rule_triggered_by_flush_emits_single_grouped_write
    test_heading_at_turn_end_no_rule_is_emitted

class TestReasoningEngineParity:  # 1 test
    test_reasoning_engine_h2_uses_same_grouped_write

# Total: 8 tests
```

Tests in `TestHeadingRuleGrouping` (except the setext test) use a stub
`_prose_log` with `write_with_source` mocked; no full app mount needed.
`test_setext_in_base_engine_promotes_to_single_write_no_stash` reads
`_plain_lines` from the live stub log.
