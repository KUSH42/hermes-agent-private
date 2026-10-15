# Bash Passthrough Mode — Spec

**Branch**: `feat/bash-passthrough`  
**Status**: DRAFT  
**Date**: 2026-04-22

---

## 1. Overview

Typing `!` as the first character in the input bar enters **bash-passthrough mode**. Pressing Enter executes the remainder as a shell command. Output streams into the OutputPanel as a styled `BashOutputBlock` — bypassing the AI agent entirely.

**Scope:**
- Shell commands run via `subprocess.Popen` (no `shell=True`; command split via `shlex.split`), stdout+stderr merged, streamed line-by-line
- No agent involvement — pure local shell execution
- Command saved to history with `!` prefix (intentional — re-runnable via arrow keys)
- Running command killable with Ctrl+C (full process group kill)

---

## 2. Input Widget — Visual Mode Indicator

### 2.1 `--bash-mode` CSS class

`HermesInput.on_text_area_changed` already fires on every keystroke. Extend it to toggle `--bash-mode` at the end of the method (after the existing sanitize/autocomplete logic):

```python
_is_bash = self.text.lstrip().startswith("!")
if _is_bash != self.has_class("--bash-mode"):
    self.set_class(_is_bash, "--bash-mode")
    if _is_bash:
        self.app._flash_hint("bash  ·  Enter: run  ·  Esc: cancel", 30.0)
    else:
        # Cancel the bash-mode hint explicitly via FeedbackService
        self.app.feedback.cancel("hint-bar")
```

`feedback.cancel("hint-bar")` calls `_cancel_flash_internal` which calls `adapter.restore()` and clears the active flash immediately — no timer lag. The 30.0s flash is a long-lived sentinel that self-expires if the user holds bash mode idle; it is always preempted by the next normal flash (FeedbackService last-write-wins at equal priority).

### 2.2 Chevron color

`$chevron-shell` (`#A8D46E`) is already declared in `hermes.tcss`. New rule in the input chevron block:

```css
HermesInput.--bash-mode #input-chevron { color: $chevron-shell; }
```

Overrides normal phase-based chevron color while bash mode is active.

### 2.3 Input disabled while bash running

The input widget is **not** disabled while a bash command runs. Agent submissions (`text` not starting with `!`) are still accepted — they go through the normal agent path. A second `!cmd` submission while bash is running is blocked by the `is_running` guard in §3.3 with a hint.

### 2.4 Tab completion

No change. HermesInput's `_PathCompletionMixin` and `_AutocompleteMixin` operate on `self.text` and work on any prefix — the `!` is just text. Path completion for arguments (`!cat ~/foo<Tab>`) works for free.

---

## 3. Routing — KeyDispatchService

### 3.1 Fork in `dispatch_input_submitted`

Add before the `_handle_tui_command` call (line ~516 of `services/keys.py`):

```python
if isinstance(text, str) and text.lstrip().startswith("!"):
    if self.app.agent_running:
        self.app._flash_hint("Agent running — finish or interrupt first", 2.5)
        return
    if self.app._svc_bash.is_running:
        self.app._flash_hint("Command running — Ctrl+C to kill", 2.5)
        return
    cmd = text.lstrip()[1:].strip()
    if not cmd:
        self.app._flash_hint("Empty bash command", 2.0)
        return
    self.app._svc_bash.run(cmd)
    return
```

The `return` prevents any agent path from executing. Agent interrupt logic is not triggered.

### 3.2 Slash commands are unaffected

`/cmd` text never starts with `!` — the two paths are disjoint. No interaction.

---

## 4. BashOutputBlock Widget

New file: `hermes_cli/tui/widgets/bash_output_block.py`

### 4.1 Structure

```
BashOutputBlock(Widget)
├── _BashHeader(Horizontal)   id="bash-header"
│     Static#bash-cmd   Static#bash-status
└── _BashBody(RichLog)        id="bash-body"
      scrollable ANSI-rendered output lines
```

### 4.2 `compose()` and instance attrs

