# Exception Handling Compliance — EH-D: Widgets

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** EH-D-01..EH-D-14
**Test file:** `tests/tui/test_eh_d_widgets.py`
**Estimated tests:** 15

---

## Summary

14 widget modules contain bare `except` blocks that violate the project rule. Most violations are in render/animation paths where a fallback value is correct but the business reason is unstated. A minority are in action paths where the exception should be logged.

Classification:
- **LOG** — add `_log.debug(..., exc_info=True)` (or `_log.warning` for user-visible failures)
- **COMMENT** — add one-line business-reason comment; no test needed

Modules that need `import logging; _log = logging.getLogger(__name__)` added:
- `widgets/__init__.py`, `anim_config_panel.py`, `bash_output_block.py`, `inline_media.py`, `media.py`, `message_panel.py`, `overlays.py`, `prose.py`, `thinking.py`

---

## EH-D-01 — `widgets/__init__.py`: 10 violations

### Problem

Lines 115, 183, 197, 203, 216, 304, 833, 840, 959, 1259. Mix of skin/CSS lookup fallbacks and widget lifecycle guards. No module `_log`.

### Fix

All **COMMENT-only** (all are render fallbacks or pre-mount guards):

| Line | Comment |
|------|---------|
| 115 | `# skin color lookup failed; use hardcoded fallback` |
| 183 | `# config dict read failed; use empty defaults` |
| 197 | `# widget refresh failed pre-mount; skip silently` |
| 203 | `# CSS variable lookup unavailable; use default value` |
| 216 | `# reactive set failed before mount; skip gracefully` |
| 304 | `# widget absent or unmounted; return early is correct` |
| 833 | `# best-effort UI update; widget may not be mounted` |
| 840 | `# best-effort UI update; widget may not be mounted` |
| 959 | `# best-effort turn-boundary cleanup; widget may be absent` |
| 1259 | `# best-effort status update; widget may be absent` |

### Tests
None — comment-only.

---

## EH-D-02 — `anim_config_panel.py`: 8 violations

### Problem

Lines 362, 366, 549, 568, 583, 632, 646, 760 — all in animation config sliders/pickers. No module `_log`.

### Fix

All **COMMENT-only** (animation panel mutations are decorative):

| Line | Comment |
|------|---------|
| 362 | `# slider widget absent pre-mount; value update skipped` |
| 366 | `# label widget absent pre-mount; label update skipped` |
| 549 | `# reactive not yet initialized; slider value skipped` |
| 568 | `# anim config widget absent; refresh skipped` |
| 583 | `# slider value out of range or widget absent; step skipped` |
| 632 | `# option list widget absent; selection skipped` |
| 646 | `# color preview widget absent; color update skipped` |
| 760 | `# index out of range for current preset list; selection no-op` |

### Tests
None — comment-only.

---

## EH-D-03 — `bash_output_block.py:81`

### Problem

Line 81: `except Exception: pass` in `push_line`. No module `_log`.

### Fix

Add `_log`. Replace with **LOG**:
```python
except Exception:
    _log.debug("push_line: line append failed", exc_info=True)
```

### Tests (1)
- `test_bash_output_push_line_logs_error` — mock `self.write` to raise, call `push_line("hello")`, assert `_log.debug` called with `exc_info=True`.

---

## EH-D-04 — `code_blocks.py`: 12 violations

### Problem

Lines 90, 119, 133, 142, 250, 261, 276, 282, 290, 303, 335, 454 — mix of Syntax render failures, mermaid render callbacks, and CSS lookups.

### Fix

Lines 282 and 290 (mermaid render callback failures) — **LOG** (unexpected render failure):
```python
# line 282
except Exception:
    _log.debug("mermaid render callback failed", exc_info=True)
    self._on_mermaid_rendered(rendered)
# line 290
except Exception:
    _log.debug("mermaid render subprocess failed", exc_info=True)
    self._on_mermaid_rendered(rendered)
```

All others — **COMMENT-only**:

| Line | Comment |
|------|---------|
| 90 | `# Syntax init failed (bad theme); plain text is safe fallback` |
| 119 | `# CSS variable lookup failed; use default theme` |
| 133 | `# widget absent pre-mount; refresh skipped` |
| 142 | `# render_markup failed; display continues with stale content` |
| 250 | `# is_mounted check failed; treat as unmounted` |
| 261 | `# widget absent during refresh; skip silently` |
| 276 | `# is_mounted check failed; treat as unmounted` |
| 303 | `# content update failed; widget may be detached` |
| 335 | `# CSS variables unavailable; syntax highlight uses cached vars` |
| 454 | `# copy action best-effort; widget may not be mounted` |

