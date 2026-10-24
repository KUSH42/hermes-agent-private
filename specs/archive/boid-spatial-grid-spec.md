# FlockSwarmEngine — Spatial Grid Spec (H1)

**File:** `hermes_cli/tui/anim_engines.py`  
**Class:** `FlockSwarmEngine`  
**Problem:** O(n²) inner loop — every boid checks every other boid per frame  
**Fix:** Replace with a spatial hash grid — O(n) build + O(n × avg_cell_density) neighbor lookup

---

## Background — current inner loop

```python
for i, b in enumerate(self._boids):
    for j, other in enumerate(self._boids):   # ← O(n²)
        if i == j: continue
        dist = math.hypot(other[0]-b[0], other[1]-b[1])  # ← hypot per pair
        if dist < 8:  ...sep...
        if dist < 16: ...ali...
        if dist < 20: ...coh...
```

At `n=60` (default): 3,540 `math.hypot` calls per frame.  
At `n=100` (max): 9,900 `math.hypot` calls per frame.

The three steering radii are **8** (separation), **16** (alignment), **20** (cohesion). All three
are bounded by the cohesion radius — anything outside 20px is irrelevant to every rule.

---

## Grid design

### Cell size

`_BOID_CELL_SIZE = 20` — equal to the largest interaction radius (cohesion). A 3×3 grid search
centred on a boid's cell is guaranteed to cover all boids within 20px. Separation (r=8) and
alignment (r=16) are strict subsets, so the same 3×3 search serves all three rules.

### Grid type

`dict[tuple[int,int], list[int]]` — cell key `(col, row)` → list of boid indices. One dict
stored on the engine instance (`self._grid`) and cleared+rebuilt each frame to avoid per-frame
allocation of a new dict.

### Toroidal note

Current code does **not** compute toroidal-corrected distances in the inner loop — it uses raw
`dx = other[0] - b[0]`. A boid at x=0 and one at x=119 appear 119 px apart, not 1 px. This
spec preserves that behaviour. Do not add toroidal distance correction to the grid lookup.

### Expected gain (pair-check reduction)

Canvas size drives the cell count; larger canvases dilute boids more:

| Canvas (braille px) | Cells (÷20) | Avg boids/cell (n=60) | Avg grid neighbors | Reduction vs n-1=59 |
|---|---|---|---|---|
| 60×32 (small overlay) | 3×2 = 6 | 10.0 | ~44 | ~25% |
| 100×56 (medium overlay) | 5×3 = 15 | 4.0 | ~20 | ~66% |
| 160×96 (full-screen) | 8×5 = 40 | 1.5 | ~9 | ~85% |

**Overall frame-time gain** (neighbor loop is ~65% of `next_frame()` cost at n=60):
- Small overlay: ~15% total
- Medium overlay: ~43% total
- Full-screen: ~55% total
- n=100 (max): gains are 20–30% higher than n=60 in each case

---

## Implementation

### 1. Module-level constant

Add after the existing LUT declarations at the top of the engine section:

```python
_BOID_CELL_SIZE: int = 20  # spatial grid cell size = max boid interaction radius
```

### 2. `FlockSwarmEngine.__init__`

Add one attribute:

```python
self._grid: dict[tuple[int,int], list[int]] = {}
```

### 3. `FlockSwarmEngine.next_frame` — grid build

Insert immediately before the `for i, b in enumerate(self._boids):` steering loop (after the
attractor-move block, before scatter check):

```python
# Build spatial grid O(n) — reuse dict to avoid per-frame allocation.
# Uses distinct loop variables (gi, boid) to avoid shadowing the outer
# steering loop variables (i, b).
self._grid.clear()
for gi, boid in enumerate(self._boids):
    key = (int(boid[0] / _BOID_CELL_SIZE), int(boid[1] / _BOID_CELL_SIZE))
    cell = self._grid.get(key)
    if cell is None:
        self._grid[key] = [gi]
    else:
        cell.append(gi)
# Max cell index for a pixel in [0, w-1] is (w-1)//cell_size; +1 gives count.
_n_cols = max(1, (w - 1) // _BOID_CELL_SIZE + 1)
_n_rows = max(1, (h - 1) // _BOID_CELL_SIZE + 1)
# _n_cols/_n_rows are used by the steering loop below; compute once per frame.
```

