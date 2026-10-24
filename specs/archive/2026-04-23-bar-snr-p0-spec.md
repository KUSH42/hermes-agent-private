# Bar SNR — P0 Core Fixes Spec

**Audit source:** `2026-04-23-status-bar-snr-audit.md`  
**Violations addressed:** V1, V2, V3, V4, V5, V12, V13  
**Status:** IMPLEMENTED

---

## Summary

Five targeted changes to `hermes_cli/tui/widgets/status_bar.py` that eliminate the
five P0 signal-to-noise violations from the audit:

| ID | Fix |
|---|---|
| S0-A | Collapse triple context encoding → single 10-cell colored bar |
| S0-B | Kill idle tip rotation from StatusBar |
| S0-C | Pin `Esc interrupt` — suppress shimmer + block preemption during streaming |
| S0-D | Suppress `● running` pulse when tokens are actively flowing |
| S0-E | Phase-aware bar dimming: 60% luminance during streaming |

No new widgets. No architecture changes. All changes are in `status_bar.py` and
`hermes.tcss`. A new app reactive `status_streaming: bool` is added to `app.py`
and wired via `AgentLifecycleHooks`.

**StatusBar registers two `status_streaming` watchers** — `_on_streaming_change`
(S0-D, controls pulse) and `_on_streaming_dim` (S0-E, controls CSS class). Both
fire on the same reactive; both are intentional and must coexist.

---

## S0-A — Collapse triple context encoding into single 10-cell colored bar

**Violation:** V1, V12  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem

Three representations of the same scalar currently occupy ~28 cells:

```
▰▰▰▰▰▱▱▱▱▱▱▱▱▱▱▱▱▱▱▱  15%  ·  12k/128k
```

`_BAR_WIDTH = 20` glyphs + `pct_int%` text + `ctx_label` (`k/k`). The bar encodes the
percentage; the percentage duplicates the bar; the token count duplicates the percentage.
At <5% and >95% fill the 20-glyph bar changes imperceptibly per token.

### Fix

1. Halve bar to **10 glyphs**.
2. Remove the `pct_int%` label next to the bar — color carries urgency.
3. Remove `ctx_label` from the main render path — available via `^T` toggle (S0-A-ii).
4. Replace static `bar_color` with a **3-color ramp**: green (< 70%) → yellow (70–90%) → red (≥ 90%).

#### Constants (lines 135–137)

```python
# Before:
_BAR_FILLED = "▰"
_BAR_EMPTY  = "▱"
_BAR_WIDTH  = 20

# After:
_BAR_FILLED = "▰"
_BAR_EMPTY  = "▱"
_BAR_WIDTH  = 10
```

#### `_compaction_color` thresholds (lines 582–601)

Three non-overlapping zones, **checked highest-first** so lower guards are not shadowed:

```python
@staticmethod
def _compaction_color(progress: float, css_vars: dict) -> str:
    color_normal = css_vars.get("status-context-color", "#5f87d7")
    color_warn   = css_vars.get("status-warn-color",    "#FFA726")
    color_crit   = css_vars.get("status-error-color",   "#ef5350")
    if progress >= 0.90:
        return color_crit
    if progress >= 0.85:
        t = (progress - 0.85) / 0.05
        return lerp_color(color_warn, color_crit, t)   # yellow→red (85–90%)
    if progress >= 0.70:
        t = (progress - 0.70) / 0.15
        return lerp_color(color_normal, color_warn, t) # green→yellow (70–85%)
    return color_normal
```

The three zones are: normal (< 70%), green→yellow lerp (70–85%), yellow→red lerp
(85–90%), solid red (≥ 90%). **Order matters**: if the `>= 0.85` branch came after
`>= 0.70` it would be permanently unreachable.

#### Full-width render block (lines 501–522)

```python
# Before (full ≥60 col block):
if enabled:
    pct_int = min(int(progress * 100), 100)
    filled  = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
    bar_str = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
    bar_color = StatusBar._compaction_color(progress, _vars)
    t.append(bar_str, style=bar_color)
    t.append(" ")
    t.append(f"{pct_int}%", style=bar_color)
    if ctx_label:
        t.append(" · ", style="dim")
if ctx_label:
    t.append(ctx_label, style="dim")
t.append(" · ", style="dim")
t.append(model, style="dim")

# After (see S0-A-ii for the verbose ctx_label placement between bar and model):
if enabled:
    filled    = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
    bar_str   = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
    bar_color = StatusBar._compaction_color(progress, _vars)
    t.append(bar_str, style=bar_color)
    t.append(" · ", style="dim")
if getattr(app, "status_verbose", False) and ctx_label:
    t.append(ctx_label, style="dim")
    t.append(" · ", style="dim")
t.append(model, style="dim")
```

