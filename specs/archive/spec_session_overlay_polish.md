# SessionOverlay — Layout, Tokens, Delete Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** SessionOverlay UX (screenshot 2026-05-09): cramped layout, no token visibility, no delete affordance
**Owner file:** `hermes_cli/tui/overlays/_legacy.py` (`SessionOverlay`, `_SessionRow`)
**Test file:** `tests/tui/test_session_overlay.py`
**Estimated tests:** ~30  <!-- SO-1: 6, SO-2: 10, SO-3: 14 -->

---

## Summary

The `/sessions` (`Ctrl+J`) overlay currently lists sessions as ad-hoc lines built from a single f-string. Three concrete gaps fall out of the screenshot:

1. **Layout is unaligned and unscannable.** Titled rows and `untitled` rows use different column widths because `[dim]untitled[/dim]` injects markup into the slot reserved for the plain title text — width math is off and the relative-time / turns columns drift. There is no column header, no row separator, and no visual anchor for the selected row beyond `$accent 20%` background.
2. **No tokens-in-context column.** The `sessions` table already stores `input_tokens / output_tokens / cache_read_tokens / cache_write_tokens / reasoning_tokens` per session (`hermes_state.py:56-60`). Users have no way to see at a glance which historical session is heavy / cheap to resume.
3. **No delete affordance.** The overlay only navigates and resumes. Pruning still requires the `hermes sessions delete` CLI subcommand; common cleanup of the visible 20 rows is impossible without leaving the TUI.

This spec rebuilds `_SessionRow` with a fixed column grid, adds a tokens column fed by `list_sessions_rich`, and adds a `D` keybinding plus inline confirm row to delete the selected session in-overlay.

Out of scope: filtering / search inside the overlay, multi-select delete, branching / merge UX, the worktree `_SessionsTab` (different surface).

---

## SO-1 — Column grid + header row + selection chevron

### Problem

`_SessionRow._build_label()` (`overlays/_legacy.py:283`) builds a single Static with:

```python
return f"{bullet} {label:<32}  {rel:<10}  {turn_count} {turn_word}"
```

`label` is either a plain title or `[dim]untitled[/dim]`. The 32-cell width pad counts the markup characters, so `untitled` rows visually under-shoot the title column by 11 cells, throwing off the time and turns columns. The overlay also has no column header, so the user has to infer which slot is what, and there is no row separator beyond a 1-cell highlight band on `--selected`.

### Fix

Replace the f-string with a fixed-column builder that operates on display-width-stripped text and renders a Rich `Text` object so we can mark dim spans explicitly (no markup pollution of the layout math).

**Required new imports in `_legacy.py`** (file currently has no Rich imports):
```python
from rich.text import Text
from rich.style import Style
```
These must be added to the import block alongside the existing Textual imports.

`_build_label` accepts a `selected: bool = False` parameter so `_update_selection` can pass the current state without re-reading CSS classes:

```python
def _build_label(self, selected: bool = False) -> Text:
    ...  # selector slot: "› " if selected else "  "
```

`_update_selection` (on `SessionOverlay`) must call both `set_class` **and** `update` so the selector glyph changes in the displayed text. The full replacement body (preserving the existing `scroll_to_widget` call from line 226):

```python
def _update_selection(self) -> None:
    try:
        rows = list(self.query(_SessionRow))
    except Exception:
        _log.debug("SessionOverlay._update_selection: query failed", exc_info=True)
        return
    for i, row in enumerate(rows):
        is_sel = (i == self._selected_idx)
        row.set_class(is_sel, "--selected")
        row.update(row._build_label(selected=is_sel))  # SO-1: update selector glyph
    # C2: scroll to keep selected row visible (unchanged)
    if 0 <= self._selected_idx < len(rows):
        try:
            self.query_one("#sess-scroll", ScrollableContainer).scroll_to_widget(
                rows[self._selected_idx], animate=False
            )
        except NoMatches:
            pass
```

This is required because `Static` bakes its content at construction; a CSS class toggle alone cannot change displayed text.

Column grid (left-to-right):

