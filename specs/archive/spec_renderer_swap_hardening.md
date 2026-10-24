# Renderer Swap Hardening (SPEC-SWAP)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** SWAP-FALLBACK-RAISE, SWAP-CLS-RESULT-DROPPED, SWAP-OLD-RENDERER-COPYTEXT, PENDING-SWAP-CLEARS-NO-LOG, FOOTER-FALLBACK-WORKER-EXC, FOOTER-NO-FALLBACK-CONFIDENCE-RESET, STREAMING-NOT-CLASSIFIED-BUT-SWAPS, FOOTER-SLOW-RENDERER-EVICT-RACE, PICK-RENDERER-EMPTY-SHORT-CIRCUIT-OVERRIDE-PATH
**Priority:** P1
**Concept §:** Renderer dispatch / Failure modes; pick_renderer Rule 3; user overrides KO-2
**Test files:** `tests/tui/test_renderer_swap.py` (extend), `tests/tui/test_invariants.py` (ILFALLBACK-1)
**Estimated tests:** 14

---

## Summary

The renderer-swap pipeline (`tool_panel/_completion.py::_swap_renderer`, `_footer.py::_render_in_worker` + `_slow_kill`) has a chain of partial failures and lost-classification bugs left over from TAUD-8. TAUD-8 fixed the dummy-cls_result drop in `_footer.py` at three sites; the parallel site in `_completion.py:274-276` was missed. Fallback paths also don't reset disclosure-band stamps, don't survive their own fallback raise, and don't protect against mid-stream swap races.

A pre-existing dead-code bug exists in both `_slow_kill` and `_render_in_worker`: both clear `_slow_worker_active = False` before calling `_swap_in_real_widget`, whose guard `if not self._slow_worker_active: return` then immediately returns — so the widget is silently dropped every time. `_slow_kill` is fixed in SWAP-6 (by mounting directly on the event loop); `_render_in_worker` is fixed in SWAP-8 (by moving flag ownership to `_swap_in_real_widget`).

This spec hardens the entire swap surface as one coherent change, extends ILFALLBACK-1 to walk `_completion.py`, and gates mid-stream swaps on phase.

---

## SWAP-1 — Wrap fallback `build_widget` in try/except

### Problem

`tool_panel/_completion.py:273-280`:
```python
except Exception:
    fallback = FallbackRenderer(payload, _dummy_cls)
    self._body_pane._renderer = fallback
    widget = fallback.build_widget(payload)  # unwrapped — secondary raise escapes
```

If FallbackRenderer's own `build_widget` raises, exception escapes; `_renderer` is already reassigned to the unmounted fallback. State diverges: the panel holds a renderer whose widget never mounted.

### Fix

Replace the fallback construction block inside the `except Exception` handler with:

```python
except Exception:
    _log.exception(
        "_swap_renderer: build_widget failed for %r; falling back to FallbackRenderer",
        type(renderer).__name__,
    )
    # TBC-2: tag the block so this renderer class is skipped on density-change re-render.
    _lookup = getattr(self, "_lookup_view_state", lambda: None)
    view_state = getattr(self, "_view_state", None) or _lookup()
    if view_state is not None:
        view_state.failed_renderer_classes.add(type(renderer))
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
    fallback_cls = dataclasses.replace(cls_result, confidence=0.0)
    fallback = FallbackRenderer(payload, fallback_cls, app=self.app)
    saved_renderer = self._body_pane._renderer
    fell_back = False
    try:
        new_widget = fallback.build_widget()
        self._body_pane._renderer = fallback
        fell_back = True
    except Exception:
        _log.warning(
            "_swap_renderer: fallback build_widget also raised; reverting to previous renderer",
            exc_info=True,
        )
        self._body_pane._renderer = saved_renderer
        return  # leave existing body intact
```

`import dataclasses` must be added to the top-level imports of `_completion.py` (not inside the `except` block). The `from hermes_cli.tui.body_renderers.fallback import FallbackRenderer` import inside the handler is already present in the original code's `except` block.

The `fell_back` flag is used downstream in SWAP-4. The `dataclasses.replace(cls_result, confidence=0.0)` call supersedes SWAP-2's dummy-cls removal and SWAP-3's stamp reset (see those sections for rationale).

