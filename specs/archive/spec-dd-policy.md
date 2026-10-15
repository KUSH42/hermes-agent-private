# Drag-and-Drop — Policy Refinements Spec (SPEC-DD-POLICY)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** DD-BHV-1..5, DD-UX-2, DD-UX-3
**Not addressed (out of scope):** DD-UX-1 (hint persistence 8 s — deferred to SPEC-IB-VISUAL hint-duration tuning)
**Test file:** `tests/test_file_drop_policy.py` (+ `tests/tui/test_drop_policy.py`)
**Estimated tests:** ~16

---

## Summary

Refine drag-and-drop policy across six dimensions: directory handling,
unsupported-binary feedback, image-extension coverage (HEIC/AVIF), token
quoting, greedy-prefix bound, modal-queue replay, and undo support. Each
addresses a real failure path observed in
`AUDIT_imagebar_paste_drop_2026-05-09.md`.

---

## DD-PL-1 — Directory drop policy

### Problem

`classify_dropped_file` returns `kind="directory"` and `format_link_token`
inserts the directory path as a plain link token. Dropping a folder onto an
LLM is rarely useful and there's no clarification.

### Fix

Default: reject directories. Optional config `display.drop_directory_as_glob:
false` to expand to `dir/**/*`. The `allow_directory` flag is read from
`self.app.config.display.drop_directory_as_glob` inside `handle_file_drop_inner`
and passed through to `classify_dropped_file`:

```python
# file_drop.py
def classify_dropped_file(path: Path, cwd: Path, *, allow_directory: bool = False) -> DroppedFile:
    if not path.exists():
        return DroppedFile(path=path, kind="invalid", reason="file no longer exists")
    if not path.is_file():
        if path.is_dir() and allow_directory:
            return DroppedFile(path=path, kind="directory_glob")
        return DroppedFile(path=path, kind="directory_rejected",
                           reason="drop a file, not a folder (use /index <dir>)")
    # ...existing image/text/binary branches...
```

`handle_file_drop_inner` formats `directory_glob` as `format_link_token(path) + "/**/*"`.

### Behavior table

| `path.exists()` | `path.is_file()` | `allow_directory` | Returned kind |
|---|---|---|---|
| False | — | — | `"invalid"` (reason: "file no longer exists") |
| True | True | — | Existing image/text/binary branch (unchanged) |
| True | False (dir) | False (default) | `"directory_rejected"` (reason: "drop a file, not a folder (use /index <dir>)") |
| True | False (dir) | True | `"directory_glob"` → formatted as `<quoted-path>/**/*` |

### Tests (3)

- `test_classify_directory_default_rejected_with_hint_reason` — calls `classify_dropped_file(dir_path, cwd, allow_directory=False)`, asserts `kind == "directory_rejected"` and `reason` contains "use /index"
- `test_classify_directory_with_allow_flag_returns_glob_kind` — calls `classify_dropped_file(dir_path, cwd, allow_directory=True)`, asserts `kind == "directory_glob"`
- `test_handle_drop_directory_glob_inserts_globbed_token` — mocks `classify_dropped_file` returning `directory_glob`, calls `handle_file_drop_inner`, asserts inserted token ends with `"/**/*"`

---

## DD-PL-2 — Named-rejection hint

### Problem

`"⚠ dropped 1 unsupported items"` is too generic — user can't tell what was rejected.

### Fix

```python
def handle_file_drop_inner(self, paths: list[Path], remainder: str = "") -> None:
    allow_dir = self.app.config.display.drop_directory_as_glob   # see DD-PL-1
    rejected_names: list[str] = []
    for path in paths:
        d = classify_dropped_file(path, cwd, allow_directory=allow_dir)
        if d.kind in ("unsupported_binary", "directory_rejected", "invalid"):
            rejected_names.append(path.name)
        # ...
    if rejected_names:
        first = rejected_names[0]
        rest = len(rejected_names) - 1
        suffix = f" (+{rest} more)" if rest else ""
        self.app._flash_hint(f"⚠ skipped {first}{suffix} (unsupported)", 2.5)
```

### Tests (2)

- `test_drop_unsupported_hint_includes_first_filename` — drops one unsupported binary, asserts `_flash_hint` called with text containing the filename (e.g. `"skipped myfile.bin"`)
- `test_drop_unsupported_hint_includes_overflow_count` — drops three unsupported binaries, asserts hint text contains `"(+2 more)"`

---

## DD-PL-3 — Image extension coverage

### Problem

`IMAGE_EXTENSIONS` lacks HEIC/HEIF (iOS) and AVIF (modern web).

### Fix

```python
IMAGE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".bmp", ".tiff", ".tif", ".svg", ".ico",
    ".heic", ".heif", ".avif",
})
```

