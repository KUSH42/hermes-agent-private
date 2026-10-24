# Stream Dedup — Emoji-Suffix Re-Emission Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F1 (screenshot audit 2026-05-09)
**Test file:** `tests/tui/test_response_flow_emoji_suffix_dedup.py`
**Estimated tests:** 9

---

## Summary

R-B1 (`7bc00e7b5`) introduced `_commit_to_log` / `_apply_write_to_log` to dedupe streaming prose writes by routing all subsequent edits to a previously-committed line through `_apply_write_to_log(committed_idx, …)` instead of re-issuing a fresh `write`. Screenshot S2 (2026-05-09 21:51:59) shows two adjacent identical lines where the second carries a trailing emoji 🐍, indicating a write site that emits the full mutated line as a new commit instead of routing the diff through `_apply_write_to_log`.

This spec captures the missing site, fixes it, and locks the behaviour with a regression test fed from the actual emoji-suffix decoration path.

---

## DEDUP-1 — Identify the leaking write site

### Problem

The R-B1 follow-up (`6e653688e`) added `_dup_trace(site, plain)` calls at every `_commit_to_log` use to log a DEBUG record per logical write. Sites known today (from `response_flow.py` grep around `_dup_trace`):

```
prose_main, prose_separator, footnote_ref,
math_sync_unicode, math_unicode_late,
ansi_block_fallback, ansi_block_single, hr
```

When the streaming pipeline delivers a prose line twice — first without an emoji suffix, then again with one appended — the two writes produce two separate log entries instead of one in-place update:

1. First delivery (no emoji): `_write_prose_inline_emojis` returns `False` → falls through to `_stash_or_commit_prose` → `_write_prose` → `_commit_to_log` → entry `N` committed.
2. Second delivery (emoji suffix appended): `_write_prose_inline_emojis` returns `True` → it **directly appends** to `_log_texts` / `_log_plains` and increments `_logical_index` **without** calling `_commit_to_log` → entry `N+1` committed, producing a visible duplicate.

The root cause is that `_write_prose_inline_emojis` has no mechanism to detect that the incoming line is a decorated version of the most-recently committed prose line, so it always produces a new log entry rather than routing the update through `_apply_write_to_log`.

The two-write trace for the screenshot case will be:

```
dup_trace site=prose_main logical_index=N len_texts=L plain='ah that cnn …'
dup_trace site=prose_main logical_index=N+1 len_texts=L+1 plain='ah that cnn … 🐍'
```

— two distinct `logical_index` values for what should be one logical line.

### Fix

1. Add a reproduction fixture under `tests/tui/fixtures/stream_dedup/` containing the model byte stream that produced the duplicate (capture from the emoji-suffix decoration path; if not directly capturable from the screenshot session, synthesise the minimum stream that triggers `_write_prose_inline_emojis` after a committed line).

2. In `response_flow.py`, the fix has three parts:

   **a. Initialise `_last_prose_idx` and reset it in `_commit_to_log`.**  
   Add `self._last_prose_idx: int | None = None` to `__init__` alongside the existing R-B1 fields.  
   In `_commit_to_log`, **clear** (not set) the field after the write, so every non-prose commit (separator, footnote, math, ansi, rule) naturally resets it:

   ```python
   # in _commit_to_log, after self._logical_index += 1:
   self._last_prose_idx = None
   ```

   Then, in `_write_prose` (prose-specific writer, called after `_commit_to_log`), set `_last_prose_idx` only for non-blank lines so that `startswith("")` cannot produce false positives:

   ```python
   # in _write_prose, after self._commit_to_log(rich_text, plain):
   if plain.strip():
       self._last_prose_idx = self._logical_index - 1
   ```

   **b. Route emoji-suffix updates through `_apply_write_to_log` inside `_write_prose_inline_emojis`.**  
   The "same logical line" condition: `_last_prose_idx` is not `None` **and** the incoming `plain` starts with the non-empty plain text of the previously committed line, indicating an emoji-suffix extension. Replace the final append block in `_write_prose_inline_emojis`:

   ```python
   # Replace this block (the direct-append at the bottom of _write_prose_inline_emojis):
   #   self._log_texts.append(rich_text)
   #   self._log_plains.append(plain)
   #   self._logical_index += 1
   # With:
   prev_idx = self._last_prose_idx
   prev_plain = self._log_plains[prev_idx] if prev_idx is not None and prev_idx < len(self._log_plains) else ""
   if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
       # Decorated version of the same logical line — update in place.
       self._apply_write_to_log(prev_idx, rich_text)
   else:
       self._log_texts.append(rich_text)
       self._log_plains.append(plain)
       self._logical_index += 1
       self._last_prose_idx = self._logical_index - 1
   ```

   Note: `_write_prose_inline_emojis` must **not** call `_commit_to_log` — it manages `_log_texts` / `_log_plains` / `_logical_index` directly, and the in-place path routes through `_apply_write_to_log`.

