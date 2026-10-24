# TUI Integration Tests — Extended Coverage Spec

**Status:** Implemented 2026-04-12  
**Date:** 2026-04-12  
**Branch:** feat/textual-migration  
**Baseline:** 655 TUI tests passing
**Result:** 51 tests passing, 1 skip (typewriter-off in CI, test force-enables correctly), 722 total TUI tests.
**Deviations from spec:**
- `test_interrupt_mid_stream_cleans_active_dict` — bug was real; fixed `watch_agent_running(False)` to call `_active_streaming_blocks.clear()`; test now asserts cleanup (not leak)
- Text effects suspend/resume — `App.suspend()` raises `SuspendNotSupported` in headless; `_play_effects` patched at method level instead of executor level

---

## Motivation

Existing tests exercise widgets in isolation. Several high-risk cross-widget flows have
no integration coverage:

- ANSI rendering through streaming tool blocks (visual corruption possible)
- Full clipboard chain: copy action → OSC52/fallback → hint flash
- Streaming token response path: `write_output` → `LiveLineWidget` → `flush` → `RichLog`
- Streaming tool output lifecycle: open → stream → cap → close → collapse/expand
- Text effects: `App.suspend()` / resume cycle

This spec defines 4 new test files + additions to 3 existing files (~50 new tests total).
Deferred P2 items are listed at the end with rationale.

---

## Shared Test Helpers

All new test files import and use these helpers (define in a module-level `conftest.py`
addition or repeat inline):

```python
from unittest.mock import MagicMock, patch
import asyncio
from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.widgets import OutputPanel, ThinkingWidget, LiveLineWidget

async def _run_turn(app, pilot, *, chunks=None):
    """Simulate one agent turn: activate → optional output → deactivate."""
    app.agent_running = True
    await pilot.pause()
    for chunk in (chunks or []):
        app.write_output(chunk)
    await asyncio.sleep(0.05)
    await pilot.pause()
    app.agent_running = False
    await pilot.pause()

def _make_app(**kwargs):
    return HermesApp(cli=MagicMock(), **kwargs)
```

---

## File 1: `tests/tui/test_streaming_response.py`

Covers the main token-streaming path: `write_output` → queue → `_consume_output` →
`LiveLineWidget` → `flush_live` → `MessagePanel.RichLog`.

### Tests

**`test_write_output_chunk_visible_in_live_line`**  
Feed a single chunk `"hello"` via `app.write_output("hello")`, await drain.  
Assert: `live_line._buf == "hello"` (not yet committed to RichLog).

**`test_flush_commits_buf_to_richlog`**  
Feed `"hello\n"` (newline-terminated). Await drain.  
Assert: `MessagePanel` response log has ≥1 line; `live_line._buf == ""`.

**`test_partial_line_flushed_on_turn_end`**  
Feed `"partial"` (no newline), then `agent_running = False`.  
Assert: response log contains a line matching `"partial"`; `live_line._buf == ""`.

**`test_typewriter_animating_flag_false_after_flush`**  
Force-enable typewriter post-mount: set `_tw_enabled = True`, assign
`_char_queue = asyncio.Queue()`, call `_drain_chars()` to start the drainer worker
(`_char_queue` is only created in `on_mount` when config enables typewriter — forcing
it on after mount leaves the queue uninitialised).  
Feed a chunk with newline. Assert `_animating is False` after flush.  
Note: asserting `_animating == True` *while* feeding is timing-unreliable (drain runs
async and may complete before the assertion). Only assert the post-flush state.

**`test_typewriter_blink_timer_stops_after_flush`**  
Feed chunk → flush. Assert `live_line._blink_timer is None` (timer stopped).

**`test_thinking_widget_deactivates_on_first_token`**  
Start turn, send `agent_running = True`. Assert `ThinkingWidget` is active.  
Feed one chunk. Assert `ThinkingWidget._shimmer_timer is None` and not displayed.

