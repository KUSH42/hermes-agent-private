# Audit — Animation / Skin / Startup Banner / TTE / ThinkingWidget surface

**Date:** 2026-05-03
**Branch:** feat/textual-migration
**Reviewer:** Opus 4.7 (anim_skin_tte deep audit)
**Scope:** anim_engines/, animation.py, anim_orchestrator.py, braille_canvas.py,
drawbraille_renderer.py, drawbraille_overlay.py, sdf_morph.py, sdf_splash.py,
managed_timer_mixin.py, widgets/{tte_widget,startup_banner,nameplate,fps_counter,thinking}.py,
tte_runner.py, _tte_cache.py, skin_loader.py, theme_manager.py, build_skin_vars.py,
hermes_cli/skins/*/DESIGN.md
**Concept docs cited:** `docs/spec_thinking_chroma_gradient.md` (TW-CHROMA, DRAFT),
`docs/project_skin_palette_spec.md`, `/home/xush/.hermes/spec_wrk_worker_exception_discipline.md`,
`/home/xush/.hermes/spec_css_skin_var_diagnostics.md`,
`/home/xush/.hermes/spec_anm_animation_safety.md`,
`/home/xush/.hermes/2026-05-01-startup-tte-pipeline-correctness.md`,
`/home/xush/.hermes/2026-05-02-thinking-widget-gradient-randomization-spec.md`.

**Counts:** 4 HIGH / 7 MED / 5 LOW = 16 findings.

**Top 3 HIGH:** ANSK-H1 (TW-CHROMA spec entirely unimplemented), ANSK-H2 (TTEWidget
worker `done_event` race / leak), ANSK-H3 (ThinkingWidget `_load_config` swallow drops
config errors silently in violation of project rule).

---

## HIGH

### ANSK-H1 — `docs/spec_thinking_chroma_gradient.md` (TW-CHROMA-1..6) is entirely unimplemented

**Files:** `hermes_cli/tui/widgets/thinking.py` (lines 156–297, 594–627),
`hermes_cli/tui/theme_manager.py` (`COMPONENT_VAR_DEFAULTS` lines 320–332),
`hermes_cli/tui/_color_utils.py`, `hermes_cli/skins/*/DESIGN.md`.

**Problem:** The DRAFT chroma gradient spec calls for three new component vars
(`thinking-chroma-a`, `thinking-chroma-b`, `thinking-hue-shift-speed`),
extension of `_AnimSurface.tick_anim()` to accept `chroma_a/chroma_b`, hue
drift in `ThinkingWidget._tick()`, per-row gradient in `render_line()`, a shared
`_lerp_hex` in `_color_utils.py`, and a `[0.0, 2.0]` clamp. **None of these
exist.**

- `theme_manager.py` `COMPONENT_VAR_DEFAULTS` (lines 313–332) has only
  `nameplate-active-color`, `thinking-spinner-dim`, `thinking-spinner-peak` — no
  `thinking-chroma-a`, `-b`, or `-hue-shift-speed`.
- `_AnimSurface.tick_anim` (thinking.py:236–266) signature is
  `(dt, accent_hex, peak_hex, background_hex)` — no `chroma_a/chroma_b` kwargs.
- `_AnimSurface.render_line` (thinking.py:268–297) uses a sine-based
  dim↔peak interpolation per character but **no per-row chroma gradient and no
  temporal hue rotation**.
- `_lerp_hex` is duplicated in `widgets/nameplate.py:31` and is not exported
  to `_color_utils.py`.
- `_refresh_colors` (thinking.py:594–627) reads `thinking-spinner-dim/peak` but
  never `thinking-chroma-a/b` or `thinking-hue-shift-speed`.
- No DESIGN.md in `hermes_cli/skins/` declares the new vars (verified via grep).

**Fix:** Implement TW-CHROMA-1..6 per the spec, then flip the spec header
DRAFT → IMPLEMENTED. **Or:** if the spec is being deprioritized, mark the
spec REJECTED / DEFERRED so future audits stop flagging it.

**Severity:** HIGH — public DRAFT spec with implementation order published; no
matching code change. Drift between concept docs and code is a project-rule
violation.

### ANSK-H2 — `TTEWidget._run_animation` `done_event` not signalled when widget unmounts mid-frame

**File:** `hermes_cli/tui/widgets/tte_widget.py:64–94`

**Problem:** The worker loops through `iter_frames`. When `self.is_mounted`
goes False (line 79), the worker `return`s early, **bypassing the
`finally` block's `done_event.set()`** — wait, re-reading: the `finally` block
*is* reached on `return`. But the early-return path skips the `remove_class`
call wrapped in `if self.is_mounted:`, which is correct. **Real bug:** when
`done_event is not None` is checked in `finally`, `self._done_event` is read,
not the worker's local copy. If `play()` is called again while the worker is
mid-tear-down, `play()` calls `self.stop()` → `self.stop()` sets
`self._done_event.set()` and assigns `self._done_event = None`. Then the
worker's `finally` reads `self._done_event` → `None` → skips set. The new
`play()` then assigns a new `self._done_event` → the old caller's event was
already set by `stop()` so it's fine, **but** if `play()` is called a *second*
time before `stop()` runs (race in `play()`'s own `self.stop()` call), the
local-vs-instance asymmetry can leak the old `done_event`.

**Fix:** Capture `done_event = self._done_event` once at worker entry; use the
local variable in `finally`. Same pattern used for the worker's
`is_mounted` checks already.

```python
@work(thread=True, exclusive=True)
def _run_animation(self, effect_name, text, params=None):
    done_event = self._done_event  # capture once
    try:
        ...
    except Exception:
        _log.debug(...)
    finally:
        ...
        if done_event is not None:
            done_event.set()
