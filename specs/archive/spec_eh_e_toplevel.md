# Exception Handling Compliance — EH-E: Top-Level TUI Files

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** EH-E-01..EH-E-32
**Test file:** `tests/tui/test_eh_e_toplevel.py`
**Estimated tests:** 10

---

## Summary

~107 bare `except` blocks across 20 top-level TUI files (including `body_renderers/`, `input/`, `types/`). Most are render fallbacks or teardown paths that need a business-reason comment. A minority are in action/IO paths that need `_log.debug(..., exc_info=True)`.

Classification:
- **LOG** — add `_log.debug/warning(..., exc_info=True)`, one test each.
- **COMMENT** — add one-line business-reason comment. No test needed.
- **ALREADY-LOGGED** — add `exc_info=True` to existing log call.

---

## EH-E-01 — `_color_utils.py` lines 24, 45, 68 (comment-only)

All three are CSS/colour lookup helpers that always return a string. Failure returns a hardcoded fallback.

```python
# line 24
except Exception:  # invalid hex input — return original string as-is
# line 45
except Exception:  # rich colour parse failed — fall back to default cyan
# line 68
except Exception:  # app.get_css_variables() unavailable (e.g. test env) — use default
    resolved_hex = "#00d7ff"
```

### Tests
None — comment-only.

---

## EH-E-02 — `app.py` line 193: right-click widget lookup (comment-only)

```python
except Exception:  # widget lookup failed (e.g. during rapid resize) — skip forward
    return
```

---

## EH-E-03 — `app.py` line 440: test-isolation teardown (comment-only)

```python
except Exception:  # attribute absent or already removed — safe to ignore
    pass
```

---

## EH-E-04 — `app.py` line 890: clipboard cache prune on mount

### Problem
`_prune_clipboard()` failure is silently swallowed on app mount.

### Fix (LOG)
```python
except Exception:
    logger.debug("clipboard cache prune failed on mount", exc_info=True)
```

### Tests (1)
- `test_clipboard_prune_error_logged` — patch `prune_expired` to raise, trigger `on_mount`, assert `logger.debug` called with `exc_info=True`.

---

## EH-E-05 — `app.py` line 912: emoji cell-px lookup (comment-only)

```python
except Exception:  # _cell_px() unavailable (non-graphical terminal) — skip reload
    return
```

---

## EH-E-06 — `app.py` line 1206: MCP tool registration missing `exc_info`

### Problem
`logger.debug(...)` present but no `exc_info=True`.

### Fix (ALREADY-LOGGED)
```python
except Exception:
    logger.debug("Failed to register MCP tool %r from %r",
                 tool_meta.get("name"), msg.server, exc_info=True)
```

### Tests (1)
- `test_mcp_tool_register_error_logged` — patch `register_tool` to raise, call `on_mcp_tools_registered`, assert `logger.debug` called with `exc_info=True`.

---

## EH-E-07 — `app.py` lines 1241,1244: error-banner removal (comment-only)

```python
# line 1241
except Exception:  # widget already removed or detached — safe to ignore
# line 1244
except Exception:  # screen query failed (app shutting down) — safe to ignore
```

---

## EH-E-08..17 — `app.py` bulk comment-only fixes

Lines 1303, 1385, 1408, 1525, 1533, 1649, 1658, 1674, 1684, 1701, 1714, 1736, 1742, 1751, 1756, 1808, 1870, 2024, 2032, 2053, 2067, 2474, 2479, 2555, 2637 — all are lifecycle helpers, teardown timers, decorative animations, or DOM-query guards. All **COMMENT-only**.

Representative comments:

```python
# line 1303
except Exception:  # hint already removed — safe to ignore
# lines 1385, 1408
except Exception:  # overlay absent or not yet mounted — animation skipped
# lines 1525, 1533
except Exception:  # old engine cleaned up; steal is best-effort
# lines 1649, 1658, 1674, 1684
except Exception:  # lifecycle hook helper; failure must not break turn boundary
# lines 1701, 1714, 1751
except Exception:  # timer already stopped or expired — safe to ignore
# line 1736
except Exception:  # queue full or already closed during session switch — safe to ignore
# line 1742
except Exception:  # agent already stopped or interrupt not supported — safe to ignore
# line 1756
except Exception:  # reactive not yet initialised during early teardown — safe to ignore
# line 1808
except Exception:  # desktop notify unavailable — non-critical, skip silently
# line 1870
except Exception:  # overlay absent or not yet mounted — heat signal skipped
# lines 2024, 2032
except Exception:  # widget absent or not yet mounted — focus skipped
# lines 2053, 2067
except Exception:  # config dict absent or panel query failed — auto-mini cleanup skipped
# lines 2474, 2479
except Exception:  # optional dep or widget not mounted — treat as not visible
# line 2637
except Exception:  # InterruptOverlay not mounted — treat as not visible
```

### Tests
None — comment-only.

---

## EH-E-18 — `body_renderers/` — all comment-only

**diff.py line 361** (`read_raw_config` failure):
```python
except Exception:  # config file absent or malformed — use default auto-collapse=True
    cfg = {}
```

**json.py line 23** (`_get_collapse_threshold` config read):
```python
except Exception:  # config key absent or non-integer — use default threshold
    return _DEFAULT_COLLAPSE_THRESHOLD
```

**log.py line 95** (timestamp parse):
```python
except Exception:  # timestamp line malformed — skip relative-time annotation
    pass
```

**streaming.py lines 117, 128, 142, 235, 345, 359, 545, 567**:
```python
# line 117 / 345
except Exception:  # config unavailable — proceed with swap (default=True behaviour)
# line 128
except Exception:  # not valid JSON — lang stays None, no swap
# lines 142, 359
except Exception:  # rich.Syntax init failed — fall back to plain text
# line 235
except Exception:  # rich.Syntax init failed — return plain text fallback
    return Text(body_code)
# line 545
except Exception:  # JSON parse failed — fall back to plain-text listing
# line 567
except Exception:  # path extraction failed — sidecar data unavailable, non-critical
```

### Tests
None — comment-only.

---

## EH-E-19 — `build_skin_vars.py` lines 112, 200 (comment-only)

```python
# line 112
except Exception:  # Textual unavailable or introspection failed — use static fallback list
    return TEXTUAL_BUILTIN_VARS_FALLBACK
# line 200
except Exception:  # YAML parse error in skin file — treat as having no component_vars keys
    return set()
```

---

## EH-E-20 — `character_pacer.py` line 75 (comment-only)

```python
except Exception:  # timer already stopped or collected — safe to ignore
    pass
```

---

## EH-E-21 — `drawbraille_overlay.py` 13 violations (all comment-only)

No `_log` needed — all are animation overlay decorative operations.

| Line | Comment |
|------|---------|
| 226 | `# config unavailable — use empty dict defaults` |
| 571 | `# colour resolution failed before first paint — will retry on watch_color` |
| 613 | `# renderer not ready or colour invalid — skip reactive colour update` |
| 620 | `# renderer not ready or colour_b invalid — skip update` |
| 627 | `# renderer not ready or colour list invalid — skip multi-colour update` |
| 904 | `# app not yet attached — clock lookup skipped, fallback to set_interval` |
| 913 | `# widget not yet mounted — interval start deferred` |
| 931 | `# reactive not yet initialised — fall back to __dict__ default` |
| 954 | `# reactive not yet initialised — fall back to __dict__ default` |
| 1096 | `# app size not yet available — use 80×24 fallback` |
| 1144 | `# OutputPanel absent — rail padding not applied` |
| 1215 | `# size/app not available during drag — skip offset update` |
| 1245 | `# app service not ready — drag position not persisted, non-critical` |

---

## EH-E-22 — `execute_code_block.py` line 364 (comment-only)

```python
except Exception:  # CSS variables unavailable — use monokai fallback for syntax highlight
    theme = "monokai"
```

---

## EH-E-23 — `input/_autocomplete.py` line 189 (comment-only)

```python
except Exception:  # app._flash_hint unavailable — hint not shown, completion continues
    pass
```

---

## EH-E-24 — `input/_history.py` lines 16,25,102,162,228,249,260 (all comment-only)

