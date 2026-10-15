# TUI Audit v3 — Hygiene / Widgets / Tests / Invariants slice

**Date:** 2026-05-14
**Scope:** `hermes_cli/tui/widgets/`, top-level files (`_ansi.py`, `ansi.py`, `_app_constants.py`, `app_constants.py`, `_app_utils.py`, `app_utils.py`, `_mixin_check.py`, `constants.py`, `__init__.py`, `messages.py`, `plan_types.py`, `agent_phase.py`, `emoji_registry.py`, `sub_agent_panel.py`, `tooltip.py`, `guardrail_signal.py`, `browse_minimap.py`, `_browse_types.py`, `resize_utils.py`, `fuzzy.py`), `types/`, and the matching test files in `tests/tui/`.
**Method:** Read-only AST + grep against the implemented audits-v1+v2 specs (06, 14, 15, 17, etc.). Hunts survivors of the prior 105 findings and regressions introduced by spec landings.

---

## HYG3-1 [HIGH] ILANSI-1 invariant gate points at the wrong canonical file (regression introduced by ARC2-16)
**Location:** `tests/tui/test_invariants.py:3982` and `:4047`.
**Problem:** `TestILANSI1._CANONICAL_FILE = "hermes_cli/tui/_ansi.py"`. ARC2-16 (Spec 14) renamed `_ansi.py → ansi.py`; `_ansi.py` is now a shim that just re-imports. The invariant excludes the shim from the scan but then flags the **real** canonical file (`ansi.py`) since it contains `re.compile(\x1b[...))` patterns and a `def strip_ansi(...)`. Running `pytest tests/tui/test_invariants.py::TestILANSI1` fails today:
```
AssertionError: ILANSI-1 violation — strip_ansi FunctionDef outside _ansi.py:
  hermes_cli/tui/ansi.py:34: def strip_ansi()
```
**Why it bites:** The gate is the only thing preventing rogue `_ANSI_RE` re-definitions; a broken-in-`main` gate is no gate at all. Any future ANSI regex copy-paste lands unimpeded.
**Fix sketch:** Set `_CANONICAL_FILE = "hermes_cli/tui/ansi.py"`. Also update the docstring (lines 3971-3972, 3974, 3979) and the `_PROJECT_ROOT` calc if it still walks to `_ansi.py`.
**Test sketch:** Add a one-liner `test_canonical_file_exists` that asserts `(_PROJECT_ROOT / _CANONICAL_FILE).exists()` — would have caught this regression. Then `pytest tests/tui/test_invariants.py::TestILANSI1` passes.

---

## HYG3-2 [HIGH] ARC2-3 cross-package private-import gate has a logic hole (top-level `widgets` parent)
**Location:** `tests/tui/test_invariants.py:4549-4557` (`_imported_subpkg`).
**Problem:** The gate returns `None` for any import path with `len(parts) <= 3`. So `from hermes_cli.tui.widgets import _strip_ansi` (parts `['hermes_cli','tui','widgets']`, len=3) is NOT classified as a sub-package import, and slips through. Survivors I found that the gate does not flag:
- `tool_blocks/__init__.py:69` — `from hermes_cli.tui.widgets import _strip_ansi`
- `tool_blocks/_block.py:21` — `from hermes_cli.tui.widgets import CopyableRichLog, _boost_layout_caches`
- `tool_blocks/_streaming.py:28` — `from hermes_cli.tui.widgets import ..., _strip_ansi`
- `services/theme.py:78` — `from hermes_cli.tui.widgets import _clear_hint_cache, ...`
- `services/context_menu.py:323,334` — `_CRL`, `_MP` aliases (private alias rebind in importer, but rebind here is on a public import; OK in spirit).
The gate also misses imports from **top-level tui files** (importer subpkg None) like `sub_agent_panel.py:18 from hermes_cli.tui.widgets.utils import _format_elapsed_compact` — `importer_subpkg is None` so the `and` short-circuits to "not a violation".
**Why it bites:** The ARC2-3 spec deliberately wanted "no cross-pkg private imports" — that's why it's the invariant. The current gate only fires when BOTH sides are 4+ part and both in `_SUB_PACKAGES`. The point of the renames in ARC2-13 (e.g. `_strip_ansi → strip_ansi`, `_format_elapsed_compact → format_elapsed_compact`) was that callers consume the public name. Callers still consume the private one.
**Fix sketch:** In `_imported_subpkg`, return a sentinel for the package-root case (`len(parts)==3 and parts[2] in _SUB_PACKAGES`), and treat top-level importer (`None`) as "any sub-package is foreign". Or restate the rule directly: if `mod` is `hermes_cli.tui.<sub>` or `hermes_cli.tui.<sub>.<anything>` and the imported name starts with `_`, and the importer file is not under `hermes_cli/tui/<sub>/`, flag it. Then audit the resulting offender list and either rename the private names public, add an `# il-arc-3-exempt: <reason>` tag, or update the import.
**Test sketch:** Add fixture-style test cases: synthetic mod paths `hermes_cli.tui.widgets` + name `_strip_ansi` should be a violation when importer is `tool_blocks/_block.py`. Land them as parametrized cases inside `TestNoCrossPackagePrivateImports`.

