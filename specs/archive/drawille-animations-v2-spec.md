# Drawille Animations v2 — Design Spec

**Author perspective:** Lead Pixar Character Designer / Technical Director  
**Status:** Draft 1 — 2026-04-18  
**Scope:** New animation engines, compositing system, trail persistence, adaptive
signals, config extensions, and AnimConfigPanel v2 for `drawille_overlay.py`.  
**Target file:** `hermes_cli/tui/drawille_overlay.py` (and new sibling modules).  
**Tests targeted:** ~28 new tests.

---

## 0. Diagnosis — what the current system lacks

The 8 existing engines are **mathematically correct but emotionally inert**. They
are loading spinners with elegant names. A Pixar short doesn't have a loading
spinner — it has a *character* doing something *for a reason*.

Specific deficiencies:

| Deficiency | Root cause |
|---|---|
| All frames are fully cleared before render | No temporal persistence — no sense of memory or weight |
| All geometry is binary (set / not-set) | Braille has 8 bits per cell — luminance encoding is wasted |
| Engines are isolated — no layering | Can't build complex scenes from simple primitives |
| Motion is uniform-speed | No ease-in/ease-out, no surprise, no rhythm |
| Nothing reacts to agent state | Animation ignores context it lives inside |
| Color is per-row gradient only | No radial, diagonal, or per-particle coloring |
| No physics | Gravity, spring, friction, Brownian motion — all absent |
| 3D projection is axis-aligned only | No camera tilt, no perspective, no depth cues |
| No organic noise | Perlin/simplex absent → motion feels mechanical |
| Transition between engines is instant | Cut, not dissolve — jarring |

---

## 1. Philosophical frame — "The Mind at Work"

Each animation should express a **emotional quality of thinking**:

- `neural_pulse` → focused, electric, purposeful
- `fluid_field` → exploratory, associative, drifting
- `lissajous_weave` → precise, mathematical, knotted
- `aurora_ribbon` → expansive, multi-threaded, majestic
- `mandala_bloom` → recursive, self-similar, meditative
- `flock_swarm` → emergent, social, parallel
- `conway_life` → unpredictable, alive, self-organizing
- `rope_braid` → interleaved, cooperative, 3-strand thinking
- `perlin_flow` → unconscious, associative, streaming
- `hyperspace` → deep zoom, tunneling toward an answer
- `wave_function` → superposition, uncertainty, collapse-on-answer
- `attractor` → chaotic but bounded, sensitive, strange-loop

These are *design intentions*. Users will feel them without naming them.

---

## 2. Core systems

### 2.1 `TrailCanvas` — temporal persistence

Current: every `next_frame` creates a new `Canvas()` → fully cleared.  
Proposal: `TrailCanvas` wraps `drawille.Canvas` and maintains a `float[W][H]`
**heat map** of pixel intensities. Each tick, pixels decay by a configurable
factor; new `set()` calls reinforce cells; render threshold determines visibility.

```
TrailCanvas:
    _heat: dict[tuple[int,int], float]   # (x, y) → intensity 0.0–1.0
    decay: float = 0.85                  # per-tick multiplier
    threshold: float = 0.3              # below this: pixel cleared

    def set(x, y, intensity=1.0):       # add/reinforce
    def decay_all():                    # multiply all by decay
    def to_canvas() -> Canvas:          # apply threshold → drawille Canvas
    def frame() -> str:                 # decay_all + to_canvas().frame()
```

**Config key:** `trail_decay: float` (0.0 = no trail, 0.95 = long ghost)  
**All new engines** receive a `TrailCanvas` if `trail_decay > 0`, else a
fresh standard `Canvas()` (backward-compatible with existing engines).

### 2.2 `AnimParams` additions

```python
@dataclass
class AnimParams:
    # ... existing fields ...
    heat: float = 0.0           # 0.0–1.0; driven by adaptive signal
    trail_decay: float = 0.0    # forwarded to TrailCanvas
    symmetry: int = 1           # N-fold radial symmetry (mandala engine)
    particle_count: int = 60    # particle engines
    noise_scale: float = 1.0    # Perlin spatial frequency multiplier
    depth_cues: bool = True     # z-depth → braille density encoding
    blend_mode: str = "overlay" # for CompositeEngine
```

### 2.3 Adaptive signal protocol

Engines that want to respond to agent state implement an optional hook.
**Do not define `AdaptiveEngine` as a Protocol** — detection is via `hasattr`,
same pattern as the existing `on_mount` hook on SDF engines.

```python
# Optional mixin — no Protocol, no isinstance check
# Engines declare on_signal; DrawilleOverlay detects with hasattr:
class _AdaptiveHook:
    def on_signal(self, signal: str, value: float) -> None: ...
```

Signal types (injected by `DrawilleOverlay`):
- `"thinking"` — LLM streaming active (value: chars-per-second / 80, clamped 0–1)
- `"tool"` — tool executing (value: 1.0)
- `"idle"` — no activity (value: 0.0)
- `"complete"` — turn ended (value: 1.0, triggers decay sequence)

