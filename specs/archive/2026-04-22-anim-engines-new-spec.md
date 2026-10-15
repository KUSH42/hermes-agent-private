# New Animation Engines + `/anim` Command Improvements — Spec

**Status:** IMPLEMENTED
**Priority:** P1  
**Depends on:** feat/textual-migration (implemented)  
**Goal:** Add 5 new animation engines (wireframe cube, Sierpinski, plasma, torus, matrix rain) and 3 `/anim` CLI improvements (preview duration, speed control, ambient control).

---

## Problem

The engine gallery has 21 entries but gaps in visual variety:
- No 3D wireframe geometry (rotating solid forms)
- No fractal / mathematical iteration engines
- No demoscene-style per-pixel effects
- No particle-rain aesthetic (relevant for `hacker` preset)

CLI limitations:
- Preview duration is hardcoded to 4s — too short to evaluate most engines
- FPS requires opening the config panel — no quick CLI adjustment
- Ambient engine can only be set from the config panel

---

## Goals

1. Five new engines register in `_ENGINES`, appear in gallery, rotate in carousel.
2. `WireframeCubeEngine` renders a visually correct rotating cube with depth-sorted edges.
3. `SierpinskiEngine` accumulates IFS chaos-game points across frames using `TrailCanvas`.
4. `PlasmaEngine` produces a continuously morphing sine-sum plasma pattern.
5. `Torus3DEngine` renders a depth-sorted wireframe torus with ring polylines.
6. `MatrixRainEngine` runs falling-column particles via `TrailCanvas` with trail decay.
7. `/anim <name> [seconds]` accepts optional preview duration (1–120s).
8. `/anim speed <fps>` sets overlay FPS (5–60) with persistence.
9. `/anim ambient <name>` sets the ambient engine with persistence.
10. `Ctrl+Shift+Arrow` cycles overlay through 9 named grid positions live (D1).
11. Left-button drag repositions overlay freely; release snaps to nearest anchor (D2).
12. `/anim color`, `/anim gradient`, `/anim hue`, `/anim size` commands work with persistence (D3/D4).
13. `hue_shift_speed` field visible and editable in `AnimConfigPanel` (D5).
14. All 51 new tests pass.

---

## Non-Goals

- No changes to gallery UI / AnimConfigPanel layout
- No new presets (existing `hacker` preset benefits from `matrix_rain` automatically via category)
- No `julia_set` or other per-pixel escape-time engines (deferred — need iteration budget)
- No changes to phase-aware carousel category mappings (new engines slot in automatically via `_ENGINE_META` category)

---

## Design

### Shared helper: `_bresenham_pts`

A1 (cube) and A4 (torus) both draw 3D wireframe edges as rasterised lines. No Bresenham utility currently exists in the codebase. Add to `anim_engines.py`:

```python
def _bresenham_pts(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Return integer pixel coords along segment (x0,y0)→(x1,y1) using Bresenham."""
    pts: list[tuple[int, int]] = []
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        pts.append((x, y))
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy
    return pts
```

Callers apply bounds-check per point (`if 0 <= px < w and 0 <= py < h`) and optionally `_depth_to_density`.

---

### A1 · `wireframe_cube` (Category: Classic)

**Visual:** rotating 3D wireframe cube projected orthographically, depth-sorted edges.  
**Engine key:** `wireframe_cube`  
**Label:** `"Wireframe Cube"`  
**Description:** `"Rotating 3D wireframe cube with depth-sorted edges"`

#### Implementation

```python
class WireframeCubeEngine(_BaseEngine):
    """Rotating 3D wireframe cube with depth-sorted edge rendering."""

    _VERTS: list[tuple[float, float, float]] = [
        (-1, -1, -1), ( 1, -1, -1), ( 1,  1, -1), (-1,  1, -1),  # back face
        (-1, -1,  1), ( 1, -1,  1), ( 1,  1,  1), (-1,  1,  1),  # front face
    ]
    _EDGES: list[tuple[int, int]] = [
        (0,1),(1,2),(2,3),(3,0),   # back face
        (4,5),(5,6),(6,7),(7,4),   # front face
        (0,4),(1,5),(2,6),(3,7),   # connecting edges
    ]

    def __init__(self) -> None:
        self._spin_brake: bool = False
        self._brake_factor: float = 1.0   # multiplied by _BRAKE_DECAY each frame when braking
        self._t_internal: float = 0.0     # local time accumulator respects brake

    _BRAKE_DECAY: float = 0.92   # per-frame factor while braking
    _BRAKE_FLOOR: float = 0.05   # reset when factor falls below this
```

**Rotation (per `next_frame`):**
```python
speed = (1.0 + params.heat * 2.0) * self._brake_factor
self._t_internal += params.dt * speed
t = self._t_internal
ry = t * 1.5   # Y-axis rotation angle
rx = t * 0.9   # X-axis rotation angle

# Apply braking
if self._spin_brake:
    self._brake_factor *= self._BRAKE_DECAY
    if self._brake_factor < self._BRAKE_FLOOR:
        self._spin_brake = False
        self._brake_factor = 1.0
```

**Per-vertex 3D rotation** (Y then X):
```python
# Rotate around Y
x2 =  vx * cos(ry) + vz * sin(ry)
z2 = -vx * sin(ry) + vz * cos(ry)
# Rotate around X
y3 =  vy * cos(rx) - z2 * sin(rx)
z3 =  vy * sin(rx) + z2 * cos(rx)
```
Use `math.sin/cos` directly — only 8 vertices × 2 rotations = 16 calls per frame; LUT overhead not worth it here.

**Projection:** orthographic. `scale = min(w, h) * 0.35`.
```python
sx = cx + int(x2 * scale)
sy = cy + int(y3 * scale * 0.5)  # 0.5 aspect correction: braille pixels are 2-wide × 4-tall
```

**Depth sort + render:**
```python
# Build projected coords and mean_z per edge
edge_data = []
for i, j in self._EDGES:
    mean_z = (proj[i][2] + proj[j][2]) / 2
    edge_data.append((mean_z, i, j))
edge_data.sort(key=lambda e: e[0])   # back-to-front

for mz, i, j in edge_data:
    for px, py in _bresenham_pts(screen[i][0], screen[i][1], screen[j][0], screen[j][1]):
        if 0 <= px < w and 0 <= py < h:
            if params.depth_cues:
                _depth_to_density(mz, canvas, px, py, w, h)
            else:
                canvas.set(px, py)
```

