# Tool Call — Narrow-Terminal Hint Hardening Spec

**Status:** SUPERSEDED 2026-05-16 — predates concept doc v3.6→v3.7 bump and HERO rule 4 hint changes; references stale audit (`docs/audit_tool_call_system_2026-04-26_round2.md`). Re-spec post-2026-05-30 convergence if `+N more` opacity is still worth fixing.
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** F-1, F-2, F-7 from `docs/audit_tool_call_system_2026-04-26_round2.md`
**Test file:** `tests/tui/test_tool_panel_actions.py` (extend existing) + `tests/tui/test_tool_panel_hero_flash.py` (extend existing)
**Estimated tests:** 13

---

## Canonical implementation note

Two sections (NH-1 and NH-2) both touch `_render_hints` and contain code blocks. **NH-2's `_render_hints` body is the canonical final form.** NH-1's snippet is illustrative — the marker-emission shown there is restated and refined inside NH-2's full rewrite. Do not implement both verbatim; implement NH-2 once.

---

## Summary

Three small UX improvements to the tool-panel hint row and hero-rejection flash, all centered on narrow-terminal legibility. Replace the opaque `+N more` truncation marker with a key-list form, replace the binary `width < 50` cliff with budget-driven contextual packing, and reword the hero-unavailable flash to be self-explanatory. All changes live in `tool_panel/_actions.py`. No protocol or state-machine changes.

---

## NH-1 — `+N more` shows dropped keys, not just a count

### Problem

`tool_panel/_actions.py:792–796` (in `_render_hints`):

```python
# P-7: +N more when contextual hints were truncated
if n_dropped > 0:
    t.append("  ", style="dim")
    t.append(f"+{n_dropped}", style="bold dim")
    t.append(" more", style="dim")
```

`+N more` is content-free. A user who sees `[Enter] expand · [y] copy · +3 more · F1 help` cannot tell whether the dropped 3 are `[t] kind` + `[r] retry` + `[e] stderr` or `[I] copy invocation` + `[*] all kinds` + `[u] urls`. They must press F1 (modal interrupt) or widen the terminal to learn the keys. The dynamic builder generates more variety than the static tuples ever did, so truncation now happens more often and `+N more` is less informative than it used to be in practice.

The dropped-hint information is already computed: `_truncate_hints` returns `(text, dropped_count)` but discards the *list* of dropped chips after counting. We need to keep the keys.

### Fix

1. Refactor `_truncate_hints` to return the dropped *chips list* (not just a count):

```python
def _truncate_hints(
    self,
    chips: "list[tuple[str, str]]",
    budget: int,
) -> "tuple[Any, list[tuple[str, str]]]":
    """Returns (rendered_text, dropped_chips)."""
    from rich.text import Text
    t = Text()
    cell_used = 0
    fitted = 0
    for i, (key, label) in enumerate(chips):
        sep = "  " if i > 0 else ""
        chunk = f"{sep}{key} {label}"
        chunk_cells = len(chunk)
        if cell_used + chunk_cells > budget and fitted > 0:
            break
        t.append(sep, style="dim")
        t.append(key, style="bold")
        t.append(f" {label}", style="dim")
        cell_used += chunk_cells
        fitted += 1
    return t, list(chips[fitted:])
```

2. **Caller update obligation.** The existing call site at `_actions.py:786` unpacks `ctx_text, ctx_dropped = self._truncate_hints(...)` and then does integer arithmetic `n_dropped += ctx_dropped` on line 787. After NH-1's signature change `ctx_dropped` is a `list`, not an `int`. NH-2's full `_render_hints` rewrite replaces this code path entirely, but if NH-1 lands separately, the caller must be updated in the same commit or `_render_hints` will TypeError on `+`. The implementation order in §"Implementation order" requires NH-1 and NH-2 to land together for this reason.

3. In `_render_hints`, accumulate dropped chips across the contextual-truncation step and any pre-truncation drop (when budget is zero — handled in NH-2 below). Emit them as `+a/b/c`:

