# v5 Hygiene/widgets audit — survivors after Spec 31 HYG4 + f8a92cb02/28028b57b restoration

**Date:** 2026-05-15
**Repo:** `/home/xush/.hermes/hermes-agent` @ `28028b57b` (`feat/textual-migration`)
**Method:** Read-only AST + grep against v4 HYG4-1..17 landings, the f8a92cb02 (Spec 31 regression restoration) + 28028b57b (super-chain guard / TooltipMixin reconcile). Hunts NEW survivors.

**Counts:** HIGH=5, MED=8, LOW=4 = 17 findings

**v4 status (before audit):** HYG4-1 ✓ resolved, HYG4-2 ✓ widened tui-wide via `_collect_scoped_files`, HYG4-3 ✓ `in_try` exemption removed, HYG4-4 ✓ TestILGUARD1Discovery added, HYG4-5 ✓ `_force_width_ready_fallback` registered + ILGUARD entry, HYG4-6 ✓ `_LAZY_MAP` cleaned, HYG4-7..9 ✓ TooltipMixin.on_unmount + bare cft sites migrated, HYG4-10 ✓ Mn/Me dropped, HYG4-12 ✓ ImageBar.on_unmount added, HYG4-15 ✓ symmetric exemption, HYG4-16 ✓ test_underscore_shims_retire_date, HYG4-17 ✓ clear_hint_cache lazy.

---

## Findings

### HYG5-1 [HIGH] `tools_overlay.py:420` bare `super().on_mount()` survived the 28028b57b "super-chain guard" fix
**Problem:** Commit 28028b57b's message claims ToolsScreen on_mount was hardened along with TooltipMixin/PulseMixin/ModalOverlayMixin. Only `on_unmount` was actually fixed at L455 (getattr-guarded). `on_mount` at L418-422 still has `result = super().on_mount()` unguarded. `ToolsScreen(Screen)` — verified `Screen` and `Widget` do not define `on_mount` as a method (`python -c "from textual.screen import Screen; hasattr(Screen,'on_mount')"` → False). On any opening of /tools when no other on_mount-providing mixin is in MRO, this should raise `AttributeError: 'super' object has no attribute 'on_mount'` — same class of bug the commit explicitly fixed.
**Why it bites:** Crash on /tools open. The fact that `asyncio.iscoroutine(result)` even wraps it suggests the original author expected an optional method — but `super().on_mount()` itself raises before the wrap. Either the bug is dormant because some pytest-time monkeypatch supplies on_mount, OR /tools is broken at runtime today. Either way, the commit's stated invariant is broken.
**Fix sketch:**
```python
async def on_mount(self) -> None:
    parent_fn = getattr(super(), "on_mount", None)
    if callable(parent_fn):
        result = parent_fn()
        if asyncio.iscoroutine(result):
            await result
    self._term_w = self.app.size.width
    ...
```
**Test sketch:** Mount ToolsScreen via `App.push_screen`; assert no AttributeError. Add an AST gate that flags `super().on_mount()` / `super().on_unmount()` outside files containing `class .*Mixin` (i.e. only mixin definitions may unconditionally chain because they explicitly carry the contract).

---

