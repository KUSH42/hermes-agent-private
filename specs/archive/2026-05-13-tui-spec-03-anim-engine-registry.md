# TUI Spec 03 — Anim engine registry extraction

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (ARC-3, ARC-11)
**Severity:** HIGH (ARC-3), MED (ARC-11)
**Test file:** `tests/tui/test_anim_engine_registry.py`
**Estimated tests:** 7

---

## Summary

`anim_orchestrator.py` lazily re-imports `_ENGINE_META` and `_PHASE_CATEGORIES` from `drawbraille_overlay.py` at 9 call sites to dodge a circular dependency. Both dicts belong in a leaf module alongside `ENGINES` (which already lives in `anim_engines/__init__.py`). This spec moves `_ENGINE_META` and `_PHASE_CATEGORIES` into a new `anim_engines/registry.py` leaf, adds those names to the `anim_engines` package exports, replaces the 9 lazy imports in `anim_orchestrator.py` with a single top-level import, and promotes the 21 function-body lazy imports of `DensityTier` from `tool_panel/density.py` to top-level imports (the circular dependency those imports were dodging does not exist).

---

## ARC-3 — Move `_ENGINE_META` and `_PHASE_CATEGORIES` to `anim_engines/registry.py`

### Problem

`anim_orchestrator.py` imports `_ENGINE_META` and `_PHASE_CATEGORIES` lazily inside 9 methods to avoid importing `drawbraille_overlay.py` at module load time:

- `anim_orchestrator.py:92` — lazy `from drawbraille_overlay import _ENGINES`
- `anim_orchestrator.py:135` — lazy `from drawbraille_overlay import _ENGINES`
- `anim_orchestrator.py:217` — lazy `from drawbraille_overlay import _PHASE_CATEGORIES, _ENGINE_META`
- `anim_orchestrator.py:245` — lazy `from drawbraille_overlay import _ENGINES, _PHASE_CATEGORIES, _ENGINE_META`
- `anim_orchestrator.py:296` — lazy `from drawbraille_overlay import _ENGINES, _PHASE_CATEGORIES, _ENGINE_META`
- `anim_orchestrator.py:350` — lazy `from drawbraille_overlay import _ENGINES, _ENGINE_META`
- `anim_orchestrator.py:377` — lazy `from drawbraille_overlay import _ENGINES`
- `anim_orchestrator.py:419` — lazy `from drawbraille_overlay import _ENGINES`
- `anim_orchestrator.py:439` — lazy `from drawbraille_overlay import _ENGINES`

`ENGINES` already lives in `anim_engines/__init__.py` (as `ENGINES`, exported from the package); `drawbraille_overlay.py:250` already aliases it as `_ENGINES = anim_engines.ENGINES`. The remaining items that need to move are `_ENGINE_META` (defined at `drawbraille_overlay.py:281`) and `_PHASE_CATEGORIES` (defined at `drawbraille_overlay.py:325`). Both are pure data with no Textual dependency and belong in the `anim_engines` package.

### Fix

**Step 1.** Create `hermes_cli/tui/anim_engines/registry.py`:

```python
"""Engine metadata and phase-category catalogue.

Leaf module — no Textual dependency. Safe to import anywhere.
ENGINES dict stays in anim_engines/__init__.py; this module holds
only the metadata and phase-routing tables that don't need engine classes.
"""
from __future__ import annotations

# Written once at module load; never mutated at runtime.
ENGINE_META: dict[str, dict] = {
    # Classic
    "dna":               {"category": "Classic",      "desc": "DNA double helix with phosphate rungs"},
    "rotating":          {"category": "Classic",      "desc": "3D helix projection, continuously rotating"},
    "classic":           {"category": "Classic",      "desc": "Three sine waves scrolling horizontally"},
    "morph":             {"category": "Classic",      "desc": "Helix with breathing amplitude modulation"},
    "vortex":            {"category": "Classic",      "desc": "Zooming inward spiral vortex"},
    "wave":              {"category": "Classic",      "desc": "Two-source sine interference pattern"},
    "thick":             {"category": "Classic",      "desc": "Pulsing thick helix strand"},
    "kaleidoscope":      {"category": "Classic",      "desc": "Radial triple spiral, kaleidoscope symmetry"},
    "wireframe_cube":    {"category": "Classic",      "desc": "Rotating 3D wireframe cube with depth-sorted edges"},
    "torus_3d":          {"category": "Classic",      "desc": "Rotating wireframe torus with depth-sorted latitude rings"},
    "double_helix":      {"category": "Classic",      "desc": "3D double-strand DNA helix with compound rotation and rungs"},
    "double_helix_lit":  {"category": "Classic",      "desc": "3D double helix with depth-based braille density cues"},
    "triple_helix":      {"category": "Classic",      "desc": "3D triple-strand helix with compound rotation"},
    # Organic
    "neural_pulse":      {"category": "Organic",      "desc": "Directed graph with charge cascades"},
    "flock_swarm":       {"category": "Organic",      "desc": "Reynolds boids with wandering attractor"},
    "conway_life":       {"category": "Organic",      "desc": "Conway's Game of Life in braille space"},
    "strange_attractor": {"category": "Organic",      "desc": "Lorenz/Rössler attractor with RK4 integration"},
    "hyperspace":        {"category": "Organic",      "desc": "Star field perspective projection"},
    "perlin_flow":       {"category": "Organic",      "desc": "Particles following curl-noise velocity field"},
    "matrix_rain":       {"category": "Organic",      "desc": "Falling particle columns with TrailCanvas decay"},
    # Mathematical
    "fluid_field":       {"category": "Mathematical", "desc": "Particles in curl-noise velocity field"},
    "lissajous_weave":   {"category": "Mathematical", "desc": "Multiple Lissajous curves with drifting ratios"},
    "aurora_ribbon":     {"category": "Mathematical", "desc": "Horizontal ribbons with multi-octave sine"},
    "mandala_bloom":     {"category": "Mathematical", "desc": "N-fold radial rhodonea rose symmetry"},
    "rope_braid":        {"category": "Mathematical", "desc": "Three strands braiding in 3D with depth sort"},
    "wave_function":     {"category": "Mathematical", "desc": "Quantum wave packets with interference"},
    "sierpinski":        {"category": "Mathematical", "desc": "IFS chaos game fractal — Sierpinski triangle with trail decay"},
    "plasma":            {"category": "Mathematical", "desc": "Demoscene plasma — sum of sine fields thresholded into braille"},
    # Premium (sdf_morph handled via _get_sdf_engine)
    "sdf_morph":         {"category": "Premium",      "desc": "Typographic SDF letter morphing ✦"},
}

# Phase-to-category routing for the phase-aware carousel.
PHASE_CATEGORIES: dict[str, list[str]] = {
    "thinking":  ["Organic"],
    "reasoning": ["Organic", "Mathematical"],
    "tool":      ["Mathematical"],
    "waiting":   ["Organic"],
    "error":     ["Classic"],
    "complete":  [],   # don't switch engine during fade-out
}
```

**Step 2.** Add exports to `anim_engines/__init__.py` (append below the existing `ANIMATION_LABELS` block):

```python
# ── Engine metadata and phase categories (leaf — no Textual dep) ─────────────
from .registry import ENGINE_META, PHASE_CATEGORIES  # noqa: F401
```

**Step 3.** Update `drawbraille_overlay.py`:

- Delete the `_ENGINE_META` dict literal (currently at approx. line 281, ending at the `}` before `_PHASE_UPDATE_SIGNALS`) and the `_PHASE_CATEGORIES` dict literal (currently at approx. line 325, ending at the blank line before `_PRESETS`). The exact line numbers will drift as edits accumulate; identify them by the `_ENGINE_META: dict[str, dict] = {` and `_PHASE_CATEGORIES: dict[str, list[str]] = {` assignments.
- Replace both with:

```python
from hermes_cli.tui.anim_engines import ENGINE_META as _ENGINE_META  # noqa: E402
from hermes_cli.tui.anim_engines import PHASE_CATEGORIES as _PHASE_CATEGORIES  # noqa: E402
```

**Step 4.** Update `anim_orchestrator.py`:

- Delete all 9 lazy `from hermes_cli.tui.drawbraille_overlay import ...` statements inside method bodies.
- Add one top-level import (after the existing `from hermes_cli.tui.anim_engines import ...` block):

```python
from hermes_cli.tui.anim_engines import ENGINE_META as _ENGINE_META
from hermes_cli.tui.anim_engines import PHASE_CATEGORIES as _PHASE_CATEGORIES
```

