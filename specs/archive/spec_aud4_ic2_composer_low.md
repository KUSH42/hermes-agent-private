# Composer + Input — AUD4-IC2 Spec (LOW)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** L-CMP-1..28 (from `audit_2026_05_18_v2/partial_input_composer.md`)
**Test file:** `tests/tui/test_aud4_ic2_fixes.py`
**Estimated tests:** ~28
**Canonical doc:** `docs/composer-concept.md` v1.5

---

## Summary

Close 28 LOW composer items: micro-perf, dead defensive code, log-message
clarity, doc-only drift, DRY extractions, and one path-resolution
correctness item (HERMES_HOME `~`-expansion). No behaviour-visible
changes except L-CMP-12 (cache-key collision fix), L-CMP-19 (stale ghost
cache), L-CMP-26 (HERMES_HOME expansion), and L-CMP-27 (slash exact-match
case folding).

---

## L-CMP-1 — Redundant reactive read after write in `update_suggestion`

### Problem

`hermes_cli/tui/input/_history.py:622-625`

```python
self._rev_query = self.text
if "\n" in self._rev_query:
```

Reads the reactive immediately after writing it from `self.text` —
indirection without value.

### Fix

```python
self._rev_query = self.text
if "\n" in self.text:
```

### Tests (1)

- `test_rev_query_newline_check_uses_text` — single hygiene test; no
  behaviour change.

---

## L-CMP-2 — `_NO_MATCH_PREFIX` and `_EMPTY_REASON_TEXT[""]` duplicate literal

### Problem

`hermes_cli/tui/completion_list.py:59,77`

Two declarations of `"  no results"`. Drift risk.

### Fix

```python
_NO_MATCH_PREFIX = "  no results"
_EMPTY_REASON_TEXT = {"": _NO_MATCH_PREFIX, ...}
```

### Tests (1)

- `test_no_match_prefix_single_source` — assert
  `_EMPTY_REASON_TEXT[""] is _NO_MATCH_PREFIX`.

---

## L-CMP-3 — `_iwalk` does not track visited inodes; vulnerable to non-symlink hardlink loops

### Problem

`hermes_cli/tui/path_search.py:194-229`

Entry-level symlink check is present but the walker has no inode-set
to detect hardlink-loop cycles. Rare but pathological.

### Fix

```python
def _iwalk(root, ignore, ...):
    visited: set[tuple[int, int]] = set()
    stack = [root]
    while stack:
        dirpath = stack.pop()
        try:
            st = os.stat(dirpath, follow_symlinks=False)
        except OSError:  # il-ex-1-exempt: stat failure on transient or permission-denied dir; skip
            continue
        key = (st.st_dev, st.st_ino)
        if key in visited:
            continue
        visited.add(key)
        ...
```

### Tests (1)

- `test_iwalk_skips_visited_inode` — construct fake inode by patching
  `os.stat`; assert second-visit dir is skipped.

---

## L-CMP-4 — `_rev_search_count_matches` duplicates work done by `_rev_match_positions`

### Problem

`hermes_cli/tui/input/_history.py:497-501,515-521`

Two passes over `self._history`: one to count, one for positions.

### Fix

Drop `_rev_search_count_matches`; derive total from
`len(_rev_match_positions)`:

```python
self._rev_match_positions = [i for i, e in enumerate(self._history) if query in e]
self._rev_total_matches = len(self._rev_match_positions)
```

### Tests (1)

- `test_rev_total_derived_from_positions` — query matches 3 entries;
  assert `_rev_total_matches == len(_rev_match_positions) == 3`.

---

## L-CMP-5 — `_history` worker `_apply` overwrites concurrent in-memory save

### Problem

`hermes_cli/tui/input/_history.py:121-125`

`_apply` sets `_self._history = loaded`. If the user saved between
schedule and apply, the save's appended entry is wiped.

### Fix

Gate the entire save path against `_history_loading=True` — queue
saves until load completes, OR merge in `_apply`:

