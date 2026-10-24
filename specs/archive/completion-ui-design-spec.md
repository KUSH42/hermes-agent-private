# Completion UI Design Specification
## Hermes TUI — Autocomplete, File Browser, Preview Panel, and Ghost Text

**Status:** Design Reference v2.0
**Scope:** CompletionOverlay, VirtualCompletionList, PreviewPanel, PathSearchProvider, HistorySuggester (ghost text), and all trigger/dismiss/accept interaction

---

## 0. Design Philosophy

**The autocomplete system is a co-pilot, not a crutch.**

It must be fast enough that the user never waits for it, smart enough that its suggestions are usually correct, and unobtrusive enough that ignoring it feels free. The moment autocomplete feels like an obstacle — blocking the view, stealing keystrokes, forcing a decision — it has failed.

Four principles:

1. **Trigger is structural, not guessed.** Three explicit triggers (`/` for commands, `@` for file paths, `./` `../` `~/` for plain path references) tell the system exactly what class of result to show. No ML guessing — the user's intent is lexically unambiguous at trigger time. Natural language input never shows the overlay.

2. **The overlay is a viewport, not a dropdown.** With up to 50,000 files on a real project, a simple dropdown is unusable. The VirtualCompletionList renders only the visible rows — O(viewport), not O(matches). Fuzzy ranking happens in a background thread. The user types freely; the list updates in real time without ever blocking.

3. **Ghost text is the ambient layer.** HistorySuggester provides a single dim ghost-text suggestion at all times (history prefix match). It requires no mode switch, no visual noise, and accepts with a single Tab. It is the completion experience for power users who have already learned the commands.

4. **Preview is a window, not a tab.** The file preview panel opens beside the list, not below it. The user keeps the list in peripheral vision while the preview gives them confidence about the selection. File preview loads in a background worker — the list is never blocked waiting for I/O.

The aesthetic target: **a terminal-native VS Code Intellisense**. Same conceptual model, zero mouse requirement, runs inside an 80-column terminal.

---

## 1. Layout Anatomy

