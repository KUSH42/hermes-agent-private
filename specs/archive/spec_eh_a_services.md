# Exception Handling Compliance — EH-A: Services Subpackage

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** EH-A-01..EH-A-39 (exception handling compliance, services/)
**Test file:** `tests/tui/services/test_eh_a_services.py`
**Estimated tests:** 31

---

## Summary

Every `except` block in `hermes_cli/tui/services/` must honour one of three rules: re-raise, log with `exc_info=True`, or carry a business-reason comment explaining the swallow. This spec catalogues all violating `except` clauses across 11 service files, classifies each, and prescribes the minimal fix.

Classification key:
- **add-log-debug** — unexpected failure, caller has no other signal → `_log.debug(..., exc_info=True)`
- **add-log-warning** — failure affects user-visible state → `_log.warning(..., exc_info=True)`
- **add-comment** — best-effort / teardown / NoMatches guard where swallow is correct business logic

Modules that currently lack `_log` and need `import logging; _log = logging.getLogger(__name__)`:
- `commands.py`, `keys.py`, `browse.py`, `bash_service.py`, `context_menu.py`, `spinner.py`

---

## EH-A-01 — commands.py:229 `has_rollback_checkpoint` swallows silently

### Problem

`hermes_cli/tui/services/commands.py` line 229:
```python
except Exception:
    return False
```
`has_rollback_checkpoint()` probes `agent.has_checkpoint`. Any unexpected error is swallowed; caller sees `False` with no diagnostic.

### Fix
```python
except Exception:
    _log.debug("has_rollback_checkpoint: probe failed", exc_info=True)
    return False
```

### Tests (1)
- `test_has_rollback_checkpoint_logs_on_error` — patch `_log` on `hermes_cli.tui.services.commands`, make `app.cli.agent` raise `RuntimeError`, call `svc.has_rollback_checkpoint()`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-02 — commands.py:287 `handle_layout_command` save swallows silently

### Problem

`commands.py` line 287:
```python
except Exception:
    pass
```
Inside `/layout` — saving config to disk fails silently. The hint message is still flashed even though the config was not written.

### Fix
```python
except Exception:
    _log.warning("handle_layout_command: save_config failed", exc_info=True)
```

### Tests (1)
- `test_handle_layout_command_logs_save_failure` — patch `save_config` to raise, call `svc.handle_layout_command("v1")`, assert `_log.warning` called with `exc_info=True`.

---

## EH-A-03 — commands.py:299 `open_anim_config` swallows silently

### Problem

`commands.py` line 299:
```python
except Exception:
    pass
```
`open_anim_config()` queries `AnimConfigPanel`. Non-`NoMatches` errors are silently lost.

### Fix
```python
except NoMatches:
    # Panel not mounted yet; user can retry with /anim config
    pass
except Exception:
    _log.debug("open_anim_config: show() failed unexpectedly", exc_info=True)
```

### Tests (1)
- `test_open_anim_config_logs_unexpected_error` — patch `query_one` to raise a non-`NoMatches` error, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-04 — commands.py:315 `update_anim_hint` swallows silently

### Problem

`commands.py` line 315:
```python
except Exception:
    app._anim_hint = ""
```
Unexpected widget query errors are swallowed; the reactive is silently reset.

### Fix
```python
except NoMatches:
    # DrawbrailleOverlay not mounted; hint stays blank — correct behaviour
    app._anim_hint = ""
except Exception:
    _log.debug("update_anim_hint: query failed", exc_info=True)
    app._anim_hint = ""
```

### Tests (1)
- `test_update_anim_hint_logs_unexpected` — patch `query_one` to raise `ValueError`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-05 — commands.py:360,370 `/anim on/off` overlay calls

### Problem

Lines 360, 370 inside `handle_anim_command`:
```python
except Exception:
    pass
```
Each wraps `query_one(_DO) + show/hide`. Non-`NoMatches` failures should be logged.

### Fix (both lines):
```python
except NoMatches:
    # DrawbrailleOverlay not yet mounted; anim force flag already set — correct
    pass
except Exception:
    _log.debug("handle_anim_command (%s): overlay call failed", sub, exc_info=True)
```

### Tests (1)
- `test_handle_anim_on_logs_unexpected` — patch `query_one(_DO)` to raise `AttributeError`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-06 — commands.py:392 `/anim list` fallback swallows silently

