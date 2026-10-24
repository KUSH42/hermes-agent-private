# Audit 1 — Quick Wins Spec

**Status:** IMPLEMENTED

**Sources:** Hermes TUI Audit 1 (`2026-04-24-tui-audit-1-agent-state.md`) issues A6, A8, A10, A11, A12, A13, A14, A15
**Branch target:** `feat/textual-migration`
**Files touched:** `widgets/status_bar.py`, `widgets/nameplate.py`, `widgets/plan_panel.py`, `widgets/input_legend_bar.py`, `input/_autocomplete.py`, `widgets/thinking.py`
**Test file:** `tests/tui/test_audit1_quick_wins.py`
**Total tests:** 28

---

## Issue inventory

| ID | Severity | Theme | Problem |
|----|----------|-------|---------|
| A6  | P1 | REDUNDANT-LIVENESS  | Nameplate idle shimmer competes with reading output |
| A8  | P1 | REDUNDANT-LIVENESS  | StatusBar "F1 help · /commands" idle hint duplicates HintBar |
| A10 | P2 | INCOMPLETE-WIRING   | Dead `_get_idle_tips` / `__getattr__` block in StatusBar |
| A11 | P2 | LAYOUT-CONSISTENCY  | Model position jumps left↔right across width branches |
| A12 | P2 | INCOMPLETE-WIRING   | `InputLegendBar.show_legend("ghost")` never called |
| A13 | P2 | INCOMPLETE-WIRING   | PlanPanel `_BudgetSection` 5s auto-hide race/flicker |
| A14 | P2 | REAL-ESTATE-WASTE   | ThinkingWidget `--reserved` 1-row hold can persist indefinitely |
| A15 | P2 | REAL-ESTATE-WASTE   | Compaction bar renders 10 empty `▱` cells at 0% context usage |

All are self-contained; none depend on each other or on other specs. Implement in any order.

---

## A6 — Default nameplate idle effect to `breathe`

**File:** `hermes_cli/tui/widgets/nameplate.py`

### Background

`AssistantNameplate` reads `_cfg_idle_effect` from `tui.nameplate.idle_effect` config key; if unset, defaults to `"shimmer"`. Shimmer is attention-seeking (rapid brightness oscillation). In idle state — agent finished, user reading output — shimmer competes with reading for no reason.

### Design

Change the fallback default from `"shimmer"` to `"breathe"` in the config-read path:

```python
# In _load_config() or the on_mount config read — locate the idle_effect key read:
_cfg_idle_effect = _cfg.get("tui", {}).get("nameplate", {}).get("idle_effect", "breathe")
#                                                                                 ^^^^^^^
# was: "shimmer"
```

No CSS, skin, or other system changes. The `breathe` effect is already implemented (slow alpha oscillation, sub-perceptual at default rate).

### Tests

- `test_a6_default_idle_effect_is_breathe` — create `AssistantNameplate` with empty/no config, assert `_cfg_idle_effect == "breathe"`.
- `test_a6_idle_effect_overrideable` — pass `{"tui": {"nameplate": {"idle_effect": "shimmer"}}}`, assert `_cfg_idle_effect == "shimmer"`.

---

## A8 — Remove StatusBar idle key-hint duplication

**File:** `hermes_cli/tui/widgets/status_bar.py`

### Background

StatusBar renders `F1 help · /commands` at the right side of its idle render branch (approx line 667). HintBar already shows `F1 help · ^F search · / cmd · @ path` in its idle tip rotation. Both are visible simultaneously in stacked rows — same information, different layouts.

### Design

Delete the `"F1 help · /commands"` text from StatusBar's idle right-side segment. StatusBar idle right should contain only model name, session label, and context info — key hints are HintBar's responsibility.

**Locate:** Find the idle right-side render branch — the `elif not agent_running` (or equivalent condition) that appends `"F1 help · /commands"`. Remove that append. If model/session info appears in the same segment, keep it; delete only the hint text.

No new functionality. Pure deletion.

### Tests

- `test_a8_statusbar_idle_no_f1_hint` — render StatusBar idle (`agent_running=False`, `status_streaming=False`), assert `"F1 help"` NOT in result string.
- `test_a8_statusbar_idle_shows_model` — same render, assert model name still present.

---

## A10 — Delete dead `_get_idle_tips` `__getattr__` block

**File:** `hermes_cli/tui/widgets/status_bar.py`, approx line 338

### Background