`DrawilleOverlay` calls `on_signal` on each tick if current engine implements it.
`HermesApp` injects signals at existing hook points (watch_agent_running,
_on_tool_complete, streaming token counter).

### 2.4 `CompositeEngine` — layered rendering

```python
class CompositeEngine:
    layers: list[AnimEngine]
    blend_mode: str   # "additive" | "overlay" | "xor" | "dissolve"

    def next_frame(self, params: AnimParams) -> str:
        frames = [e.next_frame(params) for e in self.layers]
        return _blend_frames(frames, self.blend_mode, params.heat)
```

`_blend_frames(frames, mode, heat=0.0)`:
- `additive`: set any pixel set in *any* layer
- `overlay`: layers are ordered; lower layers show through unset pixels in upper
- `xor`: toggle pixels that appear in multiple layers (Moiré-friendly)
- `dissolve`: randomly choose which layer's pixel to show, weighted by `heat`
  (`heat=0.0` → equal weight; `heat=1.0` → upper layer dominates)

### 2.5 `CrossfadeEngine` — smooth engine transitions

```python
class CrossfadeEngine:
    engine_a: AnimEngine
    engine_b: AnimEngine
    progress: float = 0.0   # 0.0 = all A, 1.0 = all B
    speed: float = 0.04     # progress += speed per tick

    def next_frame(self, params: AnimParams) -> str:
        if self.progress >= 1.0:
            return self.engine_b.next_frame(params)
        fa = self.engine_a.next_frame(params)
        fb = self.engine_b.next_frame(params)
        self.progress = min(1.0, self.progress + self.speed)
        return _xfade_frames(fa, fb, self.progress)
```

`AnimConfigPanel` triggers a CrossfadeEngine when switching animation while
`DrawilleOverlay` is visible. Engine key becomes the *target* of the transition.

---

## 3. New animation engines (12)

### 3.1 `NeuralPulseEngine`

**Character:** Focused, electric, purposeful.  
**Visual:** A directed graph of ~20 nodes connected by edges. Each tick a node
"fires" — a pulse travels along edges with decaying intensity. Fired nodes
briefly glow (all surrounding pixels set). Firing cascades: neighbor nodes
accumulate charge; when charge > threshold they fire too.

**Params used:** `heat` (→ fire rate), `particle_count` (→ node count),
`trail_decay` (→ pulse tail length)

**Algorithm sketch:**
```
nodes = [rand_pos() for _ in range(particle_count)]
edges = knn_graph(nodes, k=3)
charge[i] = 0.0
fire_queue = []

tick():
    if rand() < 0.05 + heat * 0.3:
        fire_queue.append(rand_node())
    for node in fire_queue:
        # draw node glow
        for edge in edges[node]:
            # animate pulse along edge (t = edge.progress)
            charge[edge.target] += 0.4
    for i, c in enumerate(charge):
        if c > 1.0:
            fire_queue.append(i)
            charge[i] = 0.0
        charge[i] *= 0.8
```

**Adaptive:** `on_signal("thinking", v)` → increases simultaneous fire count.
`on_signal("complete", 1.0)` → triggers a full-graph cascade then rapid decay.

---

### 3.2 `FluidFieldEngine`

**Character:** Exploratory, associative, drifting.  
**Visual:** 80 particles following a time-varying 2D curl-noise velocity field.
Particles leave trails via `TrailCanvas`. The curl field is computed from
a 2D Perlin-like noise function using layered sine harmonics (no external
library needed):

```
noise2(x, y, t) = Σ_k sin(freq_k * x + phase_kx(t)) * cos(freq_k * y + phase_ky(t)) / k
curl_x(x, y, t) = ∂noise/∂y
curl_y(x, y, t) = -∂noise/∂x
```

Particles are born at random positions, die after max_age ticks (respawn
immediately), position wraps at canvas edges.

**Params used:** `noise_scale`, `trail_decay`, `particle_count`, `heat` (→ velocity magnitude)

**Adaptive:** Heat maps to velocity multiplier. High heat → turbulent, fast.
Low heat → slow laminar drift.

---

### 3.3 `LissajousWeaveEngine`

**Character:** Precise, mathematical, knotting and unknotting.  
**Visual:** 3+ Lissajous curves with slowly evolving ratio parameters.

```
x(t) = A * sin(a * t + δ)
y(t) = B * sin(b * t)
```

`a` and `b` drift continuously: `a = a0 + 0.1 * sin(T * 0.3)` where T is
wall-clock animation time. As a/b crosses rational values, the curve closes
into a Lissajous figure; between them it fills the space. Multiple curves
with different phases and slight frequency offsets create an evolving knot.

**Params used:** strand count = `symmetry`, `heat` (→ drift speed of a/b)