```python
# NH-1: list dropped keys (e.g. "+t/r/e") instead of opaque "+N more"
if dropped_chips:
    keys = "/".join(k for k, _ in dropped_chips)
    marker = f"+{keys}"
    marker_cells = len(marker) + 2  # +2 for leading "  "
    remaining = width - t.cell_len - 4  # reserve 4 for "  F1 help"
    if marker_cells <= remaining:
        t.append("  ", style="dim")
        t.append(marker, style="bold dim")
    else:
        # extreme narrowness — keep count form as fallback
        t.append("  ", style="dim")
        t.append(f"+{len(dropped_chips)}", style="bold dim")
        t.append(" more", style="dim")
```

The fallback to `+N more` survives only at extreme narrowness (when even the key list would overflow). At typical truncation widths, users see `+t/r/e` and can press a key to learn the verb.

### Behavior table

Inputs: primary `[("Enter","toggle"),("y","copy")]` (P=20), contextual `[("t","as code"),("r","retry"),("e","stderr")]` (n=3, M=6, marker_reserve=8). `B = max(0, width − 39)`. Chunk cells (with leading sep where applicable): 9, 9, 10; cumulative 9, 18, 28.

| Width | B | Shown | Dropped | Marker | Hint row |
|-------|---|-------|---------|--------|----------|
| 100 | 61 | t, r, e | (none) | (none) | `Enter toggle  y copy  t as code  r retry  e stderr  F1 help` |
| 70 | 31 | t, r, e | (none) | (none) | (same as width 100, no marker — all chips fit) |
| 60 | 21 | t, r | e | `+e` (2) | `Enter toggle  y copy  t as code  r retry  +e  F1 help` |
| 50 | 11 | t | r, e | `+r/e` (4) | `Enter toggle  y copy  t as code  +r/e  F1 help` |
| 25 |  0 | (none) | t, r, e | `+3 more` (fallback; key form 37 > 25) | `Enter toggle  y copy  +3 more  F1 help` (overflows) |

### Tests (4)

All NH-1 tests use primary `[("Enter","toggle"),("y","copy")]` (P=20) and contextual `[("t","as code"),("r","retry"),("e","stderr")]` (n=3, M=6) unless noted. With `_F1_TAIL_CELLS=9` and `marker_reserve=8`, `B = max(0, width − 39)`.

- `test_render_hints_lists_dropped_keys` — width 50. B=11 → admits cum 9 (chip `t`); cum 18 > 11 drops `r`,`e`. Assert hint plain text contains `+r/e` and does NOT contain `+2 more` and does NOT contain `+3 more`. Assert it contains `t as code` (the chip that fit).
- `test_render_hints_falls_back_to_count_at_extreme_narrowness` — width 25. B=0 → drops all 3. Marker fit check `20+2+6+9 = 37 > 25` → fallback. Assert plain text contains `+3 more` and does NOT contain `+t/r/e`.
- `test_render_hints_no_marker_when_nothing_dropped` — width 80. B=41 ≥ cum 28 → all 3 chips fit. Assert plain text does NOT contain `+` (no marker), and contains `t as code`, `r retry`, `e stderr`.
- `test_truncate_hints_returns_dropped_list` — direct unit on `_truncate_hints` with strict budget (after the precondition change). Inputs: 5 chips `[("a","x"),("b","y"),("c","z"),("d","w"),("e","v")]` (chunk cells 3, 5, 5, 5, 5; cumulative 3, 8, 13, 18, 23). Budget = 8 → fitted = 2 (`a`,`b`); dropped list returned = `[("c","z"),("d","w"),("e","v")]` in original order. Assert exact equality on the returned list (not just length).

---

## NH-2 — Replace `width < 50` cliff with budget-driven contextual packing

### Problem

`tool_panel/_actions.py:782–790`:

```python
narrow = width < 50
...
shown_contextual = contextual[:2] if not narrow else []
n_dropped = len(contextual) - len(shown_contextual)
if shown_contextual:
    ctx_text, ctx_dropped = self._truncate_hints(shown_contextual, width - t.cell_len - 2)
    n_dropped += ctx_dropped
```

