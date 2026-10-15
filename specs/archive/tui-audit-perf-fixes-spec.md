# TUI Audit — Performance Fixes Spec

**Status:** IMPLEMENTED

**Sources:** TUI audit 2026-04-21 (blockers + latency findings)  
**Branch target:** `main` → `feat/textual-migration`  
**Files touched:** `input/_history.py`, `widgets/status_bar.py`, `tool_panel.py`, `math_renderer.py`, `widgets/code_blocks.py`, `widgets/message_panel.py`, `_app_theme.py`

---

## Issue inventory

| ID | Severity | File | Problem |
|----|----------|------|---------|
| P1 | BLOCKER | `input/_history.py:59–63` | Sync file I/O on event loop at every submission |
| P2 | BLOCKER | `math_renderer.py:183` | `subprocess.run(..., timeout=15)` — up to 15 s blocking; stub not wired safely |
| P3 | LATENCY | `tool_panel.py:394,995–998,1060` | `subprocess.Popen` on event loop in `FooterPane.on_button_pressed`, `action_open_primary`, `action_open_url` |
| P4 | LATENCY | `widgets/status_bar.py:419,437–444` | `get_css_variables()` call + config dict walk on every `StatusBar.render()` tick |
| P5 | LATENCY | `widgets/status_bar.py:180` | `_get_key_color()` calls `get_css_variables()` on every `HintBar` repaint |
| P6 | REFACTOR | `widgets/status_bar.py:800–804` | `SourcesBar.on_button_pressed` — late `import subprocess` + `Popen` on event loop |
| P7 | LATENCY | `widgets/message_panel.py:190,213,674` | Three independent `get_css_variables()` calls in same mount/update sequence |

---

## P1 — `_save_to_history` async

**File:** `hermes_cli/tui/input/_history.py`

### Background

`_save_to_history` is called from `input/widget.py:410` inside the input submission handler. It runs on the event loop and performs a synchronous `open(..., "a")` write to `~/.hermes_history`. On an SSD this stalls for ~1–5 ms; on slower/network filesystems up to 50 ms.

### Change

Split into two parts:

1. **Sync part** (stays on event loop): in-memory list mutation (`remove` + `append`). Must complete before submission continues so `update_suggestion()` sees the updated history.
2. **Async part** (new `@work(thread=True)` worker): file append only.

```python
# input/_history.py — add to imports:
from textual import work

# Replace _save_to_history with:
def _save_to_history(self, text: str) -> None:
    """Update in-memory history then dispatch file write to thread worker."""
    if not text.strip():
        return
    if text.startswith("/"):
        return
    try:
        self._history.remove(text)
    except ValueError:
        pass
    self._history.append(text)
    self._save_history_to_file(text)  # non-blocking dispatch

@work(thread=True)
def _save_history_to_file(self, text: str) -> None:
    """Append one history entry to disk. Runs off the event loop."""
    try:
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write("\n")
            for line in text.split("\n"):
                f.write(f"+{line}\n")
    except OSError:
        pass
```

**`@work` on mixin methods:** valid in Textual 8.x — the decorator resolves `run_worker` through the host widget's MRO. `HermesInput` inherits from `TextArea` (a `Widget`), so the worker dispatches correctly. This pattern is already used elsewhere in the codebase (e.g. `_app_sessions.py`).

### Test coverage

- `test_history_save_is_nonblocking`: mock `_save_history_to_file`, submit a value, assert `_history` updated synchronously and mock was called.
- `test_history_file_append`: async test, call `_save_to_history`, `await pilot.pause(delay=0.1)`, verify `_HISTORY_FILE` content.
- `test_slash_commands_not_saved`: existing test passes unchanged.

---

## P2 — `render_mermaid` async wiring

**File:** `hermes_cli/tui/math_renderer.py`, `hermes_cli/tui/widgets/code_blocks.py`

### Background

`render_mermaid()` in `math_renderer.py:183` calls `subprocess.run(..., timeout=15)` — up to 15 s blocking. `StreamingCodeBlock._try_render_mermaid_async` (`code_blocks.py:237–239`) is currently a no-op stub (`pass`). Without the thread wiring, any future caller reaching `render_mermaid` on the event loop would freeze the UI for up to 15 s.

### Change

Wire `_try_render_mermaid_async` as a `@work(thread=True)` worker. `render_mermaid` itself is unchanged — it remains a plain synchronous function, appropriate to call from a thread.

