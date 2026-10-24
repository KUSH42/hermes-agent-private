# Tool Block — Hint Row & Feedback Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit M2, M5, M7, M6, M8, L3, L5
**Test file:** `tests/tui/test_hint_row_feedback_polish.py`
**Estimated tests:** 22

---

## Summary

The hint row duplicates affordances already shown as buttons (retry/copy_err appear as chip *and* hint), the first-focus toggle hint shows once per session and never again, "F1" appears with no label, `action_open_primary` flashes "opening…" at different times across its branches, HTML clipboard copies leak `/tmp` files forever, F1 marks all categories discovered even when used to *close* the overlay, and power-key bindings (`C`, `H`, `I`, `O`, `E`, `P`, `Y`) are completely undiscoverable except via F1.

This spec deduplicates the hint/chip overlap, re-shows the toggle hint after long unfocus, labels F1, normalizes the open flash, moves the HTML temp-file out of `/tmp` with rotation, gates the F1 discovery side-effect on open-only, and rotates one power-key tip into the hint row per response.

---

## HF-A — Hint row dedupes vs visible action chips

### Problem

`_actions.py:521-525`:

```python
if rs.is_error and not any(h[0] == "Enter" and h[1] == "retry" for h in primary):
    contextual.insert(0, ("r", "retry"))
```

Action-row already shows `[retry]` button. Hint shows `r retry`. Same key, same label, two widgets.

`copy_err` analogous: `e stderr` hint + footer chip + footer text "press e for stderr". Three places.

### Fix

`_build_hint_text` consults footer state to skip already-visible chips:

```python
def _build_hint_text(self) -> "Any":
    # ... existing setup ...
    visible_action_kinds = self._visible_footer_action_kinds()
    contextual: list[tuple[str, str]] = []
    if _block_streaming:
        contextual.append(("f", "tail"))
    bar = self._get_omission_bar()
    if bar is not None:
        contextual.append(("*", "all"))
    if rs is not None:
        if rs.stderr_tail and "copy_err" not in visible_action_kinds:
            contextual.append(("e", "stderr"))
        if self._result_paths_for_action() and "open_first" not in visible_action_kinds:
            contextual.append(("o", "open"))
        if any(a.kind == "url" for a in (rs.artifacts or ())):
            contextual.append(("u", "urls"))
        if any(a.kind == "edit_cmd" and a.payload for a in (rs.actions or ())):
            contextual.append(("E", "edit"))
        if rs.is_error and "retry" not in visible_action_kinds:
            contextual.insert(0, ("r", "retry"))
        if not _block_streaming and not rs.is_error:
            contextual.insert(0, ("t", "render as"))
```

New helper:

```python
def _visible_footer_action_kinds(self) -> set[str]:
    fp = getattr(self, "_footer_pane", None)
    if fp is None or fp.styles.display == "none":
        return set()
    try:
        return {
            getattr(b, "name", "") for b in fp._action_row.query(".--action-chip")
        } - {""}
    except Exception:
        # Best-effort DOM query during layout; partial DOM is expected at startup
        return set()
```

When footer is hidden (panel collapsed), all action_kinds count as "not visible" — hint resumes showing them.

### Tests (4)

- `test_hint_skips_retry_when_chip_visible` — error + footer expanded → hint omits `r retry`
- `test_hint_shows_retry_when_collapsed` — error + collapsed → hint shows `r retry`
- `test_hint_skips_stderr_when_chip_visible` — stderr present + footer expanded → hint omits `e stderr`
- `test_hint_shows_url_always` — urls have no chip surface → hint always shows `u urls` when applicable

---

## HF-B — Toggle hint re-shows after long unfocus

### Problem

`_actions.py:442-450`:

```python
if getattr(self, "_toggle_hint_shown", False):
    return
# ... flash once ...
self._toggle_hint_shown = True
```

Per-panel boolean, never reset. User who refocuses hours later sees no reminder.

### Fix

Time-based reshow:

```python
TOGGLE_HINT_RESHOW_SECONDS = 300  # 5 minutes

def on_focus(self) -> None:
    self._maybe_show_discovery_hint()
    self._refresh_collapsed_strip()
    now = time.monotonic()
    last_shown = getattr(self, "_toggle_hint_shown_at", 0.0)
    if now - last_shown < TOGGLE_HINT_RESHOW_SECONDS:
        return
    block = getattr(self, "_block", None)
    if block is not None:
        header = getattr(block, "_header", None)
        if not getattr(header, "_has_affordances", False):
            return
    self._toggle_hint_shown_at = now
    self._flash_header("(Enter) toggle", tone="accent")
```

Replaces `_toggle_hint_shown` boolean with `_toggle_hint_shown_at` timestamp. In `__init__`, remove `self._toggle_hint_shown = False` and add `self._toggle_hint_shown_at: float = 0.0`.

### Tests (3)