**`test_multi_turn_live_line_starts_clean`**  
Run turn 1 with chunks `["turn1\n"]`. Assert log has "turn1".  
Run turn 2 with chunks `["turn2\n"]`. Assert `live_line._buf == ""` at start of turn 2
(not carrying over turn 1 state).

**`test_richlog_write_width_not_narrow`**  
Feed a 60-char chunk + newline. App size is `(80, 24)`.  
Assert committed `RichLog` line width ≥ 60 (no narrow-wrap from startup width freeze).

**`test_word_boundary_flush_no_double_write`**  
Feed `"foo "` (word boundary partial), then `"bar\n"`.  
Assert exactly one RichLog line containing `"foo bar"`, no duplicate fragments.

**`test_ansi_in_response_stream_renders_without_escapes`**  
Feed `"\x1b[1mBold text\x1b[0m\n"`. Drain.  
Assert committed line in RichLog has no literal `\x1b` chars in its plain text repr.

---

## File 2: `tests/tui/test_ansi_rendering.py`

Covers ANSI escape code handling in tool output. This is the highest-risk gap.

### Constants / Fixtures

```python
DIFF_LINE_ADD  = "\x1b[32m+ added line\x1b[0m"
DIFF_LINE_REM  = "\x1b[31m- removed line\x1b[0m"
DIFF_HUNK      = "\x1b[36m@@ -1,3 +1,4 @@\x1b[0m"
BOLD_LINE      = "\x1b[1mBold header\x1b[0m"
PLAIN_LINE     = "plain text"
MALFORMED_ANSI = "\x1b[32mgreen text\x1b["  # truncated escape
```

### Tests

**`test_ansi_diff_add_line_no_escape_chars`**  
Mount a `StreamingToolBlock`, append `DIFF_LINE_ADD`.  
Assert: `CopyableRichLog` has ≥1 line; plain-text repr contains `"+ added line"`;
no `\x1b` in any line's plain text.

**`test_ansi_diff_rem_line_no_escape_chars`**  
Same for `DIFF_LINE_REM` → contains `"- removed line"`, no `\x1b`.

**`test_ansi_diff_hunk_header_no_escape_chars`**  
`DIFF_HUNK` → contains `"@@ -1,3 +1,4 @@"`, no `\x1b`.

**`test_ansi_bold_line_no_escape_chars`**  
`BOLD_LINE` → contains `"Bold header"`, no `\x1b`.

**`test_mixed_ansi_and_plain_lines`**  
Append sequence: `[DIFF_LINE_ADD, PLAIN_LINE, DIFF_LINE_REM]`.  
Assert: 3 lines in RichLog; each contains expected text without escape codes.

**`test_malformed_ansi_does_not_crash`**  
`append_line(MALFORMED_ANSI)` → no exception raised; RichLog has ≥1 line.

**`test_completed_tool_block_ansi_content`**  
Mount `StreamingToolBlock`, append ANSI lines, call `complete("1.2s")`.  
Assert: block still has lines visible; `ToolHeader` shows duration; no `\x1b` in lines.

**`test_copy_tool_output_strips_ansi`**  
Append `DIFF_LINE_ADD` to block, call `block.copy_content()` (or whatever API exists).  
Assert: copied string contains `"+ added line"` but NOT `\x1b`.

**`test_ansi_in_richlog_via_app_api`**  
Use `app.open_streaming_tool_block("id1", "git diff")`,
`app.append_streaming_line("id1", DIFF_LINE_ADD)`,
`app.close_streaming_tool_block("id1", "0.5s")`.  
Assert: `OutputPanel` has a `StreamingToolBlock`; its `CopyableRichLog` has ≥1 line
without escape chars.

**`test_line_byte_cap_appends_truncation_marker`**  
Append a line of length `_LINE_BYTE_CAP + 100`.  
Assert: `CopyableRichLog` line contains `"…"` truncation marker; original line content
truncated at `_LINE_BYTE_CAP` chars.