```python
# widgets/code_blocks.py — replace the stub:
from textual import work  # already imported elsewhere in file; add if absent

@work(thread=True, exclusive=True, group="mermaid")
def _try_render_mermaid_async(self) -> None:
    """Render mermaid diagram in a thread; mount result via call_from_thread."""
    from hermes_cli.tui.math_renderer import render_mermaid
    path = render_mermaid(self._code_str())
    self.app.call_from_thread(self._on_mermaid_rendered, path)

def _code_str(self) -> str:
    """Return accumulated code lines as a string."""
    return "\n".join(self._display_code_lines())
```

`group="mermaid"` + `exclusive=True` cancels any prior in-flight render on the same widget instance if re-triggered. `_on_mermaid_rendered` is already implemented at `code_blocks.py:241–251` — no change needed there.

**`call_from_thread`** is standard Textual 8.x `App` API, used throughout the codebase (e.g. `_app_sessions.py`, `preview_panel.py`).

**Failure path:** `_on_mermaid_rendered(None)` already returns early — the block keeps its syntax-highlighted view.

### Test coverage

- `test_mermaid_renders_in_thread`: patch `render_mermaid` to record `threading.current_thread()`, call `_try_render_mermaid_async()`, `await pilot.pause(delay=0.1)`, assert the thread was not `threading.main_thread()`.
- `test_mermaid_none_result_is_noop`: patch `render_mermaid` returning `None`, assert no widget mounted.
- `test_mermaid_image_mounted_on_success`: patch returning a `Path`, assert `InlineImage` mounted after `await pilot.pause(delay=0.1)`.

---

## P3 — `subprocess.Popen` threaded in `tool_panel.py`

**File:** `hermes_cli/tui/tool_panel.py`

### Background

Three call sites call `subprocess.Popen` directly from handlers that run on the event loop:

| Line | Method | Call |
|------|--------|------|
| 394 | `FooterPane.on_button_pressed` | `Popen([open_cmd, path])` — artifact chip click |
| 995–998 | `FooterPane.action_open_primary` | `Popen([*shlex.split(editor), paths[0]])` / `Popen([open_cmd, paths[0]])` — fallback branch (lines 980–986 already use the threaded `_open_path_action`, so only the fallback at 992–998 needs fixing) |
| 1060 | `FooterPane.action_open_url` | `Popen([open_cmd, url])` |

`Popen` returns immediately after `fork()`, but the fork syscall itself stalls the event loop for 1–5 ms. `_app_context_menu._open_path_action` already uses `threading.Thread` for the same operation — this fix makes `tool_panel.py` consistent.

### Change

Add `import threading` to tool_panel.py (currently only `import subprocess` is present at line 10). Wrap all three Popen calls in daemon threads:

```python
# Add to top-of-file imports alongside existing `import subprocess`:
import threading

# Line 394 — FooterPane.on_button_pressed, artifact chip:
# BEFORE
subprocess.Popen([open_cmd, path])
# AFTER
threading.Thread(target=lambda: subprocess.Popen([open_cmd, path]), daemon=True).start()

# Lines 994–998 — action_open_primary fallback:
# BEFORE
if editor:
    subprocess.Popen([*shlex.split(editor), paths[0]])
else:
    open_cmd = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([open_cmd, paths[0]])
# AFTER
if editor:
    _cmd = [*shlex.split(editor), paths[0]]
else:
    open_cmd = "open" if sys.platform == "darwin" else "xdg-open"
    _cmd = [open_cmd, paths[0]]
threading.Thread(target=lambda: subprocess.Popen(_cmd), daemon=True).start()

# Line 1060 — action_open_url:
# BEFORE
subprocess.Popen([open_cmd, url])
# AFTER
threading.Thread(target=lambda: subprocess.Popen([open_cmd, url]), daemon=True).start()
```

Lambda capture: use a named variable (`_cmd`, `path`, `url`) to avoid late-binding closure bugs.

### Test coverage

- `test_action_open_url_nonblocking`: patch `subprocess.Popen`, call `action_open_url` with a wired URL artifact, assert `Popen` was called and no event-loop blocking occurred.
- Existing open/artifact tests continue to pass.

---

## P4 — `StatusBar.render()` CSS variable + config caching

**File:** `hermes_cli/tui/widgets/status_bar.py`

### Background

`StatusBar.render()` performs two per-tick operations whose results rarely change:

1. **Line 419:** `_vars = getattr(app, "get_css_variables", lambda: {})()` — triggers a full theme dict merge on every render. `StatusBar` refreshes on 14+ reactive watches plus the spinner pulse (7 Hz), so `get_css_variables()` is called ~7–15× per second for data that only changes when the user runs `/skin`.

2. **Lines 437–444:** Three-level attribute walk to read display config:
   ```python
   _cli = getattr(app, "cli", None)
   _display_cfg = getattr(_cli, "_cfg", {}).get("display", {})
   ```
   This also runs on every render, for data that changes only when the user edits config.

### Change

Cache both in `on_mount`; expose `_refresh_caches()` for invalidation on skin change.

```python
class StatusBar(PulseMixin, Widget):

    def on_mount(self) -> None:
        # ... existing watch registrations ...
        self._cached_css_vars: dict[str, str] = {}
        self._cached_display_cfg: dict = {}
        self._refresh_caches()
        # ... rest of on_mount unchanged ...

    def _refresh_caches(self) -> None:
        """Re-read theme and config. Called on mount and on skin/config change."""
        try:
            self._cached_css_vars = self.app.get_css_variables()
        except Exception:
            self._cached_css_vars = {}
        try:
            _cli = getattr(self.app, "cli", None)
            if _cli is not None:
                self._cached_display_cfg = getattr(_cli, "_cfg", {}).get("display", {})
            else:
                self._cached_display_cfg = getattr(self.app, "_cfg", {}).get("display", {})
        except Exception:
            self._cached_display_cfg = {}

    def render(self) -> RenderResult:
        _vars = self._cached_css_vars           # was: get_css_variables() call
        _display_cfg = self._cached_display_cfg  # was: three-level getattr chain
        # ... rest of render unchanged ...
```

**Cache invalidation** in `_app_theme.py` apply_skin handler (alongside existing `_hint_cache.clear()` and `sb._idle_tips_cache = None`):

```python
# _app_theme.py — in the skin-change path that already clears _hint_cache:
try:
    sb = self.query_one(StatusBar)
    sb._idle_tips_cache = None
    sb._refresh_caches()          # ← add after existing clears
except NoMatches:
    pass
```

### Test coverage

- `test_statusbar_render_uses_cache`: after `on_mount`, call `render()`, assert `get_css_variables` is not called again.
- `test_statusbar_cache_invalidated_on_skin_change`: trigger `apply_skin`, assert `_cached_css_vars` is updated.

---

## P5 — `HintBar._get_key_color()` caching

**File:** `hermes_cli/tui/widgets/status_bar.py` (`HintBar` class)

### Background

`_get_key_color()` (line 180) calls `self.app.get_css_variables()` on every non-shimmer repaint. `HintBar` repaints on every `watch_hint` change (at streaming rates) and on resize. The returned color changes only when the skin changes.

### Change

Cache in `__init__` (default) and `on_mount` (first real read); invalidate on skin change.

```python
class HintBar(Widget):

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        # ... existing attrs ...
        self._cached_key_color: str = "#5f87d7"  # default until on_mount

    def on_mount(self) -> None:
        self._cached_key_color = self._get_key_color()

    def _get_key_color(self) -> str:
        """Read key badge color from CSS variables. Use _cached_key_color in render()."""
        try:
            v = self.app.get_css_variables()
            return v.get("primary", "#5f87d7")
        except Exception:
            return "#5f87d7"

    def _invalidate_color_cache(self) -> None:
        """Re-read key color after a skin change."""
        self._cached_key_color = self._get_key_color()

    def render(self) -> RenderResult:
        # All branches that previously called _get_key_color():
        key_color = self._cached_key_color   # ← use cached value
        hints = _hints_for(self._phase, key_color)
        # ... rest unchanged ...
```

**Cache invalidation** in `_app_theme.py` `apply_skin()`. `HintBar` is not currently in the import at line 36. Add it, then add an invalidation block after the StatusBar block (after line 48):

```python
# _app_theme.py line 36 — extend to include HintBar:
from hermes_cli.tui.widgets import _hint_cache, StatusBar, HintBar, StreamingCodeBlock

# After the StatusBar try/except block:
try:
    hb = self.query_one(HintBar)  # type: ignore[attr-defined]
    hb._invalidate_color_cache()
except NoMatches:
    pass
```

### Test coverage

- `test_hintbar_render_no_css_call`: after `on_mount`, call `render()`, assert `get_css_variables` not called.
- `test_hintbar_color_updated_on_skin_change`: trigger `apply_skin`, assert `_cached_key_color` changed.