---

## HYG3-3 [HIGH] ILCFT-1 gate hard-codes 4 owner paths; widget files with bare `call_from_thread` are uncovered (THR2-3 survivor scope)
**Location:** `tests/tui/test_invariants.py:4426-4431`.
**Problem:** `_OWNER_PATHS = ["…/bash_service.py", "…/sessions.py", "…/overlays/_legacy.py", "…/emoji_registry.py"]`. Worker-bodied widget files with raw `self.app.call_from_thread(...)` calls escape the gate:
- `widgets/tte_widget.py:84,94` — inside `@work(thread=True) _run_animation`; line 84 has no try-wrapping at all.
- `widgets/prose.py:433` — guarded by `is_mounted` check (THR-6 fix landed) but still bare `call_from_thread`.
- `widgets/inline_media.py:275,436`, `widgets/media.py:186`, `widgets/code_blocks.py:367,376`, `widgets/status_bar.py:1275` — all `@work(thread=True)` bodies, all uncovered.
The spec for `safe_call_from_thread` (Spec 15 / EXC-V2) called it the "canonical boundary"; the gate is supposed to enforce that. Today it only enforces it inside 4 hand-picked files.
**Why it bites:** Same RuntimeError-on-shutdown bug class the helper exists to prevent. New widget-side worker bodies will keep getting written bare because the gate signals nothing. The hardcoded list is a process smell: it does not auto-grow with the codebase.
**Fix sketch:** Drop `_OWNER_PATHS` and scan the entire `hermes_cli/tui/` tree. Keep the `# il-cft-exempt:` escape hatch. Then either rewrite the widget call sites to use `safe_call_from_thread`, or wrap in try/except (already done at most sites).
**Test sketch:** After widening scope, add a regression test that asserts at least one violation existed at the time of widening and that all are now fixed/exempt (greenfield list snapshot).

---

## HYG3-4 [HIGH] `widgets/__init__.py` is still a god-package; ARC2-8 lazy-load test was never created
**Location:** `hermes_cli/tui/widgets/__init__.py:44-242`.
**Problem:** Spec 14 (ARC2-8) said to convert `widgets/__init__.py` into a PEP-562 `__getattr__`-driven lazy re-export shim, and to add `test_widgets_init_import_time_modules`. The split for `ImageBar` and `_stream_effect_cfg` did happen, but the lazy-import refactor did not — the file still eagerly imports `.utils`, `.renderers`, `.code_blocks`, `.inline_media`, `.prose`, `.message_panel`, `.thinking`, `.status_bar`, `.overlays`, `.media`, `.image_bar`, `._stream_effect`, `._events`, `.output_panel`, `.fps_counter`, `.tte_widget`, `.startup_banner`, `.turn_warning_banner`, `.nameplate`. The promised test does not exist (grep `test_widgets_init_import_time` → zero hits in `tests/tui/`).
**Why it bites:** Every `import hermes_cli.tui.widgets` (or anything that transitively imports it — basically all of TUI) pulls in PIL-dependent thumbnail, Mermaid code-block rendering, TTE machinery, etc. That was the original lazy-import motivation for ARC-11/12. Startup latency and `pytest` collection latency stay higher than designed; circular-import risk also stays elevated.
**Fix sketch:** Replace eager re-imports with module-level `__getattr__` that resolves on demand and caches into `sys.modules`. Add `__all__`. Land the missing `test_widgets_init_import_time_modules` test: snapshot `sys.modules` keys before/after `import hermes_cli.tui.widgets` and assert that heavy modules (`widgets.thumbnail` if present, `widgets.message_panel`, etc.) are NOT loaded.
**Test sketch:** Per spec 14 §ARC2-8 test stub.