Two problems:

1. **Hard cap of 2 contextual chips even when more would fit.** At width 120 with 4 contextual hints (`t`, `r`, `e`, `o`), only 2 are shown. The other 2 are dropped despite plenty of budget.
2. **Cliff at width 50.** At 50 cells: `[Enter] toggle  [y] copy  [t] as code  [r] retry  F1 help` (~50 cells, just fits). At 49 cells: `[Enter] toggle  [y] copy  F1 help` (no contextual at all). One column drop loses two hints.

The packing budget already exists (`width - t.cell_len - 2`). The fix is to delete the `narrow`-gate and the `[:2]` slice, and let `_truncate_hints` decide how many fit.

### `_truncate_hints` strict-budget change (precondition for NH-2)

`_actions.py:752` currently has `if cell_used + chunk_cells > budget and fitted > 0: break`. The `and fitted > 0` clause unconditionally admits the first chip even when it exceeds budget. NH-2 relies on `ctx_used <= budget` for its no-overflow proof, so this clause must go:

```python
# Before
if cell_used + chunk_cells > budget and fitted > 0:
    break
# After
if cell_used + chunk_cells > budget:
    break
```

Effect: when budget < first chunk cells, no chips fit. Caller (`_render_hints`) handles the all-dropped case via the marker path. NH-1's `test_truncate_hints_returns_dropped_list` is updated to assert this stricter semantics.

### Fix

```python
# Module-level constant (top of _actions.py near other layout constants):
_F1_TAIL_CELLS = 9  # "  F1 help" = 2 (gap) + 7 ("F1 help") = 9 cells exactly

def _marker_upper_bound_cells(self, contextual: "list[tuple[str, str]]") -> int:
    """Return the maximum cells the dropped-keys marker can occupy.

    Multi-character keys (e.g. ``alt+t``, ``T``-vs-``t`` ambiguity in
    slash-separated form) are rendered as ``…`` inside the marker, so
    every key contributes exactly 1 cell regardless of length. This
    keeps the marker readable and gives a tight upper bound:
    ``"+" + n single-cell keys + (n-1) "/" separators = 2n``.

    Returns 0 if contextual is empty (no chip can ever be dropped).
    """
    if not contextual:
        return 0
    n = len(contextual)
    return 2 * n  # "+" + n cells + (n-1) "/" = 1 + n + (n-1) = 2n

def _render_hints(
    self,
    primary: "list[tuple[str, str]]",
    contextual: "list[tuple[str, str]]",
    width: int,
) -> "Any":
    """H-3: Render primary + contextual hints into a Rich Text.

    F1 is always appended regardless of width (P-6 / HF-C). NH-2:
    contextual chips are packed against width budget; no fixed cap. The
    contextual budget reserves space for both the F1 tail and the
    upper-bound `+keys` marker so the marker is guaranteed to fit
    whenever truncation drops anything.
    """
    from rich.text import Text
    t = Text()

    # Primary (always at most 2 by construction; see _collect_hints which
    # only ever appends pairs from {("Enter","expand"|"toggle"), ("y","copy"),
    # ("r","retry")}). Slice [:2] is a defensive guard; extras silently
    # drop. Tested by test_render_hints_extra_primary_silently_truncated.
    for i, (key, label) in enumerate(primary[:2]):
        if i > 0:
            t.append("  ", style="dim")
        t.append(key, style="bold")
        t.append(f" {label}", style="dim")

    primary_cells = t.cell_len

    # Compute contextual budget. We must reserve:
    #   - F1 tail (9 cells, fixed)
    #   - separator before contextual (2 cells, only if contextual emits)
    #   - separator before marker + marker upper bound (only if anything
    #     could be dropped, i.e. contextual non-empty)
    marker_max = self._marker_upper_bound_cells(contextual)
    marker_reserve = (2 + marker_max) if marker_max > 0 else 0
    sep_before_ctx = 2 if contextual else 0
    contextual_budget = max(
        0,
        width - primary_cells - sep_before_ctx - marker_reserve - _F1_TAIL_CELLS,
    )

    dropped: list[tuple[str, str]] = []
    if contextual and contextual_budget > 0:
        ctx_text, ctx_dropped = self._truncate_hints(contextual, contextual_budget)
        dropped = ctx_dropped
        if ctx_text.plain:
            t.append("  ", style="dim")
            t.append_text(ctx_text)
    elif contextual:
        # Budget collapsed to 0 — drop everything. Marker fallback below
        # may still overflow at extreme narrowness; documented contract.
        dropped = list(contextual)

    # NH-1: list dropped keys instead of opaque +N more.
    # Because contextual_budget reserved marker_max upper bound, any
    # actual dropped subset has marker length <= marker_max, so the
    # marker is guaranteed to fit alongside F1 — no fallback path
    # triggers when budget > 0. Fallback exists only for contextual_budget==0
    # case at extreme widths, where overflow is accepted.
    if dropped:
        # Multi-char keys collapse to "…" to keep the marker unambiguous
        # under "/" separation (e.g. "alt+t" → "…").
        keys = "/".join(k if len(k) == 1 else "…" for k, _ in dropped)
        marker = f"+{keys}"
        if t.cell_len + 2 + len(marker) + _F1_TAIL_CELLS <= width:
            t.append("  ", style="dim")
            t.append(marker, style="bold dim")
        else:
            # Extreme narrowness: emit count form. May overflow at very
            # narrow widths; overflow is accepted by terminal wrap.
            t.append("  ", style="dim")
            t.append(f"+{len(dropped)}", style="bold dim")
            t.append(" more", style="dim")

    # HF-C / P-6: F1 always pinned regardless of terminal width. May
    # overflow at extreme narrowness; overflow is accepted (matches
    # pre-NH-2 behaviour).
    t.append("  F1 ", style="bold dim")
    t.append("help", style="dim")

    return t
```

