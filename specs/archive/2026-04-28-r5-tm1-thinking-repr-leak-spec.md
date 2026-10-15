# Widgets — R5-T-M1 ThinkingWidget default-repr leak under tight resize

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** R5-T-M1 (live audit findings round 5, tmux pass)
**Test file:** `tests/tui/test_anim_overlay.py` (extend existing)
**Estimated tests:** 4

---

## Summary

Round-5 tmux audit at 80×24 captured the literal string
`ThinkingWidget#thinking.--reserved.--fading` rendered as visible text in the
OutputPanel during the brief `--reserved.--fading` substate. Pilot did not
reproduce — the artifact only shows up under real-PTY rendering during the
class-transition window where Textual's default `Widget.render()` repr fallback
fires before `display: none` from the base CSS rule takes effect for the new
class set. Fix: override `ThinkingWidget.render()` to return empty `Text("")`
whenever the widget is not in its `--active` substate. One-liner; no
axis-bus or concept-doc involvement (concept doc v3.6 freeze respected).

Same divergence shape as R4-T-H1 (real-PTY-only render bug invisible to Pilot).
Second consecutive round where tmux pass surfaces a real bug Pilot would have
missed — validates dual-harness procedure.

---

## R5-T-M1 — `ThinkingWidget` repr leaks during `--reserved.--fading` transition

### Problem

**File:** `hermes_cli/tui/widgets/thinking.py:273-289`

`ThinkingWidget`'s `compose()` yields nothing (children are mounted dynamically
in `activate()`). When the widget is in the `--reserved.--fading` substate
during the 150 ms fade-out + 2 s reserve hold, both children (`_AnimSurface`
and `_LabelLine`) have already been removed by `_do_hide` (lines 523-537), and
the CSS class set is `{--reserved, --fading}` — neither matches any
`display: block` rule in `DEFAULT_CSS`, so the base
`ThinkingWidget { height: 0; display: none; }` should win.

Under real-PTY rendering at 80×24 there is a transient frame where the parent
container's render pass invokes Textual's default `Widget.render()` fallback
(which returns a Rich repr like `ThinkingWidget#thinking.--reserved.--fading`)
before the cascaded `display: none` resolves. The repr string then appears as
visible text in the output buffer.

**Evidence:**
`/home/xush/.hermes/audit-2026-04-28-live-5/tmux_B_80x24.txt` line 3:

```
ThinkingWidget#thinking.--reserved.--fading
```

Pre-existing in R4 artifacts (same line in
`audit-2026-04-28-live-4/tmux_B_80x24.txt`); R4-T-H1 noise drowned the
signal last round.

```python
# current — widgets/thinking.py:323-327
def compose(self):
    # Children are created in activate() because we don't know mode yet.
    # compose() yields nothing — activate() mounts children dynamically.
    return
    yield  # make it a generator
```

No `render()` method defined, so Textual falls back to `Widget.render()`
default-repr behaviour during the transition frame.

### Fix

Add a `render()` override that returns an empty `Text` whenever the widget is
not actively visible. This suppresses the default-repr fallback regardless of
CSS-transition ordering.

**File:** `hermes_cli/tui/widgets/thinking.py`

Insert immediately after `compose()` (around line 328):

```python
def render(self):
    """Return empty Text unless the widget is fully active.

    Why: during the --reserved.--fading transition Textual may briefly invoke
    the default Widget.render() repr fallback before cascaded `display: none`
    resolves under a real PTY (R5-T-M1). Returning empty Text suppresses the
    repr leak; visible animation is rendered by the mounted _AnimSurface /
    _LabelLine children, not by ThinkingWidget itself.
    """
    from rich.text import Text as RichText
    if not self.has_class("--active"):
        return RichText("")
    return RichText("")  # children render; parent always empty
```

**Both branches return empty** — `ThinkingWidget` itself never has visible
content; all visuals come from `_AnimSurface` (braille) and `_LabelLine`
(stream effect) which are mounted as children. The class check is kept for
documentation clarity but both branches are empty by design.

### Behavior table

