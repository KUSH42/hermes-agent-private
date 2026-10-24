## Composer — Rev-Search Inline Ghost Spec

**Status:** APPROVED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** RSG-1, RSG-2, RSG-3, RSG-4, RSG-5, RSG-6, RSG-7, RSG-8, RSG-9
**Concept doc:** `docs/composer-concept.md` — MODE=`REV_SEARCH`, ASSIST=`GHOST`
**Test file:** `tests/tui/test_rev_search_inline_ghost.py`
**Estimated tests:** 35

---

## Summary

Rev-search (`Ctrl+R`) today replaces the composer text with the full matched
history entry and parks the cursor at end-of-text. The typed query disappears
into `_rev_query` (invisible to the user except via the placeholder, which is
hidden once text is present). The user cannot see *what they typed* vs *what
history offered*.

This spec rewrites rev-search to keep the typed query as the **only real text**
in the buffer and render the matched entry around it as **two-sided ghost**:
the entry's content before the query as a dim **prefix**, content after the
query as a dim **suffix**. ↑/↓ cycle through matches without touching the
query; Esc/Enter materialises the full matched entry into real text and exits
rev-mode.

Vocabulary impact: a new ASSIST sub-flavour `GHOST_BIDIR` is introduced for
the two-sided render. It is gated to MODE=`REV_SEARCH` only — single-line
NORMAL/COMPLETION ghost continues to use the suffix-only path.

> **Concept doc note.** The freeze on `docs/concept.md` (tool blocks, FROZEN
> through 2026-05-11) does **not** cover `docs/composer-concept.md`, which is
> active. This spec adds one new ASSIST sub-value (`GHOST_BIDIR`) and amends
> the `REV_SEARCH` MODE row from *"Ghost cleared"* to *"Bidirectional ghost
> reflects matched entry"*. The composer-concept edit is part of RSG-7 and
> must land in the same PR as the implementation.

---

## RSG-1 — Two-sided ghost rendering (`render_line` override)

### Problem

`textual.widgets.TextArea` natively renders `self.suggestion` as a trailing
suffix at the cursor column on the cursor row. There is no native prefix
support. The current `HermesInput` relies entirely on this single-suffix path
(`hermes_cli/tui/input/widget.py:92` declares `suggestion: str = ""`; rendering
is inherited from `TextArea`).

For rev-search inline ghost we need:

```
ghost_prefix + typed_query + ghost_suffix
└── dim ──┘   └── real ──┘   └── dim ──┘
```

The prefix may contain newlines (multi-line matched entries with content
before the query). The cursor must remain *inside the typed query* — pressing
→ at the end of the query accepts the suggestion (becomes real text); ←
within the query is a normal cursor move.

### Fix

In `hermes_cli/tui/input/widget.py`:

1. Add reactive `suggestion_prefix: Reactive[str] = reactive("")` on
   `HermesInput`. It is the **prefix** counterpart to `TextArea.suggestion`
   (which remains the **suffix**).
2. Override `render_line(self, y: int) -> Strip` on `HermesInput`. Behaviour:
   - If `suggestion_prefix == ""` and not in `REV_SEARCH` MODE, delegate to
     `super().render_line(y)` unchanged. (Suffix-only path stays native.)
   - Else, compute the **prefix wrap** as `prefix.split("\n")` and the
     **suffix wrap** as `suggestion.split("\n")` (suffix may also be
     multi-line in rev-search). The visible buffer is conceptually:

     ```
     line 0..(P-1):   prefix lines 0..(P-1)
     line P:           prefix_lines[-1] + typed_query_line_0 + suffix_line_0
                       (cursor lives on this row, at column len(prefix_last))
     line P+1..end:    typed_query_line_1+ then suffix_lines[1:]
     ```

     For Spec scope we **constrain the typed query to single-line** (see
     RSG-2). That collapses the layout to:

     ```
     y < P:           render dim prefix_lines[y]
     y == P:          render dim prefix_lines[-1] + real query + dim suffix_lines[0]
     y == P+1..end:   render dim suffix_lines[y-P]
     ```

3. The dim style comes from `self.get_component_rich_style("text-area--suggestion")`
   — the same style TextArea uses for the suffix today, so theming is reused.
4. Cursor row/column reported to TextArea internals must continue to point
   inside the typed query. Implementation: override `cursor_screen_offset`
   (or use TextArea's existing offset and add `len(prefix_lines)-1` to row,
   `len(prefix_lines[-1])` to column). The cleanest seam is to *not* mutate
   the document; the typed query *is* the document. The prefix/suffix are
   rendered purely in `render_line`. The cursor screen position is therefore
   `(document_cursor_row + P, document_cursor_col + len(prefix_lines[-1]))`
   where P = len(prefix_lines) - 1.