Key changes:
- Delete `narrow = width < 50` guard in `_render_hints`.
- Delete `contextual[:2]` slice — pack all contextual chips against budget.
- Define `_F1_TAIL_CELLS = 9` as a module constant matching the literal `"  F1 help"`. The previous 12 in the draft was incorrect — `"  F1 "` (5) + `"help"` (4) = 9 cells exactly.
- Add `_marker_upper_bound_cells` helper. Reserve marker upper bound + 2 (separator) inside the contextual budget so the `+keys` marker is guaranteed to fit at any width where any contextual chip fit.

### Math invariant (single-pass derivation)

Cells emitted, in order, when contextual is non-empty and `dropped` is non-empty:

| Segment | Cells | When |
|---------|-------|------|
| Primary chips | `P` | Always (≤ 2 chips) |
| `"  "` before contextual | 2 | When contextual emits at least one chip |
| Contextual chunks | `ctx_used` (≤ `B`) | When contextual emits |
| `"  "` before marker | 2 | When `dropped` is non-empty |
| `+keys` marker | `m` (≤ `M`) | When `dropped` is non-empty |
| `"  F1 help"` | 9 | Always |

Worst-case total when both contextual emits and `dropped` is non-empty:
`P + 2 + B + 2 + M + 9 ≤ width`  ⇒  `B ≤ width − P − M − 13`.

`marker_reserve = 2 + M` and `sep_before_ctx = 2` give:
`B = width − P − 2 − (2 + M) − 9 = width − P − M − 13`. ✓

Edge: if contextual emits no chip (`ctx_used = 0`), the leading `"  "` is also not emitted (gated by `if ctx_text.plain`), so the missing separator is recovered as slack — never an overflow source.

Edge: if `dropped` is empty (everything fit), the marker block is skipped entirely. The `marker_reserve = 2 + M` slack is unused — we may have under-shown by one chip, but never overflowed.

**Final code lines** (already in the §Fix block above):

```python
marker_max = self._marker_upper_bound_cells(contextual)        # = 2*n
marker_reserve = (2 + marker_max) if marker_max > 0 else 0
sep_before_ctx = 2 if contextual else 0
contextual_budget = max(
    0,
    width - primary_cells - sep_before_ctx - marker_reserve - _F1_TAIL_CELLS,
)
```

