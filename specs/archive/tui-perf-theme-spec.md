# TUI Performance Instrumentation + ThemeManager Spec

**Status:** Implemented 2026-04-11  
**Branch:** feat/textual-migration  
**Tests:** 42 new (16 perf, 26 theme); 532 total passing

---

## Motivation

Competitor uses Ink (React/JS) capped at 30 FPS. We need:
1. Certified performance data to prove Textual superiority
2. Full Component Parts theming — cursor colour, selection highlight, placeholder, etc. should be skinnable
3. Runtime diagnostics to detect event storms, worker leaks, frame drops before they ship

---

## Architecture

### perf.py — Instrumentation primitives

Three classes, all imported at top level of `hermes_cli/tui/perf.py`:

```
measure(label, budget_ms)        — context manager; time.perf_counter() gate
WorkerWatcher(app, threshold=8)  — monitors len(app.workers); warns on leaks
EventLoopLatencyProbe(budget_ms) — samples timer delivery jitter at 1 Hz
```

All three emit `textual.log()` lines: `[PERF]`, `[WORKERS]`, `[LOOP]`.

**Wired into `_tick_duration` (1 Hz, unconditional):**
```python
self._event_loop_probe.tick()
self._worker_watcher.tick()
self._theme_manager.check_for_changes()
```

**Wired into hot paths:**
- `HermesInput._update_autocomplete` → `measure("input._update_autocomplete", 4.0)`
- `HermesInput._show_slash_completions` → `measure("slash_completions.fuzzy_rank", 2.0, silent=True)`
- `PathSearchProvider._walk` → manual `time.perf_counter()` for first-batch and total scan

### theme_manager.py — Centralised skin loader

`ThemeManager` supersedes the flat `_skin_vars: dict[str, str]` in `HermesApp`.

**Three-layer variable precedence:**
```
component_vars  >  skin vars  >  Textual defaults
```

**Component Variable Layer:** Skin files gain a `component_vars` section:
```yaml
fg: "#E0E0E0"
accent: "#7C3AED"
component_vars:
  cursor-color: "#FFD700"
  cursor-selection-bg: "#1E4080"
  cursor-placeholder: "#666666"
```

Default values in `COMPONENT_VAR_DEFAULTS` match the hardcoded values previously in `hermes.tcss`.

**Fallback chain:**
```python
manager.load([user_skin_path, bundled_skin_path])  # first success wins
```

**Hot reload** (no watchfiles dependency):
```python
# Called every 1 s from _tick_duration:
manager.check_for_changes()  # polls mtime; calls refresh_css() if changed
```

### hermes.tcss — Component Part variable declarations

**CRITICAL PATTERN:** Textual validates `$name` references at TCSS parse time. Any custom variable name that appears in a TCSS rule MUST be declared at the top of the TCSS file. `get_css_variables()` can only override values for existing names.

```tcss
/* hermes.tcss — top of file, before any rules */
$cursor-color: #FFF8DC;
$cursor-selection-bg: #3A5A8C;
$cursor-placeholder: #555555;

/* Rules then reference these safely: */
HermesInput > .input--cursor { color: $cursor-color; background: $cursor-color; }
HermesInput > .input--selection { background: $cursor-selection-bg; }
HermesInput > .input--placeholder { color: $cursor-placeholder; text-style: italic; }
```

### skin_loader.py — load_skin_full()

New public function: `load_skin_full(path) -> tuple[dict[str, str], dict[str, str]]`

Returns `(css_vars, component_vars)` in a single file read. Used by ThemeManager internally.

---

## Integration with HermesApp

```python
# __init__ (after super().__init__()):
self._theme_manager = ThemeManager(self)
self._worker_watcher: WorkerWatcher | None = None
self._event_loop_probe: EventLoopLatencyProbe | None = None

# on_mount:
self._worker_watcher = WorkerWatcher(self)
self._event_loop_probe = EventLoopLatencyProbe()

# get_css_variables override:
def get_css_variables(self) -> dict[str, str]:
    base = super().get_css_variables()
    tm = getattr(self, "_theme_manager", None)
    return {**base, **(tm.css_variables if tm else {})}

# apply_skin (public API, callable from agent thread via call_from_thread):
def apply_skin(self, skin_vars: dict | Path) -> None:
    if isinstance(skin_vars, dict):
        self._theme_manager.load_dict(skin_vars)
    else:
        self._theme_manager.load([skin_vars])
    self._theme_manager.apply()
```

---

## Diagnostic Runbook

### Event X-Ray (detect Input.Changed storms)

```bash
# Terminal 1 — launch with logging
TEXTUAL_LOG=1 python -m textual run --dev cli.py

# Terminal 2 — Textual Console
textual console -v

# What to look for:
# [PERF] input._update_autocomplete: N.NNms ⚠ OVER 4ms budget → something blocking sync dispatch
# [PERF] path-walker first-batch: Nms ⚠ OVER 50ms budget → FS cache cold or tree too deep
# [WORKERS] possible leak: active=N → exclusive group not cancelling prior walker
# [LOOP] latency spike: jitter=+Nms ⚠ → blocking call on event loop
# [THEME] hot-reload triggered → skin file changed on disk
```

### Repaint Border Visualizer

```bash
TEXTUAL_SHOW_RETURN=1 python -m textual run --dev cli.py
```
**Expected:** Only `MessagePanel` + `StatusBar` repaint per output chunk.  
**Red flag:** Full-screen repaints → over-invalidation, likely a reactive triggering unnecessary CSS recompute.

### Worker Stats Monitoring

In Textual Console output, filter for `[WORKERS]`:
```
[WORKERS] new peak=2          → normal: consumer + walker
[WORKERS] heartbeat: active=1 → idle (only consumer)
[WORKERS] possible leak: active=12 threshold=8 peak=12 → investigate
```

### Torture Test (60 FPS proof)

```bash
# While TUI is running, in another terminal:
python -c "
import subprocess, time
for i in range(100):
    subprocess.run(['xdotool', 'key', 'a'])  # 100 chars/s
    time.sleep(0.01)
"
# Expected: [PERF] input._update_autocomplete stays under 4ms
# Expected: [WORKERS] active peaks at 2 (walker) then drops to 1
# Expected: [LOOP] jitter stays under 16.67ms throughout
```

---

## Performance Targets (Before → After)

| Hot path | Budget | Measurement method |
|---|---|---|
| `_update_autocomplete` | <4 ms | `[PERF]` log line |
| Path-walker first batch | <50 ms | `[PERF]` log line |
| Timer delivery jitter (idle) | <5 ms | `[LOOP]` log line |
| Timer delivery jitter (walk active) | <20 ms | `[LOOP]` log line |
| Active workers (idle) | 0–1 | `[WORKERS]` log |
| Cursor colour respects skin | ✓ | component_vars.cursor-color |

---

## Test Coverage

```
tests/tui/test_perf_instrumentation.py   — 16 tests (measure, WorkerWatcher, EventLoopProbe)
tests/tui/test_theme_manager.py          — 26 tests (load_skin_full, ThemeManager load/apply/hot-reload, HermesApp integration)
tests/tui/test_skin_loader.py            — 10 tests (unchanged pass rate; load_skin_full added)
```
