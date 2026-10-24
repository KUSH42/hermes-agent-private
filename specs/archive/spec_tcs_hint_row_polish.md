# Tool Call System — Hint Row Polish (Worktree A)

**Status:** IMPLEMENTED 2026-04-27 (worktree-tcs-hint-row-polish @ 205787f2f, unmerged into feat/textual-migration — base checked out elsewhere)
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Source findings:** inlined below (no external audit doc dependency)
**Test file:** `tests/tui/test_tool_panel_hint_row_polish.py`
**Estimated tests:** 10

---

## Summary

Three closely-coupled polish issues in the hint row built by `_build_hint_text` in
`hermes_cli/tui/tool_panel/_actions.py` (lines 506–572 on `feat/textual-migration` at
spec date; verify by symbol search before implementing). The hint builder is sound,
but its width handling has a hard cliff at 50 cells, it has no overflow marker (so
dropped affordances are silently invisible), and there is no dedup between hint-row
chips and footer action chips, which causes `[r] retry` (and similar) to render in
both surfaces.

All three fixes touch `_build_hint_text` plus one small write site in
`FooterPane._rebuild_action_buttons` (`hermes_cli/tui/tool_panel/_footer.py:529`).
No DOM-query dedup is added; the footer publishes its visible hotkeys as a frozen
attribute.

### Findings (inlined)

- **F-1 (HRP-1):** At width = 51 the user sees primary + 2 contextual + F1; at width
  = 49 the contextual list is dropped wholesale, even though several chips would
  still fit. The 50-cell short-circuit is arbitrary.
- **F-2 (HRP-2):** When the budget cannot fit all contextual hints, the builder
  silently truncates without indicating that affordances exist offscreen. Power
  users widen blindly.
- **F-3 (HRP-3):** Footer action chips and hint-row contextual hints can advertise
  the same hotkey (e.g. `r retry`), producing visual duplication. There is no
  dedup mechanism today (`promoted_chip_texts` in `_footer.py:401` operates on
  status-chip *text*, not action *hotkey*, so it is the wrong channel).

---

## HRP-1 — Drop the `width < 50` cliff; pack uniformly via cell budget

### Current code

`hermes_cli/tui/tool_panel/_actions.py:506–572`, in `_build_hint_text`:

```python
narrow = width < 50               # line 511
...
primary = primary[:2]             # line 557
shown = list(primary)             # line 558
if not narrow:
    shown += contextual[:2]       # line 560

t = Text()
for i, (key, label) in enumerate(shown):
    ...
if _power_keys_exist:
    t.append("  F1", style="bold dim")  # F1 always reserved when summary exists
```

There is no truncator helper today; `_truncate_hints` does **not** exist on
`feat/textual-migration` (`git grep _truncate_hints` returns empty) and is
introduced new by this fix.

**Reconciliation note.** The earlier hint-pipeline spec
(`/home/xush/.hermes/2026-04-26-tcs-hint-pipeline-spec.md`, marked IMPLEMENTED)
defines a 2-tuple `_truncate_hints(self, contextual, budget) -> tuple[Text, int]`
called from a private `_render_hints` orchestrator. Neither symbol is present in
this branch, so HRP-1 introduces both fresh with the 3-tuple signature.

**Sequencing requirement.** HRP-1 must land *before* any PR that introduces
`_render_hints`. The "Current code" block (`_build_hint_text` lines 506–572 with
the `narrow < 50` cliff) is the precondition that HRP-1's diff is written
against. If a `_render_hints` orchestrator is merged first, this spec's
inline-in-`_build_hint_text` edits no longer apply and the spec must be
re-baselined: the budget block (replacement for lines 557–572) lands inside
`_render_hints`, the HRP-3 contextual filter moves to wherever `_render_hints`
receives the contextual list, and the `_append_overflow_marker` call is added at
the same point in `_render_hints` that previously emitted the rendered
contextual. HRP-1 supersedes the hint-pipeline spec's `_truncate_hints`
signature wherever both apply.

### Fix

Delete the `narrow` short-circuit. Always consider `contextual[:2]` (the cap), but
let cell budget drive how many actually render. Introduce a private helper
`_truncate_hints` on the same mixin class as `_build_hint_text`.