**Adaptive:** `on_signal("tool", 1.0)` → sudden jump in δ (phase) creates a
visible "click" — like a gear shifting. Then smooth drift resumes.

---

### 3.4 `AuroraRibbonEngine`

**Character:** Expansive, multi-threaded, majestic.  
**Visual:** 4–6 horizontal ribbons running the full canvas width. Each ribbon
is a multi-octave sine stack:

```
y(x) = base_y + Σ_oct A_oct * sin(freq_oct * x + phase_oct(t))
```

Octaves have different temporal evolution speeds, creating beating patterns.
Ribbons have variable thickness (±2 pixels of vertical extent) that also
oscillates. Adjacent ribbons interact: when they approach each other they
"repel" slightly (soft spring force on base_y).

**Params used:** `trail_decay` (ribbon persistence), strand count from `symmetry`

**Special:** This engine sets canvas cells in a density-encoded way using
`_braille_density_set(canvas, x, y, intensity)` — a helper that sets
surrounding cells proportional to intensity, giving a soft-edge look.

---

### 3.5 `MandalaBloomEngine`

**Character:** Recursive, self-similar, meditative.  
**Visual:** N-fold radial symmetry (N from `symmetry`, default 6). A single
generative curve is computed in one sector (angle 0 → 2π/N), then stamped
rotated copies fill the full circle. The generating curve is a rhodonea
(rose curve):

```
r(θ) = A * cos(k * θ + t * speed) + B * sin(θ * 2.3 + t * 0.7)
```

`k` drifts slowly. As k passes through integers, the number of petals changes
— the mandala "blooms" into a new form. Center region has a tight spiral.

**Adaptive:** Heat maps to bloom speed. `on_signal("complete", 1.0)` triggers
one full bloom-collapse cycle (k accelerates through 1 full integer crossing).

---

### 3.6 `FlockSwarmEngine`

**Character:** Emergent, social, parallel.  
**Visual:** 50 boids (from `particle_count`) running Reynolds flocking rules
in canvas space:
- Separation: steer away from too-close neighbors (radius 8px)
- Alignment: steer toward average heading of nearby boids (radius 16px)
- Cohesion: steer toward center of mass of nearby boids (radius 20px)
- Wraparound: edges are toroidal

Each boid renders as a single canvas pixel. With `trail_decay = 0.7` the
flock leaves beautiful ghost trails. Boids are occasionally perturbed by a
wandering "attractor" point that migrates slowly across the canvas.

**Adaptive:** Heat → max speed. Low heat: slow lazy gliding. High heat:
frantic dispersal and regrouping.

**Technical note:** O(N²) neighbor search is fine at N=50. If `particle_count`
> 150, bin the canvas into 8×8 cells for O(N) lookup.

---

### 3.7 `ConwayLifeEngine`

**Character:** Unpredictable, alive, self-organizing.  
**Visual:** Conway's Game of Life running in the braille canvas pixel space
(not character space). Canvas is W×H pixels; at 15fps one generation per
tick. Seeded with curated patterns: Gosper glider gun fires gliders that
interact with each other and with Methuselah patterns (R-pentomino, acorn).

To prevent stagnation: if live cell count drops below 5% of previous peak,
inject a new R-pentomino at a random position. If count > 80% of canvas,
apply a random culling pass.

**Adaptive:** `on_signal("idle", 0.0)` → slow to 1 generation per 3 ticks
(contemplative mode). `on_signal("tool", 1.0)` → run 2 generations per tick
(explosive speed).

**Special config:** `life_seed: str` — predefined pattern names:
`"gosper"`, `"acorn"`, `"puffer"`, `"random"`. Default: `"gosper"`.

---

### 3.8 `RopeBraidEngine`

**Character:** Interleaved, cooperative, multi-strand reasoning.  
**Visual:** 3 strands braiding around each other in proper 3D with depth
sorting and occlusion. Unlike existing DNA engine, strands actually *occlude*:
the front strand (highest Z) is drawn with full braille density; strands
behind are drawn with sparser braille characters (using half-filled cells
⠂⠄⠈).

Braid period `λ` changes slowly over time. At crossing points the braid
tightens (strands accelerate through the cross, decelerate after) using a
Bezier easing curve.

**Depth encoding:** `_depth_to_density(z: float, canvas, x, y)`:
```
z in [−1, 1] → density in [0.3, 1.0]
cells_to_set = round(density * 4)   # 4 braille dots per 2x2 block
```

**Adaptive:** Heat → strand twist rate. High heat → rapid, tight braid.
`on_signal("complete")` → strands gracefully unwind to parallel lines.

---

### 3.9 `PerlinFlowEngine`

**Character:** Unconscious, associative, streaming memory.  
**Visual:** A dense flow field where each pixel streams in the direction of
layered-sine noise (same curl-noise trick as FluidField but rendered as a
*field* visualization, not discrete particles). Every canvas cell that has
current ≥ threshold gets set.

