# TUI History Search & Session Management UX Spec

**Status:** Draft 2 — 2026-04-20  
**Scope:** 17 issues (2 P0, 5 P1, 10 P2) found in UX review of history search
and session management. Three implementation phases: P0 fixes first, then P1
gaps, then P2 polish. All phases are behind no feature flags — each item is
small enough to ship independently.

---

## Goals

- Fix two silent-failure P0 bugs before any new feature work.
- Close the most impactful missing feature: cross-session full-text search.
- Add a session browser so users never need to type raw session IDs.
- Surface the current session name everywhere it is needed.
- Auto-name sessions so the browser is immediately useful.
- Remove confusing affordances (shift+click range, Ctrl+G toggle).
- Polish search quality, navigation consistency, and input history ergonomics.

---

## Non-goals

- Session branching / forking UI. Existing `parent_session_id` not exposed.
- Full history replay into `OutputPanel` on `/resume` (deferred post-spec).
- Agent-aware session summarisation or compression triggers.
- Changes to the `hermes_state.py` WAL checkpoint or vacuum policy.
- Changes to the `StreamingCodeBlock` or tool block rendering paths.

---

## Issues addressed

| ID | Sev | One-line description | Phase |
|----|-----|----------------------|-------|
| H-P0-1 | P0 | `/resume` in TUI: visual/state mismatch | A |
| H-P0-2 | P0 | Turn nav during streaming: `virtual_region.y` unreliable | A |
| H-P1-1 | P1 | No cross-session FTS5 search | B |
| H-P1-2 | P1 | No session browser overlay | B |
| H-P1-3 | P1 | No session indicator in chrome | B |
| H-P1-4 | P1 | Sessions never auto-titled | B |
| H-P1-5 | P1 | Ctrl+G maps to same action as Ctrl+F | B |
| H-P2-1 | P2 | Substring-only search misses token-AND queries | C |
| H-P2-2 | P2 | Alt+↑/↓ behaves differently inside vs outside browse mode | C |
| H-P2-3 | P2 | Shift+click range select: dead affordance | C |
| H-P2-4 | P2 | Result cap hardcoded at 20 | C |
| H-P2-5 | P2 | No Ctrl+R reverse input history search | C |
| H-P2-6 | P2 | Index frozen mid-stream: new turns invisible until reopen | C |
| H-P2-7 | P2 | Deep-scroll threshold too high (> 5 lines) | C |
| H-P2-8 | P2 | Input history dedup is consecutive-only | C |
| H-P2-9 | P2 | Search overlay input has no query history | C |
| H-P2-10 | P2 | `message_count` in sessions table counts tool messages | C |

---

## Phase A — P0 fixes

### A1 — TUI `/resume` visual/state mismatch (H-P0-1)

**Problem.** `_handle_resume_command` swaps `conversation_history` and updates
the agent in-memory but leaves `OutputPanel` DOM showing the old session's
turns. The TUI display contradicts the agent's context silently.

**Required behaviour.**

When `/resume <target>` is handled inside the TUI:

1. The command handler calls `app.handle_session_resume(new_session_id, history)` via
   `call_from_thread` after the session switch completes in the CLI layer.
2. `handle_session_resume` clears `OutputPanel` by removing all children,
   then mounts a single `_SessionResumedBanner` widget.
3. `_SessionResumedBanner` is a static `Widget` that renders:
   ```
   ╌╌  resumed: <title or short_id>  ·  <N> previous turns  ╌╌
   ```
   styled dim, no border, single line.
4. After the banner mounts, input is re-focused and the user can continue
   from the loaded `conversation_history` context.

**What is NOT required in this patch.**

Replaying historical turns into `OutputPanel` is deferred. The banner
communicates session identity; the agent's full context is loaded in-memory.
A future spec may add history replay.

**New method on `HermesApp`.**

```python
def handle_session_resume(self, session_id: str, session_title: str, turn_count: int) -> None:
    """Clear OutputPanel and show resumed-session banner. Event-loop only."""
    try:
        panel = self.query_one(OutputPanel)
    except NoMatches:
        return
    panel.remove_children()
    panel.mount(_SessionResumedBanner(session_title, turn_count))
    self.session_label = session_title or session_id[-8:]
    try:
        from hermes_cli.tui.input_widget import HermesInput
        self.query_one(HermesInput).focus()
    except NoMatches:
        pass
```

**`cli.py` change.**

After successful session switch in `_handle_resume_command`, add:

```python
tui = _hermes_app  # module-level HermesApp reference; None in non-TUI mode
if tui is not None:
    title = session_meta.get("title") or ""
    turn_count = session_meta.get("message_count", 0)
    tui.call_from_thread(tui.handle_session_resume, target_id, title, turn_count)
```

Note: `self._app` on `CliAgent` is the **prompt_toolkit** `Application`, not `HermesApp`.
The Textual app is the module-level `_hermes_app` global, used throughout `cli.py`.

**Already implemented on `feat/tool-panel-v4` branch.** Tests in §A1 are the remaining
deliverable.

**Tests (5).**

File: `tests/tui/test_session_resume.py` (new).

