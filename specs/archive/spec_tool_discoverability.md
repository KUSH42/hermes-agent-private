# Tool Call — Discoverability Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit H6, L5 (focus hint absent; prefix legend buried). M7 (binding collision) moved to Density Unification spec DU-6.
**Prerequisite:** DU-6 from `spec_tool_density_unification.md` must land before DC-1 ships (DC-1 DEFAULT_HINTS references the `[t] kind` binding that DU-6 renames).
**Test file:** `tests/tui/test_discoverability.py`
**Estimated tests:** 15

---

## Summary

ToolPanel has 26 keybindings, all `show=False`. No focus hint. `f1` is the
only discovery path. Filter prefixes (`file:`, `shell:`, `error:`) are
documented only in placeholder text. This spec adds:

1. A focus-driven hint line in ToolPanel.
2. An inline filter-prefix legend in ToolsOverlay.

The `t` binding collision (originally DC-2) is folded into Density
Unification spec DU-6 to keep DU's prerequisites self-contained.

---

## DC-1 — ToolPanel focus shows context-appropriate hint line

### Problem

`tool_panel/_core.py:70–100,159` (approximate). 26 bindings, `show=False`.
`_hint_row` prepared at line 159 but content empty. Users learn keybindings
by guessing or pressing `f1`.

### Fix

Add `_hint_row` content driven by focus state. Three hint sets:

```python
DEFAULT_HINTS = ("[y] copy", "[t] kind", "[r] retry", "[e] stderr", "[f1] all")
ERROR_HINTS   = ("[y] copy", "[e] stderr ▸", "[r] retry", "[f1] all")
COLLAPSED_HINTS = ("[Enter] expand", "[y] copy", "[f1] all")
```

Note: `[t] kind` in DEFAULT_HINTS refers to the binding introduced by DU-6.
This module must not ship before DU-6 lands.

#### `_format(hints)` contract

`_format` joins the tuple with `" · "` separators. If the resulting string
exceeds the widget's available width (in terminal character cells), items are
dropped from the right (lowest priority first) until the string fits, with
`"…"` inserted before the always-present `"[f1] all"` tail.
`[f1] all` is never dropped — if even the tail alone overflows, it is
truncated at the character boundary.

`_available_width()` returns `self.content_region.width` (Textual's content
area width in cells, excluding border/padding).

```python
def _format(self, hints: tuple[str, ...]) -> str:
    full = " · ".join(hints)
    w = self._available_width()   # content area width in terminal cells
    if w >= len(full):
        return full
    # hints[-1] is always "[f1] all"; never dropped
    body = list(hints[:-1])       # droppable items, highest-priority first
    tail = hints[-1]
    while body:
        body.pop()                # drop lowest-priority droppable item
        candidate = " · ".join(body + ["…", tail])
        if w >= len(candidate):
            return candidate
    # Even "… · [f1] all" doesn't fit — truncate tail at boundary
    return tail[:w]
```

Hint row is visible when ToolPanel has focus. The `--has-affordances` CSS
class causes the hint row to be **permanently visible** (not just on focus)
for screen-reader and keyboard-only workflows; this class is set externally
via the existing `_has_affordances` flag and the two display modes do not
interact — focus controls the row's default visibility, `_has_affordances`
overrides it to always-visible.

#### `_is_error()` contract

`_is_error()` returns `True` when `self._view_state.phase == ToolCallPhase.DONE
and self._view_state.exit_code not in (None, 0)`. This mirrors the existing
`tool-panel--error` CSS class gate in `_core.py`.

### Behavior table

| State | `--has-affordances` | Focused | Hint shown |
|-------|---------------------|---------|------------|
| DEFAULT | no | yes | `[y] copy · [t] kind · [r] retry · [e] stderr · [f1] all` |
| DEFAULT | no | no | hidden |
| DEFAULT | yes | any | `[y] copy · [t] kind · [r] retry · [e] stderr · [f1] all` |
| ERROR | no | yes | `[y] copy · [e] stderr ▸ · [r] retry · [f1] all` |
| ERROR | no | no | hidden |
| ERROR | yes | any | `[y] copy · [e] stderr ▸ · [r] retry · [f1] all` |
| COLLAPSED | no | yes | `[Enter] expand · [y] copy · [f1] all` |
| COLLAPSED | no | no | hidden |
| COLLAPSED | yes | any | `[Enter] expand · [y] copy · [f1] all` |

`--has-affordances` shows the correct hint for the current state regardless
of focus. `[e] stderr ▸` arrow indicates "more info available" and
distinguishes error state from the DEFAULT hint.

### Tests (6)

- `test_hint_appears_on_focus`
- `test_hint_hidden_on_blur`
- `test_error_hint_shows_stderr_arrow`
- `test_collapsed_hint_shows_expand_first`
- `test_hint_truncates_on_narrow_width` — set widget width < full hint string length; assert dropped items and trailing `… [f1] all`
- `test_hint_always_visible_when_has_affordances` — replaces `test_f1_still_opens_full_help` (see note below)

> **Note:** `test_f1_still_opens_full_help` was removed. DC-1 does not change
> `f1` behavior; testing it here would test pre-existing behavior unrelated to
> this spec. The affordances test replaces it with a DC-1-specific contract.

