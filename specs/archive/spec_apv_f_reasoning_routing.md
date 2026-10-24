# Reasoning Panel Boundary Hygiene Spec (APV-F)

**Status:** IMPLEMENTED
**Date:** 2026-05-19 (rev3)
**Branch base:** `feat/textual-migration`
**Addresses:** APV-D-1 deferred (reasoning content after a tool boundary may bleed into the prior `ReasoningPanel` instead of opening a fresh one)
**Test file:** `tests/tui/test_apv_f_reasoning_routing.py`
**Estimated tests:** 7 new + 3 un-skipped = 10 total

---

## Summary

After APV-D shipped, the three `TestApvD1ReasoningPanel` tests in `tests/tui/test_reasoning_separator_hygiene.py:58-69` remained skipped with the reason "investigation needed — routing appears correct but needs live-app tracing". Static analysis of HEAD shows the actual reasoning routing path is **not** the one the earlier (rev1) APV-F draft assumed:

- Reasoning deltas do **not** flow through `ResponseFlowEngine._dispatch_prose` (`hermes_cli/tui/response_flow.py:1861`). That function receives `(raw: str, intro_candidate: bool)` — it never sees `chunk.type`.
- Reasoning content arrives through a dedicated channel: repo-root `cli.py:3492 _stream_reasoning_delta` → `tui.call_from_thread(tui.open_reasoning / append_reasoning, …)` → `services/tools.py:506-527` → `MessagePanel.open_thinking_block / append_thinking / close_thinking_block` (`widgets/message_panel.py:568-604`). (All `cli.py` references in this spec are to the repo-root file, not `hermes_cli/proxy/cli.py` or similar.)
- `MessagePanel.append_thinking` (line 596) auto-opens a `ReasoningPanel` if `_active_thinking_block` is None, so reasoning content never falls through to prose — it always lands in a `ReasoningPanel`.

So the original "bare prose" defect, if it exists, is **not** in the dispatch routing. The remaining hazard is **state-leakage across the tool boundary**: `services/tools.py:984 close_streaming_tool_block` does not close any thinking block, so `MessagePanel._active_thinking_block` can survive a tool block. A reasoning delta that arrives after the tool result will then `append_delta` to the **previous** `ReasoningPanel` rather than opening a fresh one. Visually this can look like a "missing border" between two reasoning sections that were intended to be separate panels.

This spec adds two minimal, defensible changes:

1. Add an observation hook (`has_open_thinking_block`) on `MessagePanel` so tests + future debugging can introspect the state without poking private attributes.
2. Close any open thinking block in `close_streaming_tool_block`, so reasoning content after a tool boundary always opens a fresh `ReasoningPanel`.

It deliberately does **not** touch `ResponseFlowEngine`, prose dispatch, or the cli.py stream consumer. The earlier "Candidate A / Candidate B" framing is dropped — Candidate A's premise was wrong, and Candidate B is what this spec ships in concrete form.

---

## APV-F-1 — Add `has_open_thinking_block()` observation hook on `MessagePanel`

### Problem

Tests and live diagnostics have no read-only way to observe whether a `MessagePanel` currently has an active thinking block. They must read the private `_active_thinking_block` attribute. There is no DEBUG logging around thinking-block transitions either.

### Fix

Add a one-line predicate on `MessagePanel` (`hermes_cli/tui/widgets/message_panel.py`, immediately after `close_thinking_block` at line 599-604):

```python
def has_open_thinking_block(self) -> bool:
    """True iff a ReasoningPanel is currently the active thinking block."""
    return self._active_thinking_block is not None
```

Add a DEBUG probe in `open_thinking_block` and `close_thinking_block` gated on `_log.isEnabledFor(logging.DEBUG)` so attribute lookups are skipped when the logger is disabled. `_log = logging.getLogger(__name__)` already exists at `widgets/message_panel.py:14`; no new import needed.

```python
# open_thinking_block, after block.open_box(title) at line 590
if _log.isEnabledFor(logging.DEBUG):
    _log.debug("MessagePanel.open_thinking_block: msg_id=%s block_id=%s", self._msg_id, getattr(block, "id", None))

# close_thinking_block, after block.close_box() at line 603
if _log.isEnabledFor(logging.DEBUG):
    _log.debug("MessagePanel.close_thinking_block: msg_id=%s", self._msg_id)
```