```python
def _apply(loaded: list[str]) -> None:
    pending = [e for e in _self._history if e not in loaded]
    _self._history = (loaded + pending)[-_MAX_HISTORY:]
    # H-CMP-2: update _history_last_lines per derived field from _history
    _self._history_loading = False
```

(Note: `_history_last_lines` cache also requires updating per H-CMP-2 —
field init done together.)

### Tests (1)

- `test_apply_preserves_concurrent_saves` — pre-populate `_history`
  with `["pending"]`; invoke `_apply(["old1", "old2"])`; assert final
  history is `["old1", "old2", "pending"]`.

---

## L-CMP-6 — `_BASH_PREFIX_RE` evaluated twice per keystroke

Superseded by M-CMP-1 (single canonical compute in `_compute_mode`).
**Drop** — no separate fix needed. Note in commit message.

---

## L-CMP-7 — Dead defensive `getattr` for `_resolve_assist`

### Problem

`hermes_cli/tui/input/widget.py:339-343`

`getattr(self, "_resolve_assist", None)` — method always present.

### Fix

```python
def _clear_assist_for_drop(self) -> None:
    """CMO3-5: clear ghost / overlay state before a drop wipes input text."""
    self._resolve_assist(AssistKind.NONE)
```

### Tests (1)

- `test_clear_assist_for_drop_calls_resolver` — spy; assert called once
  with `AssistKind.NONE`.

---

## L-CMP-8 — Unconditional `_cancel_dym_timer` per keystroke

### Problem

`hermes_cli/tui/input/widget.py:985`

`_cancel_dym_timer` called every keystroke; usually a no-op.

### Fix

```python
if self._dym_timer is not None:
    self._cancel_dym_timer()
```

### Tests (1)

- `test_cancel_dym_timer_skipped_when_none` — patch
  `_cancel_dym_timer` with counter; `_dym_timer = None`; trigger
  keystroke; assert counter unchanged.

---

## L-CMP-9 — `_suppress_autocomplete_once` not cleared on `action_history_prev` early return

### Problem

`hermes_cli/tui/input/widget.py:1024-1037`

The `_history_idx > 0` branch returns at line 1036 without clearing
the suppression flag. Next keystroke still skips autocomplete.

### Fix

Scope the suppression flag to the branch that loads history:

```python
def action_history_prev(self) -> None:
    if self.disabled or not self._history:
        return
    if self._history_idx > 0:
        self._history_idx -= 1
        # NOTE: do NOT set _suppress_autocomplete_once here — no value-write happens
        ...
        return
    # only here, where we synthetically write self.value, suppress autocomplete
    self._suppress_autocomplete_once = True
    ...
```

### Tests (1)

- `test_history_prev_no_suppress_on_idx_advance` — set
  `_history_idx > 0`; call action; assert
  `_suppress_autocomplete_once is False`.

---

## L-CMP-10 — `ContextMenu.dismiss_overlay` skips token bump when not yet visible

### Problem

`hermes_cli/tui/context_menu.py:328-332`

Early return at line 328 if `not has_class("--visible")` — but a still-
in-progress `show()` coroutine can later mount the menu. Same race as
M-CMP-13 from a different angle.

### Fix

```python
def dismiss_overlay(self) -> None:
    self._show_token += 1  # L-CMP-10: bump unconditionally so in-flight show() coroutines abort
    if not self.has_class("--visible"):
        return
    self.remove_class("--visible")
    ...
```

### Tests (1)

- `test_dismiss_overlay_bumps_token_before_visibility_check` — track
  token writes; call `dismiss_overlay` on hidden menu; assert token
  incremented.

---

## L-CMP-11 — `fuzzy_rank` empty-query sort is codepoint-blind for non-ASCII

### Problem

`hermes_cli/tui/fuzzy.py:43-45`

`nsmallest(limit, items, key=lambda c: c.display)` sorts by codepoint,
not locale.

### Fix

```python
import locale
...
key=lambda c: locale.strxfrm(c.display)
```

### Tests (1)

