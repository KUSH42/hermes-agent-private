# Audit 2 Quick Wins Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** feat/textual-migration  
**Source audit:** 2026-04-24-tui-audit-2-tool-call-surface.md  
**Issues:** B3, B4, B6, B7, B10, B11 (B8 removed — not dead code)  
**Estimated tests:** 22

Each item is ≤ 10 lines of production code.

---

## B11 — flash_success always fires, including on error

**File:** `hermes_cli/tui/tool_blocks/_streaming.py:313`

**Current:**
```python
self._header.flash_success()
```

**Fix:** Branch on `is_error`:
```python
if is_error:
    self._header.flash_error()
else:
    self._header.flash_success()
```

`flash_error()` already exists at `_header.py:472` — no new code needed there.

**Tests (2)** in `tests/tui/test_streaming_tool_block.py`:
- `test_flash_error_fires_on_error_completion` — `_complete(is_error=True)` calls `flash_error` not `flash_success`
- `test_flash_success_fires_on_success_completion` — `_complete(is_error=False)` calls `flash_success`

---

## B4 — Delete `_DropOrder` legacy shim

**File:** `hermes_cli/tui/tool_blocks/_header.py`

Delete class `_DropOrder` (lines 34–52). The class uses `inspect.stack()` to return a different list to test_tui_polish.py — a production/test divergence.

Change:
```python
_DROP_ORDER = _DropOrder(["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"])
```
to:
```python
_DROP_ORDER: list[str] = ["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"]
```

Remove `import inspect` if no other callers exist (grep first).

**File:** `tests/tui/test_tui_polish.py`

Update all `_DROP_ORDER` assertions to the real order:
- Line 170: `assert _DROP_ORDER == ["flash", ...]` → `assert _DROP_ORDER == ["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "remediation", "exit", "chevron", "flash"]`
- Line 609: `assert _DROP_ORDER[0] == "flash"` → `assert _DROP_ORDER[0] == "linecount"`
- Line 621: `assert _DROP_ORDER[-1] == "chevron"` → `assert _DROP_ORDER[-1] == "flash"`
- Lines 613–617: diff < stderrwarn order assertion — still true, keep.

**Tests (2)** in `tests/tui/test_tool_blocks.py` (new):
- `test_drop_order_is_plain_list` — `assert type(_DROP_ORDER) is list`
- `test_drop_order_real_order` — assert full list equals expected (no mock/stack tricks needed)

---

## B6 — OmissionBar `[hide]` → `[reset]`, remove duplicate advanced button

**File:** `hermes_cli/tui/tool_blocks/_shared.py`

**Step 1** — rename visible button. In `compose()` (around line 550):
```python
# Before:
yield Button(_T("[hide]"), classes="--ob-cap")
# After:
yield Button(_T("[reset]"), classes="--ob-cap")
```

**Step 2** — remove the advanced duplicate. Delete the `--ob-cap-adv` button from `compose()`:
```python
# Delete this line:
yield Button(self._reset_label(), classes="--ob-cap-adv --ob-advanced")
```

**Step 3** — remove the dead handler in `on_button_pressed`:
```python
# Delete these 3 lines:
elif "--ob-cap-adv" in classes:
    # G1: advanced [reset] = full reset
    pb.rerender_window(0, _VISIBLE_CAP)
```

**Step 4** — delete `_reset_label()` static method (now unused).

**Tests (3)** in new `tests/tui/test_omission_bar_reset.py`:
- `test_visible_reset_button_label` — mounted OmissionBar(position="bottom") has button with label containing "reset"
- `test_no_ob_cap_adv_button` — no button with class `--ob-cap-adv` in DOM
- `test_reset_rewinds_to_cap` — pressing `--ob-cap` button calls `rerender_window(0, _VISIBLE_CAP)` on parent block

Audit existing tests in `test_omission_bar.py` for `[hide]` assertions — update to `[reset]`.

---

## B7 — SubAgentHeader running glyph

**File:** `hermes_cli/tui/sub_agent_panel.py`

In `SubAgentHeader.update()`, add running indicator when `done is False` and `error_count == 0`.

**Rich branch** — insert after `segments = [...]` at line 51, before `_trim_tail_segments`:
```python
if not done and error_count == 0:
    segments.insert(0, ("running", _Text("● ", style="bold green")))
```

**Accessibility branch** — prepend before `self._badges.update(badge)`:
```python
badge = f"calls:{child_count} err:{error_count} dur:{elapsed_str}"
if error_count > 0 and error_kinds:
    badge += f" err-kinds:{','.join(error_kinds[:3])}"
if not done and error_count == 0:
    badge = f"[running] {badge}"
self._badges.update(badge)
```

Do NOT modify the class-mutation block (lines 77–85) — that block runs after `self._badges.update()` and modifying `tail`/`badge` there has no effect.

The running glyph must not appear when `done is True` (any outcome).

**Tests (3)** in `tests/tui/test_sub_agent_panel.py` (new or existing file):
- `test_running_glyph_when_not_done` — `update(child_count=2, error_count=0, elapsed_ms=1000, done=False)` → badges text contains "●"
- `test_no_running_glyph_when_done` — `update(..., done=True)` → badges text does not contain "●"
- `test_no_running_glyph_when_has_errors` — `update(error_count=1, done=False)` → badges text does not contain "●" (error color already signals state)

---

