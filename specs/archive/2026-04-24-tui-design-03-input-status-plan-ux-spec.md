# TUI Design 03 — Input, Status, And Plan UX Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** INPUT-1, INPUT-2, STATUS-1, STATUS-2, PLAN-1
**Primary new test file:** `tests/tui/test_input_status_plan_ux.py`
**Existing test files requiring updates:** `tests/tui/test_bar_snr_p0.py`, `tests/tui/test_input_feedback_completion.py`, `tests/tui/test_plan_panel_p0.py`, `tests/tui/test_plan_panel_p1.py`, `tests/tui/test_status_widgets.py`
**Estimated test changes:** 18

---

## Summary

Fix user-facing state communication in the bottom chrome: make input height
controls real, preserve critical input mode hints in compact density, replace
unsupported streaming dimming with render-visible dimming in `StatusBar`,
distinguish active agent phases, and keep completed plan budget visible when
cost rounds to zero. Update the pre-existing repo tests that currently assert
the old behavior so the implementation can land with a green suite; do not add
only net-new tests.

---

## INPUT-1 — Ctrl+Shift+Up/Down reports height changes that are immediately undone

### Problem

`hermes_cli/tui/input/widget.py:L433-L452` updates `_input_height_override` and flashes a new height:

```python
self._input_height_override = min(6, self._input_height_override + 1)
self.styles.max_height = self._input_height_override
self._sync_height_to_content()
```

`hermes_cli/tui/input/widget.py:L233-L248` immediately resets `max_height` to 3:

```python
self.styles.max_height = 3
self.styles.height = max(1, min(3, rows or 1))
```

The user sees `Input height: 4`, but the input stays capped at 3.

### Fix

Respect `_input_height_override` inside `_sync_height_to_content()`:

```python
limit = max(1, int(getattr(self, "_input_height_override", 3) or 3))
self.styles.max_height = limit
self.styles.height = max(1, min(limit, rows or 1))
```

Keep `action_submit()` resetting `_input_height_override` to 3 after send.

### Tests (2)

- `test_input_height_override_survives_sync` — set override to 4, sync wrapped content, and assert `max_height == 4`.
- `test_input_height_override_resets_after_submit` — raise override, submit text, and assert override and `max_height` return to 3.

---

## INPUT-2 — Compact mode hides the only persistent mode legend

### Problem

`hermes_cli/tui/hermes.tcss:L310` suppresses the input legend in compact mode:

```css
HermesApp.density-compact InputLegendBar { display: none !important; }
```

`hermes_cli/tui/widgets/input_legend_bar.py:L28-L34` contains critical legends such as locked/running:

```python
"locked": "running…  ·  Ctrl+C to interrupt",
```

Compact mode removes the only persistent hint for active input modes.

### Fix

Remove the blanket CSS rule. Add mode classes in `InputLegendBar.show_legend()`:

```python
for cls in ("--legend-bash", "--legend-rev-search", "--legend-completion", "--legend-ghost", "--legend-locked"):
    self.remove_class(cls)
self.add_class(f"--legend-{mode.replace('_', '-')}")
```

Then suppress only low-priority compact legends in TCSS:

```css
HermesApp.density-compact InputLegendBar.--legend-ghost {
    display: none;
}
```

Do not use sibling combinators; Textual 8.x does not support them.

### Tests (2)

Both tests require a mounted app that loads `hermes.tcss` so the compact TCSS
rules (`HermesApp.density-compact InputLegendBar.--legend-ghost { display: none; }`)
actually apply. Use a minimal `_App(App)` subclass with
`CSS_PATH = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"`.
The test file lives at `tests/tui/test_input_status_plan_ux.py`, so
`Path(__file__).parent` = `tests/tui/`, `.parent.parent` = `tests/`, and
`.parent.parent.parent` = the repo root — resolving to
`hermes_cli/tui/hermes.tcss` from the repo root, which is the actual file.
`Path(__file__).parent.parent` alone resolves to `tests/hermes_cli/tui/hermes.tcss`,
which does not exist and will silently skip all TCSS assertions.
Do **not** use full `HermesApp.run_test()` — it mounts overlays and services that
require extra fixtures and significantly slow the test. The minimal approach:

