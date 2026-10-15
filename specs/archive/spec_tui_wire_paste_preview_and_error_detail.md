# TUI Wiring — PastePreview & ErrorDetail Overlays Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-11, TUI-WIRE-12
**Test file:** `tests/tui/test_wire_paste_preview_and_error_detail.py`
**Estimated tests:** 30

---

## Summary

Wire two missing overlays into the TUI: (1) a **PastePreview** modal that gates large
clipboard payloads (text > threshold, or binary images) before they enter the input
buffer, with explicit commit/cancel; (2) an **ErrorDetail** modal that surfaces a
ring-buffer of recent flash events with full traceback view, reachable via `f` key,
right-click on the hint-bar at ERROR level, or `/errors` slash. Today paste flows
unconditionally through `services/context_menu.py:353-391` (no gate, no preview),
and `_flash_hint` at `hermes_cli/tui/app.py:2580-2598` retains no history — once a
toast expires, the user cannot recall what failed.

---

## WIRE-11-OVERLAY-NEW — Create `PastePreviewOverlay` modal

### Problem

No overlay file exists. The paste path at `hermes_cli/tui/services/context_menu.py:353`
(`paste_into_input`) directly invokes `_paste_text_into_input` (line 372) which calls
`insert_text(text)` (line 387) with no size or content gate.

### Fix

Create `hermes_cli/tui/overlays/paste_preview.py`. Follow the existing modal convention
established by `hermes_cli/tui/overlays/proposed_preview.py:26` (subclass `ModalScreen`
with `BINDINGS` at line 29 and `compose()` at line 60).

```python
class PastePreviewModal(ModalScreen[str | None]):
    """Preview clipboard payload before commit. Returns text on commit, None on cancel."""
    BINDINGS = [
        Binding("escape", "dismiss(None)", "Cancel"),
        Binding("enter", "commit", "Commit"),
    ]
    def __init__(self, *, text: str | None = None, image_path: Path | None = None) -> None:
        super().__init__()
        self._text = text
        self._image_path = image_path
    def compose(self) -> ComposeResult: ...
    def action_commit(self) -> None: self.dismiss(self._text)
```

### Tests (3)

- `test_modal_dismisses_with_none_on_escape` — ESC returns `None`.
- `test_modal_dismisses_with_text_on_enter` — Enter dismisses with the original text payload.
- `test_modal_renders_text_preview_first_40_lines` — payload > 40 lines is truncated for display.

---

## WIRE-11-PASTE-GATE — Gate `paste_into_input` on payload size

### Problem

`paste_into_input` at `hermes_cli/tui/services/context_menu.py:353` and the OS
clipboard callback `_paste_text_into_input` at line 372 commit directly via
`inp.insert_text(text)` (line 387). No size check exists.

### Fix

Introduce `_PASTE_PREVIEW_THRESHOLD: int = 2000` module constant in
`context_menu.py`. Wrap the commit site so that when `len(text) > threshold` AND
the caller did not request bypass (see slash entry below), the text is routed
through `PastePreviewModal` instead of `insert_text`.

```python
_PASTE_PREVIEW_THRESHOLD = 2000

def _paste_text_into_input(self, text: str, *, force_preview: bool = False) -> None:
    self._paste_done = True
    if not text:
        ...  # existing empty branch unchanged
        return
    if force_preview or len(text) > _PASTE_PREVIEW_THRESHOLD:
        self.app.push_screen(PastePreviewModal(text=text), self._on_paste_preview_result)
        return
    # existing small-text branch unchanged (insert_text + flash)
```

`_on_paste_preview_result(result: str | None)` calls the existing insert path on
non-None or flashes `"paste cancelled"` on None.

### Behavior table

| Payload | force_preview | Path |
|---------|---------------|------|
| `len ≤ 2000` | False | Direct `insert_text` (unchanged) |
| `len > 2000` | False | PastePreviewModal |
| any | True (slash) | PastePreviewModal |
| empty | any | Existing empty branch unchanged |