**`test_visible_cap_omitted_marker_written_once`**  
Append `_VISIBLE_CAP + 5` lines.  
Assert: `_cap_marker_written == True`; exactly one line in the RichLog contains
`"showing first"`. The cap marker is written via `log.write()` (not
`write_with_source()`), so it does NOT appear in `_plain_lines`. Inspect
`log.lines` (a list of `rich.text.Text` / `Strip`) using
`"".join(seg.text for seg in strip)` to find the marker text.

**`test_visible_cap_marker_shows_correct_count`**  
Append `_VISIBLE_CAP + 10` lines.  
Assert: marker line contains `str(_VISIBLE_CAP + 10)` (total received count).

---

## File 3: `tests/tui/test_clipboard_integration.py`

Covers the full clipboard chain. Uses `HERMES_CLIPBOARD` env override from
`check_clipboard_env()` to control probe result without real terminal.

### Setup pattern

```python
@pytest.fixture
def app_osc52_available():
    return _make_app(clipboard_available=True, xclip_cmd=None)

@pytest.fixture
def app_osc52_unavailable_xclip():
    return _make_app(clipboard_available=False, xclip_cmd=["xclip", "-selection", "clipboard"])

@pytest.fixture
def app_no_clipboard():
    return _make_app(clipboard_available=False, xclip_cmd=None)
```

_(Verified: `HermesApp.__init__` accepts both kwargs at lines 203–211 of `app.py`.)_

### Tests

**`test_copy_text_with_hint_osc52_path`**  
Call `app._copy_text_with_hint("hello world")` with OSC52 available.  
Assert: `HintBar.hint` contains `"⎘"` and `"11"` (len("hello world")); no error shown.

**`test_copy_hint_reverts_after_timer`**  
Set an initial hint `"initial"`. Copy text (1.5s flash). Advance time past 1.5s via
`pilot.pause(delay=2.0)`.  
Assert: `HintBar.hint == "initial"` (flash expired, prior hint restored).

**`test_copy_text_xclip_fallback`**  
With `xclip_cmd` set, patch `subprocess.run` to succeed.  
Call `_copy_text_with_hint("data")`.  
Assert: `subprocess.run` called with `xclip_cmd`; hint shows `"⎘  4 chars copied"`.

**`test_copy_text_xclip_failure`**  
Patch `subprocess.run` to raise `subprocess.SubprocessError`.  
Assert: no crash; status shows error message (not `HintBar` — status bar error path).

**`test_no_clipboard_shows_sticky_error`**  
No OSC52, no xclip. Call `_copy_text_with_hint("data")`.  
Assert: status error shown containing `"xclip"` or `"xsel"`; `HintBar` hint unchanged.

**`test_context_menu_copy_tool_fires_hint`**  
Mount a `StreamingToolBlock` with 2 lines appended + completed.  
Right-click on `ToolHeader` → context menu shows. Click "Copy tool output".  
Assert: `HintBar.hint` contains `"⎘"` within 1 pause.

**`test_context_menu_copy_response_fires_hint`**  
Run a turn with text output. Right-click on `MessagePanel` → click "Copy full response".  
Assert: `HintBar.hint` contains `"⎘"`.

**`test_ctrl_c_with_selection_copies_and_no_interrupt`**  
Patch `app._get_selected_text()` to return `"selected text"`.  
Press `ctrl+c`. Assert: `_copy_text_with_hint` called with `"selected text"`;
`app.agent_running` unchanged (no interrupt).

**`test_ctrl_c_no_selection_does_not_copy`**  
Patch `_get_selected_text()` to return `""`.  
Press `ctrl+c` (idle, not agent running). Assert: hint does NOT show `"⎘"`;
input cleared (normal ctrl+c behavior).

**`test_paste_fires_hint`**  
Post `Paste(text="clipboard content")` to `HermesInput`.  
Assert: `HintBar.hint` contains `"⎘"` (not `"📋"` — paste flash uses `ICON_COPY`
from `hermes_cli.tui.constants`) and `"17"` (len).

**`test_hermes_clipboard_env_override`**  
Set `HERMES_CLIPBOARD=0` in env. Call `check_clipboard_env()`.  
Assert returns `False` (skip probe, clipboard disabled).