5. `notify_style_update` and `_line_cache` invalidation: `suggestion_prefix`
   must be added to the `_line_cache` cache key (mirror what `TextArea` does
   for `suggestion` — call `self._line_cache.clear()` in a
   `watch_suggestion_prefix` handler). The watcher name derives from the
   reactive name `suggestion_prefix`, not from a private-prefixed alias.

### Behavior table

| `suggestion_prefix` | `suggestion` | MODE         | render path                                  |
|---------------------|--------------|--------------|----------------------------------------------|
| `""`                | `""`         | any          | `super().render_line` (vanilla)              |
| `""`                | `"abc"`      | NORMAL       | `super().render_line` (TextArea suffix path) |
| `"git "`            | `" -m foo"`  | REV_SEARCH   | bidir path (this spec)                       |
| `"git "`            | `""`         | REV_SEARCH   | bidir path, prefix only                      |
| `""`                | `" -m foo"`  | REV_SEARCH   | bidir path, suffix only (query is prefix of match) |
| `"git\n"`           | `"\nfoo"`    | REV_SEARCH   | bidir path, multi-row prefix and suffix      |
| `"x"`               | `"y"`        | NORMAL       | **invariant violation** — see RSG-7          |

### Tests (8)

- `test_render_line_no_prefix_delegates` — with `suggestion_prefix=""` and
  MODE=NORMAL, `render_line(0)` returns identical Strip to
  `TextArea.render_line(0)`.
- `test_render_line_prefix_only_revsearch` — prefix=`"git "`, suggestion=`""`,
  query=`"commit"` → row 0 = `"git commit"`, first 4 cols dim, next 6 cols
  normal.
- `test_render_line_suffix_only_revsearch` — prefix=`""`, suggestion=`" -m foo"`,
  query=`"git commit"` → row 0 = `"git commit -m foo"`, first 10 cols normal,
  last 7 dim.
- `test_render_line_bidir` — prefix=`"git "`, suggestion=`" -m foo"`,
  query=`"commit"` → row 0 = `"git commit -m foo"`, spans of style match
  table above.
- `test_render_line_multiline_prefix` — prefix=`"echo 'hello'\n"`,
  suggestion=`""`, query=`"echo world"` → row 0 = `"echo 'hello'"` all dim,
  row 1 = `"echo world"` all real.
- `test_render_line_multiline_suffix` — prefix=`""`, suggestion=`"\nworld"`,
  query=`"echo"` → row 0 = `"echo"` real, row 1 = `"world"` all dim.
- `test_cursor_screen_offset_shifted_by_prefix` — prefix=`"git \n"`, query
  cursor at `(0, 6)` → reported screen offset is `(1, 6)`.
- `test_line_cache_invalidates_on_prefix_change` — set
  `suggestion_prefix="a"`, render row 0, set `suggestion_prefix="b"`, render
  row 0 → second render reflects `"b"` (cache cleared).

---

## RSG-2 — Rev-search rewrite: query is real text, match is ghost

### Problem

`hermes_cli/tui/input/_history.py:234` (`action_rev_search`) and `:359`
(`_rev_search_find`) currently call `self.load_text(self._history[idx])` and
`self.cursor_pos = len(...)`. The buffer becomes the full matched entry; the
typed query is preserved only in `_rev_query`. The user sees the matched
entry, not their query.

### Fix

Restructure rev-search so the typed query *is* the buffer.

In `hermes_cli/tui/input/_history.py`:

1. **Entry — `action_rev_search` (first invocation, `not self._rev_mode`):**
   - `self._rev_query = self.text` (capture initial query — current code does this).
   - **New (check BEFORE setting `_rev_mode`):** if `"\n" in self._rev_query`,
     refuse entry — flash a hint using the same try/except pattern
     (key=`HINT_KEY_REV_SEARCH_STATUS`,
     text=`"rev-search: single-line query only"`, `duration=3000`,
     `priority=_fb.NORMAL`) and `return`. `_rev_mode` must remain False.
     The multi-line check MUST precede the `_rev_mode = True` assignment below
     so the guard stays atomic — if you check after setting `_rev_mode`, you
     must reset it before returning, which is error-prone.
   - `self._rev_saved_value = self.text` (current code).
   - `self._rev_mode = True` (current code).
   - **Removed:** the `self.load_text(self._history[idx])` and
     `self.move_cursor((0, len(...)))` calls. The buffer keeps the query.
   - Call new helper `self._rev_apply_match()` (see step 3).