1. `test_resume_clears_output_panel` — mount 3 `MessagePanel`s, call
   `handle_session_resume`, assert `OutputPanel` has exactly one child of type
   `_SessionResumedBanner`.
2. `test_resume_banner_shows_title` — title set; assert banner text contains title.
3. `test_resume_banner_shows_short_id_when_no_title` — title empty string;
   assert banner shows last 8 chars of session_id.
4. `test_resume_banner_shows_turn_count` — assert turn_count N appears in
   banner text.
5. `test_resume_sets_session_label` — assert `app.session_label` updated.

---

### A2 — Turn nav during streaming (H-P0-2)

**Problem.** `action_prev_turn` and `action_next_turn` compare `virtual_region.y`
against `scroll_y`. During streaming a `MessagePanel` that has not yet been
fully laid out returns `y == 0` regardless of its actual position. This causes
the navigation to either skip panels or loop back to the top.

**Required behaviour.**

Both `action_prev_turn` and `action_next_turn` must:

1. Return immediately (no scroll, no error) when `self.agent_running` is True.
2. Use `_browse_anchors` (built by `_rebuild_browse_anchors`) as the stable
   source of panel positions rather than live `virtual_region.y` reads.
   Specifically: call `_jump_anchor(direction, BrowseAnchorType.TURN_START)` and
   return.

This unifies the two code paths: browse-mode Alt+↑/↓ and non-browse Alt+↑/↓
both go through `_jump_anchor`. The separate `action_prev_turn` and
`action_next_turn` implementations are removed.

**Implementation.**

```python
# In app.py BINDINGS:
Binding("alt+up",   "jump_turn_prev", "Previous turn", show=False),
Binding("alt+down", "jump_turn_next", "Next turn",     show=False),

def action_jump_turn_prev(self) -> None:
    if self.agent_running:
        return
    self._jump_anchor(-1, BrowseAnchorType.TURN_START)

def action_jump_turn_next(self) -> None:
    if self.agent_running:
        return
    self._jump_anchor(+1, BrowseAnchorType.TURN_START)
```

Note: `_jump_anchor` takes an **integer** direction (`-1` = up/prev, `+1` = down/next),
not a string. Old `action_prev_turn` / `action_next_turn` methods deleted.

**Already implemented on `feat/tool-panel-v4` branch.** Tests in §A2 are the remaining
deliverable.

`_jump_anchor` already rebuilds anchors if the list is empty, so calling it
outside browse mode is safe. `_rebuild_browse_anchors` only walks children that
are mounted — panels still streaming have `--streaming` CSS class and are
excluded by the existing guard (`StreamingCodeBlock` guard in
`_rebuild_browse_anchors`).

**Tests (5).**

File: existing `tests/tui/test_browse_nav_markers.py`, new class
`TestAltArrowNav`.

1. `test_alt_up_noop_during_streaming` — set `agent_running=True`, call
   `action_jump_turn_prev`, assert no scroll event fired.
2. `test_alt_down_noop_during_streaming` — same for next.
3. `test_alt_up_delegates_to_jump_anchor` — agent not running, assert
   `_jump_anchor` called with `(-1, BrowseAnchorType.TURN_START)`.
4. `test_alt_down_delegates_to_jump_anchor` — assert called with `(+1, BrowseAnchorType.TURN_START)`.
5. `test_no_prev_turn_action_method` — assert `HermesApp` has no attribute
   `action_prev_turn` (regression guard).

---

## Phase B — P1 gaps

### B1 — Cross-session FTS5 search (H-P1-1)

**Problem.** `HistorySearchOverlay._build_index` walks only `OutputPanel`
children. `SessionDB` has a `messages_fts` FTS5 table indexed on every message.
It is never queried from the TUI.

**Design.**

The overlay gains a **mode toggle**: Current Session (default) vs All Sessions.
Toggle key: `Tab` while overlay is visible. Mode shown in overlay header.

```
╭─ History ── [Current] All ──────────────────────────────────╮
│  Search history …                                           │
│  ─────────────────────────────────────────────────────────  │
│  …results…                                                  │
│  3/18 shown · 18 turns indexed                              │
╰─────────────────────────────────────────────────────────────╯
```

In **All Sessions** mode:

- `_search_cross_session(query)` calls `SessionDB.search_messages(query, limit=40)`
  when query is non-empty.
- **Empty query** in All Sessions mode: FTS5 `MATCH ''` raises `sqlite3.OperationalError` —
  do NOT pass an empty string to `search_messages`. Instead call
  `SessionDB.list_sessions_rich(limit=20)` and show the first user message of each session
  as the result preview (same source as the session browser). Return at most 20 results.
- Results come from the DB, not the DOM.
- Each result row shows: `[<title_or_id_short>]  <preview>`.
- Jump action for a same-session result: behaves exactly as Current Session jump
  (scroll + highlight).
- Jump action for a different-session result: dismiss overlay and display a
  one-line status hint:
  ```
  Found in session "<title>" — /resume <id> to switch
  ```
  written to `StatusBar` as a timed hint (3 seconds), then restored.

**`SessionDB.search_messages`.**

New method on `SessionDB`:

```python
def search_messages(
    self,
    query: str,
    limit: int = 40,
    exclude_roles: tuple[str, ...] = ("tool",),
) -> list[dict]:
    """FTS5 full-text search across all messages. Returns dicts with keys:
    session_id, session_title, role, content_preview, timestamp, message_index.
    """
```

Uses `messages_fts` virtual table:

```sql
SELECT m.session_id, s.title, m.role, m.content, m.timestamp,
       ROW_NUMBER() OVER (PARTITION BY m.session_id ORDER BY m.timestamp) AS msg_idx
FROM messages_fts fts
JOIN messages m ON m.rowid = fts.rowid
JOIN sessions s ON s.id = m.session_id
WHERE messages_fts MATCH ?
  AND m.role NOT IN (…exclude_roles…)
ORDER BY m.timestamp DESC
LIMIT ?
```

Content preview: first 80 chars of `content`, newlines collapsed.

**Existing code bug to fix.** The branch implementation maps
`session_title=row.get("model") or ""` — wrong column. Must be
`row.get("title") or ""`. This fix is required as part of B1.

**Data model for cross-session results.**

```python
@dataclass
class _CrossSessionResult:
    session_id: str
    session_title: str          # empty string if NULL
    role: str
    content_preview: str
    timestamp: float
    is_current_session: bool    # True when session_id == app.session_id
```

`TurnResultItem.update_from` extended to accept either `_SearchResult` or
`_CrossSessionResult`. Row label format for cross-session:

```
[<title_or_id_short>]  <content_preview>
```

dim colour for session prefix, normal for preview.

**Overlay layout change.**

`HistorySearchOverlay.compose` adds a `_ModeBar` widget above the search input:

```python
class _ModeBar(Static):
    """Renders [Current] All or Current [All] depending on mode."""
```

`HistorySearchOverlay._mode: reactive[str] = reactive("current")` — values
`"current"` or `"all"`.

`watch__mode()` re-runs `_render_results(current_query)`.

`on_key` override in `HistorySearchOverlay` intercepts `Tab` and toggles mode.

**Worker pattern.** `_search_cross_session` runs via `@work(thread=True)` to
keep DB query off the event loop. Results applied via `call_after_refresh` in
the worker's `on_result` callback.

**Already implemented on `feat/tool-panel-v4` branch** (`_CrossSessionResult`,
`_ModeBar`, `action_find_next`, `TurnCompleted`, `_search_cross_session`). The
empty-query crash fix and `session_title` column fix are still required.

**Tests (8).**

File: `tests/tui/test_history_search_cross_session.py` (new).

1. `test_default_mode_is_current` — overlay opens in "current" mode.
2. `test_tab_toggles_mode` — Tab key switches to "all", Tab again → "current".
3. `test_mode_bar_renders_current_label` — `_ModeBar` text contains "[Current]".
4. `test_mode_bar_renders_all_label` — after toggle, text contains "[All]".
5. `test_cross_session_result_row_shows_session_prefix` — `_CrossSessionResult`
   renders session prefix in row label.
6. `test_same_session_jump_scrolls` — jump on same-session cross-session result
   calls `scroll_visible`.
7. `test_diff_session_jump_shows_hint` — jump on different-session result sets
   `StatusBar` timed hint text.
8. `test_search_messages_fts_query` — unit test of `SessionDB.search_messages`:
   insert a message, run FTS query, assert result contains matching message.

---

### B2 — Session browser overlay (H-P1-2)

**Problem.** No TUI interface exists for browsing or switching sessions. Users
must know the session ID or title to use `/resume`. The CLI command
`hermes sessions list` is not available inside the TUI.

**New widget: `SessionOverlay`.**

Added to `hermes_cli/tui/overlays.py`, following the same info overlay pattern
as `WorkspaceOverlay` and `HelpOverlay`.

```
╭─ Sessions ──────────────────────────────────────────────────╮
│  Current: fix history search UX                             │
│  ─────────────────────────────────────────────────────────  │
│  ● fix history search UX      3h ago   12 turns            │
│    tool panel v4 phase B      2d ago    9 turns  ← Sel      │
│    untitled                   4d ago    3 turns             │
│    workspace overlay impl     5d ago   21 turns             │
│    untitled                   1w ago    1 turn              │
│  ─────────────────────────────────────────────────────────  │
│  ↑↓ navigate  Enter resume  N new session  Esc close        │
╰─────────────────────────────────────────────────────────────╯
```

**Layout.**

- Same centered-top pattern as other info overlays: `width: 1fr; max-width: 80;
  margin: 1 2; layer: overlay; display: none`.
- `--visible` class added/removed on open/close.
- `max-height: 60%; min-height: 10; height: auto`.
- Header row: current session name (or short ID).
- Session list: `VerticalScroll` of `_SessionRow` widgets.
- Footer: key hint static.

**`_SessionRow` widget.**

```python
@dataclass
class _SessionMeta:
    session_id: str
    title: str          # empty string if untitled
    last_active: float  # unix timestamp
    turn_count: int     # user+assistant turns only (see H-P2-10)
    is_current: bool
```

Row renders: bullet `●` for current session, spaces otherwise; title (or
`"untitled"` dim); relative time (`3h ago`, `2d ago`, `1w ago`); turn count.
Row height: 1 line. `--selected` CSS class on focused row.