`mean_z` is constant across all pixels of one edge (correct for wireframe — edges are thin; per-vertex interpolation would be visually indistinguishable).

**`on_signal`:** `"complete"` → `self._spin_brake = True` (slows to a near-stop, then auto-resets via `_brake_factor`).

---

### A2 · `sierpinski` (Category: Mathematical)

**Visual:** Sierpinski triangle via IFS chaos game, accumulating points with `TrailCanvas` decay.  
**Engine key:** `sierpinski`  
**Label:** `"Sierpinski Triangle"`  
**Description:** `"IFS chaos game fractal — Sierpinski triangle with trail decay"`

#### Implementation

```python
class SierpinskiEngine(_BaseEngine):
    """Sierpinski triangle via iterated function system chaos game."""

    # Class-level constants — defined once; never recreated per frame.
    # Triangle IFS (symmetry < 4): Sierpinski triangle pointing up.
    _TRIANGLE_TRANSFORMS: tuple = (
        lambda x, y: (x * 0.5,        y * 0.5),
        lambda x, y: (x * 0.5 + 0.5,  y * 0.5),
        lambda x, y: (x * 0.5 + 0.25, y * 0.5 + 0.5),
    )
    # Square IFS (symmetry >= 4): Sierpinski carpet (default — AnimParams.symmetry=6).
    _SQUARE_TRANSFORMS: tuple = (
        lambda x, y: (x * 0.5,       y * 0.5),
        lambda x, y: (x * 0.5 + 0.5, y * 0.5),
        lambda x, y: (x * 0.5,       y * 0.5 + 0.5),
        lambda x, y: (x * 0.5 + 0.5, y * 0.5 + 0.5),
    )

    def __init__(self) -> None:
        self._x: float = 0.5
        self._y: float = 0.5
        self._trail = TrailCanvas(decay=0.7, threshold=0.25)
```

**Symmetry condition:** `use_square = params.symmetry >= 4`. `AnimParams.symmetry` defaults to `6`, so square IFS is the default (matches a Sierpinski carpet). Triangle IFS activates when `symmetry < 4` (e.g. `symmetry=3`).

**Per frame:**
```python
n_iters = 250 + int(params.heat * 300)
transforms = self._SQUARE_TRANSFORMS if use_square else self._TRIANGLE_TRANSFORMS
n_t = len(transforms)
for _ in range(n_iters):
    t_idx = random.randint(0, n_t - 1)
    self._x, self._y = transforms[t_idx](self._x, self._y)
    px = int(self._x * (w - 1))
    py = int((1.0 - self._y) * (h - 1))   # flip Y so triangle points up
    self._trail.set(px, py)
return self._trail.frame()  # frame() calls decay_all() then renders — no separate tick() needed
```

**`on_signal`:** `"complete"` → `self._trail._heat.clear()`, reset `self._x = self._y = 0.5`.

---

### A3 · `plasma` (Category: Mathematical)

**Visual:** classic 2D demoscene plasma — sum of displaced sine waves thresholded into braille.  
**Engine key:** `plasma`  
**Label:** `"Plasma"`  
**Description:** `"Demoscene plasma — sum of sine fields thresholded into braille"`

#### Implementation

```python
class PlasmaEngine(_BaseEngine):
    """Classic demoscene plasma using summed sine fields."""

    def __init__(self) -> None:
        self._t_offset: float = 0.0
```

**Per frame:**
```python
canvas = _make_canvas()
t = params.t + self._t_offset
ns = params.noise_scale   # default 1.0; controls spatial frequency
w_inv = 1.0 / max(w - 1, 1)
h_inv = 1.0 / max(h - 1, 1)
threshold = params.trail_decay * 0.5   # default trail_decay=0.0 → threshold=0 (half pixels render)

# Frame-constant hoists — computed once outside both loops
t_13    = t * 1.3
t_08    = t * 0.8
t_15    = t * 1.5
six_ns  = 6.0 * ns
four_ns = 4.0 * ns
eight_ns = 8.0 * ns
five_ns = 5.0 * ns

for yi in range(h):
    yf = yi * h_inv
    # Row-constant hoists — constant across all xi in this row
    y_sine2 = _lut_sin(yf * five_ns + t)   # entire 2nd sine term — saves W LUT calls per row
    yf_4ns  = yf * four_ns                  # partial of (xf+yf)*4ns in 3rd sine
    dy_sq   = (yf - 0.5) ** 2              # partial of radial r computation
    for xi in range(w):
        xf = xi * w_inv
        v  = _lut_sin(xf * six_ns + t_13)
        v += y_sine2
        v += _lut_sin(xf * four_ns + yf_4ns + t_08)
        # Radial term — math.sqrt stays (not in LUT)
        r = math.sqrt(max((xf - 0.5)**2 + dy_sq, 0))
        v += _lut_sin(r * eight_ns + t_15)
        if v > threshold:
            canvas.set(xi, yi)   # bounds are guaranteed: xi in [0,w), yi in [0,h)
return canvas.frame()
```

`v` ranges approximately [−4, +4]. With `threshold=0` roughly half the pixels render, giving a dense but open pattern. `trail_decay=1.0` → threshold=0.5 → only the densest peaks render (sparser, high-contrast).

**`on_signal`:** `"thinking"` → `self._t_offset += 0.5`; `"complete"` → `self._t_offset += 2.0`.

**Phase categories:** `plasma` is `Mathematical` → already included in `_PHASE_CATEGORIES["reasoning"]` via category membership. No change to `_PHASE_CATEGORIES` needed.

---

### A4 · `torus_3d` (Category: Classic)

**Visual:** rotating wireframe torus with depth-sorted latitude rings.  
**Engine key:** `torus_3d`  
**Label:** `"Torus 3D"`  
**Description:** `"Rotating wireframe torus with depth-sorted latitude rings"`

#### Implementation