---

## HYG3-5 [HIGH] `widgets/__init__.py` has no `__all__`, so ARC2-17 invariant is a no-op for the widgets package
**Location:** `tests/tui/test_arc2_hygiene.py:375-393`, `hermes_cli/tui/widgets/__init__.py`.
**Problem:** `test_no_private_names_in_all_exports` has an early skip: `if not hasattr(mod, "__all__"): continue`. `widgets` has no `__all__` (verified empirically: `hasattr(widgets, "__all__") == False`). Therefore the test passes silently while the module re-exports dozens of `_`-prefix names (`_strip_ansi`, `_clear_hint_cache`, `_boost_layout_caches`, `_apply_span_style`, etc.) into `hermes_cli.tui.widgets.*` — the exact thing ARC2-17 was supposed to prevent.
**Why it bites:** "Underscore = internal" is the only convention separating intentional API from accident; the gate normalised that convention but did not enforce on the package that needs it most.
**Fix sketch:** Add `__all__` to `widgets/__init__.py` listing only the public surface. Then the existing test enforces ARC2-17 on widgets too. Alternatively, change the test to fail closed when `__all__` is missing on any of the three named modules.
**Test sketch:** Flip the missing-`__all__` branch from `continue` to `pytest.fail(f"{mod_name} has no __all__ — ARC2-17 ungated")`.

---

## HYG3-6 [HIGH] `TTEWidget._run_animation` worker bypasses `safe_call_from_thread` despite ILCFT being on the books
**Location:** `hermes_cli/tui/widgets/tte_widget.py:84,94`.
**Problem:** Lines 80-84 (inside `@work(thread=True, exclusive=True)`):
```python
for frame in iter_frames(...):
    if not self.is_mounted:
        return
    rich_text = Text.from_ansi(frame)
    self.app.call_from_thread(self._update_frame, rich_text)   # ← bare
```
The `is_mounted` check is racy against `self.app` access (`self.app` raises `NoActiveAppError` once teardown clears the App). Line 94 inside the `finally` block has a try-wrap, but L84 does not. Same hazard class fixed for `emoji_registry._start_animation` in THR2-2.
**Why it bites:** Tearing down the TUI mid-TTE (e.g. user `:quit` during startup banner) leaks an unhandled `NoActiveAppError`/`RuntimeError` on the worker thread; surfaces as a logged exception trace.
**Fix sketch:** Replace with `from hermes_cli.tui.services._thread_utils import safe_call_from_thread; safe_call_from_thread(self.app, self._update_frame, rich_text)`. Note that `self.app` is itself a property that may raise; capture it once at function entry (`app = self.app` inside the try wrapping the worker body) and pass the captured ref.
**Test sketch:** Patch `self._update_frame` with a sentinel; flip `is_mounted=True` once, drive one iteration of `_run_animation.__wrapped__`, then set `self.is_mounted=False` and assert no exception propagates when `iter_frames` yields another frame.

---