**Keyboard bindings (in `SessionOverlay.BINDINGS`).**

| Key | Action |
|-----|--------|
| `↑` / `ctrl+p` | move selection up |
| `↓` / `ctrl+n` | move selection down |
| `enter` | resume selected session |
| `n` | new session |
| `escape` | dismiss |

`enter` on the current session: dismiss without action.  
`enter` on a different session: call `app.action_resume_session(session_id)`
and dismiss overlay.  
`n`: call `app._handle_tui_command("/new")` and dismiss.

**`app.action_resume_session(session_id: str)`.**

New method on `HermesApp`. Runs a `@work(thread=True)` worker that calls
`_handle_resume_command` on the CLI agent via the `cli` attribute:

```python
def action_resume_session(self, session_id: str) -> None:
    @work(thread=True)
    def _do(self=self) -> None:
        cli = getattr(self, "cli", None)
        if cli is not None:
            cli._handle_resume_command(f"/resume {session_id}")
    _do()
```

Note: `HermesApp` has no `_cli_agent` attr. CLI agent is accessible via
`self.cli` (or the `_hermes_app.cli` pattern used elsewhere in `app.py`).
`handle_session_resume` fires inside `_handle_resume_command` via
`tui.call_from_thread(...)` (see A1).

**Already implemented on `feat/tool-panel-v4` branch.** Tests are the remaining
deliverable.

**Population.** `SessionOverlay.open_sessions()` calls
`SessionDB.list_sessions_rich(limit=20)` in a `@work(thread=True)` worker.
Results applied via `call_from_thread(_render_rows, sessions)`. Shows a
`"Loading..."` static while worker runs.

**Trigger.** Two ways to open:

1. Slash command `/sessions` in `_handle_tui_command`.
2. Keyboard shortcut `ctrl+shift+h` (app-level binding, `show=False`).

Added to `_dismiss_all_info_overlays` and the escape `Priority=-2` block in
`on_key`.

**Already implemented on `feat/tool-panel-v4` branch** (`SessionOverlay`,
`_SessionRow`, `_SessionMeta`, `open_sessions`, `action_resume_session`).
Tests are the remaining deliverable.

**Tests (10).**

File: `tests/tui/test_session_overlay.py` (new).

1. `test_overlay_hidden_by_default` — `SessionOverlay` starts without
   `--visible`.
2. `test_open_sessions_adds_visible_class` — `open_sessions()` adds `--visible`.
3. `test_loading_placeholder_shown` — `"Loading..."` present before worker
   completes.
4. `test_rows_rendered_after_load` — after `_render_rows(sessions)`, one
   `_SessionRow` per session.
5. `test_current_session_marked` — row for `is_current=True` has `--current`
   CSS class.
6. `test_arrow_down_moves_selection` — `action_move_down()` increments selected
   row index.
7. `test_enter_on_current_session_dismisses_only` — no resume action fired.
8. `test_enter_on_other_session_fires_resume` — `action_resume_session` called
   with correct session_id.
9. `test_n_key_triggers_new_session` — `_handle_tui_command("/new")` called.
10. `test_escape_dismisses` — `--visible` removed.

---

### B3 — Session indicator in StatusBar (H-P1-3)

**Problem.** `StatusBar` shows performance info, browse hints, and key badges
but nothing about the current session. Users don't know which session they are
in.

**Design.**

`HermesApp` gains:

```python
session_label: reactive[str] = reactive("")
```

Set in three places:

1. `on_mount` / session init: `self.session_label = title or session_id[-8:]`
2. `watch_agent_running(False)` after auto-title fires (see B4).
3. `handle_session_resume` (see A1).

`StatusBar.render()` extended: when `session_label` is non-empty, prepend it as
a dim left-aligned chip before the existing content:

```
 fix history search UX ·  claude-sonnet-4-6 ·  4:13 PM
```

Format: `f" [dim]{session_label}[/dim] · "` prefix. Truncated to 28 chars with
`…` if longer.

`StatusBar` must watch `session_label` reactive in addition to its existing
watched reactives.

**`cli.py` wiring.**

After session creation in `new_session()`:

```python
tui = _hermes_app  # module-level HermesApp; None in non-TUI mode
if tui is not None:
    label = self._pending_title or self.session_id[-8:]
    tui.call_from_thread(setattr, tui, "session_label", label)
```

Note: do NOT use `self._app` — that's the prompt_toolkit `Application`.

**Already implemented on `feat/tool-panel-v4` branch.** Tests are the remaining
deliverable.

**Tests (4).**

In `tests/tui/test_session_indicator.py` (new).

1. `test_session_label_reactive_default_empty` — fresh app has `session_label == ""`.
2. `test_status_bar_shows_session_label` — set `app.session_label = "my session"`,
   assert `StatusBar` render output contains `"my session"`.
3. `test_session_label_truncated_long` — label > 28 chars truncated with `…`.
4. `test_session_label_empty_no_prefix` — empty label, assert `" · "` prefix
   absent from render.

---

### B4 — Session auto-title (H-P1-4)

