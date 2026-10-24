# Tool Call System — Truncation Bias + Slow Renderer Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** H7, H8 from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_truncation_bias_slow_renderer.py`
**Estimated tests:** 33

---

## Summary

`docs/concept.md` §Body truncation contract (line 408–423, H2 v3.4) declares
truncation strategy as a `BodyRenderer` ClassVar (`truncation_bias =
"head"|"tail"|"priority"|<callable>`) with KIND-specific defaults. Today no
renderer declares this; DEFAULT-tier clamping applies one implicit policy
across all kinds. Separately, concept §Failure modes (line 584, G4 v3.2)
specifies a slow-renderer fallback contract — 250ms placeholder, 2s hard
deadline, fall back to `RawTextRenderer`. Today `body_renderers/base.py:84`
has only a stale comment; no worker swap, no deadline, no placeholder. This
spec lands both contracts on the unified `BodyRenderer` ABC and wires the
panel-level dispatch.

---

## TB-1 — `truncation_bias` ClassVar on BodyRenderer

### Problem

`body_renderers/base.py` defines `BodyRenderer` ABC but no `truncation_bias`
attribute; subclasses make ad-hoc decisions or none at all. Concept's per-KIND
table:

| KIND   | Strategy        |
|--------|-----------------|
| diff   | `hunk-aware`    |
| table  | `head`          |
| log    | `tail` (default)|
| json   | `head`          |
| code   | `head`          |
| shell  | `tail`          |
| text   | `tail`          |
| search | `priority`      |
| empty  | `tail` (unused) |
| fallback | `tail`        |

### Fix

Declare ClassVar on the ABC + every concrete subclass.

```python
# body_renderers/base.py
class BodyRenderer(ABC):
    truncation_bias: ClassVar[Literal["head", "tail", "priority", "hunk-aware"]] = "tail"
    accepted_phases: ClassVar[frozenset[ToolCallState]] = ...

# body_renderers/json_renderer.py
class JsonRenderer(BodyRenderer):
    truncation_bias: ClassVar[str] = "head"
# code.py: "head"; shell.py: "tail"; log_renderer.py: "tail"; table_renderer.py: "head";
# diff.py: "hunk-aware"; search_renderer.py: "priority"
# empty.py: "tail" (unused — outputs one line, never reaches clamp)
# fallback.py: "tail"
```

The ABC declares `truncation_bias = "tail"` as its default. All concrete
renderers re-declare it explicitly (even when equal to the default) so the
meta-test can assert ownership with `"truncation_bias" in cls.__dict__`.
Abstract base classes (i.e., `BodyRenderer` itself) are excluded from the
meta-test — only classes registered in `REGISTRY` are checked.

Similarly, add a `kind_icon: ClassVar[str]` on `BodyRenderer` (used by
`_make_slow_placeholder` in TB-4):

```python
# body_renderers/base.py
class BodyRenderer(ABC):
    truncation_bias: ClassVar[Literal["head", "tail", "priority", "hunk-aware"]] = "tail"
    kind_icon: ClassVar[str] = "⬜"   # override per renderer with a representative glyph
```

Per-renderer `kind_icon` values (declare alongside `truncation_bias`):
`diff.py: "±"`, `json_renderer.py: "{}"`, `table_renderer.py: "⊞"`,
`log_renderer.py: "📋"`, `code.py: "<>"`, `search_renderer.py: "🔍"`,
`shell.py: "$"`, `text.py: "¶"`, `empty.py: "○"`, `fallback.py: "⬜"`.

The meta-test `test_each_renderer_declares_bias` should also check
`"kind_icon" in cls.__dict__` for every REGISTRY renderer.

### Tests (5)

