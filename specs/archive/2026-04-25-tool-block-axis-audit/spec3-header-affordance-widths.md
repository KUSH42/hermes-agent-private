# Tool Block — Header & Affordance Widths Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit H1, M3, H5, M10, L1
**Test file:** `tests/tui/test_header_affordance_widths.py`
**Estimated tests:** 24

---

## Summary

The header tail trim (`_DROP_ORDER`) drops user-feedback and error-recovery affordances *before* low-signal cosmetic chips, so narrow widths strip exactly the information the user needs most. The label→tail gap is also clamped to 8 cells (`tool-header-max-gap`), forcing the stats column to wander horizontally per row. The collapsed action strip cache freezes at first build, ignoring later-discovered tools. FooterPane's `compact` CSS hides stderr while keeping exit chip — error context goes dark on resize. Separator color is too close to text dim.

This spec re-prioritizes drop-order around what carries signal, removes the gap clamp, refreshes the strip cache lazily per call, swaps which footer rows survive `compact`, and shifts the separator token a step darker.

No new files. Surgical edits across four modules: `layout_resolver.py`, `_header.py`, `_footer.py`, `_grammar.py`.

---

## Review — Pass 1 (2026-04-26)

### HIGH

**H-1 — HW-1 targets wrong file and is incomplete**

`_DROP_ORDER` constants were moved to `layout_resolver.py` by DU-3. `_header.py:54-65` no longer contains the list — it only re-exports `_DROP_ORDER = _DROP_ORDER_DEFAULT` as a legacy alias (line 68). The real fix site is `hermes_cli/tui/tool_panel/layout_resolver.py:56-98`.

More critically, the spec only shows the new body for `_DROP_ORDER_DEFAULT`. The same priority inversion exists in all three tier lists:

- `_DROP_ORDER_HERO` (lines 69-79): `flash` at 0, `remediation` at 1, `stderrwarn` at 2 — both recovery affordances dropped immediately
- `_DROP_ORDER_COMPACT` (lines 81-92): `remediation` at 1 — still dropped early despite stderrwarn surviving longer in this tier

The spec must show the corrected body for all three lists, or explicitly state which lists change and explain why leaving a tier unchanged is correct.

**H-2 — HW-4 `.footer-stderr-tail-suffix` element is unspecified**

The CSS rule `FooterPane.compact .footer-stderr-tail-suffix { display: block; }` presupposes a DOM node with class `footer-stderr-tail-suffix`. That node does not exist in the current `_footer.py` DOM (confirmed: no match in grep). The spec must specify:
1. Whether `_render_stderr` adds a suffix element inline (as a `Text` span) or whether a separate `Static` widget is mounted alongside `_stderr_row`.
2. If it is a `Static`, where it is mounted in `compose()` and what its initial CSS state is.

Without this, the CSS rule is a no-op and implementers must guess.

### MEDIUM

**M-1 — HW-3 test description implies non-existent registration API**

`test_collapsed_actions_picks_up_new_category` says "register category between two calls → second call sees new actions." `_build_collapsed_actions_map` is a hard-coded dict over a fixed `ToolCategory` enum — there is no external registration surface. The test must instead patch `_build_collapsed_actions_map` to return different dicts on successive calls, then assert the second result differs. Rename the test to `test_consecutive_calls_not_cached` and update the description accordingly.

**M-2 — HW-6 invariant test scope doesn't cover HERO and COMPACT tiers**

The meta-test reads `order = _DROP_ORDER` which resolves to the DEFAULT alias. If H-1 is fixed and all three tier lists are updated, the invariant test should import and check all three: `_DROP_ORDER_DEFAULT`, `_DROP_ORDER_HERO`, `_DROP_ORDER_COMPACT`. The spec should expand the test body to loop over the three lists, or add three separate assertions.

### LOW

**L-1 — HW-2 doesn't verify no other callers of `_resolve_max_header_gap` before deletion**

`_resolve_max_header_gap` appears only in `_header.py` (line 42 def, line 186 docstring ref, line 458 call). The spec should explicitly state that the deletion is safe after line 458 is removed because there are no callers outside the module. No code change needed — just add a one-liner to the fix description.