### Tests (2)
- `test_mermaid_render_callback_logs_exc_info` — line 282
- `test_mermaid_subprocess_logs_exc_info` — line 290

---

## EH-D-05 — `inline_media.py:132,219`

### Problem

Line 132 (`_load_image` failure returns early), line 219 (`_load_video` failure). No module `_log`.

### Fix

Add `_log`. Both **LOG**:
```python
# line 132
except Exception:
    _log.debug("InlineMedia image load failed", exc_info=True)
    return
# line 219
except Exception:
    _log.debug("InlineMedia video load failed", exc_info=True)
```

### Tests (2)
- `test_inline_media_image_load_logs_error`
- `test_inline_media_video_load_logs_error`

---

## EH-D-06 — `media.py:192,241`

### Problem

Line 192 (`MediaWidget._load` failure), line 241 (`_update` failure). No module `_log`.

### Fix

Add `_log`. Both **LOG**:
```python
# line 192
except Exception:
    _log.debug("MediaWidget._load failed", exc_info=True)
# line 241
except Exception:
    _log.debug("MediaWidget._update failed", exc_info=True)
```

### Tests (2)
- `test_media_widget_load_logs_error`
- `test_media_widget_update_logs_error`

---

## EH-D-07 — `message_panel.py`: 6 violations

### Problem

Lines 318, 362, 384, 436, 647, 714. Mix of render paths and UI updates. No module `_log`.

### Fix

All **COMMENT-only** (all are render helpers or best-effort display updates):

| Line | Comment |
|------|---------|
| 318 | `# prose render failed; message panel shows empty content` |
| 362 | `# widget absent during update; skip gracefully` |
| 384 | `# widget absent during refresh; skip gracefully` |
| 436 | `# CSS variable lookup failed; use default colour` |
| 647 | `# scroll-to position failed; panel is already rendered` |
| 714 | `# widget absent during cleanup; skip gracefully` |

### Tests
None — comment-only.

---

## EH-D-08 — `overlays.py`: 5 violations

### Problem

Lines 504, 645, 667, 688, 706. Mix of widget query guards and search input reset. No module `_log`.

### Fix

Line 504 (`ContentSwitcher` toggle failure) — **LOG**:
```python
except Exception:
    _log.debug("overlay ContentSwitcher toggle failed", exc_info=True)
```

Lines 645, 667, 688, 706 — **COMMENT-only**:

| Line | Comment |
|------|---------|
| 645 | `# widget absent during dismiss; return early is correct` |
| 667 | `# search query widget absent; filter not applied` |
| 688 | `# search input absent; query defaults to empty string` |
| 706 | `# widget absent during reset; skip gracefully` |

### Tests (1)
- `test_overlays_content_switcher_toggle_logs_error`

---

## EH-D-09 — `plan_panel.py`: 10 violations

### Problem

Lines 124, 202, 383, 393, 590, 612, 631, 675, 684, 701. Plan panel render and DOM-query guards.

### Fix

All **COMMENT-only** (all are render helpers, cost calculations, or DOM queries during partial mount):

| Line | Comment |
|------|---------|
| 124 | `# plan data parse failed; panel renders with empty plan` |
| 202 | `# ToolBlock query failed (partially mounted); skip plan entry` |
| 383 | `# cost_usd parse failed; use 0.0 as safe display fallback` |
| 393 | `# token count parse failed; use 0 as safe display fallback` |
| 590 | `# widget absent during refresh; skip gracefully` |
| 612 | `# cost label update failed; display continues with stale value` |
| 631 | `# plan entry widget absent; row update skipped` |
| 675 | `# tool call list parse failed; empty list is safe fallback` |
| 684 | `# tool call list parse failed; empty list is safe fallback` |
| 701 | `# cost_usd calculation failed; 0.0 is safe display fallback` |

### Tests
None — comment-only.

---

## EH-D-10 — `prose.py:207,363`

### Problem

Lines 207, 363 — render helper bare swallows. No module `_log`.

### Fix

Both **COMMENT-only**:
```python
# line 207
except Exception:
    # Markdown render failed; prose widget shows empty content
    pass
# line 363
except Exception:
    # Rich markup render failed; prose widget shows empty content
    pass
```

### Tests
None — comment-only.

---

## EH-D-11 — `renderers.py`: 8 violations

### Problem

Lines 145, 225, 323, 733, 748, 780, 893, 905. Mix of skin color lookups and CSS fallbacks.

### Fix

All **COMMENT-only** (all are render helper fallback paths):