```python
def compose(self) -> ComposeResult:
    with Horizontal(id="bash-header"):
        yield Static(self._cmd_label(), id="bash-cmd")
        yield Static("running…", id="bash-status")
    yield CopyableRichLog(id="bash-body", wrap=True, markup=False)

def on_mount(self) -> None:
    self._body: CopyableRichLog = self.query_one("#bash-body", CopyableRichLog)
    self._status: Static = self.query_one("#bash-status", Static)
    self._start_time = time.monotonic()
    self.add_class("--running")
    self._elapsed_timer: Timer = self.set_interval(0.5, self._tick_elapsed)

def _cmd_label(self) -> str:
    label = f"$ {self._cmd}"
    return label if len(label) <= 63 else label[:60] + "…"
```

### 4.3 API

```python
class BashOutputBlock(Widget):
    DEFAULT_CSS = """
    BashOutputBlock {
        border-left: vkey $chevron-shell 60%;
        margin-bottom: 1;
    }
    BashOutputBlock > #bash-body {
        height: auto;
        max-height: 30;
    }
    BashOutputBlock.--error > #bash-header {
        color: $error;
    }
    BashOutputBlock.--done > #bash-header #bash-status {
        color: $text-muted;
    }
    """

    def __init__(self, cmd: str) -> None:
        super().__init__()
        self._cmd = cmd
        self._start_time: float = 0.0
        self._elapsed_timer: Timer | None = None
        self._body: "CopyableRichLog | None" = None
        self._status: Static | None = None

    def on_unmount(self) -> None:
        """Stop elapsed timer and kill any running process on removal."""
        if self._elapsed_timer is not None:
            self._elapsed_timer.stop()
            self._elapsed_timer = None
        if self.has_class("--running"):
            try:
                self.app._svc_bash.kill()
            except Exception:
                pass

    def push_line(self, line: str) -> None:
        """Call via app.call_from_thread. Appends one ANSI-rendered output line."""
        if self._body is not None:
            from rich.text import Text
            self._body.write(Text.from_ansi(line))

    def mark_done(self, exit_code: int, elapsed_s: float) -> None:
        """Called via call_from_thread on completion."""
        if self._elapsed_timer is not None:
            self._elapsed_timer.stop()
            self._elapsed_timer = None
        self.remove_class("--running")
        self.add_class("--done")
        if exit_code != 0:
            self.add_class("--error")
        if self._status is not None:
            icon = "✓" if exit_code == 0 else f"✗ exit {exit_code}"
            self._status.update(f"{elapsed_s:.2f}s  {icon}")

    def _tick_elapsed(self) -> None:
        elapsed = time.monotonic() - self._start_time
        if self._status is not None:
            self._status.update(f"{elapsed:.1f}s")
```

### 4.4 Widget choice: `CopyableRichLog`

The body uses `CopyableRichLog` (from `hermes_cli.tui.widgets.renderers`), not the bare Textual `RichLog`. `CopyableRichLog.write()` guards against the pre-layout width collapse: when the first line arrives before layout completes, `scrollable_content_region.width` would be 0 on a raw `RichLog`, collapsing content to ~14 chars. Bash output starts streaming immediately, so this bug triggers reliably without the guard.

`CopyableRichLog.write(Text.from_ansi(line))` — preserves terminal color codes from `ls --color`, `grep --color=always`, `git diff`. Lines with no ANSI codes render as plain text.

---

## 5. BashService

New file: `hermes_cli/tui/services/bash_service.py`

### 5.1 Class