### Behavior table

| Primary `build_widget` | Fallback `build_widget` | Outcome |
|---|---|---|
| Succeeds | N/A | Normal swap; `_renderer` = primary |
| Raises | Succeeds | Fallback mounted; `_renderer` = fallback; `fell_back = True` |
| Raises | Raises | Original body left intact; `_renderer` reverted to `saved_renderer`; warning logged |

### Tests (3)
- `TestSwapRendererRawTextFallback::test_fallback_raises_reverts_renderer` — primary raises, fallback raises: `_body_pane._renderer` is reverted to `saved_renderer` (the primary renderer, captured before fallback construction); `return` fires without mounting a new widget
- `TestSwapRendererRawTextFallback::test_fallback_succeeds_replaces_body` — primary raises, fallback succeeds: `_body_pane._renderer` is the fallback instance; `fell_back` is `True`
- `TestSwapRendererRawTextFallback::test_fallback_logs_warning_on_secondary_raise` — primary raises, fallback raises: `_log.warning` called with `exc_info=True`

---

## SWAP-2 — Preserve `cls_result` in fallback path

### Problem

`tool_panel/_completion.py:274-276` constructs:
```python
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
_dummy_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
```
discarding the real classifier verdict. This is a drift from TAUD-8's invariant which preserves `cls_result` at `_footer.py:312/344/360`.

### Fix

Delete `_dummy_cls` entirely. The SWAP-1 fix uses `dataclasses.replace(cls_result, confidence=0.0)` which preserves `kind` while resetting confidence, keeping `cls_result` identity meaningful. Also delete the now-unused `from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind` import inside the `except` block (it was only needed for `_dummy_cls`).

### Tests (1)
- `TestSwapRendererPreservesClsResult::test_fallback_keeps_real_classification` — after primary build_widget raises, the FallbackRenderer passed to the constructor receives a cls_result whose `.kind` matches the original classification, not `ResultKind.TEXT`

---

## SWAP-3 — Reset disclosure-band stamp on render-failure fallback

### Problem

`pick_renderer` Rule 3 stamps `_low_confidence_disclosed = True` on `cls_result` via `object.__setattr__` when confidence is in the disclosure band (a non-field dynamic attribute on a `frozen=True` dataclass). TAUD-8 preserves `cls_result` identity in the fallback path — but the stamp persists. FallbackRenderer then renders a "low-confidence disclosure" caption when the actual cause of the fallback is a render failure, not a classification confidence issue.

### Fix

Use `dataclasses.replace(cls_result, confidence=0.0)` when constructing the fallback `cls_result` in all three failure sites (`_swap_renderer`, `_render_in_worker`, `_slow_kill`). Because `dataclasses.replace` creates a new instance, the `_low_confidence_disclosed` dynamic attribute is absent on the new object by construction — no `object.__delattr__` is needed.

The contract: "failure fallback resets confidence to 0.0 and creates a fresh instance without the disclosure stamp; user sees `(auto)` not `(auto, low-confidence)`."

The SWAP-1 fix already embeds `dataclasses.replace(cls_result, confidence=0.0)` for `_completion.py`. The SWAP-6 fix covers `_slow_kill`. The `_render_in_worker` fix is part of SWAP-8. `import dataclasses` must be added to both `_completion.py` and `_footer.py`.

### Tests (1)
- `TestFallbackResetsDisclosure::test_failure_fallback_drops_low_conf_stamp` — stamp `_low_confidence_disclosed = True` on a `ClassificationResult` via `object.__setattr__`; trigger the `_swap_renderer` fallback path (primary `build_widget` raises); assert the FallbackRenderer's `cls_result` is a different object with `confidence == 0.0` and `hasattr(cls_result, '_low_confidence_disclosed') == False`

---

## SWAP-4 — Use effective renderer for `copy_text`

### Problem

`tool_panel/_completion.py:283`:
```python
plain_text = renderer.copy_text() if hasattr(renderer, "copy_text") else payload.output_raw
```
`renderer` here is the original (failed) renderer, not the fallback. If the primary build failed and swap fell back, `copy_text()` is called on the broken renderer and returns text the user never saw (or may raise).

