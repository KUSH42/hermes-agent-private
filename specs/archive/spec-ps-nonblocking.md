# Paste — Non-Blocking Clipboard Image Extraction Spec (SPEC-PS-NONBLOCKING)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** PS-BHV-1, PS-BHV-2, PS-BHV-3
**Test file:** `tests/test_clipboard_service.py` (+ `tests/tui/test_paste_handler.py`)
**Estimated tests:** 14

---

## Summary

`cli.py` bracketed-paste / Ctrl-V / Alt-V handlers call
`save_clipboard_image()` synchronously on the prompt_toolkit event loop.
Under WSL the underlying PowerShell subprocess has a 15 s timeout — that's
how long the input bar can freeze on a paste of empty text. Move clipboard
probing and extraction off-thread behind a `ClipboardService` with
non-blocking probe + extract + cancel. Show `⏳ checking clipboard…` while
the worker runs; show success/failure when it resolves. Hard timeout 8 s.

Also fixes PS-BHV-2 (Ctrl-V on Linux silently drops text-only pastes when
clipboard contains only text, not an image — current code attempts image
extract and exits without falling through to text paste) and PS-BHV-3
(no cancellation when a second paste gesture arrives while a probe/extract
is in-flight — addressed by `ClipboardService.cancel_in_flight()` in PS-NB-1).

---

## PS-NB-1 — `ClipboardService` skeleton

### Problem

Image extraction is invoked from three places (cli.py bracketed paste,
cli.py c-v, cli.py escape v), each blocking. No cancellation on second
press during in-flight probe.

### Fix

```python
# hermes_cli/services/clipboard.py
import logging
import threading
from pathlib import Path
from typing import Callable

from hermes_cli.clipboard import save_clipboard_image, has_clipboard_image

_log = logging.getLogger(__name__)


class ClipboardService:
    def __init__(self) -> None:
        self._in_flight: threading.Thread | None = None
        self._cancel_evt: threading.Event = threading.Event()

    def probe(self, on_done: Callable[[bool], None], timeout: float = 8.0) -> None:
        """Check whether clipboard has an image. Dispatches on_done via _dispatch."""
        self._spawn(lambda: has_clipboard_image(), on_done, timeout)

    def extract(self, dest: Path, on_done: Callable[[bool], None], timeout: float = 8.0) -> None:
        """Extract image to dest. Dispatches on_done with True on success, False otherwise."""
        self._spawn(lambda: save_clipboard_image(dest), on_done, timeout)

    def cancel_in_flight(self) -> None:
        self._cancel_evt.set()

    def _spawn(self, work: Callable[[], bool], on_done: Callable[[bool], None], timeout: float) -> None:
        self.cancel_in_flight()
        self._cancel_evt = threading.Event()
        evt = self._cancel_evt
        # fired_once ensures exactly one on_done call regardless of race between
        # the worker completing and the timeout timer firing.
        fired_once = threading.Event()

        def _maybe_dispatch(result: bool) -> None:
            if not evt.is_set() and not fired_once.is_set():
                fired_once.set()
                self._dispatch(on_done, result)

        def _run() -> None:
            try:
                result = work()
            except Exception:
                _log.exception("ClipboardService work failed")
                result = False
            _maybe_dispatch(result)

        t = threading.Thread(target=_run, daemon=True)
        self._in_flight = t
        t.start()
        threading.Timer(timeout, lambda: _maybe_dispatch(False)).start()

    def _dispatch(self, on_done: Callable[[bool], None], result: bool) -> None:
        # Base implementation calls on_done on the current (worker) thread.
        # Subclasses MUST override to marshal back to the event-loop thread:
        #   TextualClipboardService  → self._app.call_from_thread(on_done, result)
        #   PromptToolkitClipboardService → self._loop.call_soon_threadsafe(on_done, result)
        raise NotImplementedError("Subclasses must override _dispatch to marshal to event-loop thread")
```

Two thin subclasses:
- `TextualClipboardService` — `_dispatch` uses `app.call_from_thread`.
- `PromptToolkitClipboardService` — `_dispatch` uses `loop.call_soon_threadsafe`.

### Tests (5)

- `test_clipboard_service_probe_off_thread` — probe worker runs on a non-main thread
- `test_clipboard_service_extract_callback_fired_on_event_loop` — uses a
  concrete `FakeClipboardService(on_done_calls=[])` subclass whose `_dispatch`
  records the result; asserts callback fires after worker completes
- `test_clipboard_service_cancel_in_flight_drops_callback` — cancels before
  worker finishes; asserts callback is never called
- `test_clipboard_service_timeout_emits_false` — worker blocks past timeout;
  asserts callback fires with `False`
- `test_clipboard_service_concurrent_calls_supersede` — second call cancels
  first; asserts only the second callback fires

---

## PS-NB-2 — Wire `cli.py` paste/Ctrl-V/Alt-V through service

### Problem