## HYG3-7 [MED] `ThinkingWidget._do_hide` / `_clear_reserve_fallback` timers not registered with ManagedTimerMixin
**Location:** `hermes_cli/tui/widgets/thinking.py:833,867`.
**Problem:** `ThinkingWidget(ManagedTimerMixin, Widget)` does use `_register_timer(self.set_interval(...))` at line 821 for the main tick, but two follow-up timers are scheduled bare:
```python
self.set_timer(0.15, self._do_hide)                                # L833 — unregistered
self._reserve_fallback_timer = self.set_timer(2.0, ...)            # L867 — assigned but not _register_timer'd
```
`_do_hide` has an `is_attached` guard (line 836) — same anti-pattern that Spec 06 / THR-13 explicitly down-rated in favour of `is_mounted`. `_clear_reserve_fallback` (L869) has **no** guard at all — if widget unmounts within the 2-second fallback window, `self.has_class(...)` and `self.clear_reserve()` run on an unmounted widget.
**Why it bites:** Late-firing `_do_hide` mutates DOM during teardown; `_clear_reserve_fallback` can raise. Both are precisely what `ManagedTimerMixin._stop_all_managed()` is for.
**Fix sketch:** Wrap both `set_timer` calls in `self._register_timer(...)`; switch `_do_hide`'s `is_attached` check to `is_mounted`; add a matching `if not self.is_mounted: return` to `_clear_reserve_fallback`.
**Test sketch:** Spec 06 `_guarded_methods.py` style — register `_clear_reserve_fallback` and assert first statement is `if not self.is_mounted: return`. Plus a runtime: schedule both timers, await widget.remove(), assert no exception.

---

## HYG3-8 [MED] `SubAgentPanel.set_result_summary = set_result_summary_v4` class-attr alias is fragile
**Location:** `hermes_cli/tui/sub_agent_panel.py:288`.
**Problem:** At class scope:
```python
set_result_summary = set_result_summary_v4
```
This binds `set_result_summary` to the *function object* `set_result_summary_v4` at class creation. If a subclass (test stub or otherwise) overrides `set_result_summary_v4`, callers that go through `set_result_summary` still hit the parent's original. Same goes for monkeypatch in tests.
**Why it bites:** Surprise dispatch divergence between the two "same" entry points. The existing comment `feedback_staticmethod_class_attr` in MEMORY.md flags this class of bug.
**Fix sketch:** Replace the alias with a one-line dispatcher:
```python
def set_result_summary(self, summary): return self.set_result_summary_v4(summary)
```
This pays one extra Python frame for correctness under override.
**Test sketch:** Subclass `SubAgentPanel`, override `set_result_summary_v4`, call `set_result_summary`, assert the override fires.

---

## HYG3-9 [MED] `SubAgentHeader` bare `except Exception` blocks lack `il-ex-1-exempt` tags (ILEX-3 drift)
**Location:** `hermes_cli/tui/sub_agent_panel.py:66-67, 78-79`.
**Problem:** Two `except Exception` blocks log via `_log.debug(..., exc_info=True)` then continue with a fallback. They do not carry the `# il-ex-1-exempt: <reason>` (or `il-ex-1-route`/`-swallow` per EXC2-11) tag that ILEX-3 / the discipline calls for. EXC-V2 hardened the rule that every `except` must either re-raise, log with `exc_info=True`, **and** carry a rationale tag, or have a tag explaining why. The log-only variant without a tag is ambiguous under spec 19 (EXC2-9, EXC2-11).
**Why it bites:** Review-signal dilution. The grep for `except Exception` is the audit's main probe — every untagged one consumes attention.
**Fix sketch:** Add `# il-ex-1-route: css-var probe falls back to hex literal` (line 66) and `# il-ex-1-route: app.size unavailable pre-mount; fall back to 80` (line 78).
**Test sketch:** Audit-only — add lines to ILEX-3 AST gate's source-file rotation.

---