### Fix

After the primary try/except block (which sets `fell_back = True` if fallback was used, as per SWAP-1), replace line 283 with:

```python
effective_renderer = self._body_pane._renderer  # fallback if fell_back, else renderer
plain_text = (
    effective_renderer.copy_text()
    if hasattr(effective_renderer, "copy_text")
    else payload.output_raw
)
```

The `fell_back` flag from SWAP-1 is not used directly here; instead, reading `self._body_pane._renderer` (which was set to the fallback in the SWAP-1 fix) is the canonical source of truth for which renderer is active.

### Tests (1)
- `TestSwapCopyTextFollowsEffectiveRenderer::test_copy_after_fallback_uses_fallback_text` — primary raises, fallback has `copy_text()` returning `"fallback text"`; assert `replace_body_widget` is called with `plain_text="fallback text"`, not the primary renderer's text

---

## SWAP-5 — `_pending_renderer_swap` only cleared on success

### Problem

`tool_panel/_core.py:330-336` (inside `on_mount`):
```python
if self._pending_renderer_swap is not None:
    renderer_cls, payload, cls_result = self._pending_renderer_swap
    self._pending_renderer_swap = None  # cleared BEFORE swap
    try:
        self._swap_renderer(renderer_cls, payload, cls_result)
    except Exception:
        _log.exception("deferred _swap_renderer failed in on_mount")
```

If `_swap_renderer` raises, `_pending_renderer_swap` has already been cleared. The swap is lost; no retry occurs, and the body is left with the initial streaming placeholder.

### Fix

Move the clear to after a successful swap:

```python
if self._pending_renderer_swap is not None:
    renderer_cls, payload, cls_result = self._pending_renderer_swap
    try:
        self._swap_renderer(renderer_cls, payload, cls_result)
        self._pending_renderer_swap = None  # clear only on success
    except Exception:
        _log.exception(
            "deferred _swap_renderer failed in on_mount; pending slot retained (swap was not applied)"
        )
```

Retention is safe because `on_mount` fires exactly once per widget lifecycle. If the swap cannot succeed (e.g. corrupted payload), the slot is held indefinitely but causes no repeated-retry loop since `on_mount` only fires once. This is acceptable; the alternative (clearing on failure) silently loses the swap.

### Tests (1)
- `TestPendingSwapResilience::test_swap_failure_preserves_pending` — `_swap_renderer` raises; assert `_pending_renderer_swap` is not `None` after `on_mount` completes

---

## SWAP-6 — `_slow_kill` fallback never mounts (dead-code bug + resilience)

### Problem

`tool_panel/_footer.py:335-347`: two bugs in `_slow_kill`:

**Bug A (silent dead code):** `_slow_kill` sets `self._slow_worker_active = False` at line 339, then calls `self._swap_in_real_widget(fallback)` at line 347. But `_swap_in_real_widget` at line 365 checks `if not self._slow_worker_active: return` — so it immediately returns without mounting the fallback widget. The hard-deadline fallback is silently dropped every time.

**Bug B (no exception wrap):** `FallbackRenderer(...).build_widget(...)` at lines 344–346 is unwrapped. If that raises (corrupted payload), the `set_timer` callback dispatcher catches it but the panel is left with the slow-placeholder and no body.

### Fix

Rewrite `_slow_kill`:

```python
def _slow_kill(self) -> None:
    if not self._slow_worker_active:
        return
    self.app.workers.cancel_group(self, "slow-render")
    _log.warning("renderer %s hard-deadline 2s exceeded; falling back",
                 type(self._renderer).__name__)
    import dataclasses
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    fallback_cls = dataclasses.replace(self._renderer.cls_result, confidence=0.0)
    try:
        fallback_widget = FallbackRenderer(self._renderer.payload, fallback_cls).build_widget(
            density=self._last_tier, clamp_rows=_clamp_for_tier(self._last_tier)
        )
    except Exception:
        _log.exception("_slow_kill: fallback build_widget failed; mounting placeholder")
        fallback_widget = Static("(render failed — see log)")
    # Now clear the flag and perform the mount directly (bypass _swap_in_real_widget
    # since we are already on the event loop and _slow_worker_active must stay True
    # through _swap_in_real_widget's guard).
    self._slow_worker_active = False
    if self._hard_timer:
        self._hard_timer.stop()
        self._hard_timer = None
    self.query(".slow-placeholder").remove()
    self.mount(fallback_widget)
```

