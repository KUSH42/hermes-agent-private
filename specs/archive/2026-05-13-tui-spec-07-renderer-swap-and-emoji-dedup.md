# TUI Spec 07 — Renderer-swap revert + emoji-image dedup chokepoints

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (STR-1, STR-2, STR-3, STR-4, STR-10, STR-15)
**Severity:** HIGH (STR-1..3); MED (STR-4, STR-10, STR-15)
**Test file:** `tests/tui/test_streaming_pipeline_gaps.py`
**Estimated tests:** 12

---

## Summary

Six streaming-pipeline correctness gaps:
(1) `_swap_renderer` "revert" on double-failure restores the wrong renderer because `saved_renderer` is captured after the first assignment, not before it.
(2) `_write_prose_inline_emojis` bypasses the ISPD-1 dedup gate and `_assert_log_invariant` on its own-commit path.
(3) Stashed headings are dropped before fence-open, block-math-open, and indented-code-start branches because `_flush_pending_heading` is not called.
(4) Footnote bodies and the InlineCodeFence mount-fallback commit `:shortcode:` tokens intact.
(5) `_emit_rule`'s dup ring receives only the heading key, not the combined heading+rule key, so cross-commit dedup misses.
(6) The prefix-extension rewrite in `_write_prose_inline_emojis` routes through `_apply_write_to_log`, which is contractually forbidden for inline-image lines.

---

## STR-1 [HIGH] — `_swap_renderer` revert is a lie

### Problem

`tool_panel/_completion.py:259-289`. At line 262 `self._body_pane._renderer = renderer` runs unconditionally before the `try` block. When `renderer.build_widget()` raises, the fallback block at line 277 captures `saved_renderer = self._body_pane._renderer` — but this now points to the failed `renderer` (already assigned at 262), not the original pre-swap renderer. The line-288 "revert" restores `renderer` to itself. The log message "reverting to previous renderer" is false: no prior renderer is restored.

**Precondition:** `_body_pane` is mounted and has an existing `_renderer` (call it `renderer0`).

**Postcondition (intended):** if `renderer1.build_widget()` fails AND `fallback.build_widget()` also fails, then `_body_pane._renderer` must be `renderer0`, not `renderer1`.

### Fix

Move the assignment inside the `try` block so it only executes after `build_widget()` succeeds. Capture the original renderer before any assignment:

```python
renderer = new_renderer_cls(payload, cls_result, app=self.app)
# Capture the live renderer BEFORE any swap attempt.
saved_renderer = self._body_pane._renderer
try:
    new_widget = renderer.build_widget()
    self._body_pane._renderer = renderer  # only on success
except Exception:
    _log.exception(
        "_swap_renderer: build_widget failed for %r; falling back to FallbackRenderer",
        type(renderer).__name__,
    )
    # ... view_state.failed_renderer_classes update (unchanged) ...
    fallback = FallbackRenderer(payload, fallback_cls, app=self.app)
    fell_back = False
    try:
        new_widget = fallback.build_widget()
        self._body_pane._renderer = fallback  # only on success
        fell_back = True
    except Exception:
        _log.warning(
            "_swap_renderer: fallback build_widget also raised; reverting to previous renderer",
            exc_info=True,
        )
        self._body_pane._renderer = saved_renderer  # truly the original
        return
```

Note: the `saved_renderer` capture is the only structural change. The `view_state.failed_renderer_classes` update and the `FallbackRenderer` import/instantiation remain in the `except` block unchanged.

### Behavior table

| Scenario | `renderer1.build_widget()` | `fallback.build_widget()` | `_body_pane._renderer` after | Widget mounted |
|---|---|---|---|---|
| Normal success | succeeds | not called | `renderer1` | `renderer1`'s widget |
| Primary fails, fallback succeeds | raises | succeeds | `fallback` | fallback's widget |
| Both fail | raises | raises | `saved_renderer` (original `renderer0`) | unchanged |

### Tests (2)

- `test_swap_renderer_revert_on_double_failure` — set up `body_pane._renderer = renderer0`; make `renderer1.build_widget()` raise; make `FallbackRenderer.build_widget()` raise; call `_swap_renderer`; assert `body_pane._renderer is renderer0`.
- `test_swap_renderer_fallback_success` — `renderer1.build_widget()` raises; `FallbackRenderer.build_widget()` succeeds; assert `body_pane._renderer is fallback_instance` (not `renderer1`, not `renderer0`).

---

## STR-2 [HIGH] — emoji-image write bypasses ISPD-1 dedup + log invariant

