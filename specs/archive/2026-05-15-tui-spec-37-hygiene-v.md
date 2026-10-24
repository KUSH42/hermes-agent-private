# TUI Spec 37 — Hygiene V: unified worker-body AST helper + gate scope widening + lazy-import drift cleanup

**Date:** 2026-05-15
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (hygiene/widgets slice HYG5-1..17; cross-slice theme 2)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/hygiene_widgets.md`
**Severity:** HIGH (HYG5-1..5); MED (HYG5-6..13); LOW (HYG5-14..17)
**Test file:** `tests/tui/test_hygiene_v.py` (gate updates land in `test_invariants.py`, `test_is_mounted_sweep.py`, `_gate_scope.py`, `test_arc2_hygiene.py`)
**Estimated tests:** ~27

---

## Summary

Spec 31's gate widenings closed the v4 gate-scope holes for *decorated* workers (`@work(thread=True)`). The undecorated `run_worker(thread=True)` API was missed (HYG5-2, HYG5-3). ILGUARD-1's auto-discovery only inspects `self.<method>` attribute callbacks; `call_after_refresh(self.method)` deferred callbacks slip through (HYG5-4). IL-motion-1 misses `has_class("reduced-motion")` and css_vars get-shape (HYG5-6). ILANSI-1 misses raw-string regex with double-quote delimiters (HYG5-7).

This spec lands a **single `_worker_bodies()` AST helper** in `test_invariants.py` that yields every worker body — whether produced by `@work(thread=True)` decorator OR `run_worker(thread=True)` call. Five existing gates (ILCFT-1, ILEX-3, ILGUARD-1, IL-motion-1, ILANSI-1) widen their scope to use it. Spec 35's ILSUPER-CHAIN-1 (cross-cutting) also lands here.

This spec **must land before Specs 33-35** so the widened gates are available as convergence criteria for their themes.

---

## Non-Goals

- Not changing the registry-based ILGUARD-1 architecture; only extending `_gate_scope.py`'s auto-discovery shape.
- Not adding `threading.Thread` target coverage to `_worker_bodies()` — no `threading.Thread` usages exist in the TUI tree; add only when first usage appears.
- Not fixing Textual base classes outside `Widget`, `Screen`, `App`, `ModalScreen` for ILSUPER-CHAIN-1 (other Textual bases are not subclassed directly in this codebase).
- Not refactoring `on_unmount` super-chain calls beyond the three sites listed (HYG5-1, HYG5-10); ILSUPER-CHAIN-1 gate will catch any future violations.

---

## HYG5-1 [HIGH] `tools_overlay.py` `on_mount` uses deprecated `asyncio.iscoroutine` without `getattr` guard

### Problem

`tools_overlay.py:419-425`:
```python
async def on_mount(self) -> None:
    # CMPDRIFT-8: no ModalOverlayMixin.on_mount; Screen push/pop handled by Textual natively.
    result = super().on_mount()
    if asyncio.iscoroutine(result):
        await result
    self._term_w = self.app.size.width
```

The symmetric `on_unmount` in the same file was already fixed to use `getattr` guard + `inspect.isawaitable` in commit 28028b57b. `on_mount` still uses: (1) `asyncio.iscoroutine` (deprecated since Python 3.8; removed in 3.12) and (2) bare `super().on_mount()` without `getattr` guard — raises `AttributeError` if the MRO base does not implement `on_mount`.

### Fix

Mirror the existing `on_unmount` pattern:

```python
async def on_mount(self) -> None:
    # CMPDRIFT-8: no ModalOverlayMixin.on_mount; Screen push/pop handled by Textual natively.
    sup = getattr(super(), "on_mount", None)
    if sup is not None:
        result = sup()
        if inspect.isawaitable(result):
            await result
    self._term_w = self.app.size.width