```python
import os
import signal
import shlex
import subprocess
import time as _time
from .base import AppService

class BashService(AppService):
    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._proc: subprocess.Popen | None = None
        self._running: bool = False

    @property
    def is_running(self) -> bool:
        return self._running

    def run(self, cmd: str) -> None:
        """Entry point from event loop (dispatch_input_submitted)."""
        block = self.app._mount_bash_block(cmd)
        self._running = True
        try:
            self.app._start_bash_worker(cmd, block)
        except Exception:
            self._running = False
            raise

    def kill(self) -> None:
        """Send SIGINT to entire process group of running command."""
        proc = self._proc
        if proc is not None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGINT)
            except (ProcessLookupError, PermissionError, OSError):
                pass

    def _exec_sync(self, cmd: str, block: "BashOutputBlock") -> None:
        """Blocking execution — runs inside @work(thread=True)."""
        start = _time.monotonic()
        exit_code = 1
        # Split before the Popen try so shlex ValueError (malformed quote) is
        # caught by the explicit except ValueError block here, not buried in the
        # Popen block. args[0] is captured for error display.
        try:
            args = shlex.split(cmd)   # raises ValueError on malformed quoting
        except ValueError as exc:
            self.app.call_from_thread(block.push_line, f"[parse error] {exc}")
            self.app.call_from_thread(self._finalize, block, 1, _time.monotonic() - start)
            return
        cmd0 = args[0] if args else cmd
        try:
            self._proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,  # own process group → killpg works
            )
            for line in self._proc.stdout:
                self.app.call_from_thread(block.push_line, line.rstrip("\n"))
            self._proc.wait()
            exit_code = self._proc.returncode
        except FileNotFoundError:
            # cmd0 captured before try — no second shlex.split call
            self.app.call_from_thread(block.push_line, f"bash: {cmd0}: command not found")
        except Exception as exc:
            self.app.call_from_thread(block.push_line, f"[error] {exc}")
        finally:
            self._proc = None
        elapsed = _time.monotonic() - start
        # Clear _running only after mark_done is dispatched to avoid TOCTOU:
        # a new !cmd submitted after _running=False but before mark_done would
        # mount a new block before the old one finishes its --done transition.
        self.app.call_from_thread(self._finalize, block, exit_code, elapsed)

    def _finalize(self, block: "BashOutputBlock", exit_code: int, elapsed: float) -> None:
        """Called on event loop via call_from_thread. Clears state + marks block done."""
        self._running = False
        block.mark_done(exit_code, elapsed)
```

`_running = False` is set inside `_finalize`, which runs on the event loop after `mark_done` — no TOCTOU window between guard check and block completion.

### 5.2 Thread worker adapter on HermesApp

```python
# hermes_cli/tui/app.py — alongside other @work adapters

@work(thread=True, exclusive=True, group="bash")
def _start_bash_worker(self, cmd: str, block: "BashOutputBlock") -> None:
    """Thread adapter for BashService. exclusive=True serializes within group."""
    self._svc_bash._exec_sync(cmd, block)
```

`exclusive=True` provides additional serialization within the `"bash"` group. The `is_running` guard in §3.1 is the primary defense; `exclusive=True` is belt-and-suspenders.

**Important**: Textual's `exclusive=True` cancels the previous `Worker` object's tracking — it does **not** kill the OS subprocess. If a race somehow bypasses both guards, the old subprocess would orphan. The SIGINT-on-unmount in `BashOutputBlock.on_unmount` mitigates this for widget removal, but not for in-flight races. The `is_running` flag is the only reliable gate.

### 5.3 Mount helper on HermesApp

```python
def _mount_bash_block(self, cmd: str) -> "BashOutputBlock":
    from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock
    block = BashOutputBlock(cmd)
    mp = self.query_one(MessagePanel)
    mp.mount(block, before=mp._response_block)
    return block
```

`before=mp._response_block` follows the `_mount_nonprose_block` pattern in `message_panel.py:429` — all dynamic content mounts before the response block sentinel.

---

## 6. Service Init Order

```python
# hermes_cli/tui/app.py __init__ — after _svc_theme..._svc_commands, before _svc_watchers
self._svc_bash = BashService(self)
```

No dependencies on other services. `_svc_watchers` and `_svc_keys` may depend on it (Ctrl+C routing), so it must be initialized before them.

---

## 7. Kill / Interrupt

### 7.1 Ctrl+C while bash running

In `services/keys.py`, add to the `ctrl+c` block **after** the selection-copy check (line ~108) but **before** the overlay-cancel check (line ~111):