### Problem

`response_flow.py:1690-1701` (own-commit branch in `_write_prose_inline_emojis`). When a line has emoji and no prefix-extension match, the method calls `prose_log.write_inline(spans)` and manually appends to `_log_texts`/`_log_plains`. It does NOT call `_commit_to_log`, so:
1. ISPD-1 trailing-emoji dedup (lines 910-925) never fires on this line.
2. `_assert_log_invariant` is never called.
3. The dup-body ring at lines 1700-1701 is populated manually but may diverge in normalization from `_commit_to_log`'s own ring-append at line 984.

Routing through `_commit_to_log` directly is contractually forbidden for inline-image lines because `_commit_to_log` calls `write_with_source` (which renders Text into Strip segments), not `write_inline` (which preserves ImageSpan objects). The `_apply_write_to_log` docstring at line 948 documents this constraint explicitly.

**Precise fix required:** add a new chokepoint `_commit_to_log_inline` that (a) runs the ISPD-1 dedup check and (b) calls `_assert_log_invariant`, while still writing via `write_inline`. Do NOT route ImageSpan lines through `_commit_to_log`.

### Fix

Add `_commit_to_log_inline(self, spans, rich_text, plain)` immediately after `_commit_to_log`:

```python
def _commit_to_log_inline(
    self,
    spans: "list[object]",
    rich_text: "Text",
    plain: str,
) -> None:
    """Variant of _commit_to_log for inline-image lines.

    Preserves ImageSpan objects via write_inline instead of write_with_source.
    Runs ISPD-1 dedup check and _assert_log_invariant.
    MUST NOT call _commit_to_log (would lose ImageSpans).
    """
    # ISPD-1: trailing-emoji-tolerant dedup — same gate as _commit_to_log
    if self._log_plains:
        last = self._log_plains[-1]
        norm_last = _normalise_trailing_emoji(last)
        norm_incoming = _normalise_trailing_emoji(plain)
        if (norm_last != last or norm_incoming != plain) and norm_last == norm_incoming:
            if len(plain) > len(last):
                self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
            _log.debug(
                "ISPD-1 (inline): trailing-emoji dup; len_last=%d len_new=%d",
                len(last), len(plain),
            )
            return
    self._prose_log.write_inline(spans)
    self._log_texts.append(rich_text)
    self._log_plains.append(plain)
    self._logical_index += 1
    self._last_prose_idx = self._logical_index - 1
    self._guard_last_plain = plain
    if len(plain) >= _DUP_BODY_MIN_LEN:
        self._dup_body_ring.append(_normalise_trailing_emoji(plain))
    self._assert_log_invariant("_commit_to_log_inline")
```

In `_write_prose_inline_emojis`, replace the entire `else:` clause body (lines 1690-1701) — from `prose_log.write_inline(spans)` through the `_dup_body_ring.append` — with a single call:

```python
else:
    self._commit_to_log_inline(spans, rich_text, plain)
```

Delete lines 1690-1701 in their entirety (the `write_inline`, `_log_texts.append`, `_log_plains.append`, `_logical_index += 1`, `_last_prose_idx` assignment, `_guard_last_plain` assignment, and `_dup_body_ring.append`). All of these are now handled inside `_commit_to_log_inline`.

Note: the SECT-2 blank-inject block (lines 1665-1679) and `_flush_pending_heading()` call (line 1681) are correct as-is and remain before the new chokepoint call. The `_prose_callback` invocation (lines 1707-1711) also remains after.

### Behavior table

| Incoming line | Dedup condition | Result |
|---|---|---|
| New distinct line | no match in ring | `write_inline` called; appended to log |
| Trailing-emoji variant of prev line, same or shorter | ISPD-1 fires | dropped; no write |
| Trailing-emoji variant of prev line, longer | ISPD-1 fires | prev entry replaced via `_apply_write_to_log` (loses ImageSpans on prev, acceptable per audit) |
| Prefix-extension of prev line | handled by existing `prev_idx` branch (lines 1683-1688) | unchanged |

### Tests (2)

- `test_emoji_own_commit_calls_assert_log_invariant` — spy on `_assert_log_invariant`; feed a line with an image emoji through `_write_prose_inline_emojis` on the own-commit path; assert spy was called exactly once with site `"_commit_to_log_inline"`.
- `test_emoji_own_commit_ispd1_dedup` — commit plain `"hello 🚀"` via `_commit_to_log`; then feed `"hello ✅"` (emoji variant, same normalised key) through `_write_prose_inline_emojis`; assert `_log_plains` has length 1 (deduplicated, not 2).