At submission time, verify MIME-type support before passing to the Anthropic
API: call `classify_dropped_file` and check whether the agent's image-submit
path accepts the MIME type. As of 2026-05-09, `image/heic` and `image/avif`
are **not officially listed** in Anthropic's supported image types (only
`image/jpeg`, `image/png`, `image/gif`, `image/webp`). Therefore:

- HEIC/HEIF and AVIF must be converted to PNG via a Pillow conversion shim
  before submission if they are to be sent as vision input.
- If Pillow or its HEIF plugin (`pillow-heif`) is unavailable, classify these
  as `"unsupported_binary"` at submission time (not at drop time) and flash
  an error hint: `"⚠ HEIC/AVIF requires pillow-heif — install it to attach these files"`.
- The `IMAGE_EXTENSIONS` change controls the drop-accept surface only; the
  submission-time guard is a separate step handled by the image-submit path.

### Tests (2)

- `test_image_extensions_include_heic_heif_avif` — asserts `".heic"`, `".heif"`, `".avif"` all in `IMAGE_EXTENSIONS`
- `test_drop_heic_classified_as_image` — creates a mock file with `.heic` suffix, calls `classify_dropped_file`, asserts `kind == "image"`

---

## DD-PL-4 — Shell-safe link token quoting

### Problem

```python
def format_link_token(path: Path, cwd: Path) -> str:
    # target is computed as path.relative_to(cwd) if under cwd, else path
    target = path.relative_to(cwd) if path.is_relative_to(cwd) else path
    text = target.as_posix()
    if " " in text:
        return f'"{text}"'
    return text
```

`/path with "quotes"/file.py` → `"/path with "quotes"/file.py"` — broken.

### Fix

```python
import shlex

def format_link_token(path: Path, cwd: Path) -> str:
    target = path
    if path.is_relative_to(cwd):
        target = path.relative_to(cwd)
    return shlex.quote(target.as_posix())
```

Note: `shlex.quote` always wraps with single-quotes (e.g.
`shlex.quote('dir/file.py')` → `"'dir/file.py'"`). This is a deliberate
behaviour change from the old code, which returned bare paths when no space
was present. The token is inserted into HermesInput as text, not passed to
a shell, so single-quote wrapping is safe for paths without special
characters. Paths with `'` are escaped as `'\''` by `shlex.quote`
(POSIX-safe).

### Tests (2)

- `test_format_link_token_handles_embedded_quotes` — path `/tmp/my "project"/f.py` → `shlex.quote(...)` result contains no unbalanced `"` characters
- `test_format_link_token_simple_path_single_quoted` — path `dir/file.py` → result is `"'dir/file.py'"` (shlex single-quote wrapping; not bare)

---

## DD-PL-5 — Greedy-prefix bound

### Problem

`detect_file_drop_text` in `file_drop.py` (look for the `space_positions`
loop that tries every prefix from longest to shortest as a fallback).
A 2 KB paste with no real path hits ~250 stat syscalls.

### Fix

Bound to first 12 spaces; document.

```python
space_positions = [i for i, c in enumerate(raw) if c == " "][:12]
```

### Tests (1)

- `test_detect_file_drop_greedy_prefix_bounded` — creates a 2 KB string with 30 spaces and no valid paths; patches `Path.exists` to count calls; asserts call count ≤ 12 after `detect_file_drop_text` returns

---

## DD-PL-6 — Drop-during-modal queue + replay

### Problem

`services/watchers.py`, `handle_file_drop_inner` (search for `"file drop unavailable while prompt is open"`):

```python
# services/watchers.py — handle_file_drop_inner guard (approx current state)
_INTERRUPT_ATTRS = ("approval_state", "interrupt_state", "confirm_state")
if any(getattr(self.app, attr, None) is not None for attr in _INTERRUPT_ATTRS):
    self.app._flash_hint("file drop unavailable while prompt is open", 1.5)
    return
```

User loses the drop. Has to redo after dismissing the modal.

The complete set of modal-interrupt attributes to check (all live on `HermesApp`):
- `approval_state` — tool-approval prompt active
- `interrupt_state` — `Ctrl-C` / agent-interrupt prompt active
- `confirm_state` — any generic yes/no confirm dialog active

The replay hook site is `WatchersService._restore_focus_after_interrupt()` — this
is the single site called after every interrupt-state is cleared
(grep `_restore_focus_after_interrupt` in `services/watchers.py`).
If that method does not exist, use `watch_interrupt_state` (reactive watcher
called when `interrupt_state` transitions to `None`) as the replay trigger instead.

### Fix

Add `_pending_drop_queue: list[Path]` to `WatchersService.__init__`.  
In `handle_file_drop_inner`, buffer instead of discarding:

```python
# services/watchers.py

_INTERRUPT_ATTRS = ("approval_state", "interrupt_state", "confirm_state")

def _modal_active(self) -> bool:
    return any(getattr(self.app, attr, None) is not None
               for attr in _INTERRUPT_ATTRS)

def handle_file_drop_inner(self, paths: list[Path], remainder: str = "") -> None:
    if self._modal_active():
        self._pending_drop_queue.extend(paths)
        n = len(paths)
        self.app._flash_hint(
            f"queued {n} path(s) — will attach after prompt closes",
            2.0,
        )
        return
    # ...existing classify/insert logic...

def _restore_focus_after_interrupt(self) -> None:
    # ...existing focus logic...
    if self._pending_drop_queue and not self._modal_active():
        queued = list(self._pending_drop_queue)
        self._pending_drop_queue.clear()
        self.handle_file_drop_inner(queued)
```

If the `_restore_focus_after_interrupt` method does not exist, wire the replay
into a `watch_interrupt_state` reactive watcher that fires when the value
transitions to `None`:

```python
def watch_interrupt_state(self, old, new) -> None:
    if new is None and not self._modal_active() and self._pending_drop_queue:
        queued = list(self._pending_drop_queue)
        self._pending_drop_queue.clear()
        self.handle_file_drop_inner(queued)
```

### Tests (3)

- `test_drop_during_approval_buffered_with_queued_hint` — sets `app.approval_state = sentinel`, calls `handle_file_drop_inner([path])`, asserts `_pending_drop_queue == [path]` and hint flashed with "queued"
- `test_drop_replays_when_approval_resolves` — buffers one path, then clears `approval_state`, triggers `_restore_focus_after_interrupt`/watcher, asserts `_pending_drop_queue` empty and classify called for buffered path
- `test_drop_queue_does_not_replay_while_other_modal_active` — buffers via `approval_state`, then clears `approval_state` but sets `interrupt_state`, asserts queue not consumed

---

## DD-PL-7 — Drop undo

### Problem

Drop replaces selected text in the input with a path token (via
`insert_link_tokens` in `services/watchers.py`). `Ctrl-Z` in `HermesInput`
(TextArea) does not restore the pre-drop text because the mutation bypasses
the TextArea undo stack. If `attached_images` was modified (image attach),
that is also not reverted.

### Fix

**Path A — Textual 8.x `history.checkpoint()` available:**

Verify by checking `HermesInput` (TextArea subclass) for `self.history` attribute
at runtime: `hasattr(inp, "history")`. If present, use:

```python
# services/watchers.py — insert_link_tokens
def insert_link_tokens(self, tokens: list[str]) -> None:
    inp = self.app.query_one("#input-area", HermesInput)
    # Snapshot before mutation for image-undo
    prior_text = inp.text
    prior_attached = list(self.app.attached_images)

    if hasattr(inp, "history"):
        inp.history.checkpoint()          # mark undo boundary before drop

    selection = inp.selection
    payload = " ".join(tokens)
    if selection is not None and not selection.is_empty:
        start, end = inp.selection_flat_range()   # existing helper
        inp.replace_flat(payload, start, end)     # existing method
    else:
        inp.insert(payload)                       # Textual 8.x TextArea.insert

    if hasattr(inp, "history"):
        inp.history.checkpoint()          # mark undo boundary after drop

    # Store for image-undo (single-slot)
    self._last_drop_undo_state = (prior_text, prior_attached)
```

**Path B — `history` not available (fallback):**

If `hasattr(inp, "history")` is False, store the full pre-drop snapshot and
wire a custom undo slot:

```python
# services/watchers.py — __init__ addition
self._last_drop_undo_state: tuple[str, list] | None = None

# In insert_link_tokens, always record snapshot:
prior_text = inp.text
prior_attached = list(self.app.attached_images)
# ... perform mutation ...
self._last_drop_undo_state = (prior_text, prior_attached)
```

Add a `BINDINGS` entry in `HermesInput` (or `WatchersService.on_key` handler)
for `ctrl+z` that checks `_last_drop_undo_state` and restores manually before
delegating to TextArea's default undo:

```python
# input/widget.py — HermesInput, or services/watchers.py on_key
def action_undo(self) -> None:
    ws = self.app.query_one(WatchersService)
    state = ws._last_drop_undo_state
    if state is not None:
        prior_text, prior_attached = state
        ws._last_drop_undo_state = None
        self.load_text(prior_text)
        self.app.attached_images.clear()
        self.app.attached_images.extend(prior_attached)
        return
    # fall through to default TextArea undo
    super().action_undo()
```

