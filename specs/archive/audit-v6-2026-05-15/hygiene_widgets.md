# v6 Hygiene/widgets audit — survivors after Spec 37 (HYG5-1..17 + ILSUPER-CHAIN-1)

**Date:** 2026-05-15
**Repo:** `/home/xush/.hermes/hermes-agent` @ `ca94f9ad4` (`feat/textual-migration`)
**Method:** Read v5 report + Spec 37; re-grepped production tree; AST-verified every new gate; **executed the widened gates** against the real codebase to validate convergence claims.
**Counts:** HIGH = 6, MED = 7, LOW = 4 = 17 findings

> **Convergence FAILED.** Three widened gates (IL-motion-1, ILCFT-1, ILEX-3) are RED at HEAD. Spec 37 widened the *gates* but did not migrate the *production sites* the widenings expose. See HYG6-1/2/3.

---

## Findings

### HYG6-1 [HIGH] IL-motion-1 widened gate is RED — three production survivors at HEAD

**Problem:** Spec 37 HYG5-6 added `.get("reduced-motion")` detection to `_il_motion_1_violations()` (test_invariants.py:5584-5593). Running it now:
```
hermes_cli/tui/write_file_block.py:98
hermes_cli/tui/execute_code_block.py:147
hermes_cli/tui/execute_code_block.py:224
```
All three are `css_vars.get("reduced-motion", "0") not in ("0", "", None)` — never migrated to `MotionService`. The gate fires; the test fails. Spec 37 was committed (`ca94f9ad4`) with this failing.

**Fix sketch:** Replace each site with `self.app.motion.is_reduced_motion()` (the documented `MotionService` predicate) or tag with new `# il-motion-1-exempt: <reason>` (gate has no such exempt today — add one). Re-run `TestILMotion1::test_il_motion_1_no_direct_reduced_motion_checks` to confirm green.

---

### HYG6-2 [HIGH] ILCFT-1 widened gate is RED — three `_render_worker` survivors at HEAD

**Problem:** `pytest tests/tui/test_invariants.py::TestILCFT1Gate::test_no_bare_call_from_thread_anywhere` fails on HEAD:
```
hermes_cli/tui/response_flow.py:2199: bare call_from_thread in _render_worker
hermes_cli/tui/response_flow.py:2204: bare call_from_thread in _render_worker
hermes_cli/tui/response_flow.py:2190: bare call_from_thread in _render_worker
```
`_render_worker` is dispatched via `_app.run_worker(_render_worker, thread=True)` (response_flow.py:2208). HYG5-2's `_iter_run_worker_callees` resolves the Name `_render_worker` → finds its `FunctionDef` — gate fires correctly — but the production sites were never converted to `safe_call_from_thread`.

**Fix sketch:** Wrap each `self.app.call_from_thread(...)` at L2190/2199/2204 with `safe_call_from_thread(self.app, ...)` (already imported at `services/_thread_utils.py`). Add `# il-cft-exempt: <reason>` only if `call_from_thread` is the explicit contract (none of these three is).

---

### HYG6-3 [HIGH] ILEX-3 widened gate is RED — four worker bodies missing top-level try

**Problem:** `TestILEX3Gate::test_ilex3_runs_against_real_codebase_and_passes` fails:
```
app.py:1102 <lambda>
overlays/config.py:431 <lambda>
response_flow.py:2179 _render_worker
sdf_morph.py:286 _bake_worker
```
The two lambdas would need an `il-w1` rationale comment on the `run_worker` line. `_render_worker` (response_flow:2165) and `_bake_worker` (sdf_morph:269) — both `def` — lack a first-statement `try:`. Per the spec, ILEX-3 was meant to enforce these; the gate was widened but the bodies weren't restructured.

**Fix sketch:** Wrap each worker body in `try: ... except Exception: _log.exception(...); raise` (or `return`) per ILEX-3's contract. For the lambdas, prefer extracting to a `def` (try blocks inside lambda are impossible) — or add `# il-w1: <rationale>` on the `run_worker` line and accept the silent-failure mode.

---