The three paste handlers in `cli.py` (`_bracketed_paste_handler`, the `c-v`
keybinding, and the `escape v` keybinding) each call `save_clipboard_image()`
or `_try_attach_clipboard_image()` directly and synchronously. After PS-NB-1
creates `ClipboardService`, all three must be updated to delegate through the
service so that extraction is non-blocking and results are delivered via
callback on the event-loop thread.

### Fix

Three handlers must be updated. `_next_clip_image_path()` is an **existing**
helper on the CLI class that returns the next `Path` for a clipboard image
staging file.

**Bracketed-paste handler** — empty paste with clipboard image triggers async
extract (PS-NB-4 probe-first step is not needed here because
`_should_auto_attach_clipboard_image_on_paste` already guards the heavy path):

```python
# cli.py — bracketed paste handler
def _bracketed_paste_handler(event):
    pasted_text = ...
    if _should_auto_attach_clipboard_image_on_paste(pasted_text):
        self._flash_pt_hint("⏳ checking clipboard…")
        img_path = self._next_clip_image_path()
        def _on_done(ok: bool) -> None:
            self._flash_pt_hint("")  # clear marker
            if ok:
                self._attached_images.append(img_path)
                event.app.invalidate()
        self._clipboard_svc.extract(img_path, _on_done)
    if pasted_text:
        # ...existing text-paste handling...
```

**Ctrl-V handler** — always probes first (see PS-NB-4); extracts only when
probe returns True, otherwise falls through to terminal text paste:

```python
@kb.add('c-v')
def handle_ctrl_v(event):
    """Linux fallback: probe first, fall through to text paste if no image."""
    self._flash_pt_hint("⏳ checking clipboard…")
    img_path = self._next_clip_image_path()

    def _on_image_ready(ok: bool) -> None:
        self._flash_pt_hint("")
        if ok:
            self._attached_images.append(img_path)
            event.app.invalidate()
        else:
            event.app.current_buffer.paste_clipboard_data(...)  # fall through

    def _on_probe(has_image: bool) -> None:
        if has_image:
            self._clipboard_svc.extract(img_path, _on_image_ready)
        else:
            self._flash_pt_hint("")
            event.app.current_buffer.paste_clipboard_data(...)  # fall through

    self._clipboard_svc.probe(_on_probe)
```

**Alt-V handler** — like bracketed-paste but no text fallback; silent no-op
when no image:

```python
@kb.add('escape', 'v')
def handle_alt_v(event):
    """Explicit image paste shortcut — silent no-op when no image."""
    img_path = self._next_clip_image_path()
    def _on_done(ok: bool) -> None:
        self._flash_pt_hint("")
        if ok:
            self._attached_images.append(img_path)
            event.app.invalidate()
    self._flash_pt_hint("⏳ checking clipboard…")
    self._clipboard_svc.extract(img_path, _on_done)
```

### Tests (5)

- `test_bracketed_paste_returns_within_50ms_with_pending_marker`
- `test_bracketed_paste_attach_image_when_worker_succeeds`
- `test_bracketed_paste_no_attach_when_worker_fails`
- `test_ctrl_v_falls_through_to_text_paste_when_no_image`
- `test_ctrl_v_attaches_image_when_worker_succeeds`

---

## PS-NB-3 — Centralised paste-feedback flash

### Problem

`HermesInput._on_paste` flashes `"N chars pasted"` for >80-char pastes;
`app.on_paste` (other widgets focused) does not. Inconsistent.

### Fix

Add `HINT_KEY_PASTE_LARGE` to the existing block of `HINT_KEY_*` constants in
`hermes_cli/services/feedback.py` (alongside `HINT_KEY_COPY_OK`, etc.):

```python
# hermes_cli/services/feedback.py — add with other HINT_KEY_* constants
HINT_KEY_PASTE_LARGE = "paste-large"
```

Then add `flash_paste(N)` method to the `FeedbackService` class in the same file:

```python
def flash_paste(self, char_count: int) -> None:
    if char_count > 80:
        self.flash("hint-bar", f"⎘  {char_count} chars pasted",
                   duration=1.2, priority=2,
                   key=HINT_KEY_PASTE_LARGE)
```

Both `HermesInput._on_paste` and `app.on_paste` replace their inline flash
calls with `self._feedback.flash_paste(len(pasted_text))`.

### Tests (2)

- `test_paste_flash_consistent_across_input_and_app_path`
- `test_paste_flash_skipped_below_threshold`

---

## PS-NB-4 — Probe-vs-extract optimisation

### Problem

`_try_attach_clipboard_image` in `cli.py` calls `save_clipboard_image` (the
heavy PowerShell path) every time Ctrl-V is pressed — even when the clipboard
contains only text. Under WSL this is 15 s wasted work on every plain-text
Ctrl-V.

### Fix

No new service-level code is needed — `ClipboardService.probe()` is already
defined in PS-NB-1. The caller-side fix is the two-step pattern shown in the
PS-NB-2 Ctrl-V snippet: call `probe()` first; only call `extract()` inside the
`_on_probe` callback when `has_image` is True. The bracketed-paste handler does
not need this change because `_should_auto_attach_clipboard_image_on_paste`
already prevents extract on non-empty pastes.

