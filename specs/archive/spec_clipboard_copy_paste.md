# Clipboard / Copy-Paste Integration Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** clipboard fragmentation, missing OSC 52 write path, Wayland paste gap
**Test file:** `tests/tui/test_clipboard.py`
**Estimated tests:** 22

---

## Summary

Hermes has three separate code paths for writing to the clipboard (the unified
`copy_text_with_hint` service, and two sets of bare `pyperclip.copy()` calls
that bypass it), no OSC 52 support (the `osc52_probe.py` referenced in `osc8.py`
does not exist), and a middle-click paste that only works on X11/xclip.  The
result: users in SSH sessions or on Wayland without `xclip` see a persistent
"no clipboard" error even though their terminal supports clipboard write via
OSC 52.  This spec: (1) creates the `osc52.py` write module, (2) funnels all
three rogue callers through the single copy path, (3) makes OSC 52 the primary
write mechanism so xclip/xsel become belt-and-suspenders rather than the only
option, and (4) fixes Wayland middle-click paste.

---

## CB-H1 — `osc52.py` module missing

### Problem

`hermes_cli/tui/osc8.py` line 11 says:

```
See also: hermes_cli/tui/osc52_probe.py for OSC 52 clipboard capability detection.
```

The file does not exist.  Nothing in the codebase emits OSC 52 write sequences.

OSC 52 **write** (`ESC ] 52 ; c ; <base64> BEL`) is fire-and-forget — it
instructs the terminal to set its clipboard.  Unlike OSC 52 read, it produces
no readback that can pollute stdin.  It requires no capability probe and works
transparently over SSH, in kitty, WezTerm, iTerm2, Ghostty, alacritty, xterm
203+, tmux (with `set-clipboard on`), and Windows Terminal.

The existing code in `cli.py:14471-14476` explicitly avoids OSC 52 to prevent
readback pollution — that concern is valid only for **read**, not for write.

### Fix

Create `hermes_cli/tui/osc52.py`:

```python
"""OSC 52 clipboard write — emits escape sequence to the terminal device.

Write-only: sets the terminal's clipboard without any readback.  Compatible
with kitty, WezTerm, Ghostty, iTerm2, alacritty, xterm ≥203, tmux (requires
set-clipboard on), and Windows Terminal.

Must only be called from the Textual event loop thread
(os.write to stdout.fileno() is safe during TUI operation).
"""
from __future__ import annotations

import base64
import logging
import os
import sys

_log = logging.getLogger(__name__)

# Terminals imposing a conservative base64 limit (e.g. xterm default: 74994 bytes).
# 50 000 UTF-8 bytes → ≤ 68 000 base64 bytes — stays under the xterm cap.
_MAX_RAW_BYTES = 50_000


def write(text: str) -> bool:
    """Emit OSC 52 clipboard-write sequence for *text*.

    Returns True if the sequence was written to the terminal fd.  Returns False
    (and logs at DEBUG) if the fd write fails for any reason.  Never raises.

    Truncates to _MAX_RAW_BYTES and logs a WARNING if the payload is larger.
    """
    raw = text.encode("utf-8", errors="replace")
    if len(raw) > _MAX_RAW_BYTES:
        _log.warning(
            "OSC 52 payload truncated: %d bytes → %d (terminal base64 cap)",
            len(raw),
            _MAX_RAW_BYTES,
        )
        raw = raw[:_MAX_RAW_BYTES]

    b64 = base64.b64encode(raw).decode("ascii")
    seq = f"\033]52;c;{b64}\a"

    # tmux requires DCS passthrough so the sequence reaches the outer terminal.
    if os.environ.get("TMUX"):
        seq = f"\033Ptmux;\033{seq}\033\\"

    try:
        os.write(sys.stdout.fileno(), seq.encode("ascii"))
        return True
    except Exception:  # fd closed, redirect, unsupported OS — silently skip
        _log.debug("OSC 52 write failed", exc_info=True)
        return False
```

The pattern (`os.write(sys.stdout.fileno(), ...)`) is identical to
`osc_progress.py` which already works correctly inside the Textual event loop.

### Tests (6)

- `test_write_encodes_base64` — `write("hello")` emits correct `\033]52;c;<b64>\a`
- `test_write_tmux_wraps` — with `TMUX` env set, sequence is DCS-wrapped
- `test_write_truncates_large_payload` — 60 000-byte input truncated to 50 000; WARNING logged
- `test_write_exact_limit_not_truncated` — 50 000-byte input is not truncated
- `test_write_returns_false_on_fd_error` — monkeypatched `os.write` raises; returns False, logs DEBUG
- `test_write_no_tmux_no_wrap` — without `TMUX` env, no DCS wrapper in output