```

No new helper introduced; inline pattern matches existing `on_unmount`.

### Tests (3)

- `test_hyg5_1_tools_overlay_on_mount_safe_super` — `getattr` guard present, `inspect.isawaitable` used
- `test_ilsuper_chain_1_gate_catches_bare_super` — ILSUPER-CHAIN-1 gate rejects bare `super().on_mount()`
- `test_ilsuper_chain_1_exempt_tag_passes` — `il-super-chain-1-exempt: <reason>` bypasses gate

---

## HYG5-2, HYG5-3 [HIGH] ILCFT-1 / ILEX-3 miss `run_worker(thread=True)` bodies

### Problem

Both gates in `test_invariants.py` parse only `@work(thread=True)`-decorated methods. `overlays/config.py:427-431` uses the undecorated API:

```python
self.run_worker(
    lambda: self._fetch_provider_models(_p, _m),
    name=worker_name,
    thread=True,
)
```

Inside `_fetch_provider_models` (reached at lines 498, 501 via the lambda), bare `self.app.call_from_thread(...)` calls exist without `safe_call_from_thread` and without a top-level `try/except` wrapper. Neither ILCFT-1 nor ILEX-3 catches these.

### Fix — unified AST helper

```python
# tests/tui/test_invariants.py
from typing import Union

def _worker_bodies(
    tree: ast.AST,
) -> Iterator[tuple[Union[ast.FunctionDef, ast.Lambda], str]]:
    """Yield (node, source_text) for every function that runs on a worker thread.

    Covers:
    - methods with @work(thread=True) decorator
    - functions/lambdas passed to run_worker(..., thread=True)
    """
    yield from _iter_work_decorated(tree)
    yield from _iter_run_worker_callees(tree)
```

`_iter_run_worker_callees` walks `Call(func=Attribute(attr='run_worker'))` nodes whose kwargs include `thread=True`; resolves the first positional argument to its `FunctionDef` or `Lambda` node within the same module. When resolution fails (dynamic name or variable indirection), the call site is skipped with a `# pragma: no-ilcft-resolve` comment allowed; unresolvable sites without the comment are flagged.

Return type is `Union[ast.FunctionDef, ast.Lambda]` because `run_worker` accepts lambda arguments.

ILCFT-1 and ILEX-3 both iterate `_worker_bodies(tree)` instead of the previous `@work`-only walker.

### Tests (4)

- `test_hyg5_2_run_worker_caught_by_ilcft_1`
- `test_hyg5_3_run_worker_caught_by_ilex_3`
- `test_worker_bodies_yields_both_kinds`
- `test_worker_bodies_handles_lambda_target`

---

## HYG5-4 [HIGH] ILGUARD-1 auto-discovery misses `call_after_refresh(self.method)`

### Problem

ILGUARD-1 (in `test_is_mounted_sweep.py`) discovers `is_mounted`-guarded methods via `_gate_scope.py`'s auto-discovery helpers. The helpers detect direct attribute timer callbacks (`_has_timer_callbacks`) but skip deferred callbacks: `call_after_refresh(self.method)`, `call_later(self.method)`, `set_timer(..., self.method)`. ~10 live sites (renderers `_do_reflow`, code_blocks `_finalize_syntax`, message_panel `_flush_child_buffer`, etc.) lack `is_mounted` guards.

### Fix

Extend `_gate_scope.py`'s discovery walker to detect deferred callback patterns:
- `self.call_after_refresh(self.<method>)` arg targets
- `self.call_later(self.<method>)` arg targets
- `self.set_timer(<delay>, self.<method>)` second positional-or-kwarg target

For each discovered target method, add to `_guarded_methods.py` REGISTRY (same tuple format as existing entries). ILGUARD-1's test in `test_is_mounted_sweep.py` then enforces `is_mounted` guard automatically.

### Tests (4)

- `test_hyg5_4_call_after_refresh_target_requires_is_mounted`
- `test_hyg5_4_call_later_target_requires_is_mounted`
- `test_hyg5_13_lambda_capture_caught_by_ilguard_1` (see HYG5-13)
- `test_ilguard_1_deferred_callback_discovery`

---

## HYG5-5 [HIGH] `ManagedTimerMixin` lacks `__init_subclass__` MRO check

### Problem

`PulseMixin` has an `__init_subclass__` that asserts mixin order. `ManagedTimerMixin` (`managed_timer_mixin.py`) and `TooltipMixin` (`tooltip.py`) do not. A future class inverting the MRO silently leaks timers.

### Fix

Add `__init_subclass__` to both mixins, mirroring `PulseMixin`:

```python
class ManagedTimerMixin:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        mro = cls.__mro__
        if ManagedTimerMixin not in mro:
            return
        from textual.widget import Widget
        if Widget in mro:
            if mro.index(ManagedTimerMixin) > mro.index(Widget):
                raise TypeError(
                    f"{cls.__name__}: ManagedTimerMixin must appear before Widget in MRO"
                )
```

