# Approval — APV-F Pilot End-to-End Integration Test Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Deferred from `spec_apv_f_reasoning_routing.md` § Out-of-scope — "Live-app integration test for bare reasoning text". APV-F's unit tests cover the state-machine root cause; no end-to-end Pilot test pins the user-visible "reasoning after tool boundary opens a fresh panel" behaviour.
**Test file:** `tests/tui/test_apv_f_pilot.py`
**Estimated tests:** ~6

---

## Summary

APV-F closed the bug where reasoning content after a tool boundary
bled into the prior `ReasoningPanel`. Fix landed via `ToolRenderingService.close_streaming_tool_block`
(`hermes_cli/tui/services/tools.py`) calling `msg.close_thinking_block()`
after `block.complete()`. The auto-attach logic that would bleed reasoning
into the prior panel is at `widgets/message_panel.py:601`:
`block = self._active_thinking_block or self.open_thinking_block("Reasoning")`.
Unit tests assert the state transition; this spec adds Textual
`Pilot`-based integration tests that exercise the real DOM and assert
the user-visible outcome: two distinct `ReasoningPanel` widgets, in
the right order.

---

## APVF-PT-1 — Pilot harness for tool→reasoning→tool sequence

### Problem

No end-to-end test simulates the streaming sequence
"reasoning chunk → tool start → tool complete → reasoning chunk"
through the live app DOM.

### Fix

New test class `TestAPVFPilotSequence` using `run_test` /
`pilot.app.run_test()`:

```python
async with HermesApp().run_test() as pilot:
    app = pilot.app
    msg_panel = app.query_one(MessagePanel)
    # Inject canned stream: reasoning → tool → reasoning
    # Helpers call DOM methods directly (not IOService — IOService is
    # thread-safe via call_soon_threadsafe and can't be used from async test code)
    await _inject_reasoning_chunk(app, msg_panel, "thinking pre-tool")
    tool_block = await _inject_tool_start(app, msg_panel, "bash", {"cmd": "ls"})
    await _inject_tool_complete(app, msg_panel, tool_block, "file1\nfile2")
    await _inject_reasoning_chunk(app, msg_panel, "thinking post-tool")
    await pilot.pause()

    panels = list(app.query(ReasoningPanel))
    assert len(panels) == 2
    # ReasoningPanel stores text in _plain_lines (widgets/message_panel.py:87)
    assert "pre-tool" in "\n".join(panels[0]._plain_lines)
    assert "post-tool" in "\n".join(panels[1]._plain_lines)
```

Helpers `_inject_reasoning_chunk` / `_inject_tool_start` /
`_inject_tool_complete` go in `tests/tui/_pilot_helpers.py` (new
shared file). They call `msg_panel.open_thinking_block()`,
`msg_panel.append_thinking()`, and `msg_panel.close_thinking_block()`
directly — same DOM methods the real path uses but callable from async
test context without thread marshalling.

### Tests (4)

- `test_pilot_two_reasoning_panels_after_tool_boundary`
- `test_pilot_reasoning_order_preserved`
- `test_pilot_first_panel_complete_before_second_opens`
- `test_pilot_no_reasoning_content_lost`

---

## APVF-PT-2 — Regression pin for `close_streaming_tool_block` ordering

### Problem

The exact ordering `block.complete()` THEN `msg.close_thinking_block()`
is load-bearing — enforced in `ToolRenderingService.close_streaming_tool_block`
at `hermes_cli/tui/services/tools.py:1015-1022`. The auto-attach logic
that would bleed reasoning into the prior panel lives at
`widgets/message_panel.py:601`:
`block = self._active_thinking_block or self.open_thinking_block(...)`.
A future refactor that swaps the order silently re-opens the bug.

### Fix

Pilot test that swaps the order via monkeypatch and asserts the bug
re-appears (one merged panel instead of two). Documents the contract
in test form.

**Monkeypatch target:** `ToolRenderingService.close_streaming_tool_block`
in `hermes_cli/tui/services/tools.py`. Swap the call order so
`msg.close_thinking_block()` runs BEFORE `block.complete()`.

### Tests (1)

- `test_pilot_regression_swapped_order_merges_panels` —
  monkeypatches `ToolRenderingService.close_streaming_tool_block`,
  calls close_thinking_block first, asserts `len(panels) == 1` (bug
  reproduced). This confirms the test setup is sensitive to the fix.

---

## APVF-PT-3 — Subagent reasoning region not affected

### Problem

`_reasoning_region` / `_close_open_reasoning_region` is a separate
codepath (subagent reasoning). APV-F explicitly out-of-scopes it.
Pilot test confirms it stays out of scope — subagent reasoning still
flows through its own path.

### Fix

Add a pilot test that injects subagent reasoning around a tool and
asserts subagent reasoning panels are NOT affected by the APV-F fix
(different lifecycle). Subagent reasoning routes through
`_on_subagent_reasoning_delta` (tools.py:716-723) which appends to a
`_reasoning_region` attribute, NOT `msg.append_thinking()`. The test
asserts that `msg._active_thinking_block` is None after the subagent
reasoning chunk (only the SubAgentPanel's reasoning_region is updated).

### Tests (1)

- `test_pilot_subagent_reasoning_unaffected_by_apv_f` — inject subagent
  reasoning chunk; assert `MessagePanel._active_thinking_block is None`
  (main thinking block unchanged) and `len(app.query(ReasoningPanel)) == 0`
  (no standalone ReasoningPanel created by the subagent path)

---

## Out of scope

- Repo-root `cli.py:_stream_reasoning_delta` `_tool_gen_active` guard.
  APV-F § Out-of-scope explicitly excludes that defect class.
- Snapshot-based visual regression (font rendering). Pilot text
  assertions only.
- Full session-replay integration. These are surgical Pilot tests, not
  fixture replays.

---

## Implementation order

1. APVF-PT-1 — main harness + happy-path tests.
2. APVF-PT-2 — regression pin (depends on PT-1 helpers).
3. APVF-PT-3 — subagent isolation test.

---

## Risk / cost

Medium-effort because Pilot tests are slower than unit tests and the
canned-stream injection helpers do not yet exist. Once the
`_pilot_helpers.py` infrastructure lands, similar end-to-end pins
become cheap for future approval / streaming bugs — this spec pays
the one-time setup cost.

Note per CLAUDE.md: never run the full `tests/tui/` suite. These
tests live in their own file so they can be run targeted:
`pytest tests/tui/test_apv_f_pilot.py`.