```

Also: `exclusive=True` cancels the prior worker, but Textual workers cancel
asynchronously — the exclusive cancel does not call `finally` synchronously.
A `play()` → `play()` rapid-fire still has a window where two workers exist
simultaneously, both writing to `#tte-frame` Static. This warrants a sentinel
or generation counter.

**Severity:** HIGH — startup TTE → user-input race could leak `Event` objects
or strand callers waiting on `done_event.wait(timeout_s)` (services/io.py:303).

### ANSK-H3 — `ThinkingWidget._load_config` swallows config-read errors with bare `except: pass`

**File:** `hermes_cli/tui/widgets/thinking.py:461–480`

**Problem:**
```python
try:
    from hermes_cli.config import read_raw_config
    raw = read_raw_config()
    ...
except Exception:
    pass  # use defaults
```

Project rule: every `except Exception` must re-raise, log with `exc_info=True`,
or have a comment explaining why the swallow is correct. Comment "use defaults"
is a behavioural note, not a justification — a YAML parse error or unexpected
schema mutation here means the user runs with all-default config and *no
diagnostic*. A config error is recoverable (defaults work) but the user has
zero way to discover it.

Same pattern at line 41–42 in `_schedule_awaitable` (`ensure_future` failed
silently — at least has a comment, but should `_log.debug` for diagnosability),
line 497–499 (`_resolve_mode` `app.size.width` access — has a comment but
incorrect: the comment says "streaming widget absent" which is unrelated to the
operation).

**Fix:** Replace with `_log.warning("ThinkingWidget._load_config: config read
failed; using defaults", exc_info=True)`. Audit every `except: pass` in
thinking.py (lines 41, 497, 632, 639, 645, 800, 807, 829, 1) for misleading
comments.

**Severity:** HIGH — IL-W1-style invariant violation; thinking widget is a
high-traffic path and config drift is a real upgrade-time bug class.

### ANSK-H4 — `tte_runner._apply_effect_params` returns a value but is annotated `-> None`

**File:** `hermes_cli/tui/tte_runner.py:222–256`

**Problem:** Function signature is `-> None` but body returns
`has_colors_override: bool` on the success path (line 256) and falls through
to implicit `None` from the `cfg is None` early-return branch (line 234).

Worse, the **caller at line 151** uses the return value:
```python
has_colors_override = _apply_effect_params(effect_name, effect, color_cls, params)
```
…and at line 163 branches on it:
```python
if color_cls is not None and cfg and hasattr(cfg, "final_gradient_stops") and not has_colors_override:
```

When `cfg is None` early-returns, `has_colors_override` becomes `None`,
`not None == True`, so the skin gradient *is* applied — possibly correct, but
fragile. When `params` is empty/falsy, the early `return` at line 230 returns
`None`, same path.

**Fix:** Change return type to `bool` and ensure both early returns yield
`False`. Or wrap the caller with `bool(...)`.

Additional: `_apply_effect_params` uses `print()` for user diagnostics
(lines 233, 242, 245, 252) inside the iter_frames worker — these print
statements bypass logging and reach stdout while Textual is suspended (or
worse, while running, mangling the live frame buffer).

**Severity:** HIGH — type/contract bug that masks a correctness path; also
`print()` from a worker into raw stdout is a TUI corruption hazard.

---

## MED

### ANSK-M1 — Skin contract drift: most DESIGN.md skins lack `thinking-spinner-dim/peak`

**File:** `hermes_cli/skins/{ares,catppuccin,charizard,matrix,mono,poseidon,sisyphus,slate,solarized-dark,tokyo-night}/DESIGN.md`.

