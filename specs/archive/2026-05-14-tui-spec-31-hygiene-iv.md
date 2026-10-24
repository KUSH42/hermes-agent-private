# TUI Spec 31 — Hygiene IV: Gate-scope widening + lazy-shim hardening

**Date:** 2026-05-14
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md` — theme 3 ("Invariant gates with scope holes, again")
**Audit slice:** `/home/xush/.hermes/audit-v4-2026-05-14/hygiene_widgets.md` (HYG4-1..17)
**Prior:** Spec 25 (`2026-05-14-tui-spec-25-hygiene-iii.md`, commit `ccda84c22`)
**Severity:** HIGH (HYG4-1..6); MED (HYG4-7..13); LOW (HYG4-14..17) → HIGH=6, MED=7, LOW=4
**Test file:** `tests/tui/test_hygiene_iv.py`
**Estimated tests:** ~28 new stubs in `test_hygiene_iv.py` + 3 gate rewrites in `test_invariants.py` + 1 in `tests/tui/test_arc2_hygiene.py` + 1 in `tests/tui/_guarded_methods.py`

**Capstone note:** This spec is the v4 capstone for the hygiene-widgets slice. If Specs 26-30 add new invariant gates (ILSTREAM-1, ILAXIS-1, ILMCP-1, ILSKIN-1, ILPICKER-1, ILMODAL-1, ILTIMER-2, etc.), each MUST adopt the GS-1 auto-discovery helper from §Refactor GS-1 below rather than re-introducing hand-curated owner lists. The §Refactor GS-1 helper is the single source of truth for "files in scope" going forward.

---

## Summary

Every v3 hygiene fix that widened a gate left at least one scope hole behind.
Three gates (ILTIMER-1, ILCFT-1, ILGUARD-1) still rely on hand-curated owner
lists or naive enclosure checks that pass survivors of the very issues they
were meant to catch. The PEP 562 lazy-shim added in Spec 25 (HYG3-4) was
landed without coordinating with the ARC2-17 (`__all__`) and ARC2-3 (cross-
sub-pkg private) gates — the shim's `__getattr__` exposes ~25 underscore
names and quietly defeats both.

This spec is a **meta-spec**: it does not add a new gate. It audits the
existing gates for scope holes and lifts gate-scope from "hand-curated lists"
to "auto-discovered." Sub-themes:

- (a) `__getattr__` PEP-562 lazy-shim sneaks private names past the
  `__all__`-only gate (HYG4-1, HYG4-6, HYG4-11).
- (b) ILTIMER-1, ILCFT-1, ILGUARD-1 each scope-bound to a small file list —
  must auto-discover via predicate (HYG4-2, HYG4-3, HYG4-4, HYG4-14, HYG4-15).
- (c) Widget lifecycle survivors that v3 missed because the gates were narrow
  (HYG4-5, HYG4-7, HYG4-8, HYG4-9, HYG4-10, HYG4-12).
- (d) Documentation / convention drift (HYG4-13, HYG4-16, HYG4-17).

Land the gate widenings (Phase 1) first; producer fixes (Phase 2+) ride on
the widened gate signal.

---

## HYG4-1 [HIGH] ARC2-17 / HYG3-5 gate is bypassed by widgets `__getattr__` lazy resolution

### Problem

`hermes_cli/tui/widgets/__init__.py:210-222` defines a PEP 562 `__getattr__`
that resolves any key in `_LAZY_MAP`, including ~25 underscore-prefixed
names: `_CopyBtn`, `_fade_rule`, `_layout_chips`, `_render_attachment_thumb`,
`_size_str_for_path`, `_size_suffix`, `_EchoBullet`, `_BAR_EMPTY/_FILLED/
_WIDTH/_SEP`, `_STREAMING_PROMOTE_PRIORITY`, `_ATTACHMENT_CSS_DEFAULTS`,
`_check_attachment_tokens`, `_get_attachment_css_vars`, `_build_hints`,
`_build_streaming_hint`, `_clear_hint_cache`, `_hint_cache`, `_hint_to_text`,
`_hints_for`, `_extract_domain`, `_truncate`, `_CrossSessionResult`,
`_ModeBar`, `_SearchResult`, `_TurnEntry`, `_build_cross_session_label`,
`_build_result_label`, `_escape_markup`, `_extract_snippet`,
`_highlight_spans`, `_substring_search`, `_turn_result_label`,
`_clear_thinking_reserve`, `_stream_effect_cfg`, `_NPChar`, `_NPIdleBeat`,
`_NPState`, `_lerp_hex`, `_NP_ACTIVE_COLOR`, `_NP_DECRYPT_COLOR`,
`_NP_DIM_COLOR`, `_NP_ERROR_COLOR`, `_NP_IDLE_COLOR`, `_NP_POOL`.

`tests/tui/test_arc2_hygiene.py::test_no_private_names_in_all_exports`
inspects `mod.__all__` only, so `from hermes_cli.tui.widgets import
_CopyBtn` still resolves at runtime:

```
$ python -c "import hermes_cli.tui.widgets as w; print(w._CopyBtn)"
<class 'hermes_cli.tui.widgets.renderers._CopyBtn'>
```

### Why it bites

ARC2-17's stated goal is "underscore-prefix convention is the only thing
separating intentional API from accident." Spec 25 added `__all__` but left
this back door wide open. v3 HYG3-5 is partial regression.

### Fix

Adopt §Refactor GS-2 in this spec (`__getattr__` respects `__all__`).
The shim raises `AttributeError` for names not in `__all__` even if they
are in `_LAZY_MAP`. Private keys remain in `_LAZY_MAP` only as a lookup
table for internal owner-module resolution by other widget submodules; the
package-level `from hermes_cli.tui.widgets import _X` form must fail.

Migrate the ~3 internal callers that today rely on `_CopyBtn` / `_fade_rule` /
`_clear_thinking_reserve` resolved through the widgets package (grep
`from hermes_cli.tui.widgets import _` after Phase 1 — count must reach 0).

### Tests (2)

- `test_underscore_name_not_resolvable_via_widgets_pkg` — parametrize over
  `["_CopyBtn", "_SearchResult", "_clear_thinking_reserve", "_fade_rule",
  "_stream_effect_cfg"]`; assert `getattr(widgets, name)` raises
  `AttributeError`.
- `test_no_private_keys_in_widgets_all` — `assert not any(n.startswith("_")
  for n in widgets.__all__)`. (Redundant with the existing
  `test_no_private_names_in_all_exports` but explicit for regression
  resistance.)

---

## HYG4-2 [HIGH] ILTIMER-1 gate is scoped to `services/*.py` only — every widget/overlay/tool-block bare `set_timer` slips through

### Problem

`tests/tui/test_invariants.py::TestILTimer1Gate.test_iltimer_1_clean_in_services`
iterates `services_dir.glob("*.py")` exclusively (line ~4852 in the current
file). Bare callers under `widgets/`, `overlays/`, `tool_blocks/`, and
top-level `tui/` are uncovered. Survivors (no `_register_timer`/`_track_timer`
wrapper, no exempt tag), verified by grep:

| File:line | Site |
|---|---|
| `widgets/output_panel.py:229` | `self.set_timer(2.0, self._force_width_ready_fallback)` |
| `widgets/output_panel.py:411` | `self.set_timer(0.20, lambda: _clear_thinking_reserve(tw))` |
| `widgets/image_bar.py:84` | `self.set_interval(1/fps, _step)` |
| `tooltip.py:70` | `TooltipMixin.set_timer(...)` (mixin) |
| `widgets/nameplate.py:197, 585, 606` | `set_interval` / `set_timer` (ad-hoc) |
| `tool_blocks/_streaming.py:293, 352, 390, 739, 943, 973` | streaming pacers |
| `widgets/bash_output_block.py:78` | bash chip pacer |
| `overlays/interrupt.py:443, 945, 1079` | interrupt overlays |
| `overlays/_legacy.py:426` | legacy modal |
| `tools_overlay.py:425, 436` | tools list |
| `completion_list.py:222, 303` | completion list |
| `tool_panel/_footer.py:370` | tool footer |
| `session_widgets.py:322` | session list |
| `tool_group.py:695, 1184` | tool group panel |
| `drawbraille_overlay.py:744, 923` | drawbraille overlay |
| `response_flow.py:1425` | response flow |
| `character_pacer.py:109` | character pacer |

### Why it bites

Timer leak / unmount-race surface for every widget timer. Same bug class
as Spec 17 WID2-1..21 fixes — but unenforced outside services.

### Fix — adopt GS-1 auto-discovery + migrate sites

1. Adopt §Refactor GS-1: replace `test_iltimer_1_clean_in_services` with
   `test_iltimer_1_tui_wide` that uses
   `_collect_scoped_files(_has_set_timer_or_set_interval)` to discover all
   files containing `set_timer` / `set_interval` AST `Call` nodes.
2. Keep the existing `_check_file` logic; it correctly distinguishes
   canonical helpers and exempt tags.
3. Producer-side: for each surviving site listed above, EITHER wrap with
   `_track_timer` / `_register_timer` (preferred for widgets that already
   inherit `ManagedTimerMixin`) OR add `# il-timer-exempt: <reason>` on
   the same line. Recommendation: wrap as default; tag only when the timer
   is one-shot AND the callback is is_mounted-guarded AND no widget churn
   path can reach it.
4. Specific sites that need migration (not exemption) because the callback
   touches `self.app` / mutates DOM:
   - `widgets/output_panel.py:229` — see HYG4-5 (register + cancel on
     unmount + is_mounted guard in callback).
   - `widgets/image_bar.py:84` — see HYG4-12 (add `on_unmount` to stop the
     shimmer interval).
   - `widgets/nameplate.py:197/585/606` — see HYG4-8 (cross-widget
     teardown guard).
   - `tooltip.py:70` — see HYG4-7 (mixin `on_unmount`).

### Tests (3)

- `test_iltimer_1_uses_gs1_helper` — read `test_invariants.py` source;
  assert `TestILTimer1Gate.test_iltimer_1_tui_wide` is present and calls
  `_collect_scoped_files`. Backstops a partial revert that re-narrows the
  scope to `services/`.
- `test_iltimer_1_synthetic_widget_violation` — same pattern as the
  existing `test_iltimer_1_synthetic_violation` but write the bad file
  under a `widgets/` path; assert the gate flags it.
- `test_iltimer_1_widget_sites_clean_or_exempt` — list-snapshot
  regression: run `_collect_scoped_files(_has_set_timer)` against the live
  tree, scan with `_check_file`, assert returned offenders list is empty.

---

## HYG4-3 [HIGH] ILCFT-1's `in_try` test passes any `try` enclosure — does NOT enforce `safe_call_from_thread` as canonical

### Problem

`tests/tui/test_invariants.py::TestILCFT1Gate._check_file` (lines ~4444-4496).
The compliance check is:

```python
in_try = any(
    isinstance(n, ast.Try)
    and hasattr(n, "end_lineno")
    and n.lineno <= lineno <= n.end_lineno
    for n in ast.walk(node)
)
```

A bare `self.app.call_from_thread(...)` wrapped in ANY `try/except` passes,
regardless of whether the except handler distinguishes
`NoActiveAppError`/`RuntimeError on shutdown` from the worker's domain
exceptions. So:

- `widgets/media.py:186` — bare `self.app.call_from_thread(self._on_ready,
  ...)` inside `try/except Exception: _log.exception(...)`. PIL-decode
  exception AND shutdown race collapse into the same handler; the
  `safe_call_from_thread` helper exists precisely to separate them.
- `widgets/prose.py:433` — bare `self.app.call_from_thread(self.refresh)`
  inside `try/except Exception`.
- `widgets/code_blocks.py:370` — bare `self.app.call_from_thread(
  self._on_mermaid_rendered, ...)` inside a `try` (the HYG3-10 fix dropped
  the direct fallback call but kept the bare form in the mounted branch).

### Why it bites

EXC-V2's stated invariant ("`safe_call_from_thread` is the canonical
boundary between `@work(thread=True)` and the event loop") is not enforced.
New worker bodies pass with any sloppy `try/except Exception`. Diagnostic
muddling: shutdown noise mixes with render exceptions.

### Fix — tighten the gate

1. Replace the `in_try` predicate. New compliance rule:
   ```python
   # A call_from_thread invocation is canonical iff the immediate Call.func
   # is Name("safe_call_from_thread"). The bare ".call_from_thread"
   # attribute form is non-canonical and must carry # il-cft-exempt.
   ```
2. Update `_check_file`: instead of flagging `node.func.attr ==
   "call_from_thread"` only when not `in_try`, flag every occurrence whose
   `node.func` is `Attribute(attr="call_from_thread")` and the same-line
   text lacks `il-cft-exempt`.
3. Keep `TestILCFT1GateWidened` as-is (it uses the same logic on a
   different scoped set).
4. Producer-side migrations (also see HYG4-9):
   - `widgets/media.py:186` → `safe_call_from_thread(self.app,
     self._on_ready, ctrl, thumb_path)`.
   - `widgets/prose.py:433` → `safe_call_from_thread(self.app, self.refresh)`.
   - `widgets/code_blocks.py:370` → `safe_call_from_thread(self.app,
     self._on_mermaid_rendered, rendered)`.

### Tests (3)

- `test_ilcft_1_synthetic_bare_in_try_flagged` — synthetic:
  ```python
  @work(thread=True)
  def f(self):
      try:
          self.app.call_from_thread(self.refresh)
      except Exception:
          pass
  ```
  Today: passes. After fix: must be flagged.
- `test_ilcft_1_synthetic_safe_helper_clean` — same body but call
  `safe_call_from_thread(self.app, self.refresh)`; gate passes.
- `test_widget_workers_use_safe_helper` — run the gate against the live
  tree; assert media/prose/code_blocks migrations landed.

---

## HYG4-4 [HIGH] ILGUARD-1 is a hand-curated 10-method registry — does not auto-grow

### Problem

`tests/tui/_guarded_methods.py:3-14` is a static list of 10 `(module, class,
method)` tuples. `tests/tui/test_is_mounted_sweep.py:229-242` enforces the
`if not self.is_mounted: return` first-statement rule only for those 10
entries. New `watch_*` handlers, deferred `set_timer` callbacks, and
`on_*_ready` worker-callbacks do not get added unless a developer remembers
to update the registry. Spec 06's design assumes the registry is the
source of truth — but there is no AST sweep that *discovers* candidates.

Survivors I verified:
- `widgets/output_panel.py:_force_width_ready_fallback` (timer callback
  from L229) touches `self.app._startup_output_panel_width` without
  guard — not in registry.
- `widgets/plan_panel.py:_do_hide_active` (timer callback from L648) —
  registry covers `_on_collapse_changed` but not the timer callback.

### Fix — adopt GS-1 + discovery sweep

1. Adopt §Refactor GS-1: `_collect_scoped_files(_has_timer_callbacks)` to
   discover all files that pass a bound method as the second arg of
   `set_timer` / `set_interval` / `call_after_refresh`.
2. New AST sweep in `test_is_mounted_sweep.py`:
   `test_discovered_timer_callbacks_guarded_or_registered` — for each
   discovered `(class, method)` pair, assert either:
   - The method is in `GUARDED_METHODS`, OR
   - The method's first statement is `if not self.is_mounted: return`, OR
   - The site carries `# il-guard-exempt: <reason>` on the timer line.
3. Migrate the two surviving callbacks above into compliance (prepend
   is_mounted guard + add to registry).

### Tests (3)

- `test_ilguard_1_discovery_synthetic` — synthesise a temp module with
  `class W: def __init__(self): self.set_timer(1.0, self._cb); def
  _cb(self): self.refresh()` — assert the sweep flags `_cb` as
  unguarded-and-unregistered.
- `test_ilguard_1_force_width_callback_registered` — assert
  `("hermes_cli.tui.widgets.output_panel", "OutputPanel",
  "_force_width_ready_fallback")` is in `GUARDED_METHODS` OR the method
  first-statement is the is_mounted guard.
- `test_ilguard_1_plan_panel_do_hide_active_registered` — same for
  `PlanPanel._do_hide_active`.

---

## HYG4-5 [HIGH] `_force_width_ready_fallback` writes to `self.app` after potential unmount

### Problem

`hermes_cli/tui/widgets/output_panel.py:229` schedules a 2-second timer in
`on_mount`. `_force_width_ready_fallback` (L242-252) directly accesses
`self.app._startup_output_panel_width` with no `is_mounted` guard.
`OutputPanel.on_unmount` (L239) clears the `Event` but does NOT cancel the
timer (it isn't stored on the instance). If the host removes `OutputPanel`
within the 2-second window — session swap during startup — the callback
runs against an unmounted widget; `self.app` raises `NoActiveAppError` or
mutates the wrong screen.

### Why it bites

Identical to TAUD-2 widget-lifecycle-teardown findings. Survived prior
audits because ILTIMER-1 is services-only (see HYG4-2). Once HYG4-2
widens, this surfaces as a real gate violation.

### Fix

1. L229: assign + register:
   ```python
   self._width_fallback_timer = self._register_timer(
       self.set_timer(2.0, self._force_width_ready_fallback)
   )
   ```
   `OutputPanel` must inherit `ManagedTimerMixin` (verify; if not,
   add it — `_register_timer` is the contract).
2. `on_unmount`: stop and clear the timer reference (the mixin's
   `_stop_all_managed` handles it — but add an explicit `try: self._width_fallback_timer.stop() except Exception: ...` for symmetry with the explicit-state pattern in other widgets).
3. `_force_width_ready_fallback`: prepend
   ```python
   if not self.is_mounted:
       return
   ```
4. Add `("hermes_cli.tui.widgets.output_panel", "OutputPanel",
   "_force_width_ready_fallback")` to `GUARDED_METHODS`.

### Tests (2)

- `test_force_width_fallback_unmount_safe` — mount `OutputPanel` in a
  Textual `run_test` app; immediately remove the panel before the 2s
  deadline; advance the event loop by 2.1 s; assert no exception logged
  and `app._startup_output_panel_width` unchanged.
- `test_force_width_fallback_in_guarded_methods` — assert the tuple is in
  `GUARDED_METHODS`.

---

## HYG4-6 [HIGH] `_LAZY_MAP` re-exports submodule private names — partial undo of ARC2-3 boundary

### Problem

`widgets/__init__.py:158-172` lists `_CrossSessionResult`, `_ModeBar`,
`_SearchResult`, `_TurnEntry`, `_build_cross_session_label`,
`_build_result_label`, `_escape_markup`, `_extract_snippet`,
`_highlight_spans`, `_substring_search`, `_turn_result_label` — all
defined in `widgets/overlays.py`. They are not in `__all__` (good), but
ARC2-3 wants cross-pkg private imports BLOCKED. With the lazy shim alive,
a caller writes `from hermes_cli.tui.widgets import _SearchResult` and the
ARC2-3 gate sees `widgets` as the source — same-subpkg from the importer's
POV if the importer is in `widgets`, latent-trap if it's elsewhere.

### Why it bites

v3 HYG3-2 fix partially undone by the v3 HYG3-4 lazy-shim landing. Same
class as HYG4-1 but specific to ARC2-3 boundary semantics.

### Fix

Coupled with HYG4-1. After §Refactor GS-2 lands (shim respects `__all__`),
package-level resolution of these underscore names raises `AttributeError`.
Then strip the underscore-prefixed keys from `_LAZY_MAP` entirely (they
are dead code post-GS-2 — `__getattr__` will refuse them, and there is no
internal caller that goes `widgets._SearchResult`; verify via
`grep -rn "widgets\._[A-Z]"` before deletion).

Callers that genuinely need these private names import from the owner
submodule directly (`from hermes_cli.tui.widgets.overlays import
_SearchResult`) — which ARC2-3 catches if the importer is outside the
`widgets` subpkg.

### Tests (1)

- `test_lazy_map_has_no_underscore_keys` — AST: parse
  `widgets/__init__.py`; locate the `_LAZY_MAP` assignment; assert no key
  starts with `_`.

---

## HYG4-7 [MED] `TooltipMixin.set_timer` is bare; mixin docstring encourages compose without ManagedTimerMixin

### Problem

`hermes_cli/tui/tooltip.py:70` — `self._tooltip_timer = self.set_timer(
self._TOOLTIP_DELAY, self._show_tooltip)`. The mixin is composed onto
arbitrary widgets without requiring `ManagedTimerMixin`. Cleanup is partly
manual (L65-69, L77-82 call `.stop()` on enter/leave), but if the host
widget unmounts while a timer is pending and `on_mouse_leave` never fires,
the callback runs on an unmounted host.

### Why it bites

`TooltipMixin` is applied to many widgets. One missing teardown path
leaks. Same class as HYG4-12.

### Fix

Add `on_unmount` to `TooltipMixin` (Textual calls every mixin's
`on_unmount` in MRO order):

```python
def on_unmount(self) -> None:
    if getattr(self, "_tooltip_timer", None) is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer stop on unmount failed", exc_info=True)
        self._tooltip_timer = None
    self._dismiss_tooltip()
```

Tag the `set_timer` site (L70) with `# il-timer-exempt: tooltip-mixin
on_unmount cancels` to satisfy HYG4-2's widened gate.

### Tests (2)

- `test_tooltip_mixin_on_unmount_stops_timer` — compose `TooltipMixin`
  onto a stub Widget; mount; trigger `on_mouse_enter`; remove widget
  before delay; assert `_tooltip_timer` is None and no callback exception
  propagates.
- `test_tooltip_set_timer_exempt_tag_present` — read `tooltip.py:70`;
  assert the line contains `il-timer-exempt`.

---

## HYG4-8 [MED] `AssistantNameplate._advance` calls `.refresh()` on potentially-unmounted linked rule

### Problem

`widgets/nameplate.py:197, 585, 606` — `_timer` and `_idle_beat_timer` are
managed manually via `_set_timer_rate` and `_schedule_next_beat`.
`on_unmount` (L221) calls `_stop_all_idle_timers` (L615) which stops both
— good. But `_advance` (L239) calls `self._linked_rule.refresh()` from
inside the tick callback. If the linked rule unmounts independently of the
nameplate, `_advance` keeps firing and refreshing a stale widget.

### Why it bites

Linked-rule lifetime is not bound to nameplate lifetime; cross-widget
teardown race. Same class-of-bug as HYG4-5 / HYG4-12.

### Fix

In `_advance`, before calling `self._linked_rule.refresh()`:

```python
rule = getattr(self, "_linked_rule", None)
if rule is None or not rule.is_mounted:
    return
rule.refresh()
```

Tag the three `set_timer` / `set_interval` sites with `# il-timer-exempt:
nameplate manages _timer/_idle_beat_timer via _stop_all_idle_timers`.

### Tests (2)

- `test_nameplate_advance_stale_rule_silent` — mount nameplate + rule in
  `run_test`; call `link_to_rule`; remove rule only; drive `_advance` via
  direct call; assert no exception and the stale rule's `.refresh()` is
  not invoked (mock-spy on it).
- `test_nameplate_timer_sites_exempt_tagged` — read `nameplate.py`; assert
  all three `set_timer/set_interval` lines carry `il-timer-exempt`.

---

## HYG4-9 [MED] `widgets/media.py:186` and `widgets/prose.py:433` use bare `call_from_thread` despite `safe_call_from_thread` available

### Problem

Cross-ref with HYG4-3. Both files import lazily from
`hermes_cli.tui.services._thread_utils` elsewhere but skipped the
migration at the listed lines. The ILCFT-1 `in_try` predicate accepts them
today; the spec intent does not. (`widgets/inline_media.py:276,441` and
`widgets/status_bar.py:1287` DID migrate.)

### Why it bites

Silent regression risk: the next time someone copies the prose/media
pattern, the new copy clears the (un-tightened) gate.

### Fix

Replace each bare `self.app.call_from_thread(...)` with
`safe_call_from_thread(self.app, ...)`. Add an inline comment `# il-cft-
route: safe_call_from_thread` above each migrated line for grep parity
with the HYG3-13 convention.

Coupled with HYG4-3 — after the gate tightens, this section becomes a
gate-flagged producer fix; without HYG4-3, this is best-effort hygiene.

### Tests (1)

- Covered by `test_widget_workers_use_safe_helper` in HYG4-3. Add an
  explicit list-snapshot assertion here: `media.py`, `prose.py`,
  `code_blocks.py` contain zero `Attribute(attr="call_from_thread")` AST
  nodes (the only allowed form is the public `Name("safe_call_from_thread")`).

---

## HYG4-10 [MED] `widgets/_grapheme.py:59` ZWJ joiner allows joining to `Mn` / `Me` combining marks

### Problem

Spec 25 (HYG3-17) widened the post-ZWJ category check to
`{"Lo","So","Sm","Mn","Me"}`. `Mn` (non-spacing combining mark) and `Me`
(enclosing mark) are NOT valid emoji ZWJ-sequence successors per UTS#51 —
only base/symbol classes are. Mn/Me on their own are already swallowed
earlier in the loop. Including them in the post-ZWJ successor set means
`BASE ZWJ Mn` is treated as one cluster when it should be two.

### Why it bites

Edge case but the v3 HYG3-17 test sketch specifically asserted UAX-29
correctness. Spec 25 over-corrected.

### Fix

`widgets/_grapheme.py:59`:

Before:
```python
if unicodedata.category(nxt) in {"Lo", "So", "Sm", "Mn", "Me"}:
```

After:
```python
if unicodedata.category(nxt) in {"Lo", "So", "Sm"}:
```

### Tests (1)

- `test_suffix_grapheme_count_zwj_combining_mark_not_joined` — assert
  `suffix_grapheme_count("a‍́") == 2` (ZWJ followed by combining
  acute U+0301 (Mn) should not join). Today: returns 1.

---

## HYG4-11 [MED] ARC2-3 cross-pkg gate misses cross-subpkg re-exports via top-level `widgets/__init__.py`

### Problem

`tests/tui/test_invariants.py::TestNoCrossPackagePrivateImports.
_imported_subpkg` correctly classifies `hermes_cli.tui.widgets.<x>` as a
`widgets` import. But `from hermes_cli.tui.widgets import _SearchResult`
(where `_SearchResult` lives in `widgets.overlays`) gets
`module="hermes_cli.tui.widgets"` → `imported_subpkg="widgets"`. If the
importer is in `widgets/` (same subpkg), the gate's
`importer_subpkg != imported_subpkg` clause does not fire. If the
importer is elsewhere, the gate fires — but the lazy shim makes this an
inviting future-import path.

### Why it bites

Reduces gate signal-to-noise — the lazy shim creates new importable paths
the gate has to keep up with.

### Fix

Coupled with HYG4-1 + HYG4-6. After GS-2 lands and `_LAZY_MAP`'s
underscore keys are stripped (HYG4-6), this latent path is closed by
construction: the package-level `from hermes_cli.tui.widgets import
_SearchResult` raises `AttributeError`, so the import literally fails;
the only working form is `from hermes_cli.tui.widgets.overlays import
_SearchResult`, which ARC2-3 catches.

No additional gate change needed in this finding — verifying coupling.

### Tests (1)

- `test_arc2_3_lazy_shim_does_not_create_evasion` — adversarial: parse
  `widgets/__init__.py:_LAZY_MAP`; assert no underscore-prefixed value
  leaks (already covered by HYG4-6's
  `test_lazy_map_has_no_underscore_keys`). Optionally: synthesise a fake
  importer in `tool_blocks/` doing `from hermes_cli.tui.widgets import
  _SearchResult` and assert it fails import (post-GS-2).

---

## HYG4-12 [MED] `ImageBar._shimmer_step` has no `on_unmount` to stop the shimmer interval

### Problem

`hermes_cli/tui/widgets/image_bar.py:84` —
`self._shimmer_timer = self.set_interval(1/fps, _step)`. `ImageBar`
inherits from `AttachmentBar`; neither defines `on_unmount`. The shimmer
interval relies on the inner `_ticks_remaining[0] <= 0` countdown OR an
explicit `_shimmer_stop` call. If the widget unmounts mid-shimmer (session
swap), Textual auto-stops the timer at unmount — but a tick already in
flight on the event loop can race; `_step` captures `self` and calls
`self.refresh()`, `self._static_content = base_text` on a (potentially)
unmounted instance.

### Why it bites

Textual's auto-stop happens at unmount but in-flight ticks can race.
WID2-12 doc-comment in `status_bar.py:668` flagged the same dependency;
this site is undocumented.

### Fix

Add `on_unmount` to `ImageBar`:

```python
def on_unmount(self) -> None:
    self._shimmer_stop()
```

Tag the `set_interval` site (L84) with `# il-timer-exempt: ImageBar
on_unmount calls _shimmer_stop`.

### Tests (2)

- `test_image_bar_unmount_stops_shimmer` — mount `ImageBar` in
  `run_test`; start shimmer; remove widget mid-shimmer; advance one tick;
  assert no exception logged.
- `test_image_bar_set_interval_exempt_tag` — read `image_bar.py:84`;
  assert the line carries `il-timer-exempt`.

---

## HYG4-13 [MED] `SubAgentPanel.set_result_summary` docstring drift after HYG3-8

### Problem

Spec 25 HYG3-8 fixed the class-alias to a dispatcher method. The method
at `sub_agent_panel.py:290` currently has NO docstring, leaving the next
reader with no indication that this is a dispatcher for `set_result_summary_v4`
rather than the original implementation. Without a docstring, the v4 dispatch
path is invisible and invites accidental revert.

### Why it bites

Documentation absence — same class as v3 HYG3-8 latent surprise.

### Fix

Add a docstring to `set_result_summary` at `sub_agent_panel.py:290`:

```python
def set_result_summary(self, summary: Any) -> None:
    """Dispatcher (HYG3-8). Subclasses override `set_result_summary_v4`
    rather than this method to participate in the v4 result-summary path.
    """
    return self.set_result_summary_v4(summary)
```

### Tests (1)

- `test_set_result_summary_docstring_mentions_v4` — `assert "v4" in
  SubAgentPanel.set_result_summary.__doc__`. Backstops a doc revert.

---

## HYG4-14 [LOW] ILTIMER-1 `_enclosing_fn_name` uses AST walk order, not innermost containment

### Problem

`tests/tui/test_invariants.py::TestILTimer1Gate._enclosing_fn_name`
(lines ~4807-4816) iterates `ast.walk(tree)` and returns the FIRST
`FunctionDef`/`AsyncFunctionDef` whose `lineno <= node.lineno <=
end_lineno`. AST walk order is depth-first but not nested-first. For
nested functions, this can return the outer enclosing function when the
inner is the intended scope.

### Why it bites

Latent: no nested-function set_timer site exists today. But the helper is
wrong-in-spirit and surprises future audits that add nested timer
wrappers.

### Fix

After collecting candidates, return the one with the largest `lineno`
(deepest by source position equals innermost in a depth-first nest):

```python
def _enclosing_fn_name(self, node, tree):
    candidates = [
        fn for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and hasattr(fn, "end_lineno")
        and fn.lineno <= node.lineno <= fn.end_lineno
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda fn: fn.lineno)
    return candidates[-1].name  # innermost = largest lineno
```

### Tests (1)

- `test_enclosing_fn_name_returns_innermost` — synthesise:
  ```python
  def outer():
      def inner():
          app.set_timer(1.0, cb)
  ```
  Assert `_enclosing_fn_name` returns `"inner"`, not `"outer"`.

---

## HYG4-15 [LOW] `ILCFT-1` original gate does not skip `_thread_utils.py`; only widened variant does

### Problem

`tests/tui/test_invariants.py::TestILCFT1Gate._check_file` walks the entire
`tui/` tree (post-widening from HYG3-3). The widened variant
`TestILCFT1GateWidened._check_file` skips `services/_thread_utils.py`
(it IS the helper); the original `TestILCFT1Gate` does not have an
explicit skip. Today `_thread_utils.py`'s actual `app.call_from_thread(...)`
invocation lives in a try block so the gate passes — but the exempt rule
is the right modeling.

### Why it bites

Quality only; doc clarity. The two gate variants should agree on
exemptions.

### Fix

In `TestILCFT1Gate._check_file`, at the top:

```python
if path.name == "_thread_utils.py" and path.parent.name == "services":
    return []
```

Or — and this is preferred — collapse `TestILCFT1Gate` and
`TestILCFT1GateWidened` into a single class once HYG4-3 lands (the
widened scope is already tree-wide). Two-class structure is vestigial.

### Tests (1)

- `test_ilcft_1_thread_utils_exempt` — call `_check_file` against
  `services/_thread_utils.py`; assert returns `[]` regardless of internal
  content.

---

## HYG4-16 [LOW] Underscore-shim retire-date enforcement is human-only

### Problem

Spec 25 HYG3-12 renamed `_browse_types → browse_types`, `_color_utils →
color_utils`, `_env → env` and left shim files with
`# Retire when: 2026-06-01` comments. There is no AST regression test
that fails when the date passes — humans triage manually, drift accrues.

### Why it bites

Deprecation deadlines pass; shims linger; the convention's signal value
decays.

### Fix

Add `test_underscore_shims_retire_date_in_future` to
`tests/tui/test_arc2_hygiene.py`:

```python
def test_underscore_shims_retire_date_in_future():
    import re, datetime
    from pathlib import Path
    TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
    shim_pattern = re.compile(r"Retire when:\s*(\d{4}-\d{2}-\d{2})")
    today = datetime.date.today()
    for shim in TUI_ROOT.glob("_*.py"):
        src = shim.read_text(encoding="utf-8")
        m = shim_pattern.search(src)
        if not m:
            continue
        retire = datetime.date.fromisoformat(m.group(1))
        assert retire >= today, (
            f"{shim.name}: shim retired {retire}; retire it or extend the date"
        )
```

### Tests (1)

- The test above is the regression assertion. No additional test needed.

---

## HYG4-17 [LOW] `widgets/__init__.py:71` eagerly imports `clear_hint_cache` — defeats HYG3-4 lazy intent for status_bar

### Problem

`hermes_cli/tui/widgets/__init__.py:71` —
`from .status_bar import clear_hint_cache`. `status_bar.py` is ~1400 LoC
and pulls in `pulse_mixin`. The lazy intent of HYG3-4 was to defer
status_bar load until first widget access; the eager import of one symbol
triggers full module load at `import hermes_cli.tui.widgets`.

### Why it bites

Startup cost: the lazy refactor's measurable wins are partly clawed back.

### Fix

Add `clear_hint_cache` to `_LAZY_MAP` (`"clear_hint_cache":
"status_bar"`); remove the eager import line at L71. The function is
still in `__all__` and resolves on first access via `__getattr__`.

Verify no module-import-time consumer needs the function (grep for
`clear_hint_cache(` at module scope — should be inside function bodies
only).

### Tests (1)

- `test_widgets_init_lazy_does_not_load_status_bar` — exactly per Spec 25
  §HYG3-4 stub but verifying the new state:
  ```python
  import importlib, sys
  for m in ("hermes_cli.tui.widgets",
            "hermes_cli.tui.widgets.status_bar"):
      sys.modules.pop(m, None)
  importlib.import_module("hermes_cli.tui.widgets")
  assert "hermes_cli.tui.widgets.status_bar" not in sys.modules
  ```

---

## §Refactor GS-1 — Gate-scope auto-discovery helper

### Motivation

ILTIMER-1, ILCFT-1, ILGUARD-1 each migrated from "hand-curated owner
list" to "broader-scope walk" in piecemeal fashion across Specs 6, 14,
15, 25. Each migration left a different ad-hoc structure: a `_OWNER_PATHS`
list, a `services_dir.glob("*.py")` literal, a `_SCOPED_FILES` frozenset.
Result: every new gate added in v4 specs (26-30) reinvents the wheel,
and the audit team keeps finding scope holes.

This refactor lifts gate-scope discovery to a single helper.

### Helper API

In `tests/tui/_gate_scope.py` (new file):

```python
"""Gate-scope auto-discovery helper for ILTIMER-1, ILCFT-1, ILGUARD-1
and any future v4 invariant gate.

Single source of truth: walk hermes_cli/tui/**.py, filter by a predicate.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from pathlib import Path

_TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"

# Predicates exported for reuse across gate tests.
def _has_set_timer_or_set_interval(tree: ast.Module) -> bool:
    """True iff tree contains a Call to set_timer or set_interval."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        attr_or_name = (
            getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
            else getattr(fn, "id", None) if isinstance(fn, ast.Name)
            else None
        )
        if attr_or_name in {"set_timer", "set_interval"}:
            return True
    return False


def _has_call_from_thread(tree: ast.Module) -> bool:
    """True iff tree contains an Attribute Call with attr == 'call_from_thread'."""
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "call_from_thread"
        for n in ast.walk(tree)
    )


def _has_timer_callbacks(tree: ast.Module) -> bool:
    """True iff tree passes a bound method as 2nd arg of set_timer/set_interval/call_after_refresh."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = (
            getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
            else getattr(fn, "id", None) if isinstance(fn, ast.Name)
            else None
        )
        if name not in {"set_timer", "set_interval", "call_after_refresh"}:
            continue
        # 2nd arg for set_timer/set_interval (delay, callback) — index 1
        # 1st arg for call_after_refresh — index 0
        cb_index = 0 if name == "call_after_refresh" else 1
        if len(node.args) <= cb_index:
            continue
        cb = node.args[cb_index]
        if isinstance(cb, ast.Attribute) and isinstance(cb.value, ast.Name) and cb.value.id == "self":
            return True
    return False


def _collect_scoped_files(
    predicate: Callable[[ast.Module], bool],
    *,
    root: Path | None = None,
) -> list[Path]:
    """Return the list of TUI files whose AST matches `predicate`.

    Args:
        predicate: callable receiving the parsed `ast.Module` of each
            candidate file. Return True to include the file in the scope.
        root: optional override for the TUI root (test isolation).

    Returns:
        Sorted list of `Path` objects (deterministic for snapshot tests).
    """
    root = root or _TUI_ROOT
    out: list[Path] = []
    for py in root.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        if predicate(tree):
            out.append(py)
    return sorted(out)
```

### Adoption

| Gate | Before | After |
|---|---|---|
| ILTIMER-1 | `services_dir.glob("*.py")` | `_collect_scoped_files(_has_set_timer_or_set_interval)` |
| ILCFT-1 (orig) | tree walk, all files | `_collect_scoped_files(_has_call_from_thread)` |
| ILCFT-1 (widened) | `_SCOPED_FILES` frozenset | same predicate as orig — collapse to one class (see HYG4-15) |
| ILGUARD-1 | static `GUARDED_METHODS` only | static list AS-IS for the "registered" path + `_collect_scoped_files(_has_timer_callbacks)` for the discovery sweep |

Each consumer keeps its `_check_file(path)` logic unchanged; only the
scope-discovery step migrates.

### Forward compatibility

Specs 26-30 (and any subsequent v4 spec adding a new invariant gate) MUST:
1. Add a predicate to `_gate_scope.py` if the new gate scopes on a syntax
   pattern.
2. Call `_collect_scoped_files(predicate)` in the test method.
3. NOT introduce a new hand-curated `_OWNER_PATHS` / `_SCOPED_FILES` /
   `services_dir.glob(...)` literal.

This is enforced by §Convergence criterion 4 below.

### Tests (2)

- `test_gs1_collect_scoped_files_basic` — make a `tmp_path` with two
  Python files: one with `app.set_timer(1.0, cb)`, one without. Call
  `_collect_scoped_files(_has_set_timer_or_set_interval, root=tmp_path)`;
  assert only the first is returned.
- `test_gs1_predicates_match_live_tree` — call each predicate against
  the live TUI tree; assert at least one file is returned per predicate
  (sanity check that the predicates are tight enough to find real sites).

---

## §Refactor GS-2 — `__getattr__` shim must respect `__all__`

### Motivation

HYG4-1, HYG4-6, HYG4-11 all surface the same root cause: the lazy shim's
`__getattr__` resolves any name in `_LAZY_MAP`, including underscore-
prefixed entries that exist only as a lookup table for internal owner-
module resolution. ARC2-17 says "underscore-prefix = private"; the shim
quietly disagrees.

### Fix — exact patch

`hermes_cli/tui/widgets/__init__.py:210-222`:

Before:
```python
def __getattr__(name: str) -> Any:
    submod = _LAZY_MAP.get(name)
    if submod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    mod = importlib.import_module(f"{__name__}.{submod}")
    if submod == name:
        value = mod
    else:
        value = getattr(mod, name)
    globals()[name] = value
    return value
```

After:
```python
def __getattr__(name: str) -> Any:
    # ARC2-17 + HYG4-1: package-level access only resolves public names
    # (those in __all__). Private names must be imported from the owner
    # submodule directly so ARC2-3 / IL gates can see them.
    if name.startswith("_") and name not in __all__:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r}; "
            f"underscore-prefixed names are private — import from the "
            f"owner submodule (e.g. hermes_cli.tui.widgets.overlays)"
        )
    submod = _LAZY_MAP.get(name)
    if submod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    mod = importlib.import_module(f"{__name__}.{submod}")
    if submod == name:
        value = mod
    else:
        value = getattr(mod, name)
    globals()[name] = value
    return value
```

### Side effects

- All ~25 underscore-prefixed entries in `_LAZY_MAP` become unreachable
  via package-level access. They are dead lookup-table entries; HYG4-6
  strips them.
- Dunder names (`__path__`, `__spec__`, etc.) start with `__`, hit the
  early-return path. Python's import machinery does NOT route dunder
  access through `__getattr__` (`__path__` is set as a real attribute
  during package init), so this is safe. Verify during impl by running
  the full TUI test suite — any false-positive shows up as a
  module-import failure.

### Tests (2)

- `test_getattr_raises_for_underscore_private` — `with pytest.raises(
  AttributeError): widgets._CopyBtn` (and ~3 other names).
- `test_getattr_resolves_public_names` — `assert widgets.TTEWidget is
  not None`; `assert widgets.boost_layout_caches is not None`.

---

## Implementation order

**Phase 1 — gate widenings (GS-1 + GS-2):**
1. §Refactor GS-1 — add `tests/tui/_gate_scope.py` helper.
2. §Refactor GS-2 — patch `widgets/__init__.py:__getattr__`.
3. HYG4-2 — migrate ILTIMER-1 to GS-1.
4. HYG4-3 — tighten ILCFT-1 compliance rule.
5. HYG4-4 — add ILGUARD-1 discovery sweep.
6. HYG4-6 — strip underscore keys from `_LAZY_MAP`.
7. HYG4-15 — exempt `_thread_utils.py` in original gate class (or merge).

**Phase 2 — producer fixes (gates now signal these):**
8. HYG4-5 — `_force_width_ready_fallback` lifecycle.
9. HYG4-9 — media / prose / code_blocks → `safe_call_from_thread`.
10. HYG4-7 — `TooltipMixin.on_unmount`.
11. HYG4-8 — `AssistantNameplate._advance` linked-rule guard.
12. HYG4-12 — `ImageBar.on_unmount`.

**Phase 3 — convention drift:**
13. HYG4-10 — grapheme ZWJ category narrow.
14. HYG4-13 — `set_result_summary` docstring.
15. HYG4-14 — `_enclosing_fn_name` innermost.
16. HYG4-16 — shim retire-date test.
17. HYG4-17 — `clear_hint_cache` to `_LAZY_MAP`.

Coupling: HYG4-1 is the entry point for GS-2; HYG4-6 + HYG4-11 follow
from GS-2. Do GS-2 before any producer fix that grep-finds private names
on the widgets package boundary.

---

## §Convergence criteria

1. All HYG4-1..17 land per the fix sketches above.
2. `ILTIMER-1` / `ILCFT-1` / `ILGUARD-1` each report 0 violations against
   the auto-discovered scope (every surviving site is either fixed or
   carries an `il-timer-exempt` / `il-cft-exempt` / `il-guard-exempt`
   tag with rationale).
3. `from hermes_cli.tui.widgets import _CopyBtn` (and any other
   underscore name) raises `ImportError` / `AttributeError`. Verified by
   `python -c "from hermes_cli.tui.widgets import _CopyBtn"` exiting
   non-zero.
4. No spec landing in v4 (26-30) introduces a new `_OWNER_PATHS` /
   `_SCOPED_FILES` literal or `services_dir.glob("*.py")` style scope
   hand-curation. New gates use `_collect_scoped_files(predicate)`.
5. Manual smoke: long session with widget churn (open/close 10+ tool
   blocks, swap session twice, ESC out of 3 overlays) — `app._app_timers`
   (or equivalent timer registry) does not grow unbounded.

---

## §Test plan summary

| Section | New tests | Touch |
|---|---|---|
| GS-1 | 2 | new `_gate_scope.py` |
| GS-2 | 2 | `widgets/__init__.py` |
| HYG4-1 | 2 | widgets shim |
| HYG4-2 | 3 | `test_invariants.py::TestILTimer1Gate` |
| HYG4-3 | 3 | `test_invariants.py::TestILCFT1Gate` |
| HYG4-4 | 3 | `test_is_mounted_sweep.py` + `_guarded_methods.py` |
| HYG4-5 | 2 | `widgets/output_panel.py` |
| HYG4-6 | 1 | `widgets/__init__.py` |
| HYG4-7 | 2 | `tooltip.py` |
| HYG4-8 | 2 | `widgets/nameplate.py` |
| HYG4-9 | 1 (shared with HYG4-3) | `widgets/media.py,prose.py,code_blocks.py` |
| HYG4-10 | 1 | `widgets/_grapheme.py` |
| HYG4-11 | 1 | (coverage of GS-2 + HYG4-6) |
| HYG4-12 | 2 | `widgets/image_bar.py` |
| HYG4-13 | 1 | `sub_agent_panel.py` |
| HYG4-14 | 1 | `test_invariants.py::TestILTimer1Gate` |
| HYG4-15 | 1 | `test_invariants.py::TestILCFT1Gate` |
| HYG4-16 | 1 (embedded) | `tests/tui/test_arc2_hygiene.py` |
| HYG4-17 | 1 | `widgets/__init__.py` |
| **Total** | **~28 new** + 1 gate-class merge + 2 helper modules | |

All new tests live in `tests/tui/test_hygiene_iv.py` except:
- `tests/tui/_gate_scope.py` (new helper).
- Gate-internal tests stay in `tests/tui/test_invariants.py`.
- `test_underscore_shims_retire_date_in_future` goes in
  `tests/tui/test_arc2_hygiene.py` for proximity to the existing
  `test_underscore_module_filenames_renamed`.

Targeted run after each phase:
- Phase 1: `pytest tests/tui/test_invariants.py tests/tui/test_arc2_hygiene.py tests/tui/test_is_mounted_sweep.py tests/tui/test_hygiene_iv.py -x`
- Phase 2: full `tests/tui/test_hygiene_iv.py` + per-widget smoke (e.g.
  `tests/tui/test_widget_lifecycle.py` if present).
- Phase 3: same.

Verification: zero violations under widened gates; manual smoke per §Convergence-5.