Note: `import dataclasses` must be added to the top-level imports of `_footer.py` (not inside `_slow_kill`). The snippet shows it inside the function for readability, but the production fix must move it to the module header to avoid per-call import overhead on the event loop. `Static` is already imported from `textual.widgets`.

### Behavior table

| FallbackRenderer.build_widget | Outcome |
|---|---|
| Succeeds | Placeholder replaced with fallback widget |
| Raises | `"(render failed — see log)"` Static mounted; exception logged |

### Tests (1)
- `TestSlowKillFallbackResilience::test_slow_kill_mounts_placeholder_on_fallback_failure` — `_slow_worker_active = True`; FallbackRenderer.build_widget raises; assert `_slow_worker_active` is `False` after `_slow_kill()` and `query(".slow-placeholder")` has been removed and a `Static` with the error text was mounted

---

## SWAP-7 — Gate `_do_cycle_kind` on non-streaming phase

### Problem

`tool_blocks/_streaming.py::_do_cycle_kind` (lines 993-1050): when the block is in STARTED or STREAMING phase, `_do_cycle_kind` still calls `panel._maybe_swap_renderer(...)`, which triggers a renderer swap mid-stream. `pick_renderer`'s docstring (`body_renderers/__init__.py:201-202`) explicitly forbids mid-stream renderer swaps: "Override has no effect here — renderer swap mid-stream would race the render loop."

`_ToolPanelKindMixin.action_cycle_kind` in `_actions.py` already guards via `_get_cycle_permitted_states()`, but `_do_cycle_kind` in the streaming block has no such guard.

### Fix

In `_do_cycle_kind` in `tool_blocks/_streaming.py`, add a phase guard before the `panel._maybe_swap_renderer(...)` call. The current code reaches `view` via:
```python
panel = getattr(self, "parent", None)
panel = getattr(panel, "parent", None) if panel is not None else None
view = getattr(panel, "_view_state", None) if panel is not None else None
```

After the existing `set_user_kind_override(view, result_kind, source_widget=self)` call (line 1021), insert:

```python
# Guard: do not swap mid-stream. The override is already persisted to view-state;
# the COMPLETING-phase swap will pick it up.
from hermes_cli.tui.services.tools import ToolCallState
if view is not None and view.state in (ToolCallState.STARTED, ToolCallState.STREAMING):
    if getattr(self, "is_attached", False):
        self.post_message(KindOverrideChanged(
            override=next_kind,
            cycle_callback=self._do_cycle_kind,
        ))
    return
```

The override is written to `view.state` unconditionally so it takes effect when the COMPLETING swap fires.

### Behavior table

| Phase | view available | Outcome |
|---|---|---|
| STARTED or STREAMING | Yes | Override persisted; `_maybe_swap_renderer` NOT called; `KindOverrideChanged` posted |
| COMPLETING / DONE / ERROR | Yes | Override persisted; `_maybe_swap_renderer` called (existing behavior) |
| Any | No (view is None) | Existing no-op path unchanged |

### Tests (2)
- `TestKindCycleNoMidStreamSwap::test_cycle_kind_during_streaming_no_swap` — `view.state = ToolCallState.STREAMING`; call `_do_cycle_kind()`; assert `panel._maybe_swap_renderer` was NOT called; assert `view.user_kind_override` was updated
- `TestKindCycleNoMidStreamSwap::test_cycle_kind_after_completing_does_swap` — `view.state = ToolCallState.COMPLETING`; call `_do_cycle_kind()`; assert `panel._maybe_swap_renderer` was called once

---

## SWAP-8 — Guard slow-renderer worker against unmount; fix worker dead-mount path

### Problem

`tool_panel/_footer.py::_render_in_worker` (lines 350-362) has two bugs:

**Bug C (mirror of SWAP-6 Bug A — worker path):** `_render_in_worker` sets `self._slow_worker_active = False` at line 361 before calling `self.app.call_from_thread(self._swap_in_real_widget, widget)` at line 362. But `_swap_in_real_widget` at line 365 checks `if not self._slow_worker_active: return` — so it immediately returns. The widget built by the worker is silently dropped every time. (This is the exact same pattern as SWAP-6 Bug A in `_slow_kill`.)

**Bug D (unmount race):** After `renderer.build_widget()` completes, `call_from_thread` is called unconditionally. If `BodyPane` was unmounted between the worker start and `call_from_thread` firing, `_swap_in_real_widget` reaches `self.mount(widget)` on an unmounted widget, which Textual raises on.

The existing `_slow_renderer_classes_by_block` eviction in `ToolPanel.on_unmount` removes the slow-tag but does not cancel in-flight workers or prevent `call_from_thread` from posting.

### Fix

Fix Bug C by removing `self._slow_worker_active = False` from `_render_in_worker` — ownership of that flag belongs to `_swap_in_real_widget` (which runs on the event loop thread). Fix Bug D by adding an `is_mounted` guard before `call_from_thread`. Apply `dataclasses.replace` to the fallback cls_result for SWAP-3 consistency:

```python
@work(thread=True, exclusive=True, group="slow-render")
def _render_in_worker(self, tier: "object") -> None:
    import dataclasses
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    renderer = self._renderer
    clamp = _clamp_for_tier(tier)
    try:
        widget = renderer.build_widget(density=tier, clamp_rows=clamp)
    except Exception:
        _log.exception("worker render raised; falling back")
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        fallback_cls = dataclasses.replace(renderer.cls_result, confidence=0.0)
        widget = FallbackRenderer(renderer.payload, fallback_cls).build_widget(
            density=tier, clamp_rows=clamp
        )
    # Do NOT clear _slow_worker_active here — _swap_in_real_widget owns that flag.
    # Clearing it before call_from_thread would make _swap_in_real_widget's guard
    # immediately return (the Bug C pattern from _slow_kill).
    if not self.is_mounted:
        _log.debug("_render_in_worker: BodyPane unmounted before call_from_thread; skipping")
        self._slow_worker_active = False  # reset flag since _swap_in_real_widget won't run
        return
    self.app.call_from_thread(self._swap_in_real_widget, widget)
```

In `_swap_in_real_widget`, add an `is_mounted` guard before `self.mount(widget)`:

```python
def _swap_in_real_widget(self, widget: Widget) -> None:
    if not self._slow_worker_active:
        return
    if self._hard_timer:
        self._hard_timer.stop()
        self._hard_timer = None
    self._slow_worker_active = False
    self.query(".slow-placeholder").remove()
    if not self.is_mounted:
        _log.debug("_swap_in_real_widget: BodyPane unmounted; skipping mount")
        return
    self.mount(widget)
```

Note: `import dataclasses` appears inside `_render_in_worker` in the snippet for readability; the production fix must move it to the module-level imports of `_footer.py` (already added by SWAP-6). The `@work(thread=True)` decorator re-uses the per-call import cache, so correctness is preserved either way, but module-level is cleaner.

Flag ownership: `_slow_worker_active` is cleared by `_swap_in_real_widget` (normal path) or by the early-return in `_render_in_worker` (unmount path). It is never cleared in the worker body before `call_from_thread`.

### Behavior table

| Worker completes | BodyPane mounted? | Outcome |
|---|---|---|
| Success or fallback | Yes | `call_from_thread` fires; `_swap_in_real_widget` mounts widget; flag cleared |
| Success or fallback | No | Worker returns early; flag cleared in worker; widget discarded |
| `_slow_kill` also fired | Yes (event loop) | `_slow_worker_active` already False from `_slow_kill`; worker posts `call_from_thread`; `_swap_in_real_widget` guard returns immediately (flag already False); widget discarded |