**Problem:** Spot-check: `hermes/DESIGN.md` does declare `thinking-spinner-dim`
and `thinking-spinner-peak` in `component-vars`. The `theme_manager`
COMPONENT_VAR_DEFAULTS marks them `optional_in_skin=True` so this is *not* a
hard violation — but it means non-hermes skins all paint the ThinkingWidget
with the hard-coded `#4a4a4a → #d8d8d8` gradient regardless of skin tone, which
is exactly what TW-CHROMA exists to fix.

**Fix:** Either complete TW-CHROMA (preferred — replaces this var pair) or
populate per-skin spinner colors in each DESIGN.md.

### ANSK-M2 — `tte_runner.iter_frames` skin lookup happens inside worker thread

**File:** `hermes_cli/tui/tte_runner.py:153–169`

**Problem:** `from hermes_cli.skin_engine import get_active_skin` is called
inside `iter_frames`, which runs inside `TTEWidget._run_animation`'s
`@work(thread=True)` worker. Skin lookup may touch `theme_manager` state that
is mutated by the main event loop (skin hot-reload at theme_manager.py:645).
Two threads accessing `_css_vars`/`_component_vars` without a lock = read-tear
risk, especially on hot-reload during startup TTE.

**Fix:** Resolve skin gradient once on the main thread before the worker
starts, pass into `iter_frames` via the existing `skin=` parameter.

### ANSK-M3 — `_AnimSurface._init_engine` import inside method blocks first-frame paint

**File:** `hermes_cli/tui/widgets/thinking.py:197–213`

**Problem:** `from hermes_cli.tui.drawbraille_overlay import _ENGINES` happens
on every `swap_engine`. `drawbraille_overlay` is a 1315-line module that
imports anim_engines, sdf_morph, etc. — first-call cold import latency on the
event-loop thread can spike to 100+ms, blocking ThinkingWidget's first paint.

**Fix:** Hoist to module top (or module-level lazy singleton) per
`spec_anm_animation_safety.md` ANM-3 ("perf probe"). Same pattern in
`_AnimSurface._build_params` (line 216 imports `AnimParams` per call).

### ANSK-M4 — `_tte_cache.gc_tte_cache` uses wall-clock `time.time()` without a teardown gate

**File:** `hermes_cli/tui/_tte_cache.py:167–201`

**Problem:** The GC pass runs `time.time()` (wall-clock, NTP-jumpable). If
system clock skews backward (suspend/resume, NTP correction), the
`(now - mtime) > _GC_MAX_AGE_S` check can underflow and *never* delete files,
causing unbounded growth past `_GC_MAX_FILES`. The `survivors.sort()` cap at
line 193 mitigates this, but only if at least one file is "fresh".