```
field_val(x, y, t) = Σ_k sin(x * fk + t * sk) * cos(y * fk + t * sk * 0.7)
threshold = 0.4 + 0.3 * sin(t * 0.5)  # threshold drifts too
```

This creates organic, shifting regions of density — like ink gradually
spreading through paper, or a weather system viewed from above.

**TrailCanvas integration:** `decay = 0.9` by default. Old field regions
persist and slowly fade, giving a beautiful superposition of past and present
field states.

**Adaptive:** `noise_scale` maps to spatial frequency. Heat maps to
threshold oscillation frequency — higher heat means the density patches
flash faster.

---

### 3.10 `HyperspaceEngine`

**Character:** Deep zoom, tunneling toward an answer.  
**Visual:** Star field perspective projection. ~200 stars with 3D positions
`(x, y, z)` where Z is depth in [0, 1]. Each tick, Z decreases by
`speed = 0.01 + heat * 0.04` — stars approach the camera. When Z < 0.01
the star wraps to Z=1 at a random (x,y).

Stars are projected: `screen_x = cx + (x / z) * scale`. Near stars are
rendered with high-density braille clusters (4 pixels); far stars are single
pixels. At high heat, stars leave streak trails in the `TrailCanvas` (the
trail is drawn between current and previous screen position).

```
trail_len_px = int(heat * 12)
for step in range(trail_len_px):
    alpha = step / trail_len_px
    ix, iy = lerp(prev_sx, sx, alpha), lerp(prev_sy, sy, alpha)
    trail_canvas.set(ix, iy, intensity=(1.0 - alpha) * 0.6)
```

**Adaptive:** Heat → warp speed. `on_signal("complete", 1.0)` → all stars
instantly stream to screen edges (jump to warp) then respawn and drift back.

---

### 3.11 `WaveFunctionEngine`

**Character:** Superposition, uncertainty, collapse-on-answer.  
**Visual:** 1D quantum wave packet simulation in the vertical axis. The
probability amplitude `|ψ(x)|²` is displayed as a curve. The wave packet
is a Gaussian envelope times a carrier wave, evolving with dispersion:

```
ψ(x, t) = exp(−(x − x0(t))² / (2σ²)) * cos(k0 * x − ω * t)
```

Multiple packets (3) with slightly different `k0` values interfere.
When packets overlap, the display shows the superposition (constructive
interference creates bright peaks). The packets slowly drift and spread.

**Collapse event:** `on_signal("complete", 1.0)` triggers a "measurement":
one packet's position becomes definite — all other probability amplitudes
shrink rapidly while one spikes, holds for 0.5s, then the system re-initializes.
This is cinematically powerful at turn-end.

**Rendering:** Y-axis is the wave amplitude; X is position. Curve is rendered
as a filled area below the curve (every pixel between baseline and curve height
is set), giving a solid waveform visualization.

---

### 3.12 `StrangeAttractorEngine`

**Character:** Chaotic but bounded, sensitive, strange-loop thinking.  
**Visual:** A trajectory tracing through a strange attractor. Three choices
(config `attractor_type`):
- `"lorenz"` — Lorenz butterfly (projected onto XY plane)
- `"rossler"` — Rössler attractor (gentler, circular)  
- `"thomas"` — Thomas' cyclically symmetric (complex 3D topology)

The trajectory point is integrated at 5 sub-steps per frame (for stability)
using RK4. The canvas is NOT cleared — `TrailCanvas` with `decay=0.97` lets
the full attractor shape build up over ~3s, then gradually shifts as it evolves.

```
Lorenz:
    dx/dt = σ(y − x)         σ=10
    dy/dt = x(ρ − z) − y     ρ=28
    dz/dt = xy − βz          β=8/3
```

Scale and center the attractor to fill the canvas.

**Adaptive:** Heat → σ perturbation. High heat creates slight chaos
amplification — the trajectory traces new regions. The attractor's shape
shifts dramatically with small σ changes (sensitive dependence).

---

## 4. `DrawilleOverlayCfg` additions

```python
@dataclass
class DrawilleOverlayCfg:
    # ... existing fields ...

    # Compositing
    blend_mode: str = "overlay"        # overlay | additive | xor | dissolve
    layer_b: str = ""                  # second engine for CompositeEngine ("" = off)
    crossfade_speed: float = 0.04      # progress per tick during engine transition

    # Temporal trail
    trail_decay: float = 0.0           # 0=off, 0.7=medium, 0.95=long ghost

    # Adaptive
    adaptive: bool = False             # respond to agent signals
    adaptive_metric: str = "token_rate"  # token_rate | tool_count | turn_duration

    # Particle engines
    particle_count: int = 60           # FluidField, FlockSwarm, Hyperspace

    # Symmetry / structure
    symmetry: int = 6                  # MandalaBloom N-fold symmetry
    noise_scale: float = 1.0           # PerlinFlow / FluidField spatial frequency
    depth_cues: bool = True            # RopeBraid / Hyperspace density encoding
    attractor_type: str = "lorenz"     # StrangeAttractor variant
    life_seed: str = "gosper"          # ConwayLife seeding pattern

    # Easing
    ease_in: str = "sine"              # none | sine | cubic | elastic
    ease_out: str = "sine"

    # Carousel (also see §10)
    carousel: bool = False
    carousel_interval_s: float = 8.0
```