```python
class Torus3DEngine(_BaseEngine):
    """Rotating wireframe torus with depth-sorted ring rendering."""

    N_U: int = 20    # latitude rings
    N_V: int = 36    # points per ring
    R: float = 0.6   # major radius
    r: float = 0.25  # minor radius (tube)

    # Precomputed angle LUTs — class-level, computed once at import time.
    # Cannot reference N_U/N_V by name in list comprehensions (class scope rule),
    # so use literals. If N_U/N_V ever change, update these too.
    _THETA_LUT: list = [u * (2.0 * math.pi / 20) for u in range(20)]  # N_U=20
    _PHI_LUT:   list = [v * (2.0 * math.pi / 36) for v in range(36)]  # N_V=36

    def __init__(self) -> None:
        self._rot_dir: float = 1.0       # +1 forward, -1 reverse
        self._reverse_frames: int = 0    # countdown to reset after on_signal("complete")
```

**Rotation:** Y-axis at `t * 1.2 * rot_dir`. X-axis static tilt at `π/6` (applied once after Y rotation). `speed = 1.0 + params.heat * 1.5`.

**Per-frame geometry:**
```python
# Module-level constants (add alongside _BRAKE_DECAY etc.):
# _TORUS_TILT_COS = math.cos(math.pi / 6)  # 0.8660
# _TORUS_TILT_SIN = math.sin(math.pi / 6)  # 0.5000

canvas = _make_canvas()
scale = min(w, h) * 0.4
cx, cy = w // 2, h // 2
speed = 1.0 + params.heat * 1.5

# Hoist frame-constant values outside all loops
rot_y = params.t * 1.2 * self._rot_dir * speed  # constant per frame, not per v
cos_ry = _lut_cos(rot_y)
sin_ry = _lut_sin(rot_y)

# Decrement reverse countdown (done once per frame, not per vertex)
if self._reverse_frames > 0:
    self._reverse_frames -= 1
    if self._reverse_frames == 0:
        self._rot_dir = 1.0

rings: list[tuple[list, float]] = []   # ([(sx,sy), ...], mean_z)
for u in range(self.N_U):
    theta = self._THETA_LUT[u]          # precomputed — no division per iteration
    cos_th = _lut_cos(theta)   # hoist: constant across all N_V iterations of this ring
    sin_th = _lut_sin(theta)
    ring_pts = []
    ring_z_sum = 0.0
    for v in range(self.N_V):
        phi = self._PHI_LUT[v]          # precomputed — no division per iteration
        # Torus surface point (unrotated)
        r_cos_phi = self.r * _lut_cos(phi)
        x0 = (self.R + r_cos_phi) * cos_th
        y0 = (self.R + r_cos_phi) * sin_th
        z0 =  self.r * _lut_sin(phi)
        # Apply Y rotation (frame-constant cos/sin hoisted above loop)
        x1 =  x0 * cos_ry + z0 * sin_ry
        z1 = -x0 * sin_ry + z0 * cos_ry
        # Apply static X tilt (π/6) using module-level constants
        y2 = y0 * _TORUS_TILT_COS - z1 * _TORUS_TILT_SIN
        z2 = y0 * _TORUS_TILT_SIN + z1 * _TORUS_TILT_COS
        sx = cx + int(x1 * scale)
        sy = cy + int(y2 * scale * 0.5)   # aspect correction
        ring_pts.append((sx, sy))
        ring_z_sum += z2
    rings.append((ring_pts, ring_z_sum / self.N_V))

# Sort back-to-front; draw each ring as connected polyline
rings.sort(key=lambda r: r[1])
for ring_pts, mean_z in rings:
    n = len(ring_pts)
    for k in range(n):
        x0, y0 = ring_pts[k]
        x1, y1 = ring_pts[(k + 1) % n]   # wrap to close ring
        for px, py in _bresenham_pts(x0, y0, x1, y1):
            if 0 <= px < w and 0 <= py < h:
                if params.depth_cues:
                    _depth_to_density(mean_z, canvas, px, py, w, h)
                else:
                    canvas.set(px, py)
```

**`on_signal`:** `"complete"` → `self._rot_dir = -1.0; self._reverse_frames = 10`. Countdown and reset happen in `next_frame` (shown in code above).

**`_TORUS_TILT_COS` / `_TORUS_TILT_SIN`:** module-level constants (`math.cos(math.pi/6)`, `math.sin(math.pi/6)`). Add to `anim_engines.py` alongside `_BOID_CELL_SIZE` etc.

**Performance:** N_U × N_V = 720 points + Bresenham for 720 ring edges. Inner V loop uses LUT. Expected ≤1ms per frame on overlay sizes ≤ 60×20 braille.

---

### A5 · `matrix_rain` (Category: Organic)

**Visual:** columns of falling braille particles with `TrailCanvas` decay.  
**Engine key:** `matrix_rain`  
**Label:** `"Matrix Rain"`  
**Description:** `"Falling particle columns with TrailCanvas decay"`

#### Implementation

```python
class MatrixRainEngine(_BaseEngine):
    """Digital rain — falling columns of particles with heat-map trail decay."""

    def __init__(self) -> None:
        self._columns: list[dict] = []
        self._trail = TrailCanvas(decay=0.82, threshold=0.2)
        self._initialised: bool = False
        self._complete_countdown: int = 0   # counts down 20 frames after "complete"
        self._error_surge_frames: int = 0   # counts down 22 frames (~1.5s at 15fps) after "error"
```

**Column state dict:** `{"x": int, "y": float, "speed": float, "intensity": float}`.

**Initialisation** (called on first frame with `self._initialised is False`, or when `_complete_countdown` reaches 0):
```python
speed_factor = 1.0 + params.heat * 3.0
n_cols = max(4, w // 6)
if params.particle_count > 60:
    n_cols = max(n_cols, params.particle_count // 6)
self._columns = [
    {
        "x": random.randint(0, max(w - 1, 0)),
        "y": random.uniform(-params.height, 0),
        "speed": random.uniform(1.5, 4.0) * speed_factor,
        "intensity": random.uniform(0.6, 1.0),
    }
    for _ in range(n_cols)
]
self._initialised = True
```