## HYG3-10 [MED] `widgets/code_blocks.py` mermaid fallback calls `_on_mermaid_rendered` on an explicitly-unmounted widget
**Location:** `hermes_cli/tui/widgets/code_blocks.py:360-371`.
**Problem:**
```python
try:
    mounted = bool(self.is_mounted)
except Exception:
    mounted = False
if not mounted:
    rendered = render_mermaid(code)
    try:
        self.app.call_from_thread(self._on_mermaid_rendered, rendered)
    except Exception:
        ...
        self._on_mermaid_rendered(rendered)   # ← direct call on unmounted widget
    return
```
The fallback line `self._on_mermaid_rendered(rendered)` is the path taken when `self.app` access raises (NoActiveAppError) — but the branch entered specifically because `mounted=False`. `_on_mermaid_rendered` mounts/updates a sibling InlineImage; doing that on an unmounted host crashes.
**Why it bites:** Mermaid hot-path during shutdown produces a noisy stack trace.
**Fix sketch:** In the `not mounted` branch, drop the work entirely (`return` after stripping the call). The point of the branch is "host is gone; nothing to render to". Same for L376-379.
**Test sketch:** Stub widget with `is_mounted=False`; call `_render_mermaid_async`; assert no `_on_mermaid_rendered` invocation.

---

## HYG3-11 [MED] `TooltipMixin` class-attribute mutable defaults shared across instances (latent)
**Location:** `hermes_cli/tui/tooltip.py:49-52`.
**Problem:**
```python
class TooltipMixin:
    _tooltip_text: str = ""
    _tooltip_timer: Any = None
    _tooltip_widget: "Tooltip | None" = None
```
These are class-scoped. Until an instance assigns `self._tooltip_timer = ...`, *all* instances share the class attribute. This is fine for `None`/`""` immutables, but it makes `_show_tooltip`'s pre-check `if self._tooltip_widget is not None and self._tooltip_widget.is_mounted` ambiguous on first hover: it reads the class attribute (None) on the first instance, but if a subclass sets a class-level default by accident, all instances inherit it.
**Why it bites:** Mostly latent today (the assignments are all to `None`/`""`). But if anyone ever sets `_tooltip_text` as a class attribute (which the docstring even encourages: `class MyWidget: _tooltip_text = "..."`), the `if not self._tooltip_text: return` early-out in `on_mouse_enter` reads from the class — and that's deliberate. Mixing that with the timer/widget fields, which want per-instance, encourages confusion.
**Fix sketch:** Move the timer/widget fields out of class scope into an explicit `__init_subclass__` or per-instance init. Keep `_tooltip_text` as a documented class-level configuration knob, but distinguish it from the runtime-state fields.
**Test sketch:** Two `TooltipMixin` instances; mount one, mock its `_tooltip_widget`; verify the other instance's `_tooltip_widget` is still None (i.e. not shared).

---

## HYG3-12 [MED] `_browse_types.py` keeps its underscore prefix while siblings were renamed (ARC2-16 survivor)
**Location:** `hermes_cli/tui/_browse_types.py`, imported by `hermes_cli/tui/browse_minimap.py:17` and `app.py`.
**Problem:** ARC2-16 picked the convention "drop `_`-prefix on package-level module filenames" and renamed `_app_constants.py → app_constants.py`, `_app_utils.py → app_utils.py`, `_ansi.py → ansi.py`. `_browse_types.py` is in the same role (cross-module shared types/constants imported by sibling files), but kept its underscore. So did `_color_utils.py`, `_env.py`, `_banner_data_cache.py`, `_banner_geo_cache.py`, `_tte_cache.py`. The convention is not uniformly applied.
**Why it bites:** Spec 14 ARC2-20 listed "Pick a per-codebase convention" but ended up half-applied. New files now have no clear rule.
**Fix sketch:** Either rename these too (and add shims if anything outside `hermes_cli/tui/` imports them) or document the carve-out: "package-API-internal types modules keep `_`-prefix; package-state/constants modules drop it". I suggest renaming because `_browse_types`, `_color_utils`, `_env` are all imported across sub-packages.
**Test sketch:** Add to `test_underscore_module_filenames_renamed` (currently checks only the three renamed ones) — either expand to cover the survivors or codify them as exempt.

---