- `test_fuzzy_rank_locale_sort` — items `["ä", "z", "a"]`; assert
  return order respects locale (under `en_US.UTF-8`: a, ä, z).

---

## L-CMP-12 — `_path_completion._working_directory` cache key collides on `:` in fragment

### Problem

`hermes_cli/tui/input/_path_completion.py:153`

```python
self._cached_wd_key = f"{cursor}:{fragment}"
```

Windows-style paths (`C:/foo`) collide.

### Fix

```python
self._cached_wd_key = (cursor, fragment)
```

### Tests (1)

- `test_wd_cache_key_tuple` — call with cursor=5,
  fragment=`"C:/foo"`; second call with cursor=5,
  fragment=`"C:" + "/foo"` (different string concatenation) but same
  effective key; assert cache hit only when both components match.

---

## L-CMP-13 — `_iwalk` `ignore` annotation mismatch

### Problem

`hermes_cli/tui/path_search.py:195`

Declared `set[str]`, call site passes `frozenset`. Typing-only.

### Fix

```python
from typing import Collection
def _iwalk(root: str, ignore: Collection[str], ...):
```

### Tests (1)

- `test_iwalk_accepts_frozenset` — pass frozenset; assert no
  TypeError.

---

## L-CMP-14 — `il-glyph-exempt` comments propagated to lines with no glyph literal

### Problem

`widget.py:182,322,365,402,1118` and `completion_overlay.py:1` carry
`il-glyph-exempt` comments without a corresponding non-ASCII literal.
Comment noise; gate sweep treats them as evidence of intent.

### Fix

Sweep with a small script and remove the comment where no non-ASCII
char appears on the line. Add an invariant gate:

```python
# tests/tui/test_invariants.py
def test_il_glyph_exempt_requires_glyph_literal():
    for path in CONCEPT_OWNER_PATHS:
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            if "il-glyph-exempt" in line:
                # line must contain at least one non-ASCII char in a string literal
                assert any(ord(c) > 127 for c in line), f"{path}:{lineno} stale il-glyph-exempt"
```

### Tests (1)

- `test_il_glyph_exempt_invariant` — runs the gate above; asserts
  all owner-path files pass.

---

## L-CMP-15 — `_handle_paste_result` does not `_sync_height_to_content` post-insert

### Problem

`hermes_cli/tui/input/widget.py:323-337`

`insert_text` triggers `on_text_area_changed` which calls
`_sync_height_to_content` — but the sanitize branch can short-circuit
before reaching it.

### Fix

```python
# widget.py: end of _handle_paste_result, after self.insert_text(out)
self.insert_text(out)
self._sync_height_to_content()  # L-CMP-15: ensure height tracks pasted multi-line text
self._paste_in_flight = False
```

### Tests (1)

- `test_paste_result_syncs_height` — patch
  `_sync_height_to_content` with counter; invoke
  `_handle_paste_result("a\nb\nc")`; assert counter >= 1.

---

## L-CMP-16 — `on_focus` swallows `AttributeError` silently with unrecognized keyword

### Problem

`hermes_cli/tui/input/widget.py:132-133`

```python
except AttributeError:  # il-ex-1-exempt: swallow
    pass  # pre-mount — no app yet, nothing to redirect to
```

Current comment uses `il-ex-1-exempt: swallow` but "swallow" is not a
recognized vocabulary keyword per IL-8 rules. No logging; a real
typo-induced `AttributeError` would be invisible.

### Fix

```python
except AttributeError:
    _log.debug("on_focus pre-mount; app not yet bound", exc_info=True)
```

### Tests (1)

- `test_on_focus_pre_mount_logs_debug` — patch `_log.debug`; trigger
  pre-mount focus; assert debug call with `exc_info=True`.

---

## L-CMP-17 — `_save_to_history` rollback log lacks identifying detail

### Problem

`hermes_cli/tui/input/_history.py:211`

Log says "history rollback skipped: tail mismatch" without naming the
entry. Hard to diagnose.

### Fix