### HYG5-2 [HIGH] ILCFT-1 narrow gate misses `run_worker(thread=True)` worker bodies — `overlays/config.py:498,501` are bare
**Problem:** `tests/tui/test_invariants.py:4443-4500` (`TestILCFT1Gate`) scans for `@work(thread=True)` decorator only. `hermes_cli/tui/overlays/config.py:489-501` defines `_fetch_provider_models` — not decorated, but invoked via `self.run_worker(lambda: self._fetch_provider_models(_p, _m), name=..., thread=True)` at L427-431. The function explicitly documents in its docstring "MUST be called via run_worker(thread=True)". Its two `self.app.call_from_thread(...)` calls at L498/501 are bare (no try/except, no `safe_call_from_thread`, no `il-cft-exempt` tag) yet the gate is silent. Survivors: every `run_worker(...)`-style thread invocation.
**Why it bites:** Identical race surface to `@work(thread=True)` workers. On shutdown or overlay-dismiss mid-fetch, `call_from_thread` raises `NoActiveAppError` and the worker exception is unhandled (because `_fetch_provider_models` returns on exception via L495's `except`, but `call_from_thread` is AFTER that — failures from L498/501 propagate). The widened test (TestILCFT1GateWidened) is hand-curated to 4 files (sessions/app/media/session_manager) and doesn't reach overlays/.
**Fix sketch:** Widen `TestILCFT1Gate._check_file` to also flag bare `call_from_thread` whose enclosing function is referenced by `run_worker(..., thread=True)` somewhere in the same module. Simpler: drop the `@work(thread=True)`-decorator gate entirely and use the SVC3-2 widened pattern, but with `_collect_scoped_files(_has_call_from_thread)` instead of the hand-curated `_SCOPED_FILES` frozenset. Tag the 2 sites with `il-cft-exempt` after replacing with `safe_call_from_thread(self.app, ...)`.
**Test sketch:** Add the 2 config.py sites to the synthetic test corpus; gate should fire pre-fix and pass post-fix.

---

### HYG5-3 [HIGH] ILEX-3 worker exception gate misses `run_worker(thread=True)` bodies — symmetric blind spot to HYG5-2
**Problem:** `tests/tui/test_invariants.py:3563` `TestILEX3Gate` walks `@work(thread=True)`-decorated FunctionDef bodies for a top-level Try. `run_worker`-invoked workers are exempt. Repository has 6+ such invocations: `sdf_morph.py:269 (_bake_worker)`, `io_boundary.py:228`, `response_flow.py:2165 (_render_worker)`, `app.py:1088 (lambda)`, `services/commands.py:802 (_save_title_fn)`, plus `overlays/config.py:427-431`. Each runs on a thread; an uncaught exception kills the worker silently and Textual's Worker.exception field carries no log.
**Why it bites:** EXC-V2's invariant "every worker body has a top-level try with logging or re-raise" is enforced only for `@work` decorators. The unenforced subset includes the actively-used `run_worker(thread=True)` pattern. Same bug class as Spec 13/15.
**Fix sketch:** Extend the AST gate: in addition to `@work(thread=True)` decorator detection, collect all FunctionDefs whose name appears as the target of `self.run_worker(target, ..., thread=True)` or `app.run_worker(target, ..., thread=True)`. For lambdas passed directly to `run_worker`, require either an inline try (rare/awkward) or a wrapper function — add an `il-w1-exempt: <reason>` tag option on the `run_worker` call line.
**Test sketch:** Synthetic: `def f(self): self.app.crash()` invoked via `run_worker(self.f, thread=True)` — gate should flag absence of top-level try.

---

### HYG5-4 [HIGH] ILGUARD-1 auto-discovery (TestILGUARD1Discovery) misses `call_after_refresh(self.method)` callbacks
**Problem:** `tests/tui/test_is_mounted_sweep.py:323` filters callbacks by `attr_or_name not in {"set_timer", "set_interval"}` — explicitly excluding `call_after_refresh`. But `_gate_scope._has_timer_callbacks` (lines 41-68) INCLUDES `call_after_refresh` as a callback-style scheduler. The two are inconsistent: the file-scope predicate matches, then the per-call discovery skips. Concrete survivors with `self.method` callbacks that touch DOM:
- `widgets/renderers.py:138 (_capture_width), 158/387/402 (_do_reflow)` — `self.refresh()` post-unmount race.
- `widgets/code_blocks.py:233/257 (_render_all_buffered), 330 (_finalize_syntax)` — mutates `Syntax` object on unmounted widget.
- `widgets/message_panel.py:194/214/244 (self.refresh, layout=True)`, `448 (_flush_child_buffer)`.
- `widgets/output_panel.py:322 (scroll_end), 663 (scroll_end)`.
- `widgets/overlays.py:752 (_update_selection)`.
- `overlays/config.py:234 (_focus_active_tab)`.
None of these methods carry an `if not self.is_mounted: return` first-statement guard, none are in `GUARDED_METHODS`. The deferred callback fires in the next event-loop pass — guarantee of "still mounted" is lifecycle-coupled, not absolute.
**Why it bites:** TAUD-2 class of bug. call_after_refresh is Textual's deferred-update primitive and is the closest analog to `set_timer(0, cb)` in semantics. Same race surface — invisible to ILGUARD-1.
**Fix sketch:** In `_collect_timer_callbacks` (L290), broaden the `attr_or_name in {"set_timer", "set_interval"}` test to also include `"call_after_refresh"`. Adjust callback-index handling (`call_after_refresh`'s callback is the 1st positional arg, not the 2nd). Then add `is_mounted` guards or registry entries for the discovered methods (probably ~10).
**Test sketch:** Synthetic class with `def on_mount(self): self.call_after_refresh(self._do_x)` where `_do_x` lacks guard — gate fires. Currently passes.

---

### HYG5-5 [HIGH] ManagedTimerMixin lacks `__init_subclass__` MRO check; assert_mixin_order coverage is only 2 callsites
**Problem:** `hermes_cli/tui/managed_timer_mixin.py` has no `__init_subclass__` self-check (PulseMixin DOES, at animation.py:454-477). 4 classes inherit ManagedTimerMixin: `LiveLineWidget`, `OutputPanel`, `ThinkingWidget`, `StreamingToolBlock`. If a refactor reorders `(ManagedTimerMixin, Widget)` → `(Widget, ManagedTimerMixin)`, `super().on_unmount()` in the subclass calls `Widget.on_unmount` first (which doesn't exist) and `ManagedTimerMixin.on_unmount` is never reached — silent timer leak. Same risk for TooltipMixin (no __init_subclass__).
**Why it bites:** The whole point of these mixins is lifecycle safety. The single PulseMixin warning model is good; replicating it for the other two would catch every future MRO inversion. The `assert_mixin_order` helper exists but is invoked at only 2 sites (`tool_panel/_core.py`, `input/widget.py`); the ~5 ManagedTimerMixin + ~6 TooltipMixin host classes have no order guard.
**Fix sketch:** Add `__init_subclass__` to ManagedTimerMixin and TooltipMixin mirroring PulseMixin's pattern: warn if `Widget` appears in MRO before the mixin. Optionally promote to TypeError (Pulse uses `warnings.warn(stacklevel=2)` — keep consistent). Alternatively: add `assert_mixin_order(cls, "ManagedTimerMixin", "Widget")` at module-level after each of the 4 host classes.
**Test sketch:** Synthetic class `Bad(Widget, ManagedTimerMixin)` — assert `warnings.warn` is issued (or TypeError raised).

---

### HYG5-6 [MED] IL-motion-1 gate misses `getattr(self.app, "has_class", ...)("reduced-motion")` and `css_vars.get("reduced-motion", ...)` checks
**Problem:** `tests/tui/test_invariants.py:5226` only catches direct `.has_class("reduced-motion")` Attribute calls. Survivors:
- `widgets/status_bar.py:469` — `getattr(self.app, "has_class", lambda *a: False)("reduced-motion")`. The AST is `Call(func=Call(func=Name("getattr")), args=["reduced-motion"])` — `func` is a Call node, not Attribute, so the gate skips.
- `execute_code_block.py:147,224` and `write_file_block.py:98` — `css_vars.get("reduced-motion", "0") not in ("0", "", None)`. Dict-lookup pattern entirely outside the gate's vocabulary.
**Why it bites:** SPEC-MOT-CONSUMERS' MOT-2..5 invariant "consumers must go through `should_animate_widget()` or `MotionService`" is partially circumvented. Each survivor is a parallel implementation path; future maintainers copy them.
**Fix sketch:** Widen the gate: scan any string literal `"reduced-motion"` that appears as argument to `.get(...)`, `.has_class(...)`, `Call(getattr(_, "has_class", ...))`, `in self.classes`, or `Call(Subscript(...))`. Or stricter: ban the literal `"reduced-motion"` outside `services/motion.py` + `hermes.tcss` + `commands.py` entirely, with `il-motion-1-exempt` tag for legitimate display-only sites.
**Test sketch:** Add the 4 survivor sites to a parametrised gate test that expects each to either route through `should_animate_widget` or carry an exempt tag.

---

### HYG5-7 [MED] ILANSI-1 misses raw-string ANSI regex — `body_renderers/fallback.py:23` survives
**Problem:** `tests/tui/test_invariants.py:4004` uses `ast.literal_eval(node.args[0])` then `pattern.startswith("\x1b[")`. Raw strings: `ast.literal_eval('r"\\x1b\\["')` returns the literal characters `\x1b\[` (backslash-x-1-b), NOT the ESC byte. `pattern.startswith("\x1b[")` → False because the first char is `\\` (backslash). Verified:
```
>>> ast.literal_eval('r"\\x1b\\["').startswith("\x1b[")
False
```
`hermes_cli/tui/body_renderers/fallback.py:23` — `_ANSI_SEQ_RE = re.compile(r"\x1b\[")`. This is a raw string; the canonical home is `ansi.py`. Gate is silent.
**Why it bites:** ILANSI-1's stated invariant "ANSI-stripping regexes live exclusively in ansi.py" is violated. Future copy-paste of raw ANSI patterns slips through.
**Fix sketch:** Widen the pattern check: in addition to `pattern.startswith("\x1b[")`, also test `pattern.startswith("\\x1b[")` (raw-string form), `pattern.startswith("\\033[")`, `pattern.startswith("\\e[")`. Migrate `fallback.py:23` to import from `ansi.py`.
**Test sketch:** Synthetic file with `re.compile(r"\x1b\[")` — gate currently passes; widened gate should fire.

---

### HYG5-8 [MED] HYG4-16 retire-date gate misses stub files that omit a YYYY-MM-DD date
**Problem:** `tests/tui/test_arc2_hygiene.py:433` `test_underscore_shims_retire_date_in_future` uses regex `r"Retire when:\s*(\d{4}-\d{2}-\d{2})"`. 3 stubs use feature-conditional retire wording without a date:
- `widgets/plan_panel_stub.py:3` — `# Retire when: v2 layout directly imports PlanPanel.`
- `widgets/context_panel_stub.py:1` — `# Retire when: R6/R9 Context Panel is implemented and app.py imports it directly.`
- `widgets/split_target_stub.py:1` — `# Retire when: split-panel feature is fully implemented and this stub is replaced by the real widget.`
These never appear on the gate's radar. The "deprecation drift" failure mode HYG4-16 was supposed to enforce — humans don't retire stubs — is therefore restored for any stub that opts to use prose conditions instead of dates.
**Why it bites:** Feature-conditional retires can hang indefinitely. Either the gate accepts them and tracks the feature gate elsewhere, or it rejects them.
**Fix sketch:** Either (a) require ALL `Retire when:` comments to carry a `YYYY-MM-DD` date OR an explicit `Retire when: <FEATURE> ships` plus a `tracking-issue:` URL — and the gate counts how many open stubs are feature-conditional (informational), (b) add a separate test `test_no_undated_retire_when_in_widget_stubs` listing the 3 stubs and requiring updates.
**Test sketch:** Synthetic file with `# Retire when: someday` — gate currently silent; widened gate fires.

---

### HYG5-9 [MED] `_LAZY_MAP` includes `plan_panel_stub` key not present in `__all__` — ARC2-17/HYG3-5 minor drift
**Problem:** `widgets/__init__.py:160` lists `"plan_panel_stub": "plan_panel_stub"` in `_LAZY_MAP`, but `plan_panel_stub` is NOT in `__all__` (lines 190-231). The `__getattr__` shim at L168 blocks underscore names but allows non-underscore keys not in `__all__` — verified by `python -c "import hermes_cli.tui.widgets as w; print(w.plan_panel_stub)"`. So consumers can `from hermes_cli.tui.widgets import plan_panel_stub` even though `__all__` lists no such name. ARC2-17's gate would pass (no underscore), but the public surface is inconsistent with `__all__`.
**Why it bites:** Low: minor drift between `__all__` and `_LAZY_MAP`. The intent of HYG3-5 was that the package's `__all__` IS the public surface. The lazy map should be a subset. A `_LAZY_MAP` key not in `__all__` is either an unintentional leak or an undocumented public symbol.
**Fix sketch:** Add a unit test `test_lazy_map_keys_subset_of_all` asserting `set(_LAZY_MAP.keys()) ⊆ set(__all__)`. Either add `plan_panel_stub` to `__all__` or drop it from `_LAZY_MAP` (callers should import from `hermes_cli.tui.widgets.plan_panel_stub` directly per ARC2-3 same-pkg rule).
**Test sketch:** Add the gate; assert today's drift is corrected.

---

### HYG5-10 [MED] `nameplate.py` and `plan_panel.py` on_unmount swallow super-chain — silent timer leaks if mixin added later
**Problem:** `widgets/nameplate.py:229` and `widgets/plan_panel.py:214, 611` define `on_unmount` but do NOT chain to `super().on_unmount()`. These widgets currently manage their own timers explicitly (nameplate via `_stop_all_idle_timers`, plan_panel via stored handles), so today's behavior is correct. However:
- The f8a92cb02/28028b57b lesson was specifically that super-chain swallows silently break composition. The fix landed in `PulseMixin`/`TooltipMixin`/`ModalOverlayMixin` — but adopted host widgets still have non-chaining `on_unmount`.
- If a future mixin (e.g. adding ManagedTimerMixin to PlanPanel to clean up the architecture) is added, its on_unmount won't run.
**Why it bites:** Latent fragility. The pattern documented in `managed_timer_mixin.py:25-27` is "call super().on_unmount()" as part of the subclass contract. Several existing widgets don't follow it, which means they can't easily adopt the mixin.
**Fix sketch:** Apply the getattr-guarded super-chain pattern to every on_unmount in widgets/: `parent_fn = getattr(super(), "on_unmount", None); parent_fn and parent_fn()`. Survivors after a scan: media.py:274, bash_output_block.py:80, image_bar.py:139, message_panel.py:744, status_bar.py:386/739, prose.py:321, inline_media.py:363, code_blocks.py:89, nameplate.py:229, plan_panel.py:214/611, tool_panel/_core.py:359. Each is one line.
**Test sketch:** AST gate: every `def on_unmount` outside `services/` and outside mixin files must contain a `super().on_unmount()` call OR a `parent_fn = getattr(super(), "on_unmount", None)` followed by an invocation. Tag `il-unmount-1-exempt: <reason>` for opt-out (e.g. "permanent widget — never removed" — currently the rationale in `overlays.py:419`).

---

### HYG5-11 [MED] ILMSG-2 chokepoint gate uses regex `\._body\.set_microcopy\(` — misses aliased calls
**Problem:** `tests/tui/test_invariants.py:3308` `re.search(r"\._body\.set_microcopy\(", src)`. Misses:
- `body = self._body; body.set_microcopy(...)`
- `getattr(self, "_body").set_microcopy(...)`
- A future renamed attribute like `self._body_inst.set_microcopy`.
This is the same pattern bug as HYG4-3 (the in_try check) — too literal.
**Why it bites:** Future-proofing only; today's codebase doesn't alias. But MCL-1 microcopy router was specifically introduced as a single-chokepoint guarantee; the gate text-matches the chokepoint, not the semantics.
**Fix sketch:** AST gate instead of regex: walk Call nodes whose `func.attr == "set_microcopy"` and `func.value` is some `_body` access (attribute, name, or subscript). Add per-attr fallback: if `value` is `Name("self")` and `.attr == "_body"` (or any descendant of `Attribute(attr="_body")`), flag outside allowlist.
**Test sketch:** Synthetic `b = self._body; b.set_microcopy(x)` — gate today silent; should fire.

---

### HYG5-12 [MED] `widgets/output_panel.py:269` registered timer but `OutputPanel.on_unmount` redundantly stops it AND calls super — double-stop is benign but signals lifecycle confusion
**Problem:** `widgets/output_panel.py:268-270` correctly uses `self._register_timer(self.set_timer(2.0, self._force_width_ready_fallback))` (HYG4-5 fix). Then `on_unmount` at L283-287 manually calls `self._width_fallback_timer.stop()` and at L288 calls `super().on_unmount()` which invokes `ManagedTimerMixin._stop_all_managed` — which stops it AGAIN. ManagedTimerMixin's `_stop_all_managed` is idempotent (catches exceptions), so this works, but the manual stop block is dead code that was probably left behind from pre-HYG4-5 hand-management.
**Why it bites:** Dead code smell; small but the file documents the new pattern correctly elsewhere. Cleanup hygiene.
**Fix sketch:** Remove the manual L283-287 stop block; rely on `super().on_unmount()` exclusively. Keep the `OUTPUT_PANEL_WIDTH_READY.clear()` at L281 and the `_width_fallback_timer = None` reset.
**Test sketch:** None.

---

### HYG5-13 [MED] ILGUARD-1 auto-discovery only inspects callbacks that are `self.<method>` Attribute — misses lambdas with bound captures
**Problem:** `test_is_mounted_sweep.py:328-334` requires callback to be `ast.Attribute(value=Name("self"), attr=method)`. Lambdas like `lambda: chip.remove_class("--highlight-pulse")` (inline_media.py:667, code_blocks.py:345/521, interrupt.py:950, overlays.py:888) are skipped. These specific cases all carry `il-timer-exempt` and operate on locally-captured widgets, but the gate's silence is structural — future lambda callbacks closing over `self` are also invisible.
**Why it bites:** Latent. Today's lambdas are tagged exempt. But the gate's premise — "every timer callback gets reviewed" — is broken for the entire lambda class.
**Fix sketch:** Extend `_collect_timer_callbacks` to also process Lambda callbacks: if `cb` is `ast.Lambda`, walk its body for `self.<DOM-touching>` reads/writes (`self.app.*`, `self.query_one`, `self.refresh`, `self.styles.*`); if any, flag unless tagged. Coarse but catches the class.
**Test sketch:** Synthetic with `set_timer(0.5, lambda: self.app.refresh())` — gate should flag.

---

### HYG5-14 [LOW] ARC2-3 only flags `ImportFrom` — bare `import hermes_cli.tui.<pkg>.<mod>` followed by attribute access is invisible
**Problem:** `tests/tui/test_invariants.py:4612-4648` walks `ast.ImportFrom` exclusively. Bypass:
```python
import hermes_cli.tui.widgets.overlays as _ov
SearchResult = _ov._SearchResult  # ARC2-3 silent
```
or
```python
from hermes_cli.tui.widgets import overlays as _ov
SearchResult = _ov._SearchResult  # also silent: imported name is "overlays" (public)
```
**Why it bites:** Latent. No current caller does this; the existing private-import surface is closed by HYG4-1/6. But the gate's enforcement is limited to one syntactic shape; refactor that introduces module-level alias breaks the invariant.
**Fix sketch:** Add a second pass: walk Attribute nodes whose Name resolves to an imported sub-package alias (track ImportFrom/Import alias bindings); flag access to underscore-prefixed attributes. Or: ban `import hermes_cli.tui.<pkg>` (forcing all imports to use `from ... import` form), then ARC2-3 only needs one rule.
**Test sketch:** Synthetic: `import hermes_cli.tui.widgets.overlays as o; x = o._SearchResult` — currently silent; widened gate fires.

---

### HYG5-15 [LOW] `widgets/_grapheme.py:61` ZWJ join successor set `{"Lo","So","Sm"}` is approximate; misses keycap and pictographic sequences
**Problem:** HYG4-10 corrected the Mn/Me regression. Current set is `{"Lo","So","Sm"}`. Per UTS#51, the canonical ZWJ-join eligibility predicate is `Extended_Pictographic` (a Unicode property), which `unicodedata` doesn't expose directly. The current Latin/Symbol/Math letter set:
- ✗ misses keycap base (`Nd` — digits 0-9 forming keycap emoji `1️⃣`, `2️⃣`)
- ✗ misses copyright/registered (`Sc`/`So` differences)
- ✓ catches most flag indicators (`So`)
This was flagged in v4 as edge case and remains so. Not a bug, but the docstring promises "UTS#51 conformance" loosely; the implementation is approximation.
**Why it bites:** Niche grapheme miscount in dedup ring keys. CSDP-2 trailing emoji dedup is the consumer; the failure mode is "emoji X dedups as 2 graphemes instead of 1" — false-negative dedup.
**Fix sketch:** Use `regex` library's `\X` if dependency budget allows; otherwise stay approximate but document the limitation in the docstring.
**Test sketch:** `suffix_grapheme_count("1⃣") == 1` (keycap 1) — likely fails today (returns 2 since `Nd` not in successor set; but `⃣` is the combining enclosing keycap — Mn, joined in trailing-modifier loop). Actually re-examining: the trailing loop at L54 does include `Mn`, so `⃣` (Mn) joins. OK, false-negative scenario is narrower than initial read. Still: gate has no test for "ZWJ → 𝑏𝑎𝑠𝑒-letter" failure modes.

---

### HYG5-16 [LOW] `_enclosing_func` AST walker in ILASSIST-1 (test_invariants.py:80-87) returns first-walk match, not innermost
**Problem:** `tests/tui/test_invariants.py:80-87` walks `ast.walk(tree)` and returns the first FunctionDef whose body contains `target`. AST walk order is BFS — for nested fns `def outer(): def inner(): self.assist = X`, the outer is visited first; if `target` is inside inner's body (which IS inside outer's body), `outer` is returned. Same bug ILTIMER-1 fixed in HYG4-14. Today `input/` has no nested function defs touching `self.assist` so no live bug.
**Why it bites:** Latent. If `_resolve_assist` ever spawns nested helper that writes `self.assist`, the gate falsely accepts (enclosing reported as `_resolve_assist`, the allowed writer).
**Fix sketch:** Mirror HYG4-14's fix: collect all FunctionDef candidates whose range contains target, pick the one with the largest `lineno` (innermost). Two lines.
**Test sketch:** Synthetic with nested def writing `self.assist` inside an allowed wrapper — should flag.

---

### HYG5-17 [LOW] `widgets/__init__.py:74` eagerly imports `measure` from `hermes_cli.tui.perf` — pulls `perf.py` (cheap but breaks lazy-import goal symmetry)
**Problem:** Line 74: `from hermes_cli.tui.perf import measure  # noqa: E402`. `perf.py` is small (a few hundred lines) but imports `logging`, `os`, `time`, `contextvars`. HYG3-4's stated goal was "heavy submodules are loaded only on first attribute access." Same pattern as the HYG4-17 `clear_hint_cache` issue (resolved). The comment "perf.measure is cheap" justifies it, but per HYG3-4's invariant, the import should be inside a `__getattr__` branch or via a TYPE_CHECKING guard if only callers use it. Verified: `perf` is loaded into `sys.modules` immediately on `import hermes_cli.tui.widgets`.
**Why it bites:** Trivial startup-cost regression. More important: documents an exception to the rule that future maintainers cite ("perf was cheap, so this is cheap too") and the lazy intent erodes.
**Fix sketch:** Move `measure` re-export into `_LAZY_MAP` (key `measure` → submod `perf`, but submod is at the top level not under widgets — needs special-casing) OR move callers to import from `hermes_cli.tui.perf` directly. The latter is simpler.
**Test sketch:** Add the missing `test_widgets_init_import_time_modules` from v4 HYG4-17 fix sketch — snapshot `sys.modules` after `import hermes_cli.tui.widgets`; assert e.g. `hermes_cli.tui.status_bar`, `hermes_cli.tui.perf` are NOT loaded.

---

## Counts summary

- **HIGH = 5** (HYG5-1, HYG5-2, HYG5-3, HYG5-4, HYG5-5)
- **MED = 8** (HYG5-6..13)
- **LOW = 4** (HYG5-14..17)

## Top 3 HIGH

1. **HYG5-1** — `tools_overlay.py:420` bare `super().on_mount()` survived the 28028b57b super-chain fix; ToolsScreen(Screen) → Screen has no on_mount → AttributeError. Commit claims to have fixed it but only on_unmount was hardened.
2. **HYG5-2** — ILCFT-1 gate filters by `@work(thread=True)` decorator; `run_worker(thread=True)`-style workers (overlays/config.py:498,501 in `_fetch_provider_models`) are bare and uncovered.
3. **HYG5-3** — ILEX-3 has same blind spot: `run_worker(thread=True)` worker bodies (sdf_morph, io_boundary, response_flow, app.py, services/commands.py + overlays/config.py) are exempt from the try-required gate.

## Coverage note

Scope covered: every IL/AST gate in `tests/tui/test_invariants.py` (~30 TestIL* classes), `test_is_mounted_sweep.py`, `test_arc2_hygiene.py`, `_gate_scope.py`, `_guarded_methods.py`. Every widget file in `hermes_cli/tui/widgets/`, the `_mixin_check.py` + `managed_timer_mixin.py` + `tooltip.py` triad, every `on_mount`/`on_unmount` pair across widgets/overlays/tool_blocks/tool_panel, and the `_LAZY_MAP` vs `__all__` consistency. Did not chase `_streaming.py` internals (overlap with tool_blocks audit slice) nor composer widgets in `input/` (overlap with composer_overlays slice).