**L-2 — HW-5 ΔE formula unspecified**

`ΔE > 5` could mean CIE76, CIE94, or CIEDE2000. These give different numeric results for the same two colors. Specify which formula the assertion uses (CIE76 via `colormath` or a manual Euclidean distance in RGB is simplest for a unit test).

**L-3 — HW-5 text-muted baseline conditional**

The spec writes "if `text-muted` is `#7a7a8a`" — but the actual default for `muted` in `SkinColors.default()` is `#888888`, not `#7a7a8a`. Commit to a concrete new default for `separator_dim` (e.g., `#4a4a5a`) and drop the conditional phrasing.

---

## Review — Pass 3 (2026-04-26)

### LOW

**L-5 — HW-4 compact path raises IndexError on empty stderr**

In the proposed `_render_stderr` compact branch:
```python
lines = lines[-1:]
result.append(f"  {lines[0]}  (e for full)", ...)
```
If `tail.strip().splitlines()` yields an empty list, `lines[-1:]` is `[]` and `lines[0]` raises `IndexError`. The existing non-compact loop avoids this by iterating `lines[-8:]` (empty loop when empty). Add an early guard:

```python
if not lines:
    return result
if self.has_class("compact"):
    ...
```

---

## Review — Pass 2 (2026-04-26)

### HIGH

**H-3 — HW-5 fix direction is backwards**

`separator_dim` is used as `style=f"dim {self._colors().separator_dim}"` at both line 356 and line 429 of `_header.py`. The `dim` SGR attribute (ANSI code 2) further reduces brightness of the stated color. With `separator_dim="#444444"` on a dark terminal background (~`#1a1a1a`), the separator is already near-invisible — the reason segments "merge" is that the separator disappears, not that it resembles `text-muted`.

The spec's proposed fix (`#323232`) pushes the base color even darker, making the separator more invisible. This is the wrong direction.

**Correct fix:** Remove the redundant `dim` modifier and raise the base color to a value that renders the separator visibly mid-gray. Specifically:

1. At both call sites (lines 356 and 429 of `_header.py`), change `f"dim {self._colors().separator_dim}"` → `self._colors().separator_dim` (drop `dim`).
2. Set `separator_dim="#555555"` in `SkinColors.default()` — visibly lighter than the body text-dim range but darker than `muted="#888888"`. Same in four bundled skins.

The contrast assertion should then be: `separator_dim` linearised-RGB luminance is between `#333333` and `#777777` (guards against reverting to invisible or bleeding into `muted`).

### LOW

**L-4 — Summary module count stale after H-1 fix**

Summary says "Five surgical edits across three modules." With HW-1 now targeting `layout_resolver.py` (not `_header.py` for the drop-order edit), the modules are: `layout_resolver.py`, `_header.py` (gap clamp + separator style), `_footer.py` (cache + compact CSS), `_grammar.py` (separator_dim default). That is four modules. Update the summary.

---

## HW-1 — Drop order prioritizes recovery and feedback

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:56-98` (not `_header.py` — constants moved by DU-3):
`_header.py` only holds the re-export alias `_DROP_ORDER = _DROP_ORDER_DEFAULT` (line 68).

```python
_DROP_ORDER: list[str] = [
    "flash", "remediation", "stderrwarn", "chip", "linecount",
    "duration", "diff", "hero", "chevron", "exit",
]
```

Drops first → drops earliest. Problem present in all three tier lists in `layout_resolver.py`:

- `_DROP_ORDER_DEFAULT` and `_DROP_ORDER_HERO`: `flash` at 0, `remediation` at 1, `stderrwarn` at 2 — recovery affordances gone first
- `_DROP_ORDER_COMPACT`: `remediation` at 1 — still dropped early (stderrwarn is at 7, which is already correct)

### Fix

Update `hermes_cli/tui/tool_panel/layout_resolver.py`. Replace all three tier lists:

```python
_DROP_ORDER_DEFAULT: list[str] = [
    "chip",          # browse-badge — purely contextual, lowest signal
    "linecount",     # size context, derivable
    "duration",      # often available via age microcopy in footer
    "flash",         # ephemeral — accept loss when space is tight
    "chevron",       # collapse hint — preserve mid-priority
    "diff",          # structural — preserve
    "hero",          # primary summary — preserve
    "stderrwarn",    # "press e for stderr" — recovery affordance
    "remediation",   # error explanation — recovery affordance
    "exit",          # highest signal: always keep
]

