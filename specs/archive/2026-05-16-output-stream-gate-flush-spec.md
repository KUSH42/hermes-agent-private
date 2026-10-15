# Response prose streaming gate + LiveLine flush atomicity Spec

**Status:** DRAFT
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Output audit HIGH-1, HIGH-2, MED-1, MED-2; LOW (microcopy clause)
**Test file:** `tests/tui/test_output_stream_gate_flush.py`
**Estimated tests:** 9

---

## Summary

`CopyableRichLog.set_streaming(active)` exists explicitly to gate `_do_reflow` while content arrives (`renderers.py:380-386`). Reasoning + code blocks honor it; the main response prose log does NOT, leaving a real reflow-vs-stream race. Additionally, `LiveLineWidget.flush()` silently drops trailing `_buf` partial unless callers also invoke `OutputPanel.flush_live()`, the STR2-10 PINNED-race fix is missing from a sibling helper, and the reflow-pending overflow drops the oldest line one-at-a-time with log spam.

---

## OS-1 — Mark response prose log as streaming for the duration of a turn

### Problem
`hermes_cli/tui/widgets/message_panel.py:301-305` (or wherever the response block log is created) and `widgets/renderers.py:379-388, 508-510`. `CopyableBlock.set_streaming` is never called. `grep` confirms zero callers. While the turn streams into the log, an `on_resize` narrowing viewport below `_rendered_max_width` triggers `_do_reflow` which clears `_source_ops`/`_plain_lines` and replays. Concurrent `write_with_source` races the replay → double-record or lost lines.

### Fix
- In `response_flow.py` (or whichever path opens the response block), call `block.set_streaming(True)` at first write; call `block.set_streaming(False)` from the turn-completion lifecycle hook (look up `lc_clear_streaming_blocks`).
- Mirror the pattern used by reasoning panel (`message_panel.py:204, 263`).

### Tests
- `test_response_block_set_streaming_on_first_write`
- `test_response_block_set_streaming_false_on_turn_end`
- `test_reflow_blocked_during_response_streaming` — patch `_do_reflow`; trigger on_resize mid-stream; assert _do_reflow short-circuits.

---

## OS-2 — `LiveLineWidget.flush()` must commit `_buf` partial

### Problem
`hermes_cli/tui/widgets/renderers.py:754-777`. Docstring says "drain all pending chars" but only commits complete lines (`"\n" in self._buf` gate). The partial is only flushed by the separate `OutputPanel.flush_live()` (output_panel.py:494-511). Direct `flush()` callers (test, future refactors, unmount path) lose the trailing partial.

### Fix
Either:
(a) Make `flush()` itself commit any trailing `_buf` as an unterminated line (matches the docstring); OR
(b) Rename `flush()` → `flush_complete_lines()` and add `flush_all()` that includes partial.

Recommend (a) — matches docstring and intuition.

### Tests
- `test_flush_commits_trailing_partial`
- `test_flush_idempotent_when_buf_empty`

---

## OS-3 — STR2-10 race-snapshot extended to `scroll_end_if_pinned`

### Problem
`output_panel.py:317-323` increments `_anchored_pending_count` based on live `self._user_scrolled_up` (live `scroll_state` property read), bypassing the snapshotted-state guard used in `_increment_anchored_pending_count` (304-315). Same race STR2-10 closed reopens here.

### Fix
Snapshot `self.scroll_state` once at method entry; branch on snapshot.

### Tests
- `test_scroll_end_if_pinned_snapshots_state` — set scroll_state to PINNED, install mock that flips to ANCHORED on read; assert increment count matches snapshot.

---

## OS-4 — `_pending_during_reflow` overflow: batch drop + rate-limited log

### Problem
`prose.py:95-105`. Overflow drops oldest 1 item per event with WARNING per drop. Burst of N writes during reflow produces N warnings + N drops; oldest-drop in reflow-replay means visible gaps.

### Fix
- Drop newest (not oldest) — replay context is "older = more important to preserve".
- OR drop in batch of 64 once, log ONCE per overflow cycle with `dropped=N` count.

Prefer newest-drop with single warning + counter.

### Tests
- `test_overflow_drops_newest`
- `test_overflow_single_warning_with_count`

---

## OS-5 — Microcopy voice clause for stall suffixes

### Problem
`streaming_microcopy.py:99-103, 113` `_STALL_SUFFIX` strings (`"stalled?"`, `"likely failed — ^C to cancel"`, `"no response (90s+)"`) + `_stall_markup` `◌ stalled?` with `[bold yellow]` violate `docs/microcopy-voice.md` ban on embedded coloured prefixes — but the doc doesn't actually cover stall microcopy at all.

### Fix
- Add §4 "Stall microcopy" to `docs/microcopy-voice.md` documenting the voice (lowercase phrasing, no emoji prefix, color OK if applied at render-site not in string).
- Refactor `_stall_markup` to return plain text + a color hint; let caller apply markup.

### Tests
- `test_stall_markup_returns_plain_text` — assert no `[bold` in returned string.
- `test_stall_color_applied_at_render` — caller wraps with Rich Text styling.

---

## Implementation order
1. OS-2 (smallest, isolated fix)
2. OS-3 (smallest, isolated fix)
3. OS-1 (touches multiple files, race-prone — verify with manual repro)
4. OS-4 (behavior change in overflow path)
5. OS-5 (doc + small refactor)

## Test file layout
```python
# tests/tui/test_output_stream_gate_flush.py
class TestOS1ResponseGate: ... # 3
class TestOS2FlushPartial: ... # 2
class TestOS3PinnedSnapshot: ... # 1
class TestOS4OverflowPolicy: ... # 2
class TestOS5StallMicrocopy: ... # 1
# Total: 9
```
