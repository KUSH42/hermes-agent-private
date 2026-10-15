# Tool Block — Terminal Caption Hygiene Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-TB-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_tool_block_terminal_caption.py`
**Estimated tests:** ~12

---

## Summary

A completed tool block retains its stall body microcopy ("⚠ likely failed — ^C to cancel") after `ToolComplete` lands. The body microcopy is cleared by `_clear_microcopy_on_complete()` (line 661, called from `complete()` at line 597), but the stall level in `_header` is not reset at the terminal transition — leaving the header stall indicator active. If the stall timer in `services/tools.py` fires after `complete()`, it can overwrite the cleared microcopy. This spec adds a stall-level reset at every terminal-state transition in `set_block_state` so that the header indicator and body microcopy cannot re-arm after completion.

---

## H-TB-1 — Stall caption persists after terminal state

### Problem

In `hermes_cli/tui/tool_blocks/_streaming.py`, `set_block_state` (line 1055) handles the DONE/ERROR/CANCELLED branch at line 1093:

```python
elif new_state in (ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED):
    self._was_generated = False
    self._arm_settled_timer()  # FS-3: begin 600ms quiescence countdown
```

It does NOT call `self._header.set_stall_level(StallLevel.NONE)`. `_mark_abandoned` (line 637) calls `set_stall_level(None)` but that path is only reached on explicit session-abort. Separately, `complete()` (line 597) calls `_clear_microcopy_on_complete()` which clears `_body.microcopy`. If the stall ticker in `services/tools.py` fires after `complete()` but is not stopped, it re-writes stall microcopy to the (already completed) block.

Visible artefact from screenshot SS2:
```
▶ 📄 /home/xush/.hermes/poem.txt  +6  37.7s
▸ 0 lines written ⚠ likely failed — ^C to cancel     ← stall microcopy persists
— ↻ rendered as text —
...
● /home/xush/.hermes/poem.txt    Added 6 lines        ← correct result caption
```

### Fix

Add a `_clear_stall_chrome()` method on `StreamingToolBlock` that is called from `set_block_state` on the first terminal transition (non-terminal → terminal). The method:

1. Sets `self._stall_level = StallLevel.NONE`.
2. Calls `self._header.set_stall_level(StallLevel.NONE)` to clear the header indicator.
3. Calls `self._body.clear_microcopy()` (same as `_clear_microcopy_on_complete()`) to ensure any stale microcopy is wiped even if `complete()` already ran.

Optionally, add a `clear_streaming_caption()` no-op hook to `BodyRenderer` base (`body_renderers/base.py`) so individual renderers (FileRenderer, ShellRenderer, StreamingSearchRenderer, DiffRenderer) can clear any streaming-tier caption widgets they own. Default is no-op.

```python
# tool_blocks/_streaming.py

_TERMINAL_STATES = frozenset({
    ToolCallState.DONE, ToolCallState.ERROR,
    ToolCallState.CANCELLED, ToolCallState.REMOVED,
})

# In set_block_state, at the top, before the existing branches:
def set_block_state(self, new_state: "Any") -> None:
    prev = getattr(self, "_last_set_state", None)
    if new_state in _TERMINAL_STATES and (prev is None or prev not in _TERMINAL_STATES):
        self._clear_stall_chrome()
    self._last_set_state = new_state
    # existing branches continue unchanged...

def _clear_stall_chrome(self) -> None:
    """Clear stall indicator and body microcopy on first terminal transition."""
    self._stall_level = StallLevel.NONE
    try:
        self._header.set_stall_level(StallLevel.NONE)
    except Exception:
        _log.debug("_clear_stall_chrome: header.set_stall_level failed", exc_info=True)
    try:
        if self._body is not None:
            self._body.clear_microcopy()
    except Exception:
        _log.debug("_clear_stall_chrome: clear_microcopy failed", exc_info=True)
    renderer = getattr(self._body, "_renderer", None)
    if renderer is not None and hasattr(renderer, "clear_streaming_caption"):
        try:
            renderer.clear_streaming_caption()
        except Exception:
            _log.debug("_clear_stall_chrome: clear_streaming_caption failed", exc_info=True)
```

```python
# body_renderers/base.py
class BodyRenderer:
    def clear_streaming_caption(self) -> None:
        """Terminal-transition hook. Override in renderers that own a streaming caption widget."""
        return
```

Note: `_last_set_state` must not be in `_AXIS_FIELDS` (it is tracking metadata, not a PHASE/KIND/DENSITY axis value). Use a plain instance attribute.

### Behavior table

| Prev state | New state | `_clear_stall_chrome` called? |
|---|---|---|
| STREAMING | DONE | yes |
| STREAMING | ERROR | yes |
| STREAMING | CANCELLED | yes |
| STREAMING | REMOVED | yes |
| PENDING | STREAMING | no |
| STREAMING | STREAMING | no (not terminal) |
| DONE | REMOVED | no (terminal-to-terminal) |
| DONE | DONE | no (terminal-to-terminal) |

### Tests (12)

- `test_done_clears_stall_level` — set `_stall_level=StallLevel.LIKELY`; call `set_block_state(DONE)`; assert `_stall_level == StallLevel.NONE`.
- `test_done_calls_header_set_stall_level_none` — mock `_header.set_stall_level`; call `set_block_state(DONE)`; assert called with `StallLevel.NONE`.
- `test_error_clears_stall_chrome` — same for ERROR.
- `test_cancelled_clears_stall_chrome` — same for CANCELLED.
- `test_removed_clears_stall_chrome` — same for REMOVED.
- `test_streaming_to_streaming_no_clear` — assert `_clear_stall_chrome` not called on STREAMING→STREAMING.
- `test_terminal_to_terminal_no_double_clear` — DONE→REMOVED; assert `_clear_stall_chrome` called exactly once total.
- `test_pending_to_streaming_no_clear` — assert no clear on PENDING→STREAMING.
- `test_renderer_without_clear_method_does_not_raise` — renderer has no `clear_streaming_caption`; assert `set_block_state(DONE)` succeeds.
- `test_clear_streaming_caption_called_on_terminal` — renderer with `clear_streaming_caption` mock; assert called on DONE.
- `test_body_microcopy_cleared_on_terminal` — mock `_body.clear_microcopy`; assert called on DONE.
- `test_screenshot_repro_no_stall_text_after_done` — set stall level to LIKELY on block with FileRenderer; call `set_block_state(DONE)`; assert no stall-level indicator in header.

---

## Implementation order

1. Add `clear_streaming_caption` no-op to `BodyRenderer` base (`body_renderers/base.py`).
2. Add `_TERMINAL_STATES` frozenset and `_clear_stall_chrome` to `_streaming.py`.
3. Add `_last_set_state` tracking and invoke `_clear_stall_chrome` at top of `set_block_state`.
4. Write tests in declared order.

---

## Test file layout

```python
# tests/tui/test_tool_block_terminal_caption.py

class TestTerminalClearsStall: ...         # 5 tests (DONE/ERROR/CANCELLED/REMOVED + stall level)
class TestNonTerminalTransitions: ...      # 3 tests
class TestRendererHook: ...                # 2 tests
class TestBodyMicrocopy: ...               # 1 test
class TestRegression: ...                  # 1 test (screenshot repro)
# Total: 12 tests
```