Apply the same pattern for `TooltipMixin`.

### Tests (3)

- `test_hyg5_5_managed_timer_mixin_mro_raises`
- `test_hyg5_5_tooltip_mixin_mro_raises`
- `test_hyg5_5_correct_mro_passes`

---

## HYG5-6..13 [MED]

### HYG5-6 — IL-motion-1 misses `has_class("reduced-motion")` and css_vars get-shape

Widen `_il_motion_1_violations()` in `test_invariants.py` to also flag:
- `self.has_class("reduced-motion")` outside the exempt files
- `self.app.get_css_variables().get("reduced-motion")` or similar css_vars get-shapes

### HYG5-7 — ILANSI-1 misses raw-string ANSI regex with double-quote delimiters

`TestILANSI1.test_no_esc_re_compile_outside_ansi_py` in `test_invariants.py` greps for the single-quoted source literal `r'\x1b\['`. `body_renderers/fallback.py:23` contains `re.compile(r"\x1b\[")` (double-quoted), which the grep misses because the text `r"\x1b\["` does not match the single-quoted pattern `r'\x1b\['`. Fix: normalise the AST walker to check `re.compile(...)` argument values regardless of quote style, by comparing the *compiled string value* (`\x1b[` after escape resolution) rather than the raw source text.

### HYG5-8 — HYG4-16 retire-date gate misses stub files without YYYY-MM-DD

`test_arc2_hygiene.py`'s `test_underscore_shims_retire_date_in_future` checks that retirement date is not in the past, but a stub file may omit the date entirely and pass. Strengthen: stub files with `# il-retired-shim` header must contain a `# Retire-by: YYYY-MM-DD` line.

### HYG5-9 — `_LAZY_MAP` includes `plan_panel_stub` key not in `__all__`

`widgets/__init__.py`: `_LAZY_MAP` has `"plan_panel_stub"` at line 160 but `__all__` does not include it. If the stub has no callers, drop the key from `_LAZY_MAP`. If it has callers, add to `__all__` with a deprecation comment.

### HYG5-10 — `nameplate.py` / `plan_panel.py` `on_unmount` swallow super-chain

`AssistantNameplate.on_unmount` and `PlanPanel.on_unmount` call mixin stop methods but never call `super().on_unmount()`. ILSUPER-CHAIN-1 will enforce this going forward; add the super-chain calls now.

### HYG5-11 — ILMSG-2 chokepoint regex `\._body\.set_microcopy\(` misses aliased calls

`TestILMSG2` in `test_invariants.py` uses a regex search. Replace with AST walk that resolves attribute chains: `x = self._body; x.set_microcopy(...)` must also be caught.

### HYG5-12 — `widgets/output_panel.py:269` double-stop on registered timer

`OutputPanel.on_unmount` explicitly stops a timer that `ManagedTimerMixin.on_unmount` already stops via the registry. Remove the explicit stop; leave only the mixin path.

### HYG5-13 — ILGUARD-1 auto-discovery misses lambdas with bound captures

Handled in HYG5-4 fix: extend `_gate_scope.py` to inspect `Lambda` nodes in deferred callback positions whose bodies reference `self.<method>`.

---

## HYG5-14..17 [LOW]

### HYG5-14 — ARC2-3 only flags `ImportFrom`

`TestNoCrossPackagePrivateImports` in `test_invariants.py` only walks `ast.ImportFrom` nodes. Add `ast.Import` handling: `import hermes_cli.tui.pkg.mod as m; m._thing()` is invisible. Walk `ast.Attribute` accesses on aliased import names.

### HYG5-15 — `widgets/_grapheme.py:61` ZWJ join successor set approximate

Update the `unicodedata.category` check at line 61 to the full Unicode 15.1 emoji-ZWJ-sequence successor classes: `{"Lo", "So", "Sm", "Mn", "Me", "Nd", "No", "Sk", "Sc", "Ps", "Pe", "Pi", "Pf", "Po"}` per UTS#51 §2.4.2 keycap and pictographic sequences.

### HYG5-16 — `_enclosing_func` AST walker returns first match, not innermost

