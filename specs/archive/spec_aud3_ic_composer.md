# Composer + Input — AUD3-IC Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-IC-1..3, M-IC-1..12, L-IC-1..10 (see `aud3_composer.md`)
**Test file:** `tests/tui/test_aud3_ic_fixes.py`
**Estimated tests:** ~28

---

## Summary

Close 25 composer issues. Three HIGHs: clear `_paste_source` after every
clipboard paste path (H-IC-1), guard `_save_to_history` rollback against
stale cancelled workers via a generation counter (H-IC-2), and unify
grapheme/codepoint handling in `cursor_pos` getter (H-IC-3). MED/LOW cover
the same grapheme-leak elsewhere, completion-list rebuild perf, worker-shutdown
races, and eight hygiene items plus two documentation-only fixes.

---

## H-IC-1 — `_paste_source` never reset after `_on_paste`

### Problem

`hermes_cli/tui/input/widget.py:874-897`

`_on_paste` sets `self._paste_source = "clipboard"` at line 877 and
`self._paste_in_flight = False` at line 878 (cancels any in-flight
middle-click). It never clears `_paste_source` back to `None` after
`await super()._on_paste(event)` returns at line 897.

After the first terminal/clipboard paste, `_paste_source` remains
`"clipboard"` for the rest of the widget's life. A subsequent
middle-click sets `_paste_source = "middleclick"` (line 309) and
`_paste_in_flight = True` correctly. But if a second overlapping
terminal paste (or middle-click) fires before `_handle_paste_result`
runs, `_paste_source` reverts to `"clipboard"`, and
`_handle_paste_result` (line 323) computes
`was_cancelled = self._paste_source != "middleclick"` → True → discards
the result.

The asymmetry is the bug: middle-click clears `_paste_source` in
`_handle_paste_result` (line 325); clipboard paste never clears it.

### Fix

In `_on_paste` (`widget.py:897`), after `await super()._on_paste(event)`
returns, add:

```python
self._paste_source = None
```

Document at the field declaration (line 198): "`_paste_source` is `None`
whenever no paste is in flight; cleared by `_on_paste` and
`_handle_paste_result`."

### Tests (3)

- `test_paste_source_clears_after_clipboard_paste` — post a `Paste`
  event; await; assert `widget._paste_source is None`.
- `test_consecutive_clipboard_then_middleclick_both_succeed` — post
  `Paste` event; await; trigger `_handle_paste_result("hello")`; assert
  insert called, `_paste_source is None`.
- `test_paste_source_none_whenever_not_in_flight` — assert invariant:
  `_paste_in_flight is False` → `_paste_source is None`.

---

## H-IC-2 — `_save_to_history` stale-worker rollback corrupts history

### Problem

`hermes_cli/tui/input/_history.py:120-209`

`run_worker(_write_fn, thread=True, group="history-save", exclusive=True)`
cancels any prior worker in the group. However, `exclusive=True` only
prevents reschedule — it does not abort an already-running thread. If
the prior worker is running and hits an `OSError` (disk full), its
`safe_call_from_thread(_self.app, _rollback)` (line 183) marshals
`_rollback` onto the main thread **after** the newer save has already
committed successfully.