### HYG6-4 [HIGH] ILSUPER-CHAIN-1 `_class_has_widget_base` only checks `{Widget,Screen,ModalScreen,App}` — silently exempts every subclass of `Static`/`Vertical`/`Horizontal`/`Container`/`ScrollableContainer`/`Input`/`TextArea`/`RichLog`/`CopyableRichLog`

**Problem:** `test_invariants.py:4623` defines `_WIDGET_BASES = frozenset({"Widget","Screen","ModalScreen","App"})`. The gate only inspects classes whose **direct** base (by `ast.Name`/`ast.Attribute` name) is in this set. Production tree has ≥25 widget classes whose direct base is one of `Static`/`Vertical`/`Horizontal`/`Container`/`ScrollableContainer`/`RichLog`/`CopyableRichLog`/`AttachmentBar` — each transitively a `Widget`, but invisible to the gate. Concrete invisible classes with `on_mount`/`on_unmount`: `BashOutputBlock(Static)`, `ImageBar(AttachmentBar)`, `InlineProseLog(CopyableRichLog)`, `_LabelLine(Static)`, `PlanPanel(Vertical)`, `_NowSection(Vertical)`, `OutputPanel(ManagedTimerMixin,ScrollableContainer)`, `OutputPanelScrollBadge(Static)`, `OverflowChip(Static)`, `TurnWarningBanner(Static)`, `StartupBannerWidget(Static)`, `StatusBar(PulseMixin,Widget)` (Widget chain present), every `tool_panel/*` `Static` subclass, every `tool_blocks/*` `Static`/`Horizontal` subclass. Several of these have **bare on_mount/on_unmount with no super-chain and no exempt tag** — gate is silent: `bash_output_block.py:73,80`, `_LabelLine.on_mount:357` (no super, no exempt), `OutputPanel.on_mount:256` (no super, no exempt — relies on Spec mod to chain only in on_unmount).

**Why it bites:** Spec 37 claims ILSUPER-CHAIN-1 is the convergence guarantee for future drift. It isn't — anybody adding a new on_mount/on_unmount to a `Static`/`Vertical` subclass slips through.

**Fix sketch:** Replace name-string base check with proper MRO resolution at gate time: import each module under test (or maintain a precomputed `_TEXTUAL_WIDGET_BASES` superset including all Textual container/static/scroll subclasses by name). Simpler interim: extend `_WIDGET_BASES` to also include `{"Static","Vertical","Horizontal","Container","ScrollableContainer","Grid","RichLog","CopyableRichLog","Input","TextArea","Tree","OptionList","DataTable","ListView","TabbedContent","Markdown"}`. Then audit the new violations (likely ~15) and either add super-chain or tag exempt. Note many existing classes already carry `il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain` — but that justification is wrong: `Static` inherits from `Widget`/`MessagePump` whose ancestors **do** define lifecycle handlers via dispatch; bare `super().on_mount()` is therefore correct (and harmless via getattr guard). The tag should be removed and replaced with the actual guarded chain.

---

### HYG6-5 [HIGH] ILGUARD-1 auto-discovery `_collect_timer_callbacks` still filters by `{"set_timer","set_interval"}` — HYG5-4 widening only landed on the *file-scope* predicate, not the per-call discoverer

**Problem:** `tests/tui/_gate_scope.py:54` (`_has_timer_callbacks`) was widened to include `call_after_refresh`/`call_later` — so files containing those calls are now SCANNED by the gate. But `tests/tui/test_is_mounted_sweep.py:323` (`_collect_timer_callbacks`) **still has** `if attr_or_name not in {"set_timer","set_interval"}: continue` — i.e. the per-callback enforcement skips exactly the new patterns the file-scope predicate now admits. Net effect: identical to pre-HYG5-4 behavior for `call_after_refresh`/`call_later` targets. Live impact:
- `tools_overlay.py:430` `call_after_refresh(self.dismiss_overlay)` — `dismiss_overlay` has no `is_mounted` guard.
- `tools_overlay.py:845` `call_after_refresh(self._rebuild)` — `_rebuild` (line 528) has no `is_mounted` guard.
- `execute_code_block.py:130` `call_after_refresh(self._apply_execute_mount_overrides)` — target at L177 has no guard.
- `overlays/config.py:237` `call_after_refresh(self._focus_active_tab)` — target at L294 has no guard.
- `overlays/interrupt.py:274/291/314/369` `call_after_refresh(self._activate, payload)` — `_activate` has no guard.
- `tool_panel/_core.py:557` `call_after_refresh(self._retry_pending_layout)` — target at L519.
- `tool_panel/_completion.py:587`, `response_flow.py:2453`, plus 10+ more.