2. **Entry — `action_rev_search` (subsequent invocations, already in rev-mode):**
   - `self._rev_match_idx -= 1` then call `_rev_search_find(direction=-1)`
     (already exists; modify per step 4).

3. **New helper `_rev_apply_match(self) -> None`:**
   - Read `self._rev_match_idx` and `self._rev_query`.
   - If no match (`_rev_match_idx` out of range): clear `suggestion_prefix`
     and `suggestion`; placeholder reflects "no match" (RSG-5).
   - Else:
     - `entry = self._history[self._rev_match_idx]`
     - `pos = entry.find(self._rev_query)` (substring match — first
       occurrence). If query is empty, `pos = 0`.
     - `self.suggestion_prefix = entry[:pos]`
     - `self.suggestion = entry[pos + len(self._rev_query):]`
   - Do **not** touch `self.text` or `self.cursor_pos`.

4. **`_rev_search_find` (`_history.py:359`):**
   - Replace the `self.load_text(self._history[idx])` + `self.cursor_pos = ...`
     blocks in both the backward and forward loops with `self._rev_apply_match()`
     (which uses the just-updated `_rev_match_idx`).
   - `_rev_total_matches` update path is unchanged.
   - The `_refresh_placeholder()` call stays.

5. **Query mutation while in rev-mode:**

   TextArea's internals call `update_suggestion()` directly (before posting
   `Changed`), then `widget.py::on_text_area_changed` fires separately for the
   same change. Both paths currently handle rev-mode text changes.

   **Two-part change:**

   a. **Replace** the `if self._rev_mode: return` at `_history.py:451` with
      the new re-fire block in `update_suggestion`:

     ```python
     if self._rev_mode:
         # RSG-2: query has changed; re-run search from current match position.
         self._rev_query = self.text
         if "\n" in self._rev_query:
             # query became multi-line (paste); exit rev-mode preserving query
             self._exit_rev_mode(accept=False)
             return
         # Re-find from the top (oldest-first cycling resets on edit).
         self._rev_match_idx = len(self._history)
         self._rev_search_find(direction=-1)
         return
     ```

   b. **Remove** `widget.py:876-879` (the `on_text_area_changed` rev-mode
      branch):

     ```python
     # DELETE these four lines from on_text_area_changed:
     if self._rev_mode and not self._history_loading:
         self._rev_query = self.text
         self._rev_search_find()
         return
     ```

     Without this deletion, both paths fire on every keystroke.
     `on_text_area_changed` fires AFTER `update_suggestion` and calls
     `_rev_search_find()` from `_rev_match_idx + (-1)` — advancing to the
     next older match and corrupting the ghost that `update_suggestion` just
     set. Also remove the now-stale CMP-1 comment block above those lines.

6. **`_history_loading` flag:** all `load_text` calls have been removed from
   the rev-search hot path, so `_history_loading` toggling is no longer
   needed there. Drop the surrounding try/finally guards.

### Behavior table

| Scenario | Before this spec | After this spec |
|----------|------------------|-----------------|
| Type `commit`, Ctrl+R, history has `git commit -m foo` | buffer = `git commit -m foo`, cursor at end | buffer = `commit`, cursor at end; prefix=`git `, suffix=` -m foo` |
| Add a char to query (`commit` → `commits`) | full entry reloads if new match | buffer = `commits`, search refires; new prefix/suffix or "no match" |
| Backspace in query | full entry reloads | buffer shrinks one char; search refires |
| Paste multi-line into query | undefined (cursor jumps) | rev-mode exits, query preserved |

### Tests (7)

- `test_entry_keeps_typed_query_as_text` — type `"commit"`, push Ctrl+R, with
  history `["git commit -m foo"]`. After entry, `widget.text == "commit"`,
  `suggestion_prefix == "git "`, `suggestion == " -m foo"`.
- `test_entry_multiline_query_refused` — buffer is `"a\nb"`, Ctrl+R → flash
  hint asserted, `_rev_mode` stays False, no load_text called.
- `test_entry_no_match_clears_ghost` — type `"zzzzz"`, Ctrl+R with history
  containing no `zzzzz`. `text == "zzzzz"`, both prefix and suffix empty,
  `_rev_match_idx == -1` (or len(history); pick one and assert).
- `test_query_edit_refires_search` — enter rev-mode with query `"co"` →
  match X. Type `"m"` (query becomes `"com"`) → asserts a *new* match was
  computed (`_rev_match_idx` differs or prefix differs).
