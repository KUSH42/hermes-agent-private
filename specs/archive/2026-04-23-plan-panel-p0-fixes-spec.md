# PlanPanel P0 Fixes Spec — 2026-04-23

**Status:** IMPLEMENTED
**Status: IMPLEMENTED**

## Scope

Six P0 fixes identified by the 2026-04-23 PlanPanel UX audit, plus three incidental
bugs found during auditing. All changes are surgical and in `plan_panel.py` /
`hermes.tcss` / `theme_manager.py` / skin YAML files. No new files. No API changes.

Issues: P0-1 through P0-6 + bugs B-1/B-2/B-3.

---

## P0-1 — Delete `_DoneSection`

**Problem:** Done section duplicates ToolPanels that are already visible in the scroll
area with richer affordances (exit codes, expand/collapse, error badges). The only
unique data point was per-call duration, which the chip header can carry as a count.

**Changes:**

`plan_panel.py`:
- Delete the entire `_DoneSection` class (lines 241–302).
- In `PlanPanel.compose()`, remove the `yield _DoneSection()` line.
- In `PlanPanel._on_collapse_changed()`, remove `_DoneSection` from the
  `sec_cls` iteration list.
- Delete `_rebuild_done()` method entirely.
- In `_rebuild()`, remove the `self._rebuild_done(calls)` call.
- Update module docstring to remove `_DoneSection` line.

`hermes_cli/tui/hermes.tcss`:
- Delete the `PlanPanel _DoneSection { ... }` rule block (lines 224–228).

**Tests:** No existing tests target `_DoneSection` directly (it has no test file). The
plan_panel tests that call `_rebuild()` will need the `_rebuild_done` call removed
from any test that patches it.

---

## P0-2 — Default to chip-collapsed state

**Problem:** `PlanPanel._collapsed` initialises `False` but `app.plan_panel_collapsed`
reactive defaults to `True` (app.py:366). On mount, `_on_collapse_changed` fires and
reconciles them, but not before a single-frame flash of the expanded form. Also the
chip is the right canonical default UX (audit: "chip-form is the right default").

**Changes:**

`plan_panel.py`:
```python
# Before:
_collapsed: reactive[bool] = reactive(False)

# After:
_collapsed: reactive[bool] = reactive(True)
```

Do NOT change `PlanPanel.DEFAULT_CSS` — the existing `PlanPanel.--collapsed { height: 1;
max-height: 1; }` rule already handles collapsed height. Changing base `height` to `1`
would break the expanded state (height wouldn't reset to `auto` when `--collapsed` is
removed). CSS is correct; only the reactive default needs to change.

In `PlanPanel.on_mount()`, after calling `self._rebuild()`, explicitly apply collapsed
state from `app.plan_panel_collapsed` synchronously (do not wait for watcher):
```python
def on_mount(self) -> None:
    ...
    self._rebuild()
    # Sync collapsed state immediately to avoid mount flash
    try:
        self._on_collapse_changed(getattr(self.app, "plan_panel_collapsed", True))
    except Exception:
        pass
```

---

## P0-3 — Fix `_NowSection` tick: 2Hz, `elapsed >= 3` gate, `_base_text`

**Problem (three sub-issues):**
1. `set_interval(1.0, ...)` fires every second for every running tool, even 50ms
   read/grep calls that complete before the first tick.
2. `_tick` reverse-parses the elapsed label by string-searching `"  ["` — fragile
   if any tool label contains `"  ["` (JSON args, markdown, code snippets).
3. 1Hz layout work on a docked widget adds frame budget pressure during long turns.

**Changes in `plan_panel.py`:**

Add `_base_text: str = ""` as a class-level attribute on `_NowSection`.

In `_refresh_display()`, store the base text separately:
```python
def _refresh_display(self, call: "PlannedCall") -> None:
    label = call.label[:50] if len(call.label) > 50 else call.label
    glyph = _glyph_running()
    self._base_text = f"{glyph} {label}"
    elapsed = 0 if _DETERMINISTIC else int(time.monotonic() - self._start_monotonic)
    self._update_now_line(elapsed)

def _update_now_line(self, elapsed: int) -> None:
    """Apply current elapsed to the Now line. Uses _base_text — never string-parses."""
    if elapsed >= 3:
        text = f"{self._base_text}  [{elapsed}s]"
    else:
        text = self._base_text
    try:
        self.query_one("#now-line", Static).update(text)
    except (NoMatches, Exception):
        pass
```