_DROP_ORDER_HERO: list[str] = [
    "chip",
    "linecount",
    "duration",
    "flash",
    "diff",
    "chevron",
    "stderrwarn",    # recovery affordance — preserve
    "remediation",   # recovery affordance — preserve
    "exit",
]

_DROP_ORDER_COMPACT: list[str] = [
    "chip",
    "linecount",
    "flash",
    "diff",
    "hero",
    "chevron",
    "duration",
    "stderrwarn",    # already correct position — kept
    "remediation",   # moved from 1 → 8: recovery affordance now preserved
    "exit",
]
```

`_DROP_ORDER_BY_TIER` dict (lines 94-99) references the same names — no change needed there.

Hero promotion clause (lines 101-106 of `layout_resolver.py` — drop hero before others when only `{hero, flash}` present and over budget) stays unchanged — it is a layout invariant, not a priority statement.

### Behavior table

| Width | Segments present                              | Surviving (priority order) |
|-------|-----------------------------------------------|----------------------------|
| 80    | chip,linecount,duration,flash,chevron,diff,hero,stderrwarn,remediation,exit | all |
| 50    | same                                          | flash,chevron,diff,hero,stderrwarn,remediation,exit (chip+linecount+duration dropped) |
| 30    | same                                          | hero,stderrwarn,remediation,exit |
| 20    | same                                          | exit |

### Tests (5)

- `test_narrow_keeps_remediation_over_chip` — width 30 → remediation survives, chip gone
- `test_narrow_keeps_stderrwarn_over_duration` — width 35 → stderrwarn survives, duration gone
- `test_very_narrow_keeps_only_exit` — width 18 → only exit segment remains
- `test_flash_dropped_before_chevron` — width forces choice → flash goes first, chevron stays
- `test_hero_demotion_invariant_preserved` — `{hero, flash}` only + over budget → hero dropped first (line 101-106 path unchanged)

---

## HW-2 — Remove header label→tail gap clamp

### Problem

`hermes_cli/tui/tool_blocks/_header.py:458-459`:

```python
_gap_cap = _resolve_max_header_gap(self)
pad = min(max(0, available - label_used), _gap_cap)
```

`tool-header-max-gap` defaults to 8. With label=10, available=50: pad=8 means the tail floats 32 cells to the left of the right edge — different per row depending on label length. Vertical scan loses column alignment.

### Fix

Remove the `_gap_cap` clamp:

```python
pad = max(0, available - label_used)
```

After removing the call on line 458, `_resolve_max_header_gap` has no callers outside `_header.py` (verified: only definition at line 42, docstring reference at line 186, and call at 458). Delete the helper and `MAX_HEADER_GAP_CELLS_FALLBACK` constant. `tool-header-max-gap` skin var becomes a no-op — leave it in skin definitions for backward compat for one release, document removal in next skin migration.

### Tests (3)

- `test_tail_right_aligns_at_wide_widths` — width 100, short label → tail starts near right edge
- `test_tail_alignment_consistent_across_label_lengths` — label "a" vs label "longish_name" + same tail → tail right-edge identical
- `test_max_header_gap_skin_var_no_longer_consulted` — set `tool-header-max-gap=2` → gap unaffected

---

## HW-3 — Lazy refresh of `_COLLAPSED_ACTIONS` map

### Problem

`hermes_cli/tui/tool_panel/_footer.py:62-86`:

```python
_COLLAPSED_ACTIONS: "dict | None" = None

