# Spec DA-F — Composer/input correctness (single-source predicates)

Status: **IMPLEMENTED**
Owner: input layer / services
Audit issues: H11, H12, H13, H14, H15, M10, M11, M12

## Problem

Composer correctness defects clustered around three patterns:

1. **Two-source predicates for the same axis.**
   - Slash detection: `_autocomplete.py:48-65` re-implements the same
     `^/([\w-]*)$` regex as `_constants.py:14`; routes through `self.value`
     independently of `completion_context.detect_context`. Both use the full
     value, so they agree today — but they diverge silently if one regex is
     updated.
   - Bash detection: `widget.py:892` `_re.match(r"!\w", self.text)` evaluates the
     **whole textarea**; `detect_context` uses `value[:cursor]`. On a multi-line
     draft with `!` on line 0 and cursor on line 1, the CSS `--bash-mode` class
     and the completion context disagree.
   - Result: KIND can disagree with itself in multi-line drafts.

2. **Codepoint vs grapheme.** `cursor_pos` (`widget.py:553-577`), history dedup,
   `try_auto_title` truncation (`services/commands.py:818-821`) — slice by Python
   codepoint, mis-splice on compound emoji.

3. **Event-loop I/O.** `_history.py:114-160` rewrites the full history file on
   every submit (5 000-entry cap × multi-line entries → noticeable stall on slow
   filesystems). Middle-click paste (`widget.py:236-258`) shells `xclip`/
   `wl-paste` on the UI thread; current `_OverlayTokenGuard` drops stale results
   but does not prevent concurrent subprocesses. Slash command parsing
   (`services/commands.py:62-244`) uses plain `split(None, 1)` — no shell-style
   quoting; quoted args like `"a b c"` are not split correctly.

4. **`super()._on_key` bypass.** Most early-return paths in `widget.py` correctly
   call `event.prevent_default()` before returning, preserving the chain. A few
   paths (lines 672, 797, 815) call both `event.stop()` and `prevent_default()`,
   which is redundant but harmless; the chain is called at line 802 in the normal
   path. No structural bypass exists today, but the redundant `stop()` calls
   should be removed to keep the intent clear.

5. **`_working_directory()` per-keystroke** (`_path_completion.py:142-152`) —
   called on every path-completion invocation with no per-search caching.

## Acceptance criteria

1. **Single source of truth for MODE/KIND detection.**
   - Delete the inline regex re-implementation in `_autocomplete.py:48-65`; route
     through `completion_context.detect_context` exclusively.
   - Bash mode CSS class (`--bash-mode`) set at `widget.py:892` must use
     `value[:cursor_position]` (not the full `self.text`) to match what
     `detect_context` sees.
2. **Grapheme awareness.** `hermes_cli/tui/widgets/_grapheme.py` currently exports
   only `suffix_grapheme_count`. Extend it with: `grapheme_len(s) -> int`,
   `grapheme_slice(s, start, end) -> str`, `grapheme_truncate(s, n, suffix) -> str`.
   Migrate these four call sites to the new API:
   - `cursor_pos` property (`input/widget.py:553-577`)
   - `try_auto_title` truncation (`services/commands.py:818-821`)
   - history dedup `len()` comparison on raw history values (`input/_history.py`)
   - path-completion completed-segment splice (`input/_path_completion.py:201`
     `insert_prefix` call — the site that re-inserts the accepted segment)
   Ghost-text accept (`_autocomplete.py`) delegates to Textual's `TextArea.insert`
   and is exempt from this migration.
3. **History persistence off the event loop.** Move file rewrite to a worker
   thread via `app.run_worker(..., thread=True, group="history-save",
   exclusive=True)`; coalesce rapid submits to at most 1 write/sec.
4. **Middle-click paste guard.** Replace `_OverlayTokenGuard` with a simple
   `_paste_in_flight: bool` lock; the second click while a subprocess is pending
   is silently dropped (not re-shelled). Simpler and easier to reason about than
   the token approach.
5. **Slash command parser in TUI.** Create `hermes_cli/tui/services/_slash_parse.py`
   with a `parse_slash_command(raw: str) -> tuple[str, list[str]]` helper that
   uses `shlex.split` internally; `/` alone returns `("", [])` and logs a
   `_log.warning`. Update `services/commands.py` to use this helper.
   `tui_gateway/slash_worker.py` is a separate subprocess worker and is out of
   scope for this unification.
6. **`super()._on_key` chain clean-up.** Remove redundant `event.stop()` calls on
   lines 672, 796, 816 that pair with `event.prevent_default()` (stop() is
   unnecessary when prevent_default() already halts propagation). No structural
   change to the chain call at line 802.
7. **`_working_directory` cached per search token.** Cache the result as a
   per-instance `_cached_wd: str | None` that is invalidated when
   `cursor_position` changes or the path fragment prefix changes. Cache computed
   once per search invocation, not per keystroke.
8. New invariant gate `test_invariants.py::test_predicate_single_source`:
   AST sweep of `hermes_cli/tui/input/` flags any inline `re.compile` or
   `re.match`/`re.search` call whose pattern string matches `^/[\w-]` or `^!\w`,
   **excluding** `input/_constants.py` (the canonical definition file) and
   `completion_context.py`. Test files are excluded from the sweep.
9. New invariant gate `test_invariants.py::test_grapheme_aware_slicing`:
   AST sweep of the four migrated call sites (criterion #2 list) confirms they
   call `grapheme_len`, `grapheme_slice`, or `grapheme_truncate` rather than bare
   `len()` or `[:N]` slice. Scope is the four specific sites, not all of `input/`.

## Test plan

- Multi-line draft: `!ls\nsome text` with cursor on line 1 → `--bash-mode` class
  is NOT set; `detect_context` also returns non-bash kind.
- Compound emoji (👨‍💻) at cursor → `cursor_pos`, `try_auto_title` truncation both
  operate in grapheme units (verified by inserting a 2-codepoint emoji and
  checking reported length = 1 grapheme).
- Submit 100 entries rapidly → history worker is scheduled; event loop is not
  blocked > 30ms (measure via `call_later` timestamp delta).
- Double middle-click within 50ms → exactly one subprocess spawned.
- `/title "a b c"` → parses to command `title`, args `["a b c"]` (shlex split).
- `/` alone → `_log.warning` emitted; no crash.
- Redundant `event.stop()` removed: confirm `prevent_default()` is the only
  call before return on the three cleaned-up paths.
