# Exception Handling Compliance — EH-B: Tool Blocks / Panel / Group

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** EH-B-01..EH-B-09
**Test file:** `tests/tui/test_eh_b_tool_blocks.py`
**Estimated tests:** 7

---

## Summary

Nine files in `tool_blocks/`, `tool_panel/`, and `tool_group.py` contain bare `except` blocks that violate the project rule. Violations fall into:
- **Hot render / action path** — add `_log.debug("…", exc_info=True)`, one test each.
- **Best-effort / teardown / CSS-lookup / optional-import fallback** — add business-reason comment, no test needed.

Many sites in `_header.py` and `_streaming.py` already have `# noqa: bare-except` — replace with a real business-reason comment or a log call.

---

## EH-B-01 — `_block.py`: diff colors and render body

### Problem

- **Line 207** — `_diff_bg_colors`: `_log.debug(...)` present but no `exc_info=True`.
- **Line 217** — `_diff_fg_colors`: `except Exception: # noqa: bare-except` returns fallback tuple, no comment.
- **Line 238** — `_render_body` CSS variable lookup: `# noqa: bare-except`, no comment.
- **Line 247** — `_render_body` Syntax render: `# noqa: bare-except`, no comment, hot path.

### Fix

Line 207: add `exc_info=True` to existing log call.

Line 217 (comment-only — fallback is always safe):
```python
except Exception:  # SkinColors/app attr unavailable; fall back to hardcoded fg constants
```

Line 238 (comment-only — pre-mount CSS):
```python
except Exception:  # get_css_variables unavailable before mount; theme defaults to "monokai"
```

Line 247 (log — unexpected Syntax render failure):
```python
except Exception:
    _log.debug("Syntax render fallback for lang=%s", lang, exc_info=True)
```

### Tests (2)
- `test_block_diff_bg_colors_logs_exc_info` — mock `get_css_variables` to raise, assert `_log.debug` called with `exc_info=True`. (Covers line 207 only; line 217 `_diff_fg_colors` gets a comment-only fix and is intentionally untested.)
- `test_block_render_body_syntax_logs_exc_info` — mock `rich.syntax.Syntax` to raise, assert `_log.debug` called with `exc_info=True`.

---

## EH-B-02 — `_header.py`: 19 `# noqa: bare-except` violations

### Problem

Lines 166, 178, 206, 270, 276, 369, 412, 581, 595, 609, 640, 648, 680, 682, 696, 743, 787, 867, 907 — all use `# noqa: bare-except` with no business-reason comment. All are best-effort UI decoration / optional import guards.

`_header.py` already has `_log`.

### Fix (comment-only for all 19)

| Line | Comment to add |
|------|----------------|
| 166 | `# get_css_variables unavailable before mount; use hardcoded fallback colors` |
| 178 | `# agent.display not present in all deployments; fall through to category fallback` |
| 206 | `# ResultKind import failure (partial install); maps remain empty, no hint shown` |
| 270 | `# console.color_system unavailable; default to non-accessible mode` |
| 276 | `# tool_category unavailable; skip header render entirely` |
| 369 | `# error-kind icon lookup failed; fall back to plain hero text` |
| 412 | `# get_css_variables unavailable; fall back to SkinColors error color` |
| 581 | `# FeedbackService unavailable (e.g. test harness); flash is decorative, safe to skip` |
| 595 | `# FeedbackService unavailable; success flash is decorative, safe to skip` |
| 609 | `# FeedbackService unavailable; error flash is decorative, safe to skip` |
| 640 | `# _open_path_action failed (OS open error); click silently ignored per UX spec` |
| 648 | `# _copy_text_with_hint unavailable; double-click copy is best-effort` |
| 680 | `# ContextMenu not yet mounted; show-at-center is a best-effort affordance` |
| 682 | `# content_region unavailable pre-layout; context menu silently suppressed` |
| 696 | `# tool_category unavailable; is_shell defaults to False, menu still renders` |
| 743 | `# tool_category unavailable; is_shell defaults to False, menu still renders` |
| 787 | `# ContextMenu not yet mounted; context menu silently suppressed` |
| 867 | `# microcopy widget may not be mounted; None return is the documented contract` |
| 907 | `# app reference unavailable (e.g. unit test without mount); skip SkinColors lookup` |

### Tests
None — comment-only.

---

## EH-B-03 — `_shared.py`: 4 violations

### Problem

Lines 301, 414, 439, 720 — bare `except Exception: pass` with no comment.

### Fix (all comment-only)

Line 301 (`header_label_v4` entire render):
```python
except Exception:  # defensive catch for entire label render; "" is always a safe fallback
```