`_enclosing_func` at `test_invariants.py:80` walks the AST top-down and returns the first `FunctionDef` containing the target. For nested functions this returns the outer, not innermost. Walk parent links bottom-up; return innermost.

### HYG5-17 — `widgets/__init__.py:74` eagerly imports `measure`

Line 74: `from hermes_cli.tui.perf import measure  # noqa: E402` — this is an unconditional module-level import. Move into `_LAZY_MAP` or remove if no internal consumers.

---

## ILSUPER-CHAIN-1 (shared with Spec 35)

**Gate location:** `test_invariants.py` (new `TestILSuperChain1` class).

**Scope:** Every class defined in `hermes_cli/tui/` that subclasses any of:
- `textual.widget.Widget`
- `textual.screen.Screen`
- `textual.screen.ModalScreen`
- `textual.app.App`

**Rule:** For each such class, if the class defines `on_mount` or `on_unmount`, the method body MUST contain a call expression where the receiver is `super()` and the attribute matches the lifecycle name (`on_mount` / `on_unmount`). The `getattr(super(), ...)` guard pattern also satisfies the gate.

**Exemption:** `# il-super-chain-1-exempt: <reason>` on the class or method. Reason must be non-empty; the gate rejects bare tags.

---

## Implementation order

1. `_worker_bodies()` helper + ILCFT-1 / ILEX-3 widening — foundation for HYG5-2/3 and SVC5-8/9/11.
2. ILSUPER-CHAIN-1 + HYG5-1 + HYG5-10 — single gate, four production sites (tools_overlay `on_mount`, nameplate `on_unmount`, plan_panel `on_unmount`, `_NowSection.on_unmount`).
3. ILGUARD-1 widening (`_gate_scope.py` + HYG5-4 + HYG5-13) + registry updates.
4. HYG5-5 (mixin MRO `__init_subclass__`).
5. HYG5-6..9, HYG5-11/12 in parallel.
6. HYG5-14..17 polish.

## Convergence criterion

All five widened gates (ILCFT-1, ILEX-3, ILGUARD-1, IL-motion-1, ILANSI-1) and ILSUPER-CHAIN-1 green. Future un-decorated worker bodies, deferred callbacks, lambda captures, double-quoted ANSI regex, and motion-check shapes all caught by gates without requiring spec-author memory.

This spec lands FIRST in the 32-37 batch so Specs 33/34/35 can rely on the widened gates.

---

## Files Changed

### New
- `tests/tui/test_hygiene_v.py` — all behavioral tests for HYG5-1..17 and ILSUPER-CHAIN-1

### Modified
| File | Changes |
|---|---|
| `tests/tui/test_invariants.py` | `_worker_bodies()` helper; ILCFT-1, ILEX-3, IL-motion-1, ILANSI-1, ILMSG-2, ARC2-3 widening; ILSUPER-CHAIN-1 new gate; `_enclosing_func` innermost fix |
| `tests/tui/test_is_mounted_sweep.py` | ILGUARD-1 test widening for deferred callback discovery |
| `tests/tui/_gate_scope.py` | Extend auto-discovery for `call_after_refresh`, `call_later`, `set_timer` deferred targets |
| `tests/tui/test_arc2_hygiene.py` | HYG5-8: strengthen `test_underscore_shims_retire_date_in_future` |
| `hermes_cli/tui/tools_overlay.py` | HYG5-1: `getattr` guard + `inspect.isawaitable` in `on_mount` |
| `hermes_cli/tui/overlays/config.py` | HYG5-2/3: `safe_call_from_thread` + top-level try/except in `_fetch_provider_models` |
| `hermes_cli/tui/managed_timer_mixin.py` | HYG5-5: `__init_subclass__` MRO check |
| `hermes_cli/tui/tooltip.py` | HYG5-5: `__init_subclass__` MRO check on `TooltipMixin` |
| `hermes_cli/tui/widgets/nameplate.py` | HYG5-10: `super().on_unmount()` in `AssistantNameplate.on_unmount` |
| `hermes_cli/tui/widgets/plan_panel.py` | HYG5-10: `super().on_unmount()` in `PlanPanel.on_unmount` and `_NowSection.on_unmount` |
| `hermes_cli/tui/widgets/__init__.py` | HYG5-9: drop `plan_panel_stub` from `_LAZY_MAP` (verify no callers first); HYG5-17: lazy-import `measure` |
| `hermes_cli/tui/widgets/output_panel.py` | HYG5-12: remove redundant explicit timer stop in `on_unmount` |
| `hermes_cli/tui/widgets/_grapheme.py` | HYG5-15: update ZWJ successor set to Unicode 15.1 |