```python
from pathlib import Path
class _App(App):
    CSS_PATH = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    def compose(self):
        yield InputLegendBar()
```

- `test_compact_locked_input_still_shows_interrupt_legend` — mount a `_App`
  instance, add `density-compact` to the app root, call
  `show_legend("locked")`, wait for styles, and assert `--visible` and
  `--legend-locked` are present, rendered text contains `Ctrl+C`, and final
  display/visibility remains shown under compact TCSS (`display != "none"` and
  the widget is visible).
- `test_compact_ghost_legend_can_hide` — in the same mounted compact-density
  `_App`, call `show_legend("ghost")`, wait for styles, and assert
  `--legend-ghost` is present but the final compact TCSS behavior hides the
  low-priority legend (`display == "none"` or equivalent display/visibility
  false), while repeating `show_legend("locked")` in the same test or fixture
  makes the locked legend visible again.

### Required existing test updates

- `tests/tui/test_input_feedback_completion.py:test_legend_hidden_in_compact_mode`
  checks `"display: none" in InputLegendBar.DEFAULT_CSS` — that assertion is
  still true after the fix (the widget defaults to hidden), so no change is
  needed. Do not touch this test.

---

## STATUS-1 — Streaming dim state uses unsupported `opacity`, and CSS color
alone does not dim explicitly styled status spans

### Problem

`hermes_cli/tui/widgets/status_bar.py:L422-L435` toggles `--streaming` on StatusBar and HintBar. `hermes_cli/tui/hermes.tcss:L1072-L1078` tries to dim with unsupported TCSS:

```css
StatusBar.--streaming {
    opacity: 0.55;
}
HintBar.--streaming {
    opacity: 0.55;
}
```

Textual 8.2.3 does not support `opacity`, so the visual dimming does not work.
Changing only widget-level TCSS color is also insufficient for `StatusBar`
because `StatusBar.render()` builds a `rich.text.Text` value with explicit
segment styles for state/model/context text. Those explicit styles can override
the widget color, so a CSS-only fix can pass a stylesheet test while the
mounted streaming bar still renders at full intensity.

### Fix

Keep the `--streaming` class toggle, but make `StatusBar` dim at render time for
every explicitly styled span it appends. Update
`hermes_cli/tui/widgets/status_bar.py:L644-L760` so streaming mode routes all
status segments through a helper that appends the existing style plus `dim`:

```python
def _append_status_segment(text_obj: Text, label: str, style: str, *, streaming: bool) -> None:
    final_style = f"{style} dim" if streaming else style
    text_obj.append(label, style=final_style)
```

Use that helper for the state label and every other styled span that remains
visible during streaming, instead of appending raw styled text directly. The
specifically covered spans are the state label plus the model/context segments
that `StatusBar.render()` currently styles explicitly; any future explicit span
added inside this render path must also go through the helper while
`status_streaming=True`.

For `HintBar`, the existing streaming markup already dims the action labels:

```python
Text.from_markup(
    f"[bold {k}]^C[/] [dim]interrupt[/dim]  ·  [bold {k}]Esc[/] [dim]dismiss[/dim]"
)
```

`interrupt` and `dismiss` are already `[dim]` — no change needed there. The
only HintBar code change is the flash hint path at `status_bar.py:L295` (inside
the streaming branch). Change:

```python
flash_t = Text(flash_hint)
```

to:

```python
flash_t = Text(flash_hint, style="dim")
```

This is the only required code change for HintBar — do not alter the
`[dim]interrupt[/dim]` / `[dim]dismiss[/dim]` markup, which is already correct.
The helper `_append_status_segment` introduced by STATUS-1 does not cover
HintBar's flash path.

For TCSS, replace unsupported `opacity` with supported color alpha syntax:

```css
HintBar.--streaming {
    color: $text-muted 55%;
}
```

Remove the `StatusBar.--streaming { opacity: ... }` block entirely. Do not add
new theme variables.

### Tests (2)

