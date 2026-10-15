# Quick Wins A — Visual & Glyph Polish

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** convergence-plan Step 4, batch A.

- Audit findings closed in this batch: H4 (partial — see VP-1), M7, M10, M22, L1, L5 (partial — see VP-7), L14.
- Audit findings closed as already-resolved with no code change: L7 (see VP-8 dropped section).
- Audit findings deferred (premise unreachable in current code; see Out of scope): M8, L9.
**Test file:** `tests/tui/test_quick_wins_a_visual.py`
**Estimated tests:** 19

---

## Summary

Ten targeted fixes, all renderer-side (no axis bus, no service layer, no concurrency). Each is small, mechanical, and independently revertable. Bundled because they share the same review surface (`body_renderers/`, `tool_blocks/_header.py::_render_v4`, `tool_panel/layout_resolver.py`) and the same test file.

The unifying theme is **glyph + visual channel completeness**: existing helpers exist (`truncation_footer`, `_TIER_CLASS`, `BodyRenderer.colors` cache) but are partially adopted; existing chips are present but inconsistent (diff hunk dual-count, web-search bare ellipsis, chevron context-dependent glyph). Concept doc is frozen at v3.6 and these items are all in the *existing* contract — no new clauses.

This batch deliberately excludes service-layer changes, footer/streaming behavior changes, and stall/feedback-channel changes. Those land in QW-B and QW-C.

---

## VP-1 (H4 — partial close) — Add `WRAP_CONTINUATION` constant only

### Problem

Concept v3.6 §truncation names `↵` as the diff hard-wrap continuation glyph. The constant is not defined anywhere in `body_renderers/`, so any future renderer that wants to emit it must inline-literal — drift hazard for the freeze period.

The render-side wiring (actually emitting `↵` at a wrap boundary in `DiffRenderer.build_widget`) requires a column-count signal that does not exist in the current API: `DiffRenderer.build_widget` (`diff.py:524-543`) consumes `density` and `clamp_rows` only, with no column-width plumbing. Rich/Textual auto-wraps at render time and the Python side has no row-by-row "this exceeded N columns" signal. Adding that plumbing is a non-trivial API change and is out of scope for a quick-win batch.

### Fix

Define the constant only; defer the render-side emission to a follow-up spec.

1. Add module-level constant in `body_renderers/_grammar.py` next to `FOCUS_PREFIX` (line ~25):

```python
WRAP_CONTINUATION = "↵"  # concept v3.6 §truncation; emission deferred until column-width plumbing lands
```

ASCII fallback: `_grammar.py` already maintains an `_ASCII_GLYPHS` table for accessibility mode (line 40+). The ASCII mapping for `↵` is **deferred** to the same follow-up that wires emission — adding an entry now without a consumer would lock a fallback choice with no rendering context to validate it. Note this in the changelog so the follow-up adds the entry alongside the emission path.

2. No call sites change in this batch. The constant is exported for forward consumers and to lock the glyph choice against drift.

H4 is **partially closed** by this VP: the constant is in place; emission lands in a follow-up that includes the width-plumbing contract for `BodyFrame`/`DiffRenderer`.

### Tests (1)

- `test_wrap_constant_in_grammar` — `from hermes_cli.tui.body_renderers._grammar import WRAP_CONTINUATION` resolves to `"↵"`.

---

## VP-2 (M7) — Web-search description truncation emits `…+N` chip

### Problem

`body_renderers/streaming.py:459-461` (inside the web-search result rendering path) truncates description text with a bare ellipsis:

```python
if desc:
    # Truncate long descriptions
    if len(desc) > 120:
        desc = desc[:117] + "…"
    t.append(f"  {desc}\n", style="dim")
```

Bare ellipsis tells the reader nothing about how much was dropped — concept §truncation forbids silent elision.

### Fix