```python
_log.warning(
    "history rollback skipped: tail mismatch; expected=%r tail=%r history_len=%d",
    _text_cap,
    _self._history[-1] if _self._history else None,
    len(_self._history),
)
```

### Tests (1)

- `test_rollback_log_includes_entry_info` — capture log output;
  trigger tail-mismatch rollback; assert message contains the expected
  entry repr.

---

## L-CMP-18 — Bidir-ghost `render_line` rebuilds `prefix_lines`/`suffix_lines` per row

### Problem

`hermes_cli/tui/input/widget.py:239-284`

Called per visible row by the compositor; up to 3 `.split("\n")` per
render of the same prefix/suffix.

### Fix

Cache split results in `_prefix_lines_cache` / `_suffix_lines_cache`,
invalidate in `watch_suggestion_prefix` (existing) and `watch_suggestion`
(new — see L-CMP-19).

```python
def watch_suggestion_prefix(self, _old, _new) -> None:
    self._line_cache.clear()
    self._prefix_lines_cache = None

def render_line(self, y: int) -> Strip:
    if self._prefix_lines_cache is None:
        self._prefix_lines_cache = self.suggestion_prefix.split("\n")
    prefix_lines = self._prefix_lines_cache
    ...
```

### Tests (1)

- `test_prefix_lines_cache_reused` — patch `str.split` count;
  call `render_line(0)`, `render_line(1)`; assert split called once.

---

## L-CMP-19 — `self.suggestion` has no reactive watcher; ghost cache stale

### Problem

`hermes_cli/tui/input/widget.py:93`

`suggestion: str = ""` is a class-level default, not reactive.
`watch_suggestion_prefix` clears `_line_cache` on prefix changes;
writing `self.suggestion` does not.

### Fix

Promote `suggestion` to `reactive(str)`:

```python
suggestion: reactive[str] = reactive("")

def watch_suggestion(self, _old: str, _new: str) -> None:
    self._line_cache.clear()
    self._suffix_lines_cache = None
```

### Tests (1)

- `test_suggestion_watcher_clears_cache` — set
  `widget.suggestion = "new"`; assert `_line_cache` cleared.

---

## L-CMP-20 — Concept doc drift: §1 closure note references `_completion_overlay_visible()`

### Problem

`docs/composer-concept.md:312`

Drift §1 text uses `assist == AssistKind.OVERLAY` reading; rationale
still mentions `_completion_overlay_visible()`. Doc-only drift.

### Fix

Update the rationale to cite `self.assist == AssistKind.OVERLAY`
exclusively. Concept doc edit only (composer-concept.md is *not* under
the v3.6 freeze — that applies to `concept.md`).

### Tests (1)

- `test_composer_concept_no_completion_overlay_visible_ref` — grep
  `docs/composer-concept.md` §1 closure note; assert
  `_completion_overlay_visible` not mentioned.

---

## L-CMP-21 — Dead `getattr` for `self.assist` in `_compute_mode`

### Problem

`hermes_cli/tui/input/widget.py:1086`

`getattr(self, "assist", AssistKind.NONE)` — reactive always present.

### Fix

```python
assist = self.assist
```

### Tests (1)

- `test_compute_mode_reads_assist_directly` — patch `assist`
  reactive; assert read once; no `getattr` fallback.

---

## L-CMP-22 — `_resolve_assist` has 5 copies of `status_ghost_suggestion` propagation block

### Problem

`hermes_cli/tui/input/widget.py:491-495, 516-520, 527-531, 534-538, 548-552`

Five identical try/except blocks. DRY.

### Fix

Extract helper:

```python
def _propagate_ghost_state(self, has_ghost: bool) -> None:
    try:
        self.app.status_ghost_suggestion = has_ghost
    except Exception as exc:  # il-ex-1-exempt: status surface absent (e.g. headless test); safe to skip
        _log.debug("ghost-state propagation failed: %s", exc, exc_info=True)
```

Replace all 5 sites with `self._propagate_ghost_state(True/False)`.

### Tests (1)

- `test_propagate_ghost_state_helper_called_in_resolve_assist` — spy on
  helper; trigger each of the 5 resolver paths; assert helper called
  with the correct boolean argument from each site.