- The existing lazy `_ENGINES` imports in `anim_orchestrator.py` also reference `drawbraille_overlay`. Replace them with references to `anim_engines.ENGINES` via the same top-level import:

```python
from hermes_cli.tui.anim_engines import ENGINES as _ENGINES
```

  (This import may already be present from prior work; de-duplicate if so.)

### Behavior table

| Before | After |
|--------|-------|
| `anim_orchestrator.py` method body: `from drawbraille_overlay import _ENGINES` | Deleted; `_ENGINES` resolved from top-level `anim_engines` import |
| `drawbraille_overlay._ENGINE_META` — dict literal at line 281 | Alias: `from anim_engines import ENGINE_META as _ENGINE_META` |
| `drawbraille_overlay._PHASE_CATEGORIES` — dict literal at line 325 | Alias: `from anim_engines import PHASE_CATEGORIES as _PHASE_CATEGORIES` |
| 9 lazy imports across `anim_orchestrator.py` methods | 2–3 top-level imports at module load |

### Tests (5)

- `TestEngineRegistry::test_engine_meta_importable` — `from hermes_cli.tui.anim_engines.registry import ENGINE_META` succeeds; `ENGINE_META` is a dict; `"dna"` key present; `ENGINE_META["dna"]["category"] == "Classic"`.
- `TestEngineRegistry::test_phase_categories_importable` — `from hermes_cli.tui.anim_engines.registry import PHASE_CATEGORIES` succeeds; `PHASE_CATEGORIES` is a dict; `"thinking"` key present; `PHASE_CATEGORIES["thinking"] == ["Organic"]`.
- `TestEngineRegistry::test_drawbraille_aliases_registry` — import both `hermes_cli.tui.drawbraille_overlay` and `hermes_cli.tui.anim_engines.registry`; assert `drawbraille_overlay._ENGINE_META is registry.ENGINE_META` and `drawbraille_overlay._PHASE_CATEGORIES is registry.PHASE_CATEGORIES` (single-source identity).
- `TestEngineRegistry::test_orchestrator_no_lazy_overlay_import` — AST-scan `anim_orchestrator.py` source; collect all `ImportFrom` nodes whose `module` is `hermes_cli.tui.drawbraille_overlay` that appear inside any `FunctionDef` or `AsyncFunctionDef` body; assert the count is 0.
- `TestEngineRegistry::test_engines_key_set_stable` — `from hermes_cli.tui.anim_engines import ENGINES; from hermes_cli.tui.anim_engines.registry import ENGINE_META`; assert `set(ENGINE_META.keys()) - {"sdf_morph"} == set(ENGINES.keys())`; every engine in the `ENGINES` dict has a metadata entry. (`sdf_morph` is metadata-only — it has no entry in `ENGINES` because it is instantiated via `_get_sdf_engine`. `ENGINES` stays in `anim_engines/__init__.py`; `registry.py` holds only the metadata and phase-routing tables.)

---

## ARC-11 — Promote lazy `DensityTier` imports to top-level

### Problem

`DensityTier` is imported lazily inside function/method bodies at 21 sites across 11 files (inside `if TYPE_CHECKING` blocks or function bodies). The actual type lives in `tool_panel/layout_resolver.py`, which is a clean leaf — its only non-stdlib import is `from hermes_cli.tui.tool_payload import ResultKind`. No circular dependency exists that would justify any lazy import of `DensityTier`. `tool_panel/density.py` is already a 1-line re-export shim:

```python
from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, ...  # noqa: F401
```

The 21 lazy-import sites are:

| File | Lines (approx) | Count |
|------|----------------|-------|
| `write_file_block.py` | 220, 315 | 2 |
| `tool_panel/_child.py` | 75 | 1 |
| `execute_code_block.py` | 309, 382 | 2 |
| `tool_panel/_footer.py` | 171, 467, 485 | 3 |
| `tool_panel/_completion.py` | 338 | 1 |
| `tool_panel/_actions.py` | 71, 99, 124, 138, 875 | 5 |
| `body_renderers/_grammar.py` | 95 | 1 |
| `body_renderers/base.py` | 12 (TYPE_CHECKING block) | 1 |
| `body_renderers/__init__.py` | 73, 261 | 2 |
| `body_renderers/_frame.py` | 12 (TYPE_CHECKING block) | 1 |
| `tool_blocks/_header.py` | 348, 543 | 2 |

