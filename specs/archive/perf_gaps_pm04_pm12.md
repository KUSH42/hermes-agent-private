# [Perf] — Instrumentation Gaps PM-04..PM-12

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Nine perf-visibility gaps found in PM-01..PM-03 follow-up audit
**Test file:** `tests/tui/test_perf_instrumentation_gaps2.py`
**Estimated tests:** 27

---

## Summary

PM-01..PM-03 added probes for tool latency, queue depth, and stream jitter. This
spec closes nine remaining blind spots across three tiers:

- **P0 (ship-blockers):** consume_output chunk processing time; startup wall-clock;
  streaming render sub-steps (engine.feed / panel.refresh).
- **P1 (should-have):** tool adoption gap (GENERATED→STARTED latency); OutputPanel
  mount cost; path-completion fuzzy re-rank per batch.
- **P2 (nice):** CSS variable lookup cost; syntax-highlighter live measure;
  animation render_frame cost (currently only engine.next_frame is measured).

All fixes use the existing `measure()` context manager and `PerfRegistry` — no new
probe classes required.

---

## PM-04 — consume_output: per-chunk processing time (P0)

### Problem

`services/io.py:96-119` processes every streaming token without any timing. The
`[STREAM]` probe records inter-chunk *gaps* but not how long *processing* a chunk
takes. A slow `engine.feed()` or `panel.refresh()` is invisible — it only shows up
as elevated event-loop jitter, which is hard to attribute.

```python
# io.py:96-119 — no measure() anywhere in the hot path
try:
    panel = app.query_one(OutputPanel)
    panel.record_raw_output(chunk)
    panel.live_line.feed(chunk)
    try:
        msg = panel.current_message
        if msg is not None:
            msg.record_raw(chunk)
            engine = getattr(msg, "_response_engine", None)
            if engine is not None:
                engine.feed(chunk)          # ← can be slow on large prose blocks
    except Exception:
        ...
    panel.refresh(layout=True)              # ← layout refresh cost unknown
    ...
except NoMatches:
    pass
```

### Fix

Wrap the chunk processing block with a silent outer measure and an inner measure
specifically around `engine.feed` (the most variable step):

```python
from hermes_cli.tui.perf import measure

# outer — total per-chunk cost
with measure("io.consume_chunk", budget_ms=8.0, silent=True):
    try:
        panel = app.query_one(OutputPanel)
        panel.record_raw_output(chunk)
        panel.live_line.feed(chunk)
        try:
            msg = panel.current_message
            if msg is not None:
                msg.record_raw(chunk)
                engine = getattr(msg, "_response_engine", None)
                if engine is not None:
                    with measure("io.engine_feed", budget_ms=4.0, silent=True):
                        engine.feed(chunk)
        except Exception:
            # preserve existing body verbatim — logs with exc_info=True per project rules
            ...
        panel.refresh(layout=True)
    except NoMatches:
        pass
```

> **Note:** The `except Exception:` body above is a placeholder — keep the existing handler
> from `io.py` (which logs with `exc_info=True`) verbatim. Only the outer `with measure(...)`
> wrap is new; do not replace the exception handler body.

The `silent=True` flag means individual chunk overages do **not** emit a `[PERF]` line;
a warning fires only after N consecutive overages (via the `SuspicionDetector` inside
`measure()`). This avoids per-chunk log noise while still alerting on sustained regressions.
Both labels are recorded in `PerfRegistry` so `stats()` can be queried.

### Tests (4)

| Test | Assertion |
|------|-----------|
| `test_pm04_outer_measure_called` | `measure("io.consume_chunk", ...)` context entered once per chunk |
| `test_pm04_inner_measure_called` | `measure("io.engine_feed", ...)` entered only when `engine` is not None |
| `test_pm04_outer_budget_fires` | when mock chunk takes 10ms, `[PERF]` warning logged for `io.consume_chunk` |
| `test_pm04_registry_records` | `_registry.stats("io.consume_chunk")` has count>0 after simulated chunks |

---

## PM-05 — Startup / on_mount wall-clock timing (P0)

### Problem

`app.py:738` starts `on_mount` with no timing. Startup regressions (slow theme
load, widget compose cascade, initial scroll, panel-ready gate) are invisible.
There is no `[STARTUP]` log line to baseline against or diff between runs.

### Fix