- `test_each_renderer_declares_bias` — meta-test: walk REGISTRY, assert every concrete renderer has `"truncation_bias" in cls.__dict__` and `"kind_icon" in cls.__dict__`
- `test_bias_values_are_legal` — assert all declared biases are in the literal set `{"head","tail","priority","hunk-aware"}`
- `test_kind_icon_values_are_strings` — all `kind_icon` values are non-empty strings
- `test_diff_uses_hunk_aware` — DiffRenderer.truncation_bias == "hunk-aware"
- `test_search_uses_priority` — SearchRenderer.truncation_bias == "priority"

---

## TB-2 — `summary_line()` for COMPACT collapse

### Problem

Concept (line 423) — COMPACT collapses to a one-line summary derived by the
renderer. The concept prose uses `summary_line(payload)` to refer to the
renderer computing a summary from its stored payload, **not** a parameter.
Today panel-side collapse synthesizes its own summary from raw payload,
ignoring renderer-specific shape (a JSON summary should preview structural
keys; a diff summary should show `±N files, ±M lines`).

The method signature is `def summary_line(self) -> str:` — an instance method
that reads `self.payload`. There is no `payload` argument.

### Helper methods to be created alongside `summary_line()`

Each override requires a small private accessor. These must be implemented as
part of TB-2 (add to each renderer file):

```python
# body_renderers/base.py — shared default
def payload_row_count(self) -> int:
    """Line count of payload.output_raw, or 0 if empty."""
    return len((self.payload.output_raw or "").splitlines())

# body_renderers/diff.py — DiffRenderer
def _diff_stats(self) -> tuple[int, int, int]:
    """Return (file_count, additions, deletions) from parsed diff output.
    Calls the existing module-level _parse_file_stats(lines) function."""
    stats = _parse_file_stats((self.payload.output_raw or "").splitlines())
    files = len(stats)
    plus  = sum(s[1] for s in stats)
    minus = sum(s[2] for s in stats)
    return files, plus, minus

# body_renderers/json_renderer.py — JsonRenderer
def _json_top_keys(self) -> str:
    """Comma-joined top-level keys of the parsed JSON, max 4, e.g. 'name, ver'."""
    import json
    try:
        obj = json.loads(self.payload.output_raw or "{}")
        keys = list(obj.keys())[:4] if isinstance(obj, dict) else []
        return ", ".join(keys) if keys else "…"
    except Exception:
        return "…"

# body_renderers/table_renderer.py — TableRenderer
# Expose existing private attributes as methods:
def row_count(self) -> int: return getattr(self, "_row_count", 0)
def col_count(self) -> int: return getattr(self, "_col_count", 0)

# body_renderers/search_renderer.py — SearchRenderer
def hit_count(self) -> int: return getattr(self, "_hit_count", 0)

# body_renderers/log_renderer.py — LogRenderer
def last_log_line(self, maxlen: int = 60) -> str:
    """Last non-blank line of output, truncated to maxlen, or ''."""
    lines = [l for l in (self.payload.output_raw or "").splitlines() if l.strip()]
    return lines[-1][:maxlen] if lines else ""
```

### Fix

Add abstract-with-default method.

```python
# body_renderers/base.py
def summary_line(self) -> str:
    """One-line COMPACT summary. Override per kind for richer signal."""
    rows = self.payload_row_count()
    return f"({rows} rows)" if rows else "(no output)"

# diff.py override
def summary_line(self) -> str:
    files, plus, minus = self._diff_stats()
    return f"{files} file(s) · +{plus} −{minus}"

# json_renderer.py override
def summary_line(self) -> str:
    return f"{{ {self._json_top_keys()} }}"  # e.g. "{ name, version, deps }"

# table_renderer.py override
def summary_line(self) -> str:
    return f"{self.row_count()} rows × {self.col_count()} cols"

# search_renderer.py override
def summary_line(self) -> str:
    hits = self.hit_count()
    return f"{hits} hit(s)" if hits else "(no matches)"

# log_renderer.py override
def summary_line(self) -> str:
    last = self.last_log_line(maxlen=60)
    return f"… {last}" if last else "(no output)"
```