(Files that already have `DensityTier` at top-level — `services/tools.py:17`, `tool_blocks/_header.py:18`, `widgets/status_bar.py:40`, `sub_agent_panel.py:19` — are already correct and not in scope.)

### Fix

For each of the 21 lazy-import sites listed above:

1. Delete the function-body or `TYPE_CHECKING`-block lazy import line.
2. Add `from hermes_cli.tui.tool_panel.density import DensityTier` to the module-level imports at the top of the file (if not already present).

For files that have both a `TYPE_CHECKING` guard and function-body lazy imports (e.g. `body_renderers/base.py`, `body_renderers/_frame.py`): move the import out of the `if TYPE_CHECKING:` block entirely — it is a runtime type, not annotation-only.

No new file is needed. `density.py` remains the canonical import path (the re-export shim is intentional for callers that import from `tool_panel.density`).

### Behavior table

| Site type | Before | After |
|-----------|--------|-------|
| Function body | `from hermes_cli.tui.tool_panel.density import DensityTier` inside method | Deleted; resolved from module-level import |
| `TYPE_CHECKING` block | `from hermes_cli.tui.tool_panel.density import DensityTier` inside `if TYPE_CHECKING:` | Moved to unconditional top-level import |
| Already top-level (`services/tools.py`, etc.) | No change | No change |

### Tests (2)

- `TestDensityTierImport::test_density_tier_top_level_in_all_owners` — AST-scan the 11 affected files (`write_file_block.py`, `tool_panel/_child.py`, `execute_code_block.py`, `tool_panel/_footer.py`, `tool_panel/_completion.py`, `tool_panel/_actions.py`, `body_renderers/_grammar.py`, `body_renderers/base.py`, `body_renderers/__init__.py`, `body_renderers/_frame.py`, `tool_blocks/_header.py`); for each, assert zero `ImportFrom` nodes with `names` containing `DensityTier` inside any `FunctionDef` or `AsyncFunctionDef` body, and zero `ImportFrom` nodes with `DensityTier` inside an `If` node whose test is a `Name(id='TYPE_CHECKING')`. (Assertion: lazy-import count == 0 per file.)
- `TestDensityTierImport::test_density_tier_re_export_identity` — `from hermes_cli.tui.tool_panel.density import DensityTier as DT1; from hermes_cli.tui.tool_panel.layout_resolver import DensityTier as DT2; assert DT1 is DT2` — confirms the re-export shim passes through the same object.

---

## Implementation order

1. **ARC-3** first — creates `anim_engines/registry.py` and updates `drawbraille_overlay.py`/`anim_orchestrator.py`. No dependency on Part B.
2. **ARC-11** after — mechanical top-level promotion; no dependency on Part A, but keeping it second reduces merge noise.

---

## Test file layout

```python
# tests/tui/test_anim_engine_registry.py

class TestEngineRegistry:       # 5 tests — ARC-3: registry importability, identity, AST gate, key-set
class TestDensityTierImport:    # 2 tests — ARC-11: AST sweep, re-export identity
# Total: 7 tests
```

All tests use direct imports, `ast.parse`, and `sys.modules` inspection. No full app run required.

---

## Invariant gate

`tests/tui/test_invariants.py::TestILANIM2` (new gate — distinct from any existing ILANIM-1):

- AST-scan `anim_orchestrator.py`: assert zero `ImportFrom` nodes with `module` matching `hermes_cli.tui.drawbraille_overlay` inside any `FunctionDef`/`AsyncFunctionDef` body.
- AST-scan `drawbraille_overlay.py`: assert no top-level assignment of a name matching `_ENGINE_META` or `_PHASE_CATEGORIES` to a dict literal (confirms the move was not reverted).

---

## Risks

`drawbraille_overlay.py`'s `_ENGINE_META` dict was hand-edited in recent polish work. The registry move must copy the dict verbatim — the `test_engines_key_set_stable` test (`TestEngineRegistry`) will catch any key dropped during the copy. The `test_drawbraille_aliases_registry` identity test will catch any fork where both files define independent dicts.

---

## Acceptance

- 7 new tests pass.
- `TestILANIM2` invariant gate passes.
- `~/.cache/hermes/banner_data` cleared after landing.