The completion overlay is **bottom-docked** (`dock: bottom; margin-bottom: 4`) — it overlaps the output pane from the bottom up, sitting above the bottom bar. This is intentional: the overlay anchors near the input (where the user's attention is) without pushing the output pane up and causing layout reflow. `margin-bottom: 4` leaves the HintBar, TitledRule, input row, PlainRule, and StatusBar fully visible beneath the overlay.

**Acknowledged disconnect:** This placement differs from IDE autocomplete dropdowns (which anchor to the cursor position). In a full-width terminal TUI where the input is always at the bottom of the screen, bottom-docking achieves the same goal — the overlay is adjacent to where the user is typing — without the complexity of cursor-relative absolute positioning, which requires real-time character width measurement.

```
┌────────────────────────────────────────────────────────────┐
│                         OutputPanel                         │
│  (visible behind overlay — overlay overlaps, not pushes)   │
├────────────────────────────────────────────────────────────┤
│  CompletionOverlay (dock:bottom, margin-bottom:4)           │
│  ┌──────────────────────────┬─────────────────────────────┐ │
│  │  VirtualCompletionList   │  PreviewPanel               │ │
│  │                          │                             │ │
│  │  /commit   Commit …   git│  1 │ def commit():          │ │
│  │  /help     Show help     │  2 │     git.add("-A")      │ │
│  │  /clear    Clear sess ──▶│  3 │     git.commit(msg)    │ │
│  │  /retry    Retry last    │  …                          │ │
│  └──────────────────────────┴─────────────────────────────┘ │
│  [HintBar]  [TitledRule]  ❯ [input]  [PlainRule]            │
│  [StatusBar]                                                 │
└────────────────────────────────────────────────────────────┘
```

**For `@` file path trigger (with preview):**
- List panel: 40% width
- Preview panel: 60% width, `border-left: vkey $primary 30%`

**For `/` slash command trigger (`--slash-only` mode):**
- List panel: 100% width; preview panel `display: none`
- Slash commands have no meaningful file preview

**Height:**
- `max-height: 14` rows — never taller than half a standard 24-row terminal
- `height: auto` — shrinks to match result count (1–14 rows); avoids blank space for sparse results
- When result count > 14: VirtualCompletionList scrolls; a pinned footer shows `↓ N more` (§3.7)

---

## 2. Trigger Model

### 2.1 Trigger Characters

| Input state | Trigger | Mode | Source | Preview |
|---|---|---|---|---|
| `/` at start of empty input | Slash | `--slash-only` | `PathSearchProvider._slash_candidates` | None |
| `@` after `^` or `\s` | Path | `--path` | `PathSearchProvider` threaded walk | File syntax highlight |
| `./` `../` `~/` anywhere | Plain path ref | `--path` | `PathSearchProvider` threaded walk | File syntax highlight |
| Any other typing | — | *(overlay hidden)* | — | — |

Detection is implemented in `completion_context.detect_context()` — a single regex pass on the current input value, called on every `Input.Changed` event via `HermesInput._update_autocomplete()`. Returns one of: `SLASH`, `PATH`, `PLAIN_PATH_REF`, or `NONE`.

**Dismiss on irrelevant input:** When `detect_context()` returns `NONE` and the overlay is visible, the overlay is hidden immediately. Example: user types `@src/app.py` (overlay shows), then types a space — the `@` is no longer at the input tail; `detect_context()` returns `NONE`; overlay hides. This is the primary dismiss path, not just Escape.

### 2.2 Slash Commands

Slash candidates are a static list declared in `PathSearchProvider._slash_candidates` at init time. No I/O. Available immediately — the overlay opens in the same frame as the `/` keypress.

Format: `SlashCandidate(command="/commit", description="Commit staged changes", category="git")`

**Valid categories** (exhaustive list at v1.0):

| Category | Commands |
|---|---|
| `git` | `/commit`, `/diff`, `/status` |
| `session` | `/clear`, `/retry`, `/undo`, `/history` |
| `file` | `/read`, `/edit`, `/ls` |
| `agent` | `/interrupt`, `/model` |
| `help` | `/help`, `/keys` |
| (empty string) | Uncategorized — omit the badge |

Categories are not user-extensible in v1.0. P2-C proposes category filtering tabs.

Rendered as:
```
/commit     Commit staged changes          git
```
- Command: `$text`, 12-char padded column
- Description: `$text-muted`
- Category badge (right-aligned): `[$text-muted dim]{category}[/$text-muted dim]` — omitted if empty

Fuzzy matching is on both command name AND description — typing `"commit"` matches `/commit` by command, typing `"staged"` matches by description. This improves discoverability.

### 2.3 Path Candidates

`@` triggers `PathSearchProvider.start_walk()` in a background thread. Candidates arrive as `PathSearchProvider.Batch` messages. Each batch is fuzzy-ranked against the current query (text after `@`). The ranked results **replace** the list — no accumulation of stale results.

**Scroll position on list replacement:** When a new batch replaces the list, scroll position resets to the top and `_selected` is set to 0 (first item). If the previously-selected item is still present in the new result set, its index is updated to preserve selection. If not present, fall back to index 0.

Candidate format: `PathCandidate(path="src/app.py", rel_path="src/app.py", size=4821, mtime=...)`

Rendered as:
```
@ src/tests/test_app.py               4.7 KB
```
- Path: `$text`, with fuzzy match characters bolded in `$fuzzy-match-color` (#FFD866)
- Size badge: `$text-muted dim`, right-aligned at a **fixed column offset** (terminal_width - 8) — never collides with long paths; path is truncated with `…` if needed to respect the fixed column
- Directory entries (path ending `/`): shown in `$primary` (directories as landmarks)

### 2.4 Query Extraction

```python
def _extract_query(raw: str) -> tuple[str, str]:
    """Returns (trigger, query). trigger in ('/', '@', './', '../', '~/', '')."""
    if raw.startswith("/"):
        return ("/", raw[1:])
    m = re.search(r"(?:^|\s)@(\S*)$", raw)
    if m:
        return ("@", m.group(1))
    m2 = re.search(r"(\.{1,2}/|~/)\S*$", raw)
    if m2:
        return (m2.group(1), raw[m2.start():])
    return ("", "")
```

Empty query returns all candidates in walk order (no filtering). Query is passed to `fuzzy_rank()` on every keypress, debounced at **120ms** (see §8 for performance rationale).

---

## 3. VirtualCompletionList

### 3.1 Rendering Architecture

`VirtualCompletionList` extends `ScrollView` with `render_line(y)` → `Strip`. Renders only visible rows — O(viewport), never O(total). Total item count can reach 50,000+ on a large project without degradation.

**Internal state:**
```python
self._items: list[Candidate] = []        # full ranked list (replaced per query update)
self.highlighted: reactive[int] = reactive(-1)  # -1 = no selection; ≥0 = highlighted row
self.virtual_size = Size(0, 0)           # set to (width, len(_items)) on each update
self._walk_in_progress: bool = False     # True while PathSearchProvider walk is running
```

**Note:** `highlighted` initializes to `-1` — no row is auto-selected on first open. The first `↓` keypress moves to index 0. Tab with `highlighted == -1` is a no-op (does not accept). This avoids silently accepting a candidate the user never chose.

**`render_line(y)`:**
```python
def render_line(self, y: int) -> Strip:
    if self._walk_in_progress and len(self._items) == 0:
        return self._render_shimmer_row(y)
    if len(self._items) == 0:
        return self._render_empty_state(y)
    idx = y + int(self.scroll_offset.y)
    if idx >= len(self._items):
        return Strip.blank(self.size.width)
    item = self._items[idx]
    return self._render_row(item, selected=(idx == self.highlighted), width=self.size.width)
```

### 3.2 Row Rendering

Each row is a `Strip` built from `Segment` objects.

**Slash command row:**
```
  /commit     Commit staged changes          git
```
`[padding][text command][padding][muted description][expand to fixed column][dim category]`

**Path candidate row:**
```
  @ src/tests/test_app.py               4.7 KB
```
`[padding][path with fuzzy bolding, truncated if needed][expand][dim size at fixed column]`

Size column is right-aligned at a **fixed offset** `self.size.width - 8` from the left edge. If the path text would reach or pass this column, truncate the path with `…` at `fixed_col - 2`, leaving two cells of breathing room before the size badge. Size badge width is at most 6 chars (e.g., `4.7 KB`) + 1 space = 7 chars; the 8-char reserve covers this.

Fuzzy highlighting: `match_spans` returned by `fuzzy_rank()` are applied as `Style(bold=True, color=fuzzy_match_color)` via `Text.stylize(style, start, end)`.

Selected row: apply `Style(bgcolor=accent_25)` via `Strip.apply_style()` to the full row.

### 3.3 Keyboard Navigation

| Key | Action |
|---|---|
| `↑` | Move `highlighted` up; scroll to keep it in view (no animation) |
| `↓` | Move `highlighted` down (or 0 if was -1); scroll to keep in view |
| `Tab` | Accept highlighted item (no-op if `highlighted == -1`); splice into input; dismiss |
| `Escape` | Dismiss overlay; input value unchanged (not reverted) |
| `Enter` | **Dismiss overlay first (instant, no animation fade)**, then submit input as-is |
| `Page Up` | Move `highlighted` by `-viewport_height`; scroll to follow |
| `Page Down` | Move `highlighted` by `+viewport_height`; scroll to follow |
| `Home` | Jump to `highlighted = 0`; scroll to top |
| `End` | Jump to `highlighted = len(_items) - 1`; scroll to bottom |

**Page Up/Down moves selection AND scrolls** — they are not scroll-only. This is intentional: the list selection is the primary affordance; dead scrolling that leaves the selection off-screen creates a confusing state.

Selection scroll contract: `scroll_to(y=max(0, new_highlighted - viewport_height//2), animate=False)` — centers selection in viewport without animation (arrow-key repeat at 30+ Hz would create visible lag with animation).

**Enter key ordering:** When Enter is pressed while the overlay is visible, the overlay is hidden **immediately** (no opacity fade — instant `display: none`), then the input is submitted. This ensures the user's terminal does not briefly show both the overlay dismissing and the next prompt appearing simultaneously.

**Escape behavior:** The input value is NOT reverted on Escape. `@foo` remains in the input after dismissing the overlay. The Escape key's semantic is "I don't want to use the overlay right now" — not "undo everything since the trigger character." Power users use Escape routinely to dismiss the overlay and continue typing manually.

### 3.4 Accept Behavior

**Slash accept:** replace full input value with selected command + space:
```python
inp.value = item.command + " "
inp.cursor_position = len(inp.value)
```

**Path accept (`@` trigger):** splice `@fragment` with `@full_path`:
```python
raw = inp.value
m = re.search(r"@\S*$", raw)
if m is None:
    return  # cursor not at @fragment — no-op
at_eol = inp.cursor_position >= len(raw)
replacement = "@" + item.rel_path
inp.value = raw[:m.start()] + replacement + (" " if at_eol else "")
inp.cursor_position = len(inp.value)
```

**Mid-cursor accept:** if the cursor is not at the end of the input (user moved it), accept is a **no-op** — the overlay is dismissed without modifying the input. This prevents corrupting multi-token inputs where the user has positioned the cursor in the middle. A future improvement (P2-B) may support mid-cursor splicing.

### 3.5 Loading State

When `PathSearchProvider` starts a new walk, there is a window (< 50ms nominal; up to 300ms on cold FS) where `_walk_in_progress = True` and `_items` is empty. During this window, `render_line(y)` returns shimmer strips.

**Shimmer design:**
- Fill the **full overlay height** with shimmer rows (not just 1 row)
- Each row: `ThinkingWidget`-style block density sweep, colors derived from `$app-bg`
- Shimmer row width = `self.size.width`
- Shimmer animation driven by a `_shimmer_tick` reactive incremented at 8 Hz

**Plain text fallback** (for `NO_COLOR` terminals):
- When `NO_COLOR` env var is set, show `"  Searching…"` in `$text-muted` on row 0; blank on other rows
- This is NOT a timed fallback — it activates on no-color detection only, not after a duration

Once the first batch arrives (`_walk_in_progress = True` but `len(_items) > 0`): replace shimmer immediately with results.

### 3.6 Empty State

When the walk has completed (`_walk_in_progress = False`) and `fuzzy_rank` returned an empty list:

```
  no results for "xzq"
```

- Rendered by `render_line(0)` returning a single Strip with `$text-muted` centered text
- `render_line(y > 0)` returns `Strip.blank(self.size.width)` for remaining rows
- Overlay stays open — user is likely mid-type; closing on zero matches is jarring

**Auto-close on persistent zero results:** If `highlighted == -1` and `len(_items) == 0` and `query length ≥ 4` for more than 1.5s (timer set on entering empty state), auto-dismiss the overlay. This prevents a permanent "no results" panel blocking the output for users who typed a long non-matching query and then paused. Reset the timer if the query changes.

### 3.7 Result Count Badge (Pinned Footer)

When `len(_items) > max_visible_rows (14)`, a pinned footer row shows at the bottom of the completion area:

```
  ↓ 248 more matches
```

**Architecture:** The footer is a `Static` widget (`#overflow-badge`) mounted as a child of **`CompletionOverlay`** (not inside `VirtualCompletionList`). Mounting it inside a `ScrollView` would make it part of the scrollable content — it would scroll away rather than remaining pinned. The layout:

```
CompletionOverlay (Vertical)
├── ContentRow (Horizontal, height: auto, max-height: 13)
│   ├── VirtualCompletionList
│   └── PreviewPanel
└── #overflow-badge (Static, height: 1, display: none)
```

When `len(_items) > 13` (13 not 14, because the badge now takes 1 row): `display: block`. When `≤ 13`: `display: none`. The effective max visible candidates is 13 rows; the 14th row is reserved for the badge when needed.

The `#overflow-badge` text is updated in `VirtualCompletionList`'s `watch_highlighted()` or `_on_items_changed()`:
```python
badge = self.app.query_one("#overflow-badge", Static)
if len(self._items) > 13:
    badge.update(f"[dim]  ↓ {len(self._items) - 13} more matches[/dim]")
    badge.display = True
else:
    badge.display = False
```

---

## 4. PreviewPanel

### 4.1 Purpose and Triggers

PreviewPanel is visible only in `--path` mode (`@` trigger and plain path ref). It renders a syntax-highlighted excerpt of the selected file. Purpose: **confidence, not exploration** — enough context to confirm "yes, that's the file I meant."

Hidden (`display: none`) in:
- `--slash-only` mode
- When `highlighted == -1` (no file selected)
- When VirtualCompletionList shows the empty state or loading shimmer

### 4.2 Visual Design

```
┌─────────────────────────────────────────────────────┐  ← border-left: vkey $primary 30%
│  src/app.py                              4.7 KB      │  ← filename + size header
│  ───────────────────────────────────────────────── │  ← dim separator rule
│   1 │ from textual.app import App, ComposeResult    │
│   2 │ from textual.reactive import reactive         │
│   3 │                                               │
│   4 │ class HermesApp(App):                         │
│   5 │     """Main TUI application."""               │
│   6 │     BINDINGS = [...]                          │
│   …                                                  │  ← truncated at max_preview_lines
└─────────────────────────────────────────────────────┘
```

- Background: `$surface` (= `#1E1E1E` in default dark theme) at full opacity — recedes behind the list (`$surface-lighten-1`). The left border provides the visual edge. Avoid fractional opacity (`$surface 30%`) — it composites against the parent widget background, not the underlying content, producing unintended color blends. [See §7 on terminal compositing]
- Left border: `border-left: vkey $primary 40%` — key-line separating list from preview
- Header: filename in `$text`, size in `$text-muted`, on the same row
- Body: `RichLog` with `markup=False` (note: `RichLog` GC concern from overlay spec §2.3 applies to tick-driven write loops; preview panel writes once per file load, not per tick — the GC concern does not apply here)
- Line number gutter: `$text-muted`, width = `len(str(max_line_index_in_view))` digits minimum 2, maximum 4 (files > 9999 lines truncate the gutter to 4 digits with no padding change)
- Max preview lines: `max(8, overlay_height - 3)` — dynamic, not hardcoded; 3 rows reserved for header, separator, and scrollbar hint

### 4.3 Syntax Highlighting

```python
from rich.syntax import Syntax

max_preview_lines = max(8, overlay.content_size.height - 3)
syntax = Syntax(
    code="\n".join(content_lines[:max_preview_lines]),
    lexer=_guess_lexer(path),     # extension → shebang → "text" fallback
    theme=skin_vars.get("preview-syntax-theme", "monokai"),
    line_numbers=True,
    word_wrap=False,
)
self._rich_log.write(syntax)
```

Binary detection: read first 512 bytes; if > 10% non-printable ASCII, render error state (§4.5).

`_guess_lexer(path)`: extension mapping (`.py`→`python`, `.ts`→`typescript`, etc.) first, shebang line second, `"text"` as final fallback.

### 4.4 Loading

File preview loads in `@work(thread=True)`. Sequence:

1. VirtualCompletionList posts `SelectionChanged(item)` when `highlighted` changes
2. `PreviewPanel.on_selection_changed()` receives it
3. **Cancel any in-progress worker**: store handle; call `handle.cancel()` if active. Check `self.is_cancelled` in the worker body before writing results — a cancelled worker must not write stale preview content.
4. Clear `_rich_log` immediately (no stale content visible during load)
5. Show shimmer: **3 rows** of `ThinkingWidget`-style density sweep in the RichLog
6. Start new `@work(thread=True)` that reads the file
7. On complete: clear log, write `Syntax` object

**Worker cancellation caveat:** `handle.cancel()` signals cancellation; it does not interrupt a blocking `open(path).read()` call. Workers must check `self.is_cancelled` at the earliest opportunity inside the body — before and after the file read — and early-return if cancelled.

### 4.5 Error States

| Condition | Display |
|---|---|
| File not found | `[dim]  file not found[/dim]` |
| Permission denied | `[dim]  permission denied[/dim]` |
| Binary file | `[dim]  binary file — no preview[/dim]` |
| File > 1 MB | `[dim]  file too large to preview (> 1 MB)[/dim]` |
| Unknown extension | Render as plain text (no syntax highlighting) |
| Read timeout (> 5s) | `[dim]  read timeout — file may be on slow mount[/dim]` |

All error states use `$text-muted`, occupy the first content row of the log, and are followed by `Strip.blank()` rows.

---

## 5. Ghost Text (HistorySuggester)

### 5.1 Design Role

Ghost text is the **always-on, zero-interruption** completion layer. It activates without any explicit trigger and requires no overlay to appear. It is the correct tool for commands the user has already sent and might send again.

The completion overlay (Sections 2–4) is a **discovery tool** — for new commands and files. Ghost text is a **recall tool** — for history. They are complementary, not competing.

### 5.2 Visual Spec

```
❯  /commit feat: implement user auth_          [dim ghost: "module"]
```

The ghost text is rendered by Textual's native `Suggester` API via `.input--suggestion` CSS class:

```css
HermesInput > .input--suggestion {
    color: #555555;      /* dedicated ghost text color — not $text-muted at opacity */
    text-style: italic;
}
```

**Ghost text color rationale:** Using `$text-muted 60%` (#6e6e6e at 60%) produces an effective color of approximately #484848 on a dark `$app-bg` (#1e1e1e) background — a contrast ratio of ~1.67:1, which is illegible. Ghost text needs to be dim but readable. The dedicated token `#555555` achieves ~2.5:1 contrast against `$app-bg` — perceptible but clearly secondary. This is the minimum acceptable luminance for optional suggestion text. Add `$ghost-text-color: #555555;` to `hermes.tcss` variable declarations.

### 5.3 Matching Logic

`HistorySuggester.get_suggestion(value: str)` returns the first history entry whose prefix matches `value`. **Case-insensitive** prefix match:

```python
async def get_suggestion(self, value: str) -> str | None:
    if not value:
        return None
    value_lower = value.lower()
    for entry in reversed(self._history):  # most recent first
        if entry.lower().startswith(value_lower):
            return entry   # return full entry (not just suffix)
    return None
```

**Case-insensitive rationale:** Users frequently vary case — typing `/Com` when history has `/commit` is common in a CLI. Fish shell (the stated inspiration) uses case-insensitive matching. The returned value is the **full** history entry (Textual diffs it against the current input to render only the ghost suffix).

### 5.4 Interaction

- `Tab`: accept ghost text — Textual sets `inp.value = suggestion`, moves cursor to end
- Any other key: clears ghost (HistorySuggester re-evaluates after key processed)
- Ghost text and completion overlay are mutually exclusive:
  - On overlay show: `inp.suggester = None` (stored reference: `self._saved_suggester = inp.suggester`)
  - On overlay dismiss: `inp.suggester = self._saved_suggester` — restore happens synchronously in the dismiss path, before focus is returned to the input, so the ghost renders on the first keypress after dismiss with no race window

---

## 6. Animation and Motion

### 6.1 Overlay Entrance

**Slash trigger:** No entrance animation — must appear in the same frame as the `/` keypress. Any delay destroys the "native IDE" feel. `display: block` + `opacity: 1.0` immediately.

**`@` path trigger and plain path ref:** 80ms opacity fade (`transition: opacity 0.08s in_out_cubic`). The walk takes time anyway; a brief fade-in is imperceptible but smooths the appearance of content.

```css
CompletionOverlay {
    opacity: 0.0;
    transition: opacity 0.08s in_out_cubic;
}
CompletionOverlay.--visible {
    opacity: 1.0;
}
CompletionOverlay.--slash-only {
    transition: none;   /* no fade for slash mode */
    opacity: 1.0;
}
```

Reduced motion: disable all transitions; `display: block` immediately regardless of trigger type.

### 6.2 Result List Updates

When new fuzzy results arrive (query changed or batch arrived):
- Do NOT animate individual rows — full list replacement is O(viewport) repaint, imperceptible
- Do NOT scroll on each update — maintain scroll position; only scroll when selection moves out of viewport

### 6.3 Selection Movement

No animation on row highlight change — selection moves frame-to-frame (16ms). Animation on selection highlight would make arrow-key repeat feel sluggish at 30+ Hz repeat rate.

### 6.4 Preview Panel Updates

When selected file changes:
- Clear old content immediately (no stale content visible)
- Show 3-row shimmer in RichLog while worker loads
- Render final `Syntax` object when worker completes — no cross-fade

### 6.5 Dismiss

`remove_class("--visible")` → CSS opacity transition 120ms → `set_timer(0.136, ...)` callback sets `display: none`.

Enter-key dismiss: `display: none` immediately (no fade — the submit must not race with a dismissal animation).

If reduced motion: `display: none` directly in all cases.

---

## 7. Visual Elevation Design

### 7.1 Principle: Depth Through Brightness

Terminal renderers composite widget backgrounds against their **parent's background color** — not against arbitrary underlying content. There is no true alpha blending, no blur, no frosted glass. What actually creates perceived depth in a terminal UI is **brightness hierarchy**: widgets closer to the user are lighter; widgets further back are darker.

The completion overlay uses this directly:

```
$surface              #1E1E1E  ← OutputPanel / PreviewPanel (deepest, darkest)
                                  NOTE: Textual's default dark theme sets $surface = #1E1E1E
                                  which equals $app-bg. PreviewPanel uses $surface and
                                  is distinguished visually only by its left border.
$surface-lighten-1    #2D2D2D  ← VirtualCompletionList (elevated, clearly brighter)
```

**Textual token reality check:** In Textual's default dark theme, `$surface` = `#1E1E1E` (same as `$app-bg`) and `$surface-lighten-1` = `#2D2D2D`. The hierarchy is achieved using `$surface-lighten-1` for the list and `$surface` for the preview — **not** `$surface`/`$panel` as some theme references suggest. Skin authors who set a custom `$surface` will automatically get the correct relative contrast since both tokens scale together.

This is a genuine z-gradient. A user glancing at the UI reads the list as "in front of" the preview which is "in front of" the output content — without any CSS tricks.

### 7.2 Top Stripe as Elevation Signal

The accent top stripe on `CompletionOverlay` (`border-top: hkey $accent 60%`) plays the same role as the highlight catch on a physically raised surface — the brightest edge is the one facing the light. It also provides a consistent visual anchor across both trigger modes (slash and path), and ties the overlay into the same visual language as the rest of the app (TitledRule, tray modal shelf lines).

The stripe spans the full overlay width in both modes:
- **Path mode** (list + preview): accent line runs across both panels
- **Slash mode** (list only): same stripe, preview hidden

### 7.3 Panel Separation

The `PreviewPanel` left border (`border-left: vkey $primary 40%`) is the internal divider between list and preview. Its brightness (`$primary 40%`) is deliberately between the two panel backgrounds — it reads as a clean vertical rule without competing with the accent stripe above.

No outer border on the overlay sides or bottom. The input bar below provides natural closure; the accent stripe anchors the top. Minimal chrome, maximum content.

### 7.4 CSS Reference

```css
/* hermes.tcss variable declaration */
$ghost-text-color: #555555;

/* Completion overlay: accent top stripe spans full width */
CompletionOverlay {
    border-top: hkey $accent 60%;
}

/* List panel — elevated surface (one step above app-bg/surface in the default dark theme) */
VirtualCompletionList {
    background: $surface-lighten-1;  /* #2D2D2D — visibly brighter than $surface #1E1E1E */
    color: $text;
}

/* Selected row — punchy accent fill, bold text */
VirtualCompletionList > .completion--row-selected {
    background: $accent 18%;
    text-style: bold;
}

/* Preview panel — same depth as app-bg; left border provides visual separation */
PreviewPanel {
    border-left: vkey $primary 40%;
    background: $surface;  /* #1E1E1E — recedes behind the list; border defines the edge */
    padding: 0 1;
}

/* Ghost text — dim but legible; $text-muted 60% is invisible (~1.67:1 contrast) */
HermesInput > .input--suggestion {
    color: $ghost-text-color;
    text-style: italic;
}
```

### 7.5 Skin Compatibility

The brightness hierarchy depends on `$surface-lighten-1` > `$surface` in lightness (this is guaranteed by Textual's own color system — lighten variants are always brighter). Skin authors who set a custom base `$surface` get correct relative contrast automatically.

Do **not** hardcode hex values like `#2D2D2D` in a skin — use `$surface-lighten-1` so the skin's base hue is preserved.

For light themes (P2-A): the hierarchy inverts — darker = closer to user. The same CSS tokens (`$surface-lighten-1` for list, `$surface` for preview) would yield an inverted brightness relationship in a light Textual theme. Light theme support requires a separate CSS rule set or a computed background (Python-side lerp into darkness rather than lightness).

---

## 8. Performance Contracts

| Path | Budget | Guard |
|---|---|---|
| Keypress → `watch_value` → `detect_context` → overlay show/hide | ≤ 16ms | Full on-keypress hot path; measure with `measure("completion.on_keypress")` |
| Trigger → overlay visible (slash) | ≤ 1 frame (16ms) | Static candidate list; no I/O; no debounce |
| Trigger → overlay visible (@, first batch visible) | ≤ 50ms nominal | Walker starts immediately; shimmer shown < 50ms |
| Fuzzy rank (1000 candidates) | ≤ 4ms | `measure("completion.fuzzy_rank")` with 4ms budget |
| `render_line()` per visible row | ≤ 0.5ms | Pure computation; no I/O, no queries; `measure("completion.render_line")` |
| Full list repaint on query change | ≤ 16ms | O(viewport_height) rows |
| Preview file read | ≤ 300ms nominal | Background thread; shimmer shown while waiting |
| Ghost text `get_suggestion()` | ≤ 1ms | Pure list scan; history capped at 1000 entries |

**Debounce on `@` trigger:** `_update_autocomplete()` debounces the path walk start at **120ms** (not 50ms — this matches the implementation). At 120ms debounce:
- Fast typists (> 8 chars/sec) will see the shimmer while typing but results appear after they pause
- This is an intentional tradeoff: 50ms debounce produces too many redundant walks on partial paths; 120ms balances walk efficiency with perceived latency
- Slash candidates: no debounce (static list, instant response)

**Backpressure:** `PathSearchProvider.Batch` messages are processed per-batch. If a new query arrives while a batch is being processed, the previous batch's results are discarded before ranking the new query. Walk continues in background; candidate cache benefits later queries on the same directory.

**`HERMES_COMPLETION_BATCH_SIZE` env var:** Default 50. Valid range: 10–500. Values < 10 clamp to 10 (too many messages per second); values > 500 clamp to 500 (too large a result set per fuzzy rank call). Does not apply to slash candidates (static list). Invalid (non-integer) values: fall through to default with a stderr warning.

---

## 9. Accessibility

- **Color is not the sole indicator:** Fuzzy match highlighting uses bold weight in addition to `$fuzzy-match-color` — bold vs. normal text is distinguishable even with `NO_COLOR`. Selected row uses bold text weight + background highlight.
- **Ghost text contrast:** `#555555` against `$app-bg` (#1e1e1e) yields ~2.5:1 ratio — deliberately below WCAG thresholds for optional, non-critical suggestion text. Users who cannot see ghost text at this contrast can Tab to accept or simply ignore it; no critical workflow depends on reading ghost text.
- **Keyboard-only:** Complete workflow (trigger, navigate, accept, dismiss) is achievable without a mouse. See §3.3 for the full keyboard table.
- **Loading state accessibility:** The shimmer animation is driven by `_animations_enabled` — when disabled, the shimmer stops and a plain `"  Searching…"` text row is shown instead. No information is conveyed solely via animation.
- **Result count:** The `↓ N more matches` footer conveys list overflow as text, not only via scroll affordance.
- **No ANSI-only content:** All labels, descriptions, and error states are plain UTF-8 text. Key badges and category labels use plain ASCII characters.

---

## 10. Implementation Status

| Feature | Status | Notes |
|---|---|---|
| VirtualCompletionList O(viewport) render | ✅ | `render_line()` + `virtual_size` |
| Slash command candidates | ✅ | Static list in PathSearchProvider |
| Path walk + fuzzy ranking | ✅ | Batched background walk |
| Plain path ref trigger (`./` `../` `~/`) | ✅ | PLAIN_PATH_REF context in detect_context |
| Preview panel syntax highlight | ✅ | `rich.Syntax` via `@work` |
| Ghost text (HistorySuggester) | ✅ | Textual Suggester API |
| `--slash-only` mode (no preview) | ✅ | `CompletionOverlay.--slash-only` class |
| Ghost text case-insensitive matching | ✅ | `entry.lower().startswith(value.lower())` — 2026-04-12 |
| Loading shimmer (full height) | ✅ | Diagonal wave at 8 Hz; NO_COLOR plain fallback; `_shimmer_phase` reactive — 2026-04-12 |
| Empty state ("no results for X") | ✅ | `render_line(0)` returns styled "no results for 「query」" strip — 2026-04-12 |
| Empty state auto-close (4+ chars, 1.5s) | ✅ | `AutoDismiss` message → `CompletionOverlay.on_virtual_completion_list_auto_dismiss` — 2026-04-12 |
| Result count badge (pinned footer) | ✅ | `#overflow-badge` Static in `CompletionOverlay` (Vertical); `_ContentRow(Horizontal)` holds list+preview; shown when > 13 items — 2026-04-12 |
| Preview cancel-on-selection-change | ✅ | `get_current_worker()` + `worker.is_cancelled` before + after blocking read — 2026-04-12 |
| Ghost text color (`$ghost-text-color: #555555`) | ✅ | Declared in hermes.tcss; CSS rule updated — 2026-04-12 |
| Elevated panel visual design | ✅ | Brightness hierarchy: $surface-lighten-1 (list) / $surface (preview) / $app-bg; accent top stripe — 2026-04-12 |
| Performance budget: on-keypress hot path | ❌ | Not instrumented (P1-A) |
| Performance budget: render_line | ❌ | Not instrumented (P1-A) |
| Mid-cursor accept guard | ✅ | `cursor_position < len(value)` → dismiss only, no splice — 2026-04-12 |
| Enter key: instant overlay dismiss | ⚠ | May animate during submit (P1-B) |
| Dismiss-on-irrelevant-input (space after @) | ✅ | detect_context returns NONE → hides |
| HERMES_COMPLETION_BATCH_SIZE validation | ❌ | No clamping or error on invalid values (P1-C) |
| Light theme guard | ❌ [NOT IMPLEMENTED — P2-A] | Future: brightness hierarchy inverts for light themes |

---

## 11. Roadmap

### P0 — Correctness — **ALL DONE 2026-04-12**

- ~~**P0-A:** Loading shimmer~~ ✅ done 2026-04-12 — diagonal wave `_shimmer_phase` reactive; `watch_searching` starts/stops 8Hz timer; `NO_COLOR` fallback on row 0 only
- ~~**P0-B:** Empty state + auto-close~~ ✅ done 2026-04-12 — `"no results for 「query」"`; `AutoDismiss` message after 1.5s at ≥4 chars; `CompletionOverlay` handles dismiss
- ~~**P0-C:** Preview cancel on navigation~~ ✅ done 2026-04-12 — `get_current_worker()` + `worker.is_cancelled` before stat + after read in `_load_preview`
- ~~**P0-D:** Ghost text case-insensitive~~ ✅ done 2026-04-12
- ~~**P0-E:** Ghost text color / elevated panel visual~~ ✅ done 2026-04-12
- ~~**P0-F:** Result count badge~~ ✅ done 2026-04-12 — `CompletionOverlay` refactored to `Vertical`; inner `_ContentRow(Horizontal)` holds list+preview (max-height 13); `#overflow-badge` Static below; shown/hidden in `watch_items`
- ~~**P0-G:** Mid-cursor Tab accept guard~~ ✅ done 2026-04-12 — `cursor_position < len(value)` → dismiss only, no splice

### P1 — Polish

- **P1-A:** Performance instrumentation — `measure("completion.on_keypress")` on full `watch_value` path; `measure("completion.render_line")` with 0.5ms budget
- **P1-B:** Enter key: instant overlay dismiss before submit — ensure `display: none` before `Input.Submitted` fires
- **P1-C:** `HERMES_COMPLETION_BATCH_SIZE` validation — clamp to [10, 500] with stderr warning on invalid values
- **P1-D:** Slash fuzzy: match on description too, not only command name
- **P1-E:** Scroll position preservation on batch replace — restore selection index if item still present

### P2 — Future

- **P2-A:** Light theme guard — detect `app-bg` luminance > 0.5; use full-opacity panel backgrounds to prevent invisible text
- **P2-B:** Directory expansion — Tab on a `/` directory candidate starts a new walk rooted at that directory rather than splicing
- **P2-C:** Category filtering tabs — `/` mode shows `all · git · session · file · agent · help` tabs
- **P2-D:** Usage frequency weighting — recent-use frequency (session state) floats most-used files to the top of `@` results
- **P2-E:** Slash command inline doc — show first line of command's docstring in the preview panel when in `--slash-only` mode
- **P2-F:** `tint` equivalent — Python-side `lerp_color($panel, $primary, 0.08)` as computed background color for focus-state visual lift
