# Tool Calls — Hint Pipeline Unification Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issues D-1, D-3, D-2 (partial via key remap), and the orphan `_build_hint_text` builder
**Test file:** `tests/tui/test_tool_panel_hint_pipeline.py`
**Estimated tests:** 15

---

## Summary

The tool panel currently has two hint-row pipelines: a live one that renders one of three static tuples (`DEFAULT_HINTS` / `ERROR_HINTS` / `COLLAPSED_HINTS`) via `_format(_select_hint_set())`, and a richer dynamic builder `_build_hint_text` that is defined but never called. The static pipeline shows ~4–5 of the panel's 30+ keybindings, leaving most power keys (`+/-/*`, `I`, `C`, `H`, `p`, `O`, `E`, `f`, `j/k/J/K`, `<`, `>`, `alt+t`) reachable only through `F1`. This spec retires the static pipeline, wires `_build_hint_text` as the live builder, and adds a single conditional hint per *block capability* — so users see `[u] urls` only when the block has URLs, `[+] expand` only when an omission bar exists, `[f] tail` only when streaming, etc. The truncator is rewritten to pin `[f1]` as a permanent slot and replace the silent `…` with an explicit `+N` count of dropped items.

The change is pure rewrite of `tool_panel/_actions.py` hint logic; no other files need modification beyond callers of the deleted constants. The spec is intentionally narrow — discoverability of the *focus surface* only. Wider chrome (footer hint, app footer, `/tools` overlay legend) is out of scope.

---

## H-1 — Retire static hint tuples; wire `_build_hint_text` as live builder

### Problem

`tool_panel/_actions.py:21–23, 561–579`:

```python
DEFAULT_HINTS: tuple[str, ...] = ("[y] copy", "[t] kind", "[r] retry", "[e] stderr", "[f1] all")
ERROR_HINTS: tuple[str, ...] = ("[y] copy", "[e] stderr ▸", "[r] retry", "[f1] all")
COLLAPSED_HINTS: tuple[str, ...] = ("[Enter] expand", "[y] copy", "[f1] all")

def _select_hint_set(self) -> tuple[str, ...]:
    if getattr(self, "collapsed", False):
        return COLLAPSED_HINTS
    if self._is_error():
        return ERROR_HINTS
    return DEFAULT_HINTS

def _refresh_hint_row(self) -> None:
    hint_row = getattr(self, "_hint_row", None)
    if hint_row is None:
        return
    show = getattr(self, "has_focus", False) or self.has_class("--has-affordances")
    if show:
        hint_row.update(self._format(self._select_hint_set()))
        hint_row.add_class("--has-hint")
    else:
        hint_row.update("")
        hint_row.remove_class("--has-hint")
```

The static tuples never expose `[u] urls`, `[+] expand`, `[f] tail`, `[*] all`, `[E] edit`, `[O] open url`, `[I] copy invocation`, `[C] copy +color`, `[H] copy html`, `[P] copy full path`, `[alt+t] trace`, `[j/k/J/K]` scroll, `[<]/[>]` top/end, or `[?] menu`. The richer builder `_build_hint_text` (line 614) computes a context-aware list with primary + contextual buckets and footer-chip dedup, but it has no call sites in production.

### Fix

**Step 1.** Delete the static tuples:

```python
# REMOVE entirely from _actions.py:21–23
# DEFAULT_HINTS / ERROR_HINTS / COLLAPSED_HINTS
```

**Step 2.** Replace `_select_hint_set` and the static path of `_refresh_hint_row` with a single call into `_build_hint_text`:

```python
# _actions.py — replacement for lines 561–579

def _refresh_hint_row(self) -> None:
    """Recompute hint row content from the dynamic builder."""
    hint_row = getattr(self, "_hint_row", None)
    if hint_row is None:
        return
    show = getattr(self, "has_focus", False) or self.has_class("--has-affordances")
    if show:
        hint_row.update(self._build_hint_text())
        hint_row.add_class("--has-hint")
    else:
        hint_row.update("")
        hint_row.remove_class("--has-hint")
```

Delete `_select_hint_set` (now dead). Delete `_format` (its callers move to `_truncate_hints`, see H-3).

**Step 3.** Update the resize handler (`_actions.py:594–599`) to call `_build_hint_text` directly:

```python
def on_resize(self, event: object) -> None:
    width = getattr(getattr(event, "size", None), "width", 80)
    self._last_resize_w = width
    always_visible = self.has_class("--has-affordances")
    if (self._hint_visible or always_visible) and self._hint_row is not None:
        self._hint_row.update(self._build_hint_text())
```

### Tests (3)

- `test_static_tuples_removed` — `from hermes_cli.tui.tool_panel._actions import DEFAULT_HINTS` raises `ImportError`; same for `ERROR_HINTS` and `COLLAPSED_HINTS`. `_format` and `_select_hint_set` are instance methods so import is not the right check: `from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin; assert not hasattr(_ToolPanelActionsMixin, "_format"); assert not hasattr(_ToolPanelActionsMixin, "_select_hint_set")`.
- `test_refresh_hint_row_calls_dynamic_builder` — patch `_build_hint_text` to return `Text("X")`; assert `hint_row.update` was called with that text on `_refresh_hint_row()`.
- `test_resize_uses_dynamic_builder` — resize event triggers `hint_row.update(_build_hint_text())`.

---

## H-2 — Expand `_build_hint_text` to expose all capability-bound keys

### Problem

`_build_hint_text` (line 614) builds primary + contextual lists, but contextual is capped at `[:2]` (line 671), so only 2 contextual hints render even when the block has 5 capabilities. The block's `expand_lines / collapse_lines / expand_all` (`+/-/*`), tail-follow (`f`), context menu (`?`), copy invocation (`I`), copy ANSI (`C`), copy HTML (`H`), open URL (`O`), copy full path (`P`), and density TRACE (`alt+t`) are never exposed. Power keys exist but only F1 reveals them — and F1 itself is hard for new users to discover.

### Fix

Rewrite `_build_hint_text` to a four-bucket layout and an explicit budget:

```python
# _actions.py — replacement for lines 614–693

def _build_hint_text(self) -> "Text":
    """Render hint row as a width-aware list of capability-bound keys.

    Order: primary (always shown) → contextual (visible when capable) →
    discovery (rotating tip + F1). Truncator pins F1 and primary; drops
    contextual right-to-left with explicit '+N more' marker (see H-3).
    """
    from rich.text import Text

    _mounted = getattr(self, "is_mounted", True)
    _size = getattr(self, "size", None)
    if not _mounted or _size is None:
        width = 80
    else:
        width = _size.width or 80

    primary, contextual = self._collect_hints()
    return self._render_hints(primary, contextual, width)


def _collect_hints(self) -> "tuple[list[tuple[str, str]], list[tuple[str, str]]]":
    """Compute (primary, contextual) hint pairs from current panel state."""
    rs = self._result_summary_v4  # type: ignore[attr-defined]
    block = self._block            # type: ignore[attr-defined]
    streaming = (
        block is not None
        and hasattr(block, "_completed")
        and not block._completed
    )
    is_error = self._is_error()
    is_collapsed = bool(getattr(self, "collapsed", False))

    # PRIMARY — always shown, max 2 entries.
    primary: list[tuple[str, str]] = []
    if streaming:
        primary.append(("Enter", "follow"))
        primary.append(("f",     "tail"))
    elif is_collapsed:
        # "expand" (not "toggle") so the label is unambiguous about direction
        primary.append(("Enter", "expand"))
        primary.append(("y",     "copy"))
    elif is_error:
        # Behavior change from current code: replaces ("x", "dismiss") with ("r", "retry").
        # "retry" is the primary recovery action; dismiss is available but less important.
        primary.append(("Enter", "toggle"))
        primary.append(("r",     "retry"))
    else:
        primary.append(("Enter", "toggle"))
        primary.append(("y",     "copy"))

    # CONTEXTUAL — capability-gated, dedup against visible footer chips.
    visible = self._visible_footer_action_kinds()
    contextual: list[tuple[str, str]] = []

    # Body / pagination
    if self._get_omission_bar() is not None:
        contextual.append(("+",   "more"))
        contextual.append(("*",   "all"))

    # Recovery (skip when footer already shows the chip)
    if rs is not None:
        has_stderr = bool(rs.stderr_tail) or any(
            a.kind == "copy_err" and a.payload for a in (rs.actions or ())
        )
        if has_stderr and "copy_err" not in visible:
            contextual.append(("e", "stderr"))
        # Skip retry in contextual when it already appears in the primary bucket (error state)
        if is_error and "retry" not in visible and not streaming and ("r", "retry") not in primary:
            contextual.append(("r", "retry"))

    # Artifacts
    if rs is not None:
        if self._result_paths_for_action() and "open_first" not in visible:
            contextual.append(("o", "open"))
        if any(a.kind == "url" for a in (rs.artifacts or ())):
            contextual.append(("u", "urls"))
        if any(a.kind == "edit_cmd" and a.payload for a in (rs.actions or ())):
            contextual.append(("E", "edit"))

    # Mode / kind
    if not streaming and not is_error and rs is not None:
        contextual.append(("t", "render as"))

    # Power copy variants (always available when there's a result body)
    if rs is not None and not streaming:
        contextual.append(("I", "copy cmd"))

    # Density TRACE — diagnostic; surface only post-completion
    if rs is not None and not streaming and not is_collapsed:
        contextual.append(("alt+t", "trace"))

    # Density cycle — explicit D key; surface post-completion (H-4)
    if rs is not None and not streaming and not is_collapsed:
        contextual.append(("D", "density"))

    return primary, contextual


def _render_hints(
    self,
    primary: "list[tuple[str, str]]",
    contextual: "list[tuple[str, str]]",
    width: int,
) -> "Text":
    """Render the hint row: primary  ·  contextual  ·  F1 help  [tip]."""
    from rich.text import Text
    from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph

    from rich.cells import cell_len as _cell_len

    sep = f" {_glyph(GLYPH_META_SEP)} "
    sep_w = _cell_len(sep)
    _HINT_ROW_MARGIN = 4  # Reserve space for gaps between primary/contextual/F1 regions

    # Render primary into a Text fragment
    def _chip(t: Text, key: str, label: str) -> None:
        t.append(key, style="bold")
        t.append(f" {label}", style="dim")

    primary_t = Text()
    for i, (k, l) in enumerate(primary[:2]):
        if i > 0:
            primary_t.append(sep, style="dim")
        _chip(primary_t, k, l)

    # F1 always rendered as the trailing pinned slot
    f1_t = Text()
    f1_t.append("F1", style="bold dim")
    f1_t.append(" help", style="dim")

    # Truncate contextual to fit (H-3)
    rendered_contextual, dropped_count = self._truncate_hints(
        contextual,
        budget=max(0, width - primary_t.cell_len - f1_t.cell_len - 2 * sep_w - _HINT_ROW_MARGIN),
    )

    out = Text()
    out.append_text(primary_t)
    if rendered_contextual.cell_len > 0:
        out.append(sep, style="dim")
        out.append_text(rendered_contextual)
    if dropped_count > 0:
        out.append(sep, style="dim")
        out.append(f"+{dropped_count} more", style="dim italic")
    out.append(sep, style="dim")
    out.append_text(f1_t)

    # Rotating power-key tip — wide widths only, post-streaming, non-error.
    rs = self._result_summary_v4  # type: ignore[attr-defined]
    streaming = (
        self._block is not None  # type: ignore[attr-defined]
        and hasattr(self._block, "_completed")
        and not self._block._completed
    )
    if width >= 80 and rs is not None and not streaming and not rs.is_error:
        from hermes_cli.tui.services import tool_tips
        tip_key, tip_label = tool_tips.current_tip()
        out.append("  ", style="dim")
        out.append(tip_key, style="bold dim italic")
        out.append(f" {tip_label}", style="dim italic")

    return out
```

### Behavior table

| Block state                   | Primary                   | Contextual (sample order)                                     |
|-------------------------------|---------------------------|--------------------------------------------------------------|
| streaming, no error           | `Enter follow · f tail`   | `+ more · * all` (when omission bar exists)                  |
| streaming, error              | `Enter follow · f tail`   | same as above — streaming takes precedence; error state deferred to primary once terminal |
| collapsed, terminal           | `Enter expand · y copy`   | `+ more`, `o open`, `u urls`, `t render as` (as capable)     |
| error, terminal               | `Enter toggle · r retry`  | `e stderr` (footer dedup), `o open`, `I copy cmd`            |
| terminal, ok, expanded        | `Enter toggle · y copy`   | `+ more · o open · u urls · E edit · t render as · I copy cmd · alt+t trace · D density` |

### Tests (5)