### 4. `FlockSwarmEngine.next_frame` — replace inner loop

Replace only the inner `for j, other in enumerate(self._boids):` block (the neighbor
iteration — lines that compute `dist` and accumulate `sep_*`, `ali_*`, `coh_*`). The
steering-application code that follows (`if sep_n > 0: ...`, `if ali_n > 0: ...`,
`if coh_n > 0: ...`, attractor pull) is **unchanged** — it sits after the inner loop and stays
in place. Replace the inner loop with:

```python
bx_cell = int(b[0] / _BOID_CELL_SIZE)
by_cell = int(b[1] / _BOID_CELL_SIZE)
for _dc in (-1, 0, 1):
    for _dr in (-1, 0, 1):
        _nc = bx_cell + _dc
        _nr = by_cell + _dr
        if _nc < 0 or _nc >= _n_cols or _nr < 0 or _nr >= _n_rows:
            continue
        for j in self._grid.get((_nc, _nr), ()):
            if j == i:
                continue
            other = self._boids[j]
            dx = other[0] - b[0]
            dy = other[1] - b[1]
            dist = math.hypot(dx, dy)
            if dist < 8:
                sep_x -= dx / max(dist, 0.1)
                sep_y -= dy / max(dist, 0.1)
                sep_n += 1
            if dist < 16:
                ali_x += other[2]
                ali_y += other[3]
                ali_n += 1
            if dist < 20:
                coh_x += other[0]
                coh_y += other[1]
                coh_n += 1
```

Note: default `()` empty tuple avoids list allocation on missing cells.

### 5. `_init` — no changes

`_init` only sets up boid positions and velocities. Grid is built per-frame in `next_frame`.

### 6. `_scatter` path — no changes

The scatter branch (`if self._scatter: continue`) fires before any neighbor check and skips
grid lookup entirely. No changes needed there.

---

## Tests

New tests go in `tests/tui/test_drawille_perf.py` (extend the existing file).

```
test_flock_grid_built_after_next_frame     # _grid non-empty after next_frame()
test_flock_cell_size_covers_max_radius     # _BOID_CELL_SIZE >= 20
test_flock_no_self_in_neighbors           # boid i never appears in its own cell lookup
test_flock_smoke_small_canvas              # next_frame() on 20×10 returns non-empty str
test_flock_smoke_medium_canvas             # next_frame() on 100×56 returns non-empty str
test_flock_smoke_large_canvas              # next_frame() on 160×96 returns non-empty str
test_flock_scatter_path_unaffected         # scatter=True → next_frame() still returns str
test_flock_signals_still_apply             # each on_signal() variant followed by next_frame() OK
test_flock_grid_neighbor_count_bounded     # avg grid neighbors < n-1 (proves grid filters)
test_flock_grid_reuses_dict               # id(eng._grid) same across 3 consecutive next_frame() calls
```

10 new tests.

---

## Benchmark

Run `python scripts/bench_anim.py` before and after. The `FlockSwarmEngine` row shows the gain.

Add a `FlockSwarmEngine` entry to the table in the existing perf spec
(`/home/xush/.hermes/drawille-anim-perf-spec.md`) performance table — it was omitted from Phase
A+B since the engine wasn't touched then.

---

## Out of scope

- Toroidal distance correction — not in current code, not added here
- Variable cell size (e.g. tuned per canvas) — cell_size=20 is sufficient
- Per-boid neighbor caching across frames — boids move every frame, cache would be stale

---

## Implementation order

1. Add `_BOID_CELL_SIZE` constant
2. Add `self._grid` in `__init__`
3. Add grid-build block in `next_frame`
4. Replace inner neighbor loop
5. Write and run 10 tests
6. Run bench before/after, fill in the table