---

## P6 — `SourcesBar.on_button_pressed` — late import + threaded Popen

**File:** `hermes_cli/tui/widgets/status_bar.py` (`SourcesBar`)

### Background

`on_button_pressed` (lines 800–804) has `import subprocess` inside the handler body (late import overhead on every click) and calls `subprocess.Popen` on the event loop. Both `subprocess` and `sys` are used earlier in the file and should be imported at module level.

### Change

```python
# status_bar.py — add to module-level imports:
import subprocess
import threading
# sys is already imported at module level

# SourcesBar.on_button_pressed — remove the late import, wrap Popen:
def on_button_pressed(self, event: "Any") -> None:
    event.stop()
    url = self._urls.get(event.button.id or "", "")
    if url:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        _url = url  # capture for closure
        threading.Thread(
            target=lambda: subprocess.Popen([opener, _url]), daemon=True
        ).start()
```

### Test coverage

Existing click tests cover URL lookup correctness; no additional tests needed.

---

## P7 — `message_panel.py` repeated `get_css_variables()` in repeatable methods

**File:** `hermes_cli/tui/widgets/message_panel.py`

### Background

Three methods in `message_panel.py` call `self.app.get_css_variables()`, each in a separate method on a separate class:

| Line | Class | Method | Call frequency |
|------|-------|--------|----------------|
| 190 | `ReasoningPanel` | `on_mount` | Once per mount |
| 213 | `ReasoningPanel` | `_update_collapsed_stub` | Called on every collapse/expand |
| 674 | `_EchoBullet` | `on_mount` | Once per mount |

Lines 190 and 674 are fine — single calls in `on_mount`. The concern is **line 213**: `_update_collapsed_stub` can be called multiple times (every time the reasoning panel is collapsed/expanded), calling `get_css_variables()` each time for a value (`primary` color) that doesn't change within a session except on skin swap.

### Change

Cache the skin vars dict in `ReasoningPanel` and `_EchoBullet` instances, following the same pattern as P4/P5. `_update_collapsed_stub` reads from the cache instead of calling `get_css_variables()` live.

```python
# ReasoningPanel.on_mount (line 186):
def on_mount(self) -> None:
    from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ReasoningFlowEngine
    self._cached_css_vars: dict[str, str] = {}
    try:
        self._cached_css_vars = self.app.get_css_variables()
    except Exception:
        pass
    if MARKDOWN_ENABLED:
        engine = ReasoningFlowEngine(panel=self)
        engine._skin_vars = self._cached_css_vars   # ← use cached
        engine._pygments_theme = self._cached_css_vars.get("preview-syntax-theme", "monokai")
        self._reasoning_engine = engine

# ReasoningPanel._update_collapsed_stub (line 209):
def _update_collapsed_stub(self) -> None:
    n = len(self._plain_lines)
    try:
        k = self._cached_css_vars.get("primary", "#5f87d7")   # ← use cached
    except (AttributeError, Exception):
        k = "#5f87d7"
    # ... rest unchanged ...
```

Add `_refresh_skin_cache()` to `ReasoningPanel` and call it from `_app_theme.py` `apply_skin` alongside P4/P5 invalidations.

`_EchoBullet.on_mount` (line 672) is already calling `get_css_variables()` once at mount time and storing the result in instance attrs — this is already the correct pattern and needs no change.

### Test coverage

No behavior change — existing tests pass unchanged. No new tests needed.

---

## Implementation order

1. P1 (`_save_to_history` async) — highest user-visible impact
2. P3 (Popen threaded, 3 sites) — trivial
3. P6 (SourcesBar) — trivial
4. P4 + P5 (CSS var caching) — linked, do together; update `_app_theme.py` invalidation in same commit
5. P7 (message_panel dedup) — trivial
6. P2 (mermaid wiring) — last; requires async testing

---

## Tests summary

| ID | New tests | Notes |
|----|-----------|-------|
| P1 | 3 | History save async, file append, slash not saved |
| P2 | 3 | Thread dispatch, None noop, image mount |
| P3 | 1 | Open URL nonblocking |
| P4 | 2 | Cache used in render, invalidated on skin |
| P5 | 2 | Cache used in render, invalidated on skin |
| P6 | 0 | Covered by existing click tests |
| P7 | 0 | No behavior change |
| **Total** | **11** | |