---

## Test Plan

| Step | File | Tests | Focus |
|---|---|---|---|
| 1 `_worker_bodies` + ILCFT-1/ILEX-3 | `test_hygiene_v.py` | 4 | Helper yields both `@work` and `run_worker` bodies; ILCFT-1/ILEX-3 catch undecorated worker violations |
| 2 ILSUPER-CHAIN-1 + HYG5-1/10 | `test_hygiene_v.py` | 6 | Gate rejects bare super; getattr pattern passes; four production sites fixed (tools_overlay + nameplate + plan_panel + _NowSection) |
| 3 ILGUARD-1 + HYG5-4/13 | `test_hygiene_v.py` | 4 | Deferred callback discovery; lambda captures; ILGUARD-1 widens scope |
| 4 HYG5-5 MRO check | `test_hygiene_v.py` | 3 | ManagedTimerMixin + TooltipMixin MRO enforcement raises TypeError |
| 5 HYG5-6..9, 11/12 | `test_hygiene_v.py` | 6 | Gate widenings: motion check shapes, double-quoted ANSI, retire-date, LAZY_MAP, ILMSG-2 AST walk, double-stop removal |
| 6 HYG5-14..17 | `test_hygiene_v.py` | 4 | ARC2-3 bare Import walk, ZWJ successor set, _enclosing_func innermost, lazy measure |

**Total: 27 tests**

Named tests:
- Step 1: `test_worker_bodies_yields_both_kinds`, `test_worker_bodies_handles_lambda_target`, `test_hyg5_2_run_worker_caught_by_ilcft_1`, `test_hyg5_3_run_worker_caught_by_ilex_3`
- Step 2: `test_ilsuper_chain_1_gate_catches_bare_super`, `test_ilsuper_chain_1_exempt_tag_passes`, `test_hyg5_1_tools_overlay_on_mount_safe_super`, `test_hyg5_10_nameplate_on_unmount_super_chain`, `test_hyg5_10_plan_panel_on_unmount_super_chain`, `test_hyg5_10_nowsection_on_unmount_super_chain`
- Step 3: `test_hyg5_4_call_after_refresh_target_requires_is_mounted`, `test_hyg5_4_call_later_target_requires_is_mounted`, `test_hyg5_13_lambda_capture_caught_by_ilguard_1`, `test_ilguard_1_deferred_callback_discovery`
- Step 4: `test_hyg5_5_managed_timer_mixin_mro_raises`, `test_hyg5_5_tooltip_mixin_mro_raises`, `test_hyg5_5_correct_mro_passes`
- Step 5: `test_hyg5_6_has_class_reduced_motion_caught`, `test_hyg5_7_double_quote_ansi_raw_string_caught`, `test_hyg5_8_retire_stub_missing_date_caught`, `test_hyg5_9_lazy_map_plan_panel_stub_fixed`, `test_hyg5_11_ilmsg2_ast_walk`, `test_hyg5_12_output_panel_double_stop_removed`
- Step 6: `test_hyg5_14_arc2_3_bare_import_walk`, `test_hyg5_15_zwj_successor_set_updated`, `test_hyg5_16_enclosing_func_innermost`, `test_hyg5_17_measure_not_eager`

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| ILSUPER-CHAIN-1 fires on legitimate abstract bases | Medium | Blocks CI | `il-super-chain-1-exempt` tag + mandatory reason |
| `_iter_run_worker_callees` fails to resolve dynamic `run_worker` args | Medium | Gate misses real violations | Unresolvable sites without `# pragma: no-ilcft-resolve` are flagged at gate level |
| ZWJ successor set expansion breaks existing grapheme tests | Low | Test failure | Run `test_grapheme_*` tests in Step 6; revert if emoji segmentation regresses |
| `_gate_scope.py` deferred-callback discovery emits false positives | Low | Spurious ILGUARD-1 failures | Auto-discovered sites can be added to `_guarded_methods.py` with `# il-guard-1-verified` comment |