**Per frame:**
```python
speed_factor = 1.0 + params.heat * 3.0
if not self._initialised:
    # initialise columns (see init block above); sets self._initialised = True
if self._error_surge_frames > 0:
    self._error_surge_frames -= 1

for col in self._columns:
    effective_speed = 6.0 if self._error_surge_frames > 0 else col["speed"]
    col["y"] += effective_speed * params.dt * h
    yi = int(col["y"])
    x = col["x"]
    if 0 <= yi < h:
        self._trail.set(x, yi, col["intensity"])
    # Leading-edge glow: 2 pixels ahead at reduced intensity
    for offset in (1, 2):
        if 0 <= yi + offset < h:
            self._trail.set(x, yi + offset, col["intensity"] * 0.4)
    # Respawn when off-screen
    if col["y"] > h + 5:
        col["y"] = random.uniform(-h * 0.3, 0)
        col["x"] = random.randint(0, max(w - 1, 0))
        col["speed"] = random.uniform(1.5, 4.0) * speed_factor
        col["intensity"] = random.uniform(0.6, 1.0)

# complete_countdown: slow trail, then reinitialise
if self._complete_countdown > 0:
    self._complete_countdown -= 1
    if self._complete_countdown == 0:
        self._trail._heat.clear()
        self._initialised = False   # triggers reinitialise next frame

return self._trail.frame()   # frame() calls decay_all() then renders
```

**`on_signal`:**
- `"error"` → `self._error_surge_frames = 22` (~1.5s at 15fps)
- `"complete"` → `self._complete_countdown = 20` (allows 20 frames of natural decay before reinit)

**Phase categories:** `matrix_rain` is `Organic` → already in `_PHASE_CATEGORIES["thinking"]` and `"waiting"` via category membership. No change to `_PHASE_CATEGORIES` needed.

---

## Part B — `/anim` command improvements

### B1 · Optional preview duration

**Syntax:** `/anim <engine-name> [seconds]`  
Applies only to the fuzzy engine-name fallthrough branch (not to `config`, `on`, `off`, `toggle`, `list`, `sdf`, `preset`, `speed`, `ambient`).

```python
# After `matched` is resolved in the fuzzy branch:
try:
    preview_dur = float(args[1]) if len(args) > 1 else 4.0
    preview_dur = max(1.0, min(120.0, preview_dur))
except ValueError:
    preview_dur = 4.0
self.set_timer(preview_dur, _revert_engine)
```

`/anim sdf` uses `args[1:]` as text and is caught before fuzzy branch — no conflict.

---

### B2 · `/anim speed <fps>`

**Syntax:** `/anim speed <fps>`  
`fps` is a `reactive[int]` on `DrawilleOverlay` (not `_fps`). Must set via reactive assignment.

```python
if sub == "speed":
    try:
        fps = max(5, min(60, int(args[1])))
    except (IndexError, ValueError):
        self._flash_hint("Usage: /anim speed <5-60>", 2.0)  # type: ignore[attr-defined]
        return
    self._persist_anim_config({"fps": fps})  # type: ignore[attr-defined]
    try:
        ov = self.query_one(_DO)  # type: ignore[attr-defined]
        ov.fps = fps   # reactive — triggers watcher; NOT ov._fps
    except Exception:
        pass
    self._flash_hint(f"Animation FPS → {fps}", 2.0)  # type: ignore[attr-defined]
    return
```

---

### B3 · `/anim ambient <name>`

**Syntax:** `/anim ambient <engine-name>`

```python
if sub == "ambient":
    ambient_sub = args[1].lower() if len(args) > 1 else ""
    if not ambient_sub:
        self._flash_hint("Usage: /anim ambient <engine>", 2.0)  # type: ignore[attr-defined]
        return
    clean_a = "".join(c for c in ambient_sub if c.isalpha())
    matched_a = next((k for k in list(_ENGINES.keys()) if clean_a in k.replace("_", "")), None)
    if matched_a is None:
        self._flash_hint(f"⚠  Unknown engine: {ambient_sub}", 2.0)  # type: ignore[attr-defined]
        return
    self._persist_anim_config({"ambient_engine": matched_a, "ambient_enabled": True})  # type: ignore[attr-defined]
    try:
        ov = self.query_one(_DO)  # type: ignore[attr-defined]
        if ov._visibility_state == "ambient":   # check state on ov, not self
            ov._current_engine_instance = _ENGINES[matched_a]()
    except Exception:
        pass
    self._flash_hint(f"Ambient → {matched_a}", 2.0)  # type: ignore[attr-defined]
    return
```

---

## Part C — Registry + metadata additions

All five engines added to `drawille_overlay.py`:

**`_ENGINES`:**
```python
"wireframe_cube":  WireframeCubeEngine,
"sierpinski":      SierpinskiEngine,
"plasma":          PlasmaEngine,
"torus_3d":        Torus3DEngine,
"matrix_rain":     MatrixRainEngine,
```

**`ANIMATION_LABELS`:**
```python
"wireframe_cube":  "Wireframe Cube",
"sierpinski":      "Sierpinski Triangle",
"plasma":          "Plasma",
"torus_3d":        "Torus 3D",
"matrix_rain":     "Matrix Rain",
```

**`_ENGINE_META`:**
```python
"wireframe_cube":  {"category": "Classic",      "desc": "Rotating 3D wireframe cube with depth-sorted edges"},
"sierpinski":      {"category": "Mathematical", "desc": "IFS chaos game fractal — Sierpinski triangle with trail decay"},
"plasma":          {"category": "Mathematical", "desc": "Demoscene plasma — sum of sine fields thresholded into braille"},
"torus_3d":        {"category": "Classic",      "desc": "Rotating wireframe torus with depth-sorted latitude rings"},
"matrix_rain":     {"category": "Organic",      "desc": "Falling particle columns with TrailCanvas decay"},
```

**`_PHASE_CATEGORIES`:** no changes. New engines slot in automatically via category:
- `wireframe_cube`, `torus_3d` (Classic) → `error` phase
- `sierpinski`, `plasma` (Mathematical) → `tool`, `reasoning` phases
- `matrix_rain` (Organic) → `thinking`, `waiting` phases

**`ANIMATION_KEYS`:** derived from `list(_ENGINES.keys()) + ["sdf_morph"]` — auto-updated, no edit.

**`_app_constants.py`:** no changes — `/anim` already registered; `speed` and `ambient` subcommands handled inside existing `_handle_anim_command`.

---