- `test_streaming_status_bar_renders_dimmed_segments_while_hint_bar_uses_supported_css`
  — mount a test app that loads `hermes_cli/tui/hermes.tcss`, set concrete
  state/model/context values, render `StatusBar` once with
  `status_streaming=False` and once with `status_streaming=True`, collect the
  Rich spans from `StatusBar.render()`, and match spans by their text content.
  Assert the spans containing the state label, active model label, and context
  label are present in both renders; assert the non-streaming render for those
  spans does not include `dim`; assert the streaming render for those same spans
  includes `dim`. In the same test, parse `hermes.tcss` and assert
  `HintBar.--streaming` contains `color:` and no `opacity:`, and that no
  `StatusBar.--streaming` block still contains `opacity:`.
- `test_streaming_hint_bar_render_keeps_action_labels_dimmed_when_mounted`
  — mount `HintBar` in a test app with `status_streaming=True`, **set
  `hb.hint = "copy ok"` before calling `render()`** so the flash_t branch at
  L293–299 is exercised, then inspect the returned `Text.spans`. Assert the
  spans covering `interrupt` and `dismiss` include `dim` (already true in
  existing code — this is a regression guard). Assert the `^C` and `Esc` key
  badges remain bold/accented. Assert the appended hint text span also has
  `dim` style — this is the only new behaviour under test, and it requires
  `hb.hint` to be set; without it the flash_t code path is never reached and
  the test passes vacuously without verifying the fix.

### Required existing test updates

- Update or replace `tests/tui/test_bar_snr_p0.py:TestCSSDimming.test_T31_tcss_contains_streaming_opacity_rules`.
  The new assertion must reject `opacity` for both `StatusBar.--streaming` and
  `HintBar.--streaming`. Replace it with a test that asserts:
  `StatusBar.--streaming` no longer relies on `opacity`;
  `HintBar.--streaming` uses supported `color:` alpha syntax;
  and render-path tests now carry the dimming guarantee for explicitly styled
  spans.

---

## STATUS-2 — Bottom status collapses all active phases into `running`

### Problem

`hermes_cli/tui/widgets/status_bar.py:L644-L670` renders the active state as `running` for thinking, token streaming, tool execution, and command execution:

```python
if streaming:
    state_t.append("running", style=f"dim {_run_dim}")
else:
    ...
    state_t.append("running", ...)
```

Users cannot distinguish whether the model is thinking, streaming, or executing tools.

### Fix

In `hermes_cli/tui/widgets/status_bar.py`, update `StatusBar.on_mount()` so
phase-only transitions repaint the mounted status bar. Add an explicit watch
near the existing running/streaming watches:

```python
self.watch(app, "status_phase", self._on_status_change)
```

`Widget.watch()` returns `None`; do not store a stop handle.

Then read `app.status_phase` in `StatusBar.render()` and map it to distinct
labels at the exact point where the current `if running:` block appends
`"running"` in both branches. This spec changes that render path, not just a
separate computed variable that can be ignored later.

Replace both of these current append sites inside the `if running:` branch:

```python
state_t.append("running", style=f"dim {_run_dim}")
...
running_shimmer = shimmer_text("running", ...)
...
state_t.append("running", style=f"bold {_run_dim}")
```

with a single phase-to-label decision and per-label animation policy:

```python
phase = str(getattr(app, "status_phase", "") or "")
if getattr(app, "command_running", False):
    label = "command"
elif streaming or phase == "streaming":
    label = "streaming"
elif phase == "tool_exec":
    label = "tools"
elif running:
    label = "thinking"
else:
    label = ""
```

`agent_phase.py` defines only `IDLE="idle"`, `REASONING="reasoning"`,
`STREAMING="streaming"`, `TOOL_EXEC="tool_exec"`. The aliases `"tool"` and
`"executing"` can never match — do not include them.

Keep the explicit standalone watch form above. Do not fold `status_phase` into a
generic `(attr, callback)` loop unless the source-level guard below is widened
to accept that exact implementation.

**STATUS-1 / STATUS-2 interaction:** The new label appends in STATUS-2
(`"streaming"`, `"thinking"`, `"tools"`, `"command"`) must also use
`_append_status_segment` for the `status_streaming=True` code path. The helper
introduced by STATUS-1 must wrap every explicitly styled status-label append —
including the new phase labels added here. An implementer applying STATUS-2 in
isolation who does not re-read STATUS-1 could bypass the helper for the new
labels and produce full-intensity phase labels during streaming.

