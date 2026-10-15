# TUI — Crush Easy-Wins Spec

**Source**: Audit of `~/Documents/prog/crush` (Bubbletea Go AI agent)  
**Date**: 2026-04-20 (rev 2)  
**Scope**: 4 easy features ported from Crush's UX vocabulary  
**Target**: ~46 new tests

---

## Feature A — Context-Window % Meter

### Goal
Show live context consumption (prompt + completion tokens ÷ model context window × 100) in the status bar footer. Color-coded: green < 50 %, amber 50–80 %, red > 80 %.

### Design

**App reactive**
- `HermesApp` gains `context_pct: reactive[float] = 0.0`. Value 0.0 means "unknown" (segment hidden).

**StatusBar**
- `StatusBar.on_mount` already registers watchers via `self.watch(app, attr, callback)` — add `context_pct` to the watched set, triggering `self.refresh()`.
- `StatusBar.render()` appends a `▕ NNN%` segment when `app.context_pct > 0`:
  - Color via CSS vars: `$success-color` < 50 %, `$warning-color` 50–80 %, `$error-color` > 80 %.
  - Format: `f"{pct:.0f}%"` — no decimal, no spaces around `%`.
  - Segment is omitted entirely when `context_pct == 0` (unknown) or `display.context_pct = false`.

**cli.py update hook**
Usage data is available at the end of each streaming turn on the `agent` object:
- `agent.session_prompt_tokens` (int) — cumulative prompt tokens
- `agent.session_completion_tokens` (int) — cumulative completion tokens

Hook into the existing `_push_tui_status()` method (cli.py ~line 1949), which is already called at each turn boundary. Add after the existing status pushes:
```python
_total = (getattr(agent, "session_prompt_tokens", 0) or 0) + \
         (getattr(agent, "session_completion_tokens", 0) or 0)
_ctx_w = _model_context_window(getattr(agent, "model", "") or "")
if _ctx_w > 0 and _total > 0:
    tui.call_from_thread(setattr, tui, "context_pct", _total / _ctx_w * 100)
```

**Model context window map**
Add `hermes_cli/config.py`:
```python
_MODEL_CONTEXT_WINDOW: dict[str, int] = {
    "claude-opus-4":       200_000,
    "claude-sonnet-4":     200_000,
    "claude-haiku-4":      200_000,
    # legacy
    "claude-3-5-sonnet":   200_000,
    "claude-3-5-haiku":    200_000,
    "claude-3-opus":       200_000,
}

def _model_context_window(model: str) -> int:
    """Return context window size for model, 200_000 for unknown claude models, 0 if not claude."""
    for prefix, size in _MODEL_CONTEXT_WINDOW.items():
        if model.startswith(prefix):
            return size
    if "claude" in model.lower():
        return 200_000
    return 0
```
Export `_model_context_window` from `config.py` for use in cli.py.

**Config flag**
`display.context_pct: bool = true` in `DEFAULT_CONFIG` — gates the StatusBar segment. When false, segment is omitted even if `context_pct > 0`.

### Files
- `hermes_cli/tui/widgets.py §StatusBar.on_mount/render` — watch `context_pct`, add segment
- `hermes_cli/tui/app.py` — `context_pct: reactive[float]`
- `hermes_cli/config.py` — `_MODEL_CONTEXT_WINDOW` map + `_model_context_window()` + `display.context_pct`
- `cli.py §_push_tui_status` — compute pct, call `setattr` via `call_from_thread`

### Tests (12)
- StatusBar renders `"42%"` when `app.context_pct = 42.0`
- StatusBar renders `"100%"` when `app.context_pct = 100.0`
- Segment uses success color (string contains success-color var or resolved color) at 30 %
- Segment uses warning color at 65 %
- Segment uses error color at 85 %
- Segment absent when `context_pct = 0.0`
- Segment absent when `display.context_pct = false` (even with `context_pct = 50.0`)
- `_model_context_window("claude-sonnet-4-6")` → 200 000
- `_model_context_window("claude-haiku-4-5")` → 200 000
- `_model_context_window("gpt-4")` → 0 (not claude)
- `_model_context_window("claude-unknown-model")` → 200 000 (fallback)
- Setting `app.context_pct` triggers StatusBar refresh (mock watch callback fires)