## Design Decisions

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Bresenham as pts generator vs draw-to-canvas | `_bresenham_pts` returns `list[tuple]` | `_bresenham_draw(canvas, ...)` | A1 and A4 both need per-point `_depth_to_density`; a draw helper would need a `z` arg too, making it more complex than just returning points |
| Sierpinski default shape | Square IFS (`symmetry >= 4`) | Triangle always | `AnimParams.symmetry` defaults to 6; square IFS fills braille space better; triangle available at `symmetry=3` |
| `TrailCanvas.frame()` vs separate `decay_all()` | `frame()` only | `decay_all()` + `frame()` | `frame()` = `decay_all()` + `to_canvas().frame()` — calling both would double-decay each frame |
| `matrix_rain` phase category | Organic (thinking/waiting) | Add to `_PHASE_CATEGORIES["tool"]` | tool phase lists only `Mathematical` engines; adding Organic there affects all 6 organic engines; individual engine overrides are not supported by the carousel |
| `torus_3d` ring count | N_U=20, N_V=36 | N_U=30, N_V=60 | 720 points ≈ 0.5ms; 1800 points ≈ 1.5ms (tight for 15fps budget); 20×36 gives good visual fidelity at overlay sizes |
| Plasma row-constant hoist | Hoist `y_sine2`, `yf_4ns`, `dy_sq`, 7 frame-constant multiplications | Recompute per pixel | Saves ~W LUT lookups per row (25% reduction on 60×20 canvas); `(yf-0.5)**2` recomputation is pure waste |
| SierpinskiEngine transforms | Class-level `_TRIANGLE_TRANSFORMS` / `_SQUARE_TRANSFORMS` tuples | Lambdas defined inside `next_frame` | Avoids recreating 3–4 callables per frame; with n_iters up to 550 this would create 550+ new objects/frame |
| Torus angle precomputation | Class-level `_THETA_LUT` / `_PHI_LUT` | `theta = u * 2π / N_U` per iteration | Saves 720 floating-point divisions per frame at zero memory cost (20+36 floats) |

---

## Files Changed

*(Parts A–C only — see **Updated Files Changed** in Part D for complete list including D1–D5 additions.)*

| File | Change |
|---|---|
| `hermes_cli/tui/anim_engines.py` | Add `_bresenham_pts()` helper; add 5 engine classes |
| `hermes_cli/tui/drawille_overlay.py` | Add 5 entries to `_ENGINES`, `ANIMATION_LABELS`, `_ENGINE_META` |
| `hermes_cli/tui/_app_commands.py` | B1–B3: duration, speed, ambient branches |
| `tests/tui/test_anim_engines_new.py` | New file — 32 tests (Parts A–C) |

`_app_constants.py` — no change.

---

## State Changes

N/A — these engines add no shared reactive or state fields to `HermesApp` or `DrawilleOverlay`. All engine state is local to each engine instance.

---

## Capabilities Required

N/A — TUI-only change; no agent profile gating.

---

## Cost Impact

N/A — no LLM API calls involved.

---

## Determinism Impact

N/A — animation engines are intentionally non-deterministic (use `random`, `time`).

---

## Error Conditions

| Condition | Handling |
|---|---|
| `drawille` not installed | `_make_canvas()` and `TrailCanvas.__init__` both `import drawille` at call time; `ImportError` propagates to `DrawilleOverlay._tick` which catches all exceptions and disables the overlay |
| `w=0` or `h=0` from `AnimParams` | `_bresenham_pts` handles degenerate case (start == end → single point); divisor hoisting uses `max(w-1,1)` |
| `params.particle_count` very large | `n_cols = max(n_cols, particle_count // 6)` caps at `particle_count // 6` — no unbounded growth |
| `B2 /anim speed` with overlay not mounted | `query_one(_DO)` raises → caught by `except Exception: pass`; config persists anyway |

---

## Backward Compatibility

- All existing engines unchanged; existing presets unchanged.
- `/anim <name>` (no seconds arg) keeps 4s default → no behaviour change for existing usage.
- `_PHASE_CATEGORIES` unchanged → existing carousel behaviour unchanged.
- `_bresenham_pts` is a new helper with no existing callers — purely additive.

---

## Test Plan

All 32 tests in `tests/tui/test_anim_engines_new.py`. Run with:
```bash
python -m pytest tests/tui/test_anim_engines_new.py -x -q --override-ini="addopts="
```

### D1 · WireframeCubeEngine (5 tests)

| # | Test | Assertion |
|---|---|---|
| 1 | `next_frame` returns non-empty string | `len(result) > 0` |
| 2 | All 8 projected vertices in-bounds at `w=40, h=20` | no exception |
| 3 | `on_signal("complete")` sets `_spin_brake = True` | `engine._spin_brake is True` |
| 4 | Frame at `heat=2.0` differs from `heat=0.0` at same `t` | frames differ |
| 5 | `w=4, h=4` (tiny canvas) produces no exception | no exception; result is string |

### D2 · SierpinskiEngine (4 tests)

| # | Test | Assertion |
|---|---|---|
| 6 | Non-empty after 5 frames | result non-empty on 5th call |
| 7 | All heat-map keys in-bounds | `all(0 <= x < w and 0 <= y < h for x, y in engine._trail._heat)` |
| 8 | `on_signal("complete")` resets trail | `engine._trail._heat == {}` after signal |
| 9 | `symmetry=3` (triangle IFS) runs without error | no exception |

### D3 · PlasmaEngine (5 tests)

| # | Test | Assertion |
|---|---|---|
| 10 | Frame non-empty | `len(result) > 0` |
| 11 | `noise_scale=0.1` vs `noise_scale=2.0` → different frames | frames differ |
| 12 | `on_signal("thinking")` sets `_t_offset > 0` | `engine._t_offset > 0` |
| 13 | `on_signal("complete")` jump > `on_signal("thinking")` jump | `complete_delta > thinking_delta` |
| 14 | `trail_decay=1.0` threshold produces sparser result than `trail_decay=0.0` | fewer set pixels |

### D4 · Torus3DEngine (4 tests)

| # | Test | Assertion |
|---|---|---|
| 15 | Frame non-empty | `len(result) > 0` |
| 16 | `on_signal("complete")` sets `_rot_dir = -1.0` and `_reverse_frames = 10` | both set correctly |
| 17 | `depth_cues=False` runs without error | no exception |
| 18 | `heat=2.0` frame differs from `heat=0.0` at same `t` | frames differ |

### D5 · MatrixRainEngine (5 tests)