| Slot       | Width    | Notes                                                          |
|------------|----------|----------------------------------------------------------------|
| selector   | 2        | `"› "` when row is selected, else `"  "` (replaces bullet column for affordance) |
| current    | 2        | `"● "` when `is_current`, else `"  "` (kept distinct from selector so a non-current selected row is unambiguous) |
| title      | flexible | `min 18`; computed as `max(18, overlay.content_size.width − 2 − 2 − 11 − 9 − 9 − 3 − 2)` (subtracting: selector+current fixed block + last + turns + tokens + 3 trailing column separators + 2 for `_SessionRow`'s `padding: 0 1` which reduces the displayable area; selector and current are fused with no separator between them); ellipsize on right with `…` when over budget; render in `$text-muted` italic when title is empty (literal text `untitled`) |
| last       | 11       | right-padded to 11 cells, e.g. `"4d ago     "`, `"just now   "` |
| turns      | 9        | right-aligned to 9 cells; 0–999: `f"{n:>3} {'turn ' if n==1 else 'turns'}"` (e.g. `"  4 turns"`, `"  1 turn "`); 1_000–9_999: `f"{n//1000}k turn"` right-aligned (e.g. `"  1k turn"`, `"  9k turn"`); 10_000–99_999: same formula, wider result (e.g. `" 10k turn"`, `" 99k turn"`); ≥100_000: `">99k turn"` (fixed cap) |
| tokens     | 9        | see SO-2 — right-aligned to 9 cells, e.g. `" 1.2k tok"` / `"    — tok"` |

Padding between columns: 1 space after each of title, last, and turns (3 separators total; selector and current are adjacent without a separator between them). The title slot width is computed by `SessionOverlay._render_rows` from `self.content_size.width` at render time — **`_SessionRow` does not compute its own width**. `_render_rows` is always called from the event loop after mount, so `content_size.width` is valid at that point. The `title_width=18` default is only used in tests that construct `_SessionRow` in isolation. **Note:** `_SessionRow` has `padding: 0 1` (line 96 in `DEFAULT_CSS`), so its displayable content area is `overlay.content_size.width − 2`. The formula subtracts this padding (the extra `− 2` at the end) so the total text width fits within the row's content area without clipping. Instead, `_SessionRow.__init__` accepts a `title_width: int` argument, defaulting to 18 if not supplied. `_render_rows` computes and passes it explicitly:

```python
title_width = max(18, self.content_size.width - 2 - 2 - 11 - 9 - 9 - 3 - 2)
row = _SessionRow(
    s, is_current=is_current, idx=i,
    title_width=title_width, heavy_threshold=self._heavy_threshold,  # SO-2
)
```

`_SessionRow.__init__` must assign `self._title_width` and `self._heavy_threshold` **before** the `super().__init__(self._build_label(), **kwargs)` call, since `_build_label()` reads both at construction. `heavy_threshold` is passed down from `SessionOverlay` so `_build_label` can apply the correct color without re-reading config:

```python
def __init__(self, session_meta, is_current, idx, title_width=18, heavy_threshold=200_000, **kwargs):
    self._meta = session_meta
    self._is_current = is_current
    self._idx = idx
    self._title_width = title_width          # must precede super().__init__
    self._heavy_threshold = heavy_threshold  # must precede super().__init__
    super().__init__(self._build_label(), **kwargs)
    if is_current:
        self.add_class("--current")
```

Add a `preserve_idx: int | None = None` parameter to `_render_rows`. When provided, it overrides the internal `self._selected_idx = 0` reset so callers can reflow without losing the user's position. The full replacement body (existing header-update block from lines 200–211 is preserved unchanged; SO-1 additions are annotated):

```python
def _render_rows(self, sessions: list[dict], *, preserve_idx: int | None = None) -> None:
    """Render session rows after worker completes (event-loop only)."""
    self._sessions = sessions
    try:
        scroll = self.query_one("#sess-scroll", ScrollableContainer)
    except NoMatches:
        return
    scroll.remove_children()
    current_id = getattr(getattr(self.app, "cli", None), "session_id", None)
    title_width = max(18, self.content_size.width - 2 - 2 - 11 - 9 - 9 - 3 - 2)  # SO-1
    rows: list["_SessionRow"] = []
    for i, s in enumerate(sessions):
        is_current = (s.get("id") == current_id)
        row = _SessionRow(  # SO-1 + SO-2
            s, is_current=is_current, idx=i,
            title_width=title_width, heavy_threshold=self._heavy_threshold,
        )
        rows.append(row)
    if rows:
        scroll.mount(*rows)
    else:
        scroll.mount(Static("[dim]No sessions found[/dim]"))
    # Existing header-update block (lines 200-211, unchanged)
    current_label = ""
    for s in sessions:
        if s.get("id") == current_id:
            current_label = s.get("title") or (s.get("id", "")[-8:] if s.get("id") else "")
            break
    try:
        self.query_one("#sess-header", Static).update(
            f"[bold]Sessions[/bold]  [dim]Current: {current_label}[/dim]"
        )
    except NoMatches:
        pass
    # SO-1: update column header with computed title_width
    try:
        self.query_one("#sess-columns", Static).update(self._build_column_header(title_width))
    except NoMatches:
        pass
    # SO-1: preserve_idx overrides unconditional reset to 0
    if preserve_idx is not None:
        self._selected_idx = min(preserve_idx, max(0, len(sessions) - 1))
    else:
        self._selected_idx = 0
    self._update_selection()
```

`on_resize` passes `preserve_idx` so `_update_selection` runs exactly once with the correct index. Guard against the load-in-progress case: if `_sessions` is empty (worker hasn't returned yet) or the overlay is not open, skip the reflow to avoid replacing the "Loading…" placeholder with "No sessions found":

```python
def on_resize(self, _event) -> None:
    if not self.has_class("--visible") or not self._sessions:
        return
    self._render_rows(self._sessions, preserve_idx=self._selected_idx)
```

Selection: `--selected` keeps the `$accent 20%` background **and** sets the selector column to `"› "` so the affordance survives non-color terminals and the keystroke-log replay. Add a 1-cell-tall column header row above `#sess-scroll`:

```
     TITLE                               LAST         TURNS   TOKENS
```

The header is a `Static("", id="sess-columns")` with `color: $text-muted`, `text-style: bold`. Add to `DEFAULT_CSS`:

```css
SessionOverlay #sess-columns { height: 1; padding: 0 1; color: $text-muted; text-style: bold; }
```

The `padding: 0 1` matches `_SessionRow`'s padding so the header columns align with the data rows. The header text width is `36 + title_width = overlay.content_size.width − 2`, which exactly fills both the header's and each row's inner content area.

It is yielded in `compose()` between the existing `#sess-header` and `#sess-scroll` as a **placeholder** — `compose()` cannot compute widths before layout. `_render_rows` (and `on_resize`) call `self.query_one("#sess-columns", Static).update(header_text)` where `header_text` is built from `self.content_size.width` at that point:

```python
def _build_column_header(self, title_width: int) -> str:
    # Each field occupies the same width as its data column.
    # Selector (2) + current (2) consume 4 cells of left margin before TITLE.
    return (
        f"{'':2}{'':2}"               # selector + current (4 cells, no label)
        f"{'TITLE':<{title_width}} "  # title slot + 1 sep
        f"{'LAST':<11} "              # last (11, left-aligned to match data) + 1 sep
        f"{'TURNS':>9} "              # turns (9) + 1 sep
        f"{'TOKENS':>9}"              # tokens (9)
    )
```

`title_width` is the same value passed to `_SessionRow` in that render pass.

### Tests

- `test_row_label_columns_align_when_title_empty` — `untitled` row's `last`, `turns`, `tokens` slots start at the same column index as a row with a title
- `test_row_label_truncates_with_ellipsis` — long title (50 chars) is right-truncated to fit allotted `title_width`, ends with `…`
- `test_selected_row_shows_chevron_in_selector_slot` — `--selected` row's first 2 cells of plain text are `"› "`
- `test_current_marker_independent_of_selection` — current+selected → `"› ● <title>"`; current+not-selected → `"  ● <title>"`
- `test_column_header_mounts_once` — only one `#sess-columns` widget exists after re-render (placeholder yielded once in compose, never remounted)
- `test_column_widths_recompute_on_resize` — *(Pilot integration test: `async def` with `app.run_test()`, `pilot.resize_terminal(w, h)`; host in a separate `TestSessionOverlayPilot` class to avoid mixing async and sync tests)* narrowing overlay triggers `on_resize` → `_render_rows(preserve_idx=current_idx)` → `_update_selection` fires once with the preserved index; resulting row `_build_label` output uses smaller `title_width`; `last`/`turns`/`tokens` slots remain at fixed widths; `_selected_idx` is unchanged after resize

---

## SO-2 — Tokens-in-context column

**Blocker:** Do not land SO-2 until the `state-and-config` skill confirms that `tui.session_overlay.tokens_heavy` is a safe config namespace (no collision with existing `tui:` keys). Confirmation means: (1) `state-and-config` skill's config YAML inventory shows `tui:` is safe to extend with a `session_overlay:` sub-key, AND (2) the key is added to the config reference YAML in the same PR as SO-2. If `tui.session_overlay` collides with an existing key, use `ui.session_overlay.tokens_heavy` as the fallback namespace and update all spec references accordingly.

### Problem

Sessions carry `input_tokens / output_tokens / cache_read_tokens / cache_write_tokens / reasoning_tokens` (`hermes_state.py:56-60`). `list_sessions_rich` already projects `s.*` so these columns reach `_render_rows` as dict keys. The overlay drops them on the floor.

**Known limitation:** For sessions projected through a compression chain, `list_sessions_rich` merges only a subset of columns from the tip session into the root dict (the five token columns are not in the merge list). This means the displayed token count reflects the root session's accumulated totals, not the live continuation's. A conversation that was compressed mid-run may show an under-count. This is a limitation of `list_sessions_rich`'s projection, not of this spec; do not attempt to correct it here. Accumulation across the chain is a future-spec item.

### Fix

In `_SessionRow._build_label`, compute:

```python
total = (
    int(meta.get("input_tokens") or 0)
    + int(meta.get("output_tokens") or 0)
    + int(meta.get("cache_read_tokens") or 0)
    + int(meta.get("cache_write_tokens") or 0)
    + int(meta.get("reasoning_tokens") or 0)
)
```

Format with `_format_tokens_compact(total)` (new **module-level** function, defined alongside `_SessionRow`, not as an instance method). The helper always returns a 9-character string (right-aligned):

| Total              | Output           | Notes                          |
|--------------------|------------------|--------------------------------|
| 0                  | `"    — tok"`    | 4 leading spaces; em-dash; dim |
| 1..999             | `"   42 tok"`    | right-aligned to 9 chars       |
| 1_000..9_999       | `" 1.2k tok"`    | 1 decimal; strip trailing `.0` |
| 10_000..999_999    | `"  12k tok"`    | 0 decimals (fits slot without) |
| 1_000_000..98_999_999 | `" 2.3M tok"` | 1 decimal; strip trailing `.0` |
| 99_000_000+        | `" >99M tok"`    | cap at `">99M"` (5 chars) to prevent overflow |

Implementation: `f"{value_str:>5} tok"` where `value_str` is the numeric portion (`"—"`, `"42"`, `"1.2k"`, `"12k"`, `"2.3M"`, `">99M"`). The result is always 9 characters.

Use **floor-truncation** (not `round()`): for k ranges use `int(total / 100) / 10` to get one decimal place (e.g. `1_234 → int(1234/100)/10 = 12/10 = 1.2`); for ≥10k use `int(total / 1000)` (e.g. `12_700 → 12k`, not `13k`); for M use `int(total / 100_000) / 10`, with a hard cap: if `total >= 99_000_000`, use `">99M"` (always 4 chars, fits `:>5` as `" >99M"`).

Visual hint when "heavy": when `total >= heavy_threshold` (config key `tui.session_overlay.tokens_heavy`, default `200_000`), render the cell in the warning color. When it equals zero, render in the disabled color. Otherwise render in the muted color. The threshold is read once in `SessionOverlay.__init__` via `_cfg_read_raw_config().get("tui", {}).get("session_overlay", {}).get("tokens_heavy", 200_000)` and cached; missing config always falls back to default — never error.

**Color resolution:** `$warning`, `$text-muted`, and `$text-disabled` are Textual CSS variable names — they cannot be used directly in Rich `Text.stylize()`. `_render_rows` (which runs on the event loop with `self.app` attached) must resolve them and pass them as hex strings to each `_SessionRow`. Add to `_render_rows`, before the row-construction loop:

```python
sc = SkinColors.from_app(self.app)
color_tokens_warning = sc.warning
color_tokens_muted = sc.muted
try:
    _cv = self.app.get_css_variables()
    color_tokens_disabled = (_cv.get("text-disabled") or "").strip() or "#3E4252"
except Exception:
    color_tokens_disabled = "#3E4252"
```

`SkinColors` must be imported **lazily inside `_render_rows`** (not at module top-level), consistent with `body_renderers/base.py` line 57: `from hermes_cli.tui.body_renderers._grammar import SkinColors`. Add to `_SessionRow.__init__`:
- `color_tokens_warning: str = "#FEA62B"` (Hermes default `$warning`)
- `color_tokens_muted: str = "#767C8C"` (Hermes default `$text-muted`)
- `color_tokens_disabled: str = "#3E4252"` (Hermes default `$text-disabled`)

These must also be assigned before `super().__init__()` since `_build_label()` reads them. Update `_render_rows` row construction to pass all three:

```python
row = _SessionRow(
    s, is_current=is_current, idx=i,
    title_width=title_width, heavy_threshold=self._heavy_threshold,
    color_tokens_warning=color_tokens_warning,
    color_tokens_muted=color_tokens_muted,
    color_tokens_disabled=color_tokens_disabled,
)
```

Test assertions for SO-2 color tests should construct `_SessionRow` with explicit color strings (e.g. `color_tokens_warning="#FEA62B"`) and assert the tokens span style matches that hex value — no `self.app` required.

### Tests

- `test_format_tokens_zero_returns_dash` — `0` → `"    — tok"` (9 chars, 4 leading spaces)
- `test_format_tokens_under_thousand` — `42` → `"   42 tok"` (9 chars, 3 leading spaces)
- `test_format_tokens_1k_to_9k_one_decimal` — `1_000` → `"   1k tok"` (strip `.0`; 9 chars); `1_234` → `" 1.2k tok"`; `9_999` → `" 9.9k tok"`
- `test_format_tokens_10k_to_999k_zero_decimals` — `10_000` → `"  10k tok"` (0 decimals at ≥10k); `12_300` → `"  12k tok"` (floor-truncation: `12_700 → "  12k tok"` not `"  13k tok"`)
- `test_format_tokens_millions` — `2_300_000` → `" 2.3M tok"` (9 chars); `99_000_000` → `" >99M tok"` (cap)
- `test_format_tokens_always_9_chars` — all range boundaries return `len(...) == 9`: 0, 42, 1_000, 9_999, 10_000, 999_999, 1_000_000, 99_000_000
- `test_token_total_sums_all_five_columns` — meta with each column = 100 → total 500
- `test_heavy_token_total_renders_warning_color` — total ≥ default 200_000 → row's tokens span uses `$warning`
- `test_zero_tokens_renders_disabled_color` — total = 0 → tokens span uses `$text-disabled`
- `test_heavy_threshold_overridable_via_config` — config `tui.session_overlay.tokens_heavy = 50_000` → 60_000 hits warning

---

## SO-3 — Delete keybinding + inline confirm + flash on current

### Problem

There is no in-overlay way to remove a session. Users see stale `untitled / 0 turns` rows on every open and have no way to clean them.

### Fix

Add `Binding("d", "delete_selected", priority=True)` to `SessionOverlay.BINDINGS`.

**Note on `D` binding priority:** Before landing, verify no `priority=True` binding for `d` exists on `HermesApp` or any ancestor widget. If a conflict exists, drop `priority=True` and rely on focus ownership (the overlay holds focus while open). If focus-ownership alone is insufficient, fall back to `Shift+D` (`"shift+d"`) and update all spec references, tests, and footer legend accordingly.

Add `_pending_delete_idx: int | None = None` to `__init__`. Add a hidden inline confirm widget mounted between `#sess-scroll` and `#sess-footer`:

```python
# in compose()
yield Static("", id="sess-confirm")  # display: none by default
```

CSS:

```css
SessionOverlay #sess-confirm {
    height: 1;
    padding: 0 1;
    color: $warning;
    display: none;
}
SessionOverlay #sess-confirm.--visible { display: block; }
```

#### `_cancel_pending_delete()` helper

Add this private helper — called from `action_dismiss`, `action_move_up`, `action_move_down`, and any other site that must abort a pending confirm:

```python
def _cancel_pending_delete(self) -> None:
    self._pending_delete_idx = None
    try:
        self.query_one("#sess-confirm").remove_class("--visible")
    except NoMatches:
        _log.debug("_cancel_pending_delete: #sess-confirm not found")
    try:
        self.query_one("#sess-footer").styles.display = "block"
    except NoMatches:
        _log.debug("_cancel_pending_delete: #sess-footer not found")
```

#### `action_dismiss` override

Override `action_dismiss` to check confirm state first. (`ModalOverlayMixin` does not define `action_dismiss`; this override replaces `SessionOverlay`'s own method at line 268.) The existing `dismiss()` helper at line 264 delegates to `action_dismiss` and requires no change.

**Usage note:** After SO-3 lands, `dismiss()` (and Esc) has conditional behavior — it cancels a pending confirm rather than closing the overlay when `_pending_delete_idx` is set. No current external call sites call `dismiss()` on `SessionOverlay`, so this is not a breaking change, but callers should be aware.

```python
def action_dismiss(self) -> None:
    if self._pending_delete_idx is not None:
        self._cancel_pending_delete()
        return          # do NOT close the overlay
    self.dismiss_overlay()
```

#### `action_select` and `action_new_session` — call site update

Both `action_select` (lines 241–255) and `action_new_session` (lines 257–262) currently call `self.action_dismiss()`. With the SO-3 override in place, those calls would hit the confirm guard and silently cancel-and-return instead of closing the overlay. Update both methods to call `self.dismiss_overlay()` directly. **Note: `action_select` contains two call sites** — line 243 (empty-list early return) and line 249 (main resume path) — both must be updated:

```python
# action_select line 243: replace self.action_dismiss() with self.dismiss_overlay()
# action_select line 249: replace self.action_dismiss() with self.dismiss_overlay()
# action_new_session line 258: replace self.action_dismiss() with self.dismiss_overlay()
```

These methods intentionally bypass the confirm guard — pressing Enter to resume a session or N to start a new one should proceed unconditionally (no pending delete should block a user from navigating away).

#### `open_sessions()` — reset confirm state on re-open

`open_sessions()` must call `self._cancel_pending_delete()` at the top (after the already-open guard) to clear any stale `_pending_delete_idx` from a previous open/close cycle where the user navigated away mid-confirm:

```python
def open_sessions(self) -> None:
    if self.has_class("--visible"):
        return
    self._cancel_pending_delete()  # clear any stale confirm state
    ...  # rest of existing open_sessions() body
```

Add test: `test_reopen_after_select_clears_pending_delete_state` — open overlay, enter confirm (D on non-current), call `action_select`, call `open_sessions()` again; assert `_pending_delete_idx is None` and `#sess-confirm` has no `--visible` class.

#### `action_move_up` / `action_move_down` — confirm cancellation

Both `action_move_up` and `action_move_down` must call `_cancel_pending_delete()` before moving the selection:

```python
def action_move_up(self) -> None:
    self._cancel_pending_delete()
    self._selected_idx = max(0, self._selected_idx - 1)
    self._update_selection()

def action_move_down(self) -> None:
    self._cancel_pending_delete()
    count = len(self._sessions)
    self._selected_idx = min(max(count - 1, 0), self._selected_idx + 1)
    self._update_selection()
```

#### `action_delete_selected` — combined skeleton

```python
def action_delete_selected(self) -> None:
    if self._pending_delete_idx is not None:
        <second-D path — see below>
        return
    # first-D path
    if not self._sessions:
        return
    idx = self._selected_idx
    session = self._sessions[idx]
    current_session_id = getattr(getattr(self.app, "cli", None), "session_id", None)
    if session.get("id") == current_session_id:
        <flash footer, return — see below>
        return
    <enter confirm state — see below>
```

**First-D detail:**

- Derive `current_session_id` as shown above (same pattern as `action_select`).
- If current session: update `#sess-footer` text to `"Cannot delete the active session — switch first"`, then schedule text-only restore (the footer is NOT hidden in this path, so only text needs restoring):
  ```python
  self.query_one("#sess-footer", Static).update("Cannot delete the active session — switch first")

  def _restore_footer() -> None:
      try:
          self.query_one("#sess-footer", Static).update(_SESS_FOOTER_LEGEND)
      except NoMatches:
          pass  # overlay may have been dismissed before timer fired

  self.set_timer(2, _restore_footer)
  ```
  Do **not** enter confirm state. Return.
- Else: set `self._pending_delete_idx = idx`, update `#sess-confirm` text to `f"Delete '{title or 'untitled'}'? Press D again to confirm, Esc to cancel"`, add `--visible` to `#sess-confirm`, hide `#sess-footer` via `styles.display = "none"`.

Define a module-level constant for the footer text so all restore sites are consistent:

```python
_SESS_FOOTER_LEGEND = "[dim]↑↓ navigate · Enter resume · N new · D delete · Esc close[/dim]"
```

**Second-D detail (when `_pending_delete_idx is not None`):**

```python
idx = self._pending_delete_idx   # nav-cancels-confirm invariant keeps this == _selected_idx at normal second-D
# Guard against concurrent load (worker may have replaced _sessions between D→D).
if not (0 <= idx < len(self._sessions)):
    _log.debug("delete_session: pending idx %d out of range (sessions len %d)", idx, len(self._sessions))
    self._cancel_pending_delete()
    return
session = self._sessions[idx]
session_id = session.get("id", "")
```

1. Validate `db` **before** popping (so the row is never lost if db is unavailable):

   ```python
   db = getattr(self.app.cli, "_session_db", None)
   if db is None:
       _log.warning("delete_session: no _session_db on app.cli — skipping")
       self._cancel_pending_delete()
       return
   sessions_dir = _cfg_get_hermes_home() / "sessions"
   ```

2. Eagerly pop `session = self._sessions.pop(idx)`. Call `_cancel_pending_delete()` to clear confirm and restore footer.
3. Re-render rows via `_render_rows(self._sessions, preserve_idx=min(idx, max(0, len(self._sessions) - 1)))`. If list is now empty, show `Static("[dim]No sessions found[/dim]")`.
4. Launch the delete worker:

   ```python
   self._run_delete_worker(session_id, db, sessions_dir, original_idx=idx, session=session)
   ```

   `_cfg_get_hermes_home()` is already imported at the top of `_legacy.py` (line 29). Pass `sessions_dir` always — on-disk transcript files are deleted along with the DB row.

#### `_run_delete_worker` (thread worker)

```python
@work(thread=True)
def _run_delete_worker(self, session_id, db, sessions_dir, original_idx, session):
    try:
        deleted = db.delete_session(session_id, sessions_dir=sessions_dir)
        if not deleted:
            _log.debug("delete_session: session %s already gone", session_id)
        # deleted=False treated as success — row already removed from UI
    except Exception:
        _log.exception("delete_session failed for %s", session_id)
        self.app.call_from_thread(self._after_delete_failure, session, original_idx)
```

The worker logs and calls `_after_delete_failure` on exception. `_after_delete_failure(self, session: dict, idx: int) -> None` runs on the event loop:

   ```python
   def _after_delete_failure(self, session: dict, idx: int) -> None:
       # Re-insert row at original position (or end if out of bounds)
       insert_at = min(idx, len(self._sessions))
       self._sessions.insert(insert_at, session)
       # Use insert_at (the restored row's position) for preserve_idx so visual
       # selection lands on the re-inserted row.
       self._render_rows(self._sessions, preserve_idx=insert_at)
       # Re-enter a confirm-like state so Esc can dismiss the error
       # via _cancel_pending_delete() rather than closing the overlay.
       # Hide footer and show error message in #sess-confirm independently —
       # each DOM query is isolated so a missing widget never blocks the other.
       try:
           self.query_one("#sess-footer").styles.display = "none"
       except NoMatches:
           _log.debug("_after_delete_failure: #sess-footer not found")
       try:
           confirm = self.query_one("#sess-confirm")
           confirm.update("Delete failed — see log")
           confirm.add_class("--visible")
           # Only set _pending_delete_idx when confirm is actually visible, so
           # Esc can clear it via _cancel_pending_delete(); if confirm is missing
           # the state machine stays in a known-clean state.
           self._pending_delete_idx = insert_at
       except NoMatches:
           _log.debug("_after_delete_failure: #sess-confirm not found")
   ```

   After `_after_delete_failure` runs, `_pending_delete_idx` is set to `insert_at`. The next `Esc` press will call `_cancel_pending_delete()` (clearing the error and restoring the footer) rather than closing the overlay. The next `D` press will trigger a fresh delete attempt on the re-inserted row.

Footer legend (updated — note: this changes the separator style from the current double-space to interpunct `·`, and shortens `N new session` to `N new`; this is intentional for compactness with the new `D delete` entry). Also update `compose()`'s `#sess-footer` Static to use this constant:

```python
_SESS_FOOTER_LEGEND = "[dim]↑↓ navigate · Enter resume · N new · D delete · Esc close[/dim]"
```

```
# in compose():
yield Static(_SESS_FOOTER_LEGEND, id="sess-footer")
```

### Behavior table

| State                        | Key      | Result                                                                        |
|------------------------------|----------|-------------------------------------------------------------------------------|
| Empty list                   | `D`      | no-op                                                                         |
| Selected row = current       | `D`      | footer flashes `Cannot delete the active session` for 2 s; no confirm         |
| Selected row ≠ current       | `D`      | enter confirm: show inline prompt, set `_pending_delete_idx`                  |
| Confirm pending              | `D`      | eager pre-pop, kick off worker, clear pending, re-render                      |
| Confirm pending              | `Esc`    | `action_dismiss` → `_cancel_pending_delete()` → return (overlay stays open)  |
| Confirm pending              | `↑/↓`   | `_cancel_pending_delete()` then move selection                                |
| Worker succeeds, `True`      | (async)  | no-op (row already removed pre-worker); DB + disk cleaned up                 |
| Worker succeeds, `False`     | (async)  | session already gone externally; log `_log.debug`, treat as success           |
| Worker raises                | (async)  | `_log.exception`, re-insert row, flash `Delete failed — see log`; `_pending_delete_idx` reset to re-inserted idx |
| Delete failed (error shown)  | `D`      | second-D path: immediate re-attempt (no new confirm prompt)                   |
| Delete failed (error shown)  | `Esc`    | `_cancel_pending_delete()`, overlay stays open, error cleared                 |

### Tests

**Test classification:** Tests that exercise `action_*` methods which call `self.query_one(...)` internally cannot be pure sync unit tests — they need either a live `app.run_test()` Pilot (async) or `self.query_one` mocked via `unittest.mock.patch.object`. The following tests that call `action_delete_selected`, `_cancel_pending_delete`, or `_after_delete_failure` must use one of these approaches. Tests of pure data functions (`_format_tokens_compact`, `_build_label`, `BINDINGS` inspection) are sync-safe. Tests that verify DOM state (class presence, widget content) require a DOM.

- `test_d_keybinding_registered` — **sync-safe** — `SessionOverlay.BINDINGS` contains a `Binding` with `key="d"` and `action="delete_selected"`: `any(b.key == "d" and b.action == "delete_selected" for b in SessionOverlay.BINDINGS)`
- `test_d_on_empty_list_is_noop` — pressing D with `_sessions=[]` does nothing, `#sess-confirm` stays hidden
- `test_d_on_current_session_flashes_footer` — **requires DOM** (mock `query_one` or Pilot) — current row selected → `#sess-confirm` has no `--visible` class; `#sess-footer` Static's `.content` contains the flash text (not `_SESS_FOOTER_LEGEND`). Timer-driven restore is **not** asserted here (timer fires after 2 s, impractical to assert in unit test); that path is exercised by `test_cancel_pending_delete_hides_confirm_restores_footer` via `_cancel_pending_delete()` directly
- `test_d_on_other_session_shows_confirm` — `--visible` class added to `#sess-confirm`, `_pending_delete_idx` set, `#sess-footer` hidden
- `test_second_d_calls_db_delete_session` — *(call `_run_delete_worker.__wrapped__(self, ...)` directly with a mocked `db`, or use a Pilot async test)* `db.delete_session(sid, sessions_dir=_cfg_get_hermes_home() / "sessions")` called; row removed from `_sessions` before worker
- `test_delete_clamps_selected_idx_when_last_row_removed` — delete row 5 of 6 → `_selected_idx` becomes 4
- `test_delete_empty_list_shows_empty_state` — delete only row → `"No sessions found"` Static mounted
- `test_esc_during_confirm_cancels_not_closes` — `action_dismiss` with pending → `_cancel_pending_delete()` called, overlay is still open (SessionOverlay still has `--visible` class), `#sess-confirm` hidden, `_pending_delete_idx` cleared
- `test_arrow_during_confirm_cancels_confirm` — pressing ↓ during confirm → `_cancel_pending_delete()` called, `_pending_delete_idx` cleared, selection moves
- `test_delete_failure_restores_row_and_logs` — worker raises → row reinserted at original index, `_log.exception` called once, `#sess-confirm` shows `$warning` color (yellow/orange, not red)
- `test_footer_legend_includes_d_delete_hint` — rendered footer text contains `D delete`
- `test_cancel_pending_delete_hides_confirm_restores_footer` — `_cancel_pending_delete()` removes `--visible` from `#sess-confirm` and sets `#sess-footer` display to block
- `test_reopen_after_select_clears_pending_delete_state` — enter confirm, call `action_select()`, call `open_sessions()` again; assert `_pending_delete_idx is None` and `#sess-confirm` has no `--visible` class
- `test_reopen_after_new_session_clears_pending_delete_state` — enter confirm, call `action_new_session()`, call `open_sessions()` again; assert `_pending_delete_idx is None` and `#sess-confirm` has no `--visible` class

---

## Implementation order

1. **SO-1** first — the column grid is the substrate the other two ride on. `_format_tokens_compact` and the confirm row need stable column widths to render consistently.
2. **SO-2** second — pure-additive column, depends only on SO-1 grid math. **Blocked until config namespace confirmed** (see blocker note in SO-2).
3. **SO-3** last — depends on SO-1's footer / scroll layout and SO-2's empty-state behavior. Worker / delete path is the highest-risk change; landing it last keeps SO-1 + SO-2 shippable on their own if SO-3 reveals a DB-side issue.

### Combined `compose()` yield order (SO-1 + SO-3 together)

```python
yield Static("", id="sess-header")
yield Static("", id="sess-columns")         # SO-1: column header placeholder
yield ScrollableContainer(id="sess-scroll")
yield Static("", id="sess-confirm")         # SO-3: delete confirm row (display: none by default)
yield Static(_SESS_FOOTER_LEGEND, id="sess-footer")
```

---

## Non-goals / explicit deferrals

- No search / filter input in the overlay — separate spec if requested.
- No multi-select / bulk delete — single-row only.
- No undo of delete — `db.delete_session` is destructive and we surface a confirm step instead.
- No change to `list_sessions_rich` SQL — token columns already reach the overlay via `s.*`.
- No change to `SessionBar` or `_SessionsTab` (worktree sessions) — different surface, different data model.