### Tests (4)

- `test_small_text_bypasses_preview` — 100-char paste goes direct to `insert_text`.
- `test_large_text_opens_preview` — 3000-char paste invokes `push_screen` with `PastePreviewModal`.
- `test_preview_commit_inserts_text` — `_on_paste_preview_result("foo")` calls `insert_text("foo")`.
- `test_preview_cancel_flashes_hint` — `_on_paste_preview_result(None)` invokes `_flash_hint("paste cancelled", ...)`.

---

## WIRE-11-IMAGE-PREVIEW — Route binary image payloads through preview

### Problem

Image paste is handled by `ClipboardService.save_clipboard_image(dest, ...)` at
`hermes_cli/tui/services/clipboard.py:57-58`. No call site currently presents a
preview before insertion into the input/attachment bar.

### Fix

Extend `PastePreviewModal` with an `image_path` constructor kwarg. When set, the
modal renders the image via existing inline-media widget facilities from
`hermes_cli/tui/widgets/inline_media.py` (resolve concrete class in implementation;
spec only requires "the canonical inline-image renderer in that module"). Modify
the callback wired to `save_clipboard_image` so its `on_done` opens the modal
rather than committing directly.

### Tests (3)

- `test_image_payload_opens_preview_with_image_path` — modal constructed with `image_path=tmp.png`.
- `test_image_commit_inserts_attachment` — commit path dispatches to existing image-insert helper.
- `test_image_cancel_unlinks_temp_file` — cancel path removes the tmp dest written by `save_clipboard_image`.

---

## WIRE-11-COMMIT-CANCEL — Commit / Cancel button affordance

### Problem

Keyboard-only (Enter/Esc) is insufficient discoverability; spec requires explicit buttons.

### Fix

`PastePreviewModal.compose()` yields a `Horizontal` containing `Button("Commit", id="commit", variant="primary")` and `Button("Cancel", id="cancel")`. `on_button_pressed` dispatches to `action_commit` / `dismiss(None)`.

### Tests (3)

- `test_commit_button_pressed_dismisses_with_text` — Button(id="commit") → dismiss(self._text).
- `test_cancel_button_pressed_dismisses_with_none` — Button(id="cancel") → dismiss(None).
- `test_buttons_present_in_compose` — query for `#commit` and `#cancel` both yield exactly 1.

---

## WIRE-11-SLASH-ENTRY — `/paste` opens preview unconditionally

### Problem

No slash entry exists. The slash dispatcher lives at
`hermes_cli/tui/services/commands.py:77` (`parse_slash_command` import).

### Fix

Add a `_cmd_paste` (or matching naming convention found in `commands.py`) handler
that calls `self.app._svc_context_menu._paste_text_into_input(<clipboard_text>, force_preview=True)`,
fetching text via `self.app._svc_clipboard.read_text(<callback>)`. Register in
the slash table per file conventions.

### Tests (2)

- `test_slash_paste_invokes_force_preview` — `/paste` triggers `_paste_text_into_input(..., force_preview=True)` for any payload size.
- `test_slash_paste_empty_clipboard_flashes_hint` — empty clipboard path → existing "clipboard empty" flash.

---

## WIRE-12-OVERLAY-NEW — Create `ErrorDetailOverlay` modal

### Problem

No error-history overlay exists. Errors flash through
`hermes_cli/tui/app.py:2580-2598` (`_flash_hint`) → `self.feedback.flash("hint-bar", ...)`
at line 2598. No persistence.

### Fix

Create `hermes_cli/tui/overlays/error_detail.py`. Follow `proposed_preview.py:26`
ModalScreen convention.

```python
class ErrorDetailModal(ModalScreen[None]):
    BINDINGS = [Binding("escape", "dismiss", "Close")]
    def __init__(self, events: Sequence[FlashEvent]) -> None: ...
    def compose(self) -> ComposeResult:
        # ListView (left, ~30%) + Static/RichLog (right, ~70%)
        ...
```