| # | Test | Assertion |
|---|---|---|
| 19 | Columns initialised on first frame | `len(engine._columns) > 0` |
| 20 | Frame non-empty after 3 ticks | non-empty |
| 21 | `on_signal("error")` sets `_error_surge_frames = 22` | `engine._error_surge_frames == 22` |
| 22 | `heat=2.0` mean column speed > `heat=0.0` mean speed | mean speed higher |
| 23 | No column has `y > h + 20` after 100 ticks | `all(c["y"] <= h + 20 for c in engine._columns)` |

### D6 · `_bresenham_pts` helper (3 tests)

| # | Test | Assertion |
|---|---|---|
| 24 | Horizontal line includes all x in range | `len(pts) == abs(x1 - x0) + 1` |
| 25 | Diagonal line start/end present | `pts[0] == (x0, y0)` and `pts[-1] == (x1, y1)` |
| 26 | Degenerate (same point) returns single point | `pts == [(x0, y0)]` |

### D7 · Command improvements (6 tests)

| # | Test | Assertion |
|---|---|---|
| 27 | `/anim wave 12` → `set_timer(12.0, ...)` | mock `set_timer` called with first arg `12.0` |
| 28 | `/anim wave 200` → clamp to `set_timer(120.0, ...)` | first arg `120.0` |
| 29 | `/anim speed 30` → `_persist_anim_config({"fps": 30})` | mock called with `{"fps": 30}` |
| 30 | `/anim speed abc` → flash "Usage" | `_flash_hint` called with string containing "Usage" |
| 31 | `/anim ambient perlin` → `_persist_anim_config({"ambient_engine": "perlin_flow", ...})` | mock called with matching dict |
| 32 | `/anim ambient unknown` → flash "Unknown" | flash contains "Unknown" |

**Total: 32 tests** (added D6 Bresenham tests; D7 re-numbered from D6).

---

## Part D — Overlay Move/Resize + Color Controls

### Context

`DrawilleOverlay` already has:
- `position: reactive[str]` cycling 9 named anchors + 2 rail modes via `AnimConfigPanel`
- `gradient: reactive[bool]`, `color: reactive[str]`, `color_b: reactive[str]` — gradient already works through config panel
- `hue_shift_speed: reactive[float]` — exists as reactive, **missing from `AnimConfigPanel._build_fields`**
- `lerp_color`, `lerp_color_rgb`, `_parse_rgb` — all imported from `animation.py`

Part D adds: live keyboard position navigation, mouse drag, CLI color/hue/size commands, and the missing `hue_shift_speed` panel field.

---

### D1 — Arrow-key position cycling (live, no config panel needed)

**Key binding:** `Ctrl+Shift+Arrow` (Up/Down/Left/Right) while overlay is visible.  
`Alt+Up`/`Alt+Down` are already taken by browse-mode turn navigation (lines 382–389 of `_app_key_handler.py`). `Ctrl+Shift+Arrow` is unbound.  
Handled in `_app_key_handler.py` `on_key`, before browse-mode block. Guard: `ov.has_class("-visible")` and `not isinstance(self.screen, AnimConfigPanel)`.

**Position grid** (3×3 named anchors):
```
col=0           col=1             col=2
top-left        top-center        top-right      row=0
mid-left        center            mid-right      row=1
bottom-left     bottom-center     bottom-right   row=2
```

Module-level lookup in `drawille_overlay.py`:
```python
_POS_GRID: list[list[str]] = [
    ["top-left",    "top-center",    "top-right"],
    ["mid-left",    "center",        "mid-right"],
    ["bottom-left", "bottom-center", "bottom-right"],
]
_POS_TO_RC: dict[str, tuple[int, int]] = {
    name: (col, row)
    for row, rowlist in enumerate(_POS_GRID)
    for col, name in enumerate(rowlist)
}
```

**Key handler logic:**
```python
if key in ("ctrl+shift+up", "ctrl+shift+down", "ctrl+shift+left", "ctrl+shift+right"):
    try:
        ov = self.query_one(DrawilleOverlay)  # type: ignore[attr-defined]
        if not ov.has_class("-visible") or isinstance(self.screen, AnimConfigPanel):
            return
        col, row = _POS_TO_RC.get(ov.position, (1, 1))   # default center (1,1)
        if key == "ctrl+shift+right":  col = (col + 1) % 3
        elif key == "ctrl+shift+left": col = (col - 1) % 3
        elif key == "ctrl+shift+down": row = (row + 1) % 3
        elif key == "ctrl+shift+up":   row = (row - 1) % 3
        new_pos = _POS_GRID[row][col]
        ov.position = new_pos
        self._persist_anim_config({"position": new_pos})  # type: ignore[attr-defined]
        self._flash_hint(f"Overlay → {new_pos}", 1.5)     # type: ignore[attr-defined]
    except Exception:
        pass
    event.stop()
    return
```

Rail modes (`rail-right`, `rail-left`) are excluded from cycling — if current position is a rail, arrow keys start from `center` (col=1, row=1). Rail mode only accessible via config panel or `/anim preset`.

---

### D2 — Mouse drag-to-reposition

**Mechanism:** left-button drag on the overlay widget itself.  
`DrawilleOverlay` adds three mouse event handlers.

**New instance fields on `DrawilleOverlay.__init__`:**
```python
self._dragging: bool = False
self._drag_base_ox: int = 0   # tracked offset x, updated by _apply_layout
self._drag_base_oy: int = 0   # tracked offset y, updated by _apply_layout
self._drag_start_sx: int = 0  # screen x at drag start
self._drag_start_sy: int = 0  # screen y at drag start
```

**Add `_set_offset(ox, oy)` helper to `DrawilleOverlay`:**
```python
def _set_offset(self, ox: int, oy: int) -> None:
    """Set styles.offset and keep drag-base in sync."""
    self.styles.offset = (ox, oy)
    self._drag_base_ox = ox
    self._drag_base_oy = oy
```

Replace all 3 `self.styles.offset = ...` calls in `_apply_layout` with `self._set_offset(ox, oy)`:
- Fill branch: `self._set_offset(0, 0)` (replaces `self.styles.offset = (0, 0)`)
- Rail branch: `self._set_offset(max(0, ox), max(0, oy))`
- Main branch: `self._set_offset(max(0, ox), max(0, oy))`

This ensures `_drag_base_ox/oy` are always current regardless of which layout path fires.