Animation behavior must be explicit:

- `label == "streaming"`: keep the static dot and append plain `streaming`
  without shimmer.
- `label in {"thinking", "tools"}` with `status_streaming=False`: keep the
  pulse/shimmer path, but shimmer the selected label text instead of hard-coded
  `running`.
- `label == "command"`: keep the active-state dot, but append plain `command`
  with no shimmer so command execution does not reuse the thinking/tool motion
  path.

Do not leave any branch in `StatusBar.render()` appending literal `running`
after this change.

### Behavior table

| App state | Status label |
|-----------|--------------|
| `status_streaming=True` | `streaming` |
| `agent_running=True`, `status_phase="reasoning"` | `thinking` |
| `status_phase="tool_exec"` | `tools` |
| `command_running=True` | `command` |
| `agent_running=True`, no other phase | `thinking` |
| `status_phase="error"`, `agent_running=True` | `thinking` (fallback — `watch_agent_running(False)` fires shortly after; acceptable transient) |

The `status_phase="error"` + `agent_running=True` combination is a transient
race: the error reactive fires before the running flag drops. It falls through to
`elif running: label = "thinking"`, producing a transiently misleading label.
Implementers may optionally add `elif phase == "error": label = "error"` before
the `elif running:` fallback to make this edge case render correctly, but it is
not required by this spec.

### Tests (3)

Use `HermesApp(cli=MagicMock())` for all three tests — `StatusBar.on_mount`
registers watches on ~15 app attributes (`status_model`, `status_context_tokens`,
`command_running`, `agent_running`, `status_streaming`, etc.). A custom `App`
without those reactives will skip or fail during `on_mount`, leaving
`status_phase` unwatched. `HermesApp(cli=MagicMock())` is the pattern used by
all existing `test_status_widgets.py` tests for this reason.

- `test_status_bar_labels_distinct_agent_phases` — mount `StatusBar` in a
  `HermesApp(cli=MagicMock())` with `agent_running=True` and
  `status_phase="reasoning"`, capture the rendered text and assert it contains
  `thinking`; then change only `app.status_phase` to `"tool_exec"` without
  changing `agent_running`, `command_running`, or `status_streaming`, wait for
  the watch callback, and assert the mounted status bar refreshes to text
  containing `tools` and no longer containing `thinking`.
- `test_status_bar_streaming_label_wins_when_status_streaming_true` — mount
  `StatusBar` in a `HermesApp(cli=MagicMock())` with `agent_running=True`,
  `status_streaming=True`, and `status_phase="reasoning"`, render it, and
  assert the text contains `streaming`, does not contain `running`, and does
  not contain `thinking`. This is the regression guard for the behavior-table
  row `status_streaming=True -> streaming`.
- `test_status_bar_command_label_wins_over_agent_running` — set
  `command_running=True` and assert the rendered label is `command` even when
  `agent_running=True`.

If a mounted watch test cannot observe refresh deterministically, use a
behavior-preserving source guard instead of an exact-string formatting trap.
The guard must prove that `StatusBar.__init__` watches `status_phase` and that
`StatusBar.render()` no longer hard-codes the `running` label in active-state
append or shimmer calls, but it must tolerate equivalent quote style, helper
extraction, or callback registration structure. Acceptable guard patterns:

```python
import inspect
from hermes_cli.tui.widgets.status_bar import StatusBar

full_source = Path("hermes_cli/tui/widgets/status_bar.py").read_text()
render_src  = inspect.getsource(StatusBar.render)

# File-level: watch and change handler must exist somewhere
assert "status_phase" in full_source
assert "_on_status_change" in full_source

# Render-method scope only: no hard-coded "running" label
assert 'append("running"'   not in render_src
assert "append('running'"   not in render_src
assert 'shimmer_text("running"' not in render_src
assert "shimmer_text('running'" not in render_src
```

Scoping the `append("running"` guard to `inspect.getsource(StatusBar.render)` is
required. A file-level search would false-fail if a comment, docstring, or
changelog entry in `status_bar.py` contains the string — `render()` is the only
method that must not emit the literal label.