`tool_panel/_core.py::_render_compact_body()` calls
`renderer.summary_line()` instead of synthesizing locally.

**Prerequisite:** TB-1 must be merged first so `truncation_bias` ClassVar
exists; TB-2 tests may additionally subclass renderers and override
`truncation_bias`, so TB-1 declarations must be in place.

### Tests (5)

- `test_diff_summary_line` — payload with 2 files, 5 adds, 3 dels → `"2 file(s) · +5 −3"`
- `test_json_summary_line` — `{"name": ..., "ver": ...}` → `"{ name, ver }"`
- `test_table_summary_line` — 10×4 → `"10 rows × 4 cols"`
- `test_search_summary_line_zero_hits` — empty hits → `"(no matches)"`
- `test_default_summary_line` — fallback renderer, 0 rows → `"(no output)"`; non-zero → `"(N rows)"`

---

## TB-3 — Tail-bias DEFAULT clamp with `…N earlier` chip

### Problem

`tool_panel/layout_resolver.py::trim_tail_for_tier` exists but its bias is
implicit. Concept default is **tail-bias** at DEFAULT — keep last `clamp − 1`
rows, drop earlier content, surface `… N earlier` chip on the first visible
row. Renderers may opt out per `truncation_bias`.

### Fix

Move clamping into the renderer's `build_widget()` path and key it on
`truncation_bias`. The resolver outputs the *clamp limit* as a new
`clamp_rows: int | None` kwarg passed down from `BodyPane.apply_density()`.

**`build_widget` signature extension** (in `body_renderers/base.py`):

```python
def build_widget(
    self,
    density: "DensityTier | None" = None,
    clamp_rows: int | None = None,    # NEW: None = no clamp
) -> "Widget":
    """Default implementation: clamp rows (if clamp_rows set), wrap in CopyableRichLog."""
    from hermes_cli.tui.widgets import CopyableRichLog
    rl = CopyableRichLog(highlight=False, markup=True)   # markup=True for chips
    caption = self._user_forced_caption_renderable()
    if caption is not None:
        rl.write(caption)
    raw = self.build()
    if clamp_rows is not None:
        rows = (self.payload.output_raw or "").splitlines()
        clamped = self._apply_clamp(rows, clamp_rows)
        from rich.text import Text
        rl.write(Text("\n".join(clamped)))
    else:
        rl.write(raw)
    return rl
```

**Note:** `markup=True` enables Rich markup rendering so the `[muted]…[/muted]`
chip tags render correctly. Renderers that override `build_widget()` entirely
(e.g. `VirtualSearchList`) must call `self._apply_clamp()` themselves if they
want clamping.

`BodyPane._mount_body_with_deadline` passes `clamp_rows` from `_clamp_for_tier`:

```python
# BodyPane._mount_body_with_deadline
from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
clamp = _clamp_for_tier(tier)
widget = renderer.build_widget(density=tier, clamp_rows=clamp)
```

**Contract:** `_apply_clamp(rows, clamp)` receives the full list of output
lines (from `self.payload.output_raw.splitlines()`) and returns a new list
of strings with the chip prepended or appended using Rich console markup.
Chip strings (`[muted]…[/muted]`) render correctly when `CopyableRichLog`
has `markup=True`. Renderers returning plain-text widgets must strip the
markup before mounting.

