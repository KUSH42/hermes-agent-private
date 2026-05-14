"""Engine metadata and phase-category catalogue.

Leaf module — no Textual dependency. Safe to import anywhere.
ENGINES dict stays in anim_engines/__init__.py; this module holds
only the metadata and phase-routing tables that don't need engine classes.
"""
from __future__ import annotations

# SKN3-7: _RAW_ENGINE_META keeps all entries (incl. sdf_morph) for documentation
# / metadata callers that need the full set.  ENGINE_META is the filtered view —
# only keys present in ENGINES — so anim_orchestrator.pick_carousel_candidate
# doesn't need the `k != "sdf_morph"` defensive guard.
# Written once at module load; never mutated at runtime.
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
    # Premium (sdf_morph handled via _get_sdf_engine)
    "sdf_morph":         {"category": "Premium",      "desc": "Typographic SDF letter morphing ✦"},
}


def _filter_engine_meta() -> dict[str, dict]:
    from hermes_cli.tui.anim_engines import ENGINES
    return {k: v for k, v in _RAW_ENGINE_META.items() if k in ENGINES}


ENGINE_META: dict[str, dict] = _filter_engine_meta()

# Phase-to-category routing for the phase-aware carousel.
PHASE_CATEGORIES: dict[str, list[str]] = {
    "thinking":  ["Organic"],
    "reasoning": ["Organic", "Mathematical"],
    "tool":      ["Mathematical"],
    "waiting":   ["Organic"],
    "error":     ["Classic"],
    "complete":  [],   # don't switch engine during fade-out
}