```python
# new helper, sibling of _build_hint_text. Imports are local to the helper
# (matches the existing `from rich.text import Text` pattern in
# `_build_hint_text`); no module-top imports added.
def _truncate_hints(
    self, chips: "list[tuple[str, str]]", budget: int,
) -> "tuple[Text, int, list[str]]":
    """Pack chips into a Text within `budget` cells.

    Returns (rendered, n_dropped_from_budget, dropped_keys_in_order).
    Each chip renders as "  {key} {label}" (two-cell separator + key + space + label)
    except the first chip, which has no leading separator. Empty chips list yields
    an empty Text and zero drops. `budget < 0` is treated as 0.
    """
    from rich.text import Text
    from rich.cells import cell_len as _cell_len
    out = Text()
    dropped_keys: list[str] = []
    used = 0
    fitted = 0
    for i, (key, label) in enumerate(chips):
        sep = 2 if i > 0 else 0
        chip_cells = sep + _cell_len(key) + 1 + _cell_len(label)
        if used + chip_cells > max(0, budget):
            dropped_keys = [k for k, _ in chips[i:]]
            break
        if i > 0:
            out.append("  ", style="dim")
        out.append(key, style="bold")
        out.append(f" {label}", style="dim")
        used += chip_cells
        fitted = i + 1
    return out, len(chips) - fitted, dropped_keys
```

Replace the `narrow`/`shown += contextual[:2]` block with budget-driven packing.
F1 is reserved (4 cells: two-cell separator + "F1") only when `_power_keys_exist`:

```python
# replaces lines 557–572. Add this import alongside the existing
# `from rich.text import Text` at the top of `_build_hint_text`:
from rich.cells import cell_len as _cell_len

primary = primary[:2]

t = Text()
for i, (key, label) in enumerate(primary):
    if i > 0:
        t.append("  ", style="dim")
    t.append(key, style="bold")
    t.append(f" {label}", style="dim")

f1_reserve = 4 if _power_keys_exist else 0  # "  F1"
# keep the [:2] cap as a stable upper bound; budget driver does the rest.
cap = min(2, len(contextual))
cap_dropped_keys = [k for k, _ in contextual[cap:]]
contextual_capped = contextual[:cap]

ctx_budget = max(0, width - _cell_len(t.plain) - 2 - f1_reserve)  # 2 = leading sep before contextual.
# Note: when `_truncate_hints` returns empty (no chip fits), the leading
# 2-cell sep is never written (gated by `if ctx_text.plain` below), so the
# overflow marker's own `remaining = width - cell_len(t.plain) - f1_reserve`
# recomputation recovers those 2 cells. No cells are leaked from the marker's
# perspective; the pre-reservation is purely a per-call sizing for the chip
# packer.
ctx_text, ctx_budget_dropped, budget_dropped_keys = self._truncate_hints(
    contextual_capped, ctx_budget,
)

if ctx_text.plain:
    t.append("  ", style="dim")
    t.append_text(ctx_text)

n_dropped = len(cap_dropped_keys) + ctx_budget_dropped
all_dropped_keys = budget_dropped_keys + cap_dropped_keys  # budget-first preserves natural order:
# budget operates on the cap-truncated list, so its dropped keys come from
# positions [<cap] and naturally precede the cap-overflow keys (positions [cap:]).

# overflow marker — see HRP-2 for the renderer; HRP-1 introduces the hook.
# Visual order after HRP-1: `primary  ctx  +overflow  F1`. Marker sits between
# contextual and F1 so F1 remains the rightmost-pinned affordance.
self._append_overflow_marker(t, n_dropped, all_dropped_keys, width, f1_reserve)

if _power_keys_exist:
    t.append("  F1", style="bold dim")
```

`_append_overflow_marker` is introduced as a stub in HRP-1 (renders `+N more` when
`n_dropped > 0` and the marker fits) and enriched in HRP-2.

```python
# HRP-1 stub renderer. f1_reserve is passed in by the caller (single source of
# truth at the call site) — the marker never recomputes the F1 reservation.
def _append_overflow_marker(
    self, t: Text, n_dropped: int, dropped_keys: "list[str]", width: int,
    f1_reserve: int,
) -> None:
    from rich.cells import cell_len as _cell_len
    if n_dropped <= 0:
        return
    remaining = width - _cell_len(t.plain) - f1_reserve
    fallback = f"  +{n_dropped} more"
    if _cell_len(fallback) <= remaining:
        t.append("  ", style="dim")
        t.append(f"+{n_dropped}", style="bold dim")
        t.append(" more", style="dim")
    # else: marker itself doesn't fit, suppress silently
```

