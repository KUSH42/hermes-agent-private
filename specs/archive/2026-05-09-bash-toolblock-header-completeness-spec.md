# Bash Tool Block — Header Completeness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F2 (screenshot audit 2026-05-09)
**Test file:** `tests/tui/test_bash_toolblock_header.py`
**Estimated tests:** 7
**Concept doc:** `docs/concept.md` PHASE × KIND × DENSITY (FROZEN at v3.6 — this spec implements existing clauses, does not propose new ones)

---

## Summary

Screenshot S1 (2026-05-09 21:50:20) shows a Bash invocation rendered as a bare body (`timeout: 15 / cwd: …`) with no KIND icon, no tool-name label, and no top frame edge. The block reads as orphan content. The concept doc requires every tool block to carry a header that names KIND and PHASE; the `render_header` flag on `ToolSpec` and the `ToolBlock._header_lifted` flag gate this. This spec identifies which path suppresses the header for the Bash tool (`ToolCategory.SHELL`) and restores it unconditionally across all `ToolCallState` values.

---

## BASHHDR-1 — Header always rendered for Bash

### Problem

The Bash tool is registered as `ToolSpec(name="bash", category=ToolCategory.SHELL, streaming=True)` (`tool_category.py:506`) — `render_header` is **not** set explicitly; it relies on the dataclass default of `True`. The `terminal` tool at line 505 sets `render_header=False` explicitly. The header renders via `ToolHeader._render_v4()` in `tool_blocks/_header.py`. Two suppression paths exist in the codebase:

(b) `_render_v4()` short-circuits at `_header.py:317`:
```python
if not spec.render_header:
    self.styles.height = 0
    return Text()
```
For `bash`, `render_header=True` by default; but if something overrides the ToolSpec at runtime the header collapses to zero height silently.

(c) The header mounts asynchronously and the screenshot caught a race. `ToolBlock.compose()` (`_block.py:205–208`) yields `self._header` before `self._body` only when `_header_lifted is False`. If `_header_lifted` is `True` (set by `ToolPanel` to own the header at panel level), the header is absent from the block's own DOM — a panel-side race may expose the body before the panel mounts its copy.

Investigation step zero:
1. At runtime, log `spec_for("bash").render_header` to confirm it is `True`.
2. Inspect `ToolBlock._header_lifted` for the failing block — if `True`, the panel is responsible for the header and the race is in `ToolPanel`, not `_block.py`.
3. Grep for any code that mutates `_header._hidden` or `spec.render_header` for `bash`: `grep -n "_hidden\|render_header" hermes_cli/tui/tool_blocks/_block.py` — only `terminal` should set `_hidden=True` (`_block.py:168`).

### Fix

If root cause is (b): ensure no runtime code path sets `render_header=False` or `_header._hidden=True` for bash blocks. Additionally, make `render_header=True` explicit on the bash `ToolSpec` at `tool_category.py:506` (currently implicit via dataclass default) so future readers cannot miss it. Change the line to: `ToolSpec(name="bash", category=_SHELL, primary_arg="command", primary_result="lines", streaming=True, render_header=True)`.

If root cause is (c): the compose order already yields header before body. The fix is to ensure `ToolPanel` mounts its adopted header before body-population writes land (see BASHHDR-2 for the mount-order assertion).

Either way, the invariant to enforce: for a `ToolCategory.SHELL` block in any `ToolCallState`, `ToolHeader` must be present in the widget tree and have non-zero height.

For Bash specifically, the icon comes from `_CATEGORY_DEFAULTS[ToolCategory.SHELL].ascii_fallback = "$"` (`tool_category.py:55`) via `ToolHeader._refresh_tool_icon()` (`_header.py:186–199`). No hardcoding in `_header.py`; the fallback chain is: `agent.display.get_tool_icon(tool_name)` → `_CATEGORY_DEFAULTS[spec.category].ascii_fallback`. There are two nested `except Exception` guards in `_refresh_tool_icon()`: the outer at `_header.py:193` catches any failure from `agent.display` import/call and falls through to the category lookup; the inner at `_header.py:198` catches any failure in `spec_for` / `_CATEGORY_DEFAULTS` lookup and falls back to `"?"`. Both are `except Exception` (not narrowly `ImportError`).

### Behavior table

| ToolCategory | ToolCallState | Body content | Header visible | Icon |
|---|---|---|---|---|
| SHELL (bash) | PENDING / GENERATED | block not yet mounted | n/a | n/a |
| SHELL (bash) | STARTED | empty | yes | `$` (SHELL ascii_fallback) |
| SHELL (bash) | STREAMING | `timeout: 15 / cwd: …` lines arriving | yes | `$` |
| SHELL (bash) | COMPLETING | body finalized, diff merge | yes | `$` |
| SHELL (bash) | DONE | command + output | yes | `$` |
| SHELL (bash) | ERROR | command + stderr | yes | `$` |
| SHELL (bash) | CANCELLED / REMOVED | block still in DOM until removed | yes (until removal) | `$` |