**`on_mouse_down`:**
```python
def on_mouse_down(self, event: events.MouseDown) -> None:
    if event.button != 1:
        return
    self._dragging = True
    # _drag_base_ox/oy already current from _apply_layout
    self._drag_start_sx = event.screen_x
    self._drag_start_sy = event.screen_y
    try:
        self.app.capture_mouse(self)   # route all mouse events here until released
    except AttributeError:
        pass  # Textual version without capture_mouse — drag works within bounds only
    event.stop()
```

**`on_mouse_move`:**
```python
def on_mouse_move(self, event: events.MouseMove) -> None:
    if not self._dragging:
        return
    dx = event.screen_x - self._drag_start_sx
    dy = event.screen_y - self._drag_start_sy
    try:
        tw = self.app.size.width
        th = self.app.size.height
        w = self.size.width    # rendered int, not Scalar
        h = self.size.height   # rendered int, not Scalar
        margin = 1
        ox = max(margin, min(tw - w - margin, self._drag_base_ox + dx))
        oy = max(0, min(th - h - 2, self._drag_base_oy + dy))
        self.styles.offset = (ox, oy)
    except Exception:
        pass
    event.stop()
```

**`on_mouse_up`:**
```python
def on_mouse_up(self, event: events.MouseUp) -> None:
    if not self._dragging:
        return
    self._dragging = False
    try:
        self.app.release_mouse()
    except AttributeError:
        pass
    # Snap to nearest named anchor then persist via app
    try:
        tw, th = self.app.size.width, self.app.size.height
        w, h = self.size.width, self.size.height
        ox = self._drag_base_ox + (event.screen_x - self._drag_start_sx)
        oy = self._drag_base_oy + (event.screen_y - self._drag_start_sy)
        nearest = _nearest_anchor(ox, oy, w, h, tw, th)
        self.position = nearest
        self.app._persist_anim_config({"position": nearest})   # app owns persist
    except Exception:
        pass
    event.stop()
```

**`_nearest_anchor(ox, oy, w, h, tw, th) → str`** — module-level helper in `drawille_overlay.py`:
```python
def _nearest_anchor(ox: int, oy: int, w: int, h: int, tw: int, th: int) -> str:
    """Return the named position whose ideal offset is closest to (ox, oy)."""
    margin = 2
    top_safe = 1
    bottom_safe = 2
    positions = {
        "center":        ((tw - w) // 2,        (th - h) // 2),
        "top-right":     (tw - w - margin,       top_safe + margin),
        "bottom-right":  (tw - w - margin,       th - h - bottom_safe),
        "bottom-left":   (margin,                th - h - bottom_safe),
        "top-left":      (margin,                top_safe + margin),
        "top-center":    ((tw - w) // 2,         top_safe + margin),
        "bottom-center": ((tw - w) // 2,         th - h - bottom_safe),
        "mid-right":     (tw - w - margin,       (th - h) // 2),
        "mid-left":      (margin,                (th - h) // 2),
    }
    best = "center"
    best_d = float("inf")
    for name, (ix, iy) in positions.items():
        d = (ox - ix) ** 2 + (oy - iy) ** 2
        if d < best_d:
            best_d = d
            best = name
    return best
```

**`App.capture_mouse` / `App.release_mouse`:** both present in Textual 8.2.3 (confirmed). Wrapped in `try/except AttributeError` for forward-compat only.

---

### D3 — `/anim color`, `/anim gradient`, `/anim hue` commands

Add three new subcommand branches to `_handle_anim_command` in `_app_commands.py`, before the fuzzy engine fallthrough.

**`/anim color <hex>`:**
```python
if sub == "color":
    hex_val = args[1].lstrip("#").lower() if len(args) > 1 else ""
    if len(hex_val) != 6 or not all(c in "0123456789abcdef" for c in hex_val):
        self._flash_hint("Usage: /anim color <#rrggbb>", 2.0)
        return
    color = f"#{hex_val}"
    self._persist_anim_config({"color": color})
    try:
        ov = self.query_one(_DO)
        ov.color = color
    except Exception:
        pass
    self._flash_hint(f"Color → {color}", 2.0)
    return
```

**`/anim gradient [on|off|<color1> [color2]]`:**
```python
if sub == "gradient":
    sub2 = args[1].lower() if len(args) > 1 else ""
    if sub2 == "off":
        self._persist_anim_config({"gradient": False})
        try: self.query_one(_DO).gradient = False
        except Exception: pass
        self._flash_hint("Gradient off", 1.5)
        return
    def _validate_hex(raw: str) -> str | None:
        h = raw.lstrip("#").lower()
        return f"#{h}" if (len(h) == 6 and all(c in "0123456789abcdef" for c in h)) else None
    if sub2 in ("on", "") or sub2.startswith("#"):
        updates: dict = {"gradient": True}
        if sub2.startswith("#"):
            color1 = _validate_hex(sub2)
            if color1 is None:
                self._flash_hint("Color must be 6-char hex e.g. #ff0000", 2.0)
                return
            updates["color"] = color1
        if len(args) > 2 and args[2].startswith("#"):
            color2 = _validate_hex(args[2])
            if color2 is None:
                self._flash_hint("Color2 must be 6-char hex e.g. #0000ff", 2.0)
                return
            updates["color_secondary"] = color2
        self._persist_anim_config(updates)
        try:
            ov = self.query_one(_DO)
            ov.gradient = True
            if "color" in updates: ov.color = updates["color"]
            if "color_secondary" in updates: ov.color_b = updates["color_secondary"]
        except Exception: pass
        self._flash_hint("Gradient on", 1.5)
        return
    self._flash_hint("Usage: /anim gradient [on|off|#color1 #color2]", 2.5)
    return
```

**`/anim hue [<speed>|off]`:**
```python
if sub == "hue":
    val_str = args[1].lower() if len(args) > 1 else ""
    if val_str == "off" or val_str == "0":
        speed = 0.0
    else:
        try:
            speed = max(0.0, min(5.0, float(val_str or "0.3")))
        except ValueError:
            self._flash_hint("Usage: /anim hue <0-5 | off>", 2.0)
            return
    self._persist_anim_config({"hue_shift_speed": speed})
    try:
        self.query_one(_DO).hue_shift_speed = speed
    except Exception: pass
    label = "off" if speed == 0.0 else f"{speed:.2f}"
    self._flash_hint(f"Hue shift → {label}", 1.5)
    return
```

---

### D4 — `/anim size` command

Add before fuzzy fallthrough (same pattern as `speed`):