or an AST-based assertion that `StatusBar.on_mount` calls `watch(...)` with a
constant `status_phase` argument and that no `append(...)` / `shimmer_text(...)`
call in `StatusBar.render()` passes the literal string `running`.

Note: `StatusBar` registers all cross-widget watches in `on_mount()`, not
`__init__()`. An implementer placing the new `status_phase` watch in `__init__`
would break the teardown contract (`Widget.watch()` auto-unregisters on unmount,
which depends on the watch being registered at mount time). Tests that scan for
the `watch(...)` call must target `inspect.getsource(StatusBar.on_mount)`, not
`inspect.getsource(StatusBar.__init__)`.

### Required existing test updates

- Update `tests/tui/test_status_widgets.py::test_status_bar_shows_running_when_agent_active` to assert `thinking` for the default active-agent phase and assert `running` is absent.
- Update `tests/tui/test_status_widgets.py::test_statusbar_running_indicator_has_bullet` to keep the bullet assertion but change the label assertion from `running` to `thinking`.
- Update `tests/tui/test_bar_snr_p0.py::TestStatusBarStreaming::test_T22_streaming_running_static_dot_no_lerp` to assert the static-dot streaming path now renders `streaming` and not `running`.

---

## PLAN-1 — Completed plan hides token budget while collapsed

### Problem

`hermes_cli/tui/widgets/plan_panel.py:L497-L500` shows collapsed cost only when `cost_usd > 0`:

```python
c_seg.display = cost_usd > 0
if cost_usd > 0:
    c_seg.update(f"${cost_usd:.2f}")
```

`hermes_cli/tui/widgets/plan_panel.py:L710-L723` uses a different expanded
budget predicate:

```python
budget_non_zero = cost_usd > 0 or tokens_in > 0
```

That predicate excludes `tokens_out`, so an output-only turn remains hidden in
the expanded budget row while the collapsed chip fix would show usage. The spec
must update both paths together so completed turns do not disagree about whether
budget data exists.

### Fix

Use one shared predicate in both collapsed chip rendering and expanded budget
visibility, and wire budget-reactive changes to the collapsed header refresh.
Today `_on_budget_changed()` only updates `_BudgetSection`, so the collapsed
header chip can stay stale until some unrelated planned-call change causes
`_rebuild_header()`. This spec must close that gap.

Implement one local helper or one repeated identical expression, but the logic
must be exactly:

```python
from hermes_cli.tui.widgets.utils import _format_compact_tokens

tokens_in = getattr(self.app, "turn_tokens_in", 0)
tokens_out = getattr(self.app, "turn_tokens_out", 0)
budget_non_zero = cost_usd > 0 or tokens_in > 0 or tokens_out > 0
c_seg.display = budget_non_zero
if cost_usd > 0:
    c_seg.update(f"${cost_usd:.2f}")
else:
    c_seg.update(f"{_format_compact_tokens(tokens_in)}↑ {_format_compact_tokens(tokens_out)}↓")
```

`_format_compact_tokens` is defined in `hermes_cli/tui/widgets/utils.py:L338`. It formats
integers as compact strings: `1234 → "1.2k"`, `56 → "56"`. Import it at the top of
`plan_panel.py`; do not write a duplicate.

Update `_refresh_budget_visibility()` to use the same predicate:

```python
budget_non_zero = cost_usd > 0 or tokens_in > 0 or tokens_out > 0
```

Add a small local compact-token helper or reuse an existing one if importing it
does not create a dependency cycle. Do not leave collapsed and expanded paths on
different predicates.

In `hermes_cli/tui/widgets/plan_panel.py:L598-L611`, extend
`PlanPanel._on_budget_changed()` so any change to `turn_cost_usd`,
`turn_tokens_in`, or `turn_tokens_out` also refreshes the collapsed header
state in the same callback:

```python
budget.update_budget(...)
self._rebuild_header()
self._refresh_budget_visibility(has_active, calls)
```

`has_active` and `calls` must be recomputed from current `self.app.planned_calls`
inside `_on_budget_changed()`. Do not rely on a stale cached value from the last
`planned_calls` watcher run. The full updated body must look like:

```python
def _on_budget_changed(self, _=None) -> None:
    try:
        from hermes_cli.tui.plan_types import PlanState  # local import — avoids circular at module level
        cost_usd  = float(getattr(self.app, "turn_cost_usd",   0.0) or 0.0)
        tokens_in = int(  getattr(self.app, "turn_tokens_in",  0)   or 0)
        tokens_out= int(  getattr(self.app, "turn_tokens_out", 0)   or 0)
        budget = self.query_one(_BudgetSection)
        budget.update_budget(cost_usd, tokens_in, tokens_out)
        planned_calls = list(getattr(self.app, "planned_calls", []) or [])
        has_active = any(
            getattr(c, "state", None) == PlanState.RUNNING
            for c in planned_calls
        )
        calls = planned_calls
        self._rebuild_header()
        self._refresh_budget_visibility(has_active, calls)
    except Exception:
        pass  # swallow: DOM query (_BudgetSection, _ChipSegment) can fail during
              # app teardown or before compose(); any budget-refresh failure is
              # non-fatal — stale header is acceptable, a crash is not.
```

`except Exception: pass` is permitted here only because:
1. All failures are DOM query errors (`NoMatches`) or attribute errors on a
   partially-constructed app; none indicate logic bugs.
2. The callback is a reactive watcher — exceptions propagate up to Textual's
   internal watcher runner, which would silence them anyway in production.
3. Budget display is cosmetic; silent failure leaves the header stale for at most
   one more `_rebuild()` cycle.

Any other `except` block added to `_on_budget_changed` during implementation
must follow the same rule: either re-raise, log with `exc_info=True`, or include
an explicit comment of at least this specificity.

### Tests (3)

- `test_budget_predicate_parity` — source-level test using `inspect.getsource`:
  extract the `_show_chip` method source and the `_refresh_budget_visibility`
  method source, assert **both** contain all three predicate legs
  (`cost_usd`, `tokens_in`, `tokens_out`). Checking only `tokens_out` is
  insufficient: it passes if one site mentions `tokens_out` in dead code or a
  comment, and it cannot detect `cost_usd` or `tokens_in` being silently dropped
  from one side. The three-leg check proves structural parity — both sites include
  all three components of the shared `budget_non_zero` predicate:
  ```python
  import inspect
  from hermes_cli.tui.widgets.plan_panel import PlanPanel, _PlanPanelHeader
  # _show_chip is on _PlanPanelHeader, not PlanPanel
  chip_src   = inspect.getsource(_PlanPanelHeader._show_chip)
  budget_src = inspect.getsource(PlanPanel._refresh_budget_visibility)
  for term in ("cost_usd", "tokens_in", "tokens_out"):
      assert term in chip_src,   f"_show_chip missing '{term}' predicate leg"
      assert term in budget_src, f"_refresh_budget_visibility missing '{term}' predicate leg"
  ```
  This does not prove the two predicates are logically identical (that would
  require behavioral tests), but it does prove both sites reference all three
  budget dimensions — matching the spec's required expression
  `cost_usd > 0 or tokens_in > 0 or tokens_out > 0` on both sides.
  The two behavioral tests below (`test_plan_collapsed_chip_shows_token_budget_when_cost_zero`
  and `test_plan_budget_visibility_treats_output_only_usage_as_meaningful`)
  provide the complementary runtime proof for each site independently.

- `test_plan_collapsed_chip_shows_token_budget_when_cost_zero` — set completed
  calls, `turn_cost_usd=0`, `turn_tokens_in=1234`, `turn_tokens_out=56`,
  collapsed true, call `PlanPanel._on_budget_changed()` without changing
  `planned_calls`, and assert `#chip-cost.display is True` and the
  rendered/update text contains compact input and output token values,
  including the budget direction signal: `1.2k↑` and `56↓`, or `1.2k in` and
  `56 out` if the implementation uses an ASCII fallback. This test must prove
  the collapsed header refreshed from the budget watcher path rather than from
  an unrelated `_rebuild()` or collapse toggle.