Line 414 (`ToolCategory` import guard):
```python
except Exception:  # ToolCategory import unavailable; skip category-specific args formatting
```

Line 439 (`ToolCategory.SHELL` check):
```python
except Exception:  # ToolCategory.SHELL check failed (import unavailable); skip $ prefix
```

Line 720 (`OmissionBar` button guard):
```python
except Exception:  # .--ob-cap button not yet mounted; skip --at-default guard and proceed
```

### Tests
None — comment-only.

---

## EH-B-04 — `_streaming.py`: 13+ violations

### Problem (13 violations)

All sites use `# noqa: bare-except`. `_streaming.py` already has `logger = logging.getLogger(__name__)`.

### Fix

**Lines requiring `logger.debug(exc_info=True)`** (unexpected hot-path failures):

Line 475 (`InlineImage` mount):
```python
except Exception:
    logger.debug("InlineImage mount failed for path=%s", image_path, exc_info=True)
```

Line 502 (`media_player` mount):
```python
except Exception:
    logger.debug("media_player mount failed", exc_info=True)
```

**All other sites — comment-only** (pre-mount config reads, optional-import guards, best-effort decoration):

| Line | Comment |
|------|---------|
| 205 | `# config unavailable on test mount; safe default used` |
| 210 | `# microcopy widget not yet mounted; None is documented contract` |
| 214 | `# body log widget not yet mounted; cached ref simply absent` |
| 230 | `# spec_for/secondary_args_text optional; header still renders` |
| 439 | `# block may be completed before mount; cwd label is decorative` |
| 452 | `# spec_for unavailable; args row is optional decoration` |
| 542 | `# optional import; microcopy silently suppressed` |
| 557 | `# ToolCategory import optional; shimmer phase best-effort` |
| 658 | `# panel may not be mounted; scrolled_up defaults to False` |
| 664 | `# tail widget may not be mounted; chip update best-effort` |
| 947 | `# widget not mounted; None return is documented contract` |

### Tests (2)
- `test_streaming_try_mount_media_image_logs_exc_info` — mock `InlineImage.mount` to raise, assert `logger.debug` called with `exc_info=True`.
- `test_streaming_try_mount_media_player_logs_exc_info` — patch `hermes_cli.tui.tool_blocks._streaming.<media_player_import_target>` (local import inside `_try_mount_media`) to raise `RuntimeError`; assert `logger.debug` called with `exc_info=True`. (Implementer: confirm exact import target path via `grep "media_player" _streaming.py` before writing the patch target.)

---

## EH-B-05 — `tool_group.py`: 10 violations

### Problem

Lines 123, 391, 618, 647, 687, 701, 828, 871, 959, 1023 — all `except Exception: pass` with no comment. `tool_group.py` already has `_log`.

### Fix (all comment-only)

```python
# line 123
except Exception:  # config unavailable (e.g. test environment); grouping defaults to enabled
# lines 391, 959  (verify both are _svc_browse guard sites before using this comment on 959)
except Exception:  # _svc_browse not available; browse-anchor rebuild is best-effort
# line 618
except Exception:  # widget not fully mounted; CSS group-state class is decorative
# line 647
except Exception:  # ToolBlock query failed (partially mounted tree); empty label is safe
# lines 687, 828, 871, 1023
except Exception:  # read_raw_config unavailable; hardcoded default window/threshold is safe
# line 701
except Exception:  # ToolBlock query failed in partially mounted tree; False is safe default
```

### Tests
None — comment-only.

---

## EH-B-06 — `tool_panel/_actions.py`: 13 violations

### Problem

Lines 75, 100, 357, 469, 509, 568, 597, 725, 801, 1008, 1085, 1094, 1241 — all `# noqa: bare-except` or bare swallows, no business-reason comment.

### Fix (all comment-only)

> Note: lines 75, 100, and 1241 already use `except ValueError:` in the source — the fix is comment-only, not a handler change. If any site turns out to use `except Exception:` instead, keep the broad handler and add the comment; do not narrow.

```python
# lines 75, 100, 1241
except ValueError:  # tier not in density cycle (unknown enum value); DEFAULT is safe
# line 357
except Exception:  # OS open failure surfaced to user via _flash_header("open failed")
# line 469
except Exception:  # history save is best-effort; input proceeds regardless
# line 509
except Exception:  # retry failure surfaced to user via _flash_header("retry failed")
# lines 568, 597
except Exception:  # CopyableRichLog not yet mounted; falls back to action_copy_body()
# line 725
except Exception:  # CopyableRichLog not yet mounted; scroll is a no-op before first render
# line 801
except Exception:  # panel may be unmounting; PathFocused message is best-effort
# lines 1008, 1085, 1094
except Exception:  # OmissionBar query failed (widget not mounted); None/no-op is safe
```