This is canonical. No second formula appears anywhere else in this spec.

### Behavior table (verified)

Inputs throughout:
- Primary: `[("Enter","toggle"),("y","copy")]` → "Enter toggle  y copy" = **P = 20 cells**.
- Contextual: `[("t","as code"),("r","retry"),("e","stderr"),("o","open")]`. Per-chunk cells (each later chunk includes its leading `"  "`): `t as code`=9, `  r retry`=9, `  e stderr`=10, `  o open`=8. Cumulative: 9, 18, 28, 36.
- `n = 4`, so `M = 2n = 8` (upper bound when 4 chips drop, marker = `+t/r/e/o` = 8 cells).
- `_F1_TAIL_CELLS = 9`. `marker_reserve = 2 + 8 = 10`. `sep_before_ctx = 2`. `B = max(0, width − 20 − 2 − 10 − 9) = max(0, width − 41)`.

| Width | B | ctx fits up to | Shown | Dropped | Marker (cells) | Trailing | Total |
|-------|---|----------------|-------|---------|----------------|----------|-------|
| 120 | 79 | all 4 (cum 36) | t,r,e,o | — | (none) | 2+36+9 = 47 | 67 |
| 80  | 39 | all 4 (cum 36) | t,r,e,o | — | (none) | 47 | 67 |
| 70  | 29 | first 3 (cum 28) | t,r,e | o | `+o` (2) | 2+28+2+2+9 = 43 | 63 |
| 65  | 24 | first 2 (cum 18; cum3=28>24) | t,r | e,o | `+e/o` (4) | 2+18+2+4+9 = 35 | 55 |
| 60  | 19 | first 2 (cum 18 ≤ 19; cum3=28>19) | t,r | e,o | `+e/o` (4) | 35 | 55 |
| 55  | 14 | first 1 (cum 9; cum2=18>14) | t | r,e,o | `+r/e/o` (6) | 2+9+2+6+9 = 28 | 48 |
| 51  | 10 | first 1 (cum 9 ≤ 10) | t | r,e,o | `+r/e/o` (6) | 28 | 48 |
| 50  |  9 | first 1 (cum 9 ≤ 9) | t | r,e,o | `+r/e/o` (6) | 28 | 48 |
| 49  |  8 | none (cum1=9>8) | (none) | t,r,e,o | `+t/r/e/o` (8) | 2+8+9 = 19 | 39 |
| 42  |  1 | none | (none) | t,r,e,o | `+t/r/e/o` (8) | 19 | 39 |
| 41  |  0 | none | (none) | t,r,e,o | `+t/r/e/o` (8); fit check 20+2+8+9=39 ≤ 41 ✓ | 19 | 39 |
| 39  |  0 | none | (none) | t,r,e,o | fit check 39 ≤ 39 ✓ → key form | 19 | 39 |
| 38  |  0 | none | (none) | t,r,e,o | fit check 39 > 38 → fallback `+4 more` (7) | 2+7+9 = 18 | 38 |
| 30  |  0 | none | (none) | t,r,e,o | fallback `+4 more` (7); 20+2+7+9 = 38 > 30 → **overflow** | 18 | 38 |

**Smooth-degrade property:** as width drops by 1, shown chip count drops by at most 1 — verified by the table (transitions at widths ≈ 71, 66, 56, 50→49 each drop exactly one chip). Notably the legacy 50 boundary is no longer a cliff: width 50 shows 1 chip, width 49 shows 0 chips (delta = 1, not 2).

**Overflow contract:** at widths below 39 (with this 4-chip input) the line may exceed terminal width. This is documented and matches pre-NH-2 behaviour (the existing `narrow` branch and F1 emit also overflowed at small widths). Terminal wrap absorbs spillover. The spec does not promise no-overflow at every width — it promises a smooth degrade and no cliff at the legacy threshold.

### Tip gate alignment (`_build_hint_text:820`)