**`_overlay_config()` must be updated** to parse all new fields above from
`d.get(...)` with the defaults shown. Fields not present in user config fall
back to the dataclass defaults. Example:
```python
blend_mode=str(d.get("blend_mode", "overlay")),
layer_b=str(d.get("layer_b", "")),
crossfade_speed=float(d.get("crossfade_speed", 0.04)),
trail_decay=float(d.get("trail_decay", 0.0)),
adaptive=bool(d.get("adaptive", False)),
adaptive_metric=str(d.get("adaptive_metric", "token_rate")),
particle_count=int(d.get("particle_count", 60)),
symmetry=int(d.get("symmetry", 6)),
noise_scale=float(d.get("noise_scale", 1.0)),
depth_cues=bool(d.get("depth_cues", True)),
attractor_type=str(d.get("attractor_type", "lorenz")),
life_seed=str(d.get("life_seed", "gosper")),
ease_in=str(d.get("ease_in", "sine")),
ease_out=str(d.get("ease_out", "sine")),
carousel=bool(d.get("carousel", False)),
carousel_interval_s=float(d.get("carousel_interval_s", 8.0)),
```

`_fields_to_dict()` and `_current_panel_cfg()` in `AnimConfigPanel` must
likewise be extended to round-trip all v2 fields.

---

## 5. `AnimParams` additions

```python
@dataclass  
class AnimParams:
    # ... existing fields ...
    heat: float = 0.0
    trail_decay: float = 0.0
    symmetry: int = 1
    particle_count: int = 60
    noise_scale: float = 1.0
    depth_cues: bool = True
    blend_mode: str = "overlay"
    attractor_type: str = "lorenz"
    life_seed: str = "gosper"
```

**`on_mount` must pass v2 cfg fields to `AnimParams` constructor:**
```python
self._anim_params = AnimParams(
    width=w * 2, height=h * 4, dt=1 / 15,
    # ... existing sdf_* fields ...
    trail_decay=cfg.trail_decay,
    symmetry=cfg.symmetry,
    particle_count=cfg.particle_count,
    noise_scale=cfg.noise_scale,
    depth_cues=cfg.depth_cues,
    blend_mode=cfg.blend_mode,
    attractor_type=cfg.attractor_type,
    life_seed=cfg.life_seed,
)
```

**`show()` must also update `_anim_params` v2 fields** from cfg (same as it
currently does for `sdf_*` fields).

---

## 6. Helper utilities (new in `drawille_overlay.py` or sibling `drawille_utils.py`)

### 6.1 `_braille_density_set(canvas, x, y, intensity)`
Sets braille pixels in a 2×2 block around (x,y) proportional to intensity.
`intensity=1.0` → all 4 pixels. `intensity=0.5` → 2 pixels (checkerboard).
`intensity=0.25` → 1 pixel.

### 6.2 `_layer_frames(frame_a, frame_b, mode, heat=0.0)`
Merges two `canvas.frame()` strings pixel-by-pixel.

Braille characters occupy Unicode range U+2800–U+28FF. Each character encodes
up to 8 dots; the dot bit layout (per Unicode standard) is:
```
bit 0 → dot 1 (top-left)    bit 4 → dot 5
bit 1 → dot 2               bit 5 → dot 6
bit 2 → dot 3               bit 6 → dot 7
bit 3 → dot 4 (bottom-left) bit 7 → dot 8 (bottom-right)
```
`ord(ch) - 0x2800` gives the bitmask. Merge per character cell (same row/col
index in split lines), then reconstruct: `chr(0x2800 | merged_bits)`.

Blank cells (U+2800 or space) have bitmask 0. Non-braille characters (borders,
spaces from frame padding) are passed through from the upper layer unchanged.

### 6.3 `_easing(t, kind)`
`t ∈ [0,1]` → eased value.
- `"sine"` → `0.5 - cos(π*t) / 2`
- `"cubic"` → `t < 0.5 ? 4t³ : 1 - (-2t+2)³/2`
- `"elastic"` → `pow(2, -10t) * sin((t*10 - 0.75) * 2π/3) + 1`

### 6.4 `TrailCanvas` (separate class, described in §2.1)

### 6.5 `_make_trail_canvas(decay)` factory
Returns `TrailCanvas(decay)` if `decay > 0`, else standard `drawille.Canvas()`.
All new engines call this rather than `_make_canvas()` directly.