---

## File 4: `tests/tui/test_tool_output_integration.py`

Covers the streaming tool output lifecycle end-to-end via the `HermesApp` public API
(`open_streaming_tool_block` / `append_streaming_line` / `close_streaming_tool_block`).

### Tests

**`test_open_creates_block_in_output_panel`**  
Call `app.open_streaming_tool_block("id1", "ls -la")`.  
Assert: `OutputPanel` has a `StreamingToolBlock`; `ToolHeader` label contains `"ls -la"`.

**`test_open_stores_in_active_dict`**  
After `open_streaming_tool_block("id1", ...)`.  
Assert: `"id1" in app._active_streaming_blocks`.

**`test_append_line_increments_richlog`**  
Open block, append 3 lines. Assert: `CopyableRichLog` has ≥3 lines.

**`test_close_removes_from_active_dict`**  
Open + append + close block. Assert: `"id1" not in app._active_streaming_blocks`.

**`test_close_shows_duration_in_header`**  
Close with `duration="1.23s"`. Assert: `ToolHeader` text contains `"1.23s"`.

**`test_close_stops_spinner`**  
Open → assert header shows spinner class. Close → assert spinner class removed.

**`test_collapse_hides_body`**  
Open block, append >3 lines (required for collapse affordance —
`COLLAPSE_THRESHOLD = 3`), close block. After `complete()`, block auto-collapses.  
Assert: `not block._body.has_class("expanded")`. There is no `--collapsed` class;
collapsed state is the absence of `"expanded"` on `ToolBodyContainer`.

**`test_expand_shows_body`**  
After auto-collapse (>3 lines), call `block.toggle()`.  
Assert: `block._body.has_class("expanded")`.

**`test_two_concurrent_blocks_tracked_independently`**  
`open_streaming_tool_block("id1", "cmd1")` and `open_streaming_tool_block("id2", "cmd2")`.  
Append line to `"id1"` only. Assert: only `"id1"` block has new line; `"id2"` RichLog empty.

**`test_interrupt_mid_stream_cleans_active_dict`**  
Open block. Simulate interrupt: `app.agent_running = False` without calling `close`.  
Assert: `_active_streaming_blocks` empty (cleanup in `watch_agent_running`).

**`test_interrupt_mid_stream_block_stays_in_dom`**  
Same scenario. Assert: `StreamingToolBlock` still in `OutputPanel` (not removed — user
should see partial output).

**`test_overwrite_on_second_open_same_id`**  
Open `"id1"`, then open `"id1"` again (interrupt + retry scenario).  
Assert: `_active_streaming_blocks["id1"]` is the second block; no crash.

**`test_tool_block_mount_order_before_trio`**  
Open block during turn. Assert: `StreamingToolBlock` is NOT the last child of
`OutputPanel` — `ToolPendingLine`, `ThinkingWidget`, `LiveLineWidget` remain last 3.

**`test_completed_block_copy_via_context_menu`**  
Open + append `"output line\n"` + close. Right-click `ToolHeader` → "Copy tool output".  
Assert: `HintBar` shows `"⎘"`.

---

## File 5: `tests/tui/test_text_effects.py`

Covers `App.suspend()` / resume cycle for `/easteregg` (tte_runner).

### Tests

**`test_easteregg_command_recognized`**  
Post `Input.Submitted(value="/easteregg")` to HermesInput.  
Assert: no crash; app still running (not exited).

**`test_suspend_resume_does_not_corrupt_output_panel`**  
Append some content to OutputPanel. Call `_play_effects` (mocked — stub the executor call).  
Assert: OutputPanel children count unchanged after resume; `agent_running` still `False`.

**`test_suspend_focuses_input_on_resume`**  
After `_play_effects` completes (mocked).  
Assert: `HermesInput` is focused.