```python
if key == "ctrl+c":
    selected = self.app._get_selected_text()
    if selected:
        # existing: copy selection
        self.app._svc_theme.copy_text_with_hint(selected)
        event.prevent_default()
        return

    # NEW: kill bash before trying overlay-cancel or agent-interrupt
    if self.app._svc_bash.is_running:
        self.app._svc_bash.kill()
        self.app._flash_hint("Command interrupted", 1.5)
        event.prevent_default()
        return

    # existing: overlay-cancel, agent-interrupt, input-clear, exit…
```

Selection copy takes priority over bash kill — if the user selected text while a bash command ran, Ctrl+C copies, not kills.

### 7.2 `shlex.split` on shell builtins

`shlex.split` + no `shell=True` means shell builtins (`cd`, `export`, `alias`) and pipelines (`ls | grep foo`) will fail with `FileNotFoundError`. This is a known limitation of the non-shell execution model. The error is caught and displayed in the block. Pipeline support requires `shell=True` — see §11.

### 7.3 Process cleanup on app exit

`app.on_unmount` calls `self._svc_bash.kill()` — no orphan processes on TUI quit.

---

## 8. History

`_save_to_history` in `HermesInput` fires in `action_submit` before `dispatch_input_submitted`. It saves the raw text including the `!` prefix. This is **intentional** — `! ls -la` in history lets users re-run shell commands with Up/Down arrows.

The existing slash-command exclusion (`text.startswith("/")`) does not apply to `!` commands — they are saved normally. No new exclusion is added.

---

## 9. CSS Variables

No new `$var-name` declarations needed. Uses existing:
- `$chevron-shell` (`#A8D46E`) — already declared, reused for mode indicator
- `$error`, `$text-muted` — Textual built-ins

No updates to `COMPONENT_VAR_DEFAULTS`, `hermes.tcss` declaration block, or bundled skin files required.

---

## 10. Browse Anchors

Deferred to Phase 2. `BashOutputBlock` mounts without a browse anchor. Browse mode navigation (Alt+↑↓) skips it.

---

## 11. Edge Cases

| Case | Behavior |
|---|---|
| Empty `!` | Flash "Empty bash command", no block mounted |
| `! ` (only whitespace after `!`) | Trimmed → empty → same as above |
| Agent running when `!` submitted | Flash hint, return — no bash execution |
| Bash already running | Flash hint, return — no queue |
| Command with no output | Block shows header only; `--done` after proc exits |
| Command exits nonzero | `--error` class → header red; `✗ exit N` in status chip |
| Binary / null bytes in output | `encoding="utf-8", errors="replace"` in Popen — no crash |
| ANSI escape codes | Rendered via `Text.from_ansi()` — colors preserved |
| Very long output (> 30 rows) | `max-height: 30` clamps body; user can scroll |
| Shell builtin / pipeline | `shlex.split` + no `shell=True` → `FileNotFoundError` displayed in block. Pipelines (`\|`) require `shell=True` — tracked as Phase 2 option |
| App exit while running | `on_unmount` sends `SIGINT` to process group |
| Command with `start_new_session=True` sets new pgid | `os.getpgid(proc.pid)` must be called while proc is alive; wrap in `try/except OSError` inside `kill()` |
| Malformed quote (e.g. `! echo "unterminated`) | `shlex.split` raises `ValueError`; caught before Popen; "[parse error] …" displayed in block; `_finalize` called immediately |

---

## 12. Integration Points Summary

| File | Change |
|---|---|
| `hermes_cli/tui/services/bash_service.py` | **NEW** — `BashService` |
| `hermes_cli/tui/widgets/bash_output_block.py` | **NEW** — `BashOutputBlock` |
| `hermes_cli/tui/services/keys.py` | Fork `dispatch_input_submitted` for `!`; Ctrl+C bash-kill guard |
| `hermes_cli/tui/input/widget.py` | `on_text_area_changed` → toggle `--bash-mode` class + hint |
| `hermes_cli/tui/app.py` | `_svc_bash` init; `_start_bash_worker` @work; `_mount_bash_block`; `_svc_bash.kill()` in `on_unmount` |
| `hermes_cli/tui/hermes.tcss` | `--bash-mode` chevron override |

---

## 13. Tests

File: `tests/tui/test_bash_passthrough.py`

### Input widget unit tests

