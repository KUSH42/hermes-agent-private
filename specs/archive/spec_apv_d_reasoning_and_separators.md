# Reasoning + Separator Hygiene Spec (APV-D)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-APV-5 (reasoning text uncontained), M-APV-6 (`— ↶ rendered as text —` separator appears mid-stream)
**Test file:** `tests/tui/test_reasoning_separator_hygiene.py`
**Estimated tests:** ~8

---

## Summary

In screenshot 2, the reasoning text "The user denied the write..." renders as bare text between two tool blocks with no panel/border, breaking the visual grouping that normally distinguishes reasoning from regular response prose. Separately, a `— ↶ rendered as text —` divider appears as a visible body line above the fully-rendered poem content; this is a renderer-fallback indicator being printed into the body stream instead of being attached as a header phase indicator. Both issues are pure visual hygiene — no state machine or security implication — but together they make the post-denial UX confusing.

---

## APV-D-1 — Reasoning between tool blocks must use `ReasoningPanel`

### Problem

The reasoning emitted after a tool denial ("The user denied the write…") renders as plain `Static` lines in the output stream, not wrapped in `ReasoningPanel`. Either the reasoning detector misses post-tool reasoning, or the panel is being unmounted prematurely after a tool block closes.

### Investigation

Locate the reasoning routing logic:

```bash
$ grep -rn "ReasoningPanel\|reasoning_panel\|is_reasoning" hermes_cli/tui/ --include="*.py" | head -20
```

Trace the stream: a `<thinking>` block (or equivalent) after a tool result should produce a new `ReasoningPanel` instance, not append to the prior `OutputPanel`. Verify by setting a logging probe in `ResponseFlowEngine` or wherever the reasoning chunk type is dispatched.

### Fix

Two candidate fixes; pick based on what the investigation surfaces:

A. **Detector missing**: if reasoning chunks after a tool boundary are being mis-classified as prose, fix the chunk classifier to detect the reasoning tag regardless of position.

B. **Panel reuse broken**: if `ReasoningPanel` exists but is being torn down on tool-block start, change the lifecycle so reasoning panels persist independently of tool blocks (they are siblings in the output stream, not nested children).

### Tests (3)

- `test_apv_d_1_reasoning_after_tool_uses_panel` — feed a stream `[tool_call, tool_result, reasoning_chunk, prose_chunk]`; assert a `ReasoningPanel` is mounted between tool and prose.
- `test_apv_d_1_reasoning_panel_has_border` — visual snapshot: rendered reasoning panel has a non-empty border class.
- `test_apv_d_1_bare_reasoning_text_never_appears` — for any reasoning content in the stream, no `OutputPanel` child contains the reasoning markers as plain text.

---

## APV-D-2 — Renderer-fallback indicator should be a header flag, not a body line

### Problem

The renderer-swap path in `body_renderers/_completion.py` (`_swap_renderer`) runs when a structured renderer fails mid-stream and the content is replayed as plain text via `FallbackRenderer`. This produces correct body text but no user-visible indication that the renderer fell back.

**Important:** The literal string `— ↶ rendered as text —` is **not present in the current codebase** (confirmed by grep). This section addresses a **forward prevention** fix to ensure any future fallback indicator added to the body stream is instead surfaced as a header-level flag.

### Fix

`ToolHeader` does not have a generic "add hint" API (`header_hints` does not exist). The correct approach mirrors the existing `set_stall_level` pattern:

1. Add `set_fallback_mode(active: bool) -> None` on `ToolHeader` (in `tool_blocks/_header.py`), stored as `self._fallback_mode: bool`. In `render_line` / the gutter repaint, render a `↶` glyph in the header suffix when `_fallback_mode` is True.
2. In `_swap_renderer` (`body_renderers/_completion.py`), after swapping, call `self._header.set_fallback_mode(True)` — the `StreamingToolBlock` already holds a `_header` reference.
3. Do NOT write any body-line separator text.

If no fallback indicator is desired at all (acceptable — the body text is already visible), omit steps 1-2 and only add the guard in step 3 to prevent any future body-line emit.

### Tests (3)

- `test_apv_d_2_fallback_does_not_emit_body_separator` — trigger renderer fallback (e.g., force `_swap_renderer`); assert no body line contains "rendered as text" or any equivalent separator string.
- `test_apv_d_2_fallback_sets_header_flag` — after `_swap_renderer`, assert `_header._fallback_mode is True` (if implementing the flag; skip if omitting the indicator).
- `test_apv_d_2_header_renders_fallback_glyph` — ToolHeader with `_fallback_mode=True` renders `↶` in its suffix (if implementing; skip if omitting).

---

## APV-D-3 — Visual spacing between adjacent tool blocks

### Problem

In screenshot 2, two tool blocks render back-to-back with no visual gap, and the reasoning between them (when correctly panelized in APV-D-1) needs a margin so it does not crowd against either block. Currently tool blocks have no `margin-bottom`.

### Fix

Add `margin-bottom: 1` to the tool block container CSS in whichever TCSS file owns `ToolBlock` (likely `tool_blocks/_block.py` `DEFAULT_CSS` or `hermes.tcss`).

### Tests (1)

- `test_apv_d_3_tool_block_has_bottom_margin` — query a mounted `ToolBlock`; assert `styles.margin.bottom >= 1`.

---

## APV-D-4 — Denial reasoning should not retry-loop the same tool

### Problem (UX, not strictly hygiene)

Screenshot 2 shows the agent retrying the write with a new path (`hermes-agent/poem.txt` after the user denied `/home/xush/.hermes/poem.txt`). The retry burns more tokens and time, and the user gets another approval prompt. While "agent decides to retry with a different path" is generally desirable, in this case the user explicitly denied — a retry within ~1 second is presumptuous.

### Fix

Out of scope for APV-D. Capture as a separate UX spec: "Denied tools should not auto-retry within N seconds; agent should produce a reasoning line ('User denied — should I try a different path?') and wait for user direction." Track in `/home/xush/.hermes/` as `spec_denial_retry_policy.md` (future spec, not this one).

### Tests

None in this spec.

---

## Behavior table

| Stream input | Expected output |
|---|---|
| `tool_call → tool_result_ok → prose` | tool block, prose appended to `OutputPanel` |
| `tool_call → tool_result_ok → <thinking>R</thinking> → prose` | tool block, `ReasoningPanel(R)`, `OutputPanel(prose)` |
| `tool_call → tool_result_denied → <thinking>R</thinking> → prose` | tool block (denied marker), `ReasoningPanel(R)`, `OutputPanel(prose)` |
| renderer fails mid-stream | header hint `rendered_as_text`; body remains streamed text; no body separator line |
| two adjacent tool blocks | visual gap (≥ 1 row) between them |

---

## Implementation order

1. **APV-D-2** first — surgical, isolated change in renderer-swap path.
2. **APV-D-3** second — one-line CSS addition.
3. **APV-D-1** last — needs investigation; may require deeper changes to reasoning lifecycle.

---

## Test file layout

```python
# tests/tui/test_reasoning_separator_hygiene.py

class TestApvD1ReasoningPanel: ...    # 3 tests
class TestApvD2HeaderHint: ...        # 3 tests
class TestApvD3Margin: ...            # 1 test
# Total: 7 tests (APV-D-4 has no tests in this spec)
```

---

## Notes

- This spec depends on APV-C only for the `denied` marker reference; can implement independently.
- No security implication; pure visual + UX polish.
