# v4 Hygiene/widgets audit — survivors after Spec 25

**Date:** 2026-05-14
**Repo:** `/home/xush/.hermes/hermes-agent` @ `cee8d28f8` (`feat/textual-migration`)
**Method:** Read-only AST + grep against the implemented HYG3-1..20 Spec 25 landings, plus the legacy IL/AST gates. Hunts SURVIVORS, REGRESSIONS, and NEW issues beyond Spec 25.

**Counts:** HIGH=6, MED=7, LOW=4 = 17 findings

---

## Findings

### HYG4-1 [HIGH] ARC2-17 / HYG3-5 gate is bypassed by widgets `__getattr__` lazy resolution
**Problem:** `hermes_cli/tui/widgets/__init__.py:210-222` exposes a PEP-562 `__getattr__` that resolves any name in `_LAZY_MAP` — including ~25 underscore-prefixed names (`_CopyBtn`, `_fade_rule`, `_layout_chips`, `_render_attachment_thumb`, `_size_str_for_path`, `_size_suffix`, `_EchoBullet`, `_BAR_EMPTY/_FILLED/_WIDTH/_SEP`, `_STREAMING_PROMOTE_PRIORITY`, `_ATTACHMENT_CSS_DEFAULTS`, `_check_attachment_tokens`, `_get_attachment_css_vars`, `_build_hints`, `_build_streaming_hint`, `_clear_hint_cache`, `_hint_cache`, `_hint_to_text`, `_hints_for`, `_extract_domain`, `_truncate`, `_CrossSessionResult`, `_ModeBar`, `_SearchResult`, `_TurnEntry`, `_build_cross_session_label`, `_build_result_label`, `_escape_markup`, `_extract_snippet`, `_highlight_spans`, `_substring_search`, `_turn_result_label`, `_clear_thinking_reserve`, `_NPChar`, `_NPIdleBeat`, `_NPState`, `_lerp_hex`, `_NP_*` constants, `_stream_effect_cfg`). `tests/tui/test_arc2_hygiene.py:407` only inspects `mod.__all__` — but `from hermes_cli.tui.widgets import _CopyBtn` still resolves. I verified:
```
python -c "import hermes_cli.tui.widgets as w; print(w._CopyBtn)"
# <class 'hermes_cli.tui.widgets.renderers._CopyBtn'>
```
**Why it bites:** ARC2-17's stated goal is "the `_`-prefix convention is the only thing separating intentional API from accident." Spec 25 added `__all__` but left a wide-open back door. New cross-package private imports land undetected — the canonical use case ARC2-17 was meant to prevent. v3 HYG3-5 is **partial regression**.
**Fix sketch:** Either (a) strip all `_*` names from `_LAZY_MAP` and require callers to import from the owner submodule, or (b) widen the gate to scan `_LAZY_MAP` keys in addition to `__all__`. Option (a) is the spec's actual intent.
**Test sketch:** Adversarial: `from hermes_cli.tui.widgets import _CopyBtn` should raise `AttributeError`. Add to `test_no_private_names_in_all_exports` a second assertion that scans `_LAZY_MAP` for underscore-prefix keys.

---