- `test_query_backspace_refires_search` — enter rev-mode with query `"commit"`
  → match. Backspace to `"commi"` → search refires from the top.
- `test_query_paste_multiline_exits_revmode` — in rev-mode, set text to
  `"foo\nbar"` and fire `on_text_area_changed`. `_rev_mode == False`,
  buffer == `"foo\nbar"`.
- `test_no_load_text_during_rev_search` — patch `HermesInput.load_text` to a
  Mock; run full entry → cycle → cycle. `load_text.assert_not_called()`.

---

## RSG-3 — Cycling preserves query

### Problem

After RSG-2, ↑/↓ in rev-mode must advance/retreat through the *matches for the
same query*, not replace the query. Current `action_rev_search` is bound to
Ctrl+R and reuses itself for cycling, which conflates "enter rev-mode" with
"go older". `_AutocompleteMixin` (see `_history.py` cycling handlers — search
for `_rev_match_idx`) handles ↑/↓.

### Fix

The ↑/↓ handlers that call `_rev_search_find` in rev-mode are in
**`hermes_cli/tui/input/widget.py`** (not `_autocomplete.py` or `_history.py`):

- `widget.py:717-721` — `if key == "up": if self._rev_mode:` → calls
  `self._rev_search_find(direction=-1)`.
- `widget.py:762-766` — `if key == "down": if self._rev_mode:` → calls
  `self._rev_search_find(direction=+1)`.

Replace the `_rev_search_find(...)` call in each block with `_rev_apply_match()`
(which is now the inner write-site; `_rev_search_find` already calls it after
RSG-2 changes):

- ↑ in rev-mode → `_rev_search_find(direction=-1)` (older). On match, run
  `_rev_apply_match()` from RSG-2. **Do not** touch `self.text` or
  `self.cursor_pos`.
- ↓ in rev-mode → `_rev_search_find(direction=+1)` (newer). Same.
- Repeated Ctrl+R while already in rev-mode is equivalent to ↑.
- `_rev_apply_match` already handles the no-match case (clears ghost).
  Boundary: if `_rev_search_find` walks past either end, leave
  `_rev_match_idx` at the last successful match and flash a hint
  `"rev-search: no more matches"` (RSG-5).

### Tests (4)

- `test_up_arrow_cycles_older_match` — history `["a foo", "b foo", "c foo"]`,
  query `"foo"`, enter rev-mode → match `"c foo"`. ↑ → match `"b foo"`. ↑ →
  match `"a foo"`. `widget.text == "foo"` throughout.
- `test_down_arrow_cycles_newer_match` — set up at `"a foo"` match. ↓ →
  `"b foo"`, ↓ → `"c foo"`. Query stays `"foo"`.
- `test_repeated_ctrl_r_is_older` — Ctrl+R enters, second Ctrl+R == ↑.
- `test_cycle_past_end_flashes_hint` — at oldest match, ↑ → hint flashed,
  `_rev_match_idx` unchanged, prefix/suffix unchanged.

---

## RSG-4 — Acceptance materialises full entry

### Problem

`_exit_rev_mode(accept=True)` in `_history.py:291` currently assumes
`self.text` already holds the matched entry (because `load_text` was called
during cycling). After RSG-2, the buffer holds only the query. Acceptance
must now materialise the full entry into real text.

### Fix

In `_exit_rev_mode(accept: bool = True)`:

1. Capture the match before clearing rev state:
   ```python
   match_idx = getattr(self, "_rev_match_idx", -1)
   hist = getattr(self, "_history", [])
   accepted_entry: str | None = None
   if accept and 0 <= match_idx < len(hist):
       accepted_entry = hist[match_idx]
   ```
2. Clear rev state (`_rev_mode = False`, `_rev_query = ""`,
   `_rev_match_idx = -1`, `_rev_total_matches = 0`, `remove_class(--rev-search)`).
3. **New:** clear ghost:
   ```python
   self.suggestion_prefix = ""
   _apply_assist(self, AssistKind.NONE)  # clears self.suggestion AND syncs status_ghost_suggestion
   ```
   Do **not** assign `self.suggestion = ""` directly — that bypasses
   the `status_ghost_suggestion` update in `_resolve_assist`
   (`widget.py:443-448`).
4. Apply the accepted entry or restore:
   - If `accept=True` and `accepted_entry is not None`:
     `self._history_loading = True; self.load_text(accepted_entry);
      self.cursor_pos = len(accepted_entry); self._history_loading = False`.
     `self._history_idx = match_idx`.
   - If `accept=True` and `accepted_entry is None` (CMP-2 path, no match
     ever found): restore `self._rev_saved_value`. `self._history_idx = -1`.
   - If `accept=False`: restore `self._rev_saved_value`. `self._history_idx = -1`.