- `test_toggle_hint_first_focus_flashes` — fresh panel + focus → flash fires
- `test_toggle_hint_immediate_refocus_silent` — focus → blur → focus 1s later → no flash
- `test_toggle_hint_reshows_after_window` — focus → wait > 300s → focus → flash fires

---

## HF-C — F1 hint shows label

### Problem

`_actions.py:541-542`:

```python
if _power_keys_exist:
    t.append("  F1", style="bold dim")
```

Bare "F1" with no descriptor.

### Fix

```python
if _power_keys_exist:
    t.append("  F1 ", style="bold dim")
    t.append("help", style="dim")
```

Also gate: only show when total hint width allows it (>40 cells). If hint is narrow already (`width < 50`), drop the F1 hint — narrow row is for primary only.

`width` is obtained from `self.size.width` (the rendered column count of the hint widget). `_build_hint_text` reads it at call time: `width = self.size.width`.

```python
width = self.size.width
narrow = width < 50
# ...
if _power_keys_exist and not narrow:
    t.append("  F1 ", style="bold dim")
    t.append("help", style="dim")
```

### Tests (2)

- `test_f1_hint_shows_label_at_wide_width` — width 100 → "F1 help" rendered
- `test_f1_hint_omitted_at_narrow_width` — width 40 → no F1

---

## HF-D — `action_open_primary` flashes "opening…" before launch in all branches

### Problem

`_actions.py:57-98`. Two branches:

1. Header path-clickable: flash *after* `_open_path_action` returns
2. Editor path: flash *before* `safe_edit_cmd`
3. URL/file path: flash *before* `safe_open_url`

Branch 1 is the outlier — user clicks, blocking call may take >100ms, no acknowledgement during the wait.

### Fix

Move flash to top of each branch. Verify `import sys` is present at module top of `_actions.py`; add if absent.

```python
def action_open_primary(self) -> None:
    import os, shlex
    header = getattr(self._block, "_header", None)
    if header is not None and getattr(header, "_path_clickable", False) and header._full_path:
        self._flash_header("opening…")  # MOVED UP
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        try:
            self.app._open_path_action(header, header._full_path, opener, False)
        except Exception:
            self._flash_header("open failed", tone="error")
        return
    # ... rest unchanged (already flashes early)
```

Failure paths flash an error message, overwriting the "opening…" hint.

### Tests (2)

- `test_open_primary_header_path_flashes_before_call` — patch `_open_path_action` to record call order → flash precedes call
- `test_open_primary_header_path_flash_error_on_failure` — `_open_path_action` raises → flash "open failed" with error tone

---

## HF-E — HTML clipboard tempfile uses `~/.cache/hermes/clipboard/` with rotation

### Problem

`_actions.py:308-318`:

```python
tmp_path = f"/tmp/hermes_copy_{int(_time.time())}.html"
with open(tmp_path, "w") as f:
    f.write(html)
```

Per-copy tempfile in `/tmp`, never cleaned. Long sessions accumulate.

### Fix

Use `~/.cache/hermes/clipboard/`. Prune entries older than 24 hours on session start. Add a small helper module `hermes_cli/tui/clipboard_cache.py`:

```python
import logging, os, time
from pathlib import Path

_log = logging.getLogger(__name__)

CACHE_DIR = Path.home() / ".cache" / "hermes" / "clipboard"
RETENTION_SECONDS = 24 * 60 * 60

def cache_dir() -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR

def write_html(html: str) -> Path:
    d = cache_dir()
    path = d / f"copy_{int(time.time())}.html"
    path.write_text(html, encoding="utf-8")
    return path

def prune_expired(now: float | None = None) -> int:
    """Delete entries older than RETENTION_SECONDS. Returns count deleted."""
    if not CACHE_DIR.exists():
        return 0
    cutoff = (now if now is not None else time.time()) - RETENTION_SECONDS
    deleted = 0
    for entry in CACHE_DIR.iterdir():
        try:
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
                deleted += 1
        except OSError:
            _log.debug("prune skipped %s", entry, exc_info=True)
    return deleted
```

`action_copy_html` calls `write_html` instead of inline open. App `on_mount` (existing lifecycle hook) calls `clipboard_cache.prune_expired()` once.

If `cache_dir()` raises (e.g. permission denied), propagate — `action_copy_html` already wraps clipboard operations in try/except with error flash; no fallback to `/tmp` needed.

### Tests (4)

- `test_write_html_creates_file_in_cache_dir` — call → file exists under CACHE_DIR
- `test_prune_deletes_old_files` — touch file with mtime - 25h → prune → file gone
- `test_prune_keeps_recent_files` — touch file with mtime - 1h → prune → file remains
- `test_action_copy_html_uses_cache_dir` — patch `write_html` to record args → `action_copy_html` calls it

---

## HF-F — F1 discovery mark gated on open

