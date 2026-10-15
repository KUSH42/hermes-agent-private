# StatusBar — CWD Display Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** CWD-1..CWD-4
**Test file:** `tests/tui/test_cwd_statusbar.py`
**Estimated tests:** 17

---

## Summary

Show the basename of the current working directory in the StatusBar, immediately before
the model name, separated by `·`. When the agent runs a bash command that changes directory
(e.g. `cd /foo`, `cd ..`, `cd $HOME`), the display updates instantly as the command
completes — no page reload or restart required.

The CWD also **persists between bash calls**: if the agent runs `cd /foo` then `ls`,
the `ls` runs in `/foo`. This is correct semantics for a bash passthrough session.

Changes touch three files:
- `app.py` — adds `status_cwd` reactive
- `tui/services/bash_service.py` — persistent CWD state, shell wrapping, marker extraction
- `widgets/status_bar.py` — renders basename, flash-on-change

---

## CWD-1 — `HermesApp.status_cwd` reactive

### Problem

`HermesApp` has no reactive tracking the working directory. StatusBar has no source of
truth to render from, and there is no mechanism for BashService to push a CWD update
into the display layer.

`app.py` lines 314–328: all status bar reactives defined here; `status_cwd` is absent.

### Fix

Add to `HermesApp` alongside the other status reactives (after `status_model`, ~line 315):

```python
# CWD-1: current working directory — updated by BashService after each command
status_cwd: reactive[str] = reactive("")
```

In `HermesApp._set_workspace_tracker()` (app.py ~line 1051), this method runs on the
event loop (dispatched via `call_from_thread` from the `@work(thread=True)` worker),
so reactive writes are safe here. Add after `self._git_poller = poller`:

```python
import os as _os
self.status_cwd = _os.getcwd()
```

`os.getcwd()` is called once during startup workspace resolution. `_os` is a local
import because `os` is not at module level in `app.py` (the workspace worker already
uses the same `import os as _os` pattern at line 1030). The reactive stores the
**full path**; basename conversion happens only in the renderer.

### Tests (2)

- `test_status_cwd_initial_value` — call `_set_workspace_tracker(stub_tracker, stub_poller)`
  on a stub app; `app.status_cwd` equals `os.getcwd()`
- `test_status_cwd_is_reactive` — `HermesApp.status_cwd` is a `reactive[str]` (check
  via `isinstance(HermesApp.__dict__["status_cwd"], reactive)`)

---

## CWD-2 — BashService persistent CWD + command wrapping

### Problem

`BashService._exec_sync()` (`tui/services/bash_service.py:49`) runs each command with
`subprocess.Popen(shlex.split(cmd), ...)` — no `cwd=` kwarg, no shell, no way to
capture the final directory after a `cd`. Consecutive commands all start from the
app-process CWD; a `cd` in one command has no effect on the next.

### Fix

**2a — persistent `_bash_cwd` field**

In `BashService.__init__`, add:

```python
self._bash_cwd: str = os.getcwd()
```

**2b — sentinel constant**

At module level in `bash_service.py`:

```python
_CWD_SENTINEL = "HERMES_CWD_8f7e2a1b="
```

The value is long and random-looking; collision with real command output is negligible.

**2c — shell wrapping**

Replace the entire `shlex.split` + direct-exec path with a shell invocation. The
current code has two separate concerns to handle:

1. The `try: args = shlex.split(cmd) except ValueError` block (lines 57-64) — remove
   entirely. `sh -c` handles quoting itself; malformed quotes become shell syntax errors
   (exit non-zero) rather than Python exceptions.

2. The `Popen(args, ...)` call (lines 68-76) — replace with the shell-wrapped version
   below.

New `_exec_sync` Popen setup (replaces both sections above):

```python
# Wrap in sh -c so that:
#   1. Shell features (pipes, redirects, &&) work correctly
#   2. We can append a pwd probe to capture the final CWD after any cd
wrapped = (
    f"{{ {cmd}; }}; "
    f"__ex=$?; "
    f"printf '%s%s\\n' '{_CWD_SENTINEL}' \"$(pwd)\"; "
    f"exit \"$__ex\""
)
self._proc = subprocess.Popen(
    ["sh", "-c", wrapped],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    encoding="utf-8",
    errors="replace",
    start_new_session=True,      # own process group → killpg works (unchanged)
    cwd=self._bash_cwd,          # ← persistent CWD
)
```