---

## STR-3 [HIGH] — stashed heading dropped out of order

### Problem

`response_flow.py`, method `_dispatch_normal_state`. Three branches transition away from NORMAL state without first flushing the stashed heading:

1. **Block-math open** (line 1318): `block_math_open_with_head` matches → transitions to `IN_MATH`. `_flush_pending_heading` is not called. When `_flush_math_block` eventually fires (end of math), its internal `_flush_pending_heading()` calls run then — rendering order becomes `math_result … heading`.
2. **Fence open** (line 1329): `is_fence_open` matches → transitions to `IN_CODE`. `_flush_pending_heading` is not called here. The heading stash is drained at the next prose write.
3. **Indented-code start** (line 1358): `is_indented_code` matches → transitions to `IN_INDENTED_CODE`. `_flush_pending_heading` is not called.

Note: the one-line math branch (line 1311) calls `_flush_math_block(oneline)` which calls `_flush_pending_heading()` internally — this case is already correct and does NOT need a change.

Note: the `inline_label` branch (line 1368) already calls `_flush_pending_heading()` at line 1379 — already correct.

### Fix

Insert `self._flush_pending_heading()` immediately after `self._flush_block_buf()` in the three affected branches:

**Block-math open** (after line 1320):
```python
open_with_head = self._clf.block_math_open_with_head(raw)
if open_with_head is not None:
    self._flush_code_fence_buffer()
    self._flush_block_buf()
    self._flush_pending_heading()  # ADD
    self._math_lines = []
    ...
```

**Fence open** (after line 1333):
```python
fence = self._clf.is_fence_open(raw)
if fence is not None:
    lang, fchar, fdepth = fence
    self._flush_code_fence_buffer()
    self._flush_block_buf()
    self._flush_pending_heading()  # ADD
    self._state = "IN_CODE"
    ...
```

**Indented-code start** (after line 1361):
```python
indent_content = self._clf.is_indented_code(raw)
if indent_content is not None and self._prev_raw.strip() == "":
    self._flush_code_fence_buffer()
    self._flush_block_buf()
    self._flush_pending_heading()  # ADD
    self._state = "IN_INDENTED_CODE"
    ...
```

### Behavior table

| Input sequence | Before fix (log order) | After fix (log order) |
|---|---|---|
| `# Heading\n\n```py\ncode\n``` ` | `code … heading+rule` | `heading+rule … code` |
| `# Heading\n\n    indented_code` | `indented_code … heading+rule` | `heading+rule … indented_code` |
| `# Heading\n\n$$\nlatex\n$$` | `math_result … heading+rule` (for multi-line math open) | `heading+rule … math_result` |
| `# Heading\n\n$$latex$$` (one-line) | already correct (no change) | unchanged |

### Tests (2)

- `test_heading_flushed_before_fence` — feed `"# Title\n\n```py\ncode\n```"`; assert `_log_plains[0]` is `"Title"` (or heading text) and `_log_plains[1]` contains the code content; heading index < code index.
- `test_heading_flushed_before_indented_code` — feed `"# Title\n\n    indented_code"`; assert heading commits before the indented-code block in log order.

---

## STR-4 [MED] — footnote / fence-fallback bypass shortcode substitution

### Problem

Two commit sites write `:shortcode:` tokens intact to the log:

1. **Footnote body** (`_render_footnote_section`, line 1881): `styled_body = Text.from_ansi(apply_inline_markdown(body))` is built from raw `body` string without calling `_substitute_unicode_shortcodes`. The `_commit_to_log` call at line 1886 receives the unsubstituted text.
2. **InlineCodeFence mount-fallback prose** (`_flush_code_fence_buffer`, lines 2077-2083): Both `_commit_to_log` calls (fallback at line 2078 and single-line at line 2083) pass the raw ANSI string without shortcode substitution.

### Fix

**Footnote fix** — in `_render_footnote_section`, after building `styled_body` and before constructing `line`, apply substitution. The plain body is `sup + " " + body`; substitute on both:

```python
styled_body = Text.from_ansi(apply_inline_markdown(body))
plain_body = sup + " " + body
styled_body, plain_body = _substitute_unicode_shortcodes(
    plain_body, Text() + Text(sup + " ", style=ref_style) + styled_body,
    self._emoji_registry,
)
# then build line from substituted parts
```

Simpler alternative (less coupling): apply substitution to `body` before passing to `apply_inline_markdown`:

```python
body_plain = body
body_rt = Text(body)
body_plain, body_rt = _substitute_unicode_shortcodes(body_plain, body_rt, self._emoji_registry)
styled_body = Text.from_ansi(apply_inline_markdown(body_plain))
```

Pick the simpler alternative. The plain string committed to `_dup_trace` and `_commit_to_log` should use `sup + " " + body_plain`.

**Fence-fallback fix** — in `_flush_code_fence_buffer`, apply `_substitute_unicode_shortcodes` before each `_commit_to_log` call. `strip_ansi` and `_substitute_unicode_shortcodes` are already imported at module level in `response_flow.py` — no new imports needed:

```python
for line in buf:
    self._dup_trace("ansi_block_fallback", line)
    rt = Text.from_ansi(line)
    plain = strip_ansi(line)
    plain, rt = _substitute_unicode_shortcodes(plain, rt, self._emoji_registry)
    self._commit_to_log(rt, plain)
```

Apply the same pattern to the single-line prose path (line 2083).

### Tests (2)

- `test_footnote_shortcode_substituted` — feed `"[^1]: see :rocket: for context"`; call `flush()`; assert `_log_plains` contains a line with `"🚀"`, not `":rocket:"`.
- `test_fence_fallback_shortcode_substituted` — force InlineCodeFence mount to raise; feed a line `:fire:`; assert committed plain contains `"🔥"` not `":fire:"`.

---

## STR-10 [MED] — `_emit_rule` heading+rule combined key not added to dup ring

### Problem

`response_flow.py:2121-2131`. When `_pending_heading` is set and `_emit_rule` combines heading + rule into one `_commit_to_log` call (line 2128), the dup ring at line 2131 receives only `heading_key` (from the heading plain). The combined `plain + "\n---"` string is never added. A subsequent turn that emits heading + rule with the same heading text would pass the CSDP-2.B ring check at line 2115 (since `heading_key` is in the ring), but a solo heading emitted on turn 3 without the rule would also be suppressed when it should not be.

More critically: a turn that emits the same heading+rule combination is not fully de-duplicated because `_dup_body_ring` only has the heading key, not the combined key. The CSDP-2.B check (line 2115) uses `heading_key` as the lookup key, so it does suppress re-emission of the same heading+rule combination — but it also inadvertently suppresses a standalone heading that shares the same heading text on a later turn.

**Decision:** append the combined key (normalised `plain + "\n---"`) to the ring in addition to `heading_key`, so both the heading and the heading+rule composite are independently ring-tracked. This allows future solo headings with the same text to be correctly emitted.

### Fix

After the existing ring-append at line 2131, add a second append for the combined key:

```python
# CSDP-2.A Part 3: add heading to ring so future duplicates are caught
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(heading_key)
    combined_key = _normalise_trailing_emoji(plain + "\n---")  # ADD
    self._dup_body_ring.append(combined_key)                   # ADD
```

### Tests (2)

- `test_emit_rule_combined_key_in_ring` — emit heading `"## Title"` + rule; assert `_dup_body_ring` contains both `_normalise_trailing_emoji("## Title")` and `_normalise_trailing_emoji("## Title\n---")`.
- `test_emit_rule_solo_heading_not_suppressed_after_rule` — emit heading+rule on turn 1; record `len_before = len(_log_plains)`; emit solo heading `"## Title"` on turn 2 (no rule); assert `len(_log_plains) == len_before + 1` and `_log_plains[-1]` contains `"Title"`.

---

## STR-15 [LOW] — `_apply_write_to_log` used on inline-image line

### Problem

`response_flow.py:1688`. The prefix-extension branch in `_write_prose_inline_emojis`:

```python
if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
    self._apply_write_to_log(prev_idx, rich_text)
```

The `_apply_write_to_log` docstring (line 944) explicitly prohibits routing inline-image lines through it: "Lines originally written via `write_inline` (ImageSpan lines) will lose their inline images on rewrite." The previous line at `prev_idx` was written by `write_inline` (either by the emoji-image path or a prior prefix-extension). `_apply_write_to_log` replays via `write_with_source`, destroying the ImageSpans.

**Precondition:** `prev_idx` is set, `prev_plain` is non-empty, and `plain.startswith(prev_plain)` — meaning the current line is a prefix-extension of the previous emoji-image line.

**Postcondition (intended):** the previous line's ImageSpans must be preserved. The new line should append as a fresh commit rather than overwriting the previous entry.

### Fix