---

## L-CMP-23 — `_save_to_history` worker reads `self._history` from worker thread

### Problem

`hermes_cli/tui/input/_history.py:174`

`list(_self._history)` runs on the worker thread. GIL makes the read
atomic, but a main-thread mutation in the window between schedule and
snapshot can capture an inconsistent intermediate.

### Fix

Snapshot on main thread at scheduling time (line 224):

```python
_snapshot = list(self._history)  # main thread

def _write_fn() -> None:
    payload = _serialize_history_entries(_snapshot)  # closure capture
    ...
```

Drop the `list(_self._history)` inside `_write_fn`.

### Tests (1)

- `test_snapshot_taken_on_main_thread` — patch `list` to record
  thread; trigger `_save_to_history`; assert the snapshot call ran on
  main thread (use `threading.current_thread().name`).

---

## L-CMP-24 — `on_text_area_changed` file-drop detection runs on unsanitized text

### Problem

`hermes_cli/tui/input/widget.py:937-953` (post M-CMP-11 reorder)

`detect_file_drop_text` runs before `_sanitize_input_text`. CRLF or
control chars may break detection.

### Fix

After M-CMP-11 places file-drop at the top, sanitize the candidate
before detection:

```python
raw_text_for_drop = _sanitize_input_text(self.text).strip()
if detect_file_drop_text(raw_text_for_drop):
    ...
```

### Tests (1)

- `test_file_drop_detection_sanitizes_first` — drop `"path\r\n"`;
  assert detection succeeds (sanitize strips CR).

---

## L-CMP-25 — `fuzzy_rank` does not surface tie count

### Problem

`hermes_cli/tui/fuzzy.py:31-70`

Tied scores sorted alphabetically; UI cannot show "X equally good".

### Fix

UX-only enhancement, low priority. Document the omission in the
function docstring; mark a future TODO if/when the UI surfaces it:

```python
def fuzzy_rank(...):
    """Rank candidates.

    Note: ties are resolved by alphabetical sort on `display`. Tie counts
    are not surfaced. Callers needing "X equally-good matches" must
    rank externally.
    """
```

### Tests (1)

- `test_fuzzy_rank_docstring_documents_tie_handling` — assert
  docstring contains "tie" or "ties".

---

## L-CMP-26 — `_HERMES_HOME` does not expand `~` in environment variable

### Problem

`hermes_cli/tui/input/_constants.py:9-10`

```python
_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
_HISTORY_FILE = _HERMES_HOME / ".hermes_history"
```

`HERMES_HOME=~/.custom` is not expanded — `Path` treats `~` as a
literal directory name. Tilde-prefixed paths need explicit expansion.

### Fix

```python
_HERMES_HOME_RAW = os.environ.get("HERMES_HOME")
if _HERMES_HOME_RAW:
    HERMES_HOME = Path(os.path.expanduser(_HERMES_HOME_RAW))
else:
    HERMES_HOME = Path.home() / ".hermes"
_HISTORY_FILE = HERMES_HOME / "history"
```

### Tests (1)

- `test_hermes_home_expands_tilde` — `monkeypatch.setenv("HERMES_HOME", "~/foo")`;
  reload module; assert resolved path equals
  `Path.home() / "foo"`.

---

## L-CMP-27 — `_on_key` enter-with-overlay path is case-sensitive against normalised slash set

### Problem

`hermes_cli/tui/input/widget.py:727`

```python
is_exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
```

`_slash_commands` is lowercased; `raw` is not. `/Undo` typed by the
user fails the exact-match check.

### Fix

```python
from hermes_cli.tui.input._slash_parse import _normalize_slash_key
is_exact_slash = raw.startswith("/") and _normalize_slash_key(raw) in self._slash_commands
```

### Tests (1)

- `test_slash_exact_match_case_insensitive` —
  `_slash_commands = {"/undo"}`; check `/Undo`; assert
  `is_exact_slash is True`.

---

