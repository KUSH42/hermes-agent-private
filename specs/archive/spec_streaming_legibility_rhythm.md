# Tool Block — Streaming Legibility + Visual Rhythm Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** concept audit v3.5 — HG-1 (block rhythm), HG-2 (color mocks), HG-3 (streaming KIND hint)
**Test file:** `tests/tui/test_streaming_legibility_rhythm.py`
**Estimated tests:** 25

---

## Summary

Three concept gaps from the v3.5 outstanding-UX audit. Each lifts perceived
quality without re-architecting any axis.

1. **SLR-1 (block rhythm)** — declare an inter-block separator contract so the
   eye gets rest landmarks across long scrollback. Pure CSS / margin rule
   keyed on tier; no resolver change.
2. **SLR-2 (color mocks)** — append color-rendered mocks to `concept.md` so
   reviewers can verify the actual recognition target. Documentation-only.
3. **SLR-3 (streaming KIND hint)** — let renderers expose a cheap first-chunk
   sniff (`streaming_kind_hint`) that updates the **header glyph and category
   chip only**, never the body widget. PHASE→KIND coupling stays gated at
   COMPLETING; the hint rides the glyph channel as a *signal*, not a state
   mutation. `view_state.kind` does not change.

Splits into one spec because all three serve the same UX outcome — "the
streaming surface is legible at first glance" — and HG-2 is doc-only with
no separable test surface.

---

## SLR-1 — Block rhythm contract

### Problem

`concept.md` treats one block as the unit. Scrollback at 30+ blocks has no
declared rhythm — blocks butt against each other, the eye gets no landmark.
The "monitoring console at rest" voice (concept.md:19) is undermined by
visual density between unrelated blocks. Today there is no `margin` rule on
`ToolPanel` block widgets keyed on tier; spacing happens incidentally.

Cross-check: `hermes_cli/tui/tool_panel/__init__.py` — `ToolPanel` mounts blocks
back-to-back inside `OutputPanel`. No `margin-bottom` rule per tier in any
`.tcss`.

### Fix

**Two-part change** (codebase-anchored — the concept.md "ToolBlock" name maps to
the real `ToolPanel` widget; tier widget classes do not yet exist).

**Part A: apply tier classes to the widget.** In
`hermes_cli/tui/tool_panel/_core.py::ToolPanel._apply_layout` (line 314),
toggle a single `tool-panel--tier-{name}` class to mirror the resolved tier.
Hook at `_apply_layout` not `_on_tier_change`, because the `D` keybind and
parent-clamp paths reach `_apply_layout` directly without going through the
resolver subscriber — putting the class toggle there guarantees it fires on
every tier transition (resolver, user, parent clamp).

```python
_TIER_CLASS_NAMES = {
    DensityTier.HERO:    "tool-panel--tier-hero",
    DensityTier.DEFAULT: "tool-panel--tier-default",
    DensityTier.COMPACT: "tool-panel--tier-compact",
    DensityTier.TRACE:   "tool-panel--tier-trace",
}

# Inside _apply_layout, after the axis-bus write at line 334 and before the
# Reactive `self.density = decision.tier` at line 352:
for cls in _TIER_CLASS_NAMES.values():
    self.remove_class(cls)
self.add_class(_TIER_CLASS_NAMES[decision.tier])
```

One class is on at a time, mutually exclusive. No new subscriber, no new
event. Existing `_apply_layout` thread-affinity guard (line 327) still
covers the toggle.

**Part B: add the tier-keyed margin rule to `hermes_cli/tui/hermes.tcss`**
(the project has one app-level `.tcss`, not a per-package one) — placed
inside the existing `/* --- ToolBlock widgets --- */` section that begins
at line 480:

**Selector ordering is load-bearing.** `ChildPanel` is a subclass of
`ToolPanel` (`hermes_cli/tui/tool_panel/_child.py:15`), so Textual's
class-based selector match means a `ToolPanel.tool-panel--tier-default`
rule also matches `ChildPanel` instances. All four selectors below have
identical specificity (one type + one class = `(0,1,1)`), so last-rule-wins
applies. Rules MUST appear in this exact order:

```css
/* SLR-1: multi-block rhythm contract.
   Order is load-bearing — all rules below are specificity (0,1,1).
   Tier rules first; ChildPanel override second; error override LAST so it
   wins for both ToolPanel and ChildPanel. */
ToolPanel { margin-bottom: 0; }
ToolPanel.tool-panel--tier-hero,
ToolPanel.tool-panel--tier-default { margin-bottom: 1; }
ToolPanel.tool-panel--tier-compact,
ToolPanel.tool-panel--tier-trace   { margin-bottom: 0; }

/* Group children pack tight — group header is the rhythm landmark.
   Must appear AFTER tier rules so it overrides them on ChildPanel instances. */
ChildPanel { margin-bottom: 0; }

/* ERR override reuses the existing tool-panel--error class (line 790).
   Must appear LAST so it wins for both ToolPanel and ChildPanel — a
   ChildPanel that errors still earns the rest gap. */
ToolPanel.tool-panel--error,
ChildPanel.tool-panel--error { margin-bottom: 1; }
```

**Concept-doc drift flagged, not fixed here.** `concept.md:576` documents a
4-tier density cycle (`DEFAULT → COMPACT → TRACE → HERO → DEFAULT`); the deliberate
code design at `tool_panel/_actions.py:38` (cycle tuple `(DEFAULT, COMPACT, HERO)`) excludes TRACE from the cycle
(reachable only via `alt+t`). The doc is the side that drifted, not the
code. That mismatch is HG-5 territory from the v3.5 audit, not this spec.
Recorded so a future spec author updates concept.md, not the cycle code.

Also append a paragraph to `concept.md` under "The frame at a glance" → new
subsection **"Multi-block rhythm"**:

> The cube governs one block. Across blocks, a thin rhythm contract holds:
> HERO and DEFAULT blocks earn one row of vertical rest after them; COMPACT
> and TRACE pack tight (zero rows) so deep history stays dense. Group
> children never insert separators — the group header is the rhythm
> landmark for its members. ERR phase always earns the rest gap regardless
> of tier. The contract is CSS-only; no resolver decision touches it.

### Behavior table

| Widget / class               | margin-bottom | Why |
|------------------------------|---------------|-----|
| `ToolPanel.tool-panel--tier-hero` | 1        | hero is a fixation; rest after |
| `ToolPanel.tool-panel--tier-default` | 1     | recently-produced; rest after |
| `ToolPanel.tool-panel--tier-compact` | 0     | dense history, no rest |
| `ToolPanel.tool-panel--tier-trace` | 0       | deep history, packed |
| `ToolPanel.tool-panel--error` (any tier) | 1 | errors are loud, never swallowed |
| `ChildPanel` (any tier)      | 0             | group header is the landmark |

### Tests (8)

- `test_tier_class_applied_via_apply_layout` — drive `_apply_layout` with a
  `LayoutDecision` for each `DensityTier` value; assert the matching
  `tool-panel--tier-*` class is on the widget and the other three are off
  (mutual exclusion). Uses `_apply_layout` directly so D-keybind path is
  covered by the same hook.
- `test_default_tier_has_rest_gap` — mount a `ToolPanel`, force tier=DEFAULT;
  assert resolved `margin-bottom == 1` via Textual's `styles.margin`.
- `test_compact_tier_packs_tight` — tier=COMPACT; assert `margin-bottom == 0`.
- `test_err_class_overrides_compact_rhythm` — tier=COMPACT plus
  `tool-panel--error`; assert `margin-bottom == 1` (last-rule wins for the
  `--error` selector since it appears later in the stylesheet).
- `test_child_panel_has_no_separator` — mount a `ChildPanel`; assert
  `margin-bottom == 0` regardless of any tier class on the parent
  `ToolPanel`.
- `test_child_panel_with_err_class_still_has_gap` — `ChildPanel` with
  `tool-panel--error` AND tier=COMPACT; assert `margin-bottom == 1`.
  Guards the load-bearing rule order.
- `test_trace_plus_err_still_has_gap` — tier=TRACE + `tool-panel--error`;
  assert `margin-bottom == 1`.
- `test_tier_class_toggles_on_d_keybind_path` — call `_apply_layout` twice
  with different tiers (simulating user toggle); assert the prior class is
  removed and only the new one remains. Guards that user-driven cycles via
  `D` (which reach `_apply_layout` without the resolver subscriber) still
  update margin classes.