---

## Feature B — OSC 9;4 Terminal Progress Bar

### Goal
While the agent is running, emit an indeterminate OS-level progress bar visible in the terminal tab bar / dock badge / taskbar. Emitted as raw OSC escape sequences — no Textual rendering involved.

### Design

**OSC protocol**
```
\x1b]9;4;3;\x07   # indeterminate start  (mode=3)
\x1b]9;4;0;\x07   # clear / done         (mode=0)
```

**Terminal detection**
Check env vars for known-compatible terminals:
- `$TERM_PROGRAM` ∈ `{"ghostty", "iterm.app", "rio", "wezterm"}` (case-insensitive)
- `$WT_SESSION` is set (Windows Terminal)

Do **not** use `$VTE_VERSION` — GNOME Terminal uses VTE but does NOT support OSC 9;4.

Override: `$HERMES_OSC_PROGRESS=1` force-enable; `$HERMES_OSC_PROGRESS=0` force-disable.

**New module `hermes_cli/tui/osc_progress.py`**
```python
def is_supported() -> bool: ...        # detection logic above
def osc_progress_start() -> None: ...  # write \x1b]9;4;3;\x07 to terminal fd
def osc_progress_end() -> None: ...    # write \x1b]9;4;0;\x07 to terminal fd
```

Write pattern: `os.write(sys.stdout.fileno(), seq.encode())` — consistent with existing `osc52_probe.py` (line 47) and Kitty graphics sequences already written to stdout during live TUI session. Both functions are no-ops when `not is_supported()`.

**App integration**
`HermesApp.watch_agent_running`:
- `True` → `osc_progress_start()` (if `display.osc_progress` is enabled)
- `False` → `osc_progress_end()` (if `display.osc_progress` is enabled)

Config: `display.osc_progress: bool = true` — gates the feature.

### Files
- `hermes_cli/tui/osc_progress.py` (new)
- `hermes_cli/tui/app.py §watch_agent_running`
- `hermes_cli/config.py §display.osc_progress`

### Tests (10)
- `is_supported()` true for each of `ghostty`, `iterm.app`, `rio`, `wezterm` (as `TERM_PROGRAM`)
- `is_supported()` true when `WT_SESSION` is set
- `is_supported()` false for `TERM_PROGRAM="xterm"` with no `WT_SESSION`
- `HERMES_OSC_PROGRESS=1` forces true regardless of `TERM_PROGRAM`
- `HERMES_OSC_PROGRESS=0` forces false regardless of `TERM_PROGRAM`
- `osc_progress_start()` writes `b"\x1b]9;4;3;\x07"` (capture `os.write`)
- `osc_progress_end()` writes `b"\x1b]9;4;0;\x07"` (capture `os.write`)
- `watch_agent_running(True)` calls `osc_progress_start` when supported + config enabled
- `watch_agent_running(False)` calls `osc_progress_end` when supported + config enabled
- Both are no-ops when `display.osc_progress = false`

---

## Feature C — Desktop Notification on Task Complete

### Goal
When the agent finishes a long-running turn, fire a native desktop notification (title: "Hermes", body: first line of last assistant message or "Task complete").

### Design

**New module `hermes_cli/tui/desktop_notify.py`**
```python
def notify(title: str, body: str) -> None: ...
```
Backend selection (checked at call time via `shutil.which`):
1. `notify-send` (Linux): `subprocess.Popen(["notify-send", title, body], ...)`
2. `osascript` (macOS): arguments via `-e` with Python `repr()` escaping to avoid injection:
   ```python
   script = f"display notification {body!r} with title {title!r}"
   subprocess.Popen(["osascript", "-e", script], ...)
   ```
   Using `repr()` wraps the strings in single-quoted Python repr — but `repr()` produces Python string syntax not AppleScript. Correct approach: use `json.dumps(s)` to produce a double-quoted JSON string, which AppleScript accepts:
   ```python
   import json
   script = f"display notification {json.dumps(body)} with title {json.dumps(title)}"
   subprocess.Popen(["osascript", "-e", script], ...)
   ```
3. Silent no-op when neither tool found or on unsupported platforms.