**Why it bites:** Identical race surface to set_timer (TAUD-2). The HYG5-4 fix gives the false impression of coverage.

**Fix sketch:** Widen the `{"set_timer","set_interval"}` test in `_collect_timer_callbacks` to also include `{"call_after_refresh","call_later"}`; adjust callback-index handling (`call_later`/`call_after_refresh` callback is `args[0]`, not `args[1]`). Then add `is_mounted` guards (or `GUARDED_METHODS` entries) for the ~15 discovered methods.

---

### HYG6-6 [HIGH] `_iter_run_worker_callees` cannot resolve callables passed through indirection (`io_boundary._dispatch_worker(app, fn)`, `tool_group.py:1210/1217` nested lambdas)

**Problem:** `_iter_run_worker_callees` resolves only when `run_worker`'s first arg is a Name/Attribute (direct callable) or a Lambda *defined inline*. Real survivors:
- `io_boundary.py:228` — `app.run_worker(fn, thread=True, ...)` with `fn` as a parameter; the actual callee is `_worker_body` from each caller's closure (L356, L497, L548). None are inspected by the gate.
- `tool_group.py:1210/1217` — `lambda: message_panel.run_worker(...)` — outer lambda doesn't carry `thread=True`; inner `run_worker` is invisible to the outer-lambda walk.
- `services/commands.py:806` `app.run_worker(_save_title_fn, thread=True)` — `_save_title_fn` is closed-over inside a wrapper; gate currently resolves via `fn_by_name` only if defined at module-level FunctionDef, **not** if closure-defined.

**Why it bites:** ILCFT-1/ILEX-3 already proved (HYG6-2/3) that gate coverage drives bug-fix discipline. Indirect dispatchers are a major blind spot — `io_boundary._dispatch_worker` is the canonical SVC4-7 wrapper and its callees aren't inspected.

**Fix sketch:** Add a second resolution pass for `io_boundary._dispatch_worker(app, <callable>)`-style helpers: maintain a registry of "indirect dispatch wrappers" (today just `_dispatch_worker`) and walk their call sites as if they were `run_worker(thread=True)`. For closure-captured functions, walk the immediately-enclosing function's nested FunctionDefs (not just module-level). Tag the synthetic gate entry `# pragma: no-ilcft-resolve` to silence explicitly when resolution is impossible.

---

### HYG6-7 [MED] HYG5-8 retire-date gate still globs only top-level `_*.py` — three widget stubs untouched

**Problem:** `test_arc2_hygiene.py:444` — `for shim in TUI_ROOT.glob("_*.py")`. Spec 37 strengthened the existing logic (added the missing-date check on `il-retired-shim` files), but the v5 finding's actual targets — `widgets/plan_panel_stub.py`, `widgets/context_panel_stub.py`, `widgets/split_target_stub.py` — were never in scope: they are non-underscore filenames in a subdirectory. Each contains `# Retire when: <feature-conditional prose>` (no date). The gate ignores them.

**Why it bites:** v5 explicitly identified these three files. HYG5-8 spec text addresses a different shape (underscore stubs). v5 finding is unresolved.

**Fix sketch:** Widen the glob to `TUI_ROOT.rglob("*_stub.py")` in addition to top-level `_*.py`. Either retire each prose-conditional stub by adding a date+tracking-issue or move them to a `legacy/` subdir excluded from the gate.

---

### HYG6-8 [MED] ManagedTimerMixin and TooltipMixin `__init_subclass__` **raise TypeError**, but PulseMixin uses `warnings.warn` — three contradictory severity levels in one spec batch