```python
# body_renderers/base.py
def _apply_clamp(self, rows: list[str], clamp: int) -> list[str]:
    if len(rows) <= clamp:
        return rows
    bias = self.truncation_bias
    if bias == "tail":
        kept = rows[-(clamp - 1):]
        return [self._earlier_chip(len(rows) - len(kept))] + kept
    if bias == "head":
        kept = rows[: clamp - 1]
        return kept + [self._later_chip(len(rows) - len(kept))]
    if bias == "hunk-aware":
        return self._hunk_aware_clamp(rows, clamp)
    if bias == "priority":
        return self._priority_clamp(rows, clamp)
    return rows  # n/a (empty/binary)

def _earlier_chip(self, n: int) -> str:
    return f"[muted]…{n} earlier[/muted]"
def _later_chip(self, n: int) -> str:
    return f"[muted]…+{n} more[/muted]"

def _tail_clamp(self, rows: list[str], clamp: int) -> list[str]:
    """Pure tail-bias helper used by _hunk_aware_clamp fallback path.
    Extracted to avoid __func__ recursion from _apply_clamp."""
    kept = rows[-(clamp - 1):]
    return [self._earlier_chip(len(rows) - len(kept))] + kept

def _hunk_aware_clamp(self, rows: list[str], clamp: int) -> list[str]:
    """Keep complete hunks (lines starting with @@) without splitting.
    Scan hunks from the end; keep as many complete hunks as fit in
    clamp-1 rows. Prepend a chip showing elided hunk count.
    Chip format: "…+N hunks (+M lines)" where N = elided hunk count,
    M = elided line count."""
    hunk_starts = [i for i, r in enumerate(rows) if r.startswith("@@")]
    if not hunk_starts:
        # No hunk boundaries — fall back to tail without recursion
        return self._tail_clamp(rows, clamp)
    # Walk hunks from the end to fill budget
    kept_from = len(rows)
    for hi in reversed(hunk_starts):
        candidate = rows[hi:]
        if len(candidate) + 1 <= clamp:  # +1 for chip
            kept_from = hi
        else:
            break
    elided_rows = rows[:kept_from]
    elided_hunks = sum(1 for r in elided_rows if r.startswith("@@"))
    chip = f"[muted]…+{elided_hunks} hunks (+{len(elided_rows)} lines)[/muted]"
    return [chip] + rows[kept_from:]

def _priority_clamp(self, rows: list[str], clamp: int) -> list[str]:
    """Keep top-(clamp-1) rows ranked by hit relevance (highest score first).
    Scores come from self.payload metadata if available; otherwise fall back
    to positional ordering (first rows = highest score).
    Append a chip showing suppressed count.
    Chip format: "…+N hits"."""
    # SearchRenderer stores _hit_scores as list[float] parallel to output lines.
    # If missing, treat all scores as equal (preserve order).
    scores = getattr(self, "_hit_scores", None) or list(range(len(rows) - 1, -1, -1))
    keep_n = clamp - 1
    indexed = sorted(enumerate(rows), key=lambda x: scores[x[0]], reverse=True)
    kept_indexed = sorted(indexed[:keep_n], key=lambda x: x[0])  # restore line order
    kept = [r for _, r in kept_indexed]
    suppressed = len(rows) - keep_n
    chip = f"[muted]…+{suppressed} hits[/muted]"
    return kept + [chip]
```

### Behavior table

| Bias        | 30 rows, clamp=12 → kept rows              | Chip              | Output total |
|-------------|---------------------------------------------|-------------------|--------------|
| `tail`      | rows[19:30] (last 11) + chip on row 0       | `…19 earlier`    | 12 rows      |
| `head`      | rows[0:11] + chip on row 11                 | `…+19 more`      | 12 rows      |
| `hunk-aware`| complete hunks from end, no hunk split       | `…+N hunks (+M lines)` | ≤12 rows |
| `priority`  | top-11 by score in original line order      | `…+19 hits`      | 12 rows      |

### Tests (8)