Replace `_tick`:
```python
def _tick(self) -> None:
    if _DETERMINISTIC:
        return
    elapsed = int(time.monotonic() - self._start_monotonic)
    self._elapsed_s = elapsed
    self._update_now_line(elapsed)
```

Change interval from `1.0` → `2.0`:
```python
def _ensure_timer(self) -> None:
    if _DETERMINISTIC:
        return
    if self._timer_handle is None:
        self._timer_handle = self.set_interval(2.0, self._tick)
```

In `clear()`, reset `_base_text`:
```python
def clear(self) -> None:
    self._base_text = ""
    ...
```

**Dead branch removal (Bug B-3):**

Line 167 has `if False:` — a dead branch from an early experiment with
`Text.from_markup`. Remove the dead branch entirely and replace with the live code:
```python
# Before (in _refresh_display):
self.query_one("#now-line", Static).update(
    Text.from_markup(f"[$plan-now-fg]{text}[/$plan-now-fg]")
    if False
    else text
)

# After (in _update_now_line, via the new helper):
self.query_one("#now-line", Static).update(text)
```
Color is applied via TCSS `PlanPanel _NowSection { color: $plan-now-fg; }` — no
inline markup needed.

---

## P0-4 — ERROR count in chip header

**Problem:** `_rebuild_header()` folds ERROR into the `done` count (line 525):
```python
done = sum(1 for c in calls if c.state in (PlanState.DONE, PlanState.ERROR))
```
On a turn with 2 failures the chip shows `2▸ · 7✓` with no failure signal.

**Changes in `plan_panel.py`, `_rebuild_header()`:**

```python
def _rebuild_header(self) -> None:
    try:
        calls: list = getattr(self.app, "planned_calls", [])
    except Exception:
        calls = []
    from hermes_cli.tui.plan_types import PlanState
    running = sum(1 for c in calls if c.state == PlanState.RUNNING)
    pending = sum(1 for c in calls if c.state == PlanState.PENDING)
    done = sum(1 for c in calls if c.state == PlanState.DONE)
    errors = sum(1 for c in calls if c.state == PlanState.ERROR)
    try:
        cost_usd: float = getattr(self.app, "turn_cost_usd", 0.0)
    except Exception:
        cost_usd = 0.0
    try:
        header = self.query_one(_PlanPanelHeader)
        header.update_header(self._collapsed, running, pending, done, errors, cost_usd)
    except (NoMatches, Exception):
        pass
```

Update `_PlanPanelHeader.update_header()` signature and rendering.

**Key:** `Static.update()` renders Rich markup literally when passed a plain string.
When `errors > 0`, build a `rich.text.Text` object for the colored `✗`:

```python
from rich.text import Text as RichText

def update_header(self, collapsed: bool, running: int, pending: int,
                  done: int, errors: int = 0, cost_usd: float = 0.0) -> None:
    chevron = "▸" if collapsed else "▾"
    if collapsed:
        parts_plain: list[str] = []
        if running:  parts_plain.append(f"{running}▶")
        if pending:  parts_plain.append(f"{pending}▸")
        if done:     parts_plain.append(f"{done}✓")
        summary_base = " · ".join(parts_plain) if parts_plain else "idle"
        prefix = f"Plan {chevron}  {summary_base}"
        if errors:
            # Must use Text object — plain string with markup renders literally
            label: str | RichText = RichText.from_markup(
                f"{prefix} · [bold red]{errors}✗[/bold red]"
            )
        else:
            label = prefix
        if cost_usd > 0:
            if isinstance(label, RichText):
                label.append(f" · ${cost_usd:.2f}")
            else:
                label = f"{label} · ${cost_usd:.2f}"
    else:
        label = f"Plan {chevron}"
    try:
        self.query_one("#plan-header-label", Static).update(label)
    except (NoMatches, Exception):
        pass
```