5. The remaining `_refresh_placeholder` and `feedback.cancel` calls are
   unchanged.

`_exit_rev_search` (the `accept=True` wrapper at `:288`) does not change.

### Behavior table

| Trigger | `accept` | match found? | Final buffer |
|---------|----------|--------------|--------------|
| Esc     | True     | yes          | full matched entry |
| Esc     | True     | no           | `_rev_saved_value` (original query) |
| Ctrl+G  | False    | (any)        | `_rev_saved_value` |
| Enter   | True     | yes          | full matched entry, then submit handler runs on the materialised text |
| Enter   | True     | no           | `_rev_saved_value`, then submit handler |

### Tests (5)

- `test_esc_accept_materialises_entry` — in rev-mode with match `"git commit -m foo"`
  (query `"commit"`), call `_exit_rev_mode(True)`. `widget.text == "git commit -m foo"`,
  `cursor_pos == len(entry)`, `suggestion_prefix == ""`, `suggestion == ""`.
- `test_ctrl_g_restores_query` — enter rev-mode with `"commit"`, cycle to
  match, `_exit_rev_mode(False)`. `widget.text == "commit"` (the original
  saved value).
- `test_esc_no_match_restores_query` — query `"zzzzz"`, no match,
  `_exit_rev_mode(True)`. `widget.text == "zzzzz"`.
- `test_enter_submits_materialised_entry` — bind a submit handler, enter
  rev-mode with match, press Enter. Submit handler sees the materialised
  full entry as its text payload (not the query).
- `test_history_idx_advances_to_match` — after Esc-accept of match at
  `_history[3]`, `widget._history_idx == 3` so subsequent ↑ continues from
  that point.

---

## RSG-5 — Placeholder + legend during rev-search

### Problem

`docs/composer-concept.md:147` (REV_SEARCH MODE row) declares the
placeholder source `reverse-i-search: <query>_` and the legend
`rev-search  ·  ↑↓=cycle  ·  Esc=accept  ·  Ctrl+G=abort`. Both are
**placeholder-style** strings shown only when the buffer is empty (TextArea
hides placeholder when text is non-empty). After RSG-2 the buffer is no
longer empty (it holds the query), so the placeholder never paints in
rev-mode. The user loses the count-of-matches hint (`_rev_total_matches`).

Additionally, the existing flash `"Ctrl+G abort · Esc accept · ↑↓ cycle"`
(`_history.py:253`) only fires on entry, not on re-flash after cycling.

### Fix

1. Move the count of matches and "no match" state into a **flash hint** so it
   is visible regardless of buffer content:
   - On every match transition (in `_rev_apply_match`), wrap flash calls in the
     same try/except pattern used elsewhere in `_history.py` (see line 258):
     ```python
     try:
         from hermes_cli.tui.services import feedback as _fb
         self.app.feedback.flash(  # type: ignore[attr-defined]
             "hint-bar",
             f"rev-search: {ordinal}/{total} matches",
             duration=9999,
             priority=_fb.NORMAL,
             key=_fb.HINT_KEY_REV_SEARCH_STATUS,
         )
     except Exception:  # il-ex-1-exempt: feedback absent during startup/test teardown, intentional_fire_and_forget
         pass
     ```
   - **`ordinal` is the rank of the current match among matches, 1-indexed
     newest→oldest** (newest match = 1, oldest = `total`). `_rev_match_idx` is
     an absolute index into `_history`, NOT the ordinal — using it directly
     yields values like `5/3` when history is larger than match count. Compute
     ordinal lazily in `_rev_apply_match` as:

     ```python
     # match_positions: ascending list of absolute indices where query matches
     match_positions = [i for i, e in enumerate(self._history) if self._rev_query in e]
     total = len(match_positions)
     try:
         # 1-indexed, newest first: newest is match_positions[-1] → ordinal 1
         zero_based_from_oldest = match_positions.index(self._rev_match_idx)
         ordinal = total - zero_based_from_oldest
     except ValueError:
         # _rev_match_idx not in match list (defensive — shouldn't happen)
         ordinal = 0
     ```

     Cache `match_positions` on `self._rev_match_positions: list[int]` so the
     ↑/↓ cycle handlers can reuse it without recomputing. Invalidate on every
     query mutation (RSG-2 step 5) by recomputing inside `_rev_apply_match`.
   - On no-match (cycle hits end or query has no matches): same try/except
     pattern, flash text `"rev-search: no match"` with
     `key=_fb.HINT_KEY_REV_SEARCH_STATUS`, `duration=9999`,
     `priority=_fb.NORMAL`.
   - The existing entry-time legend flash
     (`"Ctrl+G abort · Esc accept · ↑↓ cycle"` with key
     `HINT_KEY_REV_SEARCH`) is preserved on a *different* key
     so the two coexist (legend pinned on one slot, status on another).