**Problem.** Sessions are named by the user via `/title` or left as raw
timestamps. The `/sessions` browser (B2) and StatusBar (B3) are much less
useful without titles.

**Design.**

Auto-title fires once, on the first turn completion of a new session.

Trigger: `watch_agent_running(False)` in `app.py` calls `self._try_auto_title()`.
Guard inside `_try_auto_title`:

```python
if self._auto_title_done:
    return
# _session_db and session_id live on the CLI agent, not HermesApp:
db = getattr(getattr(self, "cli", None), "_session_db", None)
session_id = getattr(getattr(self, "cli", None), "session_id", None)
if not db or not session_id:
    return
history = getattr(getattr(self, "cli", None), "conversation_history", None) or []
```

Then: find first user message in `history`. If found:

1. Take first line of `content`, strip markdown headers (`# `, `## `…),
   strip leading/trailing whitespace.
2. Truncate to 48 chars; append `…` if truncated.
3. Call `_session_db.set_title_if_unset(session_id, derived_title)` (new DB
   method — no-op if title already set, atomic UPDATE with `WHERE title IS NULL`).
4. Set `self.session_label = derived_title`.
5. Set `self._auto_title_done = True`.

`_auto_title_done: bool = False` is a plain instance attr on `HermesApp`,
reset to `False` in `handle_session_resume` and on `/new`.

**Already implemented on `feat/tool-panel-v4` branch** (`_try_auto_title`,
`set_title_if_unset`, `_auto_title_done`). Tests are the remaining deliverable.

**`SessionDB.set_title_if_unset`.**

```python
def set_title_if_unset(self, session_id: str, title: str) -> bool:
    """Set title only if currently NULL. Returns True if updated."""
    def _do(conn):
        cur = conn.execute(
            "UPDATE sessions SET title = ? WHERE id = ? AND title IS NULL",
            (title, session_id),
        )
        return cur.rowcount > 0
    return self._execute_write(_do)
```

Note: `_execute_write` already returns whatever the callback returns — no separate
`_execute_write_returning` method exists or is needed.

**Tests (5).**

In `tests/tui/test_session_autotitle.py` (new).

1. `test_auto_title_derived_from_first_user_message` — mock
   `conversation_history = [{"role": "user", "content": "Fix the login bug"}]`,
   fire `watch_agent_running(False)`, assert `set_title_if_unset` called with
   `"Fix the login bug"`.
2. `test_auto_title_truncates_at_48_chars` — long message, assert title ≤ 48
   chars + `…`.
3. `test_auto_title_strips_markdown_heading` — content `"## Fix the login"`,
   assert title `"Fix the login"`.
4. `test_auto_title_fires_once` — fire `watch_agent_running(False)` twice,
   assert `set_title_if_unset` called exactly once.
5. `test_set_title_if_unset_noop_when_title_exists` — DB unit test: session
   with existing title, call `set_title_if_unset`, assert title unchanged.

---

### B5 — Ctrl+G mapping (H-P1-5)

**Problem.** `Ctrl+G` is bound to the same `action_open_history_search` as
`Ctrl+F`. `Ctrl+G` conventionally means "find next" in most editors (VS Code,
gedit, nano). Binding it to open/toggle is confusing.

**Change.**

Remove `Binding("ctrl+g", "action_open_history_search", ...)` from
`HermesApp.BINDINGS`.

Bind `Ctrl+G` inside `HistorySearchOverlay.BINDINGS` to a new action
`action_find_next` — cycles the selected result index forward by 1, wrapping
at the end. This matches the "find next" expectation: `Ctrl+F` opens, `Ctrl+G`
advances to the next match.

```python
# In HistorySearchOverlay.BINDINGS:
Binding("ctrl+g", "find_next", priority=True),

def action_find_next(self) -> None:
    count = len(list(self.query(TurnResultItem)))
    if count == 0:
        return
    self._selected_idx = (self._selected_idx + 1) % count
    self._update_selection()
```

`Ctrl+G` outside the overlay (when overlay not visible) is unbound — no action
registered at app level.

**Tests (3).**

In existing `tests/tui/test_history_search.py`.

1. `test_ctrl_g_not_bound_at_app_level` — assert `HermesApp` BINDINGS has no
   entry with `key == "ctrl+g"`.
2. `test_ctrl_g_advances_selection_in_overlay` — overlay open with 3 results,
   `action_find_next()` twice, assert `_selected_idx == 2`.
3. `test_ctrl_g_wraps_at_end` — at last result, `action_find_next()`, assert
   wraps to 0.

---

## Phase C — P2 polish

### C1 — Token-AND search (H-P2-1)

**Change to `_substring_search`.**

When query contains whitespace, split into tokens and require **all** tokens
match (AND semantics), each as a contiguous substring. Single-token queries
behave exactly as before.