**Step 1.** Record mount start at the top of `on_mount` and log elapsed at the
end of the mount method:

Ensure `import time as _time` is present at the top of `app.py` (add it if absent).

```python
# app.py:738  — first line of on_mount
def on_mount(self) -> None:
    _mount_start = _time.monotonic()           # add this
    self._event_loop = asyncio.get_running_loop()
    ...
    # add at the end of on_mount (after set_interval calls, after startup_fn thread):
    _mount_elapsed_ms = (_time.monotonic() - _mount_start) * 1000.0
    logger.debug("[STARTUP] mount_ms=%.1f", _mount_elapsed_ms)  # app.py uses `logger`
```

**Step 2.** When `_panel_ready_event` is set, log the wall time from mount start.
`_panel_ready_event.set()` lives in `MessagePanel.on_mount`
(`hermes_cli/tui/widgets/message_panel.py:378`) — **not** in `app.py`. Add an instance
variable `_mount_start_monotonic` (initialised to `0.0` in `__init__`) and read it from
`MessagePanel.on_mount` just before `ev.set()`:

```python
# app.py __init__
self._mount_start_monotonic: float = 0.0

# app.py on_mount — first line
self._mount_start_monotonic = _time.monotonic()

# MessagePanel.on_mount (widgets/message_panel.py:373-378), just before ev.set():
_t0 = getattr(self.app, "_mount_start_monotonic", 0.0)
if _t0 > 0.0:   # guard: skip if app.on_mount hasn't fired yet (test contexts)
    _panels_ms = (_time.monotonic() - _t0) * 1000.0
    _log.debug("[STARTUP] panels_ready_ms=%.1f", _panels_ms)  # message_panel.py uses `_log`
```

Both log lines are emitted once per session — no ongoing noise.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_pm05_mount_log_emitted` | `logger.debug("[STARTUP] mount_ms=...")` called after `on_mount` completes |
| `test_pm05_mount_elapsed_positive` | logged value is a positive float |
| `test_pm05_panels_ready_logged` | `_log.debug("[STARTUP] panels_ready_ms=...")` called when `_panel_ready_event` fires; test must set `app._mount_start_monotonic` to a non-zero value |

---

## PM-06 — Streaming render sub-steps: engine.feed vs panel.refresh (P0)

### Problem

Even with PM-04 added, the total `io.consume_chunk` measure is dominated by two
very different costs: Markdown engine parsing (`engine.feed`) and Textual DOM
layout (`panel.refresh(layout=True)`). When a regression appears in the total,
there is no way to know which step caused it without adding debug prints.

`panel.refresh(layout=True)` is called unconditionally on every chunk (`io.py:114`)
regardless of whether content changed layout — it is the single most common cause
of event-loop pressure during streaming and currently completely opaque.

### Fix

Add a third inner measure around `panel.refresh`. **This block must be placed inside
the `with measure("io.consume_chunk", ...)` block introduced by PM-04**, replacing the
bare `panel.refresh(layout=True)` call there:

```python
# inside the outer measure("io.consume_chunk") block — replaces bare panel.refresh call
with measure("io.panel_refresh", budget_ms=6.0, silent=True):
    panel.refresh(layout=True)
```

Full context (showing all three nested probes together). All three `with measure(...)` blocks
are **inside** the outer `try` block — `panel.refresh` comes after the inner `except Exception`
guard (which is preserved verbatim from the original):

```python
with measure("io.consume_chunk", budget_ms=8.0, silent=True):
    try:                                              # ← outer try (guards NoMatches)
        panel = app.query_one(OutputPanel)
        ...
        try:                                          # ← inner try (guards engine.feed)
            ...
            if engine is not None:
                with measure("io.engine_feed", budget_ms=4.0, silent=True):
                    engine.feed(chunk)              # PM-04 — inside inner try
        except Exception:
            ...                                       # existing body preserved verbatim
        with measure("io.panel_refresh", budget_ms=6.0, silent=True):
            panel.refresh(layout=True)              # PM-06 — inside outer try, after inner except
    except NoMatches:
        pass