2. Add new constant `HINT_KEY_REV_SEARCH_STATUS` in
   `hermes_cli/tui/services/feedback.py` alongside `HINT_KEY_REV_SEARCH`.
3. `_exit_rev_mode` cancels both keys
   (`HINT_KEY_REV_SEARCH`, `HINT_KEY_REV_SEARCH_STATUS`).
4. Placeholder change: drop the `reverse-i-search: <query>_` placeholder from
   `_refresh_placeholder` — it is dead code after RSG-2 because the buffer is
   never empty in rev-mode (query is at least the entry value). Replace with
   `self._idle_placeholder` (which is masked by text anyway). Update
   `docs/composer-concept.md:147` placeholder cell accordingly (RSG-7).

### Tests (4)

- `test_match_count_hint_updates_on_cycle` — enter rev-mode with 3 matches.
  Mock `app.feedback.flash`. Assert flashes with `"1/3"` (newest), then ↑ →
  `"2/3"`, then ↑ → `"3/3"` (oldest).
- `test_match_ordinal_not_absolute_history_index` — history size 100, 3
  matches at absolute indices `[0, 2, 4]`. Enter rev-mode → flash text is
  `"1/3"` (NOT `"5/3"`). Regression guard against using
  `_rev_match_idx + 1` directly.
- `test_no_match_hint` — query with zero matches → flash `"rev-search: no match"`
  with `HINT_KEY_REV_SEARCH_STATUS`.
- `test_match_positions_invalidated_on_query_edit` — enter rev-mode with
  query `"foo"` (matches at [0,4,9]). Edit query to `"foox"` (matches at
  [9] only). `_rev_match_positions` is rebuilt; flash shows `"1/1"`.

---

## RSG-6 — Key bindings

### Problem

Two existing key handlers need disambiguation in rev-mode:

- **→ (right arrow):** in NORMAL with suffix-only ghost, → at end of text
  accepts the suggestion (`_autocomplete.py:300`,
  `_AutocompleteMixin.action_cursor_right`). In rev-mode with two-sided
  ghost, → at the end of the query should accept the *full match* (prefix +
  query + suffix), i.e. equivalent to Esc. The current implementation only
  appends `self.suggestion` (no prefix concept), so it would yield
  `query + suffix` and drop the prefix → wrong.
- **Tab:** same risk — current handler at `_autocomplete.py:231` accepts the
  ghost suggestion.

### Fix

In `_autocomplete.py::action_cursor_right`:

```python
if not select and self.suggestion and self._cursor_at_end():
    if getattr(self, "_rev_mode", False):
        # RSG-6: in rev-mode → accepts the whole match, not just the suffix.
        self._exit_rev_mode(accept=True)
        return
    self.insert(self.suggestion)
    return
```

In the Tab handler (`_autocomplete.py:231` area), apply the same `_rev_mode`
short-circuit before the existing `insert(self.suggestion)` path.

For ← (left arrow): no special handling — cursor moves inside the typed
query as usual. Once the cursor is not at end of query, → resumes normal
cursor-move semantics (we only intercept when `_cursor_at_end()` and
`suggestion`).

### Tests (4)

- `test_right_arrow_in_revmode_accepts_full_match` — in rev-mode with
  prefix=`"git "`, query=`"commit"`, suffix=`" -m foo"`, cursor at end of
  query. Press →. `widget.text == "git commit -m foo"`, `_rev_mode == False`.
- `test_right_arrow_in_revmode_no_suggestion_is_noop` — `suggestion == ""`
  and `suggestion_prefix == ""` (no match), → at end → no `_exit_rev_mode`
  call.
- `test_tab_in_revmode_accepts_full_match` — same as right-arrow case but
  with Tab.
- `test_left_arrow_in_revmode_moves_cursor` — cursor at end of query, ←
  moves cursor to `len(query)-1`, no exit from rev-mode.

---

## RSG-7 — Concept doc + skill changelog updates

### Problem

The composer-concept doc and `tui-development` skill must reflect the new
bidirectional ghost surface so future audits use the right vocabulary.

### Fix