Add a check: if `prev_idx` points to a line that was written via `write_inline`, route the current line as a fresh commit (via `_commit_to_log_inline`) instead of calling `_apply_write_to_log`. Detect an inline-image line by checking whether `_log_texts[prev_idx]` has any spans that are `ImageSpan` instances.

Note: `Rich.Text` stores spans in a `_spans` list as a private attribute. This is peeking at Rich internals; the `getattr(prev_text, "_spans", [])` guard ensures it degrades gracefully to `[]` (i.e. no image detected) if the attribute is absent in a future Rich version.

```python
prev_idx = self._last_prose_idx
prev_plain = self._log_plains[prev_idx] if prev_idx is not None and prev_idx < len(self._log_plains) else ""
if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
    prev_text = self._log_texts[prev_idx] if prev_idx < len(self._log_texts) else None
    prev_has_image = prev_text is not None and any(
        isinstance(s, ImageSpan) for s in getattr(prev_text, "_spans", [])
    )
    if prev_has_image:
        # Cannot overwrite an inline-image line via _apply_write_to_log (would
        # lose ImageSpans). Fall through to a fresh _commit_to_log_inline.
        pass
    else:
        self._apply_write_to_log(prev_idx, rich_text)
        return True  # consumed; no new commit needed
```

If `prev_has_image` is True, fall through to the own-commit block (`_commit_to_log_inline`).

**Implementation note:** `_commit_to_log_inline` from STR-2 must be implemented first; STR-15 depends on it.

### Tests (2)

- `test_prefix_extension_does_not_overwrite_image_line` — write a line with an `ImageSpan` at `prev_idx`; trigger prefix-extension with a longer plain; assert `_log_texts[prev_idx]` still contains the original `ImageSpan` (not replaced by the extended plain via `_apply_write_to_log`).
- `test_prefix_extension_non_image_line_still_applies_write` — write a plain (non-image) line; trigger prefix-extension; assert `_apply_write_to_log` is called (ImageSpan guard does not fire).

---

## Implementation order

1. **STR-1** first — isolated to `_completion.py`; no dependencies.
2. **STR-3** second — adds `_flush_pending_heading` calls; no new helpers needed.
3. **STR-2** third — introduces `_commit_to_log_inline`; needed by STR-15.
4. **STR-15** fourth — depends on `_commit_to_log_inline` from STR-2.
5. **STR-4** fifth — two independent shortcode call-site additions.
6. **STR-10** last — isolated ring-append addition to `_emit_rule`.

---

## Test file layout

```python
# tests/tui/test_streaming_pipeline_gaps.py

class TestSwapRendererRevert:         # 2 tests (STR-1)
class TestEmojiInlineChokepoint:      # 2 tests (STR-2)
class TestInlineImagePrefixExtension: # 2 tests (STR-15)
class TestHeadingFlushOrder:          # 2 tests (STR-3)
class TestShortcodeSubstitution:      # 2 tests (STR-4)
class TestEmitRuleDupRing:            # 2 tests (STR-10)
# Total: 12 tests
```

All tests use `types.SimpleNamespace` stubs or direct method calls on `ResponseFlowEngine`. No full app runs required. Patch `_has_image_support` to return `True` and supply a minimal `_emoji_registry` stub for emoji-image tests.

---

## 5. Invariant gate

`TestILSTREAM1` (AST sweep over `_completion.py` and `response_flow.py`):

1. **STR-1 gate:** every assignment `self._body_pane._renderer = ...` inside `_completion.py` is either (a) inside a `try` block preceded by a `saved_renderer = self._body_pane._renderer` capture at the same scope, or (b) the revert assignment in an `except` branch that reads from `saved_renderer`.
2. **STR-2 gate:** `_write_prose_inline_emojis` contains no direct `_log_texts.append` or `_log_plains.append` calls — all appends must go through `_commit_to_log_inline` or `_commit_to_log`. (The `_apply_write_to_log` branch is exempt because it replaces an existing entry rather than appending.)
3. **STR-3 gate:** in `_dispatch_normal_state`, the block-math-open, fence-open, and indented-code-start branches all call `self._flush_pending_heading()` before transitioning `self._state`.

---

## 6. Risks

STR-2 and STR-3 are in the hottest path. Regressions risk re-introducing dedup bugs from R-A1, R-B1, ISPD-1, CSDP-1/2. Run the full streaming-pipeline test suite (`tests/tui/test_response_flow*.py`, `test_emoji_*`, `test_stream_*`) before merge.

---

## 7. Acceptance

- 12 new tests pass.
- ILSTREAM-1 invariant gate passes.
- Existing streaming/dedup tests pass unchanged.