```

Budget rationale: `io.panel_refresh` budget (6ms) is intentionally tighter than the
outer `io.consume_chunk` budget (8ms) — the outer measure catches total chunk overages
while the inner `panel.refresh` measure isolates which step caused them. If both fire
simultaneously it means the refresh alone exceeded the total budget, which is the
signal we want.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_pm06_panel_refresh_measure_called` | `measure("io.panel_refresh", ...)` entered every chunk |
| `test_pm06_panel_refresh_budget_fires` | mock refresh taking 8ms triggers `[PERF]` warning |
| `test_pm06_registry_separate_from_engine_feed` | `_registry.stats("io.panel_refresh")` and `"io.engine_feed"` are independent label buckets |

---

## PM-07 — Tool adoption gap: GENERATED→STARTED latency (P1)

### Problem

`ToolCallProbe` records tool call *duration* (STARTED → DONE/ERROR). But when a
`GENERATED` record is adopted (i.e., the model first created a speculative block,
then the real `tool_use` event arrived), the original `started_at` is overwritten
(`tools.py:1154`) and the queuing delay is permanently lost.

```python
# tools.py:1154
view.started_at = _time.monotonic()  # reset — gen-block creation time gone
```

If the provider delays `tool_use` events by several seconds after streaming args,
this latency is invisible. It manifests as "tool blocks feel laggy" with no log
evidence.

### Fix

**Step 1.** Add `gen_created_at: float | None = None` to `ToolCallViewState`
(next to `started_at`, `tools.py:91`):

```python
started_at: float = _field(default_factory=_time.monotonic)
gen_created_at: float | None = None   # set once at GENERATED creation; never reset
```

**Step 2.** In `open_tool_generation`, `now = _time.monotonic()` is **already captured
at line 1018**. Reuse it — do not introduce a second `_time.monotonic()` call:

```python
# tools.py:1018 — already present, unchanged:
now = _time.monotonic()
...
# tools.py:1033 — ToolCallViewState constructor, add started_at and gen_created_at kwargs:
view = ToolCallViewState(
    ...
    started_at=now,        # pass explicitly to match gen_created_at sample
    gen_created_at=now,    # same sample — no two-sample race
)
```

Do **not** use `default_factory` for `started_at` here — pass `now` explicitly so
`gen_created_at` and `started_at` share the identical timestamp.

**Step 3.** In `start_tool_call` (`tools.py:1162`), after resetting `started_at`,
compute and log the adoption gap.

`start_tool_call` already captures `now = _time.monotonic()` at line 1150 — do
**not** introduce a second `_time.monotonic()` call. Reuse `now` for both the
`started_at` reset and the gap formula:

```python
_gen_at = view.gen_created_at
# now is already captured at line 1150 — reuse it; do NOT add _now = _time.monotonic()
view.started_at = now           # replaces: view.started_at = _time.monotonic()
if _gen_at is not None:
    _gap_ms = (now - _gen_at) * 1000.0   # (STARTED - GENERATED), single-sample
    logger.debug("[TOOL-ADOPT] %s gap_ms=%.1f", view.tool_name, _gap_ms)
    if _gap_ms > 500:
        logger.warning("[TOOL-ADOPT-WARN] %s slow adoption gap_ms=%.1f", view.tool_name, _gap_ms)
```

No `PerfRegistry` entry required for phase 1; the log is sufficient for
investigation. A future probe can aggregate if needed.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_pm07_gen_created_at_stored` | `view.gen_created_at` is set to a positive float after `open_tool_generation` |
| `test_pm07_adoption_gap_logged` | `[TOOL-ADOPT]` line logged when `start_tool_call` adopts a GENERATED record |
| `test_pm07_warn_on_slow_adoption` | `[TOOL-ADOPT-WARN]` logged when gap exceeds 500ms (mock `monotonic`) |

---

## PM-08 — OutputPanel message mount cost (P1)

### Problem

`OutputPanel.new_message` (`widgets/__init__.py:381-414`) mounts a `MessagePanel`
on every turn. Mount cost is dominated by `compose()` cascade and initial CSS
layout. On older machines or with complex turn layouts, this can cause a visible
freeze at turn start. There is no measurement or budget warning.

### Fix

Wrap the existing `try/except NoMatches` block (lines 393–414) with `measure`.
Do **not** restructure the branch logic — keep all existing log calls and the
`_live_anchor()` fallback exactly as they stand:

```python
# widgets/__init__.py — inside new_message(), add import at module level
# (from hermes_cli.tui.perf import measure — add alongside existing imports)