1. `docs/composer-concept.md`:
   - **MODE table row `REV_SEARCH` (line ~147):**
     - Placeholder source: change `reverse-i-search: <query>_` → `_idle_placeholder` (per RSG-5).
     - Notes: change `Ghost cleared; overlay disabled; saves draft to _rev_saved_value` → `Bidirectional ghost reflects matched entry; overlay disabled; saves draft to _rev_saved_value`.
   - **ASSIST table (line ~204):** add a new row `GHOST_BIDIR` as a distinct
     ASSIST value (not a sub-mode of `GHOST` — it requires a separate row
     because its source state and rendering path differ):
     - Surface: `prefix + real text + suffix, all in TextArea`.
     - Source state: `self.suggestion_prefix non-empty OR (self.suggestion non-empty AND _rev_mode)`.
     - Mutually exclusive with OVERLAY, PICKER.
   - **GHOST eligibility rules block (~line 212):** add bullet 5: *"In MODE=REV_SEARCH, both `suggestion_prefix` and `suggestion` are computed from the matched history entry around the typed query."*
   - **Mocks section (line ~114, REV_SEARCH block):** replace the `dif_`
     placeholder mock with a bidir mock:
     ```
     REV_SEARCH · NATURAL · GHOST_BIDIR        (Ctrl+R recall)
     ┌─────────────────────────────────────────────────────────────┐
     │ ⟲ git commit -m foo                                         │
     │   └─prefix─┘└─query─┘└─suffix─┘                             │
     └─────────────────────────────────────────────────────────────┘
       rev-search · ↑↓=cycle · Esc=accept · Ctrl+G=abort · 1/3 matches  ← legend + status
     ```

2. `~/.claude/skills/tui-development/SKILL.md`: append changelog entry dated
   2026-05-17:
   - New API: `HermesInput.suggestion_prefix` (Reactive[str]), parallel to
     `TextArea.suggestion`.
   - Gotcha: `render_line` override only kicks in when `suggestion_prefix`
     is non-empty OR MODE=REV_SEARCH; otherwise delegates to native to keep
     suffix-only ghost on the cached fast path.
   - Gotcha: cursor screen offset must be shifted by prefix length —
     document the formula.
   - Gotcha: typed-query is constrained to single-line in rev-mode; paste of
     multi-line text exits rev-mode.

3. `~/.claude/projects/-home-xush--hermes-hermes-agent/memory/`:
   - Add `project_rev_search_inline_ghost.md` after merge with one-liner
     pointer in `MEMORY.md`. Mark DONE.

### Tests (0)

Doc and changelog edits — verified by reviewer at PR time, not by pytest.

---

## RSG-8 — Disabled-state guard on Ctrl+R

### Problem

`HermesInput.BINDINGS` at `hermes_cli/tui/input/widget.py:107` registers
`Binding("ctrl+r", "rev_search", "History", show=False)` with no `disabled`
gate. While the composer is locked (`disabled=True`, MODE=`LOCKED` per
composer-concept priority table), pressing Ctrl+R still invokes
`action_rev_search`, sets `_rev_mode=True`, and fires the persistent entry
flash. `_refresh_placeholder` then displays the LOCKED text (because LOCKED
> REV_SEARCH in the priority order at `widget.py:300`), so the rev-search
mode is invisible to the user — but it lingers. When the lock lifts, the
composer is suddenly in rev-mode with stale state.

### Fix

Early-return at the top of `action_rev_search` in
`hermes_cli/tui/input/_history.py:234`:

```python
def action_rev_search(self) -> None:
    if getattr(self, "disabled", False):
        return
    current = getattr(self, "text", "")
    if not self._rev_mode:
        ...
```

The guard goes on the *entry* point only. `action_abort_rev_search`
(`widget.py:1136`) already guards on `if not self._rev_mode: return` and is
intentionally permissive — leave it alone, so a stray `_rev_mode=True` from
any other path can still be aborted with Ctrl+G.

### Behavior table

| Pre-state | Action | Result |
|---|---|---|
| `disabled=False`, `_rev_mode=False` | Ctrl+R | Normal entry (per RSG-2) |
| `disabled=True`, `_rev_mode=False` | Ctrl+R | No-op; `_rev_mode` stays False; `_draft_stash`, `suggestion_prefix`, `suggestion` untouched |
| `disabled=True`, `_rev_mode=True` (defensive) | Ctrl+G | `action_abort_rev_search` still runs and cleans up |

### Tests (2)

- `test_ctrl_r_noop_while_disabled` — `disabled=True` + Ctrl+R → `_rev_mode`
  stays False, `_draft_stash` untouched, no flash fired.