| ID | Description |
|----|-------------|
| T01 | `on_text_area_changed` adds `--bash-mode` when text starts with `!` |
| T02 | `on_text_area_changed` removes `--bash-mode` when text no longer starts with `!` |
| T03 | `--bash-mode` not set for `/` prefix |
| T04 | `--bash-mode` not set for `@` prefix |
| T05 | Leading whitespace (`" !ls"`) still triggers bash mode |
| T06 | Mode exit calls `app.feedback.cancel("hint-bar")` to clear the bash-mode hint |

### Routing unit tests

| ID | Description |
|----|-------------|
| T07 | `dispatch_input_submitted("!ls")` calls `_svc_bash.run("ls")` |
| T08 | `dispatch_input_submitted("!")` flashes empty-command hint; `_svc_bash.run` not called |
| T09 | `dispatch_input_submitted("! ")` (whitespace only) flashes empty-command hint |
| T10 | `dispatch_input_submitted("!ls")` with `agent_running=True` flashes hint, skips bash |
| T11 | `dispatch_input_submitted("!ls")` with `_svc_bash.is_running=True` flashes hint, skips bash |
| T12 | `dispatch_input_submitted("ls")` (no prefix) routes to agent path, not bash |
| T13 | `dispatch_input_submitted("/model")` routes to slash-command path, not bash |

### BashService unit tests

| ID | Description |
|----|-------------|
| T14 | `is_running` False before `run()`, True after, False after `_finalize` |
| T15 | `_running` reset to False if `_start_bash_worker` raises during `run()` |
| T16 | `_exec_sync("echo hello", block)` calls `call_from_thread(block.push_line, "hello")` |
| T17 | `_exec_sync("exit 1", block)` calls `_finalize(block, 1, ...)` |
| T18 | `_exec_sync("exit 0", block)` calls `_finalize(block, 0, ...)` |
| T19 | `_exec_sync("nonexistent_cmd", block)` pushes "command not found" line, exit_code=1 |
| T19b | `_exec_sync('echo "unterminated', block)` pushes "[parse error]" line, calls `_finalize` with exit_code=1 |
| T20 | `kill()` calls `os.killpg` with proc pgid and SIGINT |
| T21 | `kill()` with no running proc: no exception |
| T22 | `_finalize` sets `_running=False` then calls `block.mark_done` |

### BashOutputBlock widget tests

| ID | Description |
|----|-------------|
| T23 | `push_line("foo")` calls `_body.write(Text.from_ansi("foo"))` |
| T24 | `mark_done(0, 1.23)` removes `--running`, adds `--done`, stops timer; status shows `"✓"` |
| T25 | `mark_done(1, 0.5)` adds `--error`, status shows `"✗ exit 1"` |
| T26 | `mark_done(0, ...)` does NOT add `--error` |
| T27 | `_tick_elapsed` updates status with elapsed string |
| T28b | `on_unmount` stops elapsed timer |
| T28c | `on_unmount` with `--running` class calls `app._svc_bash.kill()` |

### Ctrl+C routing tests

| ID | Description |
|----|-------------|
| T28 | Ctrl+C with selection: copies text, does NOT call `kill()` |
| T29 | Ctrl+C with no selection and `is_running=True`: calls `kill()`, flashes hint |
| T30 | Ctrl+C with no selection and `is_running=False`: falls through to normal input-clear path |

### Integration test

| ID | Description |
|----|-------------|
| T31 | End-to-end: submit `!echo hello` → `BashOutputBlock` mounted; `"hello"` appears; `--done` state reached |

---

## 14. Out of Scope (Phase 2+)

- `shell=True` mode opt-in for pipelines (`ls | grep foo`) — security implications; opt-in via `!! cmd` prefix
- Interactive commands (stdin forwarding) — needs PTY
- Configurable timeout (`display.bash_timeout_s`)
- Multiple concurrent bash commands (queue)
- Copy-output button on BashOutputBlock
- Browse anchor registration (TOOL_BLOCK type with `$` glyph)
- `!!` re-run last bash command shortcut
- Shell selection override (`display.bash_shell`)