---

## SLR-2 — Color-rendered mocks in concept.md

### Problem

`concept.md:70`: "Skin colors are not represented; structure and density are."
That ignores the most important visual encoding. A reviewer cannot verify the
recognition target from monochrome mocks alone — the redundant-signal table
(line 300) lists colour as the primary channel for STREAMING liveness, ERR,
and DONE, yet none of the canonical mocks show colour.

### Fix

Render mocks as **SVG files** committed to `docs/concept_mocks/`, then
reference them from `concept.md` via standard markdown image syntax. SVG is
chosen over inline-styled HTML because GitHub-flavored markdown sanitizes
`style=` attributes inside fenced HTML and other markdown renderers (MkDocs,
pdoc, IDE preview) display HTML fences as code text, not rendered output.
SVG `<text fill="#…">` survives all common renderers.

Two mocks required:

1. **HERO + STREAMING + focused** — exercises `accent` (focus + stream),
   pulse placeholder, gutter, body+chip palette. The most colour-dense state.
   File: `docs/concept_mocks/hero_streaming.svg`.
2. **DEFAULT + ERR + unfocused** — exercises `error` border, error chip,
   `muted` recovery hints, contrast-gated label. The other end of the loud
   spectrum. File: `docs/concept_mocks/default_err.svg`.

A one-shot generator script (`scripts/render_concept_mocks.py`, ≤120 lines)
imports `SkinColors.default()`, renders each mock from a hard-coded
structural template into the two SVG files, then ensures the
`concept.md` section exists by:

1. Inserting sentinel comments
   (`<!-- coloured-mocks-start -->` / `<!-- coloured-mocks-end -->`)
   immediately after the heading "## Canonical block mocks" if they are not
   already present (idempotent).
2. Replacing the content between the sentinels with two
   `![…](concept_mocks/…svg)` image references.

Running the generator is not part of the test suite; it is a doc-build aid
gated behind a CLI invocation.

Add to the new section:

> These mocks are regenerated from the bundled default skin palette via
> `scripts/render_concept_mocks.py`. They are illustrative — every shipped
> skin clears the contrast gate, so a skin substitution does not change
> recognition; only hue. If the gate ever changes (e.g. moving from 4.5:1 to
> 7:1 for body text), regenerate and review.

### Tests (2)

- `test_render_concept_mocks_script_creates_sentinels_when_missing` — invoke
  the generator against a tmp `concept.md` with **no** sentinel markers;
  assert sentinels are inserted immediately after the
  "## Canonical block mocks" heading, both SVG files are written, and
  `concept.md` between sentinels references both files via markdown image
  syntax. Exit code 0.
- `test_render_concept_mocks_idempotent_with_sentinels_present` — invoke the
  generator twice against a tmp `concept.md` that already has the sentinels;
  assert the second run produces identical output (no duplicated sentinels,
  no duplicated image references). Both SVG files contain at least one
  `fill="#…"` referencing an `accent`- or `error`-derived hex from
  `SkinColors.default()`.

No structural test of the rendered SVG content beyond hex presence; mocks
are illustrative documentation, validated by visual review during PR.

---

## SLR-3 — Streaming KIND hint (glyph-only)

### Problem

`concept.md:451, 471`: PHASE→KIND coupling resolves once at COMPLETING. A
five-second streaming `git diff` therefore has zero diff-affordance until
the call ends. The user stares at raw text with a generic `▸` icon and
no category chip. Mid-stream re-classification is punted (concept.md:869),
correctly — full re-render mid-stream is expensive and segmentation has no
runtime contract.

But a *cheap partial signal* — first-chunk regex sniff that updates only
the icon and chip — fits the existing axis discipline:

- It does not mutate `view_state.kind` (kind stays unresolved).
- It does not touch the body widget (raw renderer keeps streaming).
- It rides the glyph channel exclusively (icon + chip), where signal cost
  is one repaint of the header.

### Fix

Add an optional class method to `BodyRenderer`:

```python
class BodyRenderer:
    @classmethod
    def streaming_kind_hint(cls, first_chunk: str) -> "ResultKind | None":
        """Return a ResultKind if the first chunk is a strong signal for
        this renderer's kind. Default: None (no hint).

        Called once per block, on the first non-trivial chunk only (see
        chunk-buffering rules in the wiring section). Must be O(1) on
        chunk length (regex against a bounded prefix; truncate input to
        first 256 bytes before matching). Must not raise — service wraps
        the call in try/except and treats raises as None plus a logged
        warning. Must be deterministic.
        """
        return None
```

Returning `ResultKind` (the existing enum at
`hermes_cli/tui/tool_payload.py:13`), not a free-form string, so the hint
type-matches the resolved `view.kind` and downstream consumers do not
need to translate.

Implement on three renderers where the first-chunk signal is unambiguous:

- `DiffRenderer.streaming_kind_hint` — match `^diff --git ` or `^@@ ` or
  the unified-header pair `^--- ` followed by `^\+\+\+ ` → `ResultKind.DIFF`.
- `JsonRenderer.streaming_kind_hint` — first non-whitespace char ∈ `{`, `[`
  → `ResultKind.JSON`.
- `CodeRenderer.streaming_kind_hint` — match shebang `^#!` or a leading
  triple-backtick fence with a known language tag → `ResultKind.CODE`.

Other renderers leave the default `None`.

**Chunk-buffering rule.** `append_tool_output` chunks may be empty,
whitespace-only, or arbitrarily small. Define "first chunk" as: the
service accumulates chunk content into a per-view sniff buffer until either
(a) `len(buffer.lstrip()) >= MIN_HINT_PREFIX_BYTES` (constant = 8) or
(b) the COMPLETING transition fires. Hint sniff runs **once**, against the
buffer at threshold-crossing or COMPLETING, whichever first. Buffer is
discarded after the sniff to bound memory.

**Wiring.** `services/tools.py::ToolRenderingService.append_tool_output` —
on the threshold-crossing chunk, iterate candidate renderers, wrap each
`streaming_kind_hint(buffer)` call in `try/except Exception` (log
`_log.exception("streaming_kind_hint raised in %s", cls.__name__)` and
treat as `None`), take the first non-None hint, and route through the
axis bus: `set_axis(view, "streaming_kind_hint", hint)`.

**Axis bus extension.** Add `"streaming_kind_hint"` to the existing
`AxisName` literal in `services/tools.py:107`:

```python
AxisName = Literal["state", "kind", "density", "streaming_kind_hint"]
```

The hint is a separate field on `ToolCallViewState`:

```python
@dataclass
class ToolCallViewState:
    ...
    # SLR-3: glyph-only signal during STREAMING; cleared on COMPLETING/ERROR.
    streaming_kind_hint: "ResultKind | None" = None
```

Routing through `set_axis` rather than direct assignment guarantees the
header's existing axis-watcher fires synchronously, mirroring the
`state`/`kind`/`density` discipline.

`ToolHeader` registers an axis watcher (existing `add_axis_watcher` pattern)
and on `axis == "streaming_kind_hint"` with `new is not None`, swaps the
icon glyph and category chip text to the hinted kind's display values. No
body widget swap. No renderer pick. No motion flash (glyph-only signal;
flash would conflate with the KIND-override flash on `t`).

**Clearing the hint.** The hint is cleared via the same axis bus when the
state axis transitions to a terminal-or-resolving state. Add a small
service-internal axis watcher: on
`axis == "state"` with `new in (COMPLETING, ERROR, CANCELLED, DONE)` and
`view.streaming_kind_hint is not None`, call
`set_axis(view, "streaming_kind_hint", None)`. DONE is included defensively
because some fallback paths transition STREAMING→DONE without traversing
COMPLETING (see memory `project_tcs_audit_followup` — `complete_tool_call`
fallbacks). Clearing flows through the axis bus, not as a side-effect of
arbitrary state mutations.

At COMPLETING, the classifier runs as today. If its result agrees with the
prior hint, no visible change (header re-renders to the same icon). If it
disagrees, the icon and chip update to the classifier's kind silently — the
hint was a *guess*, the classifier is *resolution*.

Update the redundant-signal table in `concept.md`:

| Signal | Visual | Glyph | Motion | A11y |
|--------|--------|-------|--------|------|
| Streaming KIND hint | category chip colour | kind icon | — | "running <kind>" announce updated |