All `subprocess.Popen` calls use `daemon=True` thread wrapping (not blocking the event loop):
```python
import threading
def notify(title: str, body: str) -> None:
    def _run():
        # detect + call backend
    threading.Thread(target=_run, daemon=True).start()
```

**App integration (`watch_agent_running(False)`)**
- Guard: `display.desktop_notify` must be `true` (default: `false` — opt-in).
- Guard: elapsed turn time > `display.notify_min_seconds` (default `10.0`).
- Turn start: `_turn_start_time: float = 0.0` set via `time.monotonic()` in `watch_agent_running(True)`.
- Body: first non-empty line of `_last_assistant_text: str = ""` (see below), or fallback `"Task complete"`.

**`_last_assistant_text` mechanism**
`HermesApp` gains `_last_assistant_text: str = ""`. Updated on the event loop thread from `ResponseFlowEngine`. Add an `on_prose_line` callback hook:
- `ResponseFlowEngine.__init__` gains `_prose_callback: Callable[[str], None] | None = None`.
- In `_commit_line()` (the method that writes a finalized prose line to the RichLog), call `self._prose_callback(line)` if set.
- `MessagePanel.on_mount()` (which already creates `ResponseFlowEngine`) sets `engine._prose_callback = lambda line: setattr(app, "_last_assistant_text", line)` so each committed prose line updates the app attr. This is safe — `_commit_line` runs on the event loop thread.

**Notification sound**
Optional sound played alongside the notification, controlled by two config keys:
- `display.notify_sound: bool = false` — opt-in (default silent).
- `display.notify_sound_name: str = "Glass"` — sound identifier (platform-specific):
  - macOS: AppleScript sound name appended to the `display notification` command:
    `display notification ... sound name "Glass"` (any macOS system sound name works).
  - Linux: `canberra-gtk-play --id=message-new-instant` (freedesktop sound theme) if
    available; fallback `paplay /usr/share/sounds/freedesktop/stereo/message.oga`;
    `notify_sound_name` is ignored on Linux (always uses theme default).
  - Sound plays in the same daemon thread as the notification.

**Config**
`display.desktop_notify: bool = false` (opt-in), `display.notify_min_seconds: float = 10.0`,
`display.notify_sound: bool = false`, `display.notify_sound_name: str = "Glass"`.

### Files
- `hermes_cli/tui/desktop_notify.py` (new)
- `hermes_cli/tui/app.py §watch_agent_running` — elapsed check, fire notify, `_last_assistant_text`, `_turn_start_time`
- `hermes_cli/tui/response_flow.py §ResponseFlowEngine` — `_prose_callback` + call in `_commit_line`
- `hermes_cli/tui/widgets.py §MessagePanel.on_mount` — wire callback to app attr
- `hermes_cli/config.py §display.desktop_notify/notify_min_seconds/notify_sound/notify_sound_name`

### Tests (12)
- `notify()` invokes `notify-send` with title and body as separate args (no shell injection)
- `notify()` invokes `osascript -e "display notification ..."` with `json.dumps`-escaped strings
- `notify()` is silent no-op when neither `notify-send` nor `osascript` found
- `notify()` executes in daemon thread (does not block caller)
- `watch_agent_running(False)` fires notify when elapsed > threshold and `desktop_notify = true`
- `watch_agent_running(False)` suppresses notify when elapsed < threshold
- `watch_agent_running(False)` suppresses notify when `desktop_notify = false`
- `_turn_start_time` set via `time.monotonic()` in `watch_agent_running(True)`
- Notification body uses `_last_assistant_text` first line when non-empty
- Notification body falls back to `"Task complete"` when `_last_assistant_text` is empty
- `_prose_callback` wired in `MessagePanel.on_mount` updates `app._last_assistant_text`
- osascript body with embedded quotes is properly escaped (no injection)
- `notify_sound=true` adds `sound name` to macOS osascript command
- `notify_sound=true` on Linux invokes `canberra-gtk-play` (or `paplay` fallback)
- `notify_sound=false` plays no sound on either platform

---

## Feature D — Permission-Skip ("Yolo") Visual Indicator + Runtime Toggle