The test class `TestClipboardServiceProbeFirst` verifies the service correctly
exposes `probe()` as a distinct operation and that the Ctrl-V handler wires it
correctly:

```python
# Illustrative test stub — full assertions in test_clipboard_service.py
def test_ctrl_v_runs_probe_first_skips_extract_when_no_image():
    svc = FakeClipboardService(probe_result=False)
    handler = make_ctrl_v_handler(svc)
    handler(fake_event())
    assert svc.extract_call_count == 0  # probe returned False → no extract

def test_ctrl_v_extract_only_when_probe_true():
    svc = FakeClipboardService(probe_result=True, extract_result=True)
    handler = make_ctrl_v_handler(svc)
    handler(fake_event())
    assert svc.extract_call_count == 1
```

### Tests (2)

- `test_ctrl_v_runs_probe_first_skips_extract_when_no_image` — probe returns
  False; asserts `extract()` is never called
- `test_ctrl_v_extract_only_when_probe_true` — probe returns True; asserts
  `extract()` is called exactly once

---

## Behavior table

| User gesture | Pasted text | Clipboard image? | Action |
|--------------|-------------|------------------|--------|
| Bracketed paste, empty | "" | yes | extract → attach (async) |
| Bracketed paste, empty | "" | no | (no flash; nothing happens) |
| Bracketed paste, text | "..." | (any) | text inserted; no image probe |
| Ctrl-V (Linux GNOME) | n/a | yes | probe → extract → attach |
| Ctrl-V (Linux GNOME) | n/a | no | fall through to terminal text paste |
| Alt-V | n/a | yes | extract → attach |
| Alt-V | n/a | no | silent no-op |

---

## Implementation order

1. **PS-NB-1** — service skeleton + tests in isolation. All later steps depend
   on `ClipboardService` existing with `probe()`, `extract()`, and the
   `fired_once` double-dispatch guard.
2. **PS-NB-4** — probe-then-extract optimisation wired into `ClipboardService`.
   Must come before PS-NB-2 so that the Ctrl-V wire-through in PS-NB-2 can
   use the two-step `probe → extract` pattern from day one; implementing
   PS-NB-2 first would require rewriting the Ctrl-V handler a second time.
3. **PS-NB-2** — cli.py wire-through for all three handlers. Depends on both
   PS-NB-1 (service) and PS-NB-4 (probe-first for Ctrl-V).
4. **PS-NB-3** — feedback unification. Independent of PS-NB-2 but placed last
   to avoid touching `feedback.py` twice.

---

## Test file layout

```python
# tests/test_clipboard_service.py
class TestClipboardServiceCore:        # 5 tests (PS-NB-1)
    # test_clipboard_service_probe_off_thread
    # test_clipboard_service_extract_callback_fired_on_event_loop
    # test_clipboard_service_cancel_in_flight_drops_callback
    # test_clipboard_service_timeout_emits_false
    # test_clipboard_service_concurrent_calls_supersede

class TestClipboardServiceProbeFirst:  # 2 tests (PS-NB-4)
    # test_ctrl_v_runs_probe_first_skips_extract_when_no_image
    # test_ctrl_v_extract_only_when_probe_true

# tests/tui/test_paste_handler.py
class TestBracketedPasteAsync:         # 3 tests (PS-NB-2)
    # test_bracketed_paste_returns_within_50ms_with_pending_marker
    # test_bracketed_paste_attach_image_when_worker_succeeds
    # test_bracketed_paste_no_attach_when_worker_fails

class TestCtrlVProbeFallthrough:       # 2 tests (PS-NB-2)
    # test_ctrl_v_falls_through_to_text_paste_when_no_image
    # test_ctrl_v_attaches_image_when_worker_succeeds

class TestPasteFlashUnification:       # 2 tests (PS-NB-3)
    # test_paste_flash_consistent_across_input_and_app_path
    # test_paste_flash_skipped_below_threshold

# Total: 14 tests
```

---

## Risks

- prompt_toolkit thread-safety: `loop.call_soon_threadsafe` requires the
  asyncio loop to still be running. If user is exiting, callback may be
  dropped — acceptable.
- Cancellation cannot kill the underlying subprocess; we drop the callback
  but the subprocess runs to completion. Worst case 15 s extra system load
  (rare, since user has to spam-press paste).
- `_flash_pt_hint` is a **new** private method on the CLI class that writes a
  transient status string to the existing `_pt_status_text` reactive, which
  prompt_toolkit renders in the toolbar. Implementation: set the reactive and
  schedule a `call_later` to clear it after ~2 s. Full toolbar design is
  out-of-scope for this spec.
- `_next_clip_image_path()` is an **existing** helper on the CLI class that
  returns the next `Path` for a clipboard image staging file. No changes
  required.