### Behavior table (HRP-1)

All rows assume primary = `[("Enter","toggle"),("y","copy")]` (12 + 8 = 20 cells)
and `_power_keys_exist=True` (F1 reserve = 4). Contextual chips assumed to be
short single-key labels around 7–9 cells each (typical: `t render as` = 11,
`r retry` = 7, `e stderr` = 8, `o open` = 6).

| Width | Contextual count | Expected shown |
|-------|------------------|----------------|
| 80    | 4                | 2 (cap), `+2 more` marker |
| 60    | 3                | 1–2 (budget), `+N more` marker |
| 45    | 3                | 0–1 (budget), marker if it fits |
| 30    | 3                | 0, `+3 more` marker if it fits, else nothing (deterministic only when primary content is fixed — see test below) |
| 25    | 2                | 0, marker likely suppressed (doesn't fit) |

### Tests (3) — `TestHRP1WidthPacking`

- `test_packing_at_width_45_no_cliff` — width=45, 3 contextual → at least one
  contextual chip fits via budget; the old `narrow` zero-out is gone.
- `test_packing_at_width_60_caps_at_two` — wide enough for all 3, but `[:2]` cap
  holds; `+1 more` marker present.
- `test_packing_at_width_30_drops_all_contextual` — seed panel state to a
  completed non-error summary so primary is the fixed pair `[("Enter","toggle"),
  ("y","copy")]` (cells: `Enter toggle` = 12, sep+`y copy` = 8, total 20) with
  `_power_keys_exist=True` (F1 reserve = 4). Test must set
  `panel._block._completed = True` and seed `_result_summary_v4` with
  `is_error=False` so the `else` branch in `_build_hint_text` produces the
  `Enter toggle` / `y copy` primary pair. At width=30, remaining for
  contextual+marker = 30−20−4 = 6. Assert: primary + F1 shown, all 3 contextual
  dropped. The `+3 more` fallback (9 cells) does NOT fit in 6 → marker
  suppressed. Test asserts no `+` substring and no `r retry` etc.

### Existing tests to update

Two pre-existing tests in `tests/tui/test_tool_panel.py` enforce the old
`narrow < 50` cliff and will fail after HRP-1:

- `test_hint_row_truncated_on_narrow_screen` (line 1348) — width=40, asserts
  `len(bold_spans) <= 2`. Update the assertion bound to `<= 4` (cap is now
  `primary[:2] + contextual[:2]`) and rename the test to
  `test_hint_row_packs_within_budget_on_narrow_screen`. The semantic check
  (no overflow past the cap) is preserved; the hard "primary-only" cliff is
  the behavior being deliberately removed by HRP-1.
- `test_hint_max_4_wide_min_2_narrow` (line 1646) — same width=40 narrow
  branch asserts `<= 2`. Update the narrow-branch assertion to `<= 4` and
  rename to `test_hint_max_4_wide_max_4_narrow`. Wide-branch assertion
  (`<= 4`) is unchanged.

Both updates land in the same commit as HRP-1 to keep the suite green at
each step.

---

## HRP-2 — Overflow marker exposes dropped key names when space allows

### Problem

After HRP-1 the marker reads `+N more`. The user cannot see which affordances
were dropped. Power users widen the terminal blindly.

### Fix

Replace `_append_overflow_marker`'s body with a richer renderer. When the
formatted key list fits, render `+y/r/e`; otherwise fall back to `+N more`. Cap
the displayed list at 4 keys, appending `/…` when more were dropped.

```python
def _append_overflow_marker(
    self, t: Text, n_dropped: int, dropped_keys: "list[str]", width: int,
    f1_reserve: int,
) -> None:
    from rich.cells import cell_len as _cell_len
    if n_dropped <= 0:
        return
    remaining = width - _cell_len(t.plain) - f1_reserve

    shown_keys = dropped_keys[:4]
    truncated = len(dropped_keys) > 4
    keys_form = "  +" + "/".join(shown_keys) + ("/…" if truncated else "")
    fallback = f"  +{n_dropped} more"

    if dropped_keys and _cell_len(keys_form) <= remaining:
        t.append("  ", style="dim")
        t.append(keys_form.lstrip(), style="bold dim")
    elif _cell_len(fallback) <= remaining:
        t.append("  ", style="dim")
        t.append(f"+{n_dropped}", style="bold dim")
        t.append(" more", style="dim")
    # else: suppress silently
```

The threshold is purely adaptive (does the formatted string fit). The 25-cell
heuristic in early drafts is removed — it gave false negatives for short key lists
and false positives for long ones.

**Multi-char keys.** Keys are concatenated as-is into the `keys_form` string
(e.g. `"  +Tab/r"`). Cell-length checks use `_cell_len` on the actual rendered
form, so wider keys naturally consume more budget and may push the marker into
the fallback or suppress branch. No special handling.

### Behavior table (HRP-2)

Cell costs of the candidate strings (each includes the leading `"  "` two-cell
separator, since it is part of `keys_form` / `fallback`):

- `"  +y/r"` = 6, `"  +y/r/e"` = 8, `"  +y/r/e/o"` = 10, `"  +y/r/e/o/…"` = 12
- `"  +N more"` = 9 for any single-digit `N`

Cell counts above assume `_cell_len("…") == 1` (true for `U+2026` under
`rich.cells.cell_len` on standard terminals). The runtime check uses
`_cell_len` on the actual formatted string, so any width disagreement is
self-correcting at the layout-budget level (renderer falls back to `+N more`
or suppresses). Cosmetic risk we accept: if a terminal+font combo renders
`…` wider than `cell_len` reports (e.g. East-Asian-Ambiguous width 2), the
marker may visually crowd the F1 reserve. Acceptable — no truncation, no
data loss.

| Dropped keys      | Remaining cells | Expected             | Reason |
|-------------------|-----------------|----------------------|--------|
| `[y, r]`          | 30              | `+y/r`               | keys form (6) ≤ 30 |
| `[y, r, e]`       | 8               | `+y/r/e`             | keys form (8) ≤ 8 |
| `[y, r, e, o]`    | 9               | `+4 more`            | keys form (10) > 9; fallback (9) ≤ 9 |
| `[y, r, e, o]`    | 30              | `+y/r/e/o` (no `…`)  | exactly 4, no truncation marker |
| `[y, r, e, o, u]` | 30              | `+y/r/e/o/…`         | 5 dropped, cap-and-ellipsis |
| `[y, r, e, o, u]` | 11              | `+5 more`            | keys form (12) > 11; fallback (9) ≤ 11 |
| `[y]`             | 3               | suppressed           | keys form (4) > 3; fallback (9) > 3 |

### Tests (4) — `TestHRP2DroppedKeys`

- `test_dropped_keys_form_renders` — 2 dropped, ample width → `+y/r` present, no
  "more" substring.
- `test_dropped_keys_falls_back_at_narrow` — keys form doesn't fit, fallback fits
  → `+2 more` present.
- `test_dropped_keys_no_ellipsis_at_exactly_four` — 4 dropped, ample width →
  `+y/r/e/o` present, `…` absent (boundary).
- `test_dropped_keys_caps_at_four_with_ellipsis` — 5 dropped, ample width →
  `+y/r/e/o/…` present, ellipsis present, 5th key absent.

---

## HRP-3 — Hint-row dedup against visible footer action chips

### Problem

`_build_hint_text` may emit `("r", "retry")` while `FooterPane` simultaneously
mounts a `[r] retry` action chip via `_rebuild_action_buttons`
(`hermes_cli/tui/tool_panel/_footer.py:529`). No dedup exists — the hint and the
chip render together. The `promoted_chip_texts` parameter on `update_summary_v4`
(parameter at line 392 of `update_summary_v4`) is unrelated; it filters status-chip *text*, not
action *hotkey*, and is hardcoded to `frozenset()` at the call site
(`hermes_cli/tui/tool_panel/_completion.py:403`).

### Fix

Have `FooterPane` publish the hotkeys of currently-mounted action chips as a
frozen attribute. `_build_hint_text` filters its `contextual` list against that
set. No DOM query, no race, no swallowed exceptions.

**`_footer.py` — initialization (in `FooterPane.__init__` near line 255):**

```python
self._visible_action_keys: "frozenset[str]" = frozenset()
```

**`_footer.py` — write sites in `_rebuild_action_buttons` (line 529).** Cover
both early-return paths so `_visible_action_keys` always reflects current
mounted-chip state:

```python
def _rebuild_action_buttons(self, summary, actions_to_render):
    from rich.text import Text as RichText
    action_row = getattr(self, "_action_row", None)
    if action_row is None:
        # pre-mount path; keep set in sync with the (zero) chips that exist
        self._visible_action_keys = frozenset()
        return
    try:
        for btn in list(action_row.query(".--action-chip")):
            btn.remove()
    except Exception:
        # Removing stale chip nodes; non-fatal if the row was already torn
        # down by Textual's mount/remove cycle. Existing branch behavior;
        # preserved verbatim. (Comment required by project code-quality rule.)
        pass
    filtered = [a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS]
    self._visible_action_keys = frozenset(a.hotkey for a in filtered if a.hotkey)
    if not filtered:
        self.remove_class("has-actions")
        return
    # ... existing chip mount logic unchanged ...
```

The assignment lives before both early returns so the invariant holds
unconditionally: `_visible_action_keys` always equals the hotkey set of
currently-mounted chips.

**`_actions.py` — read site, inside `_build_hint_text`, immediately before the
`primary = primary[:2]` line:**

```python
promoted: "frozenset[str]" = frozenset()
fp = getattr(self, "_footer_pane", None)
if fp is not None and getattr(fp, "is_mounted", False):
    try:
        # Three gates must all pass for dedup to apply:
        #   1. FooterPane itself is visible (`fp.styles.display != "none"`).
        #   2. The `.action-row` inside the footer is visible. The row is
        #      `display: none` by default in `_footer.py:235` and only flips
        #      to visible via the `ToolPanel:focus-within` CSS selector
        #      (see comment at `_footer.py:239`). If the panel is not
        #      focus-within, action chips are mounted but invisible — and
        #      deduping against invisible chips silently strips affordances.
        #   3. The panel itself is in `:focus-within` state (the CSS gate).
        # Use `has_pseudo_class("focus-within")` (Textual >=0.50) which
        # returns True iff the focused widget is `self` or a descendant.
        panel_focused = self.has_pseudo_class("focus-within")
        if panel_focused and fp.styles.display != "none":
            promoted = getattr(fp, "_visible_action_keys", frozenset())
    except Exception:
        # Footer styles or pseudo-class can raise if the widget was torn
        # down between the is_mounted check and the styles read (Textual
        # mount/remove cycle). Falling back to no-dedup is the safe
        # default; the only cost is a transient duplicate chip on the next
        # paint, which the subsequent rebuild will resolve. Comment
        # required by project code-quality rule.
        promoted = frozenset()
# Primary chips are intentionally NOT deduped — they encode canonical
# Enter/dismiss/copy gestures and never collide with footer action hotkeys
# (`r`, `e`, `o`, …) by construction.
contextual = [(k, lbl) for (k, lbl) in contextual if k not in promoted]
```

The combined `is_mounted` + `focus-within` + `display != "none"` guard
preserves the existing behavior that an unmounted, unfocused, or hidden
footer does not suppress hint-row chips. `getattr` defaults and the
try/except guard against mount/remove races.

**Defensive footer hygiene.** `FooterPane._refresh_visibility` (`_footer.py`
near line 309) flips `self.styles.display = "none"` when `budget <= 0` or the
footer has no content. Add one line at the top of that branch to clear stale
state:

```python
def _refresh_visibility(self) -> None:
    budget = getattr(self, "_budget", 2)
    if budget <= 0 or not self._has_footer_content():
        self._visible_action_keys = frozenset()  # HRP-3: keep set in sync with hidden state
        self.styles.display = "none"
        return
    ...
```

Strictly redundant given the read-site `display != "none"` guard, but cheap
insurance against future read-sites that forget the guard.

### Tests (3) — `TestHRP3FooterDedup`

- `test_footer_publishes_visible_keys` — populate `actions_to_render` with two
  actions whose hotkeys are `r` and `e`; call `_rebuild_action_buttons`; assert
  `fp._visible_action_keys == frozenset({"r", "e"})`. Then call again with empty
  list and assert it becomes `frozenset()`.
- `test_hint_row_drops_keys_present_in_footer` — set
  `panel._footer_pane._visible_action_keys = frozenset({"r"})`,
  `panel._footer_pane.styles.display = "block"`, and ensure the panel is in
  `:focus-within` (focus the panel inside `pilot.run_test()` so
  `panel.has_pseudo_class("focus-within")` returns True; or monkey-patch
  `has_pseudo_class` to return True for the duration of the call). Seed
  `_result_summary_v4` with
  `is_error=True` (required — `("r", "retry")` is only inserted into contextual
  when `rs.is_error` is true; see `_actions.py` ~line 552) and ensure no
  primary `("Enter", "retry")` exists, so contextual contains `("r", "retry")`.
  Call `_build_hint_text`; assert the rendered Text's plain form contains no
  standalone `r retry` chip.
- `test_hint_row_does_not_dedup_when_panel_unfocused` — same setup as above
  (footer publishes `r`, summary contextual contains `("r", "retry")`), but
  ensure the panel is NOT focus-within (`has_pseudo_class("focus-within")`
  returns False). Assert the rendered Text DOES contain the `r retry` chip —
  dedup must be suppressed because the action chip is mounted-but-invisible
  (gated by the `:focus-within` CSS rule at `_footer.py:235`). Guards the
  HIGH issue identified during spec review.

---

## Implementation order

1. **HRP-3** — add `_visible_action_keys` attribute to `FooterPane` and wire the
   read site in `_build_hint_text`. Smallest blast radius; isolated.
2. **HRP-1** — introduce `_truncate_hints` and `_append_overflow_marker` (stub),
   delete `narrow` short-circuit, refactor `_build_hint_text` to budget-pack.
3. **HRP-2** — replace `_append_overflow_marker` body with the key-name-aware
   renderer. Pure single-function change; HRP-1's call site already passes the
   right arguments.

The `_truncate_hints` and `_append_overflow_marker` signatures stay constant
across HRP-1 and HRP-2 — no breaking changes between phases.

---

## Test file layout

```python
# tests/tui/test_tool_panel_hint_row_polish.py

class TestHRP1WidthPacking: ...    # 3 tests
class TestHRP2DroppedKeys: ...     # 4 tests
class TestHRP3FooterDedup: ...     # 3 tests
# Total: 10 tests
```

### Test infrastructure

Tests follow the inline-`App`-subclass / `pilot.run_test()` pattern already
used in `tests/tui/test_hint_row_cap.py` (the primary dedicated hint-row test
file on this branch). Additional hint coverage exists in
`tests/tui/test_tool_panel.py` (search for `_build_hint_text` / `_hint_row`)
and must be reviewed for compatibility before merging — see the
"Existing tests to update" subsection under HRP-1.
Replicate that file's setup: define a minimal `App` that mounts a single
`ToolPanel`, await `pilot.run_test()`, then access `app.query_one(ToolPanel)`
inside the test body. Each test seeds `panel._result_summary_v4` and
`panel._footer_pane._visible_action_keys`/`styles.display` before calling
`panel._build_hint_text()`. Tests that need a specific width must override `panel.size` via
`unittest.mock.patch.object(type(panel), "size", new_callable=PropertyMock,
return_value=type("S", (), {"width": W, "height": 24})())` — `Widget.size`
is a read-only property and direct attribute assignment raises
`AttributeError`. This idiom is used at lines 1348 and 1646 of
`tests/tui/test_tool_panel.py` (those tests pass `height=24` and `height=40`;
`_build_hint_text` only reads `.width`, so any non-zero `height` is fine).

Tests for `_truncate_hints` and `_append_overflow_marker` may bypass mounting
entirely — they take only `Text` / lists / ints and may be called on an
unmounted panel instance.

---

## Out of scope

- Footer-chip layout / budget logic (covered by `2026-04-26-tcs-density-footer-budget-spec.md`).
- F1 overlay content (covered by hint-pipeline spec, IMPLEMENTED 2026-04-26).
- Mouse / focus-row affordances.
- Internationalization of hint labels.