## L-CMP-28 — Comment "logged above" misleading

### Problem

`hermes_cli/tui/input/widget.py:894-895`

Comment says "drag parse failed — fallback to plain text paste; logged
above" but the `_log.warning` call is inside the except block, not
above.

### Fix

```python
except Exception:  # il-ex-1-exempt: drag parse failed; logged via _log.warning below — fallback to plain text paste
    _log.warning("resolve_dropped_paths failed; treating as plain text paste", exc_info=True)
    resolution = None
```

### Tests (1)

- `test_on_paste_drag_parse_failure_logs` — patch
  `resolve_dropped_paths` to raise; trigger `_on_paste`; assert
  `_log.warning` called with `exc_info=True`.

---

## Already-fixed during HEAD verification

None found — all 28 LOW items reproduce against `fc7975c38`.

---

## Implementation order

1. **L-CMP-26** first — correctness (HERMES_HOME `~` expansion); independent.
2. **L-CMP-12, L-CMP-19, L-CMP-27** — small correctness fixes.
3. **L-CMP-14** — invariant gate addition; verifies the sweep is complete.
4. **L-CMP-1, L-CMP-2, L-CMP-4, L-CMP-7, L-CMP-8, L-CMP-9, L-CMP-21** — dead-code / DRY hygiene.
5. **L-CMP-22** — extract `_propagate_ghost_state` helper.
6. **L-CMP-15, L-CMP-18, L-CMP-24** — render/layout micro-perf.
7. **L-CMP-3, L-CMP-5, L-CMP-10, L-CMP-11, L-CMP-13** — secondary correctness.
8. **L-CMP-16, L-CMP-17, L-CMP-23, L-CMP-25, L-CMP-28** — log/doc clarity.
9. **L-CMP-20** — concept doc drift (composer-concept.md, not the frozen `concept.md`).
10. **L-CMP-6** — already covered by M-CMP-1 in AUD4-IC1; no separate fix.

---

## Test file layout

```python
# tests/tui/test_aud4_ic2_fixes.py

class TestLCMP01RevQueryRead: ...
class TestLCMP02NoMatchSingleSource: ...
class TestLCMP03IwalkVisitedInode: ...
class TestLCMP04RevTotalFromPositions: ...
class TestLCMP05ApplyPreservesSaves: ...
# L-CMP-6 dropped (covered by M-CMP-1 in AUD4-IC1)
class TestLCMP07ClearAssistDirect: ...
class TestLCMP08DymTimerSkip: ...
class TestLCMP09HistoryPrevSuppressScope: ...
class TestLCMP10DismissTokenBump: ...
class TestLCMP11FuzzyLocale: ...
class TestLCMP12WdCacheTupleKey: ...
class TestLCMP13IwalkCollectionType: ...
class TestLCMP14IlGlyphInvariant: ...
class TestLCMP15PasteSyncsHeight: ...
class TestLCMP16OnFocusLogs: ...
class TestLCMP17RollbackLogDetail: ...
class TestLCMP18PrefixLinesCache: ...
class TestLCMP19SuggestionWatcher: ...
class TestLCMP20ConceptDocDrift: ...
class TestLCMP21ComputeModeDirectRead: ...
class TestLCMP22PropagateGhostHelper: ...
class TestLCMP23SnapshotMainThread: ...
class TestLCMP24FileDropSanitize: ...
class TestLCMP25FuzzyDocstring: ...
class TestLCMP26HermesHomeExpand: ...
class TestLCMP27SlashCaseInsensitive: ...
class TestLCMP28PasteCommentClarity: ...
# Total: 27 tests (28 items minus L-CMP-6 dropped)
```

All tests use targeted mocks. No full app runs.

---

## Exception handling per project rules

New `except` blocks (L-CMP-3, L-CMP-16, L-CMP-22, L-CMP-28) all carry
`il-ex-1-exempt:` with a known vocabulary keyword
(`safe to skip`, `fallback`, `pre-mount`) OR call `_log.debug/warning`
with `exc_info=True`. No `except Exception: pass` introduced.