### Problem

`commands.py` line 392:
```python
except Exception:
    app._flash_hint(", ".join(keys), 5.0)
```
Fallback is correct but exception is silently discarded.

### Fix
```python
except Exception:
    _log.debug("handle_anim_command list: OutputPanel write failed", exc_info=True)
    app._flash_hint(", ".join(keys), 5.0)
```

### Tests (1)
- `test_handle_anim_list_logs_panel_error` — patch `query_one(OutputPanel)` to raise, assert `_log.debug` called with `exc_info=True` and flash_hint called.

---

## EH-A-07 — commands.py:413,468,488,503,514 — anim sub-command overlay calls

### Problem

Lines 413, 468, 488, 503, 514 (`sdf`, `speed`, `ambient`, `color`, `gradient off`):
```python
except Exception:
    pass
```
Each wraps `query_one + overlay mutate`. Best-effort visual update; non-`NoMatches` failures should be logged.

### Fix (apply to all five):
```python
except NoMatches:
    # Overlay not mounted; config already persisted — silent skip is correct
    pass
except Exception:
    _log.debug("handle_anim_command (%s): overlay update failed", sub, exc_info=True)
```

### Tests (5)
- `test_handle_anim_sdf_logs_overlay_error`
- `test_handle_anim_speed_logs_overlay_error`
- `test_handle_anim_ambient_logs_overlay_error`
- `test_handle_anim_color_logs_overlay_error`
- `test_handle_anim_gradient_off_logs_overlay_error`

Each: patch `query_one(_DO)` to raise `AttributeError`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-08 — commands.py:565,581,615 — remaining anim sub-commands

### Problem

Lines 565 (`hue`), 581 (`size`), 615 (engine preview): `except Exception: pass`

### Fix (identical to EH-A-07 fix pattern):
```python
except NoMatches:
    # DrawbrailleOverlay not mounted; preview skipped — correct
    pass
except Exception:
    _log.debug("handle_anim_command (%s): overlay show failed", sub, exc_info=True)
```

### Tests (3)
- `test_handle_anim_hue_logs_overlay_error`
- `test_handle_anim_size_logs_overlay_error`
- `test_handle_anim_engine_preview_logs_error`

---

## EH-A-09 — commands.py:649,654 `try_auto_title` swallows

### Problem

Line 649 (inner `_save_title_fn` body) and line 654 (outer `run_worker` call): both `except Exception: pass`.

### Fix
Inner:
```python
except Exception:
    _log.debug("try_auto_title: db.set_title_if_unset failed", exc_info=True)
```
Outer:
```python
except Exception:
    _log.debug("try_auto_title: run_worker failed", exc_info=True)
```

### Tests (1)
- `test_try_auto_title_logs_worker_failure` — patch `app.run_worker` to raise, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-10 — commands.py:664 `toggle_drawbraille_overlay` swallows silently

### Problem

`commands.py` line 664:
```python
except Exception:
    return
```
Only `NoMatches` is expected; others should be logged.

### Fix
```python
except NoMatches:
    # Overlay not mounted; toggle has no effect — correct
    return
except Exception:
    _log.debug("toggle_drawbraille_overlay: query failed", exc_info=True)
    return
```

### Tests (1)
- `test_toggle_drawbraille_logs_unexpected` — patch `query_one` to raise `RuntimeError`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-11 — keys.py:32 `_get_interrupt_overlay` swallows silently

### Problem

`hermes_cli/tui/services/keys.py` line 32:
```python
except Exception:
    return None
```
Only `NoMatches` is expected.

### Fix
```python
except NoMatches:
    return None
except Exception:
    _log.debug("_get_interrupt_overlay: query failed", exc_info=True)
    return None
```

### Tests (1)
- `test_get_interrupt_overlay_logs_unexpected` — patch `query_one` to raise `AttributeError`, assert `_log.debug` called with `exc_info=True`.

---

## EH-A-12 — keys.py:309 interrupt feedback missing `exc_info`

### Problem

`keys.py` line 309:
```python
except Exception as exc:
    self.app.log.warning(f"interrupt feedback failed: {exc}")
```
`exc_info` not passed; traceback lost.

### Fix
```python
except Exception as exc:
    self.app.log.warning("interrupt feedback failed: %s", exc, exc_info=True)
```

### Tests
No new test — adding `exc_info=True` to existing call is mechanical.