### 6.6 `_depth_to_density(z, canvas, x, y)`
Used by `RopeBraidEngine` for per-strand occlusion rendering.
```python
def _depth_to_density(z: float, canvas: object, x: int, y: int) -> None:
    """Set braille pixels at (x,y) proportional to z-depth.

    z in [-1, 1] where 1 = closest (full density), -1 = farthest (sparse).
    density = 0.3 + (z + 1) / 2 * 0.7  → [0.3, 1.0]
    cells_to_set = round(density * 4)   → [1, 4] dots in 2×2 block
    """
```
Out-of-bounds `(x, y)` silently ignored (same contract as `_braille_density_set`).

---

## 7. `AnimConfigPanel` v2 — new fields

```python
_PanelField("blend_mode",      "Blend",        "cycle",  cfg.blend_mode,
            choices=["overlay", "additive", "xor", "dissolve"]),
_PanelField("layer_b",         "Layer B",      "cycle",  cfg.layer_b,
            choices=[""] + ANIMATION_KEYS),
_PanelField("trail_decay",     "Trail",        "float",  cfg.trail_decay,   # new "float" kind
            min_val=0.0, max_val=0.98, step=0.05),
_PanelField("adaptive",        "Adaptive",     "toggle", cfg.adaptive),
_PanelField("particle_count",  "Particles",    "int",    cfg.particle_count,
            min_val=10, max_val=200),
_PanelField("symmetry",        "Symmetry",     "int",    cfg.symmetry,
            min_val=1, max_val=12),
_PanelField("attractor_type",  "Attractor",    "cycle",  cfg.attractor_type,
            choices=["lorenz", "rossler", "thomas"]),
_PanelField("life_seed",       "Life seed",    "cycle",  cfg.life_seed,
            choices=["gosper", "acorn", "puffer", "random"]),
_PanelField("depth_cues",      "Depth cues",   "toggle", cfg.depth_cues),
```

**`_PanelField` dataclass change:** Add `step: float = 0.05` field and widen
`min_val`/`max_val` types to `float` (currently `int`) to support float fields.
Also update kind type hint comment: `# "cycle" | "int" | "float" | "toggle" | "color"`.

```python
@dataclass
class _PanelField:
    name: str
    label: str
    kind: str               # "cycle" | "int" | "float" | "toggle" | "color"
    value: object
    choices: list | None = None
    min_val: float = 1
    max_val: float = 15
    step: float = 0.05      # used by "float" kind; ignored for other kinds
```

New `kind = "float"` behavior:
- Left/Right arrows adjust by `step`
- Clamped to `[min_val, max_val]`
- Displayed as `f"{value:.2f}"`

**`_push_to_overlay` update required:** Add mappings for all new v2 fields
(`blend_mode`, `layer_b`, `trail_decay`, `adaptive`, `particle_count`,
`symmetry`, `attractor_type`, `life_seed`, `depth_cues`) that map to
corresponding reactive attrs on `DrawilleOverlay`. The new reactive attrs
must also be declared on `DrawilleOverlay`:
```python
trail_decay:      reactive[float] = reactive(0.0)
adaptive:         reactive[bool]  = reactive(False)
particle_count:   reactive[int]   = reactive(60)
symmetry:         reactive[int]   = reactive(6)
blend_mode:       reactive[str]   = reactive("overlay")
layer_b:          reactive[str]   = reactive("")
attractor_type:   reactive[str]   = reactive("lorenz")
life_seed:        reactive[str]   = reactive("gosper")
depth_cues:       reactive[bool]  = reactive(True)
```
Watchers for `trail_decay`, `particle_count`, etc. update `_anim_params`
fields when changed.

**`action_cycle_left`/`action_cycle_right` update:** For "float" kind, treat
left/right as `action_dec_value`/`action_inc_value` by `step`. In `_cycle()`,
guard `if f.kind not in ("cycle",): return` (currently `f.kind != "cycle"`
already does this). In `action_dec_value`/`action_inc_value`, add float branch:
```python
elif f.kind == "float":
    f.value = round(max(f.min_val, min(f.max_val, float(f.value) - f.step)), 6)
```

**`layer_b` guard:** `sdf_morph` must NOT appear in `layer_b` choices — the
SDF engine has its own lazy instantiation path and cannot be composed.
Change `choices=[""] + ANIMATION_KEYS` to
`choices=[""] + [k for k in ANIMATION_KEYS if k != "sdf_morph"]`.

---

## 8. `ANIMATION_KEYS` and `ANIMATION_LABELS` updates