`ctx_label` is removed from the persistent render. It is available via `^T` verbose
toggle (S0-A-ii below), inserted **between bar and model** to preserve
the "dynamic info leads" layout order.

#### S0-A-ii — `^T` verbose toggle

`ctrl+t` was chosen as the keybinding because: F1–F2 are claimed (help/overlay),
F3–F8 are claimed (FPS, anim config, etc.), and `ctrl+t` is unclaimed in the Hermes
BINDINGS list. Users who have readline `transpose-chars` muscle memory should note
this conflict; it is documented and can be rebound in keybindings.json if needed.

Add a boolean reactive to `HermesApp`:

```python
# app.py
status_verbose: reactive[bool] = reactive(False)
```

Add keybinding in **`hermes_cli/tui/keys.py`** inside `dispatch_key` — NOT in
`app.on_key`. All key handling routes through `_svc_keys.dispatch_key(event)`;
adding an `elif` to `app.on_key` won't be reached. Follow the existing pattern:

```python
# In keys.py, dispatch_key — add alongside other ctrl-key handlers:
elif key == "ctrl+t":
    event.prevent_default()
    self._app.status_verbose = not self._app.status_verbose
    return
```

The verbose `ctx_label` is inserted between bar and model — the full render block
is shown in S0-A above. Register `status_verbose` in `StatusBar.on_mount` watches:

```python
for attr in (
    ...,
    "status_verbose",
):
    self.watch(app, attr, self._on_status_change)
```

#### Narrow variants (lines 466–499)

The actual render order in the `elif width < 60:` branch (lines 483–499) is:
**model / yolo / session_label first**, then the compaction section. The compaction
section is appended _after_ model identity. This differs from full-width where bar
leads. The narrow path code structure is:

```python
# 1. model / yolo / session_label (existing — unchanged)
# 2. compaction (replace pct_int% with urgency glyph)
```

Remove `pct_int%` text. The `pct_int` variable is dropped entirely. Replace only
the compaction portion (the `pct_int%` and `ctx_label` lines):

All variables (`t`, `enabled`, `progress`, `_vars`, `app`, `ctx_label`) are
already in scope from the enclosing `render()` method — the same locals used by
the full-width path above. No new locals are introduced.

```python
# Narrow (<60 cols, ≥40 cols) — model/yolo/session_label blocks FIRST (unchanged).
# Replace only the compaction section that follows them:
if enabled:
    pct_color = StatusBar._compaction_color(progress, _vars)
    t.append(" ▰", style=pct_color)  # leading space because model text precedes
if getattr(app, "status_verbose", False) and ctx_label:
    t.append(" · ", style="dim")
    t.append(ctx_label, style="dim")
```

**Minimal branch (`width < 40`, lines 476–482):** This branch also renders a
`pct_int%` label. At this width a single glyph provides no meaningful signal;
remove the compaction indicator entirely. Delete lines 476–482 (the `if enabled`
block) and keep only the `ctx_label` persistent render — but also drop that to
match the full-width path. Exact lines to delete:

```python
# Delete these lines from the width < 40 branch:
if enabled and not (compact and width < 70):
    t.append(" · ", style="dim")
    pct_int = min(int(progress * 100), 100)
    t.append(f"{pct_int}%", style=StatusBar._compaction_color(progress, _vars))
if ctx_label:
    t.append(" · ", style="dim")
    t.append(ctx_label, style="dim")
# Add verbose ctx_label in their place (consistent with other paths):
if getattr(app, "status_verbose", False) and ctx_label:
    t.append(" · ", style="dim")
    t.append(ctx_label, style="dim")
```

Note: `pct_int = min(int(progress * 100), 100)` is **fully removed** from both
branches — it was only used to render the now-deleted `f"{pct_int}%"` labels.

The verbose `ctx_label` is shown in narrow path when `status_verbose=True`, even
if `enabled=False` — the token count is useful regardless of compaction state.

---

## S0-B — Kill idle tip rotation from StatusBar

**Violation:** V4  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem

8 tips rotate every 5s via `_rotate_timer`. Any individual tip is visible ~12% of the
time — below the dwell threshold for peripheral discovery. The visual change itself
competes with prompt focus. During streaming the timer still fires.