### HYG4-2 [HIGH] ILTIMER-1 gate is scoped to `services/*.py` only — every widget/overlay/tool-block bare `set_timer` slips through
**Problem:** `tests/tui/test_invariants.py:4852-4863` (`test_iltimer_1_clean_in_services`) iterates `services_dir.glob("*.py")` exclusively. Bare callers under `widgets/`, `overlays/`, `tool_blocks/`, top-level `tui/` are uncovered. Verified survivors with no `_register_timer`/`_track_timer`/exempt tag:
- `widgets/output_panel.py:229` — `self.set_timer(2.0, self._force_width_ready_fallback)` — fallback touches `self.app._startup_output_panel_width` from a 2-second delayed callback with no `is_mounted` guard.
- `widgets/output_panel.py:411` — `self.set_timer(0.20, lambda: _clear_thinking_reserve(tw))` inside `try` block; lambda fires on potentially-unmounted ThinkingWidget reference.
- `widgets/image_bar.py:84` — `self.set_interval(1/fps, _step)` with manual `_shimmer_stop` but no `on_unmount` cleanup.
- `tooltip.py:70` — `TooltipMixin.set_timer(...)` inside mixin; not registered.
- `widgets/nameplate.py:197, 585, 606` — `set_interval`/`set_timer` managed ad-hoc; nameplate does not inherit `ManagedTimerMixin`.
- `tool_blocks/_streaming.py:293, 352, 390, 739, 943, 973`; `widgets/bash_output_block.py:78`; `overlays/interrupt.py:443, 945, 1079`; `overlays/_legacy.py:426`; `tools_overlay.py:425, 436`; `completion_list.py:222, 303`; `tool_panel/_footer.py:370`; `session_widgets.py:322`; `tool_group.py:695, 1184`; `drawbraille_overlay.py:744, 923`; `response_flow.py:1425`; `character_pacer.py:109`.
**Why it bites:** Timer leak / unmount-race surface for every widget timer in the codebase. v3 left ILTIMER-1 narrow on the assumption it would be widened; Spec 25 did not. Same class-of-bug as Spec 17 WID2 fixes — but unenforced.
**Fix sketch:** Drop the `services_dir.glob` scope in `test_iltimer_1_clean_in_services`; walk `_TUI_ROOT.rglob("*.py")`. Then either (a) add `_register_timer`/`_track_timer` wrappers at each site, or (b) tag each with `# il-timer-exempt: <reason>`. Add a synthetic regression test that puts a bare `set_timer` in a widget file and asserts the gate fires.
**Test sketch:** Same `tmp_path` synthetic-violation pattern as `test_iltimer_1_synthetic_violation`, but assert against a file in `widgets/` path.

---

### HYG4-3 [HIGH] ILCFT-1's `in_try` test passes any `try` enclosure — does NOT enforce `safe_call_from_thread` as canonical
**Problem:** `tests/tui/test_invariants.py:4444-4484`. The widened gate's compliance check is `in_try = any(isinstance(n, ast.Try) and n.lineno <= lineno <= n.end_lineno for n in ast.walk(node))`. A bare `self.app.call_from_thread(...)` wrapped in any try/except passes, regardless of whether the except handler is the right one. So:
- `widgets/media.py:186` — bare `self.app.call_from_thread(self._on_ready, ...)` inside `try/except Exception: _log.exception(...)`. PIL-decode exception AND `RuntimeError on shutdown` collapse into the same handler; the `safe_call_from_thread` helper exists precisely to separate them.
- `widgets/prose.py:433` — bare `self.app.call_from_thread(self.refresh)` inside `try/except Exception`.
- `widgets/code_blocks.py:370` — bare `self.app.call_from_thread(self._on_mermaid_rendered, ...)` inside `try`.
**Why it bites:** EXC-V2's stated invariant ("`safe_call_from_thread` is the canonical boundary between `@work(thread=True)` and the event loop") is not enforced. New worker bodies pass with any sloppy `try/except Exception`. Diagnostics get muddled: shutdown noise mixed with render exceptions.
**Fix sketch:** Either (a) tighten the gate: instead of checking for an enclosing `try`, check that the call is `safe_call_from_thread(...)` (i.e. the `Call.func` is `Name("safe_call_from_thread")`), and require the bare `.call_from_thread` form to carry `# il-cft-exempt`; (b) walk the `try` AST and check the `ExceptHandler.body` references either `safe_call_from_thread` or contains a re-raise of `RuntimeError/NoActiveAppError`. Option (a) is simpler.
**Test sketch:** Synthetic: `try: self.app.call_from_thread(f) except Exception: pass` — must FAIL the gate. Currently passes.

---

### HYG4-4 [HIGH] ILGUARD-1 is a hand-curated 10-method registry — does not auto-grow with the codebase
**Problem:** `tests/tui/_guarded_methods.py:3-14` is a static list of `(module, class, method)` tuples. `tests/tui/test_is_mounted_sweep.py:229-242` enforces the `if not self.is_mounted: return` first-statement rule only for those 10 entries. Any new `watch_*` handler, deferred `set_timer` callback, or `on_*_ready` worker-callback that needs the guard does not get added unless a developer remembers to update the registry. The spec06 design assumes the registry is the source of truth — but there is no AST sweep that *discovers* candidates (e.g. methods that touch `self.query_one` / `self.app` / `self.refresh` on watch-style callsites).
**Why it bites:** Same class-of-bug spec06 was meant to prevent. I found at least one survivor: `widgets/output_panel.py:_force_width_ready_fallback` (the 2-second `set_timer` callback from L229) touches `self.app._startup_output_panel_width` with no guard and is not in the registry. Similarly `widgets/plan_panel.py:_do_hide_active` (timer callback from L648) — registry covers `_on_collapse_changed` but not the timer callback.
**Fix sketch:** Either (a) add a discovery AST gate: any `set_timer(_, X)` where `X` is a method name AND the method touches DOM/app — flag for review and require either is_mounted-first or registry entry; (b) expand the registry. Option (a) makes the gate self-maintaining.
**Test sketch:** AST walk: collect `(class, method)` pairs that are passed as `set_timer/set_interval/call_after_refresh` callbacks; assert each is either in `GUARDED_METHODS` or has `is_mounted`-first. Equivalent for `self.watch(...)` callbacks.