---

## DC-2 — *Moved to DU-6*

`t` binding rename is handled by Density Unification spec DU-6 to bundle the
prerequisite with the foundational landing. See
`spec_tool_density_unification.md` § DU-6.

---

## DC-3 — Filter prefix legend in ToolsOverlay

### Problem

`tools_overlay.py` (approx. line 766) defines prefixes (`file:`, `shell:`,
`error:`). A placeholder text (approx. line 356) reads
`"filter… (prefix: file: shell: error:)"` — buried and not scannable.

### Fix

Add a one-line legend strip beneath the filter input:

```
prefixes: [file:] [shell:] [error:]   examples: file:src/   shell:git
```

Strip uses dim styling. The implementation checks
`session.discoverability.tools_filter_first_use` at overlay-open time to
select one of two visibility modes:

**Auto-hide mode** (`tools_filter_first_use == False`, default): Strip is
visible on open. The overlay maintains `_prefix_used: bool = False` as an
instance attribute (not the persistent session flag). A *successful filter*
(defined below) sets `_prefix_used = True`, hiding the strip. When the filter
input value becomes an empty string, `_prefix_used` is reset to `False` and
the strip reappears. When the overlay **closes**, if `_prefix_used` is `True`
at close time, the implementation writes `tools_filter_first_use = True` to
session state. This deferred write allows within-session reappear-on-clear
while still persisting the dismiss if the overlay closes with an active
prefix filter.

**Permanent-dismiss mode** (`tools_filter_first_use == True`): On open, the
strip starts hidden. Clearing the filter input does **not** bring it back.
The flag is never reset to `False`.

**"Successful filter" definition:** A filter is successful when the filter
input contains a recognized prefix (`file:`, `shell:`, `error:`) followed by
at least one non-whitespace character AND the filtered tool list is non-empty.
Plain text searches (no prefix) do not count as "using the prefix syntax" and
do not trigger the hide or set the flag.

#### Session state field

`session.discoverability` is a `DiscoverabilityState` dataclass defined in
`hermes/tui/services/session_state.py` (or equivalent session-state module).
Add:

```python
@dataclass
class DiscoverabilityState:
    tools_filter_first_use: bool = False
```

`DiscoverabilityState` is a field on the existing session state object
(whichever class `SessionManager` serializes). It serializes as a plain
JSON-compatible dict and deserializes with default values, so missing keys
from older sessions fall back to `False` without error.

### Tests (5)

- `test_legend_strip_visible_on_first_open`
- `test_legend_hides_after_first_successful_filter` — perform a `file:`-prefixed filter with ≥1 result; assert strip hidden
- `test_legend_reappears_when_filter_cleared` — with `tools_filter_first_use=False`, perform a successful filter (strip hides), clear input; assert strip reappears
- `test_legend_persists_dismissed_state_across_sessions` — set `tools_filter_first_use=True` in state; open overlay; assert strip starts hidden and does not reappear on clear
- `test_legend_examples_match_active_prefixes` — assert strip text derives from `KNOWN_PREFIXES` (see DC-4)

---

## DC-4 — `KNOWN_PREFIXES` documented at single source

### Problem

`tools_overlay.py` lists prefixes at one site. The DC-3 legend would
otherwise hardcode them again. Drift risk: add a prefix in one place, forget
the other.

### Fix

Single source: `tools_overlay.py` exports `KNOWN_PREFIXES` (no leading
underscore — it is imported by the legend widget and by tests). Type:
`tuple[str, ...]` frozen at module level.

```python
KNOWN_PREFIXES: tuple[str, ...] = ("file:", "shell:", "error:")
```

Legend renders from `KNOWN_PREFIXES`. Placeholder text builds from the same
constant. The existing prefix-dispatch logic in `tools_overlay.py` uses this
constant as its authoritative list.

Add a meta-test asserting placeholder, legend, and `KNOWN_PREFIXES` all stay
in sync (i.e., all three surfaces are derived from the same constant, not from
hardcoded strings).

### Tests (4)

- `test_known_prefixes_used_by_placeholder`
- `test_known_prefixes_used_by_legend`
- `test_legend_examples_match_all_prefixes`
- `test_adding_prefix_propagates_to_ui` — add a fake prefix to `KNOWN_PREFIXES` in test fixture; assert placeholder text, legend strip, and dispatch all reflect it

---

## Implementation order

1. **DC-4** — extract `KNOWN_PREFIXES` constant (no behaviour change; all
   downstream code reads from it).
2. **DC-3** — legend strip uses `KNOWN_PREFIXES` from DC-4. DC-3 **requires**
   DC-4 to be committed first.
3. **DC-1** — add hint row. DC-1 **requires DU-6** (from the Density
   Unification spec) to be committed first so `[t] kind` binding is present.

(DC-2 is in DU-6; lands with Density Unification spec.)

---

## Test file layout

```python
# tests/tui/test_discoverability.py

class TestDC1HintRow: ...         # 6 tests
class TestDC3FilterLegend: ...    # 5 tests
class TestDC4PrefixSource: ...    # 4 tests
# Total: 15 tests
```