`cmd0` is no longer needed (it was used only in the `except FileNotFoundError` display
message; with `sh -c`, `FileNotFoundError` means `sh` itself is missing, which is a
system configuration error — the existing `except FileNotFoundError` block can be
simplified to `block.push_line("[error] sh not found")`).

Also remove `import shlex` from `bash_service.py` — it is no longer used after the
`shlex.split` call is removed.

**2d — marker extraction in the reader loop**

Replace the simple `for line in self._proc.stdout` loop:

```python
_extracted_cwd: str | None = None
for line in self._proc.stdout:
    raw = line.rstrip("\n")
    if raw.startswith(_CWD_SENTINEL):
        _extracted_cwd = raw[len(_CWD_SENTINEL):]
        continue  # do NOT push to display
    self.app.call_from_thread(block.push_line, raw)
```

**2e — `_finalize` signature extended**

```python
def _finalize(
    self,
    block: "BashOutputBlock",
    exit_code: int,
    elapsed: float,
    new_cwd: str | None = None,
) -> None:
    self._running = False
    if new_cwd:
        self._bash_cwd = new_cwd
        self.app.status_cwd = new_cwd   # reactive → triggers StatusBar refresh
    block.mark_done(exit_code, elapsed)
```

The `call_from_thread` call that dispatches `_finalize` passes `_extracted_cwd`:

```python
self.app.call_from_thread(
    self._finalize, block, exit_code, elapsed, _extracted_cwd
)
```

### Behavior table

| Command | `_bash_cwd` before | extracted CWD | `status_cwd` after | next command starts in |
|---------|-------------------|---------------|---------------------|------------------------|
| `cd /tmp` | `/home/xush/...` | `/tmp` | `/tmp` | `/tmp` |
| `ls -la` | `/tmp` | `/tmp` | `/tmp` (unchanged) | `/tmp` |
| `cd ..` | `/tmp` | `/` | `/` | `/` |
| `echo hi` (no `cd`) | `/foo` | `/foo` | `/foo` (unchanged) | `/foo` |
| malformed `cd '` | any | None (sentinel not printed — sh syntax error) | unchanged | unchanged |

### Tests (6)

- `test_cwd_marker_stripped_from_display` — marker line does not appear in `block.push_line` calls
- `test_cwd_extracted_from_sentinel` — `_finalize` receives the path that followed `_CWD_SENTINEL`
- `test_status_cwd_updated_on_finalize` — `app.status_cwd` equals extracted CWD after `_finalize`
- `test_bash_cwd_persists_between_calls` — after `_finalize` with `/tmp`, a second `_exec_sync` call passes `cwd="/tmp"` to `Popen`
- `test_sh_c_invocation` — `Popen` is called with `["sh", "-c", ...]` not `shlex.split(cmd)`
- `test_no_cwd_update_on_no_sentinel` — if command produces no sentinel line, `app.status_cwd` is not written

---

## CWD-3 — StatusBar basename display

### Problem

`StatusBar.render()` (status_bar.py:529) has no CWD segment. The left-hand side of the
bar shows model name but nothing about where the agent is operating.

### Fix

Read `status_cwd` at the top of `render()` alongside `model` (~line 578):

```python
_raw_cwd = str(getattr(app, "status_cwd", ""))
cwd_basename = os.path.basename(_raw_cwd) or _raw_cwd  # fallback for root "/"
```

Inject into each width branch, **prepended before the model name**, separated by `·`.

The actual branch conditions in `render()` (line ~662):
- **`width < 40 or (compact and width < 70)`** (minimal / compact+narrow): omit CWD — too cramped.
- **`width < 60`** (narrow, ~line 674): prepend CWD.
- **`else`** (full, ~line 688): prepend CWD.

In both the narrow and full branches, insert before the model append:

```python
if cwd_basename:
    t.append(cwd_basename, style=_cwd_style)
    t.append(" · ", style="dim")
```