```python
ANIMATION_KEYS = [
    # existing
    "dna", "rotating", "classic", "morph", "vortex", "wave", "thick", "kaleidoscope",
    # new
    "neural_pulse", "fluid_field", "lissajous_weave", "aurora_ribbon",
    "mandala_bloom", "flock_swarm", "conway_life", "rope_braid",
    "perlin_flow", "hyperspace", "wave_function", "strange_attractor",
    # composite
    "sdf_morph",
]

ANIMATION_LABELS = {
    # existing (keep all current entries)
    "dna":           "DNA Double Helix",
    "rotating":      "Rotating 3D Helix",
    "classic":       "Classic Triple Wave",
    "morph":         "Morphing Helix",
    "vortex":        "Vortex Spiral",
    "wave":          "Wave Interference",
    "thick":         "Thick Pulse",
    "kaleidoscope":  "Kaleidoscope",
    "sdf_morph":     "SDF Letter Morph",
    # new
    "neural_pulse":      "Neural Pulse",
    "fluid_field":       "Fluid Field",
    "lissajous_weave":   "Lissajous Weave",
    "aurora_ribbon":     "Aurora Ribbon",
    "mandala_bloom":     "Mandala Bloom",
    "flock_swarm":       "Flock Swarm",
    "conway_life":       "Conway Life",
    "rope_braid":        "Rope Braid",
    "perlin_flow":       "Perlin Flow",
    "hyperspace":        "Hyperspace",
    "wave_function":     "Wave Function",
    "strange_attractor": "Strange Attractor",
}
```

---

## 9. Adaptive integration with `HermesApp`

`DrawilleOverlay` gains:
```python
_heat: float = 0.0
_heat_target: float = 0.0
_token_count_last: int = 0   # total tokens seen at last tick; delta → heat
```

`_token_count_last` is compared against a token counter incremented by
`HermesApp`'s streaming callback each time the overlay is visible.
`token_delta = current_count - self._token_count_last` is clamped and
normalized: `heat_target = min(1.0, token_delta / 80)`. Updated each tick.

`_tick()` updated:
```python
# Smooth heat toward target (exponential approach)
self._heat += (self._heat_target - self._heat) * 0.15
if self._anim_params is not None:
    self._anim_params.heat = self._heat

# Send signal to adaptive engines — use cached instance, not _ENGINES class ref
engine = self._current_engine_instance
if engine is not None and hasattr(engine, "on_signal"):
    if self.app.agent_running:
        engine.on_signal("thinking", self._heat)
    else:
        engine.on_signal("idle", 0.0)
```

`HermesApp` touch points:
- In streaming token callback: increment `overlay._token_count_last`-tracked counter;
  `overlay._heat_target = min(1.0, token_delta / 80)` (delta computed in `_tick`)
- In `_on_tool_complete`: `overlay._heat_target = 1.0` then
  `set_timer(1.0, lambda: setattr(overlay, '_heat_target', 0.3))`
- In `watch_agent_running(False)`: guard with
  `eng = overlay._current_engine_instance; if eng and hasattr(eng, 'on_signal'): eng.on_signal("complete", 1.0)`;
  then `overlay._heat_target = 0.0`

---

## 10. Engine auto-transition (carousel mode)

New `DrawilleOverlayCfg` field: `carousel: bool = False`, `carousel_interval_s: float = 8.0`.

When `carousel=True`, `DrawilleOverlay` uses a `CrossfadeEngine` that advances
to the next engine in `ANIMATION_KEYS` every `carousel_interval_s` seconds.
Useful for screensaver/showcase mode.

---

## 11. `_ENGINES` instantiation change

Current: singleton instances shared across all calls (no per-call state).  
New engines with internal state (boids positions, GoL grid, attractor trajectory,
particle positions) **must not** be singletons — they must be instantiated fresh
when selected.

Change: `_ENGINES` becomes a `dict[str, type[AnimEngine]]` (class references).
`DrawilleOverlay` instantiates via `_ENGINES[key]()` and caches the instance in
`_current_engine_instance: AnimEngine | None`. Rebuild on animation key change.

**Lifecycle contract for `_current_engine_instance`:**
```python
# In DrawilleOverlay:
_current_engine_instance: AnimEngine | None = None
_current_engine_key: str = ""

def _get_engine(self) -> AnimEngine:
    key = self.animation
    if key == "sdf_morph":
        return self._get_sdf_engine(self._anim_params)  # existing path
    if self._current_engine_instance is None or self._current_engine_key != key:
        cls = _ENGINES.get(key, _ENGINES["dna"])
        self._current_engine_instance = cls()
        self._current_engine_key = key
        if hasattr(self._current_engine_instance, "on_mount"):
            self._current_engine_instance.on_mount(self)
    return self._current_engine_instance
```

`_tick` calls `self._get_engine()` instead of `_ENGINES.get(self.animation)`.
`hide()` sets `_current_engine_instance = None` and `_current_engine_key = ""`.

Existing stateless engines all have zero-arg `__init__` implicitly — migration
is backward-safe. `_ENGINES["dna"]` changes from `DnaHelixEngine()` to
`DnaHelixEngine` (class ref only).

---

## 12. Test plan (~28 tests)

### `tests/tui/test_drawille_v2.py`