The stale `_rollback` then runs: `_self._history.pop()` removes the
NEWEST entry (not the failed one, which was already evicted by the
newer save's dedup). The `_removed_idx_cap.insert` then reinserts an
unrelated string at a wrong index. Net effect: in-memory history
diverges from disk; ghost suggestions surface stale text.

### Fix

Declare `self._history_write_gen: int = 0` in `widget.py:__init__`
alongside `_dym_generation` (same pattern). In `_save_to_history`
(`_history.py:120`), increment the counter at the top of the method
before the append:

```python
self._history_write_gen += 1
_gen_cap = self._history_write_gen
```

In the `_rollback` closure (line 169), add a stale-gen guard as the
first statement:

```python
if _self._history_write_gen != _gen_cap:  # type: ignore[attr-defined]
    return  # stale rollback — a newer save succeeded; do not corrupt
```

### Tests (2)

- `test_history_rollback_stale_gen_is_dropped` — call `_save_to_history`
  twice; force the first `_write_fn` to raise `OSError` after the
  second has committed; assert `self._history` and `self._history_idx`
  are unchanged after the stale rollback dispatches.
- `test_history_rollback_current_gen_still_fires` — single save that
  fails; assert rollback does execute and history is restored to
  pre-append state.

---

## H-IC-3 — `cursor_pos` getter uses graphemes; setter/`_location_to_flat`/`_history_load` use codepoints

### Problem

`hermes_cli/tui/input/widget.py:613-645`, `_history.py:512-518`

`cursor_pos` getter (lines 612-618) computes flat offset using
`grapheme_len(lines[i]) + 1`. The setter (lines 620-630) uses raw
`len(line)` (codepoint). `_location_to_flat` (lines 641-645) uses
`len(lines[i]) + 1`. `_history_load` (`_history.py:516`) sets
`self.cursor_pos = len(text)` (codepoint).

For text with a multi-codepoint emoji (e.g. 👨‍💻 = ZWJ sequence, 5
codepoints, 1 grapheme), getter returns a grapheme-based offset while
setter expects a codepoint offset. Round-trip `pos = hi.cursor_pos;
hi.cursor_pos = pos` lands the cursor in the wrong place mid-emoji,
breaking selection and history navigation.

### Fix

Pick codepoints as the single internal unit (matches Textual's
`TextArea` model). Revert `cursor_pos` getter to codepoint-based
`len(lines[i]) + 1` at `widget.py:618`:

```python
return sum(len(lines[i]) + 1 for i in range(row)) + col
```

Remove the `grapheme_len` import inside the getter. If grapheme-aware
cursor positioning is required by any UI consumer, expose a separate
`grapheme_cursor_pos` property using `grapheme_len`.

### Behavior table

| Scenario | Before fix | After fix |
|---|---|---|
| ASCII text | Correct | Correct |
| Emoji in text (multi-codepoint) | Round-trip lands mid-emoji | Round-trip stable |
| Combining marks | Round-trip drifts | Round-trip stable |

### Tests (4)

- `test_cursor_pos_roundtrip_ascii` — ASCII text; assert
  `set; get` round-trip is identity (regression).
- `test_cursor_pos_roundtrip_emoji` — load `"a👨‍💻b"`; for each
  codepoint index `i`, set `cursor_pos = i`; assert `cursor_pos == i`.
- `test_cursor_pos_roundtrip_combining_marks` — load `"é test"`;
  set + get round-trip; assert stable.
- `test_history_load_emoji_cursor_at_end` — `_history_load("👨‍💻")`;
  assert `cursor_pos == len("👨‍💻")` (codepoint count, not grapheme count).

---

## M-IC-1 — `set_slash_subcommands` lowercases subcommand values

### Problem

`hermes_cli/tui/input/_history.py:253-258`

`set_slash_subcommands` normalises both keys AND values:
`[_normalize_slash_key(v) for v in vals]`. Keys (parent command) should
be normalised for case-insensitive lookup. Values (subcommand names)
must stay verbatim — a model identifier like `Claude-Sonnet-4.6` or a
session UUID is silently mangled.

### Fix

Normalise only the key; keep values verbatim:

```python
self._slash_subcommands = {
    _normalize_slash_key(k): list(vals)
    for k, vals in subcommands.items()
}
```

In `_show_subcommand_completions`, the fragment filter at line 534
already lowercases the fragment (`norm_frag`); compare with
`o.lower().startswith(norm_frag)` instead of `o.startswith(norm_frag)`.

### Tests (1)

- `test_set_slash_subcommands_preserves_value_case` — call
  `set_slash_subcommands({"/model": ["Claude-Sonnet-4.6"]})`; assert
  stored list contains `"Claude-Sonnet-4.6"`; call
  `_show_subcommand_completions("model", "cl")`; assert candidate
  display is `"Claude-Sonnet-4.6"`.

---

## M-IC-2 — `_save_to_history` serialises on main thread before worker dispatch

### Problem

`hermes_cli/tui/input/_history.py:138`

`payload = _serialize_history_entries(self._history)` runs on the
event-loop thread before `run_worker` dispatches. For 5000 entries ×
200-char average, serialise takes ~1 ms warm but can spike on slow
filesystems, defeating DA-F criterion 3.

### Fix

Move the serialise inside `_write_fn`, after a snapshot copy:

```python
def _write_fn() -> None:
    _snapshot = list(_self._history)  # cheap ref copy
    payload = _serialize_history_entries(_snapshot)
    ...
```

Remove the `payload = ...` line from the main-thread path.

### Tests (1)

- `test_save_to_history_serializes_off_main` — patch
  `_serialize_history_entries` to record `threading.current_thread()`;
  call `_save_to_history("foo")`; assert recorded thread is not the
  main thread.

---

## M-IC-3 — `_show_path_completions` locked-guard returns before timer cleanup

### Problem

`hermes_cli/tui/input/_path_completion.py:259-266`

```python
if getattr(self, "_locked", False):   # line 261 — returns before cleanup
    return
if self._path_debounce_timer is not None:  # cleanup never reached under lock
    self._path_debounce_timer.stop()
    ...
self._path_search_token += 1
```

A debounce timer alive at lock entry is never stopped. The timer fires,
`_fire_path_search` (line 225) re-checks `_locked` and bails — no
incorrect mount occurs — but the timer-cleanup discipline is incoherent
with the lock contract.

### Fix

Move the `_locked` guard AFTER the timer-stop and token-bump (lines
263-266), or delete it entirely (`_set_input_locked(True)` at
`widget.py:435-442` already clears `_path_debounce_timer` before any
`_show_path_completions` call under lock; `_fire_path_search` re-checks
`_locked` defensively).

Preferred: delete the early-return guard; rely on `_fire_path_search`
re-check. Add a comment explaining the layered defence.

### Tests (1)

- `test_show_path_completions_under_lock_cleans_timer` — set
  `_locked=True`; set `_path_debounce_timer` to a mock timer; call
  `_show_path_completions("foo")`; assert `timer.stop()` was called.

---

## M-IC-4 — `_dym_generation` not declared in `__init__`

### Problem

`hermes_cli/tui/input/_autocomplete.py:121`, `widget.py:__init__`

`_dym_generation` is created lazily: `getattr(self, "_dym_generation", 0) + 1`
at line 121. Other generation counters (`_path_search_token`,
`_history_idx`) are all declared in `__init__`. The field is absent from
`vars(self)` until the first DYM hint fires, breaking `__dict__`-based
test stubs.

### Fix

Add `self._dym_generation: int = 0` to `widget.py:__init__` alongside
`_dym_timer` and `_dym_hint_pending`.

### Tests (1)

- `test_dym_generation_initialised_in_init` — fresh widget stub; assert
  `"_dym_generation" in vars(widget)` and `widget._dym_generation == 0`.

---

## M-IC-5 — `update_suggestion` / `_rev_apply_match` use codepoint slicing on suggestion suffix

### Problem

`hermes_cli/tui/input/_history.py:594-595, 611-612, 340`

Ghost-text code uses raw codepoint slicing: `entry.startswith(current)`
(line 611), `entry[len(current):]` (lines 612, 595), and
`entry[pos + len(query):]` (line 340 in `_rev_apply_match`). The gate
`grapheme_len(current) < 2` (line 579) uses grapheme units, while the
actual slice uses codepoints. For a history entry `"👨‍💻 ship it"` and
current text `"👨"` (lone leading codepoint), the suggested suffix begins
mid-cluster.

### Fix

Replace codepoint slices at the identified sites with grapheme-aware
equivalents using `grapheme_slice` / `grapheme_len` from
`hermes_cli.tui.widgets._grapheme`. Cheapest path for the prefix check:
refuse to suggest when `current` does not equal `unicodedata.normalize("NFC", current)`
or ends at an isolated combining mark.

For `_rev_apply_match` line 340:

```python
# Before:
suffix = entry[pos + len(query):]
# After:
q_graphemes = grapheme_len(query)
entry_prefix_graphemes = grapheme_len(entry[:pos]) + q_graphemes
suffix = grapheme_slice(entry, entry_prefix_graphemes)
```

### Tests (1)

- `test_ghost_suggestion_no_split_zwj` — load history `["👨‍💻 ship it"]`;
  set text to `"👨"` (single codepoint, not full grapheme); call
  `update_suggestion`; assert `widget.suggestion == ""` (refusal).

---

## M-IC-6 — `_rev_apply_match` recomputes `match_positions` on every cycle

### Problem

`hermes_cli/tui/input/_history.py:351-360`

Each up/down keystroke calls `_rev_search_find` → `_rev_apply_match`,
which rebuilds `match_positions = [i for i, e in enumerate(hist) if query in e]`
from scratch. `_rev_search_count_matches` (line 467) also walks the
entire history. Two O(N) walks per arrow press; for 5000 entries that
is 10,000 substring checks per keypress.

### Fix

Compute `match_positions` once per query-change inside
`_rev_search_find` and store on `self._rev_match_positions: list[int]`.
In `_rev_apply_match`, read `self._rev_match_positions` for the ordinal
lookup. Invalidate on `update_suggestion` (query changed) and
`_exit_rev_mode`.

### Tests (1)

- `test_rev_search_match_positions_cached` — populate 100-entry history;
  verify `_rev_match_positions` attribute is set after first search;
  call `_rev_search_find(direction=-1)` 5 more times with the same
  query; assert `_rev_match_positions` is the same list object (no
  rebuild).

---

## M-IC-7 — `ClipboardService.read_text` worker outlives `close()`, leaks `_paste_done` state

### Problem

`hermes_cli/tui/services/clipboard.py:59-82`

`read_text` submits to `self._executor`. `close()` calls
`self._executor.shutdown(wait=False)` — running tasks continue to
completion. If teardown happened between submit and callback,
`safe_call_from_thread` silently drops the call, but the caller
(`ContextMenuService`) is left with `_paste_done=False` forever, leaking
the flicker-hint timer set at `services/context_menu.py:366`.

### Fix

In `ContextMenuService._paste_text_into_input`, set
`_paste_done = True` as the FIRST action inside the callback, before
any work that could fail:

```python
def _on_text(text: str) -> None:
    self._paste_done = True  # guard: must clear even if subsequent steps fail
    ...
```

This ensures the flicker-hint guard is always cleared even on teardown
races, without requiring a cancellation flag on `ClipboardService`.

### Tests (1)

- `test_clipboard_paste_done_cleared_on_teardown_race` — stub
  `_on_text` callback; call `teardown()` on clipboard service before
  worker completes; fire the callback manually; assert
  `context_menu_svc._paste_done == True`.

---

## M-IC-8 — `partial_json._drain` buffer grows unbounded pre-needle

### Problem

`hermes_cli/tui/partial_json.py:60-87`

`feed(chunk)` does `self._buf += chunk` (line 60) before `_drain`. In
`seek` state, trimming fires only when `pos == -1`. The trim correctly
keeps `len(needle) - 1` chars. But `self._buf += chunk` allocates a new
string each time; for 1 MB of irrelevant text before `"code"` arrives
at <1 KB chunks, the cost is quadratic in chunk count.

### Fix

The `self._buf += chunk` in `feed` (line 60) allocates the full
concatenated string before the trim in `_drain` runs. Fix by trimming
in `feed` instead of (or before) the `+=`:

```python
def feed(self, chunk: str) -> str:
    if self._state == "done":
        return ""
    if self._state == "seek":
        # Pre-trim: keep only the cross-chunk overlap window + new chunk.
        keep = len(self._seek_needle) - 1
        if len(self._buf) > keep:
            self._buf = self._buf[-keep:]
    self._buf += chunk
    return self._drain()
```

This bounds allocation to `len(needle) - 1 + len(chunk)` per call
rather than growing proportionally to total input size. Remove the
corresponding trim block inside `_drain`'s `seek` branch (lines 83-88)
or leave it as a redundant safety net.

### Tests (1)

- `test_partial_json_pre_needle_buffer_bounded` — feed 1000 chunks of
  100 chars with no needle; assert `len(extractor._buf) < len(needle) + 110`
  after each feed.

---

## M-IC-9 — `_show_slash_completions` builds DYM candidate list before rate-limit check

### Problem

`hermes_cli/tui/input/_autocomplete.py:99-116`

When a `/` fragment has no matches and `len(fragment) >= 2`, the code:
1. Builds `all_slash = [SlashCandidate(...) for c in self._slash_commands]` (line 100)
2. Runs `fuzzy_rank(fragment, all_slash, limit=1)` (line 101)
3. THEN checks `_last_slash_hint_time` rate-limit at line 112-114

The rate-limit suppresses the flash but the O(N) allocation and
`fuzzy_rank` still run on every keystroke.

### Fix

Move the rate-limit check BEFORE the `all_slash` build and
`fuzzy_rank` call. Only build when the check passes.

### Tests (1)

- `test_dym_hint_skipped_when_rate_limited` — patch `fuzzy_rank` with a
  call counter; set `_last_slash_hint_time = time.monotonic() - 0.5`
  and `_last_slash_hint_fragment = "foo"`; call `_show_slash_completions`
  with fragment `"foo"`; assert `fuzzy_rank` was called exactly 1 time
  (primary rank only, not DYM rank).

---

## M-IC-10 — `_load_history` does synchronous disk read at mount

### Problem

`hermes_cli/tui/input/_history.py:85-118`

`_load_history` is called from `HermesInput.on_mount` (`widget.py:284`).
It reads the entire `~/.hermes/.hermes_history` synchronously. For the
5000-entry cap, worst-case (slow NFS home) can push into the 100 ms+
range, visible as delayed first paint.

`_save_to_history` correctly off-loads disk writes to a worker thread
(DA-F criterion 3). Reads use the same disk path.

### Fix

Wrap `_load_history`'s disk read in a `@work(thread=True)` worker
(or `run_worker(thread=True)`). Mount widget with empty `_history`;
populate via `safe_call_from_thread` when worker resolves. Set
`_history_loading = True` during worker, clear on completion.

### Tests (1)

- `test_load_history_off_main` — patch `_HISTORY_FILE.read_text` to
  record `threading.current_thread()`; trigger `on_mount`; flush workers;
  assert recorded thread is not the main thread.

---

## M-IC-11 — `_handle_paste_result` releases `_paste_in_flight` before `insert_text`

### Problem

`hermes_cli/tui/input/widget.py:319-331`

Current order:
```python
was_cancelled = self._paste_source != "middleclick"
self._paste_in_flight = False    # ← lock released here (line 324)
self._paste_source = None
if was_cancelled: return
if not self.is_mounted or self.disabled: return
self.insert_text(out)            # ← insert happens after release
```

`_paste_in_flight` clears at line 324, before `insert_text` at line
331. A second middle-click arriving between these two lines passes the
guard at line 306 and spawns a fresh `safe_run`. Both pastes race to
insert text.

### Fix

Reorder: perform all checks first (cancelled, mounted, disabled),
call `insert_text`, then release the lock as the final statement:

```python
was_cancelled = self._paste_source != "middleclick"
self._paste_source = None
if was_cancelled:
    self._paste_in_flight = False
    return
if not self.is_mounted or self.disabled:
    self._paste_in_flight = False
    return
self.insert_text(out)
self._paste_in_flight = False    # release last
```

### Tests (1)

- `test_handle_paste_result_lock_held_until_insert_done` — monkey-patch
  `insert_text` to assert `widget._paste_in_flight == True` during its
  call; trigger `_handle_paste_result("hi")`; assert `insert_text` was
  called and `_paste_in_flight == False` afterwards.

---

## M-IC-12 — `_resolve_assist` PICKER rollback catches `Exception` instead of narrow errors

### Problem

`hermes_cli/tui/input/widget.py:560-563`

```python
try:
    self.call_after_refresh(self.update_suggestion)
except Exception:  # il-ex-1-route: app not yet mounted in test pilots
    _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
```

`Exception` is too broad. Downstream errors inside `update_suggestion`
(scheduled via `call_after_refresh`) would not propagate here since
`call_after_refresh` only schedules the call — but errors in
`call_after_refresh` itself (e.g. `AttributeError` pre-mount,
`RuntimeError` no-active-app) are the only expected failures.

### Fix

Narrow the except to `(AttributeError, RuntimeError)`:

```python
except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount or NoActiveAppError
    _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
```

### Tests (1)

- `test_picker_rollback_narrow_except_passes_value_error` — patch
  `self.call_after_refresh` to raise `ValueError`; call
  `_resolve_assist(AssistKind.PICKER)` with `_open_skill_picker`
  returning `False`; assert `ValueError` propagates out.

---

## L-IC-1 — `_last_skill_hint_*` fields not declared in `__init__`

### Problem

`hermes_cli/tui/input/_autocomplete.py:174-178`

`_last_skill_hint_fragment` and `_last_skill_hint_time` are only
materialised lazily via `getattr` defaults. Same shape as M-IC-4.

### Fix

Add to `widget.py:__init__`:
```python
self._last_skill_hint_fragment: str | None = None
self._last_skill_hint_time: float = 0.0
```

### Tests (1)

- `test_skill_hint_state_initialised` — fresh widget stub; assert both
  fields present in `vars(widget)`.

---

## L-IC-2 — `fuzzy.py` word-boundary set missing `\` and `:`

### Problem

`hermes_cli/tui/fuzzy.py:59`

`s[start - 1] in "/._- "` rewards boundary-adjacent matches but
omits `\` (Windows paths) and `:` (key:value tokens). Mixed-platform
path corpus gets slightly worse rank for backslash paths.

### Fix

Extend to `"/._- :\\"` at line 59.

### Tests (1)

- `test_fuzzy_rank_backslash_boundary_bonus` — rank `["a\\bar"]`
  against query `"bar"`; assert score includes the +5 boundary bonus.

---

## L-IC-3 — `_inject_bash_prefix_style` hardcodes fallback `#A8D46E`

### Problem

`hermes_cli/tui/input/widget.py:1207`

Hardcoded fallback `"#A8D46E"` is meant to match the `$chevron-shell`
CSS var default, but the canonical default lives in
`theme_manager.COMPONENT_VAR_DEFAULTS["chevron-shell"]`. Two sources
of truth.

### Fix

Replace the literal with a lookup using `_default_of` (the canonical
unwrapper for `COMPONENT_VAR_DEFAULTS` values per `reference_single_level_css_var.md`):

```python
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS, _default_of
color = _default_of(_CVARS["chevron-shell"])
```

Remove the `il-hex-1-exempt` comment once the literal is gone.

### Tests (1)

- `test_bash_prefix_fallback_matches_cvars` — assert
  `_inject_bash_prefix_style`'s fallback equals
  `_default_of(COMPONENT_VAR_DEFAULTS["chevron-shell"])`.

---

## L-IC-4 — `_rev_search_find` sentinel contract undocumented (doc-only)

### Problem

`hermes_cli/tui/input/_history.py:459-490`

`_rev_search_find` computes `idx = self._rev_match_idx + direction`.
The invariant that callers must set `_rev_match_idx = len(self._history)`
before the first `direction=-1` call (done by `action_rev_search`) is
implicit. A direct `_rev_search_find(-1)` after `_exit_rev_mode` (which
resets to `-1`) would immediately flash "no match".

### Fix

Add a docstring note to `_rev_search_find`:

```
Caller contract: set ``self._rev_match_idx = len(self._history)`` before
the first backward search (entry sentinel). ``action_rev_search`` does this;
direct callers must replicate it.
```

No production code change. No test.

---

## L-IC-5 — `_compute_mode` reads CSS class instead of `_BASH_PREFIX_RE` directly

### Problem

`hermes_cli/tui/input/widget.py:1060-1074`

`on_text_area_changed` (line 966) computes `_is_bash` from the regex,
then toggles `--bash-mode` class. `_compute_mode` reads the CSS class
(line 1066), not the regex directly. There is one intermediate state
per keystroke (after regex, before class toggle) where a direct call to
`_compute_mode` would return stale mode.

### Fix

In `_compute_mode`, call `_BASH_PREFIX_RE.match(...)` directly instead
of `self.has_class("--bash-mode")`:

```python
from ._constants import _BASH_PREFIX_RE
if _BASH_PREFIX_RE.match(self.value[:self.cursor_position]):
    return InputMode.BASH
```

### Tests (1)

- `test_compute_mode_consistent_with_bash_regex` — set `text = "!ls"`;
  do NOT call `on_text_area_changed`; call `_compute_mode`; assert
  returns `InputMode.BASH`.

---

## L-IC-6 — `ContextMenu.dismiss_overlay` does not clear `_prev_focus` / `_opener_browse_target`

### Problem

`hermes_cli/tui/context_menu.py:321-354`

`_prev_focus` (set at line 302) and `_opener_browse_target` (set at
line 303) are never cleared to `None` after `dismiss_overlay` completes.
After dismiss, these hold strong refs to potentially-removed widgets
until the next `show()`. `_opener_browse_target` is a `Widget`
reference, not a `WeakRef`; it prevents GC of the referenced widget.

### Fix

At the end of `dismiss_overlay`, after `self.app.pop_modal(self)`:

```python
self._prev_focus = None
self._opener_browse_target = None
```

### Tests (1)

- `test_context_menu_dismiss_clears_focus_refs` — open + dismiss menu;
  assert `widget._prev_focus is None` and
  `widget._opener_browse_target is None`.

---

## L-IC-7 — `action_accept_autocomplete` uses codepoint slicing for path insert

### Problem

`hermes_cli/tui/input/_autocomplete.py:275-290`

`self.value[trig.start:prefix_end]`, `self.value[:trig.start]`,
`self.value[self.cursor_position:]` all use codepoint slicing. For a
path containing a multi-codepoint character (emoji in filenames on APFS),
splice points fall at wrong boundaries. Same root cause as H-IC-3.

### Fix

Use `grapheme_slice` / `grapheme_len` at lines 278, 280-281, 286-287,
300 consistently. See H-IC-3 for the helper API.

### Tests (1)

- `test_action_accept_autocomplete_emoji_filename` — path candidate with
  emoji in `display`; accept; assert resulting `value` preserves the
  emoji intact.

---

## L-IC-8 — `_save_to_history` rollback pops unconditionally, fragile against future mutations

### Problem

`hermes_cli/tui/input/_history.py:174-181`

`_rollback` calls `_self._history.pop()` unconditionally. This is
correct only because `_save_to_history` is the sole mutator between
schedule and rollback, and `exclusive=True` cancels priors. Both
assumptions are implicit. A `clear_history()` action would silently
corrupt.

### Fix

Match-and-pop by identity: only pop if the tail equals the captured text:

```python
if _self._history and _self._history[-1] == _text_cap:
    _self._history.pop()
else:
    _log.warning("history rollback skipped: tail mismatch; history not corrupted")
    return
```

### Tests (1)

- `test_rollback_skips_when_tail_mismatch` — schedule save; mutate
  `self._history` to end with a different entry; trigger `OSError`; assert
  `_history` unchanged after rollback runs.

---

## L-IC-9 — `_save_to_history` does not clamp to `_MAX_HISTORY` before serialising

### Problem

`hermes_cli/tui/input/_history.py:120-138`

`_load_history` clamps to `_MAX_HISTORY` (line 108), but
`_save_to_history` does not. The in-memory list and on-disk file can
grow past 5000 entries within a single session.

### Fix

After `self._history.append(text)` (line 137), add:

```python
if len(self._history) > _MAX_HISTORY:
    self._history = self._history[-_MAX_HISTORY:]
```

### Tests (1)

- `test_save_to_history_clamps_in_memory` — pre-fill with `_MAX_HISTORY`
  entries; call `_save_to_history("new")`; assert
  `len(self._history) == _MAX_HISTORY`.

---

## L-IC-10 — `_compute_mode` PICKER fall-through comment placement (doc-only)

### Problem

`hermes_cli/tui/input/widget.py:1068-1073`

`assist == AssistKind.OVERLAY` is checked explicitly; `PICKER` is not.
The fall-through is correct per `composer-concept.md` MODE table, but
the absence looks like an oversight without a comment.

### Fix

Move the existing comment ABOVE the `OVERLAY` check so it reads as "we
considered PICKER and chose NORMAL intentionally". Pure documentation;
no logic change.

No test.

---

## Implementation order

1. H-IC-3 (cursor_pos codepoint unification) first — M-IC-5, L-IC-7
   depend on the same grapheme helpers being canonical.
2. H-IC-2 (`_history_write_gen` counter) — must add field to `__init__`
   before rollback guard.
3. H-IC-1 (`_paste_source` clear after `_on_paste`).
4. M-IC-11 (reorder `_paste_in_flight` release) — touches the same lock
   as H-IC-1; do together or second.
5. M-IC-1..10, M-IC-12 — independent, any order.
6. L-IC-1..9 — independent, any order.
7. L-IC-4, L-IC-10 — doc-only, last.

---

## Test file layout

```
tests/tui/test_aud3_ic_fixes.py
  TestHIcPasteSource      (3)   — H-IC-1
  TestHIcHistoryRollback  (2)   — H-IC-2
  TestHIcGrapheme         (4)   — H-IC-3
  TestMedIc               (12)  — M-IC-1..12 (one test each)
  TestLowIc               (8)   — L-IC-1..3, L-IC-5..9 (one test each)
  # L-IC-4 and L-IC-10 are doc-only; no tests
```

All tests use `types.SimpleNamespace` or targeted mocks. No full app
runs unless the widget requires a mounted DOM.