`_cwd_style` is defined just above the width branches:

```python
_cwd_age = _time.monotonic() - getattr(self, "_cwd_changed_at", 0.0)
_cwd_style = "bold" if _cwd_age < 2.0 else "dim"
```

`os` is **not** currently imported in `status_bar.py` — add `import os` after `import sys`
(line 9). Without this the basename call will NameError at runtime.

### Behavior table

| `status_cwd` | `width` / mode | Rendered prefix |
|---|---|---|
| `""` | any | (nothing) |
| `/home/xush/.hermes/hermes-agent` | ≥40, not compact-narrow | `hermes-agent · ` (dim) |
| `/` | ≥40, not compact-narrow | `/ · ` (dim) |
| any | <40 | (omitted) |
| any | compact + width<70 | (omitted) |
| `/tmp` (just changed) | ≥40, not compact-narrow | `tmp · ` (**bold**, 2s) |

### Tests (5)

- `test_cwd_basename_shown_in_full_width` — `render()` with `width=80`, `status_cwd="/home/xush/.hermes/hermes-agent"` contains `"hermes-agent"`
- `test_cwd_hidden_in_narrow` — `render()` with `width=30` does not contain cwd basename
- `test_cwd_hidden_in_compact_narrow` — `render()` with `compact=True, width=65` (triggers compact+narrow branch) does not contain cwd basename
- `test_cwd_separator_style` — output contains `" · "` between `cwd_basename` and model
- `test_cwd_root_slash` — `status_cwd="/"` renders `"/"` (basename fallback)

---

## CWD-4 — StatusBar watcher + flash animation

### Problem

Without a watcher, StatusBar will not repaint when `status_cwd` changes — the reactive
triggers no `refresh()`. There is also no flash to make the change visible.

### Fix

In `StatusBar.on_mount()`, immediately after the `status_model` watcher (~line 476),
mirror the `_model_changed_at` pattern:

```python
# CWD-4: track CWD change time for flash-then-dim behaviour
self._cwd_changed_at: float = 0.0
self.watch(app, "status_cwd", self._on_cwd_change)
```

New handler (mirrors `_on_model_change`):

```python
def _on_cwd_change(self, _cwd: str = "") -> None:
    self._cwd_changed_at = _time.monotonic()
    self.refresh()
    self.set_timer(2.1, self.refresh)  # re-dim after 2s
```

`_cwd_style` in `render()` (CWD-3) reads `_cwd_changed_at` to decide bold vs dim.

### Tests (4)

- `test_cwd_change_triggers_refresh` — setting `app.status_cwd` causes `StatusBar.refresh()` call
- `test_cwd_bold_immediately_after_change` — `_cwd_style == "bold"` when `_cwd_changed_at` is `now`
- `test_cwd_dim_after_two_seconds` — `_cwd_style == "dim"` when `_cwd_changed_at` is `now - 3.0`
- `test_cwd_no_flash_on_empty` — if `status_cwd == ""`, `_cwd_style` is irrelevant (CWD segment absent)

---

## Implementation order

1. **CWD-1** first — adds the reactive that CWD-2 and CWD-4 depend on
2. **CWD-2** second — BashService changes are self-contained; tests can run headlessly
3. **CWD-4** third — watcher + flash; requires reactive from CWD-1
4. **CWD-3** last — rendering depends on reactive (CWD-1) and `_cwd_changed_at` (CWD-4)

---

## Test file layout

```python
# tests/tui/test_cwd_statusbar.py

class TestCWD1AppReactive:          # 2 tests
class TestCWD2BashService:          # 6 tests
class TestCWD3StatusBarRender:      # 5 tests  (hidden_in_narrow, hidden_in_compact_narrow, full_width, separator, root_slash)
class TestCWD4StatusBarWatcher:     # 4 tests
# Total: 17 tests
```

All tests use `types.SimpleNamespace` app stubs or targeted `MagicMock` instances.
No full `HermesApp` runs — use `PropertyMock` for reactive attributes where needed
(see `feedback_textual_property_mock.md` for the `_IsolatedSubclass` pattern).