- `test_plan_budget_visibility_treats_output_only_usage_as_meaningful` — set
  `turn_cost_usd=0`, `turn_tokens_in=0`, `turn_tokens_out=56`, expanded mode,
  call `_refresh_budget_visibility()`, and assert the expanded budget row
  remains visible (`budget_non_zero` path true, relevant budget widget display
  true) even though input tokens and rounded cost are zero.

### Required existing test updates

- Update `tests/tui/test_plan_panel_p0.py::TestBudgetVisibility._make_panel` so
  the `MagicMock` app fixture sets `turn_tokens_out` to a real integer default
  (`0` in the zero-budget cases, non-zero when the test needs output-only
  budget) instead of relying on an implicit `MagicMock` attribute.
- Update `tests/tui/test_plan_panel_p0.py::TestBudgetVisibility::test_refresh_budget_hides_when_zero_budget`
  so it remains the zero-cost, zero-input, zero-output case and still asserts
  hidden budget visibility.
- Add or rename one `tests/tui/test_plan_panel_p0.py::TestBudgetVisibility`
  case that sets `cost_usd=0.0`, `tokens_in=0`, `turn_tokens_out=56`, calls
  `_refresh_budget_visibility(has_active=False, calls=[])`, and asserts
  `_BudgetSection` stays visible. This is the p0 regression guard for the new
  `tokens_out` predicate.
- Update `tests/tui/test_plan_panel_p1.py:test_chip_cost_hidden_when_zero`.
  The old assertion (`display=False when cost_usd == 0`) must be split so the
  zero-cost/no-token case may still hide, but the zero-cost/non-zero-token case
  now shows the collapsed budget chip with token usage text.
  If clearer, replace it with:
  `test_chip_cost_hidden_when_zero_and_no_tokens` and
  `test_chip_cost_shows_token_usage_when_cost_zero_but_tokens_non_zero`.

---

## Implementation order

1. STATUS-1 first — HIGH. Replace unsupported streaming dimming with
   render-visible dimming for explicitly styled `StatusBar` spans and the
   mounted `HintBar` streaming render path; update the old CSS-opacity test in
   `tests/tui/test_bar_snr_p0.py`.
2. INPUT-2 second — HIGH. Keep compact locked legends visible and update the
   old compact-legend test in `tests/tui/test_input_feedback_completion.py` so
   the suite stops asserting blanket hiding.
3. PLAN-1 third — HIGH. Share one `budget_non_zero` predicate across
   collapsed and expanded plan budget paths, rebuild the header on
   budget-reactive changes, update the p0 helper/zero-budget visibility cases
   in `tests/tui/test_plan_panel_p0.py`, and update the old zero-cost chip test
   in `tests/tui/test_plan_panel_p1.py`.
4. STATUS-2 fourth — MEDIUM. Replace both hard-coded `running` append branches
   with label-specific rendering and animation behavior, plus the `status_phase`
   watch requirement and the existing hard-coded `running` assertions in
   `tests/tui/test_status_widgets.py` and `tests/tui/test_bar_snr_p0.py`.
5. INPUT-1 fifth — unchanged narrow fix.

---

## Test file layout

```python
# tests/tui/test_input_status_plan_ux.py

class TestInputHeightOverride: ... # 2 tests
class TestInputLegendCompact: ...  # 2 tests
class TestStatusBarStreaming: ...  # 2 tests
class TestStatusBarPhases: ...     # 3 tests
class TestPlanCollapsedBudget: ... # 3 tests  (budget_predicate_parity + 2 functional)
# Total new tests: 12
```

Additional required edits in existing files:

- `tests/tui/test_bar_snr_p0.py` — replace the old opacity assertion.
- `tests/tui/test_input_feedback_completion.py` — replace the old blanket compact-hide assertion.
- `tests/tui/test_plan_panel_p0.py` — update `_make_panel()` and the zero-budget visibility cases for `turn_tokens_out`.
- `tests/tui/test_plan_panel_p1.py` — replace the old zero-cost-hidden assertion.
- `tests/tui/test_status_widgets.py` — replace the old hard-coded `running` label assertions with phase-specific expectations.

Use pure render tests where possible. Use targeted mounted tests only for
focus/class behavior and for verifying final TCSS behavior under a mounted app.
