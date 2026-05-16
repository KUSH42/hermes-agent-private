"""Engine metadata and phase-category catalogue.

Leaf module — no Textual dependency. Safe to import anywhere.
ENGINES dict stays in anim_engines/__init__.py; this module holds
only the metadata and phase-routing tables that don't need engine classes.
"""
from __future__ import annotations

# Engines excluded from the carousel by key (not by category).
# _NON_CAROUSEL_ENGINES is the single source of truth for carousel exclusions;
# anim_orchestrator.init_carousel uses this set instead of the old "Premium"
# category check. SKN3-7: anim_orchestrator no longer needs `k != "sdf_morph"` guards.
# il-a1: static constant; immutable after import
_NON_CAROUSEL_ENGINES: frozenset[str] = frozenset({"sdf_morph"})

# _RAW_ENGINE_META keeps all entries (incl. sdf_morph) for documentation
# / metadata callers that need the full set.  ENGINE_META is the filtered view —
# only keys present in ENGINES.
# Written once at module load; never mutated at runtime.
# il-a1: static registry; immutable after import
_RAW_ENGINE_META: dict[str, dict] = {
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
    # Non-carousel engine (handled via _get_sdf_engine; excluded by _NON_CAROUSEL_ENGINES)
    "sdf_morph":         {"desc": "Typographic SDF letter morphing ✦"},
}


def get_engine_meta(key: str) -> dict | None:
    """Return metadata for *key* if both ENGINES has it and _RAW_ENGINE_META has metadata.

    SKN4-11: live view — always reflects current ENGINES state including
    post-import mutations (test fixtures, plugins).
    """
    from hermes_cli.tui.anim_engines import ENGINES
    if key not in ENGINES:
        return None
    return _RAW_ENGINE_META.get(key)


# SKN4-11: Live view for back-compat callers; computed on access, not at import.
# Post-import ENGINES mutations (plugins, test fixtures) are reflected automatically.
class _LiveEngineMeta(dict):
    """Minimal dict-like view backed by get_engine_meta() (computed on access)."""

    def __getitem__(self, key: str) -> dict:
        meta = get_engine_meta(key)
        if meta is None:
            raise KeyError(key)
        return dict(meta)  # SKN5-3: return copy to prevent mutation of internal state

    def get(self, key: str, default: object = None) -> object:  # type: ignore[override]
        meta = get_engine_meta(key)
        if meta is None:
            return default
        return dict(meta)  # SKN5-11: copy prevents callers mutating internal state

    def __contains__(self, key: object) -> bool:  # type: ignore[override]
        return get_engine_meta(str(key)) is not None

    def __iter__(self):  # type: ignore[override]
        from hermes_cli.tui.anim_engines import ENGINES
        return iter(k for k in _RAW_ENGINE_META if k in ENGINES)

    # SKN5-3: __len__ / __bool__ / __getitem__ / keys / values / items / get
    # must delegate to _RAW_ENGINE_META because _LiveEngineMeta inherits from
    # dict but stores NO data in the dict store — all entries live in
    # _RAW_ENGINE_META.  Without these overrides, dict.__len__ returns 0 and
    # `bool(ENGINE_META)` is False even when engines are registered.

    def __len__(self) -> int:  # type: ignore[override]
        from hermes_cli.tui.anim_engines import ENGINES
        return sum(1 for k in _RAW_ENGINE_META if k in ENGINES)

    def __bool__(self) -> bool:
        from hermes_cli.tui.anim_engines import ENGINES
        return any(k in ENGINES for k in _RAW_ENGINE_META)

    def keys(self):  # type: ignore[override]
        return list(self.__iter__())

    def values(self):  # type: ignore[override]
        return [get_engine_meta(k) for k in self.__iter__()]

    def items(self):  # type: ignore[override]
        return [(k, get_engine_meta(k)) for k in self.__iter__()]


ENGINE_META: dict[str, dict] = _LiveEngineMeta()

# Phase-to-category routing for the phase-aware carousel.
# il-a1: static phase routing table; immutable after import
PHASE_CATEGORIES: dict[str, list[str]] = {
    "thinking":  ["Organic"],
    "reasoning": ["Organic", "Mathematical"],
    "tool":      ["Mathematical"],
    "waiting":   ["Organic"],
    "error":     ["Classic"],
    "complete":  [],   # don't switch engine during fade-out
}