## HYG3-13 [MED] `inline_media._load_strips` worker `call_from_thread` is `try/except Exception` not `safe_call_from_thread`
**Location:** `hermes_cli/tui/widgets/inline_media.py:436-438`.
**Problem:**
```python
@work(thread=True)
def _load_strips(self) -> None:
    try:
        ...
        self.app.call_from_thread(self._apply_strips, strips)
    except Exception:
        _log.exception("inline_media._load_strips: image load failed")
```
This satisfies ILCFT-1's "in_try" check (so the gate passes), but the try also covers `_load_image`/`render_halfblock` so a render exception is silently logged at .exception level. THR-5 fix added the `is_mounted` guard inside `_apply_strips` (good) — but the worker side still mixes "PIL failed" and "marshal raised on shutdown" into the same handler. The canonical `safe_call_from_thread` helper exists for exactly this distinction.
**Why it bites:** Diagnostics get muddled (every shutdown logs ".exception"). Same for `widgets/status_bar.py:1272-1277` and `widgets/code_blocks.py:367-369`.
**Fix sketch:** Split: keep render exceptions in the inner `try/except Exception`, route `call_from_thread` through `safe_call_from_thread(self.app, self._apply_strips, strips)`. After widening ILCFT-1's scope (HYG3-3), this lands as a sweep.
**Test sketch:** Mock `_load_image` to raise; assert `_log.exception` fires once with PIL traceback (not RuntimeError). Mock `_load_image` to succeed but app teardown afterwards; assert silent drop.

---

## HYG3-14 [LOW] `_mixin_check.assert_mixin_order` silently skips when only one expected mixin is in MRO
**Location:** `hermes_cli/tui/_mixin_check.py:36-45`.
**Problem:** `expected_found = [n for n in expected_names if n in positions]` — if only one name is present, `ordered_found` is a one-element list and `ordered_found != expected_found` is always false (both have the same single element). The docstring promises "At least two present names are required for a meaningful ordering check" but the function does not enforce that minimum — it silently passes. A typo in the second mixin name therefore passes silently.
**Why it bites:** If a `ToolPanel` rename drops `_ToolPanelActionsMixin` from the MRO by accident, `assert_mixin_order` no longer catches it.
**Fix sketch:** After computing `expected_found`, if `len(expected_found) < 2`, raise `TypeError(f"assert_mixin_order: only {expected_found} present in {cls.__name__}.__mro__ — need ≥2 of {expected_names!r}")`. Then audit callers for any that legitimately expect single-mixin gates.
**Test sketch:** `assert_mixin_order(SomeClass, "ExistingMixin", "TypoedMixin")` should raise (currently passes).

---

## HYG3-15 [LOW] `EmojiRegistry.load()` cache-key uses pre-normalisation `cell_w=2, cell_h=1` then writes under the post-normalisation key
**Location:** `hermes_cli/tui/emoji_registry.py:213-217` vs `230-233`.
**Problem:** First-time read uses `cache_name = f"{key}_{cell_w}x{cell_h}_{cpw}x{cph}.png"` with the **default** `cell_w=2, cell_h=1` (lines 198-199). Cache write uses the **actual** post-normalisation `_cw2, _ch2`. So the cache file written on first load is at the right key, but the next-startup *read* always misses for any emoji where `(cell_w, cell_h) != (2, 1)` — it looks up `key_2x1_…` while the file is `key_3x1_…`.
**Why it bites:** Permanent cache miss for any emoji whose actual cell dims aren't the default. PIL re-decode each startup; the disk cache is wasted.
**Fix sketch:** Pre-probe: read all `cache_dir/{key}_*x*_{cpw}x{cph}.png` to find any matching file, then load it and infer dims from pixel size (the inference at line 222-224 already exists). Or: drop the pre-normalisation read entirely and always normalise once, then cache.
**Test sketch:** Stage a `~/.hermes/emojis/foo.png` that normalises to 3×1; run `EmojiRegistry.load()` twice; on the second run, assert `normalize_emoji` is NOT called.

---