Also update any callers outside `_rebuild_header` that call `update_header` to pass
the new `errors` kwarg (grep for `update_header` — only one caller exists).

---

## P0-5 — Hide `_BudgetSection` during active turn

**Problem:** Cost climbing in real time during execution is anxiety-inducing and the
token counts are incomplete until the turn ends.

**Behaviour:**
- While any call is RUNNING or PENDING: `_BudgetSection` hidden; cost segment only
  in chip header (e.g. `Plan ▸  1▶ 3▸ 7✓ · $0.12`).
- After all calls are DONE/ERROR (turn idle): show `_BudgetSection` for 5s, then
  collapse it. Click → UsageOverlay still works.
- Mid-turn chip cost: show running cost in the chip label when collapsed (append
  ` · ${cost:.2f}` to the chip string).

**Changes in `plan_panel.py`:**

Add class-level `_budget_hide_timer: Any = None` on `PlanPanel`.

In `PlanPanel._on_collapse_changed()`, remove `_BudgetSection` from the `sec_cls`
iteration list. Budget visibility is now managed exclusively by
`_refresh_budget_visibility` — the collapse watcher must not override it.

In `_on_planned_calls_changed()`, after computing `has_active`:
```python
has_active = any(c.state in (PlanState.PENDING, PlanState.RUNNING) for c in calls)
self._refresh_budget_visibility(has_active, calls)
```

New method:
```python
def _refresh_budget_visibility(self, has_active: bool, calls: list) -> None:
    try:
        budget = self.query_one(_BudgetSection)
    except (NoMatches, Exception):
        return
    if has_active:
        # Hide during active turn; cancel any pending show-timer
        if self._budget_hide_timer is not None:
            try: self._budget_hide_timer.stop()
            except Exception: pass
            self._budget_hide_timer = None
        budget.set_class(False, "--visible")
    else:
        # Show for 5s after turn ends, then hide
        budget.set_class(not self._collapsed, "--visible")
        if self._budget_hide_timer is None:
            self._budget_hide_timer = self.set_timer(5.0, self._hide_budget_after_turn)

def _hide_budget_after_turn(self) -> None:
    self._budget_hide_timer = None
    try:
        self.query_one(_BudgetSection).set_class(False, "--visible")
    except (NoMatches, Exception):
        pass
```

Pass `cost_usd` from `_rebuild_header` → `update_header` (already in the new
signature above). In `_rebuild_header`, read it from `app`:
```python
try:
    cost_usd: float = getattr(self.app, "turn_cost_usd", 0.0)
except Exception:
    cost_usd = 0.0
header.update_header(self._collapsed, running, pending, done, errors, cost_usd)
```

Cost is shown when `cost_usd > 0` — this covers both mid-turn and post-turn.
`_BudgetSection` is hidden during active turns (above), so the chip is the only
cost signal while running. No explicit `has_active` flag needed in `update_header`.

---

## P0-6 — Debounce `--active` hide: keep strip visible 3s after last DONE

**Problem:** `_on_planned_calls_changed` removes `--active` immediately when
`has_any == False` (i.e. when `planned_calls` is reset between turns). This causes
the dock strip to collapse mid-read, jumping the OutputPanel viewport. Once a turn
produces plan data, the strip should stay visible for ≥3s.

**Changes in `plan_panel.py`:**

Add class-level `_active_hide_timer: Any = None` on `PlanPanel`.

Replace the `has_any` block in `_on_planned_calls_changed`:
```python
has_any = bool(calls)
if has_any:
    # Show immediately
    if self._active_hide_timer is not None:
        try: self._active_hide_timer.stop()
        except Exception: pass
        self._active_hide_timer = None
    self.add_class("--active")
else:
    # Defer hide by 3s
    if self._active_hide_timer is None:
        self._active_hide_timer = self.set_timer(3.0, self._do_hide_active)
```

Add `_do_hide_active` as a separate class method on `PlanPanel` (NOT nested inside
`_on_planned_calls_changed`):
```python
def _do_hide_active(self) -> None:
    self._active_hide_timer = None
    try:
        self.remove_class("--active")
        self.app.remove_class("plan-active")
    except Exception:
        pass
```

Remove the direct `app.remove_class("plan-active")` from the old `else` branch (it
now lives in `_do_hide_active`).