Add to the "PHASE → KIND" coupling row in `concept.md`:

> A separate, glyph-only signal — `streaming_kind_hint` — may update the
> header icon and category chip during STREAMING based on a first-chunk
> sniff. It does not mutate `view_state.kind` and does not pick a renderer;
> the body keeps streaming through the raw renderer. Hint clears at
> COMPLETING; classifier output then drives both icon and renderer as
> today. The hint is a guess, the classifier is resolution.

### Behavior table

| Event                                   | view_state.kind | streaming_kind_hint | Header icon source | Body renderer |
|-----------------------------------------|-----------------|---------------------|--------------------|---------------|
| GENERATED, no chunks                    | None            | None                | generic `▸`        | none          |
| Chunk arrives, sniff buffer < 8 chars   | None            | None                | generic `▸`        | raw streaming |
| Sniff threshold crossed, hint matches diff | None         | `ResultKind.DIFF`   | diff icon          | raw streaming |
| Sniff threshold crossed, no renderer matches | None       | None                | generic `▸`        | raw streaming |
| Subsequent chunks after sniff            | None            | (unchanged)         | (unchanged)        | raw streaming |
| COMPLETING, classifier returns DIFF     | DIFF            | None (cleared)      | classifier kind    | DiffRenderer  |
| COMPLETING, classifier returns TEXT (hint was wrong) | TEXT | None (cleared) | classifier kind    | RawTextRenderer |
| ERROR before COMPLETING                 | None            | None (cleared)      | error category     | raw streaming  |
| CANCELLED before COMPLETING             | None            | None (cleared)      | (unchanged icon)   | raw streaming  |

### Tests (15)

Renderer-level (7):

- `test_diff_renderer_hints_on_git_diff` — `DiffRenderer.streaming_kind_hint("diff --git a/f b/f\n...")` returns `ResultKind.DIFF`.
- `test_diff_renderer_hints_on_unified_header_pair` — input `"--- a/f\n+++ b/f\n"` returns `ResultKind.DIFF`.
- `test_diff_renderer_no_hint_on_plain_text` — returns `None`.
- `test_json_renderer_hints_on_brace` — `streaming_kind_hint("{\n  \"a\":")` returns `ResultKind.JSON`.
- `test_json_renderer_hints_on_bracket` — `streaming_kind_hint("[1,2,3]")` returns `ResultKind.JSON`.
- `test_code_renderer_hints_on_shebang` — `streaming_kind_hint("#!/usr/bin/env python\n")` returns `ResultKind.CODE`.
- `test_code_renderer_no_hint_on_plain_text` — returns `None`.

Wiring (8):

- `test_streaming_hint_buffers_until_threshold` — emit 3 chunks of 2, 3, 5 chars; assert `set_axis(..., "streaming_kind_hint", ...)` called exactly once after the third chunk pushes buffered length ≥ 8. Use `caplog` if needed.
- `test_streaming_hint_skips_empty_first_chunk` — first chunk is `""`, second is `"   "`, third is `"diff --git a/f"`; assert hint set once on third with `ResultKind.DIFF`.
- `test_streaming_hint_does_not_mutate_kind` — threshold crossed, diff hint set; assert `view_state.kind is None` and `view_state.streaming_kind_hint is ResultKind.DIFF`.
- `test_streaming_hint_does_not_swap_body_widget` — assert `pick_renderer` not called during STREAMING; body widget remains the raw streaming renderer.
- `test_header_swaps_icon_on_hint_set` — mount header against a real `App(App)` shell, register the axis watcher, set hint to `ResultKind.JSON` via `set_axis`; assert icon glyph and category chip text update to JSON values; assert no `FlashMessage` posted.
- `test_hint_cleared_on_state_transition` — parametrised over `(COMPLETING, ERROR, CANCELLED, DONE)`: set hint, then `set_axis(view, "state", new_state)`; assert `view_state.streaming_kind_hint is None` after each.
- `test_classifier_disagrees_with_hint_silently` — set hint to `ResultKind.DIFF`, install `caplog` at WARNING+, then run classifier returning `ResultKind.TEXT`; assert header swaps to TEXT icon, no `FlashMessage` posted, and `caplog.records` contains no warning/error from the tool-rendering service module.
- `test_hint_classmethod_raising_logs_and_returns_none` — patch `JsonRenderer.streaming_kind_hint` to raise `ValueError("boom")`; emit a chunk crossing threshold; assert `set_axis(..., "streaming_kind_hint", ...)` is **not** called (no other renderer matches), `caplog` contains an exception record from `services/tools.py` referencing `JsonRenderer`, and `view_state.streaming_kind_hint is None`.