## HYG3-16 [LOW] `widgets/__init__.py:170-178` re-exports overlay aliases on the way OUT (ARC2-15 reverse)
**Location:** `hermes_cli/tui/widgets/__init__.py:170-178`.
**Problem:** ARC2-15's fix said "move `from hermes_cli.tui.overlays._aliases import ...` OUT of `widgets/__init__.py`". That happened. But the same names (`ApprovalWidget`, `ClarifyWidget`, etc.) are now re-imported from `hermes_cli.tui.overlays` and re-exported through `widgets`. So `from hermes_cli.tui.widgets import ApprovalWidget` still works — meaning the "wrong direction" of `widgets` knowing about `overlays` is preserved, just one level of indirection deeper.
**Why it bites:** The original goal (decouple widget layer from overlay layer) is undone. A consumer importing `widgets.ApprovalWidget` still pulls overlays in transitively.
**Fix sketch:** Remove the re-exports outright; let callers `from hermes_cli.tui.overlays import ApprovalWidget`. Greps `from hermes_cli.tui.widgets import ApprovalWidget|ClarifyWidget|...` to find callers; they live in `app.py` only per my grep.
**Test sketch:** AST: `widgets/__init__.py` contains no `from hermes_cli.tui.overlays import` statement at module level.

---

## HYG3-17 [LOW] `widgets/_grapheme.py` ZWJ joiner loop double-increments past the joined codepoint (incorrect cluster boundary)
**Location:** `hermes_cli/tui/widgets/_grapheme.py:53-57`.
**Problem:**
```python
while i < n:
    nc = cps[i]
    ...
    if (zwj or vs or skin-tone or Mn):
        i += 1
        if ncp == 0x200D and i < n:
            i += 1     # ← consumes the next codepoint without checking category
    else:
        break
```
For `"a" + ZWJ + "b" + "c"`, after the base `a`, the inner loop sees ZWJ → consumes ZWJ (i+=1) and then unconditionally consumes `b` (i+=1). Next outer iteration starts at `c`. The result is 2 graphemes (`a-ZWJ-b`, `c`) — which happens to be correct for emoji ZWJ sequences, but the code does not verify the consumed codepoint is a valid join target (e.g. another emoji base or modifier). For non-emoji bases, it merges two unrelated graphemes.
**Why it bites:** Edge cases like `:wave:‍:fire:` parse — but `a‍b` (random ASCII + ZWJ) also collapses to 1 cluster, which is wrong per UAX-29.
**Fix sketch:** After consuming ZWJ, check `category(cps[i])` — if it's not Lo/So/Sm (letter-other / symbol-other / symbol-math), break instead of consuming. The function is only ever called on emoji-bearing suffixes per its callers, but the implementation should be robust to non-emoji inputs.
**Test sketch:** `suffix_grapheme_count("a‍b") == 2` (currently returns 1).

---

## HYG3-18 [LOW] `_BROWSE_TYPE_GLYPH["code_block"] = "‹›"` is 2 cells, not 1 — minimap row miscounts column
**Location:** `hermes_cli/tui/_browse_types.py:30`.
**Problem:** Comment at line 28 says "Status-bar glyph per anchor type (single-width Unicode)" but `"‹›"` is two characters (U+2039 + U+203A). Both are single-cell but the string is 2 cells wide. The narrow table at L41 has the right single-cell version (`"‹"`). If anything renders the full-width table to the 1-column minimap, layout breaks.
**Why it bites:** Latent — current minimap implementation uses `_BROWSE_TYPE_GLYPH_NARROW`. But the constant's wide variant violates its own documented contract; a future caller importing the wide table for the minimap would mis-render.
**Fix sketch:** Either widen the comment to say "single-cell OR fixed double-glyph for code_block" or split into two clearly-named constants. Recommended: rename `_BROWSE_TYPE_GLYPH` → `_BROWSE_TYPE_GLYPH_WIDE` and drop the misleading comment.
**Test sketch:** Assert every value in `_BROWSE_TYPE_GLYPH_NARROW` is exactly 1 character (`len(g) == 1`).

---