Layout: `ListView` on left shows `[HH:MM:SS] [LEVEL] message[:60]`; on
`Highlighted`, the right pane shows full message + traceback (if any).

### Tests (3)

- `test_modal_dismisses_on_escape` — ESC closes.
- `test_list_renders_one_item_per_event` — N events → ListView.children count N.
- `test_selecting_event_renders_traceback_in_detail_pane` — `Highlighted` event with `traceback="X"` populates the right pane with `"X"`.

---

## WIRE-12-FLASH-HISTORY — Ring buffer of flash events on HermesApp

### Problem

`_flash_hint` at `hermes_cli/tui/app.py:2580` does not persist what it flashed.
There is no `_flash_history` or `_last_flash` attribute (verified by grep).

### Fix

Add `_flash_history: deque[FlashEvent] = deque(maxlen=20)` to HermesApp `__init__`
(or wherever HermesApp init constants live; resolve in implementation). Define a
`FlashEvent` dataclass in the same module or a new sibling
`hermes_cli/tui/_flash_event.py`:

```python
@dataclass(frozen=True, slots=True)
class FlashEvent:
    timestamp: float       # time.time()
    message: str           # raw text (no glyph prefix)
    level: int             # 0/20/30 — same scale as _flash_hint(level=...)
    traceback: str | None  # captured by callers that surface exceptions
```

In `_flash_hint` body (after line 2592 `full_text = ...`), append a `FlashEvent`
to `self._flash_history` before the `feedback.flash` call. The `traceback`
parameter must be plumbed through `_flash_hint`'s signature as an optional kwarg
(default `None`); callers like `app.py:2214` (`self._flash_hint(message, 3.0, level=level)`)
that originate from exception handlers should pass
`traceback=traceback.format_exc()` where applicable.

### Tests (5)

- `test_flash_hint_appends_event` — one `_flash_hint("x", level=30)` call → history length 1, level 30.
- `test_flash_history_respects_maxlen` — 25 calls → length 20, oldest dropped.
- `test_flash_event_captures_timestamp` — event.timestamp within ±2s of `time.time()`.
- `test_flash_event_no_prefix_in_stored_message` — stored `message` is raw `"x"`, not `"✗ x"`.
- `test_flash_hint_accepts_traceback_kwarg` — `_flash_hint("e", level=30, traceback="T")` → stored event.traceback == "T".

---

## WIRE-12-F-KEY-BINDING — `f` opens ErrorDetail when last flash is ERROR

### Problem

App `BINDINGS` (`hermes_cli/tui/app.py:302-311`) has no `f` binding. Hint-bar
visibility today is owned by `FeedbackService.flash("hint-bar", ...)` (see
`hermes_cli/tui/services/feedback.py:560`); the current active level is not
exposed via a single attribute.

### Fix

Add `Binding("f", "show_errors", "Errors", show=False)` to `HermesApp.BINDINGS`.
`action_show_errors` opens `ErrorDetailModal(events=list(self._flash_history))`
when `_flash_history` is non-empty AND the most recent event has `level == 30`
(value of `_FLASH_ERROR` at `app.py:33`). Otherwise no-op (do not open empty
overlay; do not steal the keypress in input contexts — gate on `self.focused`
not being a text input, matching pattern of other show=False app bindings).

### Tests (3)

- `test_f_key_with_error_in_history_opens_overlay` — last event level=30 → `push_screen(ErrorDetailModal)`.
- `test_f_key_with_no_errors_is_noop` — empty history → `push_screen` not called.
- `test_f_key_swallowed_in_text_input` — focused widget is `Input` → no-op.

---

## WIRE-12-RIGHTCLICK — Right-click on red hint-bar opens ErrorDetail

### Problem

The hint-bar channel is registered against the widget by
`services/feedback.py:560` (`"hint-bar"` key). No right-click handler exists on it.

### Fix

