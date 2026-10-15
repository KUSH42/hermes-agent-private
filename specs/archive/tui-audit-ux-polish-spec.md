# TUI Audit — UX Polish Spec

**Status:** IMPLEMENTED

**Sources:** TUI audit 2026-04-21 (UX + memory findings)  
**Branch target:** `main` → `feat/textual-migration`  
**Files touched:** `input/_history.py`, `widgets/status_bar.py`, `_browse_types.py`, `app.py`, `input/widget.py`

---

## Issue inventory

| ID | Severity | File | Problem |
|----|----------|------|---------|
| U1 | MEMORY | `input/_history.py:58–63` | History file grows without bound on disk |
| U2 | UX | `widgets/status_bar.py:398` | Browse mode status bar loses anchor type context |
| U3 | UX | `widgets/status_bar.py:368–382` | Idle tip rotates while user is mid-typing |
| U4 | UX | `widgets/status_bar.py:87–89` | Minimal error hint shows only `^Z` — no label |

---

## U1 — History file truncation

**File:** `hermes_cli/tui/input/_history.py`

### Background

`_save_to_history` appends to `~/.hermes_history` on every non-slash, non-empty submission. `_MAX_HISTORY = 200` (in `_constants.py`) caps the in-memory list, but the on-disk file grows indefinitely. After extended use the file can reach several MB, making the `_load_history` `read_text()` call at startup perceptibly slow.

**Dependency:** U1 extends the `_save_history_to_file` worker introduced in the perf spec (P1). Implement P1 first.

### Design

Inside `_save_history_to_file` (the P1 thread worker): after the append, if the in-memory list has reached `_MAX_HISTORY`, atomically rewrite the file from the current in-memory snapshot.

**Atomic rewrite:** write to a `.tmp` sibling file, then `os.replace()` — POSIX-atomic, avoids partial writes if the process is killed mid-write.

**Thread safety:** `_save_history_to_file` runs in a thread worker while `self._history` is owned by the event loop. Reading `self._history` from the thread would be a data race. The fix: take the snapshot on the event loop (in the sync part of `_save_to_history`) and pass it as a parameter to the worker. The worker never touches `self._history` directly.

```python
# input/_history.py — add to module-level imports (os not currently imported):
import os

# sync part of _save_to_history (on event loop):
def _save_to_history(self, text: str) -> None:
    if not text.strip() or text.startswith("/"):
        return
    try:
        self._history.remove(text)
    except ValueError:
        pass
    self._history.append(text)
    # Trim in-memory list and snapshot only when a new unique entry pushed us over
    # the cap. Duplicate submissions (remove+append same text) keep length unchanged,
    # so no trim fires — avoids a file rewrite on every repeated query.
    snapshot: list[str] | None = None
    if len(self._history) > _MAX_HISTORY:
        self._history = self._history[-_MAX_HISTORY:]
        snapshot = list(self._history)   # 200-entry snapshot, taken on event loop
    self._save_history_to_file(text, snapshot)

@work(thread=True)
def _save_history_to_file(self, text: str, snapshot: list[str] | None = None) -> None:
    """Append entry to disk, or rewrite to truncate when snapshot is provided.

    When snapshot is provided it already contains `text` (snapshot was taken
    after append+trim on the event loop, so text is the last entry). A full
    rewrite makes the separate append redundant — skip it to avoid a
    write-then-overwrite sequence.
    """
    if snapshot is not None:
        # Rewrite includes text; no need to append first.
        _rewrite_history_file(snapshot)
        return
    try:
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write("\n")
            for line in text.split("\n"):
                f.write(f"+{line}\n")
    except OSError:
        pass


def _rewrite_history_file(entries: list[str]) -> None:
    """Atomically rewrite the history file to contain only `entries`. Module-level helper."""
    tmp = _HISTORY_FILE.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            for entry in entries:
                f.write("\n")
                for line in entry.split("\n"):
                    f.write(f"+{line}\n")
        os.replace(tmp, _HISTORY_FILE)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
```

`_rewrite_history_file` is a **module-level function** (not a `@work` method). It's called from inside `_save_history_to_file` which is already in a thread worker — no need for another dispatch.

### Test coverage

