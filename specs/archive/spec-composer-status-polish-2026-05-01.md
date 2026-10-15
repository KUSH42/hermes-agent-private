# Composer & Status — Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Startup screen audit LOW-11, LOW-12 (LOW-13 deferred — see "Deferred" section)
**Test file:** `tests/tui/test_composer_status_polish.py`
**Estimated tests:** 8

---

## Summary

Two small chrome inconsistencies on the bottom row: the composer placeholder uses double-spaces between hint tokens (`Type a message  @file  /cmd  !shell`) instead of the `·` separator used everywhere else; the status bar's compaction progress bar renders 10 empty cells (`▱▱▱▱▱▱▱▱▱▱`) at 0%, signalling activity where there is none. Both are token/format swaps, no architectural change.

LOW-13 (TitledRule reads as render artifact) is **deferred** — the proposed CS-3 fix conflicts with the existing `TitledRule.render()` pipeline (pulse animation, nameplate integration, error state, CSS-var hot-reload, fade gradient). A safe fix requires a separate spec scoped specifically to that widget. See "Deferred" below.

---

## CS-1 — Placeholder uses `·` separator with single spacing

### Problem

`hermes_cli/tui/input/widget.py:118`:

```python
_default_placeholder = "Type a message  @file  /cmd  !shell"
```

Two-space separators read as awkward gaps. The bottom status bar uses `·` as its segment separator throughout.

### Fix

Use single-space padding around `·` to match status-bar style precisely (status bar: `t.append(" · ", style="dim")` at `status_bar.py:775` — single space on each side):

```python
_default_placeholder = "Type a message · @file · /cmd · !shell"
```

Single spaces → no double-space runs anywhere in the string.

### Tests (3)

- `test_default_placeholder_uses_middle_dot` — instantiate `_HermesInputWidget(placeholder="")`; assert `widget.placeholder` (the inherited `TextArea.placeholder` attribute set via the `super().__init__(placeholder=...)` call at `widget.py:128`) contains `·`
- `test_default_placeholder_no_double_space_runs` — `"  "` (two consecutive spaces) does not appear in the placeholder string
- `test_explicit_placeholder_overrides_default` — `_HermesInputWidget(placeholder="custom")` retains `"custom"` (regression guard)

---

## CS-2 — Hide compaction bar when context usage rounds to 0%

### Problem

`hermes_cli/tui/widgets/status_bar.py:786-797` (existing):

```python
if enabled:
    if progress >= _compact_crit:
        t.append("[!] ", style="bold red blink")
    filled  = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
    bar_str = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
    bar_color = StatusBar._compaction_color(progress, _vars)
    t.append(" · ", style="dim")
    t.append(bar_str, style=bar_color)
    if _pct_enabled:
        pct_text = f"{min(100, max(0, int(round(progress * 100))))}%"
        t.append(" · ", style="dim")
        t.append(pct_text, style="dim")
```

When `progress == 0` (idle session, no tokens used), the bar renders as 10 empty cells `▱▱▱▱▱▱▱▱▱▱` plus ` 0%`. Dead chrome until usage begins.

### Fix

There are TWO render branches in `status_bar.py` that surface compaction state:

1. **Full-width branch (`width >= 60`)** at lines 786-797 — renders the 10-cell bar + optional `%`.
2. **Narrow branch (`40 <= width < 60`)** at lines 771-773 — renders a single `▰` glyph in compaction-color.

Both must hide at idle. Apply the gate to both.

#### Full-width branch (lines 786-797)

Compute the clamped percent integer once, then gate the bar AND the percent-text segment on `pct_int >= 1`. The `[!]` critical-threshold prefix moves **inside** the gate too — if `progress < 0.01`, it cannot have crossed `_compact_crit` (which is near 1.0), so this is a safe simplification, not a behavior change.

**Indentation context:** the `if enabled:` block at line 786 is nested inside `else:` from `if not model:` at line 782. The replacement preserves that nesting — shown here with the surrounding `else:` wrapper so indentation is unambiguous:

```python
        else:  # existing line 784, inside `else` arm of `if not model:`
            _append_status_segment(t, model, _model_style, streaming=_status_streaming)  # existing line 785
            if enabled:                                                                   # replacement starts here
                pct_int = min(100, max(0, int(round(progress * 100))))
                if pct_int >= 1:
                    if progress >= _compact_crit:
                        t.append("[!] ", style="bold red blink")
                    filled  = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
                    bar_str = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
                    bar_color = StatusBar._compaction_color(progress, _vars)
                    t.append(" · ", style="dim")
                    t.append(bar_str, style=bar_color)
                    if _pct_enabled:
                        t.append(" · ", style="dim")
                        t.append(f"{pct_int}%", style="dim")
            if show_ctx_label:                                                            # existing line 798, unchanged
                t.append(" · ", style="dim")
                _append_status_segment(t, ctx_label, "dim", streaming=_status_streaming)
            if session_label:                                                             # existing line 801, unchanged
                t.append(f" · {session_label}", style="dim")
```

The `min(100, max(0, …))` clamp on `pct_int` matches the existing line-795 formula exactly; no overshoot rendering (`102%`).

#### Narrow branch (lines 771-773)

Apply the same `pct_int >= 1` gate around the single-glyph render:

```python
if enabled:
    pct_int = min(100, max(0, int(round(progress * 100))))
    if pct_int >= 1:
        pct_color = StatusBar._compaction_color(progress, _vars)
        t.append(" ▰", style=pct_color)
```

The `_compact_crit` `[!]` prefix does not appear in the narrow branch (existing source omits it), so no critical-threshold gating is needed here.

**Note on `_compact_crit`:** the existing source uses this constant only in the full-width branch as a critical-threshold marker. Locate its definition (search `_compact_crit\s*=` in `status_bar.py`); confirm the value is near 1.0 (typically 0.95) before landing the rewrite. If `_compact_crit < 0.01`, the gate would suppress the `[!]` warning at sub-1% progress — that should be flagged in implementation, not silently changed.

### Behavior table

| `progress` | `pct_int` | Output for the bar+pct segments |
|------------|-----------|---------------------------------|
| 0.0        | 0         | hidden (no `[!]`, no bar, no `0%`) |
| 0.004      | 0 (rounds) | hidden |
| 0.01       | 1         | ` · ▰▱▱▱▱▱▱▱▱▱ · 1%` |
| 0.5        | 50        | ` · ▰▰▰▰▰▱▱▱▱▱ · 50%` |
| 0.95       | 95        | ` · ▰▰▰▰▰▰▰▰▰▱ · 95%`, with `[!]` prefix when `_compact_crit ≤ 0.95` (governed by the existing `_compact_crit` constant — see "Note on `_compact_crit`" below; row included for completeness, no behavior change vs. existing source at this progress level) |
| 1.05 (overshoot) | 100  | clamped to 100% display, bar full, `[!]` if reached |
| 0.5, `_pct_enabled=False` | 50 | bar shown (` · ▰▰▰▰▰▱▱▱▱▱`), `%` segment omitted (intentional — `_pct_enabled` controls the percent-text suffix only) |
| 0.5, narrow width | 50 | single ` ▰` glyph in compaction color (narrow branch) |
| 0.0, narrow width | 0 | no glyph (narrow branch hidden by same gate) |

### Tests (5)

- `test_bar_hidden_at_zero_progress_full_width` — `width=80, progress=0.0` → rendered status text contains no `▱` and no `▰`
- `test_bar_hidden_when_rounds_to_zero` — `width=80, progress=0.004` (rounds to 0%) → no bar, no `0%`
- `test_bar_shown_at_one_percent` — `width=80, progress=0.01` → bar present (1 filled `▰` and 9 empty `▱`), `1%` substring present
- `test_percent_clamped_on_overshoot` — `width=80, progress=1.05` → rendered text contains `100%`, not `105%` (regression guard for the existing clamp)
- `test_narrow_glyph_hidden_at_zero` — `width=50, progress=0.0` → rendered status text contains no `▰` glyph (narrow branch hidden by gate). At `progress=0.5` same width, `▰` glyph IS present.

---

## Deferred — LOW-13: TitledRule rule-as-artifact

The original CS-3 proposed rewriting `TitledRule.render()` to add a label and switch to dim color. Investigation against `hermes_cli/tui/widgets/renderers.py:627-900+` shows that path:

- Dispatches between `_render_progress_bar()` (when `progress >= 0.5`) and `_render_normal()`.
- In `_render_normal()` it composes: title with leading-space accent, brand-glyph with idle/active/error color via `_pulse_t` and `lerp_color`, an optional nameplate (`self._nameplate.render()`), a state-suffix glyph (`⟳`), per-response metrics (`tok/s`, elapsed), a `HH:MM` timestamp, and a per-character fade gradient on the fill cells.
- Reads colors via `_live_colors()` which returns a **4-tuple** `(fade_start, fade_end, accent, title_color)` from CSS vars (`rule-dim-color`, `rule-bg-color`, `rule-accent-color`) for hot-reload.

A wholesale `render()` replacement (as originally proposed) would silently delete the nameplate animation, response metrics, timestamp, and fade gradient. The actual fix surface is one of:

1. **Adjust `rule-dim-color` skin defaults** so the fade reads as deliberate structure rather than artifact. Currently `#888888` (mid-gray) on the default skin; bumping to a higher-contrast value would help.
2. **Adjust `response_label` default** so the embedded label reads more clearly as a section header (e.g., add a glyph delimiter).
3. **Add a leading filled segment** before the title in `_render_normal()` so the rule has visible left-anchor weight.

Each is a small, surgical change but each requires its own behavior table and test plan against the full `_render_normal()` matrix (idle / running / error / streaming / scrollback, with and without nameplate, with and without metrics, with and without timestamp). That deserves its own spec — `spec-titledrule-affordance.md` — not a smuggled-in change here.

**Action:** Do not implement LOW-13 in this spec. Open a separate ticket for the dedicated TitledRule spec.

---

## Implementation order

1. **CS-1** first — one-line change in `input/widget.py`
2. **CS-2** — small refactor in `status_bar.py` render path

Both independent; either order works.

---

## Test file layout

```python
# tests/tui/test_composer_status_polish.py

class TestCS1Placeholder:    ...   # 3 tests
class TestCS2BarIdleHide:    ...   # 5 tests
# Total: 8 tests
```

CS-1 instantiates the widget directly (no DOM mount needed). CS-2 calls the status-bar render path via `types.SimpleNamespace` for the args struct, asserts on the resulting `Text.plain`.