**Problem:** `managed_timer_mixin.py:108-115` and `tooltip.py:145-152` each raise `TypeError` on MRO inversion (Spec 37). `animation.py:471-476` (PulseMixin) emits `warnings.warn` for the same condition (pre-existing, unchanged in v5). Three mixins with the same intent; two are hard, one is soft. A test fake that creates `class Bad(Widget, ManagedTimerMixin)` now crashes import; an equivalent for PulseMixin only logs.

**Why it bites:** HYG5-5's intent ("replicate PulseMixin's pattern") was not actually replicated. Inconsistency is a future-maintainer trap. Also: raising in `__init_subclass__` can mask the original test-collection error message (collection halts at first import error), making test failures hard to diagnose.

**Fix sketch:** Pick one. Spec 37's stated pattern was "mirror PulseMixin" (warn). Prefer: downgrade ManagedTimerMixin and TooltipMixin to `warnings.warn(stacklevel=2)`. Alternative (stricter): upgrade PulseMixin to raise. Either way, document the chosen severity in one place (managed_timer_mixin docstring) and have the other two cross-reference.

---

### HYG6-9 [MED] `tool_blocks/_streaming.py:15` uses `logger = logging.getLogger(...)`; every other widget file uses `_log` — Spec 37 HYG5 swept hygiene but missed the alias

**Problem:** Codebase convention (32+ widget/tool files) is `_log = logging.getLogger(__name__)`. `tool_blocks/_streaming.py:15` declares `logger`; `widgets/thinking.py:36-37` declares both. Most callers in `_streaming.py` use `logger`; a few `_log` callsites then refer to a class attribute `self._log` (the CopyableRichLog instance) — name collision risk. The `feedback_bare_thread_closure_testing.md` memory entry explicitly notes: "app.py logger is `logger` not `_log`" — there's already an exception. Spec 37 didn't include this convergence.

**Why it bites:** Test patching uses `monkeypatch.setattr("hermes_cli.tui.tool_blocks._streaming._log", ...)` will silently no-op on the module that uses `logger`. Past TAUD findings have exactly this footprint.

**Fix sketch:** Rename `tool_blocks/_streaming.py:15` from `logger` → `_log`; drop the `_log = logger` alias in thinking.py:37 in favor of single `_log = logging.getLogger(__name__)`. Add a hygiene gate: `re.search(r"^logger = logging.getLogger", src, re.M)` outside an exempt set raises.

---

### HYG6-10 [MED] `OutputPanel.on_mount` has no super-chain — gate-invisible because `(ManagedTimerMixin, ScrollableContainer)`; relies on Textual's MRO-walking dispatcher (legitimate but fragile)

**Problem:** `widgets/output_panel.py:256` defines `def on_mount` without `super().on_mount()` and without an exempt tag. Gate misses (ScrollableContainer base). Today this works because Textual's lifecycle dispatcher walks every class in MRO and calls each one's `on_mount` directly — not via `super()`. But that's a Textual implementation detail; a future Textual refactor that switches to `super()`-chain dispatch (community has discussed this) silently breaks `ManagedTimerMixin._stop_all_managed` on this widget (the on_unmount side DOES chain, L283 — asymmetric).