| Line | Comment |
|------|---------|
| 16 | `# InputLegendBar absent — ghost legend not shown` |
| 25 | `# InputLegendBar absent — ghost legend not hidden` |
| 102 | `# feedback service absent — warning shown only in log` |
| 162 | `# TextArea API unavailable — rev-search match not displayed` |
| 228 | `# _compute_mode unavailable — mode badge not updated` |
| 249 | `# TextArea API unavailable — rev-search match not displayed` |
| 260 | `# TextArea API unavailable — rev-search match not displayed` |

---

## EH-E-25 — `input/_path_completion.py` lines 39,63,83 (all comment-only)

```python
# line 39
except Exception:  # VirtualCompletionList absent — searching indicator not shown
# line 63
except Exception:  # app._completion_hint absent — hint not shown
# line 83
except Exception:  # app._completion_hint absent — hint clear skipped
```

---

## EH-E-26 — `input/widget.py` lines 238,362,392,399,442,453,492,501,676 (all comment-only)

| Line | Comment |
|------|---------|
| 238 | `# content_size.width not a valid int — use 0 fallback` |
| 362 | `# VirtualCompletionList absent — fallback to submit` |
| 392 | `# HistorySearchOverlay absent — proceed to next escape handler` |
| 399 | `# app.on_key unavailable — escape not forwarded to app` |
| 442 | `# app._flash_hint unavailable — height hint not shown` |
| 453 | `# app._flash_hint unavailable — height hint not shown` |
| 492 | `# UsageOverlay absent — "c" processed normally by TextArea` |
| 501 | `# drag parse failed — treat paste as plain text` |
| 676 | `# CSS variables unavailable — chevron rendered without custom colour` |

---

## EH-E-27 — `io_boundary.py` lines 467,515

### Problem

Worker thread bodies catch `Exception` and route to `on_error` callback but don't log.

### Fix (LOG — both lines)
```python
# line 467
except Exception as exc:
    _log.debug("safe_read_file worker error: %s", exc, exc_info=True)
    _safe_callback(app, on_error, exc)
# line 515
except Exception as exc:
    _log.debug("safe_write_file worker error: %s", exc, exc_info=True)
    _safe_callback(app, on_error, exc)
```

### Tests (2)
- `test_safe_read_file_error_logged` — patch `Path.read_text` to raise, assert `_log.debug` called with `exc_info=True`.
- `test_safe_write_file_error_logged` — patch `open` to raise, assert `_log.debug` called with `exc_info=True`.

---

## EH-E-28 — `media_player.py` lines 136,144,278,301

### Problem

Lines 136, 144 (`_launch_mpv`, `stop`), 278 (`_fetch_youtube_thumbnail`), 301 (`_extract_video_thumbnail`).

### Fix

Line 136 — **LOG**:
```python
except Exception:
    logger.debug("mpv launch failed", exc_info=True)
    self._proc = None
```

Lines 144, 278, 301 — **COMMENT-only**:
```python
# line 144
except Exception:  # process already exited — kill is a no-op
# line 278
except Exception:  # network or filesystem failure fetching thumbnail — return None
    return None
# line 301
except Exception:  # ffmpeg timed out or was killed — no thumbnail
    pass
```

### Tests (1)
- `test_mpv_launch_error_logged` — patch `subprocess.Popen` to raise, assert `logger.debug` called with `exc_info=True`.

---

## EH-E-29 — `osc_progress.py` lines 47,57 (comment-only)

```python
# line 47
except Exception:  # stdout write failed (closed fd or unsupported) — OSC progress skipped
# line 57
except Exception:  # stdout write failed (closed fd or unsupported) — OSC clear skipped
```

---

## EH-E-30 — `theme_manager.py` lines 426,432,468,478,506,562,586

### Problem

All use `log.warning(f"...")` (Textual dev-console log) without `exc_info`. Two are bare `pass`. Add module-level `_log = logging.getLogger(__name__)`.

### Fix

Lines 426, 478 — **COMMENT-only** (inner fallback swallows):
```python
# line 426
except Exception:  # skin_overrides apply failed — partial overrides discarded
# line 478
except Exception:  # skin_overrides unavailable during emergency fallback — use bare defaults
```