---

## CB-H2 — Three callers bypass `copy_text_with_hint`

### Problem

Three call sites skip the capability chain, omit the hint flash, and handle
exceptions inconsistently:

**`hermes_cli/tui/tool_panel/_actions.py:1093-1111`** — `action_copy_output`
and `action_copy_input`:

```python
try:
    import pyperclip
    pyperclip.copy(text)
    self.app.notify("Copied output", timeout=1.5)
except Exception:  # noqa: bare-except
    self.app.notify("Copy failed — use mouse select", timeout=3)
```

No logging.  Uses `app.notify()` instead of the hint bar.  Bypasses xclip
fallback and OSC 52 (once CB-H1 lands).

**`hermes_cli/tui/widgets/status_bar.py:519-525`** — `action_copy_session_id`:

```python
try:
    import pyperclip
    pyperclip.copy(self._full_session_id)
except Exception:
    _log_sb.debug("clipboard unavailable; skipping session copy")
```

No `exc_info=True`.  Silent failure with no user feedback.  Bypasses capability
chain.

### Fix

**`_actions.py`** — replace both `action_copy_output` / `action_copy_input` bodies:

```python
def action_copy_output(self) -> None:
    text = self.copy_content()          # type: ignore[attr-defined]
    if not text:
        self._flash_header("output: nothing to copy", tone="warning")
        return
    self.app._copy_text_with_hint(text) # type: ignore[attr-defined]

def action_copy_input(self) -> None:
    text = self._format_arg_summary()   # type: ignore[attr-defined]
    if not text:
        self._flash_header("input: nothing to copy", tone="warning")
        return
    self.app._copy_text_with_hint(text) # type: ignore[attr-defined]
```

**`status_bar.py`** — replace `action_copy_session_id`:

```python
def action_copy_session_id(self) -> None:
    if not self._full_session_id:
        return
    try:
        self.app._copy_text_with_hint(self._full_session_id)
    except Exception:
        _log_sb.debug("copy session id failed", exc_info=True)
```

The `try/except` in the status bar version is acceptable because `app` may not
be reachable during teardown; it is narrow and logged with `exc_info=True`.

### Behavior table

| Caller | Before | After |
|--------|--------|-------|
| `action_copy_output` | pyperclip direct, `app.notify()`, no xclip | `copy_text_with_hint`, hint bar |
| `action_copy_input` | pyperclip direct, `app.notify()`, no xclip | `copy_text_with_hint`, hint bar |
| `action_copy_session_id` | pyperclip direct, silent failure | `copy_text_with_hint`, hint bar |

### Tests (6)

- `test_copy_output_calls_copy_text_with_hint` — mock `app._copy_text_with_hint`; assert called with output text
- `test_copy_output_empty_flashes_warning` — no `copy_content()` → flash "nothing to copy"
- `test_copy_input_calls_copy_text_with_hint` — mock; assert called with arg summary
- `test_copy_input_empty_flashes_warning` — no `_format_arg_summary()` → flash "nothing to copy"
- `test_copy_session_id_calls_copy_text_with_hint` — mock; assert called with `_full_session_id`
- `test_copy_session_id_empty_is_noop` — empty `_full_session_id` → `copy_text_with_hint` not called

---

## CB-M1 — Copy chain ignores OSC 52; shows spurious error

### Problem

`hermes_cli/tui/services/theme.py:307-326` — `copy_text_with_hint`:

```python
def copy_text_with_hint(self, text: str) -> None:
    app = self.app
    app._clipboard = text
    if not app._clipboard_available:
        if app._xclip_cmd:
            safe_run(app, app._xclip_cmd, ...)
        else:
            self.set_status_error("no clipboard — install xclip or xsel", auto_clear_s=0)
        return
    app.copy_to_clipboard(text)
    self.flash_hint(f"⎘  {len(text)} chars copied", 1.2)
```

- `_clipboard_available` is always `False` by default (set at `cli.py:14476` via
  `_clipboard_ok = False`) — the only way to get `True` is `HERMES_CLIPBOARD=1`.
- If no xclip/xsel/wl-copy: persistent error banner, no hint, no copy attempt.
- OSC 52 is never tried, even though it would work for the majority of users.
- The hint flash is only reached on the `_clipboard_available=True` branch, which is never active by default.

Additionally, `app.py:827-831` shows a `#status-clipboard-warning` DOM widget
at mount time when both `_clipboard_available` and `_xclip_cmd` are falsy.
After this fix that condition is rarely true, so the warning is demoted.