```python
if sub == "size":
    valid = ["small", "medium", "large", "fill"]
    sz = args[1].lower() if len(args) > 1 else ""
    if sz not in valid:
        self._flash_hint(f"Usage: /anim size {' | '.join(valid)}", 2.0)
        return
    self._persist_anim_config({"size": sz})
    try:
        ov = self.query_one(_DO)
        ov.size_name = sz
    except Exception: pass
    self._flash_hint(f"Size → {sz}", 1.5)
    return
```

Note: `DrawilleOverlayCfg.size` ↔ `DrawilleOverlay.size_name` (the reactive uses `size_name`; the config field is `size`). `_persist_anim_config({"size": sz})` is correct — the config stores `size`.

---

### D5 — `hue_shift_speed` field in `AnimConfigPanel`

`hue_shift_speed` is a reactive on `DrawilleOverlay` and a field on `DrawilleOverlayCfg`, but currently absent from `AnimConfigPanel._build_fields`. Add after `trail_decay`:

```python
_PanelField("hue_shift_speed", "Hue shift", "float", cfg.hue_shift_speed,
            min_val=0.0, max_val=2.0, step=0.05),
```

No new panel kind needed — `"float"` is already handled by `action_inc_value` / `action_dec_value`.

---

### D6 — Tests for Part D

New tests appended to `tests/tui/test_anim_engines_new.py`.

| # | Section | Test | Assertion |
|---|---|---|---|
| 33 | D1 | `ctrl+shift+right` from `center` → `mid-right` | `ov.position == "mid-right"` |
| 34 | D1 | `ctrl+shift+down` from `mid-right` → `bottom-right` | `ov.position == "bottom-right"` |
| 35 | D1 | wraps: `ctrl+shift+right` from `top-right` → `top-left` | `ov.position == "top-left"` |
| 36 | D1 | rail position falls back to center on first arrow | `ov.position` ∈ `_POS_TO_RC` |
| 37 | D1 | `_persist_anim_config` called with new position | mock called |
| 38 | D2 | `_nearest_anchor` returns `"top-right"` for ox near top-right corner | correct key |
| 39 | D2 | `on_mouse_down` sets `_dragging = True` | `ov._dragging is True` |
| 40 | D2 | `on_mouse_up` clears `_dragging` and sets `position` | `ov._dragging is False`; `ov.position` set |
| 41 | D3 | `/anim color #ff0000` → `ov.color == "#ff0000"` | reactive set |
| 42 | D3 | `/anim color badval` → flash "Usage" | flash called |
| 43 | D3 | `/anim gradient on` → `ov.gradient is True` | reactive set |
| 44 | D3 | `/anim gradient off` → `ov.gradient is False` | reactive set |
| 45 | D3 | `/anim gradient #ff0000 #0000ff` → color + color_b set | both reactives updated |
| 46 | D3 | `/anim gradient #badval` → flash hex error, gradient NOT toggled | flash called; `ov.gradient` unchanged |
| 47 | D3 | `/anim hue 0.5` → `ov.hue_shift_speed == 0.5` | reactive set |
| 48 | D3 | `/anim hue off` → `ov.hue_shift_speed == 0.0` | reactive set |
| 49 | D4 | `/anim size large` → `ov.size_name == "large"` | reactive set |
| 50 | D4 | `/anim size invalid` → flash "Usage" | flash called |
| 51 | D5 | `hue_shift_speed` field present in `AnimConfigPanel._fields` | `any(f.name == "hue_shift_speed" for f in panel._fields)` |

**Part D test count: 19 tests (33–51).**

---

## Updated Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/anim_engines.py` | Add `_bresenham_pts()` helper; 5 engine classes (Parts A) |
| `hermes_cli/tui/drawille_overlay.py` | 5 registry entries (Part C); `_POS_GRID`/`_POS_TO_RC`/`_nearest_anchor` (D1/D2); drag fields + mouse handlers on `DrawilleOverlay` (D2) |
| `hermes_cli/tui/_app_commands.py` | B1–B3 command handling; D3 `color`/`gradient`/`hue` branches; D4 `size` branch |
| `hermes_cli/tui/_app_key_handler.py` | `Ctrl+Shift+Arrow` handler for D1 |
| `tests/tui/test_anim_engines_new.py` | New file — 51 tests (32 original + 19 Part D) |

`_app_constants.py` — no change.

---

## Implementation Order

1. Add `_bresenham_pts` + 5 engine classes to `anim_engines.py` (Parts A)
2. Add registry/metadata entries to `drawille_overlay.py` (Part C)
3. Add `_POS_GRID`, `_POS_TO_RC`, `_nearest_anchor` to `drawille_overlay.py`; add drag fields + mouse handlers to `DrawilleOverlay` (D2)
4. Add `Ctrl+Shift+Arrow` handler to `_app_key_handler.py` (D1)
5. Add `speed`, `ambient`, `color`, `gradient`, `hue`, `size` branches + B1 duration to `_app_commands.py`
6. Add `hue_shift_speed` field to `AnimConfigPanel._build_fields` (D5)
7. Write all 51 tests in `tests/tui/test_anim_engines_new.py`
8. Run `python -m pytest tests/tui/test_anim_engines_new.py -x -q --override-ini="addopts="`

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Plasma `w×h` loop too slow for large overlays | Medium | Low (frame drops, not crash) | LUT + divisor hoisting already specified; overlay typical size ≤ 60×20 |
| Torus 720-edge Bresenham exceeds frame budget | Low | Low | N_U=20 chosen for speed; `_PHASE_CATEGORIES` doesn't force torus in high-FPS phases |
| `matrix_rain` column surge at `heat=3.0` floods TrailCanvas | Low | Low | `TrailCanvas.set` clamps intensity to 1.0; `decay_all` removes sub-threshold entries per frame |
| `_bresenham_pts` called with off-screen endpoints | High | None | Bounds check per point (`if 0 <= px < w`) applied by all callers |
| `App.capture_mouse` absent in old Textual build | Low | Low | Wrapped in `try/except AttributeError`; drag still works within widget bounds |
| Drag offset parse fails (`styles.offset.x.value`) | Medium | Low | Wrapped in `try/except Exception`; drag state cleared, no crash |
| `/anim color` rejects non-6-char hex | Intentional | None | Spec requires exactly 6-char lowercase hex; `/anim color #rgb` returns "Usage" flash |