with measure("output_panel.mount_message", budget_ms=16.0):
    try:
        last_ump = self.query(UserMessagePanel).last()
        _LOG.debug(...)              # existing log line — preserved verbatim
        self.mount(panel, after=last_ump)
    except NoMatches:
        anchor = self._live_anchor()
        _LOG.debug(...)              # existing log line — preserved verbatim
        if anchor is not None:
            self.mount(panel, before=anchor)
        elif self.children:
            self.mount(panel, before=self.children[-1])
        else:
            self.mount(panel)
```

The `measure()` block replaces only the indentation level of the outer `try` — all
existing logic inside is unchanged.

Budget is one frame (16.7ms). This fires at most once per turn so noise is low
even without `silent=True`.

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_pm08_mount_measure_called` | `measure("output_panel.mount_message", ...)` entered in `new_message()` |
| `test_pm08_budget_exceeded_warning` | mock mount taking 20ms triggers `[PERF]` log |
| `test_pm08_fires_once_per_call` | one `new_message()` call = exactly one measure context entered |

---

## PM-09 — Path-completion fuzzy re-rank per batch (P1)

### Problem

`hermes_cli/tui/input/_path_completion.py:217-221` calls `fuzzy_rank(...)` on every
`PathSearchProvider` batch message. For large trees (4096 candidates) this is the
dominant cost in the path-completion overlay responsiveness. It is currently
unmeasured — only the top-level `_update_autocomplete` budget (4ms) indirectly
catches it, but by then the damage is already logged against the wrong label.

```python
# hermes_cli/tui/input/_path_completion.py:217
ranked = fuzzy_rank(
    request.match_query or self._current_trigger.fragment,
    self._raw_candidates,
    limit=200,
)
```

### Fix

File: `hermes_cli/tui/input/_path_completion.py`, inside `_PathCompletionMixin.on_path_search_provider_batch`.

```python
from hermes_cli.tui.perf import measure

with measure("path_completion.fuzzy_rerank", budget_ms=4.0, silent=True):
    ranked = fuzzy_rank(
        request.match_query or self._current_trigger.fragment,
        self._raw_candidates,
        limit=200,
    )
```

### Tests (3)

| Test | Assertion |
|------|-----------|
| `test_pm09_measure_called_on_batch` | measure entered each time `on_path_search_provider_batch` fires |
| `test_pm09_budget_fires_on_large_list` | 4096-item list triggers `[PERF]` warning |
| `test_pm09_silent_no_log_on_fast_call` | 10-item list: no `[PERF]` log (`silent=True`) |

---

## PM-10 — CSS variable lookup timing (P2)

### Problem

`app.py:2502` — `get_css_variables()` is called by Textual on every style
recompute (theme change, widget mount, CSS invalidation). The override merges the
skin's `css_variables` dict into the base set. If the theme manager is slow (e.g.,
DESIGN.md reload in progress), this blocks the event loop silently.

```python
def get_css_variables(self) -> "dict[str, str]":
    base = super().get_css_variables()
    ...
    overrides = tm.css_variables   # ← dict copy; can be slow if large
    base.update(overrides)
    return base
```

### Fix

```python
from hermes_cli.tui.perf import measure

def get_css_variables(self) -> "dict[str, str]":
    with measure("css_variables", budget_ms=5.0, silent=True):
        base = super().get_css_variables()
        ...
        overrides = tm.css_variables
        base.update(overrides)
        return base   # intentional: return inside with ensures measure covers full method body
```

### Tests (2)

| Test | Assertion |
|------|-----------|
| `test_pm10_measure_called` | `measure("css_variables", ...)` entered on `get_css_variables()` call |
| `test_pm10_budget_fires_on_slow_tm` | mock `tm.css_variables` taking 6ms triggers `[PERF]` warning |

---

## PM-11 — Syntax highlighter live measure (P2)

### Problem

`body_renderers/streaming.py` has two hot Pygments/Rich paths that run on the
event loop with no instrumentation:

- `StreamingCodeRenderer._highlight_python` (line 240) — called per streamed
  Python line; Pygments tokenization is O(line-length) and can stall.
- `StreamingCodeRenderer.finalize_code` (line 215) — full-body `rich.Syntax`
  rehighlight at tool completion; cost grows with file size and is unbounded.

Neither has a `measure()` call. The only coverage is a one-shot `perf_report.py`
benchmark that doesn't run live.

### Fix