### Problem

`_actions.py:422-437`:

```python
def action_show_help(self):
    for _cat in ToolCategory:
        _comp_mod._DISCOVERY_SHOWN_CATEGORIES.add(_cat)  # always
    overlay = self.app.query_one(ToolPanelHelpOverlay)
    if overlay.has_class("--visible"):
        overlay.remove_class("--visible")  # CLOSING
    else:
        overlay.add_class("--visible")
```

Closing the overlay still marks all categories as "discovered" — closing != discovering.

### Fix

```python
def action_show_help(self):
    from hermes_cli.tui.overlays import ToolPanelHelpOverlay
    from textual.css.query import NoMatches
    try:
        overlay = self.app.query_one(ToolPanelHelpOverlay)
    except NoMatches:
        # overlay not yet mounted; action is a no-op before TUI is fully composed
        return
    is_opening = not overlay.has_class("--visible")
    if is_opening:
        overlay.add_class("--visible")
        from . import _completion as _comp_mod
        from hermes_cli.tui.tool_category import ToolCategory
        for _cat in ToolCategory:
            _comp_mod._DISCOVERY_SHOWN_CATEGORIES.add(_cat)
    else:
        overlay.remove_class("--visible")
```

### Tests (2)

- `test_f1_open_marks_discovery` — overlay hidden → action → all categories discovered
- `test_f1_close_does_not_mark_discovery` — overlay visible → action → discovered set unchanged

---

## HF-G — Power-key tip rotates into hint row per response

### Problem

Bindings `C` (copy ANSI), `H` (copy HTML), `I` (copy invocation), `O` (open URL), `E` (edit cmd), `P` (copy path), `Y` (copy input) exist. Hint row never lists any of them. Only F1 reveals them.

### Fix

Add a "rotating tip" slot. Per-response state on the App selects one power-key tip; hint row shows it as the *last* contextual entry when there is room.

```python
# hermes_cli/tui/services/tool_tips.py (new)

POWER_KEY_TIPS = (
    ("Y", "copy input"),
    ("C", "copy +color"),
    ("H", "copy HTML"),
    ("I", "copy invocation"),
    ("O", "open URL"),
    ("E", "edit cmd"),
    ("P", "copy full path"),
)

_tips = list(POWER_KEY_TIPS)
_idx: int = 0


def current_tip() -> tuple[str, str]:
    """Return the current tip without advancing."""
    return _tips[_idx % len(_tips)]


def advance() -> None:
    """Advance to the next tip. Call once per response completion."""
    global _idx
    _idx += 1


def reset() -> None:
    """Test-only reset. Do not call in production code."""
    global _idx
    _idx = 0
```

Service exposes `current_tip()` (returns current without advancing) and `advance()` (called from response-completion lifecycle hook). App lifecycle calls `advance()` on each new response so the tip changes per-message but stays stable within a response.

Tests must call `tool_tips.reset()` in `setup_method` to prevent order-dependent state across test cases.

`_build_hint_text` appends the current tip when:

- not narrow (width >= 50)
- there is at least 1 free slot after primary + 2 contextual + F1
- `rs is not None` (block has completed)

Use `dim italic` style to differentiate from active hints.

### Tests (5)

- `test_power_key_tip_rotates_per_advance` — `advance()` then `current_tip()` → different from before
- `test_power_key_tip_stable_within_response` — two calls without advance → same tip
- `test_hint_row_includes_tip_when_room` — wide hint row + completed block → last entry is rotating tip in dim italic
- `test_hint_row_omits_tip_when_narrow` — width 40 → no tip
- `test_hint_row_omits_tip_when_streaming` — block streaming → no tip (rs is None or block_streaming True)

---

## Implementation order

1. **HF-F** + **HF-C** + **HF-D** — small isolated fixes, ship together
2. **HF-A** — depends on footer query helper; medium risk
3. **HF-B** — independent; low risk
4. **HF-E** — new module + lifecycle wiring; medium risk
5. **HF-G** — new service + integration; ship last so existing hint behavior stays stable while debugging

---

## Test file layout

```python
# tests/tui/test_hint_row_feedback_polish.py

class TestHintDedup: ...           # 4 tests (HF-A)
class TestToggleHintReshow: ...    # 3 tests (HF-B)
class TestF1HintLabel: ...         # 2 tests (HF-C)
class TestOpenPrimaryFlash: ...    # 2 tests (HF-D)
class TestClipboardCache: ...      # 4 tests (HF-E)
class TestF1DiscoveryGate: ...     # 2 tests (HF-F)
class TestPowerKeyTipRotation: ... # 5 tests (HF-G)
# Total: 22 tests
```

HF-A/HF-B/HF-C/HF-D/HF-F use existing ToolPanel test fixtures. HF-E is pure file-IO testing under `tmp_path`. HF-G has a pure service test plus integration via hint_row builder.