`_build_hint_text` at line 820 currently uses `narrow = width < 50` to gate the rotating power-key tip. NH-2 deletes this exact same threshold inside `_render_hints` but **does not delete it in `_build_hint_text`**. The tip gate is a different concern (a low-value optional decoration, not a hint chip) and should keep a width threshold. To prevent the tip from competing with `+keys` markers and to make the threshold purpose-driven rather than coincidentally identical:

```python
# NH-2: rename to make the threshold purpose explicit. The tip is decorative;
# only show it when there is genuine slack after hints + F1 fit.
TIP_MIN_WIDTH = 80
if (
    width >= TIP_MIN_WIDTH
    and rs is not None
    and not _block_streaming
):
    ...  # existing tip emission unchanged
```

Delete the orphan local `narrow = width < 50` on line 820. Justification for `80`: full hint pack worst-case ≈ 67 cells (per behavior table at width 120); the tip needs ≈ 10–15 cells of additional slack.

#### Tip-gate test (1)

- `test_build_hint_text_tip_gated_at_80` — construct a `_FakeInput`/Mixin with non-streaming complete block and a non-None `_result_summary_v4`. At width 79, assert plain hint text does NOT contain a tip phrase from `tool_tips.current_tip()` (sample several rotations to be robust). At width 80, assert it DOES. The orphan `narrow` local must not survive the change.

### Tests (6)

All NH-2 tests use the §"Behavior table (verified)" inputs (4-chip contextual `[t,r,e,o]`, P=20) unless noted. Each test pins exact (width, expected_shown_keys, expected_marker) tuples computed from the table.

- `test_render_hints_packs_more_than_two_contextual_when_wide` — width 120 with 4 contextual chips. Assert plain text contains all of `t as code`, `r retry`, `e stderr`, `o open`, and does NOT contain `+`.
- `test_render_hints_smooth_degrade_no_legacy_cliff` — assert that as width steps through `[80, 70, 60, 50, 49]`, the count of contextual chip *labels* present in plain text follows the sequence `[4, 3, 2, 1, 0]` (matches behavior table). Critically, the 50→49 step drops by 1, not 2 (the legacy cliff).
- `test_render_hints_drops_contextual_when_budget_exhausted` — width 49. Assert plain text contains `+t/r/e/o` and contains `Enter toggle` and `y copy` and `F1 help`. Does NOT contain `t as code` (chip itself dropped).
- `test_render_hints_f1_always_pinned` — at widths in `[39, 49, 50, 80, 120, 200]`, assert `t.plain.endswith("F1 help")` is True (use exact suffix). Lower bound 39 chosen so primary + minimal trailing fit; widths below 39 are out-of-contract per overflow note.
- `test_render_hints_marker_handles_multichar_keys` — contextual `[("alt+t","trace"),("t","as code"),("r","retry")]` at a width that drops 2 chips (`t`,`r`). Assert marker plain text equals `+t/r` (single-char keys preserved). Then re-run dropping `alt+t` plus `t` (3 contextual, drop 2): assert marker contains `…` for `alt+t` and `t` for `t`, e.g. `+…/t`.
- `test_render_hints_extra_primary_silently_truncated` — primary `[("Enter","toggle"),("y","copy"),("z","extra")]` at width 200. Assert plain text contains `Enter toggle` and `y copy` but does NOT contain `z extra`.

---

## NH-3 — Hero-unavailable flash explains the threshold

### Problem

`tool_panel/_actions.py:106`:

```python
if _w and _hero_min and _w < _hero_min:
    return f"terminal too narrow ({_w} < {_hero_min})"
```

The flash reads `hero unavailable — terminal too narrow (80 < 100)`. A user who has never seen this before doesn't know:
- Is 100 a per-tool limit or a global setting?
- Will widening the terminal fix it?
- Is the right action to resize, or to override a config flag?

The fix is one-line wording.

### Fix

```python
if _w and _hero_min and _w < _hero_min:
    return f"hero needs {_hero_min} cols (got {_w}) — widen terminal"
```