### Tests (2)
- `TestSlowRendererUnmountRace::test_worker_skips_call_from_thread_after_unmount` — `is_mounted` returns `False`; assert `app.call_from_thread` is NOT called; assert `_slow_worker_active` is `False` (flag cleared in worker early-return path)
- `TestSlowRendererUnmountRace::test_swap_in_real_widget_skips_mount_when_unmounted` — call `_swap_in_real_widget` with `_slow_worker_active = True` and `is_mounted = False`; assert `self.mount` is NOT called; assert `_slow_worker_active` is `False`

---

## SWAP-9 — Centralise KO-2 stamp on cls_result

### Problem

`body_renderers/__init__.py:225-251` KO-2 synthesizes `cls_eff` with `_user_forced=True` via `object.__setattr__`. If TEXT/EMPTY override falls through to `return FallbackRenderer` at line 251, the stamp lives on `cls_eff` (a local variable), not on `cls_result` (the argument passed forward to the renderer). Downstream renderers reading `cls_result._user_forced` to decide whether to show a "user-forced" disclosure see `AttributeError` (no attribute) instead of `True`.

Note: `ClassificationResult` is `frozen=True`. `object.__setattr__` on a frozen dataclass works at the CPython level but may raise `FrozenInstanceError` (a subclass of `AttributeError`) in future Python versions or under strict enforcement. The `except AttributeError` in the fix catches `FrozenInstanceError` as well — this is intentional (see `feedback_dataclass_setattr_not_bypassed.md` for the gotcha).

### Fix

At the top of the `user_kind_override is not None` branch in `pick_renderer`, before synthesizing `cls_eff`, stamp `_user_forced` on `cls_result` directly:

```python
if user_kind_override is not None:
    # KO-C: stamp the incoming cls_result so all downstream renderers (including
    # FallbackRenderer for TEXT/EMPTY overrides) see _user_forced=True regardless
    # of which return arm fires.
    try:
        object.__setattr__(cls_result, "_user_forced", True)
    except AttributeError:
        pass  # frozen dataclass enforcement or already-set; stamp is best-effort
    cls_eff = ClassificationResult(
        kind=user_kind_override,
        confidence=1.0,
    )
    object.__setattr__(cls_eff, "_user_forced", True)
    ...
```

`cls_eff` retains its own stamp for the specialized-renderer walk; `cls_result` now carries the stamp for the TEXT/EMPTY fallthrough path.

### Tests (1)
- `TestUserForcedKindStampPropagates::test_text_override_to_fallback_keeps_stamp` — call `pick_renderer` with `user_kind_override=ResultKind.TEXT`; the returned renderer is `FallbackRenderer`; the original `cls_result` passed in now has `getattr(cls_result, '_user_forced', False) == True`

---

## SWAP-10 — Extend ILFALLBACK-1 to walk `_completion.py`

### Problem

`tests/tui/test_invariants.py::test_ilfallback_1_cls_result_preserved` scans only `_footer.py` for raw `ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)` literals (the `_dummy_cls` pattern). After SWAP-2 removes `_dummy_cls` from `_completion.py`, there is no gate preventing regression (future re-introduction of the pattern in that file).

### Fix

Add a new test class `TestILFallback1Completion` in `tests/tui/test_invariants.py` that performs the same AST walk as `test_ilfallback_1_cls_result_preserved` but targets `tool_panel/_completion.py`:

```python
class TestILFallback1Completion:
    """ILFALLBACK-1 extended: _completion.py must not use raw _dummy_cls construction."""

    def test_ilfallback_1_completion_no_dummy_cls(self):
        src = (_REPO_ROOT / "hermes_cli" / "tui" / "tool_panel" / "_completion.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _tb_g2_func_name(node.func) == "FallbackRenderer":
                args_and_kw = list(node.args) + [kw.value for kw in node.keywords]
                assert any(_tb_g2_refs_cls_result(a) for a in args_and_kw), (
                    f"FallbackRenderer at line {node.lineno} in _completion.py "
                    "must receive cls_result, not a dummy literal (ILFALLBACK-1)"
                )
```

After SWAP-2 lands, this scan finds zero violations. If `_dummy_cls` is re-introduced, the gate fails immediately.