### Tests
None — comment-only.

---

## EH-B-07 — `tool_panel/_completion.py`: 2 violations

### Problem

Line 271 (`_maybe_swap_renderer`, `remove_class` call) and line 446 (`on_complete` feedback flash) — `# noqa: bare-except` with no comment.

### Fix (both comment-only)

Line 271:
```python
except Exception:  # remove_class may fail on partially initialized widget; swap continues
```

Line 446:
```python
except Exception:  # FeedbackService unavailable (e.g. test harness); "done" flash is decorative
```

### Tests
None — comment-only.

---

## EH-B-08 — `tool_panel/_core.py`: 6 violations

### Problem

Lines 299, 319, 338, 349, 370, 387 — mix of FeedbackService guards and attribute lookups. `_core.py` has `_log`.

### Fix

Line 338 (`watch_collapsed` rerender — unexpected render error): **log**:
```python
except Exception:
    _log.debug("rerender_window on uncollapse failed", exc_info=True)
```

All other lines — **comment-only**:
```python
# line 299
except Exception:  # FeedbackService not yet registered; header channel optional
# line 319
except Exception:  # FeedbackService unavailable on unmount; deregistration best-effort
# line 349
except AttributeError:  # add/remove_class fails on partially initialized widget; CSS best-effort
# line 370
except Exception:  # _svc_tools not yet attached; view-state lookup returns None safely
# line 387
except Exception:  # app not yet available pre-mount; thread_id check skipped
```

### Tests (1)
- `test_core_watch_collapsed_rerender_logs_exc_info` — mock `rerender_window` to raise, call `watch_collapsed(old=True, new=False)`, assert `_log.debug` called with `exc_info=True`.

---

## EH-B-09 — `tool_panel/_footer.py`: 5 violations

### Problem

Line 216 (`_update_preview`, render failure), line 498 (`_render_footer`, existing log missing `exc_info`), lines 527, 532, 537 (artifact button teardown). `_footer.py` has `_log`.

### Fix

Line 216 — **log**:
```python
except Exception:
    _log.debug("preview update failed", exc_info=True)
```

Line 498 — add `exc_info=True` to existing `_log.debug` call.

Lines 527, 532, 537 — **comment-only**:
```python
except Exception:  # artifact button may have been removed by a concurrent refresh; teardown safe
```

### Tests (2)
- `test_footer_body_pane_preview_update_logs_exc_info` — mock Text to raise, assert `_log.debug` called with `exc_info=True`.
- `test_footer_render_footer_accent_exc_info` — mock `get_css_variables()` to raise, assert `_log.debug` called with `exc_info=True`.

---

## Implementation order

1. EH-B-01 (`_block.py`) — small, self-contained
2. EH-B-03 (`_shared.py`) — comment-only
3. EH-B-05 (`tool_group.py`) — comment-only
4. EH-B-06 (`_actions.py`) — comment-only batch
5. EH-B-07 (`_completion.py`) — comment-only
6. EH-B-08 (`_core.py`) — one log + comments
7. EH-B-09 (`_footer.py`) — one log + exc_info + comments
8. EH-B-04 (`_streaming.py`) — two logs + many comments
9. EH-B-02 (`_header.py`) — 19 comment substitutions (largest churn, no logic change)

---

## Test file layout

```python
# tests/tui/test_eh_b_tool_blocks.py
"""EH-B compliance tests — exception-handling in tool_blocks / tool_panel / tool_group."""
from __future__ import annotations
from unittest.mock import MagicMock, patch
import pytest

class TestBlockDiffColors:  # EH-B-01 (2 tests)
    def test_block_diff_bg_colors_logs_exc_info(self): ...
    def test_block_render_body_syntax_logs_exc_info(self): ...

class TestStreamingMedia:  # EH-B-04 (2 tests)
    def test_streaming_try_mount_media_image_logs_exc_info(self): ...
    def test_streaming_try_mount_media_player_logs_exc_info(self): ...

class TestCoreWatchCollapsed:  # EH-B-08 (1 test)
    def test_core_watch_collapsed_rerender_logs_exc_info(self): ...

class TestFooterPane:  # EH-B-09 (2 tests)
    def test_footer_body_pane_preview_update_logs_exc_info(self): ...
    def test_footer_render_footer_accent_exc_info(self): ...

# Total: 7 tests
```