Add `from hermes_cli.tui.perf import measure` at module level in
`body_renderers/streaming.py` (not inside the methods).

Both methods contain an inner `try/except Exception` that swallows Pygments/Rich
failures. Place `with measure(...)` **outside** the inner `try` (i.e., wrapping the
entire method body including the try). Python's context manager protocol invokes
`measure.__exit__` even when an exception propagates — so the inner `except Exception`
swallows the error after the measure has already recorded timing. No behavioural
change to error handling.

```python
# body_renderers/streaming.py — _highlight_python (lines 240-247)
def _highlight_python(self, line: str, theme: str) -> str:
    with measure("renderer.highlight_line", budget_ms=2.0, silent=True):
        try:
            ...  # existing Pygments body
        except Exception:
            return line

# body_renderers/streaming.py — finalize_code (lines 209-234)
def finalize_code(self, ...):
    with measure("renderer.finalize_code", budget_ms=20.0):
        ...
        try:
            ...  # existing Syntax(...) body
        except Exception:
            return Text(body_code)
```

`finalize_code` is called once per tool completion (not per line), so it uses
the non-silent form — a single `[PERF]` line is acceptable when it runs slow.

### Tests (4)

| Test | Assertion |
|------|-----------|
| `test_pm11_highlight_line_measure_called` | `measure("renderer.highlight_line", ...)` entered per `_highlight_python` call |
| `test_pm11_highlight_line_budget_fires` | slow mock tokeniser triggers `[PERF]` warning |
| `test_pm11_finalize_code_measure_called` | `measure("renderer.finalize_code", ...)` entered in `finalize_code` |
| `test_pm11_finalize_code_budget_fires` | mock `Syntax(...)` taking 25ms triggers warning |

---

## PM-12 — Animation render_frame cost (P2)

### Problem

`drawbraille_overlay.py:1040-1061` has `measure("drawbraille_frame")` wrapping
only `engine.next_frame()` (the math step). But `_renderer.render_frame()` (line
1051) — which converts the raw frame string to Rich `Text`, applies gradient
colour cycling, and manages fade states — is outside the measure block and
completely opaque. On gradient-enabled or multi-hue animations,
`render_frame` can exceed `next_frame` in cost.

```python
with measure("drawbraille_frame"):
    frame_str = engine.next_frame(params)   # ← measured
params.t += params.dt
frame_str = self._orchestrator.apply_external_trail(frame_str, params, cfg)
rich_text = self._renderer.render_frame(    # ← NOT measured
    frame_str, params.t, cfg, ...
)
```

### Fix

Extend the `measure` block to include `apply_external_trail` and `render_frame`,
or add a separate inner measure for `render_frame`:

```python
with measure("drawbraille_frame"):
    frame_str = engine.next_frame(params)

params.t += params.dt

# External trail — unchanged, between the two measure blocks
frame_str = self._orchestrator.apply_external_trail(frame_str, params, cfg)

# Phase A3: cancel fade-out guard — unchanged, preserved verbatim
if self._waiting and self._renderer._fade_state == "out":
    self._renderer.cancel_fade_out()

with measure("drawbraille_render", budget_ms=4.0, silent=True):
    rich_text = self._renderer.render_frame(
        frame_str, params.t, cfg,
        visibility_state=self._visibility_state,
        gradient=self.gradient,
        hue_shift_speed=self.hue_shift_speed,
    )
```

Keeping them separate (not merging into one block) preserves the existing
`drawbraille_frame` baseline and lets us distinguish math cost from render cost.

### Tests (2)

| Test | Assertion |
|------|-----------|
| `test_pm12_render_frame_measure_called` | `measure("drawbraille_render", ...)` entered on each `_tick()` call that produces output |
| `test_pm12_render_frame_budget_fires` | mock `render_frame` taking 5ms triggers `[PERF]` warning |

---

## Implementation order

No inter-spec dependencies. Implement in priority order:

1. **PM-04, PM-05, PM-06** — P0; add to `services/io.py` and `app.py`
2. **PM-07** — P1; add field to `ToolCallViewState` before any serialisation work
3. **PM-08, PM-09** — P1; isolated widget/input changes
4. **PM-10, PM-11, PM-12** — P2; additive `measure()` wraps, lowest risk

All nine changes are additive (only `measure()` wraps + one new dataclass field).
None alter observable behaviour or require CSS/TCSS changes.