A `__getattr__` method (or branch) returns a lambda for `_get_idle_tips` that nothing in the render path calls. It was left from an abandoned feature. Dead code in `__getattr__` is dangerous — it silently absorbs attribute lookup errors.

### Design

Before deleting, verify with:
```bash
grep -n "_get_idle_tips\|__getattr__" hermes_cli/tui/widgets/status_bar.py
```

If `__getattr__` exists only for `_get_idle_tips`, delete the entire `__getattr__` method. If `__getattr__` handles other attrs, delete only the `_get_idle_tips` branch.

### Tests

- `test_a10_no_getattr_idle_tips` — assert `"_get_idle_tips"` raises `AttributeError` on a `StatusBar` instance (i.e., no magic fallback hides the missing attr).

---

## A11 — Anchor model name left across all StatusBar width branches

**File:** `hermes_cli/tui/widgets/status_bar.py`

### Background

Three width branches render model differently:
- `< 40` cols: `[YOLO] model · session · ctx` — model is first
- `40–59` cols: `model · ▰ · ctx` — model is first
- `≥ 60` cols: `▰▱ · % · ctx · model · session` — model is right-of-center

Model jumps position as terminal widens; users with `tmux` or resizable terminals lose muscle memory.

### Design

Normalize the `≥ 60` branch: move model to be the **first segment** (after YOLO stripe if present), before the compaction bar:

```
≥ 60 (current):  ▰▱▱▱ · 42% · ctx:8k · claude-opus-4 · session
≥ 60 (new):      claude-opus-4 · [YOLO] · ▰▱▱▱ · 42% · ctx:8k · session
```

This is a reorder of `text.append(...)` calls in the `≥ 60` render branch only. No new reactives, no new widgets.

### Tests

- `test_a11_model_first_wide` — render at width=80, assert model name string appears before any `▰` or `▱` character in the rendered output.
- `test_a11_model_first_narrow` — render at width=35, assert model first after `[YOLO]` (if present).
- `test_a11_model_position_stable_across_widths` — render at 35, 55, 80; for each, find model name index and assert it is within the first 30% of the rendered string length.

---

## A12 — Wire `InputLegendBar.show_legend("ghost")` from `_AutocompleteMixin`

**File:** `hermes_cli/tui/input/_autocomplete.py` (and `input/widget.py` for init)

### Background

`InputLegendBar.LEGENDS["ghost"]` is defined but no caller passes mode `"ghost"` to `show_legend`. The ghost text Tab-to-accept affordance is non-obvious; the spec intended a legend.

### Design

**Add to `HermesInput.__init__`** (in `widget.py`, near other bool flags):
```python
self._ghost_legend_shown: bool = False
```

**Modify `_AutocompleteMixin.update_suggestion`** (called when ghost text is set/cleared):
```python
def update_suggestion(self, text: str | None) -> None:
    # ... existing suggestion logic ...
    if text:
        if not getattr(self, "_ghost_legend_shown", False):
            self._ghost_legend_shown = True
            try:
                self.screen.query_one(InputLegendBar).show_legend("ghost")
            except Exception:
                pass
    else:
        try:
            self.screen.query_one(InputLegendBar).hide_legend()
        except Exception:
            pass
```

**One-per-session gate:** `_ghost_legend_shown` is never reset to `False` during a session (reset only on session switch). Once shown, suppressed — reduces noise for experienced users.

**Import:** `from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar` at the top of `_autocomplete.py`.

### Tests

- `test_a12_ghost_legend_shows_on_first_suggestion` — call `update_suggestion("abc")`, assert `show_legend` called with `"ghost"`.
- `test_a12_ghost_legend_suppressed_after_first_show` — call `update_suggestion("abc")` twice, assert `show_legend` called exactly once.
- `test_a12_ghost_legend_hides_on_clear` — after showing, call `update_suggestion(None)`, assert `hide_legend` called.
- `test_a12_ghost_legend_flag_false_at_init` — assert `_ghost_legend_shown is False` on fresh `HermesInput`.

---

## A13 — Budget visibility: replace 5s auto-hide with collapsed/running gate

**File:** `hermes_cli/tui/widgets/plan_panel.py`

### Background

`_refresh_budget_visibility` shows `_BudgetSection` for 5 seconds after a turn ends, then auto-hides via `_budget_hide_timer`. The timer runs regardless of panel collapsed state; re-expanding during the 5s window can produce a brief flicker when the timer fires.

The 5s window has no clear user benefit. If budget is worth showing, show it while expanded and not running; collapse is the natural dismiss.

### Design