def _get_collapsed_actions(category):
    global _COLLAPSED_ACTIONS
    if _COLLAPSED_ACTIONS is None:
        _COLLAPSED_ACTIONS = _build_collapsed_actions_map()
    return _COLLAPSED_ACTIONS.get(category, [("?", "keys")])
```

Module-level cache initialized on first call, never invalidated. MCP / extension tools registered after first build get the empty fallback.

### Fix

Drop the cache; build per call. The map has 7 keys, dict construction is microseconds. Rationale comment:

```python
def _get_collapsed_actions(category: "object") -> "list[tuple[str, str]]":
    # Built per-call (not cached) so newly-registered tool categories
    # (MCP, dynamic) pick up affordances without invalidation hooks.
    try:
        return _build_collapsed_actions_map().get(category, [("?", "keys")])
    except Exception:
        _log.exception("collapsed-action map build failed for %r", category)
        return [("?", "keys")]
```

Delete `_COLLAPSED_ACTIONS` global and the `if … is None` guard. Add `import logging; _log = logging.getLogger(__name__)` at module top.

### Tests (3)

- `test_consecutive_calls_not_cached` — patch `_build_collapsed_actions_map` to return different dicts on first vs second call → assert second call returns the second dict (proves no caching)
- `test_collapsed_actions_logs_on_build_failure` — patch `_build_collapsed_actions_map` to raise → log captured + fallback returned
- `test_collapsed_actions_returns_fallback_for_unknown_category` — unknown value → `[("?", "keys")]`

---

## HW-4 — FooterPane compact swaps which row hides

### Problem

`hermes_cli/tui/tool_panel/_footer.py:212`:

```css
FooterPane.compact > .footer-stderr { display: none; }
```

At width < 50, stderr hides while artifact-row, action-row, remediation stay. Error block at narrow width: `exit 1`, `[r] retry`, no context for *why*.

### Fix

Swap rules. Under `compact`:

- Hide artifact-row (low signal — can be opened from full view)
- Keep stderr but clamp to 1 line via CSS `max-height: 1; overflow: hidden`
- Keep remediation (already 1-line typical)
- Action-row stays (retry button is critical)

CSS:

```css
FooterPane.compact > .artifact-row { display: none; }
FooterPane.compact > .footer-stderr {
    max-height: 1;
    overflow: hidden;
    color: $error 80%;
}
```

`_render_stderr` is modified to append `" (e for full)"` at the end of the single visible line when `FooterPane` has the `compact` class. This is rendered inline as a dim suffix in the `Text` object — no new DOM element needed. The suffix is produced inside `_render_stderr` by checking `self.has_class("compact")`:

```python
if not lines:
    return result
if self.has_class("compact"):
    # clamp to last 1 line + hint
    result.append(f"  {lines[-1]}  (e for full)", style=f"dim {_err}")
    return result
```

Remove the `.footer-stderr-tail-suffix` CSS selector — the hint is inline, not a separate widget.

`FooterPane.on_resize` already toggles the `compact` class on threshold cross — no change needed there.

### Tests (5)

- `test_compact_keeps_stderr_one_line` — width 40 + stderr_tail with 5 lines → only last line visible
- `test_compact_hides_artifact_row` — width 40 + artifacts present → artifact-row display=none
- `test_compact_keeps_action_row` — width 40 + retry action → action-row visible
- `test_wide_shows_all` — width 100 → stderr full, artifacts visible, actions visible
- `test_compact_remediation_visible` — width 40 + remediation set → remediation row visible

---

## HW-5 — Separator color shifted darker

### Problem

`hermes_cli/tui/tool_blocks/_header.py:356` (chevron separator) and `line 429` (meta separator):

```python
style=f"dim {self._colors().separator_dim}"
```

`separator_dim="#444444"` combined with the `dim` SGR modifier (ANSI code 2, reduces terminal brightness) makes the separator near-invisible on dark backgrounds — `·` disappears entirely, causing adjacent segments to appear merged.

### Fix

Two-part fix:

1. **`_header.py` lines 356 and 429** — drop the `dim` modifier; the color value itself carries the dimness:
   ```python
   # before
   style=f"dim {self._colors().separator_dim}"
   # after
   style=self._colors().separator_dim
   ```

2. **`_grammar.py` `SkinColors.default()`** — raise `separator_dim` to mid-dim range:
   ```python
   separator_dim="#555555",  # visible mid-gray; darker than muted (#888888), lighter than near-black
   ```

Same value (`#555555`) in the four bundled skins' `separator_dim` entries in DESIGN.md. If a skin defines `separator_dim` explicitly, the `_get()` override chain handles it — no special guard needed.