### Tests (1)
- `TestILFallback1Completion::test_ilfallback_1_completion_no_dummy_cls` — AST walk of `_completion.py`; asserts no `FallbackRenderer(...)` call uses a raw `ClassificationResult` literal instead of `cls_result`

---

## Implementation order

1. **SWAP-2** first — removes `_dummy_cls`; precondition for SWAP-10 gate to pass
2. **SWAP-1** second — wraps fallback `build_widget` and introduces `fell_back` flag; depends on SWAP-2 (uses `cls_result` not `_dummy_cls`); uses SWAP-3 reset via `dataclasses.replace`
3. **SWAP-3** with SWAP-1 — the `dataclasses.replace` is embedded in SWAP-1's fix; SWAP-6 and SWAP-8 also apply it
4. **SWAP-4** after SWAP-1 — uses `self._body_pane._renderer` which SWAP-1 sets correctly
5. **SWAP-5** independently — `_core.py` change; no dependency on other items
6. **SWAP-6** independently — `_footer.py::_slow_kill` rewrite; add `import dataclasses`
7. **SWAP-7** independently — `_streaming.py` guard; no dependency
8. **SWAP-8** independently — `_footer.py::_render_in_worker` + `_swap_in_real_widget`; add `import dataclasses`
9. **SWAP-9** independently — `body_renderers/__init__.py`; no dependency
10. **SWAP-10** last — gate must follow SWAP-2 so it finds zero violations on first run

---

## Test file layout

```python
# tests/tui/test_renderer_swap.py  (extend existing file)

class TestSwapRendererRawTextFallback:    # 3 tests (SWAP-1)
class TestSwapRendererPreservesClsResult: # 1 test  (SWAP-2)
class TestFallbackResetsDisclosure:       # 1 test  (SWAP-3)
class TestSwapCopyTextFollowsEffectiveRenderer: # 1 test (SWAP-4)
class TestPendingSwapResilience:          # 1 test  (SWAP-5)
class TestSlowKillFallbackResilience:    # 1 test  (SWAP-6)
class TestKindCycleNoMidStreamSwap:      # 2 tests (SWAP-7)
class TestSlowRendererUnmountRace:       # 2 tests (SWAP-8)
class TestUserForcedKindStampPropagates: # 1 test  (SWAP-9)
# Total: 13 tests

# tests/tui/test_invariants.py  (extend existing file)

class TestILFallback1Completion:         # 1 test  (SWAP-10)
# Total: 1 test
```

All tests use `types.SimpleNamespace` stubs, `unittest.mock.MagicMock(spec=...)`, or targeted mocks. No full app runs. For `@work(thread=True)` bodies, invoke the underlying function directly (unwrap via `__wrapped__` if available, or call the bare function on a stub object). For `_swap_in_real_widget`, call directly on a stub `BodyPane` with `is_mounted` patched.

---

## Success criteria

1. All 14 tests pass (13 in `test_renderer_swap.py` + 1 in `test_invariants.py`).
2. ILFALLBACK-1 (`TestILFallback1Completion::test_ilfallback_1_completion_no_dummy_cls`) walks `_completion.py` and finds zero raw `_dummy_cls` constructions.
3. `test_ilfallback_1_cls_result_preserved` (existing, targeting `_footer.py`) still passes.
4. `_slow_kill` hard-deadline path mounts a widget (Bug A in SWAP-6 resolved).

---

## Rejected alternatives

- **Always use FallbackRenderer when confidence < threshold.** Loses real renderer's intent; pick_renderer's classification is doing useful work.
- **Make `_swap_renderer` async.** Doesn't help; the race is in widget mount-after-unmount, not in the swap itself.
- **Use `object.__delattr__` to strip the disclosure stamp (SWAP-3).** Unnecessary: `dataclasses.replace` creates a new instance without dynamic attributes. Delattr on the new instance would always raise `AttributeError` (nothing to delete); delattr on the original would mutate a shared object.
- **Retry loop for `_pending_renderer_swap` (SWAP-5).** `on_mount` fires once per lifecycle; a loop is unnecessary and error-prone. Retaining the slot is sufficient for the normal case (swap failed due to transient unmount; next mount attempt will re-try).