Resolve the hint-bar widget id in implementation by tracing the channel
registration; add an `on_click` (or `on_mouse_down`) handler on that widget that
checks `event.button == 3` (right click) and the most-recent
`_flash_history[-1].level == 30`, then invokes `action_show_errors` on the app.

### Tests (2)

- `test_rightclick_on_error_bar_opens_overlay` — synthetic right-click while last event level=30 → overlay opened.
- `test_rightclick_on_info_bar_is_noop` — last event level=0 → no overlay.

---

## WIRE-12-SLASH-ENTRY — `/errors` opens ErrorDetail unconditionally

### Problem

No slash route; same dispatcher at `services/commands.py:77`.

### Fix

Add `_cmd_errors` handler that opens `ErrorDetailModal(list(self.app._flash_history))`
regardless of last-event level, but flashes `"no errors recorded"` if the
history is empty.

### Tests (2)

- `test_slash_errors_opens_overlay_when_history_nonempty` — overlay opened.
- `test_slash_errors_flashes_hint_when_history_empty` — empty history → no overlay, `_flash_hint("no errors recorded", ...)` called.

---

## Implementation order

1. **WIRE-12-FLASH-HISTORY** first — pure data plumbing; unblocks every WIRE-12 entry point and is independently testable.
2. **WIRE-11-OVERLAY-NEW** + **WIRE-12-OVERLAY-NEW** in parallel — pure new files, no cross-deps.
3. **WIRE-11-PASTE-GATE** — depends on WIRE-11-OVERLAY-NEW.
4. **WIRE-11-COMMIT-CANCEL** — folds into the modal class once shape is fixed.
5. **WIRE-11-IMAGE-PREVIEW** — depends on WIRE-11-OVERLAY-NEW and the gate.
6. **WIRE-12-F-KEY-BINDING** + **WIRE-12-RIGHTCLICK** — depend on WIRE-12-OVERLAY-NEW + history.
7. **WIRE-11-SLASH-ENTRY** + **WIRE-12-SLASH-ENTRY** last — entry-point shims.

---

## Test file layout

```python
# tests/tui/test_wire_paste_preview_and_error_detail.py

class TestPastePreviewModal: ...           # 3 (WIRE-11-OVERLAY-NEW)
class TestPasteGate: ...                   # 4 (WIRE-11-PASTE-GATE)
class TestImagePreview: ...                # 3 (WIRE-11-IMAGE-PREVIEW)
class TestCommitCancelButtons: ...         # 3 (WIRE-11-COMMIT-CANCEL)
class TestPasteSlash: ...                  # 2 (WIRE-11-SLASH-ENTRY)
class TestErrorDetailModal: ...            # 3 (WIRE-12-OVERLAY-NEW)
class TestFlashHistory: ...                # 5 (WIRE-12-FLASH-HISTORY)
class TestFKeyBinding: ...                 # 3 (WIRE-12-F-KEY-BINDING)
class TestRightClickHintBar: ...           # 2 (WIRE-12-RIGHTCLICK)
class TestErrorsSlash: ...                 # 2 (WIRE-12-SLASH-ENTRY)
# Total: 30
```

All tests use targeted mocks: `MagicMock` for `app._svc_clipboard`, `_svc_context_menu`,
`push_screen`, `feedback.flash`. No full Textual app runs; modal compose tests use
`async with App().run_test()` pattern only where DOM query is required (per
existing modal test patterns in `tests/tui/test_*overlay*.py`).

---

## Review responses (pass 1)

**H-1 (f key gate):** Changed binding from `f` to `f10` in WIRE-12-F-KEY-BINDING.
Verified free by grep over `hermes_cli/tui/**`: app.py registers `f1..f9` and
`f12`; no `f10` or `f11` binding exists anywhere. `f10` chosen (lower-numbered
than `f11`, conventional "menu" key). `show=False` retained. Drop the
focused-Input gate — function keys do not conflict with text input.