3. Reset `self._last_prose_idx = None` in `_reset_log_state` (alongside the existing `.clear()` calls).

### Behavior table

| Stream sequence | Old behaviour | New behaviour |
|---|---|---|
| `"foo bar"` then emoji-decoration `"foo bar 🐍"` | 2 commits, 2 lines visible | 1 commit + 1 in-place update, 1 line visible |
| `"foo"` then `"bar"` (genuinely new line) | 2 commits, 2 lines | 2 commits, 2 lines (unchanged) |
| `"foo"` then separator then `"foo 🐍"` | 1 commit + sep + 1 commit | same (`_commit_to_log` clears `_last_prose_idx` on the sep commit, so `"foo 🐍"` becomes a new entry) |
| Two emoji decorations in a row on same line | 2 commits | 1 commit + 2 in-place updates |

### Tests (8)

- `test_emoji_suffix_routes_through_apply_write` — feed `"foo"` then `"foo 🐍"`; assert `_apply_write_to_log` called with the original `logical_index`, log has 1 entry.
- `test_separator_resets_last_prose_idx` — `"foo"` → `_emit_rule()` → `"bar 🐍"`: third write becomes a fresh commit, not an update.
- `test_genuinely_new_line_still_commits` — `"foo"` then `"unrelated bar"` produces 2 commits.
- `test_dup_trace_records_one_site_per_decoration` — capture log records; assert one trace entry per logical mutation, not two.
- `test_screenshot_fixture_replay` — feed captured stream; assert final log content has exactly the line set the screenshot was supposed to render (no duplicate).
- `test_apply_write_preserves_rich_styling` — emoji-suffix update preserves prior segment styles (bold, color) for unchanged prefix.
- `test_reset_log_state_clears_last_idx` — calling `_reset_log_state` sets `_last_prose_idx` to `None`.
- `test_two_decorations_in_a_row` — `"foo"` → `"foo 🐍"` → `"foo 🐍✨"` → 1 commit + 2 updates, 1 visible line.

---

## DEDUP-2 — Lock instrumentation contract

### Problem

The `_dup_trace` instrumentation is the canonical way to detect future regressions. There is currently no test that asserts a stable site catalogue.

### Fix

Add `tests/tui/test_dup_trace_sites.py::test_known_sites_catalogue` that asserts the set of `_dup_trace` site strings exactly matches a hardcoded set. Any new `_commit_to_log` site must be added to this catalogue test in the same PR.

### Tests (1, in separate file — total across both files: 9)

- `test_known_dup_trace_sites_catalogue` — grep-based assertion over `response_flow.py`; asserts the exact set `{prose_main, prose_separator, footnote_ref, math_sync_unicode, math_unicode_late, ansi_block_fallback, ansi_block_single, hr}`; fails if a new site appears or one is removed without updating the test.

---

## Implementation order

1. DEDUP-1 first — produces the fix and the regression test.
2. DEDUP-2 second — locks the contract for future drift.

---

## Test file layout

```python
# tests/tui/test_response_flow_emoji_suffix_dedup.py

class TestEmojiSuffixDedup: ...   # 8 tests

# tests/tui/test_dup_trace_sites.py
class TestDupTraceCatalogue: ...   # 1 test

# Total: 9 tests across 2 files
```

All tests use the existing `_DimRichLogProxy` mock pattern (note the width gotcha from `project_stream_heading_rule_split.md`).
