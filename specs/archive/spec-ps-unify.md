# Paste — Unified Resolver + OS-Clipboard Right-Click Spec (SPEC-PS-UNIFY)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** PS-IMPL-2, PS-IMPL-4, PS-DSGN-2 (from the Paste audit issue tracker; PS-DSGN-2 = right-click paste broken for OS clipboard)
**Test file:** `tests/test_file_drop_resolver.py` (new top-level file, not under `hermes_cli/`) + `tests/tui/test_right_click_paste.py`
**Estimated tests:** ~14

---

## Summary

Drop-detection logic is duplicated across three call sites
(`HermesInput._on_paste`, `HermesInput.on_text_area_changed`,
`HermesInput._on_key` enter), each with subtly different rules. Consolidate
into a single resolver with explicit single/multi-line modes and partial-
success returns. Fix the right-click → Paste menu action which currently
reads `app.clipboard` (Textual internal), so on a fresh start with nothing
ever copied inside the TUI it pastes empty even though the OS clipboard has
content; route that path through the ClipboardService from SPEC-PS-NONBLOCKING.

---

## PS-UN-1 — `resolve_dropped_paths` single resolver

### Problem

```python
# hermes_cli/tui/input/widget.py:634  — Paste path
dropped_paths = parse_dragged_file_paste(event.text)

# hermes_cli/tui/input/widget.py:487  — Enter on full-text path
drop_match = detect_file_drop_text(raw)

# hermes_cli/tui/input/widget.py:682  — post-mutation diff
match = detect_file_drop_text(raw_text)
```

Three call sites, three variants of the same intent. Quote stripping, single
vs multi-line bias, and the greedy-prefix recovery are reimplemented.

### Fix

Add `DropResolution` and `resolve_dropped_paths` to
`hermes_cli/file_drop.py`:

```python
# hermes_cli/file_drop.py
@dataclass(frozen=True)
class DropResolution:
    paths: list[Path]
    remainder_text: str = ""

    @property
    def is_empty(self) -> bool:
        return not self.paths

def resolve_dropped_paths(text: str, *, multi_line: bool = True) -> DropResolution:
    """Single source of truth for drag-and-drop / pasted-path detection.

    multi_line=True  → split on newlines first (like parse_dragged_file_paste):
                        each line is a candidate path token.
    multi_line=False → treat the whole string as a single line (like
                        detect_file_drop_text): greedy-prefix recovery only.

    Returns a DropResolution with valid paths plus any leftover text that
    was not consumed. Caller decides whether to insert remainder as text or
    discard it.
    """
    ...
```

### Behavior table

| `text` input | `multi_line` | `paths` result | `remainder_text` |
|---|---|---|---|
| `/a.py\n/b.txt` | `True` | `[Path('/a.py'), Path('/b.txt')]` | `""` |
| `/a.py\n/b.txt` | `False` | `[]` (no single-line match) | `/a.py\n/b.txt` |
| `/real.py bogus` | `False` | `[Path('/real.py')]` | `"bogus"` |
| `some prose text` | `True` | `[]` | `"some prose text"` |
| `"/path with spaces/f.py"` | `True` | `[Path('/path with spaces/f.py')]` | `""` |

The two existing functions become thin shims (backward-compatible, no callers
change at this step):

- `parse_dragged_file_paste(text)` → `resolve_dropped_paths(text, multi_line=True).paths or None`
- `detect_file_drop_text(text)` → `resolve_dropped_paths(text, multi_line=False)` packed into `FileDropMatch`

### Tests (5)

- `test_resolve_multi_line_yields_all_valid_paths` — two valid paths on separate lines both appear in `DropResolution.paths`
- `test_resolve_single_line_with_quoted_path_extracts_correctly` — quoted path with spaces resolves to one `Path` entry
- `test_resolve_partial_success_returns_paths_plus_remainder` — mix of valid path and prose token: valid path in `paths`, prose in `remainder_text`
- `test_resolve_no_paths_in_prose_returns_empty` — pure prose input returns `DropResolution` with empty `paths` and full text as `remainder_text`
- `test_resolve_three_call_sites_agree_for_same_input` — for an input of one valid path string, shims `parse_dragged_file_paste` and `detect_file_drop_text` both agree with `resolve_dropped_paths`

---

## PS-UN-2 — Partial-success insertion

### Problem

Current `parse_dragged_file_paste` (line 167 of `hermes_cli/file_drop.py`)
returns `None` if **any** token doesn't exist as a path — losing the valid
paths the user dropped alongside invalid ones.

Additionally, `HermesInput.FilesDropped` (defined at `input/widget.py:120`)
only carries `paths: list[Path]` — there is no field for leftover text, so
remainder text cannot be routed through the existing message.

### Fix

**Step A — Extend `FilesDropped` to carry remainder text**

```python
# hermes_cli/tui/input/widget.py:120
class FilesDropped(Message):
    """Emitted when terminal drag-and-drop pastes one or more local paths."""

    def __init__(self, paths: list[Path], remainder_text: str = "") -> None:
        super().__init__()
        self.paths = paths
        self.remainder_text = remainder_text
```