Also update the kind-ineligible reason for parallelism:

```python
# Before
return f"kind {kind_name} not eligible"
# After
return f"kind {kind_name} cannot use hero view"
```

Body-too-long is already self-explanatory (`body too long ({_body} > {_HERO_MAX_LINES})`).

### Tests (2)

- `test_hero_rejection_reason_too_narrow_explains_action` — set width=80, hero_min=100; assert reason contains `widen terminal`.
- `test_hero_rejection_reason_kind_ineligible_human_readable` — pass kind=ToolKind.SHELL (not in `_HERO_KINDS`); assert reason contains `cannot use hero view`.

---

## Implementation order

1. **NH-1** first — it changes the `_truncate_hints` return signature; do this before NH-2 which calls into it. Tests run together since both touch the same function.
2. **NH-2** second — depends on NH-1's new return shape.
3. **NH-3** independent — can land in either order, smallest change.

---

## Test file layout

```python
# tests/tui/test_tool_panel_actions.py — extend existing module

class TestRenderHintsTruncation:  # NH-1 (4 tests)
    def test_render_hints_lists_dropped_keys(self): ...
    def test_render_hints_falls_back_to_count_at_extreme_narrowness(self): ...
    def test_render_hints_no_marker_when_nothing_dropped(self): ...
    def test_truncate_hints_returns_dropped_list(self): ...

class TestRenderHintsBudget:  # NH-2 (6 tests)
    def test_render_hints_packs_more_than_two_contextual_when_wide(self): ...
    def test_render_hints_smooth_degrade_no_legacy_cliff(self): ...
    def test_render_hints_drops_contextual_when_budget_exhausted(self): ...
    def test_render_hints_f1_always_pinned(self): ...
    def test_render_hints_marker_handles_multichar_keys(self): ...
    def test_render_hints_extra_primary_silently_truncated(self): ...

class TestBuildHintTextTipGate:  # NH-2 tip gate (1 test)
    def test_build_hint_text_tip_gated_at_80(self): ...

# tests/tui/test_tool_panel_hero_flash.py — extend existing module

class TestHeroRejectionWording:  # NH-3 (2 tests)
    def test_hero_rejection_reason_too_narrow_explains_action(self): ...
    def test_hero_rejection_reason_kind_ineligible_human_readable(self): ...

# Total: 13 tests
```

All tests use `_FakeInput`-style targeted construction or direct method calls on a constructed Mixin instance. No full app run; `_render_hints` is a pure function over `(primary, contextual, width)`. No `pilot.pause()` needed.

---

## Post-implementation obligations (per project rules)

Per `.claude/CLAUDE.md` (skill and memory hygiene + status lifecycle):

1. Flip the spec header `**Status:** DRAFT` → `**Status:** IMPLEMENTED` on merge.
2. Append a dated changelog entry to `~/.claude/skills/tui-development/SKILL.md`:
   - New API: `_marker_upper_bound_cells(contextual)` returns `2*len(contextual)` (multi-char keys collapse to `…`).
   - Changed signature: `_truncate_hints` returns `(Text, list[tuple[str,str]])` (was `(Text, int)`); strict-budget — first chip no longer admitted if oversize.
   - New module constant: `_F1_TAIL_CELLS = 9`.
   - Gotcha: the contextual budget formula reserves `marker_max + 2` so the dropped-keys marker is guaranteed to fit when any chip drops.
3. Update `~/.claude/skills/tui-development/reference_textual_impl_gotchas.md` (or successor) with the multi-char key marker substitution rule.
4. Add a `MEMORY.md` index entry under "## Tool Call Narrow-Terminal Hardening (2026-04-26)" pointing to a new project memory file describing the spec, commit ref, and the strict-budget semantics change.

---

## Out of scope

- Wider redesign of hint vs. footer authority (round-2 cross-cut C-1) — separate spec.
- Skin styling for `+keys` marker — uses existing `bold dim`; skin var introduction deferred until skin contract revision.
- Microcopy narrow-terminal handling (round-2 cross-cut C-3) — separate spec.
