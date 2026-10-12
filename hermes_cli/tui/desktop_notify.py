"""Native desktop notification + optional sound.

Backend priority:
  1. notify-send  (Linux)
  2. osascript    (macOS)
  3. silent no-op (unsupported platform / missing tools)

All subprocess calls are dispatched via safe_run (io_boundary) — off the event loop.
"""
from __future__ import annotations

import functools
import json
import re
import shutil
import sys
import time as _time
from typing import TYPE_CHECKING

from hermes_cli.tui.io_boundary import safe_run

if TYPE_CHECKING:
    from textual.app import App
    from textual.widget import Widget


_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _strip_ctrl(s: str) -> str:
    return _CTRL_CHARS_RE.sub("", s)


@functools.lru_cache(maxsize=8)
def _which(cmd: str) -> str | None:
    """Cached shutil.which — PRF-9: avoids repeated filesystem scans per notification."""
    return shutil.which(cmd)


# SVC-M3: dedup window — identical (title, body) fired within this many seconds
# is dropped silently. Prevents tool-loop error bursts from stacking notifications.
_DEDUP_WINDOW_S: float = 10.0
_last_fired: dict[tuple[str, str], float] = {}
_MAX_TRACKED: int = 64


def _reset_for_testing() -> None:
    """Clear the dedup cache for test isolation. Do not call in production."""
    _last_fired.clear()


def notify(
    title: str,
    body: str,
    *,
    caller: "App | Widget",
    sound: bool = False,
    sound_name: str = "Glass",
) -> None:
    """Fire a native desktop notification via safe_run.

    Identical (title, body) pairs fired within ``_DEDUP_WINDOW_S`` seconds of
    the prior call are dropped silently.
    
    Event-loop-thread only. Raises RuntimeError if called from a background
    thread; use safe_call_from_thread to marshal if needed.

    Args:
        title:      Notification title.
        body:       Notification body text.
        caller:     App or Widget — passed to safe_run for worker dispatch.
        sound:      Play a sound alongside the notification.
        sound_name: macOS sound name (ignored on Linux).
    """
    import threading as _threading
    if _threading.current_thread() is not _threading.main_thread():
        raise RuntimeError(
            "desktop_notify.notify must be called from the event loop thread; "
            "marshal via safe_call_from_thread if firing from a worker."
        )
    now = _time.monotonic()
    key = (title, body)
    last = _last_fired.get(key)
    if last is not None and (now - last) < _DEDUP_WINDOW_S:
        return
    _last_fired[key] = now
    # L-SV-8: sweep unconditionally — N is bounded by _MAX_TRACKED so O(N) cost is negligible.
    cutoff = now - _DEDUP_WINDOW_S
    for k in [k for k, t in _last_fired.items() if t < cutoff]:
        del _last_fired[k]
    # Hard cap: if still over limit after expiry pass, drop oldest entries.
    if len(_last_fired) > _MAX_TRACKED:
        excess = len(_last_fired) - _MAX_TRACKED
        for k in list(_last_fired)[:excess]:
            del _last_fired[k]

    if sys.platform == "darwin":
        _notify_macos(title, body, caller=caller, sound=sound, sound_name=sound_name)
    else:
        _notify_linux(title, body, caller=caller, sound=sound)


def _notify_macos(
    title: str,
    body: str,
    *,
    caller: "App | Widget",
    sound: bool,
    sound_name: str,
) -> None:
    if not _which("osascript"):
        return
    # json.dumps produces valid double-quoted AppleScript string literals.
    # L-SV-1: strip ASCII control chars that cause osascript parse errors on some macOS versions.
    sound_clause = f" sound name {json.dumps(_strip_ctrl(sound_name))}" if sound else ""
    script = (
        f"display notification {json.dumps(_strip_ctrl(body))} "
        f"with title {json.dumps(_strip_ctrl(title))}"
        f"{sound_clause}"
    )
    safe_run(caller, ["osascript", "-e", script], timeout=5, on_error=None)


def _notify_linux(
    title: str,
    body: str,
    *,
    caller: "App | Widget",
    sound: bool,
) -> None:
    if _which("notify-send"):
        safe_run(caller, ["notify-send", title, body], timeout=5, on_error=None)
    if sound:
        _play_linux_sound(caller=caller)


def _play_linux_sound(*, caller: "App | Widget", sound_name: str = "Glass") -> None:
    """Play freedesktop message sound. Tries canberra-gtk-play then paplay."""
    if _which("canberra-gtk-play"):
        safe_run(
            caller,
            ["canberra-gtk-play", "--id=message-new-instant"],
            timeout=5,
            on_error=None,
        )
        return
    _FALLBACK = "/usr/share/sounds/freedesktop/stereo/message.oga"
    if _which("paplay"):
        import os
        if os.path.exists(_FALLBACK):
            safe_run(caller, ["paplay", _FALLBACK], timeout=5, on_error=None)