---

## Bug B-1 — `_NextSection._expanded` reactive is dead code

`_expanded: reactive[bool] = reactive(False)` exists on both `_NextSection` and
`_DoneSection` but nothing ever sets it to `True` — no keybinding, no click handler
on the `+N more` Static.

**Fix:** Delete `_expanded` reactive from `_NextSection`. Remove the
`limit = len(pending) if self._expanded else self._MAX_VISIBLE` branch; always use
`self._MAX_VISIBLE`. If the P1 spec later wires expand, it can re-introduce it with
a real trigger.

`_DoneSection` is deleted entirely by P0-1, so no fix needed there.

---

## Bug B-2 — `$plan-now-fg` collides with `$accent-interactive`

Both default to `#00bcd4`. The Now line and every interactive hover/focus affordance
share the same color slot, creating ambiguity ("is this line clickable?").

**Fix:** Change `$plan-now-fg` default to warm amber `#ffb454` — reads as "in-flight"
rather than "interactive".

Files:
- `hermes_cli/tui/theme_manager.py:300`: `"plan-now-fg": "#ffb454"`
- `hermes_cli/tui/hermes.tcss:25`: `$plan-now-fg: #ffb454;`
- Leave all skin YAML files unchanged — matrix keeps `#00ff41` (its own green), and
  catppuccin/tokyo-night/solarized-dark use skin-appropriate colors that don't collide
  with their respective `accent-interactive`.

**`$plan-pending-fg` fix:** Replace hardcoded `#777777` with the `$text-muted` default:
- `theme_manager.py:301`: `"plan-pending-fg": "#888888"` (matches `text-muted` default hex).
- `hermes.tcss:26`: `$plan-pending-fg: #888888;` — use literal hex, not `$text-muted`.
  Textual 8.2.3 does not reliably resolve variable-to-variable references at parse time.

Do NOT add `plan-done-line`/`plan-error-line` CSS rules — `_DoneSection` is deleted by
P0-1, and `_NextSection` only shows PENDING items. Both classes would be dead code.
Done/error counts are surfaced only in the chip label via `update_header`.

Coloring the error count in the chip is handled in P0-4 via `RichText.from_markup` —
see the `update_header` rewrite there.

---

## Bug B-3 — Dead `if False:` branch in `_NowSection._refresh_display`

Covered by P0-3 — the entire `_refresh_display` method is rewritten.

---

## Test targets

**New file:** `tests/tui/test_plan_panel_p0.py`

Test groups:
- `TestDeletedDoneSection`: verify `_DoneSection` is not in `compose()` output,
  `_rebuild_done` does not exist, `_rebuild()` succeeds without it.
- `TestDefaultCollapsed`: `PlanPanel._collapsed` reactive initial value is `True`;
  `on_mount` sync call applies collapsed CSS class before first render.
- `TestNowSectionTick`: `_tick` uses `_base_text`; elapsed shown only when `>= 3`;
  `clear()` resets `_base_text`; `_update_now_line` never string-searches.
- `TestErrorCountInChip`: `_rebuild_header` splits done vs errors;
  `update_header(collapsed=True, running=0, pending=2, done=7, errors=2)` produces
  a `RichText` object whose plain text is `"Plan ▸  2▸ · 7✓ · 2✗"` and whose
  `2✗` span has bold+red style. When `errors=0`, result is a plain string.
- `TestBudgetVisibility`: `_refresh_budget_visibility(has_active=True, ...)` hides
  budget; `(False, ...)` shows it and starts 5s timer; `_hide_budget_after_turn` hides it.
- `TestActiveDebounce`: `_do_hide_active` removes `--active`; immediate `has_any=True`
  call cancels pending timer.
- `TestDeadExpandedReactive`: verify `_NextSection` has no `_expanded` attribute.
- `TestPlanNowFgColor`: `COMPONENT_VAR_DEFAULTS["plan-now-fg"] != "#00bcd4"` (no
  longer collides with accent-interactive).

All tests pure-unit via plain helper classes — no `run_test` / async needed.

Run: `python -m pytest tests/tui/test_plan_panel_p0.py -x -q --override-ini="addopts="`