- `test_history_file_truncated_at_cap`: fill `_history` to `_MAX_HISTORY` entries, call `_save_to_history` once more (triggering the rewrite path), `await pilot.pause(delay=0.1)`, read the file and assert it contains exactly `_MAX_HISTORY` entries.
- `test_history_rewrite_atomic_cleanup`: patch `os.replace` to raise `OSError`, call `_rewrite_history_file`, assert `.tmp` file is deleted and no exception propagates.

---

## U2 — Browse mode anchor type in StatusBar

**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/_browse_types.py`

### Background

The browse mode status bar (lines 398–417) reads `app.browse_index` and `app._browse_total` but never surfaces the *type* of the focused anchor. Users navigating with Tab can't tell what's selected (turn / code / tool / media) without looking at the output pane.

**`BrowseAnchorType` enum** (from `_browse_types.py`):

```python
class BrowseAnchorType(enum.Enum):
    TURN_START = "turn_start"
    CODE_BLOCK = "code_block"
    TOOL_BLOCK = "tool_block"
    MEDIA      = "media"
```

There is also `_BROWSE_TYPE_GLYPH: dict[str, str]` at module level in `_browse_types.py` mapping `anchor_type.value` → single-char glyph. The new tag map follows the same pattern but uses `.name` (the Python enum member name) as the key, since the tag-generation code uses `anchor_type.name`.

### Design

Define `_BROWSE_TYPE_TAG` at module level in `status_bar.py` (not inside `render()` — recreating a dict on every render tick is wasteful). Note: `_BROWSE_TYPE_GLYPH` lives in `_browse_types.py` because it maps anchor types to glyphs used by the browse engine itself. `_BROWSE_TYPE_TAG` is a display-layer concern used only by `StatusBar` — keeping it in `status_bar.py` is correct; no need to add a cross-module dependency to `_browse_types.py` for a StatusBar-only feature.

```python
# status_bar.py — module level, below other constants:
_BROWSE_TYPE_TAG: dict[str, str] = {
    # Keys are BrowseAnchorType.name values (Python enum member names)
    "CODE_BLOCK": "code",
    "TOOL_BLOCK": "tool",
    "MEDIA":      "media",
    # TURN_START omitted — turns are the baseline anchor type; showing "turn"
    # constantly adds noise. All unknown types also fall through to "" (no tag).
}
```

**Format change:**

```
# BEFORE
BROWSE L2 ▸3/18

# AFTER (TOOL_BLOCK focused)
BROWSE [tool] L2 ▸3/18

# AFTER (CODE_BLOCK focused)
BROWSE [code] L2 ▸3/18

# AFTER (TURN_START focused — no tag)
BROWSE L2 ▸3/18
```

Tag is inserted between `BROWSE` and the `detail_badge` / `▸N/M` segment.

**Implementation** (inside `StatusBar.render()`, in the `if browse:` branch):

```python
# Derive anchor type tag
anchors = getattr(app, "_browse_anchors", [])
type_tag = ""
if 0 <= browse_idx < len(anchors):
    anchor_type = getattr(anchors[browse_idx], "anchor_type", None)
    if anchor_type is not None:
        type_name = anchor_type.name if hasattr(anchor_type, "name") else ""
        type_tag = _BROWSE_TYPE_TAG.get(type_name, "")
type_badge = f" [{type_tag}]" if type_tag else ""

# Updated format string (replaces line 398):
left = Text(f"BROWSE{type_badge}{detail_badge} ▸{browse_idx + 1}/{browse_total}", style="bold")
```

**Width note:** `[code]` / `[tool]` add 6 chars. The inline hint is only appended at `width >= 40` (short hint) or `width >= 60` (full hint). The type badge appears before the hint text, so the overall line remains within terminal width for typical sizes (80+ cols). No additional width guard needed.

### Test coverage

- `test_browse_status_shows_tool_tag`: set `app.browse_mode = True`, mock `app._browse_anchors = [BrowseAnchor(anchor_type=BrowseAnchorType.TOOL_BLOCK, ...)]`, set `app.browse_index = 0`, render `StatusBar`, assert `"[tool]"` in rendered text.
- `test_browse_status_omits_turn_tag`: same with `TURN_START` anchor — assert `"[turn]"` not in output and `"[" not in` the BROWSE segment.
- `test_browse_status_empty_anchors_no_crash`: `_browse_anchors = []`, `browse_index = 0`, assert no exception and no tag in output.

---

## U3 — Idle tip rotation guard while typing

**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`, `hermes_cli/tui/input/widget.py`