---

## EH-A-13 — keys.py:271,372,402,447 navigation bare swallows

### Problem

Lines 271, 372, 402, 447 in browse/escape handlers: `except Exception: pass` wrapping UI navigation. Non-`NoMatches` errors should be logged.

### Fix (all four):
```python
except NoMatches:
    # Widget not found — skip navigation (expected mid-animation)
    pass
except Exception:
    _log.debug("dispatch_key (%s): navigation call failed", key, exc_info=True)
```

### Tests (1)
- `test_dispatch_key_browse_enter_logs_unexpected` — trigger browse-mode Enter path with non-`NoMatches` raise, assert `_log.debug` called.

---

## EH-A-14 — keys.py:569 postamble flush swallows silently

### Problem

`keys.py` line 569:
```python
except Exception:
    pass
```
Startup postamble flush failure: banner not shown.

### Fix
```python
except Exception:
    _log.debug("dispatch_input_submitted: postamble flush failed", exc_info=True)
```

### Tests (1)
- `test_dispatch_input_submitted_logs_postamble_failure`

---

## EH-A-15 — keys.py:637 `_reset_turn_state` swallows silently

### Problem

`keys.py` line 637: `except Exception: pass`. `_reset_turn_state()` failure means stale budget/plan state.

### Fix
```python
except Exception:
    _log.debug("dispatch_input_submitted: _reset_turn_state failed", exc_info=True)
```

### Tests (1)
- `test_dispatch_input_submitted_logs_reset_failure`

---

## EH-A-16 — browse.py:67 `mount_minimap_default` swallows silently

### Problem

`hermes_cli/tui/services/browse.py` line 67: `except Exception: pass`. User enabled minimap but gets none with no hint.

### Fix
```python
except Exception:
    _log.debug("mount_minimap_default: failed to mount BrowseMinimap", exc_info=True)
```

### Tests (1)
- `test_mount_minimap_default_logs_error`

---

## EH-A-17 — browse.py:86 `action_toggle_minimap` mount swallows silently

### Problem

`browse.py` line 86: `except Exception: pass` inside NoMatches branch (attempt to mount new minimap).

### Fix
```python
except Exception:
    _log.debug("action_toggle_minimap: mount failed", exc_info=True)
```

### Tests (1)
- `test_toggle_minimap_mount_logs_error`

---

## EH-A-18 — browse.py:130 import guard swallows silently

### Problem

`browse.py` line 130:
```python
except Exception:
    _group_body_cls = None
```
ToolGroup import failure silently omits groups from anchors.

### Fix
```python
except Exception:
    _log.debug("rebuild_browse_anchors: ToolGroup import failed", exc_info=True)
    _group_body_cls = None
```

### Tests (1)
- `test_rebuild_browse_anchors_logs_import_error`

---

## EH-A-19 — browse.py:149,190 — child_count and hdr_text fallbacks

### Problem

Line 149: `except Exception: pass` (child count, best-effort display).
Line 190: `except Exception: pass` (hdr_text string conversion).

### Fix

Both are **comment-only**:
```python
# line 149
except Exception:
    # child_count is best-effort; zero is a safe fallback for display
    pass

# line 190
except Exception:
    # hdr_text string conversion failed; empty label is a safe display fallback
    pass
```

### Tests
None — comment-only.

---

## EH-A-20 — browse.py:200 InlineMediaWidget import guard

### Problem

`browse.py` line 200: second import guard, `except Exception: pass`.

### Fix
```python
except Exception:
    _log.debug("rebuild_browse_anchors: InlineMediaWidget import failed", exc_info=True)
```

### Tests (1)
- `test_rebuild_browse_anchors_logs_media_import_error`

---

## EH-A-21 — browse.py:299,304,323,335,343,352,359 — pip mutation teardown

### Problem

All seven are inside `clear_browse_pips` / `apply_browse_pips` widget mutation loops. Failures expected when widget unmounts mid-iteration.

### Fix

All **comment-only**:
```python
except Exception:
    # Widget unmounted between is_mounted check and mutation; skip safely
    pass  # (or continue)
```

### Tests
None — comment-only.

---

## EH-A-22 — browse.py:413 `scroll_to_tool` swallows silently

### Problem

`browse.py` line 413: `except Exception: pass`. Caller gets no feedback on failure.