**TrailCanvas (6 tests)**
- `test_trail_canvas_decay` — cells decay each tick by factor
- `test_trail_canvas_set_reinforce` — set() on existing cell increases intensity
- `test_trail_canvas_threshold` — cells below threshold not rendered
- `test_trail_canvas_zero_decay_off` — decay=0 equivalent to fresh canvas
- `test_trail_canvas_frame_calls_decay` — frame() triggers decay_all()
- `test_trail_canvas_wraparound_set` — out-of-bounds set() silently ignored

**New engines — frame() returns str (6 tests)**
- `test_neural_pulse_engine_returns_str`
- `test_fluid_field_engine_returns_str`
- `test_aurora_ribbon_engine_returns_str`
- `test_mandala_bloom_engine_n_fold` — symmetry=4 renders symmetric frame
- `test_conway_life_engine_advances` — two ticks produce different frames
- `test_strange_attractor_lorenz` — 30 ticks don't crash, output non-empty

**Adaptive protocol (4 tests)**
- `test_neural_pulse_on_signal_thinking` — heat→fire rate increases
- `test_flock_swarm_on_signal_complete` — boids scatter on complete
- `test_wave_function_collapse_event` — on_signal("complete") triggers
- `test_strange_attractor_heat_sigma` — heat changes σ

**CompositeEngine (4 tests)**
- `test_composite_additive_union` — pixels in either frame appear in output
- `test_composite_xor_cancel` — pixel in both frames cancels
- `test_composite_two_engines` — uses two real engines
- `test_composite_overlay_order` — layer order respected

**CrossfadeEngine (3 tests)**
- `test_crossfade_starts_at_zero` — first frame is all engine_a
- `test_crossfade_reaches_one` — after enough ticks is all engine_b
- `test_crossfade_progress_clamps` — never exceeds 1.0

**AnimParams heat/trail (3 tests)**
- `test_anim_params_heat_field` — heat set/get
- `test_overlay_heat_smoothing` — _heat approaches _heat_target
- `test_braille_density_set_intensity` — _braille_density_set() sets correct count

**Config panel float kind (2 tests)**
- `test_panel_float_kind_inc` — left/right adjust by step
- `test_panel_float_kind_clamp` — never exceeds max_val

---

## 13. Implementation order

| Phase | Scope | Est. sessions |
|---|---|---|
| A | `TrailCanvas` + `_braille_density_set` + `_layer_frames` helpers; `_ENGINES` → class-ref change; `AnimParams` additions | 1 |
| B | 6 new stateful engines: `FlockSwarm`, `ConwayLife`, `StrangeAttractor`, `HyperspaceEngine`, `PerlinFlow`, `NeuralPulse` | 2 |
| C | 6 new mathematical engines: `FluidField`, `LissajousWeave`, `AuroraRibbon`, `MandalaBloom`, `RopeBraid`, `WaveFunction` | 2 |
| D | `CompositeEngine`, `CrossfadeEngine`, adaptive `on_signal` protocol wiring | 1 |
| E | `DrawilleOverlayCfg` expansion, `AnimConfigPanel` v2 float kind + new fields, carousel mode | 1 |
| F | `HermesApp` heat injection (streaming + tool + watch_agent_running hooks) | 0.5 |
| G | Tests (28 new) | 1 |

**Total: ~8.5 sessions.**

---

## 14. Constraints and gotchas

- **No Perlin library.** Use layered sine harmonics for noise. Avoid `numpy`.
  All math via stdlib `math`.
- **Frame budget.** Each engine must render in `< 8ms` at target FPS.
  `FlockSwarm` at N=200 with O(N²) may exceed this — enforce N ≤ 100 without
  grid optimization or document the performance trade-off.
- **ConwayLife canvas size.** Full canvas can be 140×88 = 12,320 pixels.
  Set-based representation (alive cells only) is O(alive) not O(total).
  Do NOT use a 2D array for the grid — use `frozenset` or `set` of `(x,y)`.
- **StrangeAttractor scale.** Lorenz attractor natural range: X ∈ [−25, 25],
  Y ∈ [−30, 30], Z ∈ [0, 50]. Compute bounds over first 200 init ticks, then
  normalize. Don't hardcode.
- **`_ENGINES` → class-ref migration.** Existing stateless engine classes need
  zero-arg `__init__` (they already have it implicitly). The migration is
  backward-safe.
- **Adaptive engine detection.** There is no `AdaptiveEngine` Protocol class —
  do not define one. Detect support via `hasattr(engine, 'on_signal')`, the same
  pattern used for the existing `on_mount` hook. Never use `isinstance` for this.
- **`TrailCanvas` thread safety.** `decay_all()` and `set()` may be called from
  `_tick()` on the event loop thread — this is safe (Textual is single-threaded
  on the event loop). No locking needed unless adaptive signal injection comes
  from a worker thread, in which case use `call_from_thread`.