## B8 — ~~Delete dead `FooterPane.compact` CSS rule~~ (REMOVED — not dead)

**REMOVED FROM SPEC.** The original claim was wrong.

`FooterPane.on_resize` (`tool_panel.py:420–424`) calls `self.set_class(width < THRESHOLD_NARROW, "compact")` directly on `FooterPane`. The rule `FooterPane.compact > .footer-stderr { display: none; }` is live — it suppresses stderr in narrow terminals. Deleting it would regress that behaviour.

B8 is not a quick win; if the compact-mode strategy is to change, a separate spec is needed.

---

## B10 — EmptyStateRenderer category-aware messages

**File:** `hermes_cli/tui/body_renderers/empty.py`

`EmptyStateRenderer` inherits `self.payload` (a `ToolPayload`) from `BodyRenderer.__init__`. `self.payload.category` is a `ToolCategory`.

Add a module-level helper and use it in `build()`:

```python
def _get_empty_message(category) -> str:
    from hermes_cli.tui.tool_category import ToolCategory
    return {
        ToolCategory.SHELL:  "(no output)",
        ToolCategory.SEARCH: "No matches",
        ToolCategory.FILE:   "Empty file",
        ToolCategory.WEB:    "No content",
        ToolCategory.CODE:   "(no output)",
        ToolCategory.AGENT:  "(no result)",
        ToolCategory.MCP:    "(no result)",
    }.get(category, "(no output)")
```

Update `build()`:
```python
def build(self):
    from rich.text import Text
    msg = _get_empty_message(getattr(self.payload, "category", None))
    return Text(msg, style="dim")
```

Update `build_widget()` similarly (pass `msg` to `Static`).

**Tests (5)** in `tests/tui/test_body_renderers.py` (new or existing):
- `test_empty_renderer_shell_message` — category=SHELL → "(no output)"
- `test_empty_renderer_search_message` — category=SEARCH → "No matches"
- `test_empty_renderer_file_message` — category=FILE → "Empty file"
- `test_empty_renderer_web_message` — category=WEB → "No content"
- `test_empty_renderer_unknown_fallback` — category=None → "(no output)"

---

## B3 — Auto-collapse tail restoration

**File:** `hermes_cli/tui/tool_panel.py`

**Problem:** `_apply_complete_auto_collapse` calls `self.collapsed = True`, which triggers `watch_collapsed(True)`. `watch_collapsed` saves `self._block._visible_start`, but `_visible_start` is 0 at streaming end (user was watching tail via auto-scroll). On expand, `saved > 0` guard blocks the restore, so the block reopens at the top.

**Fix:** In `_apply_complete_auto_collapse`, before `self.collapsed = should_collapse`, pre-seed `_saved_visible_start` to the tail position when first-time auto-collapsing:

```python
if should_collapse:
    # Pre-seed saved position to tail so expand restores tail, not top.
    # Only when user hasn't manually set a position (_saved_visible_start is None).
    if self._saved_visible_start is None and self._block is not None:
        visible_cap = int(getattr(self._block, "_visible_cap", 200) or 200)
        self._saved_visible_start = max(0, total - visible_cap)
```

Place this block after `threshold` computation and before `self.collapsed = should_collapse`. The subsequent `watch_collapsed(True)` will overwrite with `_block._visible_start` (still 0), so the pre-seed must happen in `_apply_complete_auto_collapse` and the `watch_collapsed` save must check whether a better value already exists:

In `watch_collapsed`:
```python
if new:
    # Save visible_start; prefer pre-seeded tail position over 0
    if hasattr(self._block, "_visible_start"):
        current = self._block._visible_start
        if self._saved_visible_start is None or current > 0:
            self._saved_visible_start = current
```

And remove the `if saved > 0:` guard in the expand path — replace with just calling `rerender_window` whenever `_saved_visible_start is not None`. (When saved == 0 and total <= visible_cap, all lines are visible anyway so rerendering window(0, total) is harmless.)

**Tests (3)** in `tests/tui/test_tool_blocks.py`:
- `test_auto_collapse_seeds_tail_position` — after `_apply_complete_auto_collapse` with total=300, cap=200, `_saved_visible_start == 100`
- `test_expand_after_auto_collapse_restores_tail` — after auto-collapse+expand, `rerender_window` called with `(100, 300)` not `(0, 200)`
- `test_expand_no_scroll_when_total_within_cap` — total=50, cap=200 → `_saved_visible_start == 0`, expand doesn't error

---

## Test file targets

| Issue | Test file |
|-------|-----------|
| B11 | `tests/tui/test_streaming_tool_block.py` |
| B4  | `tests/tui/test_tui_polish.py` (update), `tests/tui/test_tool_blocks.py` (new) |
| B6  | `tests/tui/test_omission_bar.py` (update), new `tests/tui/test_omission_bar_reset.py` |
| B7  | `tests/tui/test_sub_agent_panel.py` (new or extend) |
| B10 | `tests/tui/test_body_renderers.py` |
| B3  | `tests/tui/test_tool_blocks.py` |

**Total new tests: ~22** (B8 removed — was 1 test)

---

## Commit order

1. B11 (flash branch) — 1 line, zero risk
2. B4 (DropOrder delete + test update) — test-only impact
3. B6 (OmissionBar rename + remove dup) — UI label change
4. B7 (running glyph) — additive
5. B10 (EmptyStateRenderer messages) — additive
6. B3 (tail restore) — most logic, save for last