### Fix

New `copy_text_with_hint` in `services/theme.py`.  Add `from hermes_cli.tui
import osc52 as _osc52` to the module-level imports at the top of `theme.py`
(no circular-import risk — `osc52` depends only on stdlib).

```python
def copy_text_with_hint(self, text: str) -> None:
    """Copy *text* to clipboard via all available mechanisms, then flash hint."""
    app = self.app
    app._clipboard = text

    # 1. OSC 52 — primary path; works over SSH, in most modern terminals.
    #    Fire-and-forget: no readback, no capability probe needed.
    _osc52.write(text)

    # 2. Belt-and-suspenders: also push to system clipboard via xclip/wl-copy
    #    or Textual's pyperclip integration, so terminals without OSC 52 work.
    if app._clipboard_available:
        app.copy_to_clipboard(text)
    elif app._xclip_cmd:
        safe_run(
            app,
            app._xclip_cmd,
            timeout=2,
            input_bytes=text.encode(),
            capture=False,
            on_error=lambda exc, e: _log.warning(
                "xclip copy failed", exc_info=exc
            ),
        )

    # Always flash hint — OSC 52 is assumed to have worked.
    self.flash_hint(f"⎘  {len(text)} chars copied", 1.2)
```

Also remove the `set_status_error("no clipboard …")` call entirely — it is no
longer reachable and was shown to users who had working OSC 52 terminals.

Demote the `#status-clipboard-warning` visibility: remove the `--active` class
addition in `app.py:827-831`.  The widget can remain in DOM as a hidden noop.

### Behavior table

| Condition | Before | After |
|-----------|--------|-------|
| SSH, no xclip | persistent error, no copy | OSC 52 write + hint flash |
| Local, no xclip | persistent error, no copy | OSC 52 write + hint flash |
| Local, xclip present | xclip subprocess, hint | OSC 52 write + xclip, hint |
| `HERMES_CLIPBOARD=1` | Textual/pyperclip, hint | OSC 52 write + pyperclip, hint |
| Payload > 50 KB | xclip (or error) | OSC 52 truncated (WARNING) + xclip if available |

### Tests (6)

- `test_copy_always_attempts_osc52` — mock `osc52.write`; assert called regardless of `_clipboard_available` or `_xclip_cmd`
- `test_copy_hint_flashed_without_xclip` — no xclip, `_clipboard_available=False`; hint still flashed
- `test_copy_no_error_shown_without_xclip` — `set_status_error` never called
- `test_copy_also_runs_xclip_if_present` — `_xclip_cmd` set; both `osc52.write` and `safe_run` called
- `test_copy_also_runs_copy_to_clipboard_if_available` — `_clipboard_available=True`; both `osc52.write` and `app.copy_to_clipboard` called
- `test_clipboard_warning_widget_not_activated` — mount; `#status-clipboard-warning` never gets `--active` class

---

## CB-M2 — Middle-click paste hardcoded to xclip on all platforms

### Problem

`hermes_cli/tui/input/widget.py:182-197` — `on_click` (middle-click handler):

```python
def on_click(self, event: Any) -> None:
    """Middle-click (button=2) pastes primary selection on Linux/X11."""
    if getattr(event, "button", 1) != 2:
        return
    event.stop()
    if sys.platform != "linux":
        return
    safe_run(
        self,
        ["xclip", "-selection", "primary", "-o"],
        timeout=1,
        on_success=lambda out, err, rc: (
            self.insert(out) if (self.is_mounted and out) else None
        ),
    )
```

On a Wayland session, `xclip` either does not exist or reads from an X11
clipboard bridge, not the actual Wayland primary selection.  The correct tool is
`wl-paste --primary`.  If neither tool is available, the failure is silently
dropped.

### Fix

Replace the hardcoded `["xclip", ...]` with a helper that picks the right tool.
Keep the handler as `on_click` (existing method name — do not rename):

```python
def on_click(self, event: Any) -> None:
    """Middle-click pastes primary selection (X11: xclip, Wayland: wl-paste)."""
    if getattr(event, "button", 1) != 2:
        return
    event.stop()
    if sys.platform != "linux":
        return
    cmd = _primary_selection_cmd()
    if cmd is None:
        _log.debug("middle-click paste: no primary selection tool found (xclip/wl-paste)")
        return
    safe_run(
        self,
        cmd,
        timeout=1,
        on_success=lambda out, err, rc: (
            self.insert(out) if (self.is_mounted and out) else None
        ),
    )
```