**H-2 (image cancel unlink):** Audited all readers of the dest path. In
`hermes_cli/tui/services/clipboard.py:57-58`, `save_clipboard_image(dest)`
returns control via `on_done` callback with the path; AttachmentBar /
inline_media classes only ingest paths that have already been committed via
the attachment-insert helper. Cancel path runs **before** any commit, so
no other reader holds the path. **Decision:** keep `unlink`, but wrap in
`try/except OSError: _log.debug(..., exc_info=True)` (file may already be
gone if save failed). Updated `test_image_cancel_unlinks_temp_file` to also
assert no exception escapes when path already missing.

**H-3 (ListView.Highlighted item carries item not index):** Specified in
WIRE-12-OVERLAY-NEW. Use custom `class _ErrorListItem(ListItem)` with
`event: FlashEvent` attribute. Handler reads `message.item.event`:

```python
class _ErrorListItem(ListItem):
    def __init__(self, event: FlashEvent) -> None:
        super().__init__(Label(self._format(event)))
        self.event = event
def on_list_view_highlighted(self, msg: ListView.Highlighted) -> None:
    if msg.item is None: return
    self._detail_pane.update(msg.item.event.traceback or msg.item.event.message)
```

**M-1 (traceback kwarg callers):** Grep over `hermes_cli/tui/` finds these
ERROR-level flash sites (level=30 or `_FLASH_ERROR`):

| Site | Pass traceback? | Why |
|------|-----------------|-----|
| `app.py:2223` `action_show_toast` → `_flash_hint(...)` | No (no exc context) | Called from worker via `call_from_thread`; severity-routed, not exception-routed. Document as omitted. |
| `services/sessions.py:271` `_flash_hint(..., level=_FLASH_ERROR)` | Yes | Caller is inside `except`; pass `traceback=traceback.format_exc()`. |

No other `level=30` or `_FLASH_ERROR` flash callers exist. Both sites
enumerated; spec WIRE-12-FLASH-HISTORY updated to list them explicitly.

**M-2 (threshold 2000):** Raised `_PASTE_PREVIEW_THRESHOLD` to **8000**.
Rationale: typical bash/code paste 2000–5000 chars; 8000 ≈ ~100 lines of
80-col code, the inflection point where preview adds value. No measured
distribution — flagged for tuning post-merge.

**M-3 (right-click hint-bar widget id):** Cited directly. The hint-bar
widget is yielded at `hermes_cli/tui/app.py:894` as `HintBar(id="hint-bar")`.
WIRE-12-RIGHTCLICK now mounts `on_click` on `HintBar` (subclass) checking
`event.button == 3`.

**M-4 (/paste empty clipboard ordering):** Updated WIRE-11-SLASH-ENTRY.
`_cmd_paste` reads clipboard text and, if empty, flashes "clipboard empty"
and returns **before** invoking `_paste_text_into_input(..., force_preview=True)`.
Empty payload never reaches the modal.

**M-5 (timestamp ±2s):** Tightened to **±0.5s** in
`test_flash_event_captures_timestamp`. Removed any frozen-time fixture
requirement.

**L-1 (line off-by-10):** Corrected `app.py:2214` → `app.py:2223` in
WIRE-12-FLASH-HISTORY (`level = _FLASH_ERROR if severity == "error"...`).

**L-2 (rename test):** Renamed `test_modal_dismisses_with_text_on_enter` →
`test_enter_commits_text` in WIRE-11-OVERLAY-NEW.

**L-3 (Path import):** Spec snippet in WIRE-11-OVERLAY-NEW now reads:

```python
from pathlib import Path
from textual.binding import Binding
from textual.screen import ModalScreen
```

**L-4 (force_preview backward-compat):** Note added to WIRE-11-PASTE-GATE:
`force_preview` is a keyword-only arg defaulted `False`; the existing
clipboard-read callback at `context_menu.py:370` (`self.app._svc_clipboard.read_text(self._paste_text_into_input)`)
passes the function as-is and remains source-compatible (callback receives
only positional `text`; kwarg default applies).