### Tests (6, BASHHDR-2 adds 1 more = 7 total)

- `test_bash_header_present_started` — mount a Bash `StreamingToolBlock` in `STARTED` state with empty body; assert `ToolHeader` is `block.children[0]` and `ToolHeader.styles.height != 0`.
- `test_bash_header_present_streaming_with_body` — inject a body line via `block.append_line("timeout: 15 / cwd: /tmp")` on a mounted `StreamingToolBlock` (note: `append_line` adds output to the log widget; it does not change `ToolCallState`); assert `ToolHeader` is still `block.children[0]` and has non-zero height.
- `test_bash_header_present_done` — call `block.complete(duration="0.1s", is_error=False)` on a mounted `StreamingToolBlock`; assert `ToolHeader` is `block.children[0]` and has non-zero height.
- `test_bash_header_present_error` — call `block.complete(duration="0.1s", is_error=True)` on a mounted `StreamingToolBlock`; assert `ToolHeader` is `block.children[0]` and has non-zero height.
- `test_bash_icon_is_shell_ascii_fallback` — assert that a mounted Bash `ToolHeader` has `_tool_icon == "$"` (the `ascii_fallback` from `_CATEGORY_DEFAULTS[ToolCategory.SHELL]`); exercise the fallback path by `sys.modules.pop("agent.display", None)` (not `del` — `del` raises `KeyError` if the module was never imported) so the `from agent.display import get_tool_icon` line raises `ModuleNotFoundError`; the outer `except Exception` guard at `_header.py:193` catches it and falls through to the category fallback.
- `test_bash_render_header_spec_flag` — assert `spec_for("bash").render_header is True`; ensures the suppression guard in `_render_v4()` cannot fire for bash.

---

## BASHHDR-2 — Mount order: header before body

### Problem

If `_header_lifted is True`, `ToolBlock.compose()` does not yield the header (guarded at `_block.py:206–208`). The panel adopts it. A race between panel-level header mount and body-population writes may leave the body visible before the header is mounted into the panel's DOM.

### Fix

In `tool_blocks/_block.py`, verify `compose()` always yields `self._header` first when `_header_lifted is False`. No change needed for that path — `_block.py:205–208` already does this.

For the panel-lifted path: add a dev-mode assertion (`HERMES_DEV=1`) that `ToolPanel` (`tool_panel/_core.py:133`) — which sets `self._block._header_lifted = True` at `_core.py:287` — has mounted the adopted `ToolHeader` before any body-population writes land. The assertion target is the `ToolPanel` instance, not the block.

### Tests (1, in same file)

- `test_header_mounted_before_body` — pilot mounts a bare `StreamingToolBlock` (no `ToolPanel` wrapper; `_header_lifted` defaults to `False`, it is not a constructor parameter); immediately after `on_mount` resolves, assert `block.children[0]` is a `ToolHeader` instance.

---

## Files Changed

| File | Status | Reason |
|---|---|---|
| `hermes_cli/tui/tool_category.py` | Modified | Add explicit `render_header=True` to bash `ToolSpec` (BASHHDR-1) |
| `hermes_cli/tui/tool_blocks/_block.py` | Modified | BASHHDR-2 dev-mode assertion; BASHHDR-1 fix if `_header_lifted` race |
| `hermes_cli/tui/tool_blocks/_header.py` | Modified if needed | BASHHDR-1 fix if `render_header` suppression is the root cause |
| `tests/tui/test_bash_toolblock_header.py` | New | 7 tests for BASHHDR-1 and BASHHDR-2 |

---

## Implementation Plan

1. **Investigate root cause** — run runtime trace per BASHHDR-1 investigation steps; determine whether (b) or (c) is the actual cause.
2. **BASHHDR-1** — apply targeted fix to the identified suppression path (guard at definition or mutation site).
3. **BASHHDR-2** — add dev-mode assertion in `_block.py` for mount order (non-lifted path) and note panel-lifted path for future follow-up.
4. **Tests** — create `tests/tui/test_bash_toolblock_header.py` with `TestBashHeader` (6 tests) and `TestBashMountOrder` (1 test).

---

## Test file layout

```python
# tests/tui/test_bash_toolblock_header.py

class TestBashHeader: ...        # 6 tests (BASHHDR-1)
class TestBashMountOrder: ...    # 1 test (BASHHDR-2)
```