### Background

`StatusBar._rotate_hint` (lines 368–382) fires every ~5 s and rotates idle tips when no agent/browse/error is active. It does not check whether the user has text in the input area. When composing a multi-line prompt, the idle tip rotates mid-composition — visually distracting.

### Design

Add `input_has_content: reactive[bool]` (with `repaint=False`) to `HermesApp`. This is a **new reactive** — it does not currently exist on `HermesApp`. Set it from `HermesInput` whenever the text content changes.

**In `app.py` (HermesApp reactive declarations):**

```python
input_has_content: reactive[bool] = reactive(False, repaint=False)
```

**In `input/widget.py` — `HermesInput.on_text_area_changed`** (line 370, the existing text-change handler):

```python
def on_text_area_changed(self, event: TextArea.Changed) -> None:
    # ... existing logic (path completion trigger, etc.) ...
    try:
        self.app.input_has_content = bool(self.text.strip())
    except Exception:
        pass
```

Also reset to `False` in the submit handler (text is cleared on submit, but `on_text_area_changed` will fire with empty text anyway — setting it there is sufficient; no separate reset needed).

**In `StatusBar._rotate_hint`** — add one guard:

```python
def _rotate_hint(self) -> None:
    app = self.app
    is_idle = (
        not getattr(app, "agent_running", False)
        and not getattr(app, "command_running", False)
        and not getattr(app, "browse_mode", False)
        and not bool(getattr(app, "status_error", ""))
        and not getattr(app, "input_has_content", False)   # ← new guard
    )
    if not is_idle:
        return
    tips = self._get_idle_tips()
    self._hint_idx = (self._hint_idx + 1) % len(tips)
    self.refresh()
```

### Test coverage

- `test_tip_rotation_suppressed_while_typing`: set `app.input_has_content = True`, call `_rotate_hint()` directly, assert `_hint_idx` unchanged.
- `test_tip_rotation_resumes_after_clear`: set `False`, call `_rotate_hint()`, assert `_hint_idx` advanced by 1.
- `test_input_has_content_set_on_type`: async test — type into `HermesInput`, assert `app.input_has_content == True`.
- `test_input_has_content_cleared_on_submit`: async test — type then submit, assert `app.input_has_content == False`.

---

## U4 — Minimal error hint label

**File:** `hermes_cli/tui/widgets/status_bar.py`

### Background

`_build_hints` (line 89) produces `minimal = f"[bold {k}]^Z[/]"` for the `error` phase — just the key badge, no label. At narrow terminals (< 48 cols), users who haven't memorised keybindings have no context for what `^Z` does. `^Z undo` is 7 printable chars — comfortably fits even at 48 cols with 2-char padding (44 usable chars).

### Change

One-line change in `_build_hints`:

```python
elif phase == "error":
    long_ = _fmt([("^Z", "undo"), ("^C", "new prompt"), ("F1", "help")])
    medium = long_
    short = _fmt([("^Z", None), ("^C", None), ("F1", None)])
    minimal = f"[bold {k}]^Z[/] [dim]undo[/dim]"   # was: f"[bold {k}]^Z[/]"
```

**Cache note:** `_hint_cache` is a module-level dict keyed by `(phase, key_color)`. Since this is a source-code change (not a runtime skin swap), any cached `("error", ...)` entries from a prior process run are in a different Python process and are irrelevant. Within a running process, the cache is populated lazily — the corrected `_build_hints` will be called the first time `error` phase is requested. No cache invalidation logic is needed.

### Test coverage

- `test_error_minimal_hint_has_label`: call `_build_hints("error", "#5f87d7")`, assert `"undo"` in `result["minimal"]`.

---

## Implementation order

1. U4 (minimal error hint) — one line, zero risk
2. U3 (input_has_content guard) — small: one reactive + one guard + one setter
3. U2 (browse anchor type badge) — read-only StatusBar change
4. U1 (history file truncation) — extends P1's worker; implement after P1 is merged

---

## Tests summary

| ID | New tests | Notes |
|----|-----------|-------|
| U1 | 2 | File truncated at cap, atomic cleanup on failure |
| U2 | 3 | Tool tag shown, turn tag omitted, empty anchors |
| U3 | 4 | Rotation suppressed, resumed, reactive set, reactive cleared |
| U4 | 1 | Minimal hint has "undo" label |
| **Total** | **10** | |
