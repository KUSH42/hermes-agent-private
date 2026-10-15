# Exception Handling Compliance — EH-C: Overlays

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** EH-C-01..EH-C-44
**Test file:** `tests/tui/test_eh_c_overlays.py`
**Estimated tests:** 18

---

## Summary

Five overlay modules contain bare `except: pass` blocks that silently swallow exceptions without logging or justification. Violations fall into:

1. **Action/callback paths** — log at `debug` or `warning` level with `exc_info=True`.
2. **DOM-query teardown/startup paths** — add business-reason comment.
3. **Best-effort UI helpers** (flash, focus, border title) — add comment.

Modules requiring `import logging; _log = logging.getLogger(__name__)`:
- `_adapters.py`, `config.py`, `reference.py`

`interrupt.py` needs a module-level `_log` to replace the inline `import logging` anti-pattern at line 282.

`skill_picker.py` already has `_log`.

---

## EH-C-01 — `_adapters.py:53` `_on_resolve` queue.put failure

### Problem
```python
except Exception:
    pass
```
`queue.Queue.put` failure drops agent response data.

### Fix
```python
except Exception:
    _log.debug("response_queue.put failed; value lost", exc_info=True)
```

### Tests (1)
- `test_adapters_on_resolve_queue_put_error` — make queue.put raise, assert `_log.debug` called with `exc_info=True`.

---

## EH-C-02 — `_adapters.py:57` setattr app reactive failure

### Problem
```python
except Exception:
    pass
```
`setattr(app, state_attr, None)` failure means app retains stale reactive.

### Fix
```python
except Exception:
    _log.debug("Failed to clear app reactive %r", state_attr, exc_info=True)
```

### Tests (1)
- `test_adapters_on_resolve_setattr_error`

---

## EH-C-03 — `_adapters.py:75` deadline adoption failure

### Problem
```python
except Exception:
    pass
```
Malformed `state.deadline` causes countdown bar to misbehave.

### Fix
```python
except Exception:
    _log.debug("Could not adopt state deadline; countdown may be wrong", exc_info=True)
```

### Tests (1)
- `test_adapters_adopt_deadline_error`

---

## EH-C-04,05,06 — `_adapters.py:153,161,171` undo resolver swallows

### Problem

Lines 153 (queue.put), 161 (clear accepted path), 171 (clear cancel path) — all `except Exception: pass`.

### Fix
```python
# line 153
except Exception:
    _log.debug("undo response_queue.put failed", exc_info=True)
# line 161
except Exception:
    _log.debug("Failed to clear undo app state (accepted path)", exc_info=True)
# line 171
except Exception:
    _log.debug("Failed to clear undo app state (cancel path)", exc_info=True)
```

### Tests (3)
- `test_adapters_resolve_undo_queue_error`
- `test_adapters_resolve_undo_clear_accepted_error`
- `test_adapters_resolve_undo_clear_cancel_error`

---

## EH-C-07 — `_adapters.py`: add `_log`

### Fix
Add after `from __future__ import annotations`:
```python
import logging
_log = logging.getLogger(__name__)
```

### Tests
None (infrastructure).

---

## EH-C-08..10 — `config.py` NoMatches guards (comment-only)

Lines 182 (`on_mount` verbose list), 224 (`_update_tab_bar`), 413 (`_refresh_skin_tab`).

### Fix (all comment-only)
```python
# line 182
except NoMatches:
    pass  # widget not yet in DOM during deferred mount; options absent but non-fatal
# line 224
except NoMatches:
    return  # not yet mounted; called speculatively before compose completes
# line 413
except NoMatches:
    pass  # skin tab widgets not yet in DOM; refresh will retry on next show_overlay
```

### Tests
None — comment-only.

---

## EH-C-11 — `config.py:504` skin preview load failure

### Problem
```python
except Exception:
    pass
```
`load_skin(name)` failure during live preview is user-visible.

### Fix
```python
except Exception:
    _log.debug("skin preview load_skin(%r) failed", name, exc_info=True)
```

### Tests (1)
- `test_config_skin_preview_load_error`

---

## EH-C-12 — `config.py:558` model apply failure

### Problem
Outer `except Exception: pass` swallows model application failure.

### Fix
Inner (save draft stash) — comment-only:
```python
except Exception:
    pass  # draft stash is best-effort; model switch proceeds regardless
```
Outer:
```python
except Exception:
    _log.warning("Failed to apply model selection %r", value, exc_info=True)
```