All three existing call sites (`widget.py:490`, `widget.py:638`,
`widget.py:686`) keep passing only `paths` — the new `remainder_text` defaults
to `""` so they are backward-compatible.

**Step B — Update `_on_paste` to use the resolver**

```python
# hermes_cli/tui/input/widget.py — _on_paste (currently line 631)
async def _on_paste(self, event: events.Paste) -> None:
    resolution = resolve_dropped_paths(event.text, multi_line=True)
    if resolution.paths:
        self.post_message(
            self.FilesDropped(resolution.paths, resolution.remainder_text)
        )
        event._no_default_action = True
        event.stop()
        return
    # ...existing >80 chars hint and super()._on_paste(event)...
```

**Step C — `WatchersService.handle_file_drop_inner` inserts remainder**

`WatchersService` has no `insert_text_at_cursor` helper. Use the existing
`insert_link_tokens` private path (which calls `inp.insert_text`) as the
model. Add a new private helper `_insert_plain_text(text: str)` that mirrors
the cursor-position logic from `insert_link_tokens` but without path-linking
formatting:

```python
# hermes_cli/tui/services/watchers.py — new private helper
def _insert_plain_text(self, text: str) -> None:
    """Insert raw text at the input cursor (no link formatting)."""
    try:
        inp = self.app.query_one("#input-area")
    except NoMatches:
        return
    if hasattr(inp, "insert_text"):
        inp.insert_text(text)
    elif hasattr(inp, "value"):
        inp.value = f"{getattr(inp, 'value', '')}{text}"
```

`handle_file_drop_inner` signature change:

```python
def handle_file_drop_inner(self, paths: list[Path], remainder: str = "") -> None:
    # ...existing classification + image_paths + link_tokens...
    if remainder:
        self._insert_plain_text(remainder)
    # ...existing hint composition...
```

The `handle_file_drop` public caller at line 330 and the queue-replay at
line 328 pass only `paths`; the default `remainder=""` keeps them
backward-compatible.

### Tests (4)

- `test_paste_partial_success_inserts_paths_and_remainder_text` — `FilesDropped` message carries both a valid path and the remainder string when paste contains mixed valid/invalid tokens
- `test_paste_no_paths_falls_through_to_normal_text_paste` — pure prose paste does not emit `FilesDropped` and does not stop the event
- `test_paste_remainder_inserted_at_cursor_not_appended` — `_insert_plain_text` calls `inp.insert_text` (not value concat) when the method is available
- `test_files_dropped_message_remainder_defaults_to_empty` — existing callers of `FilesDropped(paths)` work without passing `remainder_text`

---

## PS-UN-3 — Right-click → Paste reads OS clipboard

### Problem

```python
# hermes_cli/tui/services/context_menu.py:349
def paste_into_input(self) -> None:
    """Paste app clipboard content into the input and flash a paste hint."""
    app = self.app
    try:
        inp = app.query_one("#input-area")
        text = app.clipboard
        if not text:
            inp.focus()
            app._flash_hint("clipboard empty", 1.5)
            return
        if hasattr(inp, "insert_text"):
            inp.insert_text(text)
        elif hasattr(inp, "value"):
            inp.value = f"{getattr(inp, 'value', '')}{text}"
        inp.focus()
        app._flash_hint(f"⎘  {len(text)} chars pasted", 1.2)
    except NoMatches:
        pass
```

`app.clipboard` only carries values that the TUI itself copied via Textual's
internal clipboard store. A user who just `Ctrl-C`-ed text from a browser will
see "clipboard empty" when right-clicking → Paste.

### Fix

**Step A — Add `ClipboardService.read_text()` in SPEC-PS-NONBLOCKING**

`ClipboardService` (defined in SPEC-PS-NONBLOCKING as
`hermes_cli/services/clipboard.py`) must gain a `read_text` method before
PS-UN-3 can land. The method signature and contract are:

```python
def read_text(self, on_done: Callable[[str], None], timeout: float = 3.0) -> None:
    """Read plain text from the OS clipboard off-thread.

    Tries in order: xclip -o -selection clipboard, wl-paste --no-newline,
    PowerShell Get-Clipboard. Calls on_done("") on all-failure. Calls
    on_done(text) on success. Always calls on_done exactly once, on the
    calling thread's app event loop via app.call_from_thread().
    """
```

This method follows the same off-thread + callback pattern as `probe()` and
`extract()` already defined in SPEC-PS-NONBLOCKING.

**Step B — Rewrite `paste_into_input` in `context_menu.py`**