`close_thinking_block` (line 599-604) is already safe to call when nothing is open (early-return on `block is None`), so a new `close_thinking_block_if_open()` method is not needed — existing API suffices.

### Tests (2)

- `test_apv_f_1_has_open_thinking_block_false_before_open` — fresh `MessagePanel`; `has_open_thinking_block()` returns False.
- `test_apv_f_1_has_open_thinking_block_true_after_open_false_after_close` — `open_thinking_block()` → True; `close_thinking_block()` → False.

---

## APV-F-2 — `close_streaming_tool_block` closes any open thinking block

### Problem

`hermes_cli/tui/services/tools.py:984 close_streaming_tool_block` transitions a tool block from STREAMING to COMPLETED. It does **not** notify the message panel that any open `ReasoningPanel` should be finalized. Consequently:

- If the model emitted a thinking burst → opened tool call → tool result, the **prior** thinking block remains `_active_thinking_block` on `MessagePanel`.
- The next `append_thinking` after the tool result reuses the prior `ReasoningPanel` via the auto-attach branch at `widgets/message_panel.py:596`.
- The intended visual boundary (one `ReasoningPanel` before the tool, a distinct `ReasoningPanel` after) collapses into a single panel that spans the tool — defect symptom matching APV-D-1's skipped test names.

A separate `_close_open_reasoning_region(panel)` helper exists in `services/tools.py:609-618` but applies only to the subagent-event reasoning region (`panel._reasoning_region`, distinct from `MessagePanel._active_thinking_block`).

### Fix

In `close_streaming_tool_block` (`services/tools.py:984-1051`), after `block.complete(duration, is_error=is_error)` at line 1015 and before the `summary` handling at line 1016, call `close_thinking_block()` on the current message panel:

```python
# services/tools.py — close_streaming_tool_block, after line 1015
msg = self.current_message_panel()
if msg is not None and msg.has_open_thinking_block():
    msg.close_thinking_block()
```

`current_message_panel()` already exists (line 499-504); the call is idempotent — `close_thinking_block` early-returns if nothing is open. Guarding with `has_open_thinking_block()` is a no-op for behaviour but avoids the `_log.debug` probe firing on every tool completion.

### Behavior table

| State before `close_streaming_tool_block` | State after |
|---|---|
| `_active_thinking_block is None` | unchanged (no-op) |
| `_active_thinking_block is panel A`, no later `append_thinking` | panel A closed; `_active_thinking_block=None` |
| `_active_thinking_block is panel A`, later `append_thinking("...")` | new panel B opened (auto-attach in `append_thinking`); A and B are distinct widgets with distinct ids |

### Tests (3)

- `test_apv_f_2_close_tool_resets_thinking_state` — open thinking block, call `close_streaming_tool_block`, assert `has_open_thinking_block()` is False.
- `test_apv_f_2_no_open_thinking_block_is_noop` — call `close_streaming_tool_block` with no thinking block open; no exception; no log spam.
- `test_apv_f_2_post_tool_append_thinking_opens_fresh_panel` — open thinking block (panel A), call `close_streaming_tool_block`, then `append_thinking("after")`; assert the resulting active thinking block is a new instance (different `id`) from panel A and that both appear in `_thinking_blocks` history.

---

## APV-F-3 — Un-skip the 3 APV-D-1 stubs in `test_reasoning_separator_hygiene.py`

### Problem

`tests/tui/test_reasoning_separator_hygiene.py:58-69` contains 3 tests marked `pytest.mark.skip(reason="APV-D-1: investigation needed — routing appears correct but needs live-app tracing")`. With APV-F-1 and APV-F-2 in place, they can be implemented as unit tests against `MessagePanel` directly — no live-app tracing required.

### Fix

Replace the skip stubs:

- `test_apv_d_1_reasoning_after_tool_uses_panel` — open a thinking block (panel A), close the streaming tool block, append more thinking; assert the new active block is a fresh `ReasoningPanel` (different `id`), not bare prose under `_active_prose_block`.
- `test_apv_d_1_reasoning_panel_has_border` — open a thinking block; assert `isinstance(block, ReasoningPanel) and block.has_class("visible")` (the `"visible"` CSS class is added by `ReasoningPanel.open_box` in `widgets/message_panel.py:174-198,223,265-266`; closed panels lose it).
- `test_apv_d_1_bare_reasoning_text_never_appears` — for a sequence `open_thinking → append_thinking("alpha") → close_streaming_tool_block → append_thinking("beta")`, assert that `"alpha"` and `"beta"` are present in `_thinking_blocks[0]` and `_thinking_blocks[1]` respectively, and neither is found in any `_prose_blocks` plain content.