### Tests (1)
- `test_config_confirm_model_apply_error`

---

## EH-C-13,15,17,20 — `config.py` flash hint swallows (comment-only)

Lines 566, 579-ish (verbose flash), 605 (skin flash), 622 (syntax flash) — all `except Exception: pass` after `_flash_hint` calls.

### Fix (all comment-only)
```python
except Exception:
    pass  # flash hint is best-effort UI decoration; action already applied
```

### Tests
None — comment-only.

---

## EH-C-14 — `config.py:579` verbose config save failure

### Problem
Config write failure means verbose setting won't persist.

### Fix
```python
except Exception:
    _log.warning("Failed to persist verbose setting %r", value, exc_info=True)
```

### Tests (1)
- `test_config_confirm_verbose_save_error`

---

## EH-C-16 — `config.py:605` skin config save failure

### Fix
```python
except Exception:
    _log.warning("Failed to persist skin selection %r", name, exc_info=True)
```

### Tests (1)
- `test_config_confirm_skin_save_error`

---

## EH-C-18 — `config.py:622` syntax theme config save failure

### Fix
```python
except Exception:
    _log.warning("Failed to persist syntax theme %r", value, exc_info=True)
```

### Tests (1)
- `test_config_confirm_syntax_save_error`

---

## EH-C-19 — `config.py:636` syntax DOM update (comment-only)

```python
except NoMatches:
    pass  # syntax tab may not be visible; label update is best-effort display
```

---

## EH-C-21 — `config.py` YOLO config write failures

### Problem
Lines ~374, ~379: YOLO config save and reactive set.

### Fix
```python
# config save
except Exception:
    _log.warning("Failed to persist YOLO mode change", exc_info=True)
# reactive set
except Exception:
    _log.debug("Failed to set app.yolo_mode reactive", exc_info=True)
```

### Tests (1)
- `test_config_set_yolo_save_error`

---

## EH-C-22 — `config.py`: add `_log`

### Fix
```python
import logging
_log = logging.getLogger(__name__)
```

### Tests
None (infrastructure).

---

## EH-C-23,25 — `interrupt.py:263,299` `call_after_refresh` fallback (comment-only)

```python
except Exception:
    self._activate(payload)  # call_after_refresh unavailable pre-mount; activate immediately
```

---

## EH-C-24 — `interrupt.py:286` inline import anti-pattern

Replace the `try: import logging; logging.getLogger(__name__).warning(...)` block with a bare `_log.warning(...)` after adding the module-level `_log` (EH-C-35b).

---

## EH-C-26 — `interrupt.py:360` border title update (comment-only)

```python
except Exception:
    pass  # border_title/subtitle assignment unavailable before full mount; cosmetic only
```

---

## EH-C-27 — `interrupt.py:372` focus scheduling (comment-only)

Inner `except Exception`:
```python
except Exception:
    pass  # focus() unavailable before widget is fully attached; not fatal
```

---

## EH-C-28 — `interrupt.py:389` countdown timer setup

### Problem
`set_interval` failure means countdown bar freezes.

### Fix
```python
except Exception:
    self._countdown_timer = None
    _log.debug("Failed to start countdown timer; bar will be static", exc_info=True)
```

### Tests (1)
- `test_interrupt_activate_countdown_timer_error`

---

## EH-C-29,31,32,33 — `interrupt.py` teardown/DOM guards (comment-only)

- Line 395 (`NoMatches` countdown Static): `pass  # countdown Static not yet in DOM; no-op is correct`
- Line 440 (`child.remove()` loop): `pass  # child may already be removed; safe to skip`
- Line 449 (`NoMatches` countdown clear): `pass  # countdown widget may not exist during teardown`
- Line 536 (`child.remove()` loop): `pass  # child already removed (async race); skip safely`

---

## EH-C-30 — `interrupt.py:416` `_teardown_current()` `on_resolve` call

### Problem
`on_resolve` callback failure drops user's decision.

### Fix
```python
except Exception:
    _log.warning("on_resolve callback raised during teardown", exc_info=True)
```

### Tests (1)
- `test_interrupt_teardown_on_resolve_error`

---

## EH-C-34 — `interrupt.py:855` `_flash_replace_border` timer (comment-only)