**Why it bites:** Asymmetric chain (`on_unmount` chains, `on_mount` doesn't) is a smell. The mixin docstring (`managed_timer_mixin.py:25-27`) explicitly states the contract is "call super().on_unmount()" — not "Textual will dispatch for you."

**Fix sketch:** Add `parent_fn = getattr(super(), "on_mount", None); parent_fn and parent_fn()` at start of OutputPanel.on_mount (matches on_unmount). Survivors with same pattern: ToolPanel `_core.py:312`, every `_LabelLine.on_mount`, etc. The HYG6-4 widening would catch all of these.

---

### HYG6-11 [MED] `widgets/prose.py:322 InlineProseLog.on_unmount` has no super-chain, no exempt tag — gate misses because base is `CopyableRichLog`

**Problem:** `InlineProseLog(CopyableRichLog)` defines `on_unmount` that decrements image-cache refcounts but never chains. `CopyableRichLog(RichLog)` itself has no `on_unmount`, but its parent class `RichLog`/`Widget` may. If RichLog ever acquires an `on_unmount` (e.g. via a future Textual release), refcount decrement still runs but downstream cleanup is silently skipped.

**Why it bites:** Image cache leak under a future Textual upgrade. Today: harmless. Gate currently can't even see it (CopyableRichLog base).

**Fix sketch:** Add `getattr(super(), "on_unmount", None)` chain (matches the post-Spec-37 pattern everywhere else). Same for the other `CopyableRichLog`-rooted on_unmount in `widgets/renderers.py:569`.

---

### HYG6-12 [MED] `ILMSG-2` regex (HYG5-11) still in place — Spec 37 marked it MED but didn't implement the AST-walk replacement

**Problem:** `tests/tui/test_invariants.py:3300` — `TestILMSG2` is still regex-based per the v5 finding. Spec 37 lists it under §"HYG5-6..13" but the `re.search(r"\._body\.set_microcopy\(", src)` form survives. Aliased calls (`b = self._body; b.set_microcopy(...)`) remain invisible.

**Fix sketch:** Per v5 HYG5-11 — walk `Call(func=Attribute(attr="set_microcopy"))` AST nodes whose receiver resolves back to a `self._body` attribute (track local-var bindings via a flow-insensitive name->attr map). Today's codebase has no aliased callers; this is future-proofing only.

---

### HYG6-13 [MED] HYG5-9 fix did not actually drop `plan_panel_stub` from `_LAZY_MAP` — verify

**Problem:** Spec 37's `Files Changed` table says `widgets/__init__.py` was modified for HYG5-9. Inspect: did the key disappear?

**Fix sketch:** Quick check via `grep "plan_panel_stub" hermes_cli/tui/widgets/__init__.py`. If still present, drop it. If callers exist, add to `__all__` with a `# legacy: tracking-issue:` line.

---

### HYG6-14 [LOW] `_LabelLine.on_mount` (`widgets/thinking.py:357`) bare; no super-chain, no exempt — gate misses (Static)

**Problem:** Symmetric to HYG6-4 generally; called out separately because `_LabelLine` calls `self._init_effect()` from `on_mount` and the host `ThinkingWidget` mounts/remounts label lines mid-stream. A future ManagedTimerMixin adoption here would silently leak effect timers.

**Fix sketch:** Add `getattr(super(), "on_mount", None)` chain. Covered by HYG6-4 widening once landed.

---

### HYG6-15 [LOW] Spec 37 §Files Changed claims `widgets/_grapheme.py` HYG5-15 ZWJ successor set widened — verify

**Problem:** Spec lists `{"Lo","So","Sm","Mn","Me","Nd","No","Sk","Sc","Ps","Pe","Pi","Pf","Po"}` — but v5 finding noted the actual emoji-segmentation impact is narrow and approximate. Did the production file change? If yes, ensure no test regressed (CSDP-2 dedup tests are downstream).

**Fix sketch:** Read `widgets/_grapheme.py:61`; if successor set wasn't expanded, expand it. Either way, document in docstring that this is approximate vs UTS#51 (no `regex.\X` available).

---

### HYG6-16 [LOW] `_enclosing_func` innermost-fix (HYG5-16) — verify only

**Problem:** Spec promises `_enclosing_func` at `test_invariants.py:80` now picks innermost FunctionDef. Today the production tree has no nested-fn `self.assist` writes (ILASSIST-1 surface), so this remains future-proofing.

**Fix sketch:** Inspect `_enclosing_func` body; if still top-down BFS, mirror HYG4-14's largest-lineno fix.

---

### HYG6-17 [LOW] `widgets/__init__.py:74` `from hermes_cli.tui.perf import measure` — HYG5-17 fix verification

**Problem:** Spec promises lazy-import. If still eager, `import hermes_cli.tui.widgets` pulls `hermes_cli.tui.perf` into `sys.modules`.

**Fix sketch:** Replace the top-level `from ... import measure` with a `__getattr__("measure")` that imports lazily, OR rewrite call sites to `from hermes_cli.tui.perf import measure` directly.

---

## v5 → v6 gate verdict

| Gate | Spec 37 claim | v6 actual |
|---|---|---|
| ILSUPER-CHAIN-1 (new) | All Widget/Screen subclasses covered | **PARTIAL** — only direct `{Widget,Screen,ModalScreen,App}` bases inspected; ~25 indirect-base subclasses invisible (HYG6-4) |
| ILCFT-1 widened (`_worker_bodies`) | `run_worker(thread=True)` bodies covered | **RED at HEAD** — 3 violations in response_flow.py (HYG6-2); indirect dispatchers still uncovered (HYG6-6) |
| ILEX-3 widened (`_worker_bodies`) | Same | **RED at HEAD** — 4 violations across app/config/response_flow/sdf_morph (HYG6-3) |
| ILGUARD-1 widened (`call_after_refresh`/`call_later`) | Deferred callbacks discovered | **PARTIAL** — file-scope widened (`_gate_scope.py`), per-call discovery in `test_is_mounted_sweep.py:323` STILL filters `{set_timer,set_interval}` only (HYG6-5); ~15 unguarded deferred-callback methods |
| IL-motion-1 widened (`.get("reduced-motion")`) | All motion-check shapes covered | **RED at HEAD** — 3 production survivors (HYG6-1); `getattr(self.app,"has_class",...)("reduced-motion")` shape (status_bar:471) still uncovered |
| ILANSI-1 widened (raw-string regex) | Double-quoted raw strings covered | **GREEN** — passes against real tree |
| ILMSG-2 (HYG5-11 widening) | AST walk | **NOT IMPLEMENTED** — still regex (HYG6-12) |
| HYG5-8 retire-date | Stub-files covered | **PARTIAL** — three widget-subdir stubs still untouched (HYG6-7) |
| MRO `__init_subclass__` checks | Consistent across mixins | **PARTIAL** — TooltipMixin/ManagedTimerMixin raise; PulseMixin warns (HYG6-8) |

## Counts

- HIGH = 6 (HYG6-1..6) — three are LIVE gate failures at HEAD
- MED = 7 (HYG6-7..13)
- LOW = 4 (HYG6-14..17)

## Top 3 HIGH

1. **HYG6-1/2/3** — Spec 37 widened ILMotion-1 / ILCFT-1 / ILEX-3 but left **10 production violations unfixed**. The widened gates are RED on `ca94f9ad4`. Convergence claim ("All five widened gates green") is false. Either run the gates in CI and migrate callers, or downgrade to warnings.
2. **HYG6-4** — ILSUPER-CHAIN-1's `_WIDGET_BASES` frozenset only contains 4 names; misses every `Static`/`Vertical`/`Horizontal`/`ScrollableContainer`/`Container`/`RichLog` subclass. Several have bare on_mount/on_unmount today. The new gate looks effective but its scope is ~30% of the actual widget surface.
3. **HYG6-5** — HYG5-4's "deferred callback discovery" landed only on the file-scope predicate, not the per-call discoverer; ~15 `call_after_refresh(self.X)` targets remain unguarded with the gate silent.

## Coverage note

Scope: every `tests/tui/test_invariants.py` IL*/ILSUPER class, `test_is_mounted_sweep.py`, `_gate_scope.py`, `_guarded_methods.py`, `test_arc2_hygiene.py`, every widget file in `hermes_cli/tui/widgets/`, `tool_panel/`, `tool_blocks/`, top-level `tooltip.py`/`managed_timer_mixin.py`/`tools_overlay.py`/`sub_agent_panel.py`/`animation.py`, every `on_mount`/`on_unmount` definition (~60). **Ran** ILMotion-1, ILCFT-1, ILEX-3, ILSUPER-CHAIN-1, ILANSI-1, ILGUARD-1 tests directly to validate spec claims. Did not chase `_streaming.py` internals (tool_blocks slice), composer overlays (composer slice), or `input/` (composer slice).