Replace the bare ellipsis with the canonical `…+N` form, rendered inline (no new helper — adding `elision_chip()` would violate this spec's own out-of-scope clause on new glyph helpers).

`_render_web_search_results` (`streaming.py:444`) is a **module-level function**, not a method, so `self.colors` is unavailable. Two coupled changes:

1. **Extend the function signature** to accept colors:

```python
def _render_web_search_results(
    items: list,
    *,
    colors: "SkinColors | None" = None,
) -> "ConsoleRenderable":
```

When `colors is None`, fall back to `SkinColors.default()`. `streaming.py` does **not** import `SkinColors` at module level today (it is imported only inside method bodies — lines 99, 341, 370, 372). Add a local import at the top of `_render_web_search_results`:

```python
def _render_web_search_results(items, *, colors=None):
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    if colors is None:
        colors = SkinColors.default()
    ...
```

2. **Update the single call site** at `streaming.py:527` (`StreamingSearchRenderer.finalize`) to pass `colors=self.colors`.

3. **Rewrite the truncation block** at `streaming.py:459-461`:

```python
if len(desc) > 120:
    dropped = len(desc) - 117
    desc_main = desc[:117]
    t.append(f"  {desc_main}", style="dim")
    t.append(f"…+{dropped}\n", style=colors.muted)
else:
    t.append(f"  {desc}\n", style="dim")
```

Because the gate is `len(desc) > 120`, `dropped` is always ≥ 4 — no zero-drop edge case. The only other case is `len(desc) <= 120` → no chip.

`colors.muted` is always populated by `SkinColors` and never `None` at runtime; no further fallback branch needed inside the rewritten block. `Text.append(style=...)` accepts a bare style string (Rich resolves the color name); no `Style(color=...)` wrap is required and the surrounding renderer code uses the same bare-string form (`style="dim"`, `style="bold"`).

### Tests (2)

- `test_web_search_description_truncation_chip` — synthetic result with 250-char description; rendered output contains `…+133` and the suffix segment is styled muted.
- `test_web_search_short_description_no_chip` — 100-char description → output does not contain `…` or `…+`.

---

## VP-3 — DEFERRED (audit M8)

### Status

Deferred from this batch. The dual-count chip lives in `body_renderers/base.py:145` inside `_hunk_aware_clamp`, but `_hunk_aware_clamp` is **unreachable from diff rendering today**:

- `BodyRenderer._apply_clamp` (the only caller of `_hunk_aware_clamp`, at `base.py:128`) is itself only invoked from `BodyRenderer.build_widget` when `clamp_rows is not None`.
- `DiffRenderer.build_widget` (`diff.py:524-543`) is a complete override that never calls `_apply_clamp` and ignores its `clamp_rows` parameter — diff bodies pass through `_build_diff_container` instead.

Editing the chip string changes no observable output. The audit finding (M8 — dual-count chip) is real as a *latent* drift but cannot be closed by a string edit alone; it requires wiring `DiffRenderer.build_widget` to actually invoke the clamp at HERO/DEFAULT before the chip becomes user-visible.

### Action

VP-3 is removed from the test file layout and implementation order. The dead-code status of `_hunk_aware_clamp` is documented in the implementation changelog. M8 closure is owned by a follow-up spec that addresses the wider DiffRenderer ↔ clamp wiring contract; that spec must decide whether to (a) wire the clamp into `DiffRenderer.build_widget`, or (b) delete `_hunk_aware_clamp` as dead.

### Tests (0)

---

## VP-4 (M10) — BodyFrame `_TIER_CLASS` includes `default`

### Problem

`body_renderers/_frame.py:15-19`:

```python
_TIER_CLASS: dict[str, str] = {
    "compact": "body-frame--compact",
    "hero":    "body-frame--hero",
    "trace":   "body-frame--trace",
}
```

No `default` key. Lookup at `_frame.py:53` is `_TIER_CLASS.get(..., "")` — DEFAULT blocks render with no `body-frame--*` class. Concept §multi-block-rhythm (SLR-1) keys off the `body-frame--default` class; that selector cannot match today.

Audit confirms: no `*.tcss` file under `hermes_cli/tui/` declares `body-frame--default`, `body-frame--hero`, or `body-frame--trace` rules. Only `body-frame--compact` is referenced (inside `_frame.py::DEFAULT_CSS` line 39, hiding the footer). DEFAULT-tier rhythm spacing has therefore never been realized.

### Fix

Two coupled changes:

**VP-4a — class emission (`body_renderers/_frame.py:15-19`)**

Add `"default": "body-frame--default"` to `_TIER_CLASS`. Result is the four canonical tier classes `hero` / `default` / `compact` / `trace`.

**VP-4b — CSS rule (`body_renderers/_frame.py::DEFAULT_CSS`)**

Append to the existing `DEFAULT_CSS` block (the same string that already declares `body-frame--compact`):

```css
BodyFrame.body-frame--default { margin-bottom: 1; }
```

`margin-bottom: 1` is the rhythm value named in concept §multi-block-rhythm. Do not touch HERO or TRACE — out of scope for this VP.

### Tests (3)

- `test_body_frame_default_class_emitted` — `BodyFrame` instantiated with `density=DensityTier.DEFAULT`; `widget.classes` contains `body-frame--default`.
- `test_body_frame_tier_class_complete` — `_TIER_CLASS` has exactly four keys; set is `{"hero", "default", "compact", "trace"}`. Meta-test catches future tier additions.
- `test_body_frame_default_css_rule_present` — string contains check on `BodyFrame.DEFAULT_CSS` for the literal `body-frame--default { margin-bottom: 1`. Avoids requiring a real Textual mount.

---

## VP-5 (M22) — User-forced vs low-confidence caption copy is differentiated

### Problem

Two caption write sites in `body_renderers/base.py::build_widget` (line 165 writes the user-forced caption assigned at line 163; line 167 writes the low-confidence caption) currently render unrelated copy from two unrelated helpers:

- User-forced (assigned line 163, written line 165): `_user_forced_caption_renderable()` → `_grammar.py:390::user_forced_caption(kind)` → `"  rendering as {kind} (manual override — press t to cycle)"` styled dim italic.
- Low-confidence (written line 167): `_low_confidence_caption()` (base.py:177) → `Text("⚠ low-confidence: {kind}", style=colors.muted)` — no actionable hint.

The user-forced copy is fine. The low-confidence copy is missing the "what to do" call-to-action: it tells the reader the system guessed but not how to revert or try another rendering.

Concept §classifier disclosure band: low-confidence disclosure should include the same affordance hint that user-forced disclosure carries (the `t` keybind cycles renderers regardless of whether the current pick is a user override or a confidence-band guess).

The runtime gates are (verified):

- `cls_result._user_forced` (set by `body_renderers/__init__.py:167` and `tool_panel/_actions.py:1082`) — flag, not band.
- `cls_result._low_confidence_disclosed` (set by `__init__.py:203` against `_CONF["KIND_DISCLOSURE_BAND_HIGH"]`) — flag, not band literal.

Both are `object.__setattr__`-stamped on a frozen dataclass; both must be read via `getattr(..., False)`.

### Fix

Extend `_low_confidence_caption()` only — do not change `user_forced_caption()` shape. Add the same "press t to cycle" affordance to the low-confidence caption. New body of `base.py:177::_low_confidence_caption`:

```python
def _low_confidence_caption(self) -> "Text":
    from rich.text import Text
    return Text(
        f"⚠ low-confidence: {self.cls_result.kind.value} (press t to cycle)",
        style=self.colors.muted,
    )
```

Both captions now name `t` (lowercase) — consistent with the actual keybind (memory: `R3-AFFORDANCE Kind Override` — `t` cycles renderer kind). No uppercase `T` action exists.

The two captions remain visually distinct: user-forced has `"manual override"` framing and dim italic; low-confidence has `"⚠ low-confidence"` framing and muted-only style. Both surface the same call-to-action key.

`user_forced_caption()` and the gate at `base.py:92` are unchanged. The disclosure gate at `base.py:166-167` (`getattr(self.cls_result, "_low_confidence_disclosed", False)`) is unchanged.

### Tests (2)

- `test_low_confidence_caption_includes_cycle_hint` — synthetic `ClassificationResult` with `_low_confidence_disclosed=True`; `_low_confidence_caption()` text contains `"press t to cycle"`.
- `test_low_confidence_caption_styled_muted` — same; returned `Text` style equals `self.colors.muted`.

(User-forced caption already has a regression test elsewhere; do not duplicate.)

---

## VP-6 (L1) — No-affordance chevron slot uses the bullet, not a different glyph family

### Problem

`tool_blocks/_header.py::_render_v4` lines 393-404:

```python
if self._has_affordances:
    if self._density_tier == _DT.HERO:
        glyph = "  ★"
    elif _safe_collapsed(self):
        glyph = "  ▸"
    else:
        glyph = "  ▾"
    tail_segments.append(("chevron", Text(glyph, style="dim")))
else:
    # B-1: non-interactive signal — always fill chevron slot
    tail_segments.append(("chevron", Text("  ·", style=self._colors().separator_dim)))
```

The affordance branch carries three distinct glyphs that **must remain distinct**: `★` is the HERO marker, `▸` / `▾` carry collapsed/expanded state — replacing any of these collapses a real channel. The audit finding (L1) is narrower than originally framed: it is **only** the no-affordance fallback (`·`) that needs review against the affordance branch's `★` at HERO.

At HERO with affordances: glyph is `★` (style `"dim"`).
At HERO without affordances: glyph is `·` (style `colors.separator_dim`).

The shape change `★ → ·` on affordance toggle is the only real "shape hop" left. Concept §focus-visibility says geometric stability — only tint should change.

### Fix

Make the no-affordance branch render the *same shape* the affordance branch would render at the same density+collapsed state, but with `separator_dim` styling. Concretely:

- HERO + no affordances → glyph is `★` styled `separator_dim` (matches HERO + affordances shape; tint distinguishes).
- DEFAULT/COMPACT collapsed + no affordances → glyph is `▸` styled `separator_dim`.
- DEFAULT/COMPACT expanded + no affordances → glyph is `▾` styled `separator_dim`.

Pull the glyph-selection out of the affordance branch into a shared helper inside `_render_v4`, then style the resulting glyph differently per branch:

```python
# inside _render_v4 (replaces lines 393-404):
from hermes_cli.tui.tool_panel.density import DensityTier as _DT
if self._density_tier == _DT.HERO:
    glyph = "  ★"
elif _safe_collapsed(self):
    glyph = "  ▸"
else:
    glyph = "  ▾"
style = "dim" if self._has_affordances else self._colors().separator_dim
tail_segments.append(("chevron", Text(glyph, style=style)))
```

Result: the chevron slot is shape-stable across the affordance toggle at every density. Affordance presence remains signaled through tint and through the affordance chip in the hint pipeline (the redundant-signal table).

No new module-level constant is needed. Drop `_CHEVRON_GLYPH` from this VP — the glyph is dynamic, and adding a single-value constant would be misleading.

### Tests (3)

- `test_chevron_shape_stable_hero_affordance_toggle` — header at HERO; `_has_affordances=True` → chevron text contains `★` styled `"dim"`; `_has_affordances=False` → chevron text contains `★` styled `separator_dim`.
- `test_chevron_shape_stable_collapsed_toggle` — header at DEFAULT, collapsed; both affordance states render `▸` (only style differs).
- `test_chevron_shape_stable_expanded_toggle` — header at DEFAULT, expanded; both affordance states render `▾` (only style differs).

---

## VP-7 (L5 — partial close) — Make `truncation_footer.action` optional

### Problem

`body_renderers/_grammar.py:292::truncation_footer(*, hidden_n, unit="lines", action="expand", colors=None)` exists. Zero call sites under `body_renderers/`. The helper's `action` parameter is `str` with default `"expand"`, which renders unconditionally as `"… · expand"` — there is no way to call the helper without that action suffix.

Renderers re-roll their own "N elided" *inline row chips* (not footers) at:

- `base.py:107` — `_earlier_chip(n)` → `f"[muted]…{n} earlier[/muted]"`
- `base.py:110` — `_later_chip(n)` → `f"[muted]…+{n} more[/muted]"`
- `base.py:145` — `_hunk_aware_clamp` chip (currently dead — see VP-3)
- `base.py:155` — `_priority_clamp` chip → `f"[muted]…+{suppressed} hits[/muted]"`

These are **inline markup strings inserted into the row stream**, not footer rules. `truncation_footer` returns a `build_rule` widget — the two outputs are structurally different and cannot be unified by a one-line call-site swap. Migrating them is a deeper refactor that belongs in a follow-up.

### Fix (scope-reduced)

This VP only delivers the helper signature change so future consumers can opt out of the action suffix without further churn. Renderer adoption is deferred.

**Step 1 — extend the helper signature** in `_grammar.py:292`:

```python
def truncation_footer(
    *,
    hidden_n: int,
    unit: str = "lines",
    action: str | None = "expand",
    colors: "SkinColors | None" = None,
) -> "object":
    """'── 47 lines hidden · expand ──' — single wording, dim muted."""
    if action:
        label = f"{hidden_n} {unit} hidden {glyph('·')} {action}"
    else:
        label = f"{hidden_n} {unit} hidden"
    return build_rule(label, colors=colors)
```

Backward compatibility: existing positional / keyword callers passing `action="expand"` are unaffected (default unchanged in shape, though now typed as `str | None`). Two existing test callers (`tests/tui/test_render_shell_selection_streaming.py::TestTruncationFooter::test_truncation_footer_wording` and `test_truncation_footer_muted_style`) invoke the helper with the default `action="expand"`; their behavior is preserved by the unchanged default. No production callers under `hermes_cli/tui/` invoke the helper today.

**Step 2 — renderer adoption is explicitly deferred.** Migrating `_earlier_chip` / `_later_chip` / `_priority_clamp` to a shared helper requires either (a) extending `truncation_footer` to emit inline markup as well as footer rules, or (b) introducing a separate inline-chip helper. Both are larger than a quick win. The follow-up spec owns L5's full closure.

L5 is **partially closed** by VP-7: the helper is now flexible enough to receive future consumers; concept §microcopy single-source contract is preserved as a forward-compat option.

### Tests (2)

- `test_truncation_footer_action_optional` — `truncation_footer(hidden_n=5, unit="earlier", action=None, colors=SkinColors.default())` → rendered renderable's text content contains `"5 earlier hidden"` and does **not** contain `"expand"`.
- `test_truncation_footer_default_action_unchanged` — `truncation_footer(hidden_n=5, colors=SkinColors.default())` → rendered text contains `"5 lines hidden"` and `"expand"` (regression guard for backward compat). Both tests force `hermes_cli.tui.constants.accessibility_mode = lambda: False` via monkeypatch to pin the `·` glyph and avoid environment flake.

---

## VP-8 — DROPPED

The original audit finding (L7 — `ShellOutputRenderer` re-resolves `SkinColors.from_app(self._app)` in three sites) does not match the current code. Verified: `body_renderers/shell.py` references `self.colors` at lines 45, 56, 80, and 97 — there is no `from_app(self._app)` call site in that file. The only `from_app` call under `body_renderers/` is the cache-miss path inside `BodyRenderer.colors` itself (`base.py:58`), which is correct.

VP-8 is dropped from this batch with no replacement. Test count adjusts: the VP-8 test (1) is removed. The audit ledger entry for L7 is closed as "already resolved" — note this in the changelog when the spec is implemented.

---

## VP-9 — DEFERRED (audit L9)

### Status

Deferred from this batch. The proposed fix (class-var hook gating the low-confidence caption write at `base.py:167`) is structurally a no-op for the only opt-out target named by the audit (`EmptyStateRenderer`), because `EmptyStateRenderer.build_widget` (`empty.py:64-68`) is a complete override that produces a `Static` widget directly and never executes `BodyRenderer.build_widget`'s caption-write path.

```python
def build_widget(self, density=None, clamp_rows=None):
    """Return a Static widget for empty state."""
    from textual.widgets import Static
    msg = self._build_message()
    return Static(msg, classes="empty-state")
```

Adding `suppress_low_confidence_caption: ClassVar[bool] = True` to `EmptyStateRenderer` would be inert. Closing L9 properly requires either (a) refactoring `EmptyStateRenderer.build_widget` to delegate caption writes to the base pipeline, or (b) re-scoping L9 to a different opt-out target. Both decisions belong in a follow-up.

### Action

VP-9 is removed from the test file layout and implementation order. L9 closure is owned by the same follow-up that addresses `EmptyStateRenderer`'s build pipeline. Note: VP-5's caption copy update (which is reachable via the base pipeline for renderers that do go through it) still ships.

### Tests (0)

---

## VP-10 (L14) — `summary_line()` receives density + cls_result context

### Problem

`body_renderers/base.py:101::summary_line(self) -> str` takes **no arguments** today (other than `self`); it reads `self.payload` and `self.cls_result` indirectly. Subclass overrides exist at:

- `body_renderers/log.py:181`
- `body_renderers/table.py:188`
- `body_renderers/diff.py:520`
- `body_renderers/search.py:543`
- `body_renderers/json.py:154`

All five overrides have the same `(self) -> str` signature today. None take density as an argument; per-density variation is invisible at the call site.

Concept §truncation says each KIND's COMPACT summary should match its body's recognition signal (log = last line, diff = file-count + stat, search = top-hit title). The current signature blocks density-aware variation cleanly: a renderer that wants a different summary at COMPACT vs DEFAULT has no way to receive the tier.

### Fix

**Step 1 — extend signature.** Change `BodyRenderer.summary_line` (`base.py:101`) and all five overrides to:

```python
def summary_line(
    self,
    *,
    density: "DensityTier | None" = None,
    cls_result: "ClassificationResult | None" = None,
) -> str:
    ...
```

Both kwargs default to `None` to preserve backward compatibility for any in-tree caller that does not yet thread the context. The base implementation continues to read `self.cls_result` / `self.payload` and is unchanged in behavior; the kwargs are advisory for subclasses.

**Step 2 — re-shape three overrides** to consume the new context. The other two (`table.py:188`, `json.py:154`) keep their current behavior — extending only the signature, not the logic — and that is explicitly noted in the changelog.

| Override | New behavior at COMPACT (when `density == DensityTier.COMPACT`) |
|----------|------|
| `LogRenderer.summary_line` (log.py:181) | Last non-empty line of `self.payload.output_raw`, suffixed `f" {GLYPH_META_SEP} {n_lines} lines"` (use the existing `_grammar.GLYPH_META_SEP` constant — do not introduce a new separator). |
| `DiffRenderer.summary_line` (diff.py:520) | `f"{n_files} files {GLYPH_META_SEP} +{adds}/-{dels}"` derived from the same diff-stat already computed for the header chip (map `n_files, adds, dels` ← `files, plus, minus` returned by `_diff_stats()` at `diff.py:513-518`). **Note**: current pre-spec body uses `−` (U+2212 minus sign) and `file(s)`; the new COMPACT branch standardizes on ASCII `-` and plural-only `files`. The non-COMPACT fallback continues to return the existing string verbatim (backward compat). |
| `SearchRenderer.summary_line` (search.py:543) | Resolve the top hit by parsing `self.payload.output_raw` via the existing module-level helper `_parse_search_output(raw)` (`search.py:180`), which returns groups; the top hit is `groups[0][1][0]` (first group's first hit dict). Take `top_hit.get("title")` if present, else `top_hit.get("path")`, else first non-empty line of `output_raw`. Return `f"{top} {GLYPH_META_SEP} {n_hits} hits"` where `n_hits = self.hit_count()`. If parsing yields no groups, fall back to current shape `f"{n_hits} hit(s)"`. |

When `density` is `None` or not COMPACT, the override falls back to its current behavior; do not break non-COMPACT callers.

`table.py` and `json.py` overrides: signature change only. Existing return values unchanged. Add a comment on each override explaining "kept current shape — no density variant defined."

**Step 3 — update call sites** that invoke `summary_line()` to pass `density=` and `cls_result=`. Verified known caller: `tool_panel/_footer.py:247` inside `_render_compact_body()` — that frame already has the tier (the function itself runs only when the tier is COMPACT) and has access to `self._renderer.cls_result`. Update that call to:

```python
summary = renderer.summary_line(
    density=DensityTier.COMPACT,
    cls_result=renderer.cls_result,
)
```

The implementer must additionally grep `summary_line(` across `hermes_cli/tui/` and `tests/` before merge to catch any caller added since this spec was written. For any caller that does not have density/cls_result in scope, leaving the kwargs unset preserves the pre-spec output (since base default and non-COMPACT branches return the existing strings verbatim).

### Tests (6)

- `test_summary_line_signature_extended` — `inspect.signature(BodyRenderer.summary_line).parameters` keys include `density` and `cls_result`, both `KEYWORD_ONLY`.
- `test_log_summary_line_compact_returns_last_line` — synthetic 5-line log where the last line does not contain `·`, `density=DensityTier.COMPACT`; return value ends with `f" {GLYPH_META_SEP} 5 lines"` and the prefix matches the last non-empty line. Test forces `hermes_cli.tui.constants.accessibility_mode = lambda: False` so `GLYPH_META_SEP` is `·` (not `-`); use `import` of `GLYPH_META_SEP` from `_grammar` in the assertion rather than a literal `·` to stay robust to future glyph changes.
- `test_log_summary_line_non_compact_unchanged` — same payload, `density=DensityTier.DEFAULT`; return equals `LogRenderer(...).summary_line()` would have returned pre-spec (snapshot the string `f"… {last}"` directly).
- `test_diff_summary_line_compact_files_and_stat` — synthetic 3-file diff with +20/-5, `density=COMPACT`; return value equals `f"3 files {GLYPH_META_SEP} +20/-5"`. Test forces accessibility mode off as above.
- `test_search_summary_line_compact_top_hit` — synthetic search payload `output_raw` constructed so `_parse_search_output(raw)` yields one group whose first hit dict has `title="foo.py"`, with `_hit_count=7` set on the renderer; return value equals `f"foo.py {GLYPH_META_SEP} 7 hits"`. Pin the synthetic raw to the parser's expected JSON or grep-line format (see `_parse_search_json` / `_parse_search_output` for accepted shapes); document in the test docstring which format the fixture exercises.
- `test_diff_summary_line_non_compact_unchanged` — synthetic 3-file diff with +20/-5, `density=DensityTier.DEFAULT`; return value equals the pre-spec string `"3 file(s) · +20 −5"` (using U+2212 minus). Regression guard for the non-COMPACT fallback.

Table and JSON overrides do not get new behavioral tests — their behavior is unchanged. They are covered indirectly by the signature-extension test and existing regression tests.

---

## Implementation order

1. **VP-4** — `_TIER_CLASS` dict + `DEFAULT_CSS` rule. Single-file edit.
2. **VP-7** — extend `truncation_footer` signature (`action: str | None`). Helper-only change; renderer adoption deferred.
3. **VP-2** — web-search inline `…+N` rewrite, including the `_render_web_search_results` signature extension and call-site update.
4. **VP-1** — add `WRAP_CONTINUATION` constant. Constant-only.
5. **VP-6** — chevron shape stability across affordance toggle.
6. **VP-5** — `_low_confidence_caption` copy update.
7. **VP-10** — `summary_line` signature extension and three re-shapes. Lands last; touches multiple renderer subclasses.

VP-3, VP-8, VP-9 are dropped/deferred (see their sections).

---

## Test file layout

```python
# tests/tui/test_quick_wins_a_visual.py

class TestVP1WrapConstant: ...             # 1 test
class TestVP2WebSearchTruncation: ...      # 2 tests
class TestVP4BodyFrameDefaultClass: ...    # 3 tests
class TestVP5LowConfidenceCaption: ...     # 2 tests
class TestVP6ChevronShapeStable: ...       # 3 tests
class TestVP7TruncationFooterAction: ...   # 2 tests
class TestVP10SummaryLineContext: ...      # 6 tests (signature + log×2 + diff×2 + search)
# Total: 19 tests
```

All tests use synthetic payloads + `_FakeInput` / `SimpleNamespace` view stubs. VP-4's class-emission test mounts a `BodyFrame` against the `App(App)` minimal harness per the `feedback_hermesapp_css_varspec_crash.md` pattern in memory; the `DEFAULT_CSS`-presence test (VP-4 test 3) is a string assertion against the class attribute and needs no mount. VP-7 and VP-10 tests that reference `GLYPH_META_SEP` `·` must monkey-patch `hermes_cli.tui.constants.accessibility_mode` to return `False` to pin the glyph and avoid environment flake. (Note: `_grammar.glyph()` imports `accessibility_mode` from `hermes_cli.tui.constants` inside the function body, so the patch target is the canonical module, not `_grammar`.)

Target run-time: <2 seconds total.

---

## Out of scope

- **Service-layer changes** (timing, classifier timeout, view-state mutation). QW-C.
- **Footer pane visibility** during streaming. QW-B (M5).
- **Chevron / focus visibility re-design** beyond VP-6's shape stability. Concept-frozen.
- **Adding new glyph constants beyond `WRAP_CONTINUATION`.** New glyphs are concept-doc additions; freeze in effect. (`_CHEVRON_GLYPH` proposed in an earlier draft is dropped; see VP-6.)
- **Stall reduced-motion fallback** (`◌` glyph). QW-C touches motion channel; out of this batch.
- **`truncation_footer` helper signature redesign.** Only the `action: str | None` change in VP-7 is in scope; any other helper-shape change is rejected.
- **Extending hard-wrap glyph beyond diff.** Concept v3.6 §truncation names `↵` for diff specifically; streaming/code/log wrap glyphs would be new clauses and are rejected under freeze.
- **Adding `BinaryRenderer` opt-out.** No `BinaryRenderer` exists; the suppression hook in VP-9 only opts in `EmptyStateRenderer`.

---

## Acceptance

This spec is IMPLEMENTED when:

1. `tests/tui/test_quick_wins_a_visual.py` exists with 19 tests passing.
2. `tests/tui/test_invariants.py` (IL-1..IL-8 gates) remains green. Pre-merge, also run targeted owner-path tests per the project CLAUDE.md mapping: at minimum `test_tool_blocks.py`, `test_tool_panel.py`, `test_tool_body_renderer_regression.py`, `test_renderer_registry_streaming.py`. Pre-merge: run `ls tests/tui/test_axis*.py` to resolve the axis-bus regression filename (memory entry: AB-1..AB-3 merged commit `9786046ad`) and add it to the green-gates list; if no such file matches, the IL gates plus the owner-path tests above are sufficient.
3. Audit findings closed by this batch: M7 (VP-2), M10 (VP-4), M22 (VP-5), L1 (VP-6), L14 (VP-10).
4. Audit findings partially closed (forward-compat lock; full closure deferred to follow-up): H4 (VP-1 — constant only), L5 (VP-7 — signature only).
5. Audit findings closed as already-resolved: L7 (see VP-8).
6. Audit findings deferred (premise unreachable in current code): M8 (see VP-3), L9 (see VP-9). Each must be picked up by a follow-up that addresses the structural blocker named in the deferred section.
7. Spec header → `Status: IMPLEMENTED` with merge commit reference.
8. Memory entry under "Quick Wins A — Visual Polish" with file pointer + commit + per-VP test count + note that L7 / VP-8 was dropped as already-resolved and that M8 / L9 are deferred.
9. tui-development skill changelog:
   - New constant `WRAP_CONTINUATION = "↵"` in `_grammar.py` (no consumers yet — locked for forward compat).
   - `truncation_footer` signature gains `action: str | None` (was `str = "expand"`); renderer adoption deferred.
   - `_low_confidence_caption()` copy now includes `"(press t to cycle)"`.
   - `BodyRenderer.summary_line()` signature gains keyword-only `density` and `cls_result` (both default `None`); `LogRenderer` / `DiffRenderer` / `SearchRenderer` get COMPACT-tier branches; `TableRenderer` / `JsonRenderer` get signature change only.
   - `BodyFrame._TIER_CLASS` now has `"default"` key; `DEFAULT_CSS` adds `body-frame--default` margin rule.
   - Chevron glyph selection in `_header.py::_render_v4` is shared across affordance/no-affordance branches; only style differs.
   - `_render_web_search_results` signature extended to accept `colors`; sole call site at `streaming.py:527` updated.