- `test_ctrl_r_works_after_disabled_lifts` — `disabled=True` then `disabled=False`,
  Ctrl+R → normal entry. Confirms the guard is not sticky.

---

## RSG-9 — Document Esc accept semantics inline

### Problem

`widget.py:671-693` handles Esc with a priority chain (error_state →
rev_mode → completion overlay → app modal). The rev branch (line 676-678)
calls `_exit_rev_search`, which delegates to `_exit_rev_mode(accept=True)`.
No comment near the branch explains why Esc is **accept** while Ctrl+G is
**abort** — readers chasing the asymmetry have to walk through
`_exit_rev_mode` and the persistent hint text to reconstruct the
distinction.

### Fix

Inline two-line comment at the rev branch of the Esc handler in
`widget.py`:

```python
if self._rev_mode:
    # Esc = ACCEPT (mirrors persistent hint "Esc accept · Ctrl+G abort").
    # On no-match, _exit_rev_mode restores the pre-search draft (CMP-2 path).
    self._exit_rev_search()
    return
```

Pure documentation; no behavioural change. Not tested at the pytest level
(reviewer-asserted at PR time).

### Tests (0)

---

## Invariant gates (in `tests/tui/test_invariants.py`)

Add one gate:

1. `test_rev_search_does_not_call_load_text` — AST sweep of
   `hermes_cli/tui/input/_history.py`: assert that within `action_rev_search`,
   `_rev_search_find`, and `_rev_apply_match`, `self.load_text(...)` is
   **not** called. (Prevents regression to pre-RSG-2 behaviour.)

(The render-line delegation check is covered by
`TestRsg1RenderLine::test_render_line_no_prefix_delegates` in the main test
file; it requires a mounted widget and is unsuitable for the AST invariant
suite.)

---

## Implementation order

1. **RSG-1** first — landing the renderer + new `suggestion_prefix` reactive
   without changing rev-search behaviour. Verify with tests 1-8 that
   suffix-only NORMAL ghost still works unchanged (regression budget).
2. **RSG-2** second — rewrite rev-search internals to feed the renderer.
   Tests 9-15.
3. **RSG-3** third — cycling. Tests 16-19.
4. **RSG-4** fourth — acceptance. Tests 20-24.
5. **RSG-5** fifth — flash-based status (with ordinal fix). Tests 25-28.
6. **RSG-6** sixth — key handler short-circuits. Tests 29-32.
7. **RSG-8** seventh — disabled guard. Tests 33-34. Can land standalone
   ahead of the full RSG arc if needed; it is independent of the renderer
   and state changes.
8. **RSG-9** eighth — Esc docstring. Bundle with any pass.
9. **RSG-7** last — concept doc + skill changelog + memory pointer.

Each step is independently mergeable up to RSG-3: after RSG-1+2, rev-search
already works (acceptance just falls back to existing `_exit_rev_mode` which
sees the *query* as `text` and treats it as the accepted value — this is
wrong but recoverable; RSG-4 closes the gap). For safety, RSG-1 through
RSG-4 should land in one PR.

---

## Test file layout

```python
# tests/tui/test_rev_search_inline_ghost.py

class TestRsg1RenderLine: ...        # 8 tests  (RSG-1)
class TestRsg2RewriteBuffer: ...     # 7 tests  (RSG-2)
class TestRsg3Cycling: ...           # 4 tests  (RSG-3)
class TestRsg4Acceptance: ...        # 5 tests  (RSG-4)
class TestRsg5StatusHint: ...        # 4 tests  (RSG-5)
class TestRsg6KeyBindings: ...       # 4 tests  (RSG-6)
class TestRsg8DisabledGuard: ...     # 2 tests  (RSG-8)
# Plus 1 invariant gate in tests/tui/test_invariants.py
# RSG-9 is docs-only, no pytest coverage
# Total: 34 + 1 = 35 tests
```

Tests use a `_FakeHermesInput` stub built on `types.SimpleNamespace` for
ghost-state assertions; `render_line` tests need a partially-mounted
TextArea (uses `App.run_test()` pilot for the render-cache invalidation
case). `_exit_rev_mode` and key-handler tests mock `app.feedback` and
`load_text`.

---

## Out of scope

- Multi-line *typed query* in rev-mode (refused at entry; RSG-2 step 1).
- Fuzzy match within rev-search (still substring — current behaviour).
- Highlighting the query *within* the rendered match (no `text-area--match`
  component style today; just dim/real contrast).
- Status bar surface for rev-search count (we use the hint-bar flash).
- Persisting rev-search across sessions.