**`test_text_effects_not_triggered_during_agent_run`**  
Set `agent_running = True`. Post `/easteregg` submission to `HermesInput`.  
Assert: `_play_effects` NOT called.  
Note: `on_hermes_input_submitted` routes ALL input to `cli._pending_input.put()` —
it never calls `_play_effects` regardless of `agent_running`. This test is a
regression guard that `_play_effects` is not accidentally wired into the submission
handler, not a test of the `agent_running` guard per se.

---

## Additions to Existing Files

### `test_streaming_tool_block.py`

**`test_ansi_line_stored_as_text_obj`**  
Call `block.append_line("\x1b[32mgreen\x1b[0m")`. Flush pending.  
Assert: the item written to RichLog is a `rich.text.Text` object (not a raw str).

**`test_omitted_marker_not_duplicated_on_extra_appends`**  
Append `_VISIBLE_CAP + 3` lines. Assert marker appears exactly once in RichLog lines.
_(Moved to test_ansi_rendering.py as `test_visible_cap_omitted_marker_written_once`.)_

### `test_turn_lifecycle.py`

**`test_streaming_response_committed_to_richlog_on_turn_end`**  
Run `_run_turn(chunks=["partial"])` (no newline). After turn ends, assert
`MessagePanel` response log has ≥1 line containing `"partial"`.

**`test_live_line_buf_empty_at_turn_start`**  
After turn 1 (with partial output), before turn 2 starts: assert `live_line._buf == ""`.

### `test_context_menu.py`

**`test_copy_hint_reverts_to_prior_hint`**  
Set initial `HintBar.hint = "prior"`. Trigger copy action.  
Advance past `1.5s` flash duration. Assert hint returns to `"prior"` not `""`.

---

## Deferred Items (P2)

These are real gaps but lower priority — deferred until P1 tests are stable.

| Item | Reason for deferral |
|---|---|
| Resize mid-stream (viewport shrinks) | Textual `app.size` isn't directly controllable in headless tests without terminal resize events; needs `pilot.resize()` support investigation |
| Overlay simultaneity (completion + history search open at same time) | Very narrow real-world scenario; overlays are mutually exclusive in current UX |
| Selection stability during streaming (shift-click while tokens arrive) | Textual text selection is rendered outside widget state — hard to assert in headless tests |
| Browse mode + context menu interactions | Browse mode is fully covered by test_tool_blocks.py; combining with context menu is low additional value |
| OSC52 full round-trip (actual write to terminal fd) | Requires a real PTY, not headless Textual test harness |
| Undo/retry + streaming tool block interaction | UndoConfirmOverlay blocks input but doesn't prevent streaming; benign interaction |
| PreviewPanel syntax highlight language detection | Rich `Syntax` rendering is not inspectable in headless (rendered to string via console); needs snapshot testing infrastructure |
| Diff visual color verification | Same as preview — color spans require Rich `Console` snapshot capture; out of scope for headless |
| Copy-all-output ordering (multi-turn) | Already implicitly covered by context menu + response panel tests |
| Agent interrupt while completion overlay visible | Escape priority order already tested in test_interrupt.py + test_completion_overlay.py |

---

## Test Count Summary

| File | New Tests |
|---|---|
| `test_streaming_response.py` | 10 |
| `test_ansi_rendering.py` | 13 |
| `test_clipboard_integration.py` | 11 |
| `test_tool_output_integration.py` | 14 |
| `test_text_effects.py` | 4 |
| Additions to existing files | 5 |
| **Total** | **~57** |

Target: **~712 TUI tests** after implementation (655 + 57).

---

## Implementation Notes

- All new test files follow `app.run_test(size=(80, 24))` async context pattern
- `_make_app()` helper: `HermesApp(cli=MagicMock())`
- Clipboard tests use `HERMES_CLIPBOARD` env var or direct attr patching — no real OSC52
- ANSI tests check plain-text repr of `RichLog.lines` — do NOT try to inspect `rich.Segment` color attrs (fragile, renderer-dependent)
- Text effects tests stub the executor — no real `tte` binary required
- Perf-sensitive tests (`@pytest.mark.slow`) not needed for correctness tests; all new tests run in < 200ms each