Lines 432, 468, 506, 562, 586 — **ALREADY-LOGGED**: route through `_log` with `exc_info=True` to capture traceback:
```python
# line 432
except Exception as exc:
    _log.warning("[THEME] unexpected error loading %s", p, exc_info=True)
# line 468
except Exception as exc:
    _log.warning("[THEME] SKIN_DEFAULT_FAILED", exc_info=True)
# line 506
except Exception as exc:
    _log.warning("[THEME] refresh_css failed", exc_info=True)
# line 562
except Exception as exc:
    _log.warning("[THEME] hot-reload failed", exc_info=True)
# line 586
except Exception as exc:
    _log.warning("[THEME] hot-reload failed in watcher", exc_info=True)
```

### Tests (5)
- `test_theme_load_unexpected_error_logged`
- `test_theme_bundled_default_fail_logged`
- `test_theme_apply_refresh_fail_logged`
- `test_theme_check_reload_fail_logged`
- `test_theme_watch_loop_fail_logged`

---

## EH-E-31 — `tools_overlay.py` lines 508,661,679,724,735,737,802,810,817 (all comment-only)

| Line | Comment |
|------|---------|
| 508 | `# gantt scale widget absent — header not updated` |
| 661 | `# filter-input widget absent — display state not changed` |
| 679 | `# filter-input widget absent — filter input clear skipped` |
| 724 | `# ancestor query failed — tool group stays collapsed` |
| 735 | `# panel toggle failed — body expansion skipped` |
| 737 | `# scroll or browse_mode unavailable — panel jump without scroll` |
| 802 | `# app._flash_hint unavailable — sort hint not shown` |
| 810 | `# app attribute absent — rebind hint flag not set` |
| 817 | `# app._flash_hint unavailable — view-toggle hint not shown` |

---

## EH-E-32 — `types/skill_candidate.py` lines 39,49,80,83,128,132 (all comment-only)

| Line | Comment |
|------|---------|
| 39 | `# prose parse failed — return empty trigger list` |
| 49 | `# prose parse failed — return empty negative list` |
| 80 | `# external skills dir resolution failed — treat as non-plugin` |
| 83 | `# path resolution failed entirely — default to "user"` |
| 128 | `# frontmatter parse failed — use full content as body` |
| 132 | `# skill_md_path unreadable or parse failed — use empty trigger/negative` |

---

## Implementation order

1. Add `_log` where missing: `io_boundary.py`, `theme_manager.py` (module-level `_log`)
2. Comment-only batch (no tests): EH-E-01..03, 05, 07..23, 24..26, 28 (lines 144,278,301), 29, 30 (lines 426,478), 31, 32
3. LOG/exc_info fixes with tests: EH-E-04, 06, 27, 28 (line 136), 30 (lines 432,468,506,562,586)

---

## Test file layout

```python
# tests/tui/test_eh_e_toplevel.py
"""EH-E compliance tests for top-level TUI files.

Each test patches the relevant module-level logger, triggers the exception path,
and asserts logger.debug/warning called with exc_info=True.
"""
import logging
from unittest.mock import patch, MagicMock
import pytest

# EH-E-04: app.py clipboard prune
def test_clipboard_prune_error_logged(monkeypatch): ...

# EH-E-06: app.py MCP tool register exc_info
def test_mcp_tool_register_error_logged(monkeypatch): ...

# EH-E-27: io_boundary safe_read_file / safe_write_file
def test_safe_read_file_error_logged(monkeypatch): ...
def test_safe_write_file_error_logged(monkeypatch): ...

# EH-E-28: media_player mpv launch
def test_mpv_launch_error_logged(monkeypatch): ...

# EH-E-30: theme_manager exc_info upgrades (5 tests)
def test_theme_load_unexpected_error_logged(monkeypatch): ...
def test_theme_bundled_default_fail_logged(monkeypatch): ...
def test_theme_apply_refresh_fail_logged(monkeypatch): ...
def test_theme_check_reload_fail_logged(monkeypatch): ...
def test_theme_watch_loop_fail_logged(monkeypatch): ...

# Total: 10 tests
```