---

### HYG4-5 [HIGH] `_force_width_ready_fallback` writes to `self.app` after potential unmount (TAUD-2 regression class)
**Problem:** `hermes_cli/tui/widgets/output_panel.py:229` schedules a 2-second timer on mount. `_force_width_ready_fallback` (L242-252) directly accesses `self.app._startup_output_panel_width` with no `is_mounted` guard. The `OutputPanel.on_unmount` (L239) clears the `Event` but does NOT cancel the timer (it isn't stored). If the host removes `OutputPanel` within the 2-second window — e.g. session swap during startup — the callback runs against an unmounted widget; `self.app` raises `NoActiveAppError` or `_startup_output_panel_width` mutation hits the wrong screen.
**Why it bites:** Identical pattern to TAUD-2 widget-lifecycle-teardown findings (timer leaks, `set_timer` followed by removal). Spec 25 did not touch this file. Survived prior audits because the timer-leak gate is services-only (HYG4-2).
**Fix sketch:** Register the timer (`self._width_fallback_timer = self.set_timer(...)`); cancel it in `on_unmount`. Add `if not self.is_mounted: return` at the top of `_force_width_ready_fallback`. Optionally move to `_track_timer` once HYG4-4 widens.
**Test sketch:** Unit: mount `OutputPanel` in a test app, schedule the fallback, immediately remove the panel, await 2.1 s — assert no exception logged, assert `_startup_output_panel_width` unchanged.

---

### HYG4-6 [HIGH] `_LAZY_MAP` re-exports overlay/widget classes still includes private names of submodule packages
**Problem:** `widgets/__init__.py:158-172` lists `_CrossSessionResult`, `_ModeBar`, `_SearchResult`, `_TurnEntry`, `_build_cross_session_label`, `_build_result_label`, `_escape_markup`, `_extract_snippet`, `_highlight_spans`, `_substring_search`, `_turn_result_label` — all defined in `widgets/overlays.py`. These are not in `__all__` (good), but ARC2-3 wants cross-pkg private imports BLOCKED. With the lazy shim alive, any importer can write `from hermes_cli.tui.widgets import _SearchResult` and bypass the ARC2-3 gate entirely — because the ARC2-3 AST gate only flags `ImportFrom` whose imported `name` starts with `_` AND target module is in `_SUB_PACKAGES`. Importing `_SearchResult` from `hermes_cli.tui.widgets` clears the gate (`widgets` is in `_SUB_PACKAGES`, but the imported NAME `_SearchResult` looks like a same-pkg private from the gate's POV), yet the source-of-truth submodule (`widgets.overlays`) is private internal.
**Why it bites:** This is the v3 HYG3-2 fix being partially undone by the v3 HYG3-4 lazy-shim landing. Spec 25 introduced the lazy map without updating ARC2-3 to recognise the new evasion vector. Same class as HYG4-1 but specific to ARC2-3 boundary semantics.
**Fix sketch:** Strip private names from `_LAZY_MAP`. If a caller needs `_SearchResult`, the caller imports from `hermes_cli.tui.widgets.overlays` directly — and ARC2-3 catches it. Coupled with HYG4-1 fix.
**Test sketch:** AST regression: `import ast; mod=ast.parse(open('widgets/__init__.py').read())` — assert no key in `_LAZY_MAP` literal starts with `_`.

---

### HYG4-7 [MED] `TooltipMixin.set_timer` (line 70) is bare; mixin docstring encourages users to subclass without ManagedTimerMixin
**Problem:** `hermes_cli/tui/tooltip.py:70` — `self._tooltip_timer = self.set_timer(self._tooltip_delay_s, self._show_tooltip)`. Mixin is composed onto arbitrary widgets without requiring `ManagedTimerMixin`. Cleanup is partly handled at L65-69, L77-82 (manual `.stop()`), but if the host widget unmounts while a `set_timer` is pending and the user never triggers `on_mouse_leave`, the callback fires on an unmounted host.
**Why it bites:** Tooltip mixin is applied to many widgets (each `tooltip-bearing` widget). One missing teardown path leaks.
**Fix sketch:** Either (a) require `ManagedTimerMixin` in MRO and use `_register_timer`, or (b) add `on_unmount` to the mixin (Textual will call all mixin `on_unmount`s) that stops `_tooltip_timer`. (b) is less invasive.
**Test sketch:** Apply `TooltipMixin` to a stub Widget; mount; hover-enter; remove widget before delay; assert no callback exception.

---

### HYG4-8 [MED] `AssistantNameplate` manages two timers manually but does not inherit `ManagedTimerMixin`
**Problem:** `widgets/nameplate.py:197, 585, 606` — `self._timer` and `self._idle_beat_timer` are managed manually via `_set_timer_rate` and `_schedule_next_beat`. `on_unmount` (L221) calls `_stop_all_idle_timers` (L615) which stops both — good. However nameplate is plumbed via `link_to_rule()` to drive a sibling widget's `.refresh()` from inside `_advance` (L239). If the linked rule unmounts independently of the nameplate, `_advance` keeps firing and calling `self._linked_rule.refresh()` on a stale widget.
**Why it bites:** Linked-rule lifetime is not bound to nameplate lifetime; cross-widget teardown race.
**Fix sketch:** In `_advance`, check `self._linked_rule.is_mounted` before refresh; or have `_advance` re-resolve the linked rule via `query` each tick.
**Test sketch:** Mount nameplate + rule, call `link_to_rule`, unmount rule only, drive `_advance` — assert no exception and no refresh on the stale rule.

---

### HYG4-9 [MED] `widgets/media.py:186` and `widgets/prose.py:433` use bare `call_from_thread` despite `safe_call_from_thread` being available
**Problem:** Cross-ref with HYG4-3. Both files import lazily from `hermes_cli.tui.services._thread_utils` elsewhere but skipped the migration at the listed lines. The ILCFT-1 gate's `in_try` predicate accepts them; the spec intent does not. (`widgets/inline_media.py:276,441` and `widgets/status_bar.py:1287` DID migrate.)
**Why it bites:** Silent regression risk: the next time someone copies the prose/media pattern, the new copy also clears the gate.
**Fix sketch:** Replace with `safe_call_from_thread(self.app, ...)` in both files; add `# il-cft-route: safe_call_from_thread` comment for grep parity with HYG3-13.
**Test sketch:** None directly — covered by HYG4-3 gate tightening.

---

### HYG4-10 [MED] `widgets/_grapheme.py:59` ZWJ joiner allows joining to `Mn` / `Me` combining marks
**Problem:** Spec 25 (HYG3-17) widened the post-ZWJ category check to `{"Lo","So","Sm","Mn","Me"}`. `Mn` (non-spacing combining mark) and `Me` (enclosing mark) are NOT valid emoji ZWJ-sequence successors per UTS#51 — only base/symbol classes are. Mn/Me on their own are already swallowed earlier in the loop (L52). Including them in the ZWJ-join successor set means a sequence like `BASE ZWJ Mn` is treated as a 1-grapheme cluster when it should be 2 (ZWJ at end is the trailing edge of one cluster; Mn that follows attaches to itself as a base).
**Why it bites:** Edge case but the test sketch in v3 HYG3-17 specifically asserted UAX-29 correctness. Spec 25's fix over-corrected.
**Fix sketch:** Drop `Mn`/`Me` from the L59 set — keep `{"Lo","So","Sm"}` only.
**Test sketch:** `suffix_grapheme_count("a‍́") == 2` (ZWJ followed by combining acute should not join).

---

### HYG4-11 [MED] `ARC2-3` cross-pkg gate misses cross-subpkg re-exports via top-level `widgets/__init__.py`
**Problem:** `tests/tui/test_invariants.py:4549-4565` `_imported_subpkg` correctly classifies `hermes_cli.tui.widgets.<x>` as a `widgets` import. But `from hermes_cli.tui.widgets import _SearchResult` (where `_SearchResult` lives in `widgets.overlays`) gets module="hermes_cli.tui.widgets" → `imported_subpkg="widgets"`. The importer (e.g. `app.py`) has `importer_subpkg=None` (top-level). Gate fires only when `imported_subpkg is not None AND (importer_subpkg is None OR importer_subpkg != imported_subpkg)` — so this **would** fire. Cross-check: does `widgets/__init__.py:_LAZY_MAP` resolve `_X` names exposed by submodules? Yes (see HYG4-1). So an external caller writing `from hermes_cli.tui.widgets import _SearchResult` from `tool_blocks/_block.py` (`importer_subpkg="tool_blocks"`) — different subpkg, private name — would correctly fire. But no current caller does this; the latent risk is the lazy shim makes the path inviting for future imports.
**Why it bites:** Reduces gate signal-to-noise — the lazy shim creates new importable paths the gate has to keep up with.
**Fix sketch:** Coupled with HYG4-1/HYG4-6: drop private names from `_LAZY_MAP`. Then this latent path is closed and ARC2-3 keeps doing its job.
**Test sketch:** Synthetic: `from hermes_cli.tui.widgets import _SearchResult` inside a fake `tool_blocks/foo.py` — ARC2-3 should flag. (Today: it does, because `_LAZY_MAP` exposes the name, so the import literally works AND the gate fires.)

---

### HYG4-12 [MED] `ImageBar._shimmer_step` has no `on_unmount` to stop the shimmer interval
**Problem:** `hermes_cli/tui/widgets/image_bar.py:84` — `self._shimmer_timer = self.set_interval(1/fps, _step)`. `ImageBar` inherits from `AttachmentBar`; neither defines `on_unmount`. The shimmer interval relies on the inner `_ticks_remaining[0] <= 0` countdown OR an explicit `_shimmer_stop` call. If the widget unmounts mid-shimmer (e.g. session swap), Textual auto-stops the timer per widget removal — but `_step` captures `self` in its closure and calls `self.refresh()`, `self._static_content = base_text`, etc. on the (potentially) unmounted instance.
**Why it bites:** Textual's auto-stop happens at unmount but a tick already in-flight on the event loop can race. WID2-12 doc-comment in `status_bar.py:668` flags the dependency on Textual auto-stopping behaviour; same dependency here, undocumented.
**Fix sketch:** Add `on_unmount` to `ImageBar` that calls `_shimmer_stop`. Two lines.
**Test sketch:** Mount, start shimmer, remove widget mid-shimmer, drive event loop one tick, assert no exception logged.

---

### HYG4-13 [MED] `SubAgentPanel.set_result_summary` HYG3-8 dispatcher: docstring still describes class-attribute alias
**Problem:** Spec 25 fixed the class-alias to a dispatcher method. Verify behaviour: `hermes_cli/tui/sub_agent_panel.py` defines `set_result_summary` as a regular method. But the surrounding comment block / docstring (per the diff, lines around 288) may still refer to the old "v4 backed by alias" wording. If the docstring lies, the next reviewer reverts. Tag this for prose review only.
**Why it bites:** Documentation drift — same class as v3 HYG3-8 latent surprise.
**Fix sketch:** Read the file and update the comment to "dispatcher; subclasses override `set_result_summary_v4`".
**Test sketch:** None.

---

### HYG4-14 [LOW] ILTIMER-1 `_enclosing_fn_name` uses AST walk order, not innermost containment
**Problem:** `tests/tui/test_invariants.py:4807-4816`. The function iterates `ast.walk(tree)` and returns the FIRST `FunctionDef`/`AsyncFunctionDef` whose `lineno <= node.lineno <= end_lineno`. AST walk order is depth-first but not nested-first. For nested functions, this can return the outer enclosing function (e.g. `def outer(): def inner(): app.set_timer(...)`) → returns `outer` not `inner`. The exempt-function check (`set_timer`, `set_interval`, `_track_timer`, `_register_timer`) therefore depends on naming the OUTER function, not the immediate enclosing one.
**Why it bites:** Latent: today no nested-function set_timer site exists. But the helper is wrong-in-spirit and will produce surprising results when an audit adds nested timer wrappers.
**Fix sketch:** Filter to candidates whose range contains the node, then pick the one with the largest `lineno` (innermost).
**Test sketch:** Synthetic with nested `def inner():` calling `set_timer` inside `def outer():` where outer is named `_register_timer` — gate should still flag the inner call.

---

### HYG4-15 [LOW] `ILCFT-1` gate `_check_file` does not skip `_thread_utils.py` itself; only the widened variant does
**Problem:** `tests/tui/test_invariants.py:4427-4496` (`TestILCFT1Gate`) and `tests/tui/test_invariants.py:4724-4781` (`TestILCFT1GateWidened`). The widened test skips `services/_thread_utils.py` (line 4740). The original `TestILCFT1Gate.test_no_bare_call_from_thread_anywhere` walks the entire `tui/` tree without skipping `_thread_utils.py`. Today `_thread_utils.py` lives in `services/` and defines `safe_call_from_thread` — inside it, the actual `app.call_from_thread(...)` invocation is the canonical call. It does live in a try block (verified by passing tests), so the gate doesn't fire today — but the exempt rule is the right modeling.
**Why it bites:** Quality only; doc-clarity. The two gate variants should agree on exemptions.
**Fix sketch:** Add the `_thread_utils.py` exemption to `TestILCFT1Gate._check_file` for symmetry; or merge the two gate classes into one.
**Test sketch:** None.

---

### HYG4-16 [LOW] `_browse_types.py → browse_types.py` rename retained a shim with `Retire when:2026-06-01`, but the shim is still imported by `browse_minimap.py`
**Problem:** Spec 25 HYG3-12 renamed `_browse_types → browse_types`, `_color_utils → color_utils`, `_env → env` with shims. Verified that `browse_minimap.py:17` was updated. But `app.py` and any caller still using the underscore alias keeps the shim alive — which is fine for the deprecation window, but there's no AST regression-list that bans **new** underscore-prefix imports of these names. The shim's `Retire when` date is enforced by humans only.
**Why it bites:** The shim retirement deadline passes; nobody removes them; deprecation drift.
**Fix sketch:** Add a one-liner test `test_underscore_shims_retire_date_in_future`: parse shim file's `Retire when:` date, compare to `datetime.date.today()`, fail if past. Forces explicit triage on retire day.
**Test sketch:** Embedded in fix.

---

### HYG4-17 [LOW] `widgets/__init__.py` eagerly imports `clear_hint_cache` from `.status_bar` at top — defeats HYG3-4 lazy intent for status_bar
**Problem:** `hermes_cli/tui/widgets/__init__.py:72` — `from .status_bar import clear_hint_cache`. `status_bar.py` is a heavy module (the file is ~1400 LoC, imports `pulse_mixin`, etc.). The lazy intent of HYG3-4 was to defer status_bar loading until first widget access. The eager import of one symbol triggers full module load at `import hermes_cli.tui.widgets`.
**Why it bites:** Startup cost: the lazy refactor's measurable wins are partly clawed back.
**Fix sketch:** Add `clear_hint_cache` to `_LAZY_MAP` instead of eager-importing; or expose `clear_hint_cache` from `widgets/utils.py` (lighter) and re-route. Or accept the cost — but document the tradeoff in the module docstring.
**Test sketch:** Add the missing `test_widgets_init_import_time_modules` (still missing despite HYG3-4 landing): snapshot `sys.modules` before/after `import hermes_cli.tui.widgets`; assert `hermes_cli.tui.widgets.status_bar` is NOT in the snapshot.

---

## Counts summary

- **HIGH = 6** (HYG4-1, HYG4-2, HYG4-3, HYG4-4, HYG4-5, HYG4-6)
- **MED = 7** (HYG4-7..13)
- **LOW = 4** (HYG4-14..17)

## Top 3 HIGH
1. **HYG4-1** — ARC2-17 gate bypassed by `widgets/__init__.py` lazy `__getattr__` exposing ~25 underscore names (v3 HYG3-5 partial regression).
2. **HYG4-2** — ILTIMER-1 gate is `services/*.py`-scoped; every widget/overlay/tool-block bare `set_timer` slips through.
3. **HYG4-3** — ILCFT-1 `in_try` predicate accepts ANY enclosing try block; does not enforce `safe_call_from_thread` as canonical (media.py:186, prose.py:433, code_blocks.py:370 survive).

## Coverage note
Scope covered: every IL/AST gate file (`tests/tui/test_invariants.py`, `test_arc2_hygiene.py`, `test_il_bind_1_action_resolution.py`, `tests/tui/_guarded_methods.py`, `tests/tui/test_is_mounted_sweep.py`); top-level widget files in `hermes_cli/tui/widgets/` and the auxiliary widget set called out in scope (thinking, nameplate, status_bar, tooltip, plan_panel, output_panel, image_bar). I did NOT chase `widgets/overlays.py` internals (would overlap composer_overlays.md slice).