| Line | Comment |
|------|---------|
| 145 | `# skin color lookup failed; use hardcoded fallback` |
| 225 | `# CSS variable unavailable; use default value` |
| 323 | `# widget absent during render update; skip gracefully` |
| 733 | `# fade/accent lookup failed; return cached fallback values` |
| 748 | `# banner color lookup failed; skip colour update` |
| 780 | `# SkinColors lookup failed; use hardcoded gold fallback` |
| 893 | `# best-effort render hook; widget may be absent` |
| 905 | `# best-effort render hook; widget may be absent` |

### Tests
None — comment-only.

---

## EH-D-12 — `status_bar.py`: 7 violations

### Problem

Lines 64, 73, 263, 366, 440, 662, 1006. All are CSS/color lookup helpers that return fallback values.

### Fix

All **COMMENT-only** (all are static lookup helpers; fallback return is correct):

| Line | Comment |
|------|---------|
| 64 | `# CSS variable lookup failed; return caller-supplied default` |
| 73 | `# CSS variable lookup failed; return caller-supplied default` |
| 263 | `# colour resolve failed; use hardcoded fallback blue` |
| 366 | `# colour resolve failed; use hardcoded fallback blue` |
| 440 | `# colour resolve failed; use hardcoded fallback blue` |
| 662 | `# flash state query failed; treat as no active flash` |
| 1006 | `# URL truncation failed; return first 30 chars as safe fallback` |

### Tests
None — comment-only.

---

## EH-D-13 — `thinking.py`: 4 violations

### Problem

Lines 189, 351, 500, 526 — all in thinking/reasoning display path. No module `_log`.

### Fix

All **COMMENT-only** (best-effort streaming display):

| Line | Comment |
|------|---------|
| 189 | `# thinking content parse failed; widget shows empty content` |
| 351 | `# streaming widget absent; thinking append skipped` |
| 500 | `# scroll target unavailable; thinking display continues` |
| 526 | `# widget absent during cleanup; skip gracefully` |

### Tests
None — comment-only.

---

## EH-D-14 — `widgets/utils.py`: 9 violations

### Problem

Lines 53, 67, 155, 241, 250, 266, 289, 298, 307. All are utility functions that return fallback values.

### Fix

All **COMMENT-only** (utility helpers; fallback return is documented contract):

| Line | Comment |
|------|---------|
| 53 | `# widget property lookup failed; skip gracefully` |
| 67 | `# fallback return is the documented contract for this helper` |
| 155 | `# width probe failed; use 74-char fallback` |
| 241 | `# widget query failed; False is safe default` |
| 250 | `# best-effort update; widget may be absent` |
| 266 | `# terminal width probe failed; use 128-col fallback` |
| 289 | `# is_mounted probe failed; assume mounted` |
| 298 | `# is_mounted probe failed; assume mounted` |
| 307 | `# is_mounted probe failed; assume mounted` |

### Tests
None — comment-only.

---

## Implementation order

1. Add `_log` to modules lacking it (one-liner per module, prerequisite for LOG fixes):
   `widgets/__init__.py`, `anim_config_panel.py`, `bash_output_block.py`, `code_blocks.py`,
   `inline_media.py`, `media.py`, `message_panel.py`, `overlays.py`, `prose.py`, `thinking.py`

2. Comment-only fixes (batch per file, no tests):
   EH-D-01, 02, 04 (non-mermaid lines), 07, 09, 10, 11, 12, 13, 14

3. LOG fixes with tests:
   EH-D-03 (`bash_output_block`), EH-D-04 (mermaid lines), EH-D-05, 06, 08

---

## Test file layout

```python
# tests/tui/test_eh_d_widgets.py
"""EH-D compliance tests for hermes_cli/tui/widgets/ exception handling."""
from __future__ import annotations
from unittest.mock import MagicMock, patch
import pytest

class TestBashOutputBlock:   # 1 test:  EH-D-03
    def test_bash_output_push_line_logs_error(self): ...

class TestCodeBlocks:        # 2 tests: EH-D-04 (mermaid callbacks)
    def test_mermaid_render_callback_logs_exc_info(self): ...
    def test_mermaid_subprocess_logs_exc_info(self): ...

class TestInlineMedia:       # 2 tests: EH-D-05
    def test_inline_media_image_load_logs_error(self): ...
    def test_inline_media_video_load_logs_error(self): ...

class TestMedia:             # 2 tests: EH-D-06
    def test_media_widget_load_logs_error(self): ...
    def test_media_widget_update_logs_error(self): ...

class TestOverlaysWidget:    # 1 test:  EH-D-08
    def test_overlays_content_switcher_toggle_logs_error(self): ...

# Total: 8 tests (remaining 7 sites above require no tests — comment-only or LOG already present)
```

Note: EH-D-12 `status_bar.py` has 7 more violations not listed under a separate section — see EH-D-12 comment-only fixes above. All comment-only, no tests.