### Fix
```python
except NoMatches:
    # OutputPanel not mounted; scroll unavailable — correct to skip
    pass
except Exception:
    _log.debug("scroll_to_tool: scroll failed for tool_call_id=%r", tool_call_id, exc_info=True)
```

### Tests (1)
- `test_scroll_to_tool_logs_unexpected`

---

## EH-A-23 — io.py:222 `play_effects_async` swallows silently

### Problem

`hermes_cli/tui/services/io.py` line 222: `except Exception: return False`. Caller has no diagnostic.

### Fix
```python
except Exception:
    logger.debug("play_effects_async: effect %r failed", effect_name, exc_info=True)
    return False
```

### Tests (1)
- `test_play_effects_async_logs_on_failure`

---

## EH-A-24 — io.py:319 `get_working_directory` swallows silently

### Problem

`io.py` line 319: `except Exception: return Path(getcwd()).resolve()`. Unexpected path errors lost.

### Fix
```python
except Exception:
    logger.debug("get_working_directory: path resolve failed for candidate=%r", candidate, exc_info=True)
    return Path(_os_mod.getcwd()).resolve()
```

### Tests (1)
- `test_get_working_directory_logs_on_bad_path`

---

## EH-A-25 — lifecycle_hooks.py:141 `fire()` missing `exc_info`

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py` line 141: all `.error()` calls missing `exc_info=True`.

### Fix
```python
except Exception as exc:
    msg = "AgentLifecycleHooks: %s/%s raised %r"
    args = (transition, reg.name, exc)
    if app is not None:
        try:
            app.log.error(msg, *args, exc_info=True)
        except Exception:
            _log.error(msg, *args, exc_info=True)
    else:
        _log.error(msg, *args, exc_info=True)
```

### Tests (1)
- `test_fire_logs_callback_exception_with_exc_info`

---

## EH-A-26 — session_state.py:44 corrupt state file

### Problem

`hermes_cli/tui/services/session_state.py` line 44: `except Exception: pass` reading existing state before merge. No comment explains why starting with empty dict is safe.

### Fix

**comment-only**:
```python
except Exception:
    # State file is corrupt or unreadable; start with empty dict to avoid
    # propagating the corruption. The write below will overwrite it.
    pass
```

### Tests
None — comment-only.

---

## EH-A-27 — sessions.py:37 `_sessions_enabled` config read

### Problem

`sessions.py` line 37: `except Exception: return False`. Silent failure disables sessions.

### Fix
```python
except Exception:
    _log.debug("_sessions_enabled: config read failed", exc_info=True)
    return False
```

### Tests (1)
- `test_sessions_enabled_logs_on_config_error`

---

## EH-A-28 — sessions.py:203,354,402 — missing `exc_info` or missing log

### Problem

- Line 203: `_log.debug(...)` present but no `exc_info=True`.
- Line 354: `except Exception: diff_stat = "(error fetching diff)"` — no log.
- Line 402: `except Exception as exc: call_from_thread(...)` — user informed but no log.

### Fix

Line 203: add `exc_info=True`.

Line 354:
```python
except Exception:
    _log.debug("open_merge_overlay: git diff failed", exc_info=True)
    diff_stat = "(error fetching diff)"
```

Line 402:
```python
except Exception as exc:
    _log.warning("run_merge: subprocess failed: %s", exc, exc_info=True)
    self.app.call_from_thread(getattr(overlay, "_set_error", lambda m: None), str(exc))
    return
```

### Tests (2)
- `test_open_merge_overlay_logs_diff_error`
- `test_run_merge_logs_subprocess_error`

---

## EH-A-29 — sessions.py:482 `resume_session` DB read

### Problem

`sessions.py` line 482: `except Exception: pass` in worker. Outer try handles fatal failures; this is best-effort metadata read.

### Fix

**comment-only**:
```python
except Exception:
    # DB read for session metadata is best-effort; empty dict means no title shown
    pass
```

### Tests
None — comment-only.

---

## EH-A-30 — spinner.py:87 shimmer fallback

### Problem

`hermes_cli/tui/services/spinner.py` line 87: `except Exception: inp.placeholder = padded`. Silent.

### Fix
```python
except Exception:
    _log.debug("tick_spinner: shimmer_text failed", exc_info=True)
    inp.placeholder = padded