**Remove:**
- `_budget_hide_timer: Any = None` attribute from `__init__`
- `_hide_budget_after_turn` method
- The `self.set_timer(5.0, self._hide_budget_after_turn)` call in `_refresh_budget_visibility`

**Replace logic:** Show `_BudgetSection` whenever `not has_active and not self._collapsed and budget_non_zero`.

```python
def _refresh_budget_visibility(self, has_active: bool, calls: list) -> None:
    budget = getattr(self, "_budget", None)
    show = (
        not has_active
        and not self._collapsed
        and budget is not None
        and budget > 0
    )
    try:
        self.query_one(_BudgetSection).display = show
    except Exception:
        pass
```

Call sites for `_refresh_budget_visibility` are unchanged — they pass `has_active` and `calls` as before.

### Tests

- `test_a13_budget_hidden_while_running` — `has_active=True`, assert `_BudgetSection.display == False`.
- `test_a13_budget_shown_when_idle_expanded` — `has_active=False`, `_collapsed=False`, non-zero budget, assert `display == True`.
- `test_a13_budget_hidden_when_collapsed` — `has_active=False`, `_collapsed=True`, assert `display == False`.
- `test_a13_no_budget_hide_timer_attr` — assert `PlanPanel` instance has no `_budget_hide_timer` attribute.

---

## A14 — ThinkingWidget `--reserved` 2-second fallback clear

**File:** `hermes_cli/tui/widgets/thinking.py`

### Background

After `deactivate()`, `_do_hide()` sets `--reserved` class (1-row placeholder) and expects `OutputPanel` to call `clear_reserve()` on the first streamed prose chunk. If a turn produces only tool calls with no prose, no chunk fires and the 1-row gap persists indefinitely.

### Design

Add `_reserve_fallback_timer: Any = None` to `__init__`.

In `_do_hide()`, after adding `--reserved`, start a 2-second fallback:
```python
def _do_hide(self) -> None:
    self.remove_class("--active", "--fading")
    self._substate = "--reserved"
    self.add_class("--reserved")
    self._reserve_fallback_timer = self.set_timer(2.0, self._clear_reserve_fallback)

def _clear_reserve_fallback(self) -> None:
    self._reserve_fallback_timer = None
    if self.has_class("--reserved"):
        self.clear_reserve()
```

Update `clear_reserve()` to cancel the fallback if pending:
```python
def clear_reserve(self) -> None:
    if self._reserve_fallback_timer is not None:
        try:
            self._reserve_fallback_timer.stop()
        except Exception:
            pass
        self._reserve_fallback_timer = None
    self.remove_class("--reserved")
    self._substate = "--hidden"
```

### Tests

- `test_a14_reserved_clears_after_2s_no_chunk` — call `_do_hide()`, advance mock timer by 2.0s, assert `has_class("--reserved") == False`.
- `test_a14_clear_reserve_cancels_timer` — call `_do_hide()`, then immediately `clear_reserve()`, assert timer stopped and `--reserved` removed.
- `test_a14_fallback_idempotent_after_manual_clear` — `clear_reserve()` then timer fires; assert no crash and `--reserved` still absent.

---

## A15 — Show `0%` label when context usage is zero

**File:** `hermes_cli/tui/widgets/status_bar.py`

### Background

When `status_compaction_progress == 0.0`, the bar renders 10 empty `▱▱▱▱▱▱▱▱▱▱` cells but suppresses the `0%` label. The cells without a label look broken, like a loading indicator stuck at empty. The bar itself is useful (it's the context gauge — hiding it at full capacity would be like hiding a battery indicator when charged), but the missing label is the bug.

### Design

Remove the `progress > 0` guard on the percent label. Always render `0%` when progress is exactly 0:

```python
# Before (suppresses label at 0):
if progress > 0 or not _mockish(app):
    text.append(f"{int(progress * 100)}%", ...)

# After (always show label):
text.append(f"{int(progress * 100)}%", ...)
```

Bar cells (`▰▱`) still render at all times — they correctly show all-empty at 0%. The `0%` label now makes that state legible instead of ambiguous.

### Tests

- `test_a15_zero_percent_label_shown` — render with `status_compaction_progress=0.0`, assert `"0%"` in result.
- `test_a15_bar_cells_present_at_zero` — same render, assert `▱` cells present.
- `test_a15_nonzero_percent_unchanged` — render with `status_compaction_progress=0.42`, assert `"42%"` in result.

---

## Commit plan

Single commit: `fix(tui): audit1 quick wins — A6/A8/A10/A11/A12/A13/A14/A15`