```python
def _substring_search(query, entries, limit=…):
    tokens = query.casefold().split()
    if not tokens:
        return []
    results = []
    for entry in entries:
        haystack = entry.search_text.casefold()
        if not all(t in haystack for t in tokens):
            continue
        # Collect spans for all tokens
        spans = []
        for token in tokens:
            offset = 0
            while (pos := haystack.find(token, offset)) != -1:
                spans.append((pos, pos + len(token)))
                offset = pos + len(token)
        # Score: match count × 10 + word-boundary bonus on first token span
        score = len(spans) * 10
        if spans:
            first = spans[0][0]
            if first == 0 or entry.search_text[first - 1] in " \n\t/._-":
                score += 5
        results.append((entry, spans, score))
    results.sort(key=lambda r: (-r[2], -r[0].index))
    return [
        _SearchResult(entry=e, match_spans=tuple(s), first_match_offset=s[0][0] if s else 0)
        for e, s, _ in results[:limit]
    ]
```

Single-space query (e.g. `"  "`) treated as empty after split — falls through
to browse-all path.

**Tests (3).** In existing `tests/tui/test_history_search.py`.

1. `test_token_and_both_required` — index with two entries; query `"file read"`;
   assert only entry containing both "file" and "read" returned.
2. `test_token_and_single_token_unchanged` — single token behaves same as
   before.
3. `test_token_and_whitespace_only_query_shows_all` — query `"   "` returns all
   entries.

---

### C2 — Alt+↑/↓ consistency (H-P2-2)

**Already resolved by A2.** The A2 change routes all Alt+↑/↓ through
`_jump_anchor(direction, TURN_START)` regardless of `browse_mode` state. No
additional work in Phase C.

---

### C3 — Remove shift+click range select (H-P2-3)

**Problem.** `TurnResultItem.on_click` supports shift+click range selection.
`action_jump` then jumps to only the first selected item. Multi-select serves
no other purpose. The affordance confuses without rewarding.

**Change.**

Remove `_shift_selected`, `_last_click_idx` attrs and shift+click branch from
`TurnResultItem.on_click`. `on_click` always calls
`overlay.action_jump_to(self._entry, self._result)` unconditionally.

```python
def on_click(self, event: events.Click) -> None:
    if getattr(event, "button", 1) != 1:
        return
    try:
        overlay = self.app.query_one(HistorySearchOverlay)
    except NoMatches:
        return
    overlay.action_jump_to(self._entry, self._result)
```

Remove `_shift_selected` and `_last_click_idx` from `HistorySearchOverlay.__init__`
and `action_dismiss`.

**Tests (2).** In existing `tests/tui/test_history_search.py`.

1. `test_click_jumps_immediately` — click event fires `action_jump_to`.
2. `test_no_shift_selected_attr` — assert `HistorySearchOverlay` has no
   `_shift_selected` attribute.

---

### C4 — Configurable result cap (H-P2-4)

**Change.**

Add to `DEFAULT_CONFIG["display"]`:

```python
"history_search_max_results": 50,
```

`HistorySearchOverlay` reads this at open time:

```python
self._max_results: int = getattr(self.app, "_history_search_max_results", 50)
```

Pass `limit=self._max_results` to `_substring_search`.

Status line updated to distinguish shown vs total matched:

```python
f"[dim]{shown}/{total_matched} shown · {total_indexed} indexed[/dim]"
```

where `total_matched` is `len(all_results_before_cap)`.

**Tests (2).** In `tests/tui/test_history_search.py`.

1. `test_result_cap_respected` — 60 entries in index, assert `<=50` rows.
2. `test_status_shows_total_matched` — when capped, status contains full match
   count.

---

### C5 — Ctrl+R reverse input history search (H-P2-5)

**New feature in `HermesInput`.**

`Ctrl+R` activates inline reverse-search mode. While active:

- A prefix prompt replaces the cursor line decoration: `reverse-i-search: <query>_`
  rendered dim in the HintBar (not in the input itself).
- Typing characters appends to `_rev_query` and finds the most recent history
  entry containing `_rev_query` (case-insensitive).