### Fix

1. Remove `_rotate_timer`, `_hint_idx`, `_rotate_hint`, `_get_idle_tips`, `_idle_tips_cache`.
2. Replace the right-side idle state with a **single static affordance string**.
3. The affordance is static — no rotation.

#### Key color helper — add `_get_key_color` to StatusBar

`HintBar` already has `_get_key_color()`. Add the identical method to `StatusBar`.
No caching — `get_css_variables()` is a dict lookup and `HintBar` calls it inline
every render with no measurable overhead. `on_css_variables_changed` is **not** a
Textual 8.x lifecycle event and must not be used.

```python
def _get_key_color(self) -> str:
    try:
        v = self.app.get_css_variables()
        return v.get("primary", "#5f87d7")
    except Exception:
        return "#5f87d7"
```

#### `on_mount` (lines 312–344) — remove timer setup

```python
# Remove these lines:
self._hint_idx: int = 0
self._hint_phase: str = "idle"
clock: AnimationClock | None = ...
if clock is not None:
    self._rotate_timer = clock.subscribe(75, self._rotate_hint)
else:
    self._rotate_timer = self.set_interval(5.0, self._rotate_hint)
```

#### `on_unmount` (lines 357–362) — remove timer teardown

```python
# Remove:
if getattr(self, "_rotate_timer", None) is not None:
    self._rotate_timer.stop()
    self._rotate_timer = None
```

#### `render` idle tip block (lines 566–572) — replace

```python
# Before:
else:
    tips = self._get_idle_tips()
    hint_idx = getattr(self, "_hint_idx", 0)
    hint = tips[hint_idx % len(tips)]
    state_t = Text()
    state_t.append(" ")
    state_t.append_text(Text.from_markup(hint))

# After:
else:
    k = self._get_key_color()
    state_t = Text.from_markup(
        f" [bold {k}]F1[/] [dim]help[/dim]  ·  [bold {k}]/[/][dim]commands[/dim]"
    )
```

Delete `_get_idle_tips`, `_rotate_hint`, `_hint_idx`, `_hint_phase`, `_idle_tips_cache` entirely.

**Tip discovery:** The 8 tips move to the `F1` help overlay (or a future `?` shelf
on HintBar Line B). This is out of scope for this spec.

---

## S0-C — Pin `Esc interrupt` / suppress shimmer during streaming

**Violation:** V2, V5  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem (V2)

`HintBar._shimmer_start()` fires for `phase in ("stream", "file")`. During streaming
the main output surface is already animated; the shimmer creates a second competing
motion in peripheral vision.

### Problem (V5)

`FeedbackService.flash("hint-bar", ...)` with priority ≥ WARN preempts the active
phase hint. During streaming, the phase hint is `"Esc interrupt"` / `"^C interrupt"` —
the only critical safety action available. Losing it to a WARN-priority flash is a
safety regression.

### Note on `self.hint` and markup stripping

The non-streaming `render()` path reads `self.hint` as `Text(self.hint)` — this
strips Rich markup from the hint string. This is a **pre-existing bug** in the
original code (most Hermes hints contain markup). The streaming path introduced
here correctly uses `Text.from_markup(flash_hint)`. Fixing the non-streaming path
is out of scope for this spec.

### Fix — shimmer suppression

Simplify the same-phase guard in `HintBar.set_phase` (lines 187–197). The original
guard `if phase == self._phase and self._shimmer_timer is not None: return` breaks
when `status_streaming=True` (shimmer is suppressed, so timer is None, guard falls
through and triggers a wasteful redundant refresh). Replace with a simple early-return,
and handle shimmer state transitions in `_on_streaming_change` instead:

```python
def set_phase(self, phase: str) -> None:
    if phase == self._phase:
        return  # shimmer-state changes driven by _on_streaming_change, not set_phase
    self._shimmer_stop()
    self._phase = phase
    streaming = getattr(self.app, "status_streaming", False)
    if phase in ("stream", "file") and not streaming:
        # Only shimmer when tokens are NOT actively flowing (silent tool wait)
        if getattr(self.app, "_animations_enabled", True):
            self._shimmer_start()
    else:
        self.refresh()
```

Also watch `status_streaming` to stop/start shimmer when streaming transitions:

HintBar currently has no `on_mount` — add it. `Widget.watch()` returns `None`
in Textual 8.2.3 — do NOT store the handle. Textual automatically unregisters
cross-widget watchers when the observing widget is unmounted; no manual cleanup
is needed for the watcher itself. `on_unmount` only needs to stop the shimmer timer:

```python
def on_mount(self) -> None:
    self.watch(self.app, "status_streaming", self._on_streaming_change)

def on_unmount(self) -> None:
    self._shimmer_stop()

def _on_streaming_change(self, streaming: bool = False) -> None:
    if streaming and self._shimmer_timer is not None:
        self._shimmer_stop()
        self.refresh()
    elif not streaming and self._phase in ("stream", "file"):
        if getattr(self.app, "_animations_enabled", True):
            self._shimmer_start()
```

### Fix — pin interrupt (two-zone render)

Replace `HintBar.render` (lines 233–259) with a streaming-aware version:

```python
def render(self) -> RenderResult:
    streaming = getattr(self.app, "status_streaming", False)

    if streaming:
        # Left zone: pinned interrupt — never preempted by flashes.
        # Right zone: flash content if present and width permits.
        try:
            k = self.app.get_css_variables().get("accent-interactive", "#5f87d7")
        except Exception:
            k = "#5f87d7"
        pinned = Text.from_markup(
            f"[bold {k}]^C[/] [dim]interrupt[/dim]  ·  [bold {k}]Esc[/] [dim]dismiss[/dim]"
        )
        flash_hint = self.hint  # set by HintBarAdapter.apply() — may contain markup
        if flash_hint:
            sep = Text.from_markup("  [dim]|[/dim]  ")
            flash_t = Text.from_markup(flash_hint)
            w = self.content_size.width
            if pinned.cell_len + sep.cell_len + flash_t.cell_len <= w:
                pinned.append_text(sep)
                pinned.append_text(flash_t)
        return pinned

    # Non-streaming: existing behaviour unchanged
    if self.hint:
        return Text(self.hint)  # pre-existing: strips markup; fix deferred
    if self._shimmer_base is not None and self._shimmer_timer is not None:
        return shimmer_text(
            self._shimmer_base,
            self._shimmer_tick,
            dim="#6e6e6e",
            peak="#909090",
            period=32,
            skip_ranges=self._shimmer_skip,
        )
    key_color = self._get_key_color()
    hints = _hints_for(self._phase, key_color)
    w = self.content_size.width
    if w >= 118:
        variant = hints.get("long", hints["medium"])
    elif w >= 78:
        variant = hints["medium"]
    elif w >= 48:
        variant = hints["short"]
    else:
        variant = hints["minimal"]
    return Text.from_markup(variant)
```

The flash is still _displayed_ (non-hidden) during streaming, just right-of the pin.
`FeedbackService` internals are unchanged — this is a render-layer pin, not a priority
override. `self.hint` is the correct read target: `HintBarAdapter.apply()` writes
`bar.hint = state.message`, so `self.hint != ""` reliably indicates an active flash.

---

## S0-D — Suppress `● running` pulse when tokens are actively flowing

**Violation:** V3  
**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`

### Problem

`StatusBar._pulse_t` drives the `● running` glyph color between dim and accent.
During streaming, the output text is already the liveness signal — the pulsing dot
is a competing animation that adds no information.

The pulse _does_ add value during **silent tool execution** (tool call submitted,
no tokens yet) — it's the only sign anything is happening.

### New reactive in `app.py`

```python
# app.py — add to HermesApp reactives
status_streaming: reactive[bool] = reactive(False)
```

### Wiring `status_streaming` via lifecycle hooks

**Exact call sites** — register in `_setup_lifecycle_hooks` (or wherever other
hooks register in `app.py`) using `AgentLifecycleHooks`:

```python
# In _setup_lifecycle_hooks or equivalent:
self._lifecycle.register("on_streaming_start", self._on_streaming_start)
self._lifecycle.register("on_streaming_end",   self._on_streaming_end)
self._lifecycle.register("on_turn_end_any",    self._on_streaming_end)  # safety net

def _on_streaming_start(self, **_: object) -> None:
    self.status_streaming = True

def _on_streaming_end(self, **_: object) -> None:
    self.status_streaming = False