- `test_streaming_primary_is_enter_follow_and_f_tail` — STREAMING phase, hint primary == `[("Enter","follow"), ("f","tail")]`.
- `test_collapsed_primary_is_enter_expand_and_y_copy` — collapsed=True, primary == `[("Enter","expand"), ("y","copy")]` (full list assertion).
- `test_error_primary_is_enter_toggle_and_r_retry` — `is_error=True`, primary == `[("Enter","toggle"), ("r","retry")]` (full list); assert `("r","retry")` does NOT appear in contextual (dedup guard).
- `test_contextual_includes_alt_t_trace_when_complete_expanded` — terminal+expanded; `("alt+t","trace")` in contextual.
- `test_contextual_dedups_against_footer_chips` — footer renders `copy_err` chip; `("e","stderr")` absent from contextual.

---

## H-3 — Truncator: pin F1, replace `…` with `+N more`

### Problem

`_actions.py:546–559` (current `_format`):

```python
def _format(self, hints: tuple[str, ...]) -> str:
    full = " · ".join(hints)
    w = self._available_width()
    if w >= len(full):
        return full
    body = list(hints[:-1])
    tail = hints[-1]
    while body:
        body.pop()
        candidate = " · ".join(body + ["…", tail])
        if w >= len(candidate):
            return candidate
    return tail[:w]
```

When width forces drops, the `…` marker hides *what* was lost and *how many*. Tail is preserved only because static tuples place `[f1] all` last; the truncator has no semantic notion of "always keep F1." On very narrow widths even F1 falls off.

### Fix

Replace `_format` with `_truncate_hints` that operates on the contextual list and returns `(rendered, dropped_count)`:

```python
# _actions.py — new helper, used by _render_hints

def _truncate_hints(
    self,
    contextual: "list[tuple[str, str]]",
    budget: int,
) -> "tuple[Text, int]":
    """Return (rendered_text, dropped_count). Drops right-to-left to fit budget."""
    from rich.text import Text
    from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph

    from rich.cells import cell_len as _cell_len

    sep = f" {_glyph(GLYPH_META_SEP)} "
    sep_w = _cell_len(sep)

    fitted: list[tuple[str, str]] = []
    used = 0
    for k, l in contextual:
        chip_w = _cell_len(k) + 1 + _cell_len(l)
        next_w = used + (sep_w if fitted else 0) + chip_w
        if next_w > budget:
            break
        fitted.append((k, l))
        used = next_w

    out = Text()
    for i, (k, l) in enumerate(fitted):
        if i > 0:
            out.append(sep, style="dim")
        out.append(k, style="bold")
        out.append(f" {l}", style="dim")

    dropped = len(contextual) - len(fitted)
    return out, dropped
```

The pinning of `F1` lives in `_render_hints` (H-2) — it computes the contextual budget *after* reserving F1's cell width, so F1 is never sacrificed.

### Behavior table

All rows assume primary `Enter toggle · y copy` (~21 cells) except width=40 which models a streaming state with shorter primary `f tail · Enter follow` (~17 cells), yielding a larger contextual budget.

| Width | Primary (approx cells) | Contextual list                                                 | Rendered (after primary)                  | Note                  |
|-------|------------------------|-----------------------------------------------------------------|-------------------------------------------|-----------------------|
| 120   | ~21                    | `[+ more, * all, e stderr, o open, u urls, t render as]`        | all six                                   | full fit               |
| 80    | ~21                    | same                                                            | `+ more · * all · e stderr · o open · +2 more · F1 help` | partial drop          |
| 40    | ~17 (streaming)        | same                                                            | `+ more · +5 more · F1 help`              | tight budget; 1 chip fits |
| 25    | ~21                    | `[]`                                                            | `Enter toggle · y copy · F1 help`         | primary + F1 only      |
| 25    | ~21                    | many                                                            | `Enter toggle · y copy · +6 more · F1 help` | F1 always preserved    |

### Tests (3)

- `test_truncate_hints_full_fit` — budget=120, all chips render; `dropped == 0`.
- `test_truncate_hints_partial_drop_emits_count` — budget=40 with 6 chips of ~6 cells each; assert fitted count is 1–3 (not 0 and not all six), `dropped >= 3`, and `rendered.cell_len <= budget`.
- `test_f1_pinned_at_min_width` — width=25, _render_hints output contains `"F1 help"` regardless of contextual size.

---

## H-4 — Bind `D` for density cycle (lifts D-2 partial)

### Problem

`tool_panel/_core.py:132,134`:

```python
Binding("alt+t", "density_trace",  "Trace tier",   show=False),
Binding("t",     "cycle_kind",     "Render as",    show=False),
```

`t` and `alt+t` belong to two different axes (KIND vs DENSITY). The hint surface should never put a single-letter `[t]` next to alt-prefixed siblings — it conflates axes. There's also no canonical density-cycle hint exposed; `Enter` cycles density only as a side-effect of `action_toggle_collapse` (`_actions.py:43–80`), which the user reads as "expand/collapse" not "cycle density."

### Fix

Add an explicit density-cycle binding at `D` (capital, since lowercase `d` is unused), separate from Enter's collapse-cycle, and expose it in the hint row when terminal-state. Keep `Enter` as the collapse toggle (it cycles tiers internally — that behavior stays unchanged for users who expect Enter to "open this thing").

```python
# _core.py — add to BINDINGS
Binding("D", "density_cycle", "Density cycle", show=False),
```

```python
# _actions.py — new method (mirrors action_toggle_collapse but cycles
# DEFAULT → COMPACT → HERO → DEFAULT and flashes destination)
def action_density_cycle(self) -> None:
    from hermes_cli.tui.tool_panel.density import DensityInputs, DensityTier
    from hermes_cli.tui.services.tools import ToolCallState

    requested = self._next_tier_in_cycle(self._resolver.tier)
    self._user_collapse_override = True
    self._user_override_tier = requested
    self._auto_collapsed = False
    _vs = self._view_state or self._lookup_view_state()
    phase = _vs.state if _vs is not None else ToolCallState.DONE
    _vs_kind = getattr(_vs, "kind", None) if _vs is not None else None
    kind = _vs_kind.kind if _vs_kind is not None else None
    inputs = DensityInputs(
        phase=phase, is_error=self._is_error(),
        has_focus=False, user_scrolled_up=False,
        user_override=True, user_override_tier=requested,
        body_line_count=self._body_line_count(),
        threshold=0, row_budget=None,
        kind=kind, parent_clamp=self._parent_clamp_tier,
    )
    self._resolver.resolve(inputs)
    if self._resolver.tier != requested:
        # Resolver rejected the target tier (e.g., HERO ineligible for short output)
        self._flash_header(f"{requested.value} → {self._resolver.tier.value}", tone="warning")
    else:
        self._flash_header(f"density: {self._resolver.tier.value}")
```

Add `("D", "density")` to the contextual hint set in `_collect_hints` (H-2), gated on `not streaming and rs is not None`.

### Tests (4)

- `test_d_binding_present` — `"D"` is a bound action key on ToolPanel.
- `test_action_density_cycle_advances_tier` — HERO-eligible mock (resolver accepts any tier): start DEFAULT → action_density_cycle() → tier == COMPACT; again → HERO; again → DEFAULT. Three full-cycle calls.
- `test_action_density_cycle_hero_ineligible` — resolver mock: returns DEFAULT when HERO is requested (simulates too-few lines). Call twice from DEFAULT: first → COMPACT (accepted), second → resolver returns DEFAULT despite HERO request; assert `_flash_header` called with `tone="warning"` and message contains `"hero"`.
- `test_density_cycle_flashes_destination` — happy path; patch `_flash_header`; after advancing DEFAULT→COMPACT, assert called once with tier name (no `tone="warning"`).

---

## Implementation order

1. **H-1** first — delete static tuples, wire `_build_hint_text`. Mechanical; no behavior shift visible until H-2 lands but unblocks the pipeline.
2. **H-2** — expand `_build_hint_text`. This is the user-visible change.
3. **H-3** — truncator. Depends on H-2 because `_render_hints` calls it.
4. **H-4** — `D` binding. Independent; can land in parallel with H-2 but the contextual-hint surface for it lives in `_collect_hints` so easier after H-2.

---

## Test file layout

```python
# tests/tui/test_tool_panel_hint_pipeline.py

class TestStaticPipelineRetired:           # H-1, 3 tests
class TestDynamicHintCollection:           # H-2, 5 tests
class TestHintTruncator:                   # H-3, 3 tests
class TestDensityCycleBinding:             # H-4, 4 tests
# Total: 15 tests
```

All tests construct a `ToolPanel` with mocked `_block`, `_result_summary_v4`, `_resolver`, `_footer_pane`. Use `_FakeInput`-style helpers; no full app run.