New module-level helper (same file).  Also add `import os` and
`import shutil as _shutil` to `widget.py`'s module-level imports (neither is
currently present at module level — `sys` is imported lazily inside `on_click`
but `os` is absent entirely):

```python
import os
import shutil as _shutil

def _primary_selection_cmd() -> list[str] | None:
    """Return the right command to read the primary selection, or None."""
    if os.environ.get("WAYLAND_DISPLAY"):
        if _shutil.which("wl-paste"):
            return ["wl-paste", "--primary"]
        # WSLg may bridge via xclip — fall through
    if _shutil.which("xclip"):
        return ["xclip", "-selection", "primary", "-o"]
    if _shutil.which("xsel"):
        return ["xsel", "--primary", "--output"]
    return None
```

### Behavior table

| Session | Tool available | Before | After |
|---------|----------------|--------|-------|
| Wayland | wl-paste | xclip attempted (fails silently) | wl-paste used |
| Wayland | neither | xclip attempted (fails silently) | logged DEBUG, no crash |
| X11 | xclip | xclip used | xclip used (unchanged) |
| X11 | xsel only | xclip attempted (fails silently) | xsel used |
| X11 | neither | xclip attempted (fails silently) | logged DEBUG, no crash |

### Tests (4)

- `test_primary_cmd_wayland_prefers_wl_paste` — `WAYLAND_DISPLAY` set, `wl-paste` in PATH → `["wl-paste", "--primary"]`
- `test_primary_cmd_wayland_falls_back_to_xclip` — `WAYLAND_DISPLAY` set, no `wl-paste`, `xclip` present → xclip
- `test_primary_cmd_x11_xsel_fallback` — no `WAYLAND_DISPLAY`, no xclip, xsel present → xsel
- `test_primary_cmd_none_when_no_tool` — no tools → `None`; `on_click` logs DEBUG, no crash

---

## CB-L1 — Dead `osc52_probe.py` reference in `osc8.py` docstring

### Problem

`hermes_cli/tui/osc8.py:11`:

```
See also: hermes_cli/tui/osc52_probe.py for OSC 52 clipboard capability detection.
```

The file does not exist.  CB-H1 creates `osc52.py` (write-only, no probe).

### Fix

Update the `osc8.py` module docstring line 11:

```
See also: hermes_cli/tui/osc52.py for OSC 52 clipboard write support.
```

No tests — docstring-only change.

---

## Files Changed

**New files:**
- `hermes_cli/tui/osc52.py` — OSC 52 write module (CB-H1)

**Modified files:**
- `hermes_cli/tui/osc8.py` — docstring line 11 (CB-L1)
- `hermes_cli/tui/tool_panel/_actions.py` — `action_copy_output`, `action_copy_input` (CB-H2)
- `hermes_cli/tui/widgets/status_bar.py` — `action_copy_session_id` (CB-H2)
- `hermes_cli/tui/services/theme.py` — `copy_text_with_hint`, module-level `osc52` import (CB-M1)
- `hermes_cli/tui/app.py` — remove `--active` class addition on `#status-clipboard-warning` (CB-M1)
- `hermes_cli/tui/input/widget.py` — `on_click`, add `_primary_selection_cmd` helper (CB-M2)

---

## Implementation order

1. **CB-H1** first — `osc52.py` must exist before CB-M1 imports it.
2. **CB-L1** immediately after CB-H1 — one-line docstring fix.
3. **CB-H2** next — unify the rogue callers; they will benefit from OSC 52 once CB-M1 lands, but the routing fix is independent.
4. **CB-M1** after CB-H1 + CB-H2 — updates the central copy path to call `osc52.write`.
5. **CB-M2** independently — no dependency on OSC 52; can land any time.

---

## Test file layout

```python
# tests/tui/test_clipboard.py

class TestOsc52Write:            # 6 tests  (CB-H1)
class TestCopyDispatchUnified:   # 6 tests  (CB-H2)
class TestCopyChainOsc52:        # 6 tests  (CB-M1)
class TestPrimarySelectionCmd:   # 4 tests  (CB-M2)
# Total: 22 tests
```

All tests use `types.SimpleNamespace` / targeted mocks.  `TestOsc52Write` mocks
`os.write` and asserts on the raw bytes emitted.  `TestCopyDispatchUnified`
mounts a minimal fake app with a spy on `_copy_text_with_hint`.
`TestCopyChainOsc52` mocks both `osc52.write` and `safe_run` to assert both are
called (or not) under each condition.  `TestPrimarySelectionCmd` mocks
`shutil.which` and environment variables; no subprocess is spawned.