### Goal
When YOLO mode (all permissions auto-approved) is active, show a persistent visual cue in the input chevron and status bar badge. Prevents the user forgetting they are in unrestricted mode. YOLO mode can be toggled at runtime via `/yolo` command, and the visual indicator must track the live state.

### Design

**YOLO mode mechanism (existing)**
- `HERMES_YOLO_MODE` env var: `"1"` = active, unset / `"0"` = inactive.
- `--yolo` CLI flag: sets `os.environ["HERMES_YOLO_MODE"] = "1"` at startup (`hermes_cli/main.py:647`).
- `/yolo` TUI command: `_toggle_yolo` function (`cli.py:6450`) already mutates `os.environ["HERMES_YOLO_MODE"]`.

**App reactive**
`HermesApp` gains `yolo_mode: reactive[bool] = False`.
- Set at startup: `self.yolo_mode = os.environ.get("HERMES_YOLO_MODE") == "1"`.
- `_toggle_yolo` in `cli.py` already flips the env var — also add:
  ```python
  tui.call_from_thread(setattr, tui, "yolo_mode", new_value)
  ```
  after mutating the env var, so the reactive stays in sync.

**Input chevron**
The chevron is `Static("❯ ", id="input-chevron")` composed in `HermesApp.compose()` (app.py:525), not part of `HermesInput`. `watch_yolo_mode(value)` on `HermesApp`:
- `True`: `self.query_one("#input-chevron").add_class("--yolo-active")`
- `False`: `self.query_one("#input-chevron").remove_class("--yolo-active")`

The existing `_CHEVRON_PHASE_CLASSES` frozenset is unrelated (controls agent state phases). `--yolo-active` is a separate, persistent class that coexists with phase classes.

**StatusBar**
`StatusBar.on_mount` already watches app reactives. Add `yolo_mode` to watched set.
`StatusBar.render()`: when `app.yolo_mode` is True, prepend `⚡ YOLO  ` segment in `$warning-color bold` before other segments (including in browse mode).

**TCSS**
```css
#input-chevron.--yolo-active {
    color: $warning-color;
}
```

**Config**: no new config — pure runtime state from env var.

### Files
- `hermes_cli/tui/app.py` — `yolo_mode: reactive[bool]`, set at startup, `watch_yolo_mode`, toggle `#input-chevron` class
- `hermes_cli/tui/widgets.py §StatusBar.on_mount/render` — watch `yolo_mode`, add segment
- `hermes_cli/tui/hermes.tcss` — `#input-chevron.--yolo-active` rule
- `cli.py §_toggle_yolo` — add `tui.call_from_thread(setattr, tui, "yolo_mode", new_value)`

### Tests (12)
- `yolo_mode = True` → `#input-chevron` has class `--yolo-active`
- `yolo_mode = False` → class absent
- StatusBar includes `"YOLO"` text when `yolo_mode = True`
- StatusBar excludes `"YOLO"` when `yolo_mode = False`
- `⚡` appears in StatusBar yolo segment
- CSS rule `#input-chevron.--yolo-active` declared in TCSS (parse check)
- `HERMES_YOLO_MODE=1` at app init sets `yolo_mode = True`
- `HERMES_YOLO_MODE` unset / `"0"` at app init leaves `yolo_mode = False`
- Runtime toggle: `_toggle_yolo` calls `call_from_thread(setattr, tui, "yolo_mode", ...)` with new value
- Toggling `yolo_mode` True→False removes `--yolo-active` from chevron and clears StatusBar badge
- `--yolo-active` class coexists with phase classes (does not clear `_CHEVRON_PHASE_CLASSES` members)
- StatusBar yolo segment present in browse mode as well as normal mode

---

## Implementation Order

1. **B** (OSC progress) — pure I/O, no DOM changes, easy isolation
2. **C** (desktop notify) — tiny module + small `response_flow.py` hook
3. **A** (context meter) — StatusBar segment + `_push_tui_status` wiring
4. **D** (yolo indicator) — reactive + CSS + `_toggle_yolo` sync

Each feature independently mergeable. No cross-feature dependencies.

---

## Non-Goals

- iTerm2 badge text content (beyond progress state)
- Cross-process `notify-send` retry / queuing
- Context meter in non-TUI (`--no-tui`) mode
- GNOME Terminal OSC progress (VTE does not support OSC 9;4)