- `test_tail_bias_30_to_12` — 30 rows + clamp=12 → 12 rows, chip first, last 11 = original tail
- `test_head_bias_30_to_12` — JSON 30 rows → 12 rows, chip last
- `test_priority_bias_search` — search payload → top-N by score, no middle elision
- `test_hunk_aware_diff_no_hunk_split` — diff with 5 hunks → no hunk split, chip = `…+N hunks (+M lines)`
- `test_clamp_below_threshold_no_chip` — 8 rows + clamp=12 → unchanged, no chip
- `test_chip_format_earlier` — 100 rows tail-bias → chip text = `"…89 earlier"` (not `"… 89 earlier"`)
- `test_renderer_bias_overrides_default` — JsonRenderer subclass with `truncation_bias = "tail"` honoured
- `test_compact_uses_summary_line_not_clamp` — COMPACT tier → `summary_line()` called, `_apply_clamp` not called

---

## TB-4 — Slow-renderer fallback (250ms placeholder + 2s hard kill)

### Problem

Concept §Failure modes (line 584):

> Renderer exceeds 250ms COMPLETING budget → soft deadline: panel mounts a
> placeholder widget (kind icon + "rendering…" + freeze-pulse glyph) at 250ms,
> schedules the slow render in a worker, swaps in result via
> `call_from_thread`. Hard deadline at 2s: cancel the worker, fall back to
> `RawTextRenderer`, log at `warning`.