```python
# hermes_cli/tui/services/context_menu.py:349
def paste_into_input(self) -> None:
    """Paste into input: app clipboard first, then OS clipboard fallback."""
    text = self.app.clipboard
    if text:
        self._paste_text_into_input(text)
        return
    # Fall back to OS clipboard via ClipboardService (off-thread, no UI freeze).
    self.app._clipboard_svc.read_text(self._paste_text_into_input)

def _paste_text_into_input(self, text: str) -> None:
    """Insert text at cursor and flash hint; focus input even on empty."""
    if not text:
        try:
            self.app.query_one("#input-area").focus()
        except NoMatches:
            pass
        self.app._flash_hint("clipboard empty", 1.5)
        return
    try:
        inp = self.app.query_one("#input-area")
    except NoMatches:
        return
    if hasattr(inp, "insert_text"):
        inp.insert_text(text)
    else:
        inp.value = f"{getattr(inp, 'value', '')}{text}"
    inp.focus()
    self.app._flash_hint(f"⎘  {len(text)} chars pasted", 1.2)
```

Note: `_paste_text_into_input` calls `inp.focus()` in the empty-text branch
(matching the current behavior of `paste_into_input` which focuses before
flashing the "empty" hint).

**Step C — Async flicker guard**

Because `read_text` is async (off-thread callback), show a transient
`⏳ checking…` hint only if the OS read takes longer than 50 ms to prevent
flicker on fast machines. The 50 ms gate is implemented via a
`self.app.set_timer(0.05, show_checking_hint)` that cancels itself if
`_paste_text_into_input` has already been called:

```python
def paste_into_input(self) -> None:
    text = self.app.clipboard
    if text:
        self._paste_text_into_input(text)
        return
    # _paste_done is set here (not in __init__) because it is ephemeral
    # per-call state. It is always written before set_timer fires, so
    # the _show_checking closure will always read a valid bool.
    self._paste_done = False
    def _show_checking():
        if not self._paste_done:
            self.app._flash_hint("⏳ checking…", 1.0)
    self.app.set_timer(0.05, _show_checking)
    self.app._clipboard_svc.read_text(self._paste_text_into_input)

def _paste_text_into_input(self, text: str) -> None:
    self._paste_done = True
    # ...rest as above...
```

### Tests (5)

- `test_right_click_paste_reads_app_clipboard_first` — when `app.clipboard` is non-empty, `_clipboard_svc.read_text` is never called
- `test_right_click_paste_falls_back_to_os_clipboard_when_app_empty` — when `app.clipboard` is `""`, `_clipboard_svc.read_text` is called with `_paste_text_into_input` as callback
- `test_right_click_paste_inserts_text_at_cursor` — `_paste_text_into_input("hello")` calls `inp.insert_text("hello")` and flashes hint
- `test_right_click_paste_flashes_empty_hint_when_both_empty` — `_paste_text_into_input("")` flashes "clipboard empty" hint and focuses the input
- `test_right_click_paste_checking_hint_not_shown_on_fast_read` — `_paste_done=True` before the 50 ms timer fires means the `⏳ checking…` hint is suppressed

---

## Implementation order

1. **PS-UN-1** — Add `DropResolution` + `resolve_dropped_paths` to `file_drop.py`; make the two existing functions thin shims. No call sites change. Existing `test_cli_file_drop.py` and `tests/hermes_cli/test_file_drop.py` continue to pass unmodified.
2. **PS-UN-2** — Extend `FilesDropped.remainder_text`, add `_insert_plain_text` helper to `WatchersService`, update `handle_file_drop_inner` signature, update `_on_paste` to use resolver. Depends on PS-UN-1 (`resolve_dropped_paths` must exist).
3. **PS-UN-3** — Add `ClipboardService.read_text()` in SPEC-PS-NONBLOCKING first (gate), then rewrite `paste_into_input`. Depends on neither PS-UN-1 nor PS-UN-2 functionally, but should land last to avoid merge conflicts with the `context_menu.py` touch in PS-UN-2's broader widget wiring.

---

## Test file layout

```python
# tests/test_file_drop_resolver.py  (new top-level file, parallel to tests/test_cli_file_drop.py)
class TestResolveDroppedPaths:    # 5 tests (PS-UN-1)
class TestPartialSuccess:         # 4 tests (PS-UN-2)

# tests/tui/test_right_click_paste.py  (new file under tests/tui/)
class TestPasteIntoInputOSClipboard:  # 5 tests (PS-UN-3)

# Total: 14 tests
```

All tests use `types.SimpleNamespace` stubs and `unittest.mock.MagicMock` for
app/service dependencies. No full app runs — `_paste_text_into_input` and
`_insert_plain_text` are callable directly on a stub service instance.

---

## Risks

- The shim pattern means existing tests in `tests/test_cli_file_drop.py` and
  `tests/hermes_cli/test_file_drop.py` continue to pass without modification.
  The new partial-success behavior is only reachable via `resolve_dropped_paths`
  directly or via the updated `_on_paste` — the shims preserve nil-on-full-miss
  semantics.
- `ClipboardService.read_text()` does not exist yet — PS-UN-3 is gated on
  SPEC-PS-NONBLOCKING landing `read_text`. Coordinate: merge SPEC-PS-NONBLOCKING
  first, then PS-UN-3.
- Right-click paste was previously instant (synchronous); now has an async OS
  read path. The 50 ms flicker guard (Step C of PS-UN-3) prevents visible
  `⏳ checking…` on fast desktops while still informing users on slow paths
  (WSL, remote).