---

## Non-goals

- No mid-stream renderer swap. Body keeps streaming through the raw renderer
  for the entire pre-COMPLETING phase. Mid-stream segmentation remains
  punted (concept.md:869).
- No motion-channel flash on hint set. The hint is a quiet signal; flashing
  would conflate it with the user `t`-override flash.
- No skin token controlling hint behavior. Hints are an axis-adjacent
  discipline, not a channel concern. Skins recolor the icon they already
  recolor.
- HG-1 does not touch the resolver. Margins are pure CSS keyed on classes
  the resolver already sets.
- HG-2 does not validate skin contrast inside the test suite — the existing
  contrast gate (concept.md:293) covers that.

---

## Implementation order

1. **SLR-1 first.** Pure CSS + one paragraph in concept.md. Lowest risk, lands
   the rhythm contract before any renderer change. Eight tests against the
   tier classes.
2. **SLR-3 second.** Add `streaming_kind_hint` ABC method, three
   implementations, view-state field, header subscriber, service wiring.
   Fifteen tests. Largest blast radius of the three; lands after rhythm so a
   regression here does not block SLR-1's polish win.
3. **SLR-2 last.** Documentation generator + concept.md update. Depends on
   nothing in code; deferred to last so the renderer changes from SLR-3 are
   visible if a reviewer regenerates the mocks for HG-2.

---

## Test file layout

```python
# tests/tui/test_streaming_legibility_rhythm.py

class TestBlockRhythm:
    """SLR-1: tier-keyed margin contract + tier-class application."""
    # 8 tests

class TestColouredMockGenerator:
    """SLR-2: render_concept_mocks.py smoke + idempotence."""
    # 2 tests

class TestStreamingKindHintRenderers:
    """SLR-3: per-renderer streaming_kind_hint sniff."""
    # 7 tests (3 positive renderers + unified-pair + 3 negatives)

class TestStreamingKindHintWiring:
    """SLR-3: service + view-state + header integration."""
    # 8 tests
# Total: 25 tests
```

All tests use targeted mocks; no full-suite app run. SLR-1 tests resolve CSS
via the App's stylesheet system on a minimal `App(App)` shell. HermesApp full
CSS crashes `run_test()` per memory `feedback_hermesapp_css_varspec_crash`,
so the test fixture sets the SLR-1 rhythm rules via an inline `CSS = """..."""`
class attribute on the test app (verbatim copy of the rhythm block from
`hermes.tcss`); no fragment-extraction utility is required. The
`test_tier_class_applied_via_apply_layout` test does not need a mounted
DOM — it calls `_apply_layout` directly with a synthesised `LayoutDecision`
and asserts via `has_class`.

SLR-3 wiring tests construct a real `ToolCallViewState`, register the
header's axis watcher (or a stub watcher that records calls), and feed
chunks through `ToolRenderingService.append_tool_output`. The `caplog`
fixture is required for `test_hint_classmethod_raising_logs_and_returns_none`
and `test_classifier_disagrees_with_hint_silently`; both scope it to
`hermes_cli.tui.services.tools`.

---

## Concept doc updates (in this spec, not a follow-up)

The following `concept.md` edits land **with the implementation**, not
afterwards:

- New subsection **"Multi-block rhythm"** under "The frame at a glance" (SLR-1).
- New section **"Canonical mocks — coloured"** after existing mocks (SLR-2).
- Update **PHASE → KIND coupling** row in the coupling table to mention the
  glyph-only hint exception (SLR-3).
- New row in the **redundant-signal table** for "Streaming KIND hint" (SLR-3).
- Bump version line to **v3.6 — 2026-04-27** with a Changelog entry naming
  the three issues (HG-1 / HG-2 / HG-3) and the spec ID.

These are doc-as-contract changes, not "doc cleanup," so they belong in the
spec's diff.