```

### Tests (1)
- `test_tick_spinner_logs_shimmer_failure`

---

## EH-A-31 — spinner.py:329 `drawbraille_show_hide` bare swallow

### Problem

`spinner.py` line 329: `except Exception: pass` after `NoMatches` block.

### Fix
```python
except Exception:
    _log.debug("drawbraille_show_hide: overlay update failed", exc_info=True)
```

### Tests (1)
- `test_drawbraille_show_hide_logs_unexpected`

---

## EH-A-32 — bash_service.py:92 generic exception swallows silently

### Problem

`hermes_cli/tui/services/bash_service.py` line 92: `except Exception as exc: push_line(f"[error] {exc}")`. User sees the message but no traceback in logs. Module has no `_log`.

### Fix

Add `_log` to module top. Then:
```python
except Exception as exc:
    _log.debug("BashService._exec_sync: unexpected error: %s", exc, exc_info=True)
    self.app.call_from_thread(block.push_line, f"[error] {exc}")
```

### Tests (1)
- `test_exec_sync_logs_unexpected_error`

---

## EH-A-33 — context_menu.py:92,190 — best-effort display swallows

### Problem

Line 92: widget region query for menu positioning.
Line 190: `node.get_text_range` fallback.

### Fix

Both **comment-only**:
```python
# line 92
except Exception:
    # Region unavailable; use (0, 0) as fallback position — correct for menu placement
    pass

# line 190
except Exception:
    # get_text_range not available in this widget version; fall back to selected_text
    sel_text = getattr(node, "selected_text", "")
```

### Tests
None — comment-only.

---

## EH-A-34 — context_menu.py:228,236,318,332 — copy helpers flash without log

### Problem

Lines 228, 236, 318, 332: all call `_flash_hint("⚠ copy failed")` on exception but don't log.

### Fix (all four):
```python
except Exception:
    _log.debug("copy action failed", exc_info=True)
    self.app._flash_hint("⚠ copy failed", 1.5)
```

### Tests (2)
- `test_copy_code_block_logs_on_error`
- `test_copy_all_output_logs_on_error`

---

## EH-A-35 — context_menu.py:380 OSC8 check

### Problem

`context_menu.py` line 380: `except Exception: pass` for `_osc8_supported()` check.

### Fix

**comment-only**:
```python
except Exception:
    # osc8 support check failed; assume unsupported and show plain hint
    pass
```

### Tests
None — comment-only.

---

## EH-A-36 — watchers.py:132,373,550,556 — missing `exc_info=True`

### Problem

All four already call `_log.debug(...)` but without `exc_info=True`.

### Fix

Add `exc_info=True` to all four existing log calls.

### Tests (1)
- `test_post_interrupt_focus_logs_with_exc_info`

---

## Implementation order

1. Add `_log` to modules lacking it: `commands.py`, `keys.py`, `browse.py`, `bash_service.py`, `context_menu.py`, `spinner.py`
2. Mechanical `exc_info=True` additions (EH-A-12, EH-A-25, EH-A-28 line 203, EH-A-36)
3. Comment-only fixes (EH-A-19, EH-A-21, EH-A-26, EH-A-29, EH-A-33, EH-A-35)
4. New `_log.debug` additions with tests (EH-A-01 through EH-A-11, EH-A-13 through EH-A-20, EH-A-22 through EH-A-24, EH-A-27 through EH-A-32, EH-A-34)
5. Write and run `tests/tui/services/test_eh_a_services.py`

---

## Test file layout

```python
# tests/tui/services/test_eh_a_services.py
"""EH-A compliance tests for hermes_cli/tui/services/ exception handling."""
from __future__ import annotations
from unittest.mock import MagicMock, patch
import pytest

class TestCommandsService: ...   # 14 tests: EH-A-01..10
class TestKeysService: ...       # 4 tests: EH-A-11..15
class TestBrowseService: ...     # 6 tests: EH-A-16..22
class TestIOService: ...         # 2 tests: EH-A-23..24
class TestLifecycleHooks: ...    # 1 test:  EH-A-25
class TestSessionsService: ...   # 3 tests: EH-A-27..28
class TestSpinnerService: ...    # 2 tests: EH-A-30..31
class TestBashService: ...       # 1 test:  EH-A-32
class TestContextMenuService: ...# 2 tests: EH-A-34
class TestWatchersService: ...   # 1 test:  EH-A-36
# Total: 36 tests
```