```python
except Exception:
    self.remove_class("--flash-replace")  # set_timer unavailable pre-mount; remove class immediately
```

---

## EH-C-35 — `interrupt.py:870,890` button label updates (comment-only)

```python
except Exception:
    pass  # button widget may be absent if pane not currently rendered
```

---

## EH-C-35b — `interrupt.py`: add module-level `_log`

Add after stdlib imports:
```python
import logging
_log = logging.getLogger(__name__)
```
Remove inline `try: import logging; logging.getLogger(...)` block at line 282.

---

## EH-C-36 — `interrupt.py:926` `action_drain_queue` `on_resolve`

### Problem
Draining queue fires `on_resolve` — failure drops responses.

### Fix
```python
except Exception:
    _log.warning("on_resolve raised during drain_queue for %s", queued.kind, exc_info=True)
```

### Tests (1)
- `test_interrupt_drain_queue_on_resolve_error`

---

## EH-C-37 — `interrupt.py:959,986,996` select/confirm guards (comment-only)

```python
# line 959
except Exception:
    pass  # linked legacy state may not accept attribute; backward-compat best-effort
# line 986
except Exception:
    pass  # timer.stop() may raise if already fired; safe to ignore
# line 996
except Exception:
    pass  # countdown Static query; not yet mounted or already torn down
```

---

## EH-C-38 — `interrupt.py:939` `_run_merge` service call

### Problem
`run_merge` failure drops merge silently.

### Fix
```python
except Exception:
    _log.warning("run_merge raised unexpectedly", exc_info=True)
```

### Tests (1)
- `test_interrupt_run_merge_error`

---

## EH-C-39 — `reference.py:343` `_build_stats` rate-limit fetch

### Problem
`get_rate_limit_state()` failure should be traceable.

### Fix
```python
except Exception:
    _log.debug("get_rate_limit_state failed; omitting rate-limit row", exc_info=True)
```

### Tests (1)
- `test_reference_build_stats_rate_limit_error`

---

## EH-C-40 — `reference.py:664` `_switch_tab` ContentSwitcher

### Problem
Tab switch failure means pane doesn't change.

### Fix
```python
except Exception:
    _log.debug("workspace tab switch to %r failed", pane_id, exc_info=True)
```

### Tests (1)
- `test_reference_switch_tab_error`

---

## EH-C-41 — `reference.py:680` tab button styling (comment-only)

```python
except Exception:
    pass  # tab button not yet in DOM or already removed; styling update is best-effort
```

---

## EH-C-42 — `reference.py`: add `_log`

```python
import logging
_log = logging.getLogger(__name__)
```

---

## EH-C-43 — `skill_picker.py:147` `_load_candidates` failure

### Problem
Silent fallback to empty candidates — picker shows nothing with no trace.

### Fix
```python
except Exception:
    self._candidates = []
    _log.debug("Could not load skill candidates from HermesInput", exc_info=True)
```

### Tests (1)
- `test_skill_picker_load_candidates_error`

---

## EH-C-44 — `skill_picker.py:229` `_selected_candidate` option query (comment-only)

```python
except Exception:
    pass  # option list not yet rendered or highlighted index invalid; treat as no selection
```

---

## Implementation order

1. Add `_log` to modules lacking it: `_adapters.py` (EH-C-07), `config.py` (EH-C-22), `reference.py` (EH-C-42), `interrupt.py` (EH-C-35b — also removes inline import)
2. Comment-only fixes: EH-C-08..10, 13, 15, 17, 19, 20, 23, 25, 26, 27, 29, 31, 32, 33, 34, 35, 37, 41, 44
3. Logging fixes with tests: EH-C-01..06, 11, 12, 14, 16, 18, 21, 28, 30, 36, 38, 39, 40, 43

---

## Test file layout

```python
# tests/tui/test_eh_c_overlays.py
"""EH-C compliance tests for hermes_cli/tui/overlays/ exception handling."""
from __future__ import annotations
from unittest.mock import MagicMock, patch
import pytest

class TestAdapters:          # 6 tests: EH-C-01..06
class TestConfigOverlay:     # 6 tests: EH-C-11,12,14,16,18,21
class TestInterruptOverlay:  # 4 tests: EH-C-28,30,36,38
class TestReferenceOverlay:  # 2 tests: EH-C-39,40
class TestSkillPicker:       # 1 test:  EH-C-43
# Total: 19 tests
```