Today `body_renderers/base.py:84` has comment-only ("Called in worker for
>200 lines"); `tool_panel/_core.py` mounts widgets synchronously.

### Fix

**Architecture:** The slow-render logic lives in `BodyPane` (defined in
`tool_panel/_footer.py`), not `ToolPanel`. `BodyPane` already owns
`self._renderer: BodyRenderer` and therefore `self._renderer.payload`.
`ToolPanel._apply_layout` delegates body mounting by calling a new
`BodyPane.apply_density(tier)` method.

**Imports to add to `tool_panel/_footer.py`:**

```python
import time
from textual import work
from textual.timer import Timer
from textual.widgets import Static
```

**State additions to `BodyPane.__init__`:**

```python
self._slow_worker_active: bool = False
self._hard_timer: Timer | None = None
self._last_tier: "DensityTier | None" = None
```

**`_apply_layout` delegation in `ToolPanel` (`tool_panel/_core.py`):**

```python
# Inside ToolPanel._apply_layout(), after setting tier CSS class:
if self._body_pane is not None:
    self._body_pane.apply_density(decision.tier)
```

The branching (TRACE suppress / COMPACT summary / DEFAULT+HERO deadline
mount) now lives inside `BodyPane.apply_density()`, keeping `_apply_layout`
unaware of renderer internals.

**Full `BodyPane` additions:**

```python
# tool_panel/_footer.py  (inside BodyPane class)

_SLOW_DEADLINE_S = 0.25
_HARD_DEADLINE_S = 2.0

def apply_density(self, tier: "DensityTier") -> None:
    """Public entry point called by ToolPanel._apply_layout().
    Routes to the correct body-mounting strategy based on tier."""
    from hermes_cli.tui.tool_panel.density import DensityTier
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    if self._renderer is None:
        return
    self._last_tier = tier
    clamp = _clamp_for_tier(tier)  # module-level helper added by TB-5
    if clamp == 0:
        self.query("*").remove()   # TRACE: suppress body entirely
        return
    if tier == DensityTier.COMPACT:
        self._render_compact_body()
        return
    self._mount_body_with_deadline(tier)

def _render_compact_body(self) -> None:
    """COMPACT: replace body with a one-line summary_line() static."""
    self.query("*").remove()
    self.mount(Static(self._renderer.summary_line(), classes="compact-summary"))

def _make_slow_placeholder(self, icon: str) -> Static:
    """Placeholder widget shown during slow render. CSS class 'slow-placeholder'
    is used by _swap_in_real_widget to find and remove it."""
    w = Static(f"{icon}  rendering…")
    w.add_class("slow-placeholder")
    return w

def _mount_body_with_deadline(self, tier: "DensityTier") -> None:
    """DEFAULT/HERO body mount with 250ms deadline check.
    Fast path (<250ms): mount directly.
    Over budget but first call: mount the completed widget directly.
    Slow-path worker used only on re-renders triggered by density changes."""
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    renderer = self._renderer
    clamp = _clamp_for_tier(tier)
    start = time.monotonic()
    try:
        widget = renderer.build_widget(density=tier, clamp_rows=clamp)
    except Exception:
        _log.exception("renderer %s raised; falling back", type(renderer).__name__)
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        widget = FallbackRenderer(renderer.payload).build_widget(density=tier, clamp_rows=clamp)
    elapsed = time.monotonic() - start
    self.query("*").remove()
    self.mount(widget)
    if elapsed > _SLOW_DEADLINE_S:
        _log.warning(
            "renderer %s exceeded %.0fms on first build; future re-renders will use worker path",
            type(renderer).__name__, elapsed * 1000,
        )

def _start_slow_render(self, tier: "DensityTier") -> None:
    """Worker path for density-change re-renders exceeding _SLOW_DEADLINE_S.
    Mounts a placeholder immediately, kicks background worker, sets hard timer."""
    renderer = self._renderer
    self.query("*").remove()
    self.mount(self._make_slow_placeholder(renderer.kind_icon))
    self._slow_worker_active = True
    self._render_in_worker(tier)
    self._hard_timer = self.set_timer(_HARD_DEADLINE_S, self._slow_kill)

def _slow_kill(self) -> None:
    """Hard-deadline callback: cancel worker group, mount fallback."""
    if not self._slow_worker_active:
        return
    self.app.workers.cancel_group(self, "slow-render")
    self._slow_worker_active = False
    _log.warning("renderer %s hard-deadline 2s exceeded; falling back",
                 type(self._renderer).__name__)
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    fallback = FallbackRenderer(self._renderer.payload).build_widget(
        density=self._last_tier, clamp_rows=_clamp_for_tier(self._last_tier)
    )
    self._swap_in_real_widget(fallback)

@work(thread=True, exclusive=True, group="slow-render")
def _render_in_worker(self, tier: "DensityTier") -> None:
    """Worker method (runs in background thread).
    exclusive=True: only one render in 'slow-render' group at a time.
    Import: from textual import work (used in preview_panel.py)."""
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    renderer = self._renderer
    clamp = _clamp_for_tier(tier)
    try:
        widget = renderer.build_widget(density=tier, clamp_rows=clamp)
    except Exception:
        _log.exception("worker render raised; falling back")
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        widget = FallbackRenderer(renderer.payload).build_widget(density=tier, clamp_rows=clamp)
    self._slow_worker_active = False
    self.app.call_from_thread(self._swap_in_real_widget, widget)

def _swap_in_real_widget(self, widget: "Widget") -> None:
    """Event-loop thread: remove placeholder and mount real widget.
    Guard: if _slow_kill already ran (_slow_worker_active=False), discard result —
    fallback is already mounted. Prevents double-mount race."""
    if not self._slow_worker_active:
        return
    if self._hard_timer:
        self._hard_timer.stop()
        self._hard_timer = None
    self._slow_worker_active = False
    self.query(".slow-placeholder").remove()
    self.mount(widget)
```

### Behavior table

| Scenario                                    | Outcome                                                          |
|---------------------------------------------|------------------------------------------------------------------|
| `build_widget()` returns in <250ms          | direct mount; no placeholder                                     |
| `build_widget()` in 250ms–2s (first call)   | widget mounted directly (already built); worker used on re-render |
| Worker build exceeds 2s (re-render path)    | placeholder stays; fallback mounted via `_slow_kill`; warning logged |
| `build_widget()` raises                     | fallback widget mounted inline; exception logged                 |
| Density change after slow-path re-render    | `_start_slow_render` re-entered; prior hard timer cancelled first |

### Tests (10)

These are the only tests in the suite that need a mounted DOM. All logic
lives on `BodyPane` (in `tool_panel/_footer.py`). Use `run_test` +
`pilot.pause(seconds)` to let timers fire. All others use fixture-only
patterns.

- `test_fast_render_under_250ms_no_placeholder` — `_mount_body_with_deadline` with fast mock renderer → no placeholder in BodyPane children, `_slow_worker_active` stays False
- `test_slow_render_worker_path_mounts_placeholder` — `_start_slow_render(tier)` with mock that sleeps 500ms → `.slow-placeholder` mounts immediately, then `_swap_in_real_widget` removes it and mounts real widget; `_slow_worker_active` False after swap
- `test_hard_deadline_cancels_at_2s` — mock `_render_in_worker` hangs > 2s → `app.workers.cancel_group("slow-render")` called, FallbackRenderer widget mounted, `_log.warning` called
- `test_renderer_raise_falls_back_immediate` — `build_widget()` raises ValueError → FallbackRenderer widget mounted, `_log.exception` called; BodyPane has exactly one child
- `test_density_change_after_slow_render_retries` — `_start_slow_render(DEFAULT)`; before completing, call `_start_slow_render(COMPACT)`. Assert: prior `.slow-placeholder` removed, new placeholder mounted, final result is COMPACT summary line. Mark `pytest.mark.slow`; defer to integration if pilot timer interaction is too complex.
- `test_placeholder_has_kind_icon` — `_make_slow_placeholder("±")` directly → returned Static renderable contains `"±"`
- `test_placeholder_has_rendering_caption` — `_make_slow_placeholder("±")` → Static renderable contains `"rendering…"` (Unicode ellipsis U+2026)
- `test_swap_in_uses_call_from_thread` — spy on `app.call_from_thread`; confirm it is invoked by `_render_in_worker` completion, not a direct `.mount()` from the worker thread
- `test_swap_in_discards_result_after_kill` — call `_slow_kill()` first (sets `_slow_worker_active=False`), then call `_swap_in_real_widget(widget)` → widget NOT mounted (guard fires)
- `test_fallback_after_2s_logs_warning` — `_slow_kill()` path → `_log.warning` message contains `type(renderer).__name__`

---

## TB-5 — Resolver outputs `clamp_rows`, not bias

### Problem

`layout_resolver.py` and `density.py` currently expose tier as a single value
without a row-budget. Renderer needs an explicit numeric clamp to apply its
bias to.

### Fix

Add `clamp_rows: int | None` to `LayoutDecision`.

**Field addition strategy:** `LayoutDecision` is `@dataclass(frozen=True)`.
Adding `clamp_rows: int | None = None` with a **default value** means
existing constructor calls (including the many test file call sites in
`test_streaming_legibility_rhythm.py`, `test_density_unification.py`, etc.)
continue to work without modification — they will produce `clamp_rows=None`
by default, which is safe (equivalent to no-clamp).

**Three production call sites must be updated explicitly to set the correct
value:**

| File | Line (approx) | Required change |
|------|--------------|-----------------|
| `layout_resolver.py` | `LayoutDecision(tier=..., ...)` | add `clamp_rows=_clamp_for_tier(tier)` |
| `body_renderers/base.py` | `LayoutDecision(tier=density, ...)` | add `clamp_rows=None` (explicit, initial) |
| `tool_panel/_core.py` | `LayoutDecision(tier=tier, ...)` | add `clamp_rows=_clamp_for_tier(tier)` |

Spec this as a default to avoid hard-failure at test instantiation sites:

```python
# layout_resolver.py — add near the top with other module constants:
_DEFAULT_BODY_CLAMP: int = 12   # max visible rows at DEFAULT tier

@dataclass(frozen=True)
class LayoutDecision:
    tier: DensityTier
    clamp_rows: int | None = None  # default None; code must set explicitly; None = no clamp; 0 = body suppressed
    drop_decisions: ...

def _clamp_for_tier(tier: DensityTier) -> int | None:
    """Module-level helper (not a classmethod) so BodyPane can import it
    without a circular LayoutDecision dependency."""
    return {
        DensityTier.HERO:    None,
        DensityTier.DEFAULT: _DEFAULT_BODY_CLAMP,
        DensityTier.COMPACT: None,  # COMPACT uses summary_line, not clamp
        DensityTier.TRACE:   0,
    }[tier]
```

When `clamp_rows == 0` (TRACE tier): body is suppressed entirely. This
check lives inside `BodyPane.apply_density()` (specced in TB-4), not in
`_apply_layout` directly. `_apply_layout` delegates to
`self._body_pane.apply_density(decision.tier)`; `apply_density` reads
`LayoutDecision._clamp_for_tier(tier)` to derive the numeric limit.

COMPACT tier gets `clamp_rows=None` because it uses `summary_line()` —
a distinct collapse path, not a numeric clamp.

### Tests (5)

- `test_decision_includes_clamp_rows` — LayoutDecision dataclass exposes `clamp_rows`
- `test_hero_clamp_none` — tier=HERO → clamp_rows is None
- `test_default_clamp_matches_threshold` — tier=DEFAULT → clamp_rows == `_DEFAULT_BODY_CLAMP` (== 12)
- `test_trace_clamp_zero` — tier=TRACE → clamp_rows == 0; panel skips body mount entirely (assert body_holder is empty)
- `test_renderer_receives_clamp_rows` — `BodyPane.apply_density(DensityTier.DEFAULT)` calls `_mount_body_with_deadline(tier=DensityTier.DEFAULT)`; mock renderer asserts `build_widget(density=DensityTier.DEFAULT, clamp_rows=12)` called (both kwargs must be present)

---

## Implementation order

1. **TB-1** — ClassVar declarations only; zero behaviour change; unblocks everything
2. **TB-5** — `clamp_rows` on `LayoutDecision`; update all 3 call sites atomically
3. **TB-2** — `summary_line()` defaults + per-kind overrides + helper accessors; depends on TB-1 registry stability
4. **TB-3** — `_apply_clamp` dispatch; depends on TB-1 (bias ClassVar) + TB-5 (clamp_rows) + TB-2 (COMPACT path calls `summary_line`)
5. **TB-4** — slow-renderer fallback; purely additive; biggest concurrency surface; safe to defer

```
TB-1 ──┬──────────────────┐
        │                  ▼
       TB-5           TB-2 (summary_line)
        │                  │
        └───────┬───────────┘
                ▼
              TB-3 (_apply_clamp)
                │
                ▼
              TB-4 (slow render worker)
```

---

## Test file layout

```python
# tests/tui/test_truncation_bias_slow_renderer.py

class TestTruncationBiasDeclared: ...     # 5 tests (TB-1)
class TestSummaryLine: ...                # 5 tests (TB-2)
class TestClampApplication: ...           # 8 tests (TB-3)
class TestSlowRendererFallback: ...       # 10 tests (TB-4)
class TestResolverClampRows: ...          # 5 tests (TB-5)
# Total: 33 tests
```

`TestSlowRendererFallback` is the only class needing a mounted DOM (uses
`run_test` + `pilot.pause(0.3)` to let the 250ms timer fire). Others use
fixture-only patterns.

---

## Concept.md updates

File: `hermes_cli/tui/docs/concept.md` (or `docs/concept.md` at repo root
if symlinked — confirm path before editing).

- **§Body truncation contract** (≈line 408–423): append note that
  `_apply_clamp()` lives on `BodyRenderer` (base.py) and the resolver
  publishes `clamp_rows` via `LayoutDecision` (not a bias string). Add
  reference to `_clamp_for_tier()` in `layout_resolver.py`.
- **§Failure modes** (≈line 584): replace stale comment with:
  "Implemented in `BodyPane.apply_density()` / `_mount_body_with_deadline()`
  / `_start_slow_render()` in `tool_panel/_footer.py`."