### Tests (3)

- `test_default_separator_dim_in_visible_range` — assert `SkinColors.default().separator_dim` linearised-RGB luminance is between 0.03 (not invisible) and 0.20 (not as bright as muted)
- `test_skin_override_separator_preserved` — call `SkinColors.from_app()` with a mock CSS-vars dict containing `"separator-dim": "#aabbcc"` → `separator_dim == "#aabbcc"`
- `test_separator_style_has_no_dim_modifier` — parse the style string used at line 429; assert it equals `SkinColors.default().separator_dim` and does not start with `"dim "`

---

## HW-6 — `_DROP_ORDER` regression guard

### Problem

`_DROP_ORDER` priority is load-bearing for narrow-width UX. A future contributor reordering it can silently drop the recovery affordances we just promoted.

### Fix

Add a meta-test that pins the relative priority invariants across **all three tier lists** (not the absolute order):

```python
from hermes_cli.tui.tool_panel.layout_resolver import (
    _DROP_ORDER_DEFAULT, _DROP_ORDER_HERO, _DROP_ORDER_COMPACT,
)

def _check_invariants(order: list[str], label: str) -> None:
    assert order[-1] == "exit", f"{label}: exit must be last"
    for recovery in ("remediation", "stderrwarn"):
        if recovery not in order:
            continue  # defensive: future tier lists may omit segments
        for cosmetic in ("chip", "linecount", "duration"):
            if cosmetic not in order:
                continue
            assert order.index(cosmetic) < order.index(recovery), \
                f"{label}: {cosmetic} must drop before {recovery}"

def test_drop_order_invariants():
    for order, label in [
        (_DROP_ORDER_DEFAULT, "DEFAULT"),
        (_DROP_ORDER_HERO,    "HERO"),
        (_DROP_ORDER_COMPACT, "COMPACT"),
    ]:
        _check_invariants(order, label)
```

Note: `_DROP_ORDER_HERO` has no `hero` key (hero is always shown in HERO tier, never in the drop list). The `continue` guards are defensive: future tier lists may legitimately omit segments, so the helper skips absent keys rather than hard-failing on them.

### Tests (1)

- `test_drop_order_invariants` — as above; loops over DEFAULT / HERO / COMPACT

---

## Implementation order

1. **HW-1** + **HW-6** together — drop-order change + invariant test in same commit
2. **HW-3** — independent module-cache fix
3. **HW-4** — independent CSS + render rewrite
4. **HW-2** — gap clamp removal; visually most disruptive, ship after others stable
5. **HW-5** — palette tweak; lowest blast radius, ship anytime

---

## Test file layout

```python
# tests/tui/test_header_affordance_widths.py

class TestDropOrder: ...                # 5 tests (HW-1)
class TestHeaderGapClamp: ...           # 3 tests (HW-2)
class TestCollapsedActionsCache: ...    # 3 tests (HW-3)
class TestFooterCompactRows: ...        # 5 tests (HW-4)
class TestSeparatorPalette: ...         # 3 tests (HW-5)
class TestDropOrderInvariants: ...      # 1 test  (HW-6)
# Total: 20 tests
```

(Spec header says 24 — 4 reserved for resize-flow integration tests in HW-4 if pilot harness is needed.)

Most tests are pure on `trim_tail_for_tier` / `_get_collapsed_actions` / `SkinColors` — no DOM mount. HW-4 needs a mounted `FooterPane` to assert CSS class behavior; use existing `tests/tui/test_footer_pane.py` fixture.