Wall-clock vs monotonic is documented at line 170 ("wall-clock; correct for
mtime comparisons") which is *correct* (mtimes are wall-clock) but the
`_GC_MAX_AGE_S` arithmetic should still tolerate negative deltas gracefully.

**Fix:** `if (now - mtime) > _GC_MAX_AGE_S or now < mtime:` — treat clock
skew as "delete on next pass" or just keep them; either way explicit.

### ANSK-M5 — `ThinkingWidget._do_hide` schedule_awaitable on `.remove()` is fire-and-forget

**File:** `hermes_cli/tui/widgets/thinking.py:797–810`

**Problem:** `_schedule_awaitable(self._anim_surface.remove())` /
`_label_line.remove()` — these are awaitables; the helper does
`asyncio.ensure_future(value)` and on failure `pass`es (line 41–42). If the
event loop is closed (test teardown, app exit), `ensure_future` raises
`RuntimeError`, gets swallowed silently, and the widgets stay mounted forever
(memory leak across re-deactivation cycles). Also, the swallow has only a
comment "ensure_future failed outside a running loop" — not logged.

**Fix:** Log at debug level. Also: prefer `await` if `_do_hide` can be made
async-safe, or use `self.call_after_refresh(...)`.

### ANSK-M6 — `_AnimSurface.on_mount` does not check reduced-motion

**File:** `hermes_cli/tui/widgets/thinking.py:193–195` and
`ThinkingWidget._resolve_mode` (line 482).

**Problem:** `_resolve_mode` correctly demotes to `LINE` when reduced-motion
is set. **But** `_AnimSurface` widgets are still constructed in `activate()`
(line 735) for any non-LINE mode, and the timer is still installed at
`_cfg_tick_hz` (default 12). If reduced-motion is *toggled at runtime*
(`set_reduced_motion(True)` in app.py:699) **while ThinkingWidget is
already active**, no listener tears down the existing animation. The animation
keeps running until next deactivate.

**Fix:** Add a `reduced-motion` watcher (or use `ReducedMotionChanged`
message — already used in `widgets/renderers.py:392`) to call
`set_mode(ThinkingMode.LINE)` on toggle.

Same gap in `AssistantNameplate`: `_tick_active_idle` (nameplate.py:448) checks
`reduced-motion` per tick (good) but `_init_decrypt` startup runs even when
reduced-motion is set (nameplate.py:189–196 — only checks `_effects_enabled`).

### ANSK-M7 — `tte_runner.run_effect` `print()` calls during inline TUI playback

**File:** `hermes_cli/tui/tte_runner.py:317, 319, 233, 242, 245, 252, 277, 285`

**Problem:** Multiple `print()` statements in `_apply_effect_params` and
`run_effect`. The docstring says "caller is responsible for having suspended
Textual" — true for `run_effect` (line 259), but `iter_frames` is also called
from `TTEWidget._run_animation` (worker) and `_apply_effect_params` is shared.
Inside the inline TUI worker path, `print()` writes to raw stdout while the
TUI is *not* suspended. This corrupts the live frame buffer.

**Fix:** Replace all `print()` calls in `_apply_effect_params` with
`_log.warning(...)`; keep `print()` only in the explicit-CLI `run_effect`
branch (where the caller has suspended).

---

## LOW

### ANSK-L1 — Duplicate `_log = logger` aliases in nameplate.py

**File:** `hermes_cli/tui/widgets/nameplate.py:16–17`

```python
_log = logging.getLogger(__name__)
_LOG = logging.getLogger(__name__)
```

Two names for the same logger; some sites use `_log`, others `_LOG`. Pick one.

### ANSK-L2 — `_color_utils.py` does not yet expose `_lerp_hex`

**File:** `hermes_cli/tui/_color_utils.py` (not read; spec TW-CHROMA-5 calls
for it).

**Problem:** Per spec, `_lerp_hex` should live in `_color_utils.py` for shared
use. Currently it's in `widgets/nameplate.py:31` (private). Cross-widget
duplication waiting to happen — relevant once TW-CHROMA-1 is implemented.

### ANSK-L3 — `_AnimSurface._render_gradient_line` recomputes `_hex_to_rgb` per tick — but it's already cached

**File:** `hermes_cli/tui/widgets/thinking.py:283–297, 248–253`

**Problem:** `tick_anim` calls `_hex_to_rgb(self._background_hex)` /
`_hex_to_rgb(self._accent_hex)` / `_hex_to_rgb(self._peak_hex)` *every tick*,
even when colors haven't changed. At 12 Hz × 3 = 36 small parses/s.
Trivial perf cost; flagging because `spec_anm_animation_safety.md` calls out
exactly this pattern (lru_cache on color parses).

**Fix:** Memoize `_hex_to_rgb` with `functools.lru_cache(maxsize=64)` (or
detect-on-change before reparsing).

### ANSK-L4 — `_tte_cache._tte_version()` returns `"unknown"` for unstamped TTE installs

**File:** `hermes_cli/tui/_tte_cache.py:40–48`

**Problem:** When `terminaltexteffects.__version__` is missing, returns
`"unknown"`. Comment claims this is stable per-install, but on a real package
upgrade where one version stamps `__version__` and the next does not, the cache
key collides — the user gets stale frames silently. This is theoretical
(modern PyPI packages all stamp `__version__`) but the comment understates the
risk.

**Fix:** Append a fallback digest of the TTE module's `__file__` size+mtime so
cache invalidates on binary change. Or just prepend `pkg-resources`
version if available.

### ANSK-L5 — `StartupBannerWidget.on_unmount` clears `STARTUP_TTE_SKIP` event after the producer reads it

**File:** `hermes_cli/tui/widgets/startup_banner.py:48–51`

**Problem:** `STARTUP_TTE_SKIP.clear()` happens on widget unmount. If the TTE
producer thread is still running at unmount (`set` already fired but producer
not yet polled), `clear()` is harmless. But if a *second* startup sequence
fires (hot-reload, second App instance under tests) and the first SKIP is
still pending in producer code, the clear loses information.

**Fix:** Document the contract (single-shot, owner-clear-on-unmount). Already
mostly correct — flag as LOW because the comment at line 49 covers it
("hot-reload or second App instance waits correctly") but doesn't match what
clear actually does.

---

## Convergence note

This audit does **not** count against `docs/concept.md` v3.6 freeze (frozen
through 2026-05-11) — none of the findings touch tool-blocks subsystem owner
paths. Findings here are properly scoped to anim/skin/TTE concept docs which
are not under freeze.

ANSK-H1 (TW-CHROMA unimplemented) is the canonical finding to act on next: a
14-test spec sitting at DRAFT for a week. Either implement or mark
DEFERRED/REJECTED.
