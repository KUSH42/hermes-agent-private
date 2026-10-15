# /anim — Exception Handling & Logging Sweep (ANIM-EH)

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** H-1, L-1, L-2, L-3, M-4 from 2026-05-01 /anim audit
**Test file:** `tests/tui/test_anim_eh_sweep.py`
**Estimated tests:** 9

---

## Summary

`drawbraille_overlay.py` has no module-level logger — the only file in the /anim
subsystem without one — and one bare `except Exception: pass` that silently eats
engine `on_signal` errors. Two `on_blur` exception comments in `anim_config_panel.py`
are copy-paste artefacts that misdescribe the code. The outer `_do_save` secondary
exception handler logs the original save exception as `exc` in the message but then
swallows the secondary failure entirely. The `_layer_frames` non-reentrant contract
exists only in a module-level comment; no call-site guard enforces it. All five
issues are EH/logging quality: no logic changes, no new reactive state.

---

## ANIM-EH-1 — Add module-level `_log` to `drawbraille_overlay.py`

### Problem

`drawbraille_overlay.py` imports `random`, `time`, `dataclasses`, and Textual
widgets but never imports `logging`. Every other module in the subsystem
(`drawbraille_renderer.py`, `anim_orchestrator.py`, `anim_config_panel.py`,
`animation.py`) has a module logger. Without one, any exception path added to
this file — including ANIM-EH-2 below — must re-add the import ad hoc.

### Fix

In `hermes_cli/tui/drawbraille_overlay.py`, insert immediately after the
existing `import time` line in the stdlib import block (anchor on the token,
not a line number — line numbers may drift):

```python
import logging

_log = logging.getLogger(__name__)
```

No other changes. This fix is a prerequisite for ANIM-EH-2.

### Tests (1)

- `test_logger_present` — imports `DrawbrailleOverlay`; asserts `drawbraille_overlay._log`
  is a `logging.Logger` with name `"hermes_cli.tui.drawbraille_overlay"`.

---

## ANIM-EH-2 — Log `engine.on_signal` exceptions instead of swallowing them

### Problem

`hermes_cli/tui/drawbraille_overlay.py` (in the `signal()` method body, the
`engine.on_signal` dispatch — lines ~838–842 today, may drift):

```python
if engine is not None and hasattr(engine, "on_signal"):
    try:
        engine.on_signal(event, value)
    except Exception:
        pass
```

No log, no comment. Any bug in an engine's `on_signal` (e.g. `ZeroDivisionError`
in `RopeBraidEngine` when `twist == 0`, or an `AttributeError` on a newly-added
engine that hasn't initialised its state) is silently discarded. Developers see
the animation freeze or behave oddly with no clue why.

### Fix

Replace the `except` body:

```python
if engine is not None and hasattr(engine, "on_signal"):
    try:
        engine.on_signal(event, value)
    except Exception:
        _log.warning(
            "engine.on_signal(%r, %r) raised — signal dropped",
            event, value,
            exc_info=True,
        )
```

`WARNING` severity per project EH rules: an engine raising in `on_signal`
(e.g. `ZeroDivisionError`, `AttributeError`) is a developer bug that leaves
animation state inconsistent (heat/burst/phase not advanced). That is the
"expected-but-recoverable failure that leaves state inconsistent" case, not
the teardown/best-effort case. Animation continues on the next tick, so we
don't re-raise — but we scream loudly enough to surface the bug.

### Tests (3)

- `test_on_signal_engine_exception_logged` — creates a `DrawbrailleOverlay`
  stub. The `signal()` method at the production site reads
  `self._orchestrator.on_phase_signal(...)` *before* the engine dispatch, so
  the orchestrator stub must satisfy both calls. Wire:
  `ov._orchestrator = SimpleNamespace(
      on_phase_signal=lambda *a, **kw: None,
      _current_engine_instance=mock_engine)`
  where `mock_engine.on_signal = MagicMock(side_effect=RuntimeError("boom"))`.
  Call `ov.signal("tool", 1.0)`; assert
  `_log.warning` was called with `exc_info=True` and the message contains
  `"on_signal"`.
- `test_on_signal_engine_exception_does_not_propagate` — same setup; asserts no
  exception escapes `ov.signal(...)`.
- `test_on_signal_no_exception_passes_through` — engine whose `on_signal` updates
  a flag; asserts the flag is set after `ov.signal("tool", 1.0)`.

---

## ANIM-EH-3 — Fix misleading `on_blur` exception comments in `AnimConfigPanel`

### Problem

`hermes_cli/tui/widgets/anim_config_panel.py:356–372`:

```python
def on_blur(self, event: object) -> None:
    """Trap focus: while visible, never let focus escape the panel."""
    if not self.has_class("--visible"):
        return
    try:
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay as _IO
        io = self.app.query_one(_IO)
        if io.has_class("--visible"):
            return
    except Exception:
        # slider widget absent pre-mount; value update skipped   ← WRONG
        pass
    try:
        self.call_after_refresh(self.focus)
    except Exception:
        # label widget absent pre-mount; label update skipped    ← WRONG
        pass
```

Both comments describe a slider/label path that does not exist here. The first
`except` catches `NoMatches` when `InterruptOverlay` is not in the DOM, or
`AttributeError` if `self.app` is unavailable during teardown — the correct
comment is that this is the expected early-startup/teardown case and refocus
proceeds. The second `except` catches an edge case where `call_after_refresh`
is unavailable (before mount or after detach).

### Fix

Replace the entire method body (lines 356–372) with the following contiguous
block:

```python
def on_blur(self, event: object) -> None:
    """Trap focus: while visible, never let focus escape the panel."""
    if not self.has_class("--visible"):
        return
    try:
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay as _IO
        io = self.app.query_one(_IO)
        if io.has_class("--visible"):
            return
    except Exception:
        # InterruptOverlay absent (NoMatches) or app torn down — proceed with refocus
        pass
    try:
        self.call_after_refresh(self.focus)
    except Exception:
        # call_after_refresh unavailable before mount or after detach — focus deferral skipped
        pass
```

Comment-only change. No logic change.

### Tests (2)

- `test_on_blur_interrupt_not_mounted_refocuses` — panel in `--visible` class,
  `app.query_one(InterruptOverlay)` raises `NoMatches`; calls `panel.on_blur(None)`;
  asserts `call_after_refresh` was invoked (mock).
- `test_on_blur_interrupt_visible_skips_refocus` — `InterruptOverlay` found and
  has `--visible`; asserts `call_after_refresh` was **not** invoked.

---

## ANIM-EH-4 — Log secondary failure in `_do_save` outer except

### Problem

`hermes_cli/tui/widgets/anim_config_panel.py:588–593`:

```python
        except Exception as exc:
            try:
                self.app.set_status_error(f"save failed: {exc}", auto_clear_s=5.0)
            except Exception:
                # option list widget absent; selection skipped
                pass
```

The inner `except` fires if `set_status_error` itself raises (e.g. the method
was renamed or the app is tearing down). The comment is copy-paste from an
unrelated site ("option list widget"). The original `exc` is referenced in the
`set_status_error` call but the secondary failure and its context are silently
discarded, making it impossible to diagnose why the save error wasn't surfaced.

### Fix

```python
        except Exception as exc:
            try:
                self.app.set_status_error(f"save failed: {exc}", auto_clear_s=5.0)
            except Exception:
                _log.warning(
                    "set_status_error unavailable after save failure: %r",
                    exc,
                    exc_info=True,
                )
```

`WARNING` is appropriate: save failed and we couldn't even surface the error to
the user. `widgets/anim_config_panel.py` already has
`_log = logging.getLogger(__name__)` so no import change is needed.

### Tests (2)

- `test_do_save_set_status_error_unavailable_logs_warning` — arrange the
  primary save path to raise. The only call inside the outer try (line 560)
  but outside any inner try is `_fields_to_dict(self._fields)` at line 561,
  so monkeypatch the module symbol:
  `monkeypatch.setattr(
      "hermes_cli.tui.widgets.anim_config_panel._fields_to_dict",
      lambda fields: (_ for _ in ()).throw(RuntimeError("primary boom")))`.
  Then arrange the secondary path to raise as well:
  `panel.app.set_status_error = MagicMock(
      side_effect=AttributeError("no such method"))`. Call `panel._do_save()`;
  assert `_log.warning` was called with `exc_info=True` and the formatted
  message contains the original `exc` repr (i.e. `"primary boom"`).
- `test_do_save_success_does_not_log_warning` — primary save path succeeds
  (no exception); assert `_log.warning` was **not** called.

---

## ANIM-EH-5 — Enforce `_layer_frames` threading contract at call sites

### Problem

`anim_engines.py:176–179`:

```python
# Non-reentrant: mutated in-place per call. Safe because _layer_frames is only
# called from the Textual event loop (single-threaded). Do not call from workers.
_LAYER_ROW_BUF: list[str] = []
_LAYER_RESULT_BUF: list[str] = []
```

The constraint is documented at the *definition* but not at the two call sites:
`CompositeEngine.next_frame` (`anim_engines.py:1615`) and
`CrossfadeEngine.next_frame` (`anim_engines.py:1634`). A developer adding a new
engine with a background baker thread (analogous to `SDFMorphEngine`) could call
`_layer_frames` from the worker and corrupt both buffers. The comment is
invisible from the call site.

(`drawbraille_overlay.py:30` imports `_layer_frames` but never calls it; that
import is out of scope for this spec.)

### Fix

Add a `# THREADING: UI-thread only — _LAYER_ROW_BUF/_LAYER_RESULT_BUF not reentrant`
comment immediately above each of the two call sites:

- `anim_engines.py:1615` — inside `CompositeEngine.next_frame`, on the line
  `result = _layer_frames(result, f, self.blend_mode, params.heat)`.
- `anim_engines.py:1634` — inside `CrossfadeEngine.next_frame`, on the line
  `return _layer_frames(fa, fb, "overlay")`.

No logic change; this is a documentation guard.

### Tests (1)

- `test_layer_frames_call_site_comments_present` — reads `anim_engines.py`
  source; asserts the string `"UI-thread only"` appears **at least twice**
  (one occurrence per call site comment; the existing definition comment at
  line 177 uses different wording — "Textual event loop" — and is not counted).
  Test asserts `source.count("UI-thread only") >= 2`. Source-string assertion
  is intentional — there is no
  runtime contract to assert; the comment *is* the contract.

---

## Implementation order

1. ANIM-EH-1 first — adds `_log`; ANIM-EH-2 depends on it.
2. ANIM-EH-2 — uses `_log` added in step 1.
3. ANIM-EH-3, ANIM-EH-4, ANIM-EH-5 — independent; can be done in any order.

---

## Test file layout

```python
# tests/tui/test_anim_eh_sweep.py

class TestAnimEH1Logger:          # 1 test
class TestAnimEH2OnSignalLog:     # 3 tests
class TestAnimEH3OnBlurComments:  # 2 tests
class TestAnimEH4DoSaveOuter:     # 2 tests
class TestAnimEH5LayerComment:    # 1 test
# Total: 9 tests
```

All tests use `types.SimpleNamespace` / targeted mocks. No full Textual app
pilot required — the affected code paths are pure Python or have trivial widget
stubs.
