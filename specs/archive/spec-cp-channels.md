# Copy — Capability-Resolved Channels Spec (SPEC-CP-CHANNELS)

**Status:** DRAFT
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** CP-IMPL-1
**Test file:** `tests/tui/test_copy_channels.py`
**Estimated tests:** ~9

---

## Summary

`copy_text_with_hint` runs all three copy paths (OSC 52, Textual pyperclip,
xclip) on every call. Each call writes to stdout (OSC 52), spawns xclip
subprocess, and pushes through pyperclip. On a kitty/WezTerm/Ghostty session
this is wasteful; on SSH it's the only path that works at all. Define a
capability resolver that picks one primary channel based on environment
heuristics, with a fallback ladder when the primary fails.

Depends on **SPEC-CP-FEEDBACK** for `CopyResult` plumbing.

---

## CP-CH-1 — `clipboard_caps.detect()` resolver

### Problem

No central place to choose channels. Every call site assumes belt-and-suspenders.

### Fix

```python
# tui/clipboard_caps.py
from enum import Enum

class CopyChannel(Enum):
    OSC52 = "osc52"
    TEXTUAL = "textual"        # pyperclip via Textual
    XCLIP = "xclip"
    WL_COPY = "wl-copy"
    NONE = "none"

@functools.lru_cache(maxsize=1)
def detect() -> tuple[CopyChannel, ...]:
    """Return ladder of channels to try, in order."""
    # Always prefer OSC 52 over SSH or tmux — no other path works.
    if os.environ.get("SSH_CONNECTION") or os.environ.get("TMUX"):
        return (CopyChannel.OSC52, CopyChannel.TEXTUAL, CopyChannel.XCLIP)
    # Known OSC 52 friendly terminals: skip xclip when we have a local clip.
    term = os.environ.get("TERM", "").lower()
    term_program = os.environ.get("TERM_PROGRAM", "").lower()
    osc52_native = (
        os.environ.get("KITTY_WINDOW_ID")
        or "wezterm" in term_program
        or "ghostty" in term_program
        or "iterm" in term_program
        or "alacritty" in term
    )
    if osc52_native:
        return (CopyChannel.OSC52, CopyChannel.TEXTUAL)
    # Wayland: prefer wl-copy over xclip.
    if os.environ.get("WAYLAND_DISPLAY"):
        return (CopyChannel.WL_COPY, CopyChannel.OSC52, CopyChannel.TEXTUAL)
    # X11 / unknown: textual+xclip ladder.
    return (CopyChannel.TEXTUAL, CopyChannel.XCLIP, CopyChannel.OSC52)
```

### Tests (5)

- `test_detect_ssh_picks_osc52_first`
- `test_detect_tmux_picks_osc52_first`
- `test_detect_kitty_skips_xclip`
- `test_detect_wayland_picks_wl_copy_first`
- `test_detect_plain_x11_picks_textual_then_xclip`

---

## CP-CH-2 — `copy_text_with_hint` honours the ladder

### Fix

```python
def copy_text_with_hint(self, text: str) -> None:
    ladder = clipboard_caps.detect()
    outcomes: list[CopyResult] = []
    for channel in ladder:
        result = self._copy_via(channel, text)
        outcomes.append(result)
        if result.success and not result.truncated:
            break          # primary channel handled it cleanly; stop
    self._dispatch_copy_feedback(outcomes, len(text))

def _copy_via(self, ch: CopyChannel, text: str) -> CopyResult:
    if ch is CopyChannel.OSC52:
        return _osc52.write(text)
    if ch is CopyChannel.TEXTUAL:
        try:
            self.app.copy_to_clipboard(text)
            return CopyResult(True, len(text.encode()), len(text.encode()), False)
        except Exception:
            logger.debug("textual copy failed", exc_info=True)
            return CopyResult(False, 0, len(text.encode()), False)
    if ch is CopyChannel.XCLIP:
        return self._copy_via_xclip(text)
    if ch is CopyChannel.WL_COPY:
        return self._copy_via_wl_copy(text)
    return CopyResult(False, 0, len(text.encode()), False)
```

If primary truncates, the loop continues to the next channel — a non-OSC52
secondary may carry the full payload.

### Tests (3)

- `test_copy_stops_at_first_clean_success`
- `test_copy_continues_past_truncated_primary_to_secondary`
- `test_copy_falls_back_when_primary_fails`

---

## CP-CH-3 — `wl-copy` channel implementation

### Problem

No `wl-copy` path today; wl-paste exists for clipboard image extraction.

### Fix

```python
def _copy_via_wl_copy(self, text: str) -> CopyResult:
    try:
        subprocess.run(
            ["wl-copy"], input=text.encode("utf-8"),
            check=True, timeout=2,
        )
        return CopyResult(True, len(text.encode()), len(text.encode()), False)
    except FileNotFoundError:
        logger.debug("wl-copy not installed")
    except Exception:
        logger.debug("wl-copy failed", exc_info=True)
    return CopyResult(False, 0, len(text.encode()), False)
```

### Tests (1)

- `test_copy_via_wl_copy_subprocess_invoked`

---

## Implementation order

1. **CP-CH-1** — `clipboard_caps.detect()` resolver.
2. **CP-CH-3** — wl-copy implementation.
3. **CP-CH-2** — re-wire `copy_text_with_hint` through the ladder.

---

## Test file layout

```python
class TestCapDetect:                # 5 tests
class TestCopyLadderSemantics:      # 3 tests
class TestWlCopyChannel:            # 1 test
# Total: 9 tests
```

---

## Risks

- LRU cache on `detect()` masks env var changes mid-process (e.g. `tmux a`
  attached after start). Acceptable; users restart on env change.
- Channel detection probabilistic — not all "kitty" sessions support OSC 52
  in nested tmux. Empirically rare; spec accepts.
- Replaces silent triple-write with conditional ladder; tests asserting
  every channel was invoked must be updated (audit `tests/tui/test_copy_paste*`).