```

- `on_streaming_start` fires when the first `text_delta` chunk arrives
  (same hook `ThinkingWidget.deactivate()` uses).
- `on_streaming_end` fires when the None sentinel is received.
- `on_turn_end_any` is a safety net: ensures `status_streaming` is cleared
  even on error paths where `on_streaming_end` may not fire.
- All callbacks use `(**_: object)` — matches the existing convention for
  lifecycle callbacks called as `cb(**ctx)` where `ctx` is an empty or kwargs dict.

### `StatusBar.render` — conditional pulse

**This is a full replacement of the existing `_on_agent_running_change` method.**
The existing method (`if running and _pulse_enabled(): self._pulse_start()`) is deleted
and replaced with the version below:

```python
def _on_agent_running_change(self, running: bool = False) -> None:
    streaming = getattr(self.app, "status_streaming", False)
    if running and not streaming and _pulse_enabled():
        self._pulse_start()
    else:
        self._pulse_stop()
    self.refresh()
```

`_pulse_enabled()` is imported from `.utils` — already present in the module.

In the render method, conditional pulse vs. static dot:

```python
if running:
    _run_theme = _vars.get("status-running-color", "#FFBF00")
    _run_dim = _vars.get("running-indicator-dim-color", "#6e6e6e")
    streaming = getattr(app, "status_streaming", False)
    state_t = Text()
    if streaming:
        # Static dot — pulse competes with the token stream
        state_t.append(" ● ", style=f"bold {_run_theme}")
        state_t.append("running", style=f"dim {_run_dim}")
    else:
        # Silent tool execution — pulse is the only liveness signal; keep it
        if self._pulse_t > 0:
            glyph_color = lerp_color(_run_dim, _run_theme, self._pulse_t)
        else:
            glyph_color = _run_theme
        state_t.append(" ● ", style=f"bold {glyph_color}")
        if getattr(app, "_animations_enabled", True):
            running_shimmer = shimmer_text(
                "running",
                self._pulse_tick,
                dim=_run_dim,
                peak=_run_theme,
                period=32,
            )
            state_t.append_text(running_shimmer)
        else:
            state_t.append("running", style=f"bold {_run_dim}")
```

Watch `status_streaming` to toggle pulse mid-turn. **StatusBar registers two
`status_streaming` watchers** — this one (`_on_streaming_change`, controls pulse)
and `_on_streaming_dim` from S0-E (controls CSS class). Both must be registered;
do not merge them. `Widget.watch()` returns `None` in Textual 8.2.3 — do NOT store
the handles. Textual auto-unregisters cross-widget watchers on unmount.

```python
def on_mount(self) -> None:
    # ... existing watches ...
    self.watch(app, "status_streaming", self._on_streaming_change)

def _on_streaming_change(self, streaming: bool = False) -> None:
    if streaming:
        self._pulse_stop()
    elif getattr(self.app, "agent_running", False) and _pulse_enabled():
        self._pulse_start()
    self.refresh()
```

---

## S0-E — Phase-aware bar dimming: 60% during streaming

**Violation:** V13  
**Files:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/hermes.tcss`

### Problem

Both bars render at full luminance during streaming. The bars should be calm during
output (when eyes are mid-screen) and bright during input (when eyes are at the bottom).

### Fix — CSS class toggling

Add `--streaming` CSS class to both `StatusBar` and `HintBar` when `status_streaming`
is True. **This is the second `status_streaming` watcher on StatusBar** (alongside
`_on_streaming_change` from S0-D). Both are intentional.

```python
# In StatusBar.on_mount — add second watcher (no handle storage — watch() returns None):
self.watch(app, "status_streaming", self._on_streaming_dim)

def _on_streaming_dim(self, streaming: bool = False) -> None:
    if streaming:
        self.add_class("--streaming")
        try:
            self.app.query_one(HintBar).add_class("--streaming")
        except Exception:
            pass  # HintBar not yet mounted — CSS class applied on next mount cycle
    else:
        self.remove_class("--streaming")
        try:
            self.app.query_one(HintBar).remove_class("--streaming")
        except Exception:
            pass  # acceptable: HintBar may be unmounted during teardown
```

CSS in `hermes.tcss`:

```css
/* S0-E: calm during streaming — bars dim to reduce peripheral competition */
StatusBar.--streaming {
    opacity: 0.55;
}
HintBar.--streaming {
    opacity: 0.55;
}
```

`opacity` in Textual 8.x applies to the widget's render output. The bars remain
functional; their visual weight drops during streaming and returns on idle.

### `StatusBar.on_unmount` — cleanup

Textual auto-unregisters cross-widget watchers on unmount. No manual watcher
cleanup is needed. `on_unmount` only stops the pulse timer:

```python
def on_unmount(self) -> None:
    self._pulse_stop()
```

(The existing `_rotate_timer` teardown is removed as part of S0-B.)

---

## Tests

Target file: `tests/tui/test_bar_snr_p0.py`

| ID | Test |
|---|---|
| T01 | `_BAR_WIDTH == 10` |
| T02 | `_compaction_color(0.65, {})` → returns `color_normal` (< 70%) |
| T03 | `_compaction_color(0.75, {})` → returns lerp between normal and warn |
| T04 | `_compaction_color(0.87, {})` → returns lerp between warn and crit (85–90% zone) |
| T05 | `_compaction_color(0.85, {})` → boundary: starts yellow→red zone (lerp at t=0.0 = warn color) |
| T06 | `_compaction_color(0.91, {})` → returns `color_crit` (≥ 90%) |
| T07 | Full-width render: `ctx_label` string absent from output by default |
| T08 | Full-width render: `ctx_label` present in output when `status_verbose=True` |
| T09 | Narrow render (`width=50`): `pct_int%` pattern absent from output |
| T09b | Minimal render (`width=35`): `pct_int%` pattern absent from output |
| T10 | Narrow render: single `▰` glyph present in output when bar enabled |
| T11 | Narrow render + `status_verbose=True`: `ctx_label` present |
| T12 | `_rotate_hint` method does not exist on `StatusBar` |
| T13 | `_get_idle_tips` method does not exist on `StatusBar` |
| T14 | Idle render right side: contains `F1` and `/` text, deterministic across multiple calls |
| T15 | `HintBar.render` with `status_streaming=True`: output starts with `^C` (pinned zone) |
| T16 | `HintBar.render` with `status_streaming=True` + `hint="[bold]saved[/]"`: flash appended after `\|` separator |
| T17 | `HintBar.render` with `status_streaming=True` + wide flash that would overflow: flash absent, pin intact |
| T18 | `HintBar.set_phase("stream")` with `status_streaming=True`: `_shimmer_start` not called |
| T19 | `HintBar.set_phase("stream")` with `status_streaming=False`: `_shimmer_start` called when animations enabled |
| T20 | `HintBar._on_streaming_change(True)` with active shimmer: shimmer stopped |
| T21 | `HintBar._on_streaming_change(False)` with `_phase="stream"`: shimmer started |
| T22 | `StatusBar.render` with `status_streaming=True, agent_running=True`: dot color is static `_run_theme`, no lerp |
| T23 | `StatusBar.render` with `status_streaming=False, agent_running=True`: `_pulse_t` contributes to dot color |
| T24 | `StatusBar._on_streaming_change(True)`: `_pulse_stop` called |
| T25 | `StatusBar._on_streaming_change(False)` with `agent_running=True`: `_pulse_start` called |
| T26 | `StatusBar.--streaming` CSS class present when `status_streaming=True` |
| T27 | `HintBar.--streaming` CSS class present when `status_streaming=True` |
| T28 | Both `--streaming` classes removed when `status_streaming` transitions to `False` |
| T29 | `app._on_streaming_start()` sets `app.status_streaming = True` |
| T30 | `app._on_streaming_end()` sets `app.status_streaming = False` |
| T31 | `hermes.tcss` contains `StatusBar.--streaming` rule with `opacity` |
| T32 | `HintBar.set_phase("stream")` called twice with same phase: second call is no-op (guard fires) |
| T33 | `ctrl+t` key event sets `app.status_verbose = True` when currently False |
| T34 | Second `ctrl+t` key event sets `app.status_verbose = False` (toggles back) |
| T35 | `StatusBar` re-renders when `status_verbose` changes (watcher registered in `on_mount`) |
| T36 | Full-width verbose render: `ctx_label` appears before model name, not after |
| T37 | Full-width verbose render: separator ` · ` present between `ctx_label` and model |
| T38 | `StatusBar` has no `_streaming_watcher_pulse` or `_streaming_watcher_dim` attributes (no handle storage — watch() returns None) |
| T39 | `StatusBar.on_unmount` only calls `_pulse_stop()` — no watcher handle cleanup |
| T40 | `HintBar.on_unmount` only calls `_shimmer_stop()` — no watcher handle cleanup |
| T41 | `HintBar.set_phase("stream")` with `_phase` already `"stream"` + shimmer externally stopped: returns early, no shimmer restart (`_on_streaming_change` is the recovery path) |