All three tests use the same fake/synthetic `MessagePanel` construction pattern as APV-F-1 and APV-F-2 — no Pilot or full-app harness required.

### Tests (3, replacing skips — no new file)

The skip decorators on `tests/tui/test_reasoning_separator_hygiene.py:59,63,67` are removed; the test bodies are filled in with the assertions above.

---

## Investigation step (required before implementation)

Per the user's review rules, write the failing test FIRST. The first test to write is `test_apv_f_2_post_tool_append_thinking_opens_fresh_panel`. Against HEAD without the APV-F-2 fix, the auto-attach in `widgets/message_panel.py:596` (`block = self._active_thinking_block or self.open_thinking_block("Reasoning")`) will return the same `block` — making the "different id" assertion fail. After APV-F-2's `close_thinking_block()` call lands in `close_streaming_tool_block`, the auto-attach branch falls through and `open_thinking_block` produces a fresh widget.

If the failing test does NOT fail against HEAD (i.e., the auto-attach already produces a fresh panel for some reason not visible in static analysis), STOP the implementation and reopen the spec — the defect symptom is elsewhere and APV-F-2's fix is misplaced.

---

## Implementation order

1. **APV-F-1** — `has_open_thinking_block()` + DEBUG probes. Additive, zero risk.
2. **APV-F-2 (test-first)** — write `test_apv_f_2_post_tool_append_thinking_opens_fresh_panel` and confirm it fails against HEAD.
3. **APV-F-2 (fix)** — add the `close_thinking_block()` call in `close_streaming_tool_block`; rerun the test and confirm it passes.
4. **APV-F-3** — un-skip the 3 stubs, fill bodies.

---

## Test file layout

```python
# tests/tui/test_apv_f_reasoning_routing.py

class TestApvF1HasOpenThinkingBlock: ...   # 2 tests
class TestApvF2CloseToolBoundary: ...      # 3 tests
class TestApvF3SeparatorHygieneRewire: ... # 2 cross-check tests (mirror APV-D-1 names; live in the rewired file too)
# Total: 7 new tests (+ 3 un-skipped in test_reasoning_separator_hygiene.py)
```

The 2 cross-check tests in `TestApvF3SeparatorHygieneRewire` are kept in the new file to make APV-F's own regression coverage self-contained even if `test_reasoning_separator_hygiene.py` is renamed later.

All tests construct `MessagePanel` via the existing test pattern (see `tests/tui/test_message_panel.py` if present, or the `_make_mock_panel` helper at `tests/tui/test_reasoning_separator_hygiene.py:37-51`). No `App.run_test` or `Pilot` required for any APV-F test.

---

## Out-of-scope

- **`ResponseFlowEngine._dispatch_prose` / chunk-type routing** — rev1 spec was based on a static-analysis misread; reasoning never reaches that function. No change here.
- **repo-root `cli.py:_stream_reasoning_delta` `_tool_gen_active` guard** (line 3520) — that guard intentionally suppresses re-opening a `ReasoningPanel` *below* a tool block in the DOM. Changing it is a different defect class and is **not** addressed by APV-F. If the user reports "reasoning content during tool execution is lost", file a separate ticket.
- **Subagent reasoning region** (`_reasoning_region`, `_close_open_reasoning_region`) — already handled by `_on_subagent_*` paths; not relevant to the message-panel boundary defect APV-F addresses.
- **Live-app integration test** for "bare reasoning text" — APV-F's unit tests cover the state-machine root cause; an end-to-end Pilot test is a future improvement, not a blocker.

---

## Notes

- APV-F-1's probes can stay permanently. The `isEnabledFor(DEBUG)` gate ensures zero allocations when DEBUG is disabled (which is the default in production runs).
- The fix in APV-F-2 is **defensive** — even if no current stream actually exhibits "two ReasoningPanels merged across a tool", the close-on-tool-boundary call is the correct invariant: a `ReasoningPanel` represents *one* reasoning episode, and a tool call/result terminates an episode.
- This spec touches 2 production files (`widgets/message_panel.py`, `services/tools.py`) and 2 test files. No concept-doc changes; no axis changes; no APV state changes.