- Matched entry shown as input value (ghost, dims the cursor).
- `Ctrl+R` again advances to the next older match.
- `Ctrl+S` advances to the next newer match (forward search).
- `Enter` accepts the current match; exits mode; `_save_to_history` NOT called
  (it's already in history).
- `Escape` or `Ctrl+G` cancels; restores original value before mode entry.
- Any other control key exits mode with current displayed value.

**State attrs added to `HermesInput`.**

```python
_rev_mode: bool = False
_rev_query: str = ""
_rev_match_idx: int = -1   # index in self._history; -1 = no match
_rev_saved_value: str = "" # value before mode entry
```

**`_rev_search_find(direction: int = -1) -> None`.**

Searches `self._history` from `_rev_match_idx - 1` (backward) or
`_rev_match_idx + 1` (forward) for next entry containing `_rev_query`.
Sets `self.value` to matched entry and highlights. If no match: no change to
input value; HintBar shows `"(no matches)"` briefly.

**HintBar integration.**

While in rev-search mode, `HermesInput` calls
`app.query_one(HintBar).hint = f"reverse-i-search: {self._rev_query}_"`.
On exit, restores saved hint.

**Binding.**

```python
Binding("ctrl+r", "rev_search", priority=True),
Binding("ctrl+s", "rev_search_forward", priority=True),
```

In `HermesInput.BINDINGS`.

**Already implemented on `feat/tool-panel-v4` branch.** Tests are the remaining
deliverable.

**Tests (5).** In `tests/tui/test_input_widget.py`.

1. `test_ctrl_r_enters_rev_mode` — `action_rev_search()`, assert `_rev_mode == True`.
2. `test_rev_mode_finds_most_recent_match` — history `["foo", "bar", "foobar"]`,
   query `"foo"`, assert value set to `"foobar"` (most recent).
3. `test_ctrl_r_again_cycles_older` — after finding `"foobar"`, Ctrl+R again
   → `"foo"`.
4. `test_escape_cancels_rev_search` — `_rev_saved_value` restored.
5. `test_enter_accepts_and_exits_mode` — enter in rev mode exits; value retained.

---

### C6 — Live-refresh index on turn complete (H-P2-6)

**Problem.** Overlay is opened, agent delivers a new turn, overlay index is
stale.

**Change.**

`HistorySearchOverlay` subscribes to `OutputPanel.ChildrenUpdated` message (or
a custom `TurnCompleted` message posted by `watch_agent_running(False)`).

Simpler: `watch_agent_running(False)` in `app.py` posts
`HistorySearchOverlay.TurnCompleted()` if the overlay is visible:

```python
# In watch_agent_running:
if not agent_running:
    try:
        hs = self.query_one(HistorySearchOverlay)
        if hs.has_class("--visible"):
            hs.post_message(HistorySearchOverlay.TurnCompleted())
    except NoMatches:
        pass
```

`HistorySearchOverlay.on_turn_completed` rebuilds index and re-runs current
query:

```python
def on_turn_completed(self, _: "HistorySearchOverlay.TurnCompleted") -> None:
    if not self.has_class("--visible"):
        return
    self._build_index()
    try:
        query = self.query_one("#history-search-input", Input).value
    except NoMatches:
        query = ""
    self._render_results(query)
```

**Tests (2).** In `tests/tui/test_history_search.py`.

1. `test_index_refreshes_on_turn_completed` — open overlay with 1 turn, post
   `TurnCompleted`, add 2nd panel to OutputPanel, assert index length == 2.
2. `test_no_refresh_when_overlay_hidden` — overlay not visible, post
   `TurnCompleted`, assert `_build_index` not called.

---

### C7 — Deep-scroll threshold (H-P2-7)

**Change.**

In `HistorySearchOverlay._scroll_to_match`:

```python
# Before:
if lines_before > 5:
# After:
if lines_before > 2:
```

**Test (1).** In `tests/tui/test_history_search.py`.

1. `test_deep_scroll_fires_at_3_lines` — match at line 3, assert `log.scroll_to`
   called.

---

### C8 — Global input history dedup (H-P2-8)

**Change to `_save_to_history`.**

Before appending, search entire `self._history` list for an existing identical
entry. If found, remove it first (promote-to-end / "erasedups" behaviour):

```python
def _save_to_history(self, text: str) -> None:
    if not text.strip():
        return
    # Remove any prior identical entry (global dedup, promote-to-end)
    try:
        self._history.remove(text)
    except ValueError:
        pass
    self._history.append(text)
    # ... file append as before
```

Existing `if self._history and self._history[-1] == text: return` guard removed
(subsumed by the new logic).

**Tests (2).** In `tests/tui/test_input_widget.py`.

1. `test_save_deduplicates_globally` — history `["a", "b", "a"]` after saving
   `"a"` twice with `"b"` in between → `["b", "a"]`.
2. `test_save_promotes_to_end` — save `"a"`, save `"b"`, save `"a"` again →
   `["b", "a"]`.

---

### C9 — Search query history in overlay (H-P2-9)

**Design.**

`HistorySearchOverlay` tracks last 10 non-empty search queries in
`_query_history: list[str]` (in-memory, cleared on app restart).

On `action_dismiss()` (after any search session): if current query is non-empty
and not identical to last saved query, append to `_query_history`.

`Ctrl+↑` / `Ctrl+↓` in the search `Input` navigate `_query_history`:

```python
Binding("ctrl+up",   "prev_query", priority=True),
Binding("ctrl+down", "next_query", priority=True),
```

`_query_history_idx: int = -1` — `-1` means "live input, not browsing history".

`action_prev_query`: decrement idx, set input value.  
`action_next_query`: increment idx; at end, restore live input.

Regular `↑` / `↓` continue to navigate turn results (unchanged).

**Tests (3).** In `tests/tui/test_history_search.py`.

1. `test_query_saved_on_dismiss` — search `"hello"`, dismiss, reopen, assert
   `_query_history == ["hello"]`.
2. `test_ctrl_up_restores_previous_query` — `_query_history = ["foo", "bar"]`,
   `ctrl+↑` → input value `"bar"` (most recent first).
3. `test_duplicate_query_not_saved` — search `"hello"`, dismiss, search `"hello"`,
   dismiss, assert `_query_history == ["hello"]` (len 1).

---

### C10 — Fix `message_count` semantic (H-P2-10)

**Problem.** `SessionDB._increment_message_count` is called for every
`add_message` regardless of role, so tool call/result messages inflate the
count. `list_sessions_rich` shows "12 messages" when the user had 3 turns.

**Change.**

**Already implemented on `feat/tool-panel-v4` branch.** `add_message` already
correctly separates counts:

```python
if role in ("user", "assistant"):
    if num_tool_calls > 0:
        conn.execute(
            "UPDATE sessions SET message_count = message_count + 1, "
            "tool_call_count = tool_call_count + ? WHERE id = ?",
            (num_tool_calls, session_id),
        )
    else:
        conn.execute(
            "UPDATE sessions SET message_count = message_count + 1 WHERE id = ?",
            (session_id,),
        )
elif role == "tool":
    conn.execute(
        "UPDATE sessions SET tool_call_count = tool_call_count + 1 WHERE id = ?",
        (session_id,),
    )
```

Existing sessions with inflated counts are not back-filled (acceptable).
`_SessionRow` (B2): `turn_count` from `message_count` — semantically correct now.
Tests are the remaining deliverable.

**Tests (3).** In `tests/hermes_state/test_session_db.py` (new or existing).

1. `test_message_count_excludes_tool_messages` — add user, assistant, tool
   messages; assert `message_count == 2`.
2. `test_tool_call_count_increments_for_tool_role` — add tool message; assert
   `tool_call_count == 1`.
3. `test_message_count_unchanged_for_tool_only_session` — add 3 tool messages
   only; assert `message_count == 0`.

---

## File scope

| File | Change |
|------|--------|
| `hermes_cli/tui/overlays.py` | Add `SessionOverlay`, `_SessionRow`, `_SessionMeta`; add `_SessionResumedBanner` |
| `hermes_cli/tui/widgets.py` | `HistorySearchOverlay`: add mode toggle, `_ModeBar`, `_CrossSessionResult`, `_query_history`; `TurnResultItem`: remove shift+click; C7 threshold fix |
| `hermes_cli/tui/app.py` | Add `session_label` reactive; `handle_session_resume`; `action_resume_session`; A2 turn nav fix; B4 auto-title watcher; B5 Ctrl+G remove; B2 `/sessions` command; B1 `TurnCompleted` post |
| `hermes_cli/tui/input_widget.py` | Ctrl+R reverse search; global dedup in `_save_to_history`; remove `action_history_prev` consecutive-only guard |
| `hermes_cli/config.py` | Add `display.history_search_max_results: 50` |
| `hermes_state.py` | `SessionDB`: add `search_messages`, `set_title_if_unset`, fix `add_message` count logic |
| `cli.py` | A1 `call_from_thread(handle_session_resume)` in `_handle_resume_command`; B3 `session_label` wiring in `new_session`; B4 first-turn title trigger |
| `tests/tui/test_session_resume.py` | New — 5 tests |
| `tests/tui/test_browse_nav_markers.py` | Extend with `TestAltArrowNav` — 5 tests |
| `tests/tui/test_history_search.py` | Extend with C1–C9 tests — ~19 tests |
| `tests/tui/test_history_search_cross_session.py` | New — 8 tests |
| `tests/tui/test_session_overlay.py` | New — 10 tests |
| `tests/tui/test_session_indicator.py` | New — 4 tests |
| `tests/tui/test_session_autotitle.py` | New — 5 tests |
| `tests/tui/test_input_widget.py` | Extend with C5, C8 tests — 7 tests |
| `tests/hermes_state/test_session_db.py` | Extend with C10 tests — 3 tests |

---

## Test targets

| Phase | New tests | Total |
|-------|-----------|-------|
| A | 10 | ~10 |
| B | 30 | ~40 |
| C | 28 | ~68 |

Existing TUI test baseline: ~1753. Target after this spec: **~1820**.

---

## Acceptance criteria

This spec is done when all of the following are true:

- `/resume <id>` from TUI clears `OutputPanel` and shows resumed-session banner.
- Alt+↑/↓ is a no-op during streaming and behaves identically in and out of
  browse mode.
- Ctrl+F opens history search; Ctrl+G cycles to next match within open overlay;
  Ctrl+G outside overlay is unbound.
- History search overlay has a mode bar showing Current / All tabs; Tab toggles.
- All Sessions mode queries FTS5 and shows cross-session results with session
  prefix.
- Jumping to a different-session result shows a status hint, does not switch
  sessions.
- `/sessions` TUI command and `Ctrl+Shift+H` open `SessionOverlay`.
- `SessionOverlay` lists sessions with title, time, turn count; Enter resumes.
- Current session name visible in `StatusBar` at all times.
- New sessions auto-titled from first user message after first turn.
- Token-AND queries: `"file read"` matches turns containing both "file" and
  "read".
- Shift+click no longer performs range selection; single click jumps directly.
- Result cap reads from `display.history_search_max_results` config (default 50).
- Ctrl+R in input activates inline reverse-search; Enter accepts; Escape cancels.
- History search index refreshes when a new turn completes while overlay is open.
- Deep-scroll fires for matches at line offset > 2 (not > 5).
- Input history dedup is global (promote-to-end); repeated commands don't stack.
- Ctrl+↑/↓ in search overlay input navigates previous search queries.
- `message_count` in session DB counts only user+assistant messages.
- All 68 new tests pass; no regressions in existing TUI suite.