## HYG3-19 [LOW] `StatusBar.watch(app, ...)` × 14 callbacks: WID2-12 was downgraded to "verify and document" — never documented
**Location:** `hermes_cli/tui/widgets/status_bar.py:677-698`.
**Problem:** Spec 17 (§WID2-12) said "verify Textual auto-unwatches on unmount (it currently does); document. If not, add cleanup." There's no document of this in the file (no `# Textual auto-unwatches on widget unmount per ...`), and `on_unmount` (L712-714) stops timers but not watchers. If a future Textual major bump removes auto-unwatch, every one of these 14 watchers leaks.
**Why it bites:** Quiet contract dependency on Textual internals. A future audit will re-discover this exact issue.
**Fix sketch:** Add a comment block above the `self.watch(...)` cluster: `# Textual 8.x auto-unwatches on widget unmount; if upstream changes, add explicit cleanup in on_unmount.` Optional: helper `_track_watch(target, attr, cb)` that records the watcher in a list and stops it on unmount — defense in depth at ~10 LOC.
**Test sketch:** None directly; covered by the documentation.

---

## HYG3-20 [LOW] `test_arc2_hygiene.test_v2_layout_no_bare_except` matches "_log." anywhere in 800-char window — false positives
**Location:** `tests/tui/test_arc2_hygiene.py:29-37`.
**Problem:** The assertion `assert "_log." in block` searches an 800-char window after the `plan_panel_stub` import. The block contains many `_log.` calls unrelated to the except block (e.g. preceding/following log lines). A bare `except: pass` with no logging can pass the test as long as *any* `_log.` call appears within 800 chars.
**Why it bites:** ARC2-1's narrow intent was "the v2 layout's plan_panel_stub import error path logs and does not silently swallow". The test does not check the right except handler — it checks "_log appears within window". Regression-resistance is poor.
**Fix sketch:** Use AST: locate the `Try` node whose body contains the `plan_panel_stub` ImportFrom; assert every `ExceptHandler.body` either re-raises or contains a `_log.<level>` call.
**Test sketch:** Adversarial: stick a bare `except: pass` in the v2 import block (locally, not committed). The current test passes; the proposed AST version fails.

---

## Coverage note

This pass covered the slice as scoped: `hermes_cli/tui/widgets/` (28 files), the 10 top-level modules in scope, `types/`, and the matching `tests/tui/` test files. I read the v2 audit + Spec 14 + Spec 06 (per instructions) and cross-referenced their landings against the current source.

Findings split: **6 HIGH · 7 MED · 7 LOW = 20 findings**.

Two HIGH findings are **regressions** introduced by Spec 14:
- HYG3-1 (ILANSI-1 `_CANONICAL_FILE` not updated for the `_ansi.py → ansi.py` rename — fails in `main` today).
- HYG3-4 / HYG3-5 (ARC2-8 / ARC2-17 specs landed without their invariant gates — widgets `__all__` missing entirely; lazy-import test never created).

Two HIGH findings are **gate scope errors** that allow the audited bugs to persist undetected:
- HYG3-2 (ARC2-3 cross-pkg gate logic-holes for `len(parts)==3` modules and for top-level importers).
- HYG3-3 (ILCFT-1 hard-coded to 4 owner files; misses every widget worker).

The remaining findings are mostly carve-outs in the implemented specs (HYG3-7..10 lifecycle), latent class-attr / alias / cache-key bugs (HYG3-8, HYG3-11, HYG3-15, HYG3-17), and gate-quality LOWs (HYG3-14, HYG3-20).

What I did **not** chase further in this slice (deferred / out-of-scope):
- `widgets/message_panel.py`, `widgets/overlays.py`, `widgets/renderers.py`, `widgets/output_panel.py` deeper internals (they are large; would benefit from a follow-up streaming-pipeline-focused pass since they overlap STR2-*).
- The `services/` overlays paths that other slices cover.
- `widgets/anim_config_panel.py` (33 KB; touches anim_engines / anim_config; better paired with a skin/animation v3 slice).