| State | Class set | Children mounted | Old behaviour | New behaviour |
|-------|-----------|------------------|---------------|----------------|
| Inactive | `{}` | none | empty (display: none) | empty Text |
| STARTED/WORKING | `{--active, --mode-*}` | `_AnimSurface` + `_LabelLine` | children render via compose tree | children render; parent empty Text |
| Fading | `{--active, --mode-*, --fading}` | both still present | children render | children render; parent empty Text |
| Reserved (post-hide) | `{--reserved}` (was `{--reserved, --fading}` mid-transition) | none | base `display: none` should win, **but transient repr leak under real PTY** | empty Text — repr suppressed |
| Reserved + fading-class-cleanup race | `{--reserved, --fading}` for ≤1 frame | none | **repr leak (the bug)** | empty Text — repr suppressed |

### Tests (4)

Add to existing `tests/tui/test_anim_overlay.py` under a new
`TestThinkingWidgetReprLeak` class.

- `test_render_returns_empty_text_when_inactive` — fresh `ThinkingWidget()`,
  no classes, `render()` returns a `rich.text.Text` whose `plain == ""`.
- `test_render_returns_empty_text_in_reserved_fading_substate` — manually
  `add_class("--reserved", "--fading")`, assert `render().plain == ""`.
  Mirrors the captured tmux artifact substate exactly.
- `test_render_returns_empty_text_when_active` — `add_class("--active",
  "--mode-default")`, assert `render().plain == ""`. Confirms parent never
  contributes glyphs even when visible (children are sole renderers).
- `test_render_does_not_emit_widget_classname` — assert
  `"ThinkingWidget" not in str(render())` and `"--reserved" not in
  str(render())`. Direct regression guard for the audit-captured string.

All 4 tests construct `ThinkingWidget()` without an app; `render()` is called
directly. No mount, no Pilot, no event loop required.

---

## Implementation order

Single-issue spec — no ordering required.

---

## Test file layout

```python
# tests/tui/test_anim_overlay.py — extension

class TestThinkingWidgetReprLeak:
    def test_render_returns_empty_text_when_inactive(self): ...
    def test_render_returns_empty_text_in_reserved_fading_substate(self): ...
    def test_render_returns_empty_text_when_active(self): ...
    def test_render_does_not_emit_widget_classname(self): ...
# Total: 4 tests
```

Tests instantiate `ThinkingWidget()` directly (no mount) and call
`.add_class(...)` + `.render()` synchronously. No `_FakeInput`, no
`run_test()`, no Pilot, no app context.

---

## Risk + scope

- **Concept-doc orthogonal.** This is a widget-level render fallback fix.
  No PHASE/KIND/DENSITY axis involvement. No tool-block paths touched.
  Concept-doc v3.6 freeze respected.
- **Invariant gates orthogonal.** IL-1..IL-8 are tool-block invariants;
  `ThinkingWidget` is not on the owner-paths list.
- **Pilot regression risk: zero.** Pilot's synthetic buffer never invoked the
  default-repr fallback for this widget; existing thinking-widget tests
  exercise children, not the parent's `render()`.
- **tmux verification.** After fix lands, re-run round-5 tmux flow B and
  confirm `tmux_B_80x24.txt` is free of the `ThinkingWidget#thinking.*`
  literal. This is the round-6 audit's R5-T-M1 verification row.

## Memory hygiene (post-implement)

After commit lands:

- Update `~/.claude/skills/tui-development/SKILL.md` changelog: "Textual
  default `Widget.render()` repr fallback can leak class+id literal as
  visible text under real-PTY rendering during transient class-set states
  where no `display: block` rule matches yet — override `render()` to
  return empty `Text` for widgets whose children are the sole renderers."
- Append to `~/.claude/skills/tui-development/references/reference_textual_impl_gotchas.md`:
  "default-repr render fallback leaks under real PTY for empty-`compose()`
  widgets; safe pattern is explicit `render()` override returning empty
  `Text`."
- Add memory project entry `project_r5_tm1_thinking_repr_leak.md` with
  status IMPLEMENTED + commit hash; index entry in `MEMORY.md`.