**Image-undo always applies both paths**: regardless of whether TextArea
history is available, `_last_drop_undo_state` controls `attached_images`
reversion. This is a single-slot undo (only the most recent drop is
undoable; a second drop overwrites the slot).

### Behavior table

| Scenario | `history` available | Expected on Ctrl-Z |
|---|---|---|
| Text-only drop (no image) | Yes | TextArea history restored; `attached_images` unchanged |
| Text-only drop (no image) | No | `load_text(prior_text)` called; `attached_images` unchanged |
| Image attach drop | Yes | TextArea history restored; `attached_images` reverted to prior list |
| Image attach drop | No | `load_text(prior_text)` called; `attached_images` reverted |
| Second Ctrl-Z after undo | Either | Slot is None; falls through to TextArea default undo |

### Tests (3)

- `test_drop_undo_restores_input_text` — call `insert_link_tokens`, then trigger `action_undo`; assert `inp.text` equals pre-drop value
- `test_drop_undo_removes_attached_image` — attach image via drop, undo; assert `app.attached_images` equals pre-drop list (empty)
- `test_drop_undo_restores_text_selection` — drop over a selection, undo; assert text is restored and undo slot is cleared (`_last_drop_undo_state is None`)

---

## Implementation order

1. **DD-PL-3** — extension coverage (one-liner).
2. **DD-PL-4** — shlex quoting.
3. **DD-PL-5** — greedy-prefix bound.
4. **DD-PL-1** — directory rejection + glob option.
5. **DD-PL-2** — named-rejection hint.
6. **DD-PL-6** — modal queue.
7. **DD-PL-7** — undo (most invasive).

---

## Test file layout

```python
# tests/test_file_drop_policy.py
class TestDirectoryPolicy:        # 3 tests
    # test_classify_directory_default_rejected_with_hint_reason
    # test_classify_directory_with_allow_flag_returns_glob_kind
    # test_handle_drop_directory_glob_inserts_globbed_token

class TestImageExtensions:        # 2 tests
    # test_image_extensions_include_heic_heif_avif
    # test_drop_heic_classified_as_image

class TestLinkTokenQuoting:       # 2 tests
    # test_format_link_token_handles_embedded_quotes
    # test_format_link_token_simple_path_single_quoted

class TestGreedyPrefixBound:      # 1 test
    # test_detect_file_drop_greedy_prefix_bounded

# tests/tui/test_drop_policy.py
class TestRejectionHint:          # 2 tests
    # test_drop_unsupported_hint_includes_first_filename
    # test_drop_unsupported_hint_includes_overflow_count

class TestModalDropQueue:         # 3 tests
    # test_drop_during_approval_buffered_with_queued_hint
    # test_drop_replays_when_approval_resolves
    # test_drop_queue_does_not_replay_while_other_modal_active

class TestDropUndo:               # 3 tests
    # test_drop_undo_restores_input_text
    # test_drop_undo_removes_attached_image
    # test_drop_undo_restores_text_selection

# Total: 16 tests
# Note: tests/test_file_drop_policy.py tests are pure-unit (no app mount needed).
# tests/tui/test_drop_policy.py tests use _FakeApp / SimpleNamespace stubs —
# do NOT run these under the full TUI suite (see CLAUDE.md testing rules).
```

---

## Risks

- Directory rejection changes a previously-working flow (drop dir → link
  token); shipped behind `display.drop_directory_as_glob` config flag.
  Default is rejected; users must opt-in. Old behaviour (bare dir token)
  is gone — no silent regression, but existing workflows that relied on it
  will break visibly (rejected hint rather than silently inserting a
  useless path).
- HEIC/HEIF/AVIF: Anthropic API does not support these natively. Files in
  these formats are accepted at the drop layer (IMAGE_EXTENSIONS change)
  but must be converted to PNG via `pillow-heif` before submission. If
  `pillow-heif` is absent, submission-time classify falls back to
  `"unsupported_binary"` with a clear error hint. Do not attempt to send
  HEIC/AVIF directly to the API.
- `shlex.quote` changes the token format for simple paths (now always
  single-quoted). All downstream consumers of the token (parser, display,
  submission) must tolerate single-quoted paths. Verify `parse_dragged_file_paste`
  strips leading/trailing `'` before `Path(...)` construction.
- Undo uses a single-slot `_last_drop_undo_state`. Multiple successive drops
  overwrite the slot — only the most recent drop is undoable. This is
  intentional for implementation simplicity; document in user-facing help.
- `history.checkpoint()` availability in Textual 8.x: as of Textual 0.80+
  `TextArea` exposes `history` as a `TextAreaHistory` object. If not present,
  the fallback `load_text` path activates — this loses cursor position.
  Acceptable trade-off for the fallback case.
