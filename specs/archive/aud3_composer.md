# AUD3 — Composer + Input Audit (2026-05-18)

**Scope:** `hermes_cli/tui/input/*`, `_composer_shared.py`, `completion_*.py`,
`context_menu.py`, `fuzzy.py`, `path_search.py`, `partial_json.py`,
`services/{clipboard,commands,context_menu,browse}.py`.
**Branch:** `feat/textual-migration` @ HEAD `01e6b7360`.
**Concept doc:** `docs/composer-concept.md` v1.5 (APPROVED).
Audit filters out recent fixes from AUD-I (M-IC-*), AUD2-ST, AUD2-IN
(H-IN-1..5/M-IN-*), RSR cleanup, RSG inline-ghost work.

---

## HIGH

### H-IC-1 — `_paste_source` never reset after `_on_paste`, blocks all subsequent middle-click pastes

**Location:** `hermes_cli/tui/input/widget.py:874-897`

**Problem.** `_on_paste` sets `self._paste_source = "clipboard"` at line 877
and `self._paste_in_flight = False` at line 878 (intentional, to cancel any
middle-click in flight). But it never clears `_paste_source` back to `None`
on return. After the first terminal/clipboard paste, `_paste_source` stays
at `"clipboard"` for the rest of the widget's life.

The next middle-click then enters `on_click` (line 309) and sets
`_paste_source = "middleclick"` and `_paste_in_flight = True` — fine. But
if a subsequent overlapping terminal paste (or just another middle-click)
flips `_paste_source` away while the subprocess is still running,
`_handle_paste_result` (line 323) computes
`was_cancelled = self._paste_source != "middleclick"`, sees `"clipboard"`,
discards the result. The first middle-click after a terminal paste loses
its result *only* when the user does back-to-back pastes; the steady-state
case is fine because `on_click` re-sets `_paste_source` first.

The real defect is the lack of a "release" step: `_paste_source` should
clear to `None` either at the end of `_on_paste` (after `super()` resolves)
or at the start of every middle-click before any race window opens. The
asymmetry (middle-click clears in `_handle_paste_result`, clipboard never
clears) is the bug.

**Fix.** In `_on_paste`, set `self._paste_source = None` immediately after
`await super()._on_paste(event)` returns. Document the contract: "lock
owner is None when no paste is in flight; only mutated under main-thread
event handlers".

**Test.** `test_paste_source_clears_after_clipboard_paste` —
post a `Paste` event, await; assert `widget._paste_source is None`.
Then `on_click(middle)`; assert lifecycle works (`_paste_in_flight=True`).

---

### H-IC-2 — `_save_to_history` rollback can corrupt history when a stale cancelled worker reaches its `safe_call_from_thread` rollback

**Location:** `hermes_cli/tui/input/_history.py:120-209`

**Problem.** `run_worker(_write_fn, thread=True, group="history-save", exclusive=True)`
cancels any prior worker in the group. But cancellation only prevents the
prior worker from being SCHEDULED again — if the prior worker is already
running and hits an `OSError` (disk full, ENOSPC, etc.), its
`safe_call_from_thread(_self.app, _rollback)` (line 183) marshals the
`_rollback` closure onto the main thread *after* the newer save has
already committed successfully.

The stale `_rollback` then runs: `_self._history.pop()` removes the
NEWEST entry (not the failed one — that one was already evicted by the
newer save's `self._history.remove(text)` dedup). The `_removed_idx_cap.insert`
then reinserts an unrelated string at a wrong index. Net effect: in-memory
history diverges from disk, ghost suggestions surface stale text.

This is a real race because exclusive=True cancels at the worker manager
level; it does not abort the running thread, and the rollback is dispatched
via `safe_call_from_thread`, not by the worker manager.

**Fix.** Tag each `_write_fn` invocation with a monotonic generation
counter captured at scheduling time, and inside `_rollback` check
`if gen != self._history_write_gen: return` (gen-stale guard). Initialize
`self._history_write_gen = 0` in `__init__` and bump it on every
`_save_to_history` entry. Same pattern as `_dym_generation` (M-IC-5).

**Test.** `test_history_rollback_stale_gen_is_dropped` — instrument
`_save_to_history` to run two writes back-to-back; force the first
`_write_fn` to raise OSError after the second has committed; assert
`self._history` and `self._history_idx` unchanged after the late
rollback dispatches.

---

### H-IC-3 — `cursor_pos` getter uses graphemes; setter / `_location_to_flat` / `_history_load` use codepoints — round-trip breaks on emoji & combining marks

**Location:** `hermes_cli/tui/input/widget.py:613-645` and `_history.py:512-518`

**Problem.** `cursor_pos` getter (line 612-618) computes flat offset using
`grapheme_len(lines[i]) + 1`. The matching setter (line 620-630) uses raw
`len(line)` (codepoint length). `_location_to_flat` (line 641-645) also uses
`len(lines[i]) + 1`. `_history_load` (`_history.py:516`) sets
`self.cursor_pos = len(text)` (codepoint). Multiple callers
(`commands.py:925, 951`, undo/retry) do `hi.cursor_position = len(user_text)`.

For a text containing a multi-codepoint emoji (e.g. 👨‍💻 = ZWJ sequence
of 5 codepoints, 1 grapheme), getter returns 1 + col-offset-in-graphemes
while setter expects codepoint offset. A round-trip `pos = hi.cursor_pos;
hi.cursor_pos = pos` lands the cursor in the wrong place mid-emoji,
breaking selection and history navigation for any user with emoji history.

**Fix.** Pick ONE unit (codepoints is simpler and matches Textual's
`TextArea` internal model) and convert at the API boundary. Recommend:
revert `cursor_pos` getter to codepoint-based `len(lines[i]) + 1`; if
grapheme-aware cursor positioning is required, expose a separate
`grapheme_cursor_pos` property.

**Test.** `test_cursor_pos_roundtrip_emoji` — load text containing
`"a👨‍💻b"`; for each col 0..N, set `cursor_pos = i; pos = cursor_pos; assert
pos == i` (round-trip).

---

## MEDIUM

### M-IC-1 — `set_slash_subcommands` lowercases subcommand VALUES, destroying case-sensitive payload identifiers

**Location:** `hermes_cli/tui/input/_history.py:253-258`

**Problem.** `set_slash_subcommands` normalises both KEYS (parent command)
and VALUES (subcommand names): `[_normalize_slash_key(v) for v in vals]`.
`_normalize_slash_key` strips + lowercases. This is correct for keys
(identity check), but destructive for values: any subcommand whose
canonical form contains uppercase (e.g. a model identifier like
`Claude-Sonnet-4.6` or a session UUID) is silently mangled before being
shown in the overlay. `_show_subcommand_completions` then compares
`o.startswith(norm_frag)` on the already-lowercased options, which masks
the bug.

**Fix.** Normalise only the parent-command key. Keep subcommand values
verbatim; do the case-insensitive filter at compare time
(`_show_subcommand_completions` already lowercases the fragment for
`norm_frag`).

**Test.** `test_set_slash_subcommands_preserves_value_case` —
`set_slash_subcommands({"/model": ["Claude-Sonnet-4.6"]})`; assert the
stored list keeps the uppercase letters; trigger `_show_subcommand_completions`
with fragment "cl" and assert a candidate display is `"Claude-Sonnet-4.6"`.

---

### M-IC-2 — `_save_to_history` serialises full history on main thread before dispatching worker

**Location:** `hermes_cli/tui/input/_history.py:138`

**Problem.** `payload = _serialize_history_entries(self._history)` runs on
the event-loop thread BEFORE `run_worker` dispatches the disk write.
`_serialize_history_entries` is O(total chars across all entries); for
the default 5000-entry cap with 200-char average entries the serialise
takes ~1 ms on a warm cache but worst-case (long entries) can spike to
tens of milliseconds. Defeats the point of DA-F criterion 3 (off-loop
disk I/O).

**Fix.** Move the serialise into `_write_fn` after a `list(self._history)`
snapshot. Snapshot copy is O(N) refs (cheap); join inside the worker.

**Test.** `test_save_to_history_serializes_off_main` — patch
`_serialize_history_entries` to record the thread it ran on; submit;
assert thread != main thread.

---

### M-IC-3 — `_show_path_completions` skips token bump + timer cleanup when `_locked=True`, leaves stale debounce timer alive

**Location:** `hermes_cli/tui/input/_path_completion.py:259-266`

**Problem.** `_show_path_completions` begins:

```python
if getattr(self, "_locked", False):
    return
if self._path_debounce_timer is not None:
    self._path_debounce_timer.stop()
    ...
self._path_search_token += 1
```

The locked-guard returns BEFORE the existing-timer cleanup and BEFORE the
token bump. If the user typed a path fragment immediately before lock
entry, a debounce timer from that prior keystroke can still be alive when
lock starts; the locked guard then exits without cleaning it up. The
timer fires → `_fire_path_search` runs, checks `self._locked` (line 225)
and bails. So no incorrect mount happens, but the timer fired and the
cleanup discipline is incoherent.

`_set_input_locked(True)` (widget.py:435-442) does explicitly clean up
`_path_debounce_timer` and `_path_overlay_pending`, so the timer is
typically already torn down by the time `_show_path_completions` is called
under lock. The defect is the dead-code branch ordering: it suggests the
locked path expected to leave timers untouched, which contradicts the
lock contract.

**Fix.** Move the locked-guard AFTER the timer-stop and token-bump (or
delete the locked-guard entirely — `_set_input_locked(True)` already
clears the state and `_fire_path_search` re-checks `_locked`). The
simplification preserves the invariant.

**Test.** `test_show_path_completions_under_lock_is_idempotent` — set
locked=True; call `_show_path_completions` twice; assert no timer
created, no token mutation, no overlay change.

---

### M-IC-4 — `_dym_generation` not initialised in `__init__`; relies on `getattr` default-arg pattern, breaks deep-copy / dict-rebuild test stubs

**Location:** `hermes_cli/tui/input/_autocomplete.py:121-138`; `widget.py:__init__`

**Problem.** `_dym_generation` is only created lazily via
`getattr(self, "_dym_generation", 0) + 1` at line 121. Other
generation-style counters (`_path_search_token`, `_show_token`,
`_history_idx`, etc.) are all initialised in `__init__`. The asymmetry
trips tests that build a HermesInput stub and then mutate state via
`__dict__.update(...)` — the field isn't present in `vars(self)` until
the first DYM hint fires, so equality / repr / pickle round-trips drop
the implicit counter.

The default-arg closure at line 122 (`_gen = self._dym_generation`) +
the staleness check at line 133 work correctly *because* `getattr(...,0)`
matches the initial 0 captured by `_gen`. But the field absence is a
latent footgun.

**Fix.** Declare `self._dym_generation: int = 0` in `widget.py:__init__`
alongside `_dym_timer` and `_dym_hint_pending` (already initialised
there).

**Test.** Existing AUD-I `test_dym_generation_staleness_guard` already
covers behaviour; add `test_dym_generation_initialised_in_init` —
fresh widget; assert `"_dym_generation" in vars(widget)` and value `== 0`.

---

### M-IC-5 — `update_suggestion` and `_rev_apply_match` use codepoint `entry.startswith(current)` / `entry[len(current):]` — splits combining grapheme clusters

**Location:** `hermes_cli/tui/input/_history.py:594, 611, 612, 595, 340`

**Problem.** Ghost-text suggestion code uses raw codepoint slicing:
`entry.startswith(current)` (line 611), `entry[len(current):]` (line 612,
595), and `entry[pos + len(query):]` (line 340 in `_rev_apply_match`).
`_HistoryMixin.update_suggestion` (`_history.py:578`) imports
`grapheme_len` and gates `if grapheme_len(current) < 2` — but the actual
slicing that picks the suggestion suffix uses codepoint offsets. For a
history entry like `"👨‍💻 ship it"` and current text `"👨"` (lone high
codepoint of the ZWJ sequence), the suggested suffix begins with the ZWJ
continuation — rendering as a broken cluster in the ghost.

The `_constants._CF_WHITELIST` (ZWJ/ZWNJ preserved) makes this scenario
reachable from real paste flows.

**Fix.** Replace `entry[len(current):]` with
`grapheme_slice(entry, grapheme_len(current))` and `entry.startswith(current)`
with a grapheme-aware prefix check (or, more cheaply, normalise both to
NFC first and reject suggestions whose split-point falls inside a
combining sequence). The cheapest fix: refuse to suggest when `current`
ends mid-cluster (`current` does not equal its NFC normalisation, or
splits at an isolated combining mark).

**Test.** `test_ghost_suggestion_no_split_zwj` — load history
`["👨‍💻 ship it"]`; set text to `"👨"` (single codepoint, not full grapheme);
call `update_suggestion`; assert `widget.suggestion` is `""` (refusal),
not `"‍💻 ship it"`.

---

### M-IC-6 — `_rev_apply_match` recomputes `match_positions` on every cycle, O(N) per arrow-key

**Location:** `hermes_cli/tui/input/_history.py:351-360`

**Problem.** Each up/down keystroke in rev-search calls `_rev_search_find`,
which calls `_rev_apply_match`, which builds
`match_positions = [i for i, e in enumerate(hist) if query in e]` from
scratch. The `_rev_search_count_matches` (line 467) ALSO walks the entire
history again. Two O(N) walks per arrow press; for the default 5000-entry
cap that's 10,000 substring checks per keypress.

The result is cached implicitly on `_rev_total_matches` (already computed
in `_rev_search_find`) — but `_rev_apply_match` rebuilds
`match_positions` because it needs the ordinal. Cache the positions list
on `self._rev_match_positions` and invalidate when `_rev_query` changes.

**Fix.** Compute `match_positions` once per query-change inside
`update_suggestion` / `_rev_search_find` and store on `self._rev_match_positions`;
re-use in `_rev_apply_match` for the ordinal lookup. Invalidate on
`update_suggestion` (query changed) and `_exit_rev_mode`.

**Test.** `test_rev_search_match_positions_cached` — populate 5000-entry
history; instrument `query in e` count; arrow-up 10 times; assert
substring-check count = N (not 10*N).

---

### M-IC-7 — `ClipboardService.read_text` worker can outlive `close()` because `_executor.shutdown(wait=False)` allows the running task to keep `callback` alive against torn-down app

**Location:** `hermes_cli/tui/services/clipboard.py:59-82`

**Problem.** `read_text` submits to `self._executor` (a persistent
`ThreadPoolExecutor(max_workers=1)`). `close()` calls
`self._executor.shutdown(wait=False)` — running tasks continue to
completion. When `_worker` finishes, it calls
`self._dispatch_text(callback, text)`. On `TextualClipboardService`, that
marshals via `safe_call_from_thread(self._app, callback, text)` — which
itself is robust against a dead app (returns silently). OK so far.

But `callback` (typically `paste_into_input` or similar) holds a closure
over `self.app` (`ContextMenuService.app`). If teardown happened between
submit and callback, the dispatcher silently drops the call — but the
caller (e.g. the right-click menu paste flow) is left in the
`_paste_done=False` state forever, leaking the flicker hint timer (set
at `services/context_menu.py:366`) and the `⏳ checking…` flash never
clears.

**Fix.** In `ClipboardService.teardown()`, set a cancellation flag that
`_worker` checks before calling `_dispatch_text`; alternatively,
in `ContextMenuService._paste_text_into_input`, make `_paste_done = True`
the FIRST action so that the flicker-hint guard is always cleared even
on shutdown-race.

**Test.** `test_clipboard_read_text_teardown_resets_paste_done` — submit
a `read_text`; immediately call `teardown()`; allow the worker to finish;
assert `_paste_done == True` and no hanging flicker timer in
`app._app_timers`.

---

### M-IC-8 — `partial_json._drain` `seek` state grows buffer unbounded across feeds when needle absent from a stream

**Location:** `hermes_cli/tui/partial_json.py:78-89`

**Problem.** In `seek` state the trimming logic kicks in only when
`pos == -1` (no match found). The trim is `keep = len(needle) - 1`
(`needle = '"code"'` → keep 5 chars). Good.

But the chunk arrives via `feed(chunk)`, which does
`self._buf += chunk` (line 60) BEFORE entering `_drain`. If a caller
feeds many small chunks that never contain the needle, the buffer is
trimmed AFTER each feed — but the intermediate string is `self._buf +
chunk` which is allocated in full. For a streaming JSON document with
1 MB of irrelevant text before the `"code"` field appears, the cost is
quadratic in chunk count (each `+=` reallocates).

Practical impact: WriteFileBlock tool args with large preamble fields
streaming at <1 KB chunks will exhibit visible UI lag during the
pre-needle window.

**Fix.** Coalesce chunks into a `list[str]` buffer and join lazily before
`find`; or move the trim to fire on every entry to `_drain` even when
`pos == -1` won't be re-evaluated (i.e. inside `feed` itself, before the
`+=`).

**Test.** `test_partial_json_pre_needle_buffer_bounded` — feed 10,000
chunks of 100 chars containing no needle; assert `len(extractor._buf) <
len(needle) + max_chunk_size`.

---

### M-IC-9 — `_show_slash_completions` rebuilds full `all_slash` list on every keystroke for the "did you mean" hint

**Location:** `hermes_cli/tui/input/_autocomplete.py:99-103`

**Problem.** Each time the user types a `/` fragment with no matches and
length ≥ 2, the code builds `all_slash = [SlashCandidate(display=c,
command=c) for c in self._slash_commands]` and runs `fuzzy_rank` over it
to suggest a single "did you mean" hint. Allocation runs on every
keystroke under the no-match branch — even when the user is mid-typo
and the hint is rate-limited by `_last_slash_hint_time` (line 113).

The rate-limit suppresses the *flash* but the candidate-list build and
fuzzy_rank still run. With ~80 slash commands the cost is small (~80
allocations + 1 ms fuzzy) but cumulative on aggressive typists.

**Fix.** Move the `_last_slash_hint_time` / `_last_slash_hint_fragment`
check BEFORE the `fuzzy_rank` over `all_slash`. Only build the hint
when the rate-limit allows.

**Test.** `test_dym_hint_skipped_when_rate_limited` — patch `fuzzy_rank`
with a call counter; set `_last_slash_hint_time = monotonic() - 0.5`,
`_last_slash_hint_fragment = "foo"`; type `/foo`; assert `fuzzy_rank`
call count = 1 (the primary candidates), not 2.

---

### M-IC-10 — `_history.py:_load_history` does sync disk read at mount; large history file blocks first paint

**Location:** `hermes_cli/tui/input/_history.py:85-118`

**Problem.** `_load_history` is called from `HermesInput.on_mount`
(`widget.py:284`). It reads the entire `~/.hermes/.hermes_history` file
synchronously, splitlines, dedups, slices. For the documented 5000-entry
cap (each line ≤ a few hundred chars) the read is ~1 MB worst case → a
few ms on warm cache, but ENOSPC or slow NFS home directories can push
this into the 100 ms+ range, visible as a delayed first paint.

`_save_to_history` correctly off-loads disk writes to a worker thread
(per DA-F criterion 3). Reads use the same disk; same criterion should
apply.

**Fix.** Make `_load_history` async via `app.run_worker(thread=True)`;
mount widget with empty `_history`, populate when worker resolves via
`safe_call_from_thread`. Concept doc does not pin the load-on-mount
semantics, so the change is invisible to the user.

**Test.** `test_load_history_off_main` — patch `_HISTORY_FILE.read_text`
to record thread; mount widget; assert read ran off main thread.

---

### M-IC-11 — `_handle_paste_result` releases `_paste_in_flight` BEFORE the `is_mounted`/`disabled` re-check, opening a brief window for double-paste

**Location:** `hermes_cli/tui/input/widget.py:319-331`

**Problem.** Order of operations:

```python
was_cancelled = self._paste_source != "middleclick"
self._paste_in_flight = False    # ← released here
self._paste_source = None
if was_cancelled: ...
if not self.is_mounted or self.disabled: return
self.insert_text(out)
```

`_paste_in_flight` clears at line 324, then the function inserts text at
line 331. A second middle-click event arriving on the event loop between
line 324 and line 331 will pass the `if self._paste_in_flight: return`
guard at line 306 and spawn a fresh `safe_run`. Both pastes then race
to insert text at the cursor.

The window is narrow (a few hundred microseconds on a fast machine) but
realistic with rapid middle-click. The fix is trivial: move the
`_paste_in_flight = False` reset to the very last line of the function.

**Fix.** Reorder: do all the checks first (cancelled, mounted, disabled),
then `insert_text`, then release the lock as the final statement.

**Test.** `test_handle_paste_result_lock_held_until_insert_done` —
monkey-patch `insert_text` to assert `widget._paste_in_flight == True`
during its call; trigger middle-click; await; assert insert ran.

---

### M-IC-12 — `_resolve_assist` PICKER branch silently swallows `call_after_refresh` AttributeError but logs as if it's exceptional

**Location:** `hermes_cli/tui/input/widget.py:560-563`

**Problem.** PICKER rollback path:

```python
try:
    self.call_after_refresh(self.update_suggestion)
except Exception:  # il-ex-1-route: app not yet mounted in test pilots
    _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
```

The `il-ex-1-route` token is meant for known no-DOM cases. `Exception`
is too broad — it will hide actual bugs in `update_suggestion`
(downstream errors aren't traceable to the PICKER path). The narrow
expected failure is `AttributeError` (when `self.call_after_refresh` is
not bound pre-mount) or `RuntimeError` (when there's no active app).

**Fix.** Narrow the except to `(AttributeError, RuntimeError)`. Real
bugs in `update_suggestion` will then propagate.

**Test.** `test_picker_rollback_propagates_update_suggestion_errors` —
patch `update_suggestion` to raise `ValueError`; call
`_resolve_assist(PICKER)` with a stubbed `_open_skill_picker` returning
False; assert `ValueError` propagates out of `_resolve_assist`.

---

## LOW

### L-IC-1 — `_show_skill_completions` reads `_last_skill_hint_*` via `getattr` defaults; field not declared in `__init__`

**Location:** `_autocomplete.py:174-178`

**Problem.** Same shape as M-IC-4: `_last_skill_hint_fragment` and
`_last_skill_hint_time` only materialise after the first miss. Declare
both in `widget.py:__init__` alongside `_last_slash_hint_fragment`.

**Fix.** Add `self._last_skill_hint_fragment: str | None = None;
self._last_skill_hint_time: float = 0.0` to `__init__`.

**Test.** `test_skill_hint_state_initialised` — fresh widget; assert
both fields present in `vars`.

---

### L-IC-2 — `fuzzy.py` `word boundary` set missing `\` and `:`

**Location:** `hermes_cli/tui/fuzzy.py:59`

**Problem.** `s[start - 1] in "/._- "` rewards matches starting after
those separators. Real filesystem paths (Windows `C:\foo`) and
key:value-style tokens don't get the boundary bonus. Symptom: on a
mixed-platform path corpus the rank for backslash paths is slightly
worse.

**Fix.** Extend the set to `"/._- :\\"`.

**Test.** `test_fuzzy_rank_backslash_boundary_bonus` — rank
`["a\\bar"]` against query `"bar"`; assert score includes the +5
boundary bonus.

---

### L-IC-3 — `widget.py:_inject_bash_prefix_style` hardcodes fallback `#A8D46E` which drifts from `chevron-shell` token default

**Location:** `widget.py:1198-1212`

**Problem.** Hardcoded fallback colour `"#A8D46E"` (line 1207) is meant
to match the `$chevron-shell` CSS var default, but the actual default
lives in `theme_manager.COMPONENT_VAR_DEFAULTS["chevron-shell"]`. Two
sources of truth.

**Fix.** Import `_default_of(_CVARS["chevron-shell"])` for the fallback.
Mirrors `completion_list.py:143, 277, 281` pattern.

**Test.** `test_bash_prefix_fallback_matches_cvars` — assert
`_inject_bash_prefix_style`'s fallback equals `_default_of(_CVARS["chevron-shell"])`.

---

### L-IC-4 — `_rev_search_find` `direction > 0` cycle initially starts at `_rev_match_idx + 1`, can skip current match on re-entry after exit-and-reentry

**Location:** `_history.py:459-490`

**Problem.** On rev-search exit (`_exit_rev_mode`) sets
`_rev_match_idx = -1`. Re-entering rev-search calls
`_rev_search_find(direction=-1)` with `idx = self._rev_match_idx + direction
= -1 + (-1) = -2` → backward loop's `while idx >= 0` is False → never
matches → `had_match` False (since `_rev_match_idx == -1`) → calls
`_rev_apply_match` which flashes "no match".

But `action_rev_search` (entry) sets `_rev_match_idx = len(self._history)`
(line 289). So `idx = len(hist) - 1` and the backward loop finds the
newest match. So the case above is unreachable from the public API. The
defect is purely defensive — the `_exit_rev_mode` reset to -1 followed
by direct `_rev_search_find(-1)` (bypassing `action_rev_search`) would
produce "no match" instead of finding the newest.

**Fix.** Document the invariant in `_rev_search_find`'s docstring:
caller must set `_rev_match_idx` to a sentinel before first call (entry
sets `len(hist)`). Cheaper than re-introducing a defensive clamp.

**Test.** none — documentation-only.

---

### L-IC-5 — `_compute_mode` reads `self.has_class("--bash-mode")` not `_BASH_PREFIX_RE` match — drift risk between class and predicate

**Location:** `widget.py:1060-1074`

**Problem.** `on_text_area_changed` (line 966) computes `_is_bash` from
the regex on cursor-prefix; if different from `has_class`, toggles the
class. `_compute_mode` reads the CSS class, not the regex. There is one
intermediate state per keystroke where the regex result and the class
disagree (after the regex returns, before the class is toggled). The
window is the one Python statement at line 968 → no observable drift in
single-threaded code. But the redundancy (class is derived from regex
result) means any future caller of `_compute_mode` between regex and
toggle would see stale.

**Fix.** Read `_BASH_PREFIX_RE.match(...)` directly in `_compute_mode`,
or assert that `_compute_mode` is never called between regex check and
class toggle. Trivial to forget; recommend the direct read.

**Test.** `test_compute_mode_consistent_with_bash_regex` — set
`text = "!ls"`; do NOT call `on_text_area_changed`; call
`_compute_mode`; assert `InputMode.BASH`. (Currently fails because
class isn't yet toggled.)

---

### L-IC-6 — `context_menu.ContextMenu.show` does not clear `_prev_focus` on dismiss — stale focus ref persists across reopens

**Location:** `context_menu.py:139-143, 321-354`

**Problem.** `self._prev_focus` is set to the focused widget on each
`show()`; never cleared on `dismiss_overlay`. After dismiss, the
reference is held until the next `show()`. If `_prev_focus` was a
transient widget (e.g. a mounted overlay item) that has since been
removed, the WeakRef-via-Widget attribute keeps a strong ref alive.

**Fix.** Clear `self._prev_focus = None` at the end of
`dismiss_overlay`. Same for `_opener_browse_target`.

**Test.** `test_context_menu_dismiss_clears_focus_refs` — open + dismiss
menu; assert `_prev_focus is None` and `_opener_browse_target is None`.

---

### L-IC-7 — `_AutocompleteMixin.action_accept_autocomplete` uses raw codepoint slicing for path insert; breaks emoji in path completion accept

**Location:** `_autocomplete.py:275-290`

**Problem.** `self.value[trig.start:prefix_end]`, `self.value[:trig.start]`,
`self.value[self.cursor_position:]` all use codepoint slicing. For a
path that contains a multi-codepoint character (filenames CAN contain
emoji on macOS APFS), the splice points fall at the wrong boundary.
Same root cause as H-IC-3.

**Fix.** Use `grapheme_slice` / `grapheme_len` consistently. See H-IC-3.

**Test.** `test_action_accept_autocomplete_emoji_filename` — path
candidate with emoji in `display`; accept; assert resulting `value`
preserves the emoji intact.

---

### L-IC-8 — `_save_to_history` `_self._history.pop()` rollback assumes append-only history mutation since the failed write was scheduled — fragile under future concurrent paths

**Location:** `_history.py:174-181`

**Problem.** `_rollback` blindly pops the tail and re-inserts. This is
correct ONLY because (a) `_save_to_history` is the only path that
mutates `self._history` between schedule and rollback, and (b)
`exclusive=True` cancels prior workers. Both assumptions are implicit.
A future feature that adds a `clear_history()` action would silently
break the rollback.

**Fix.** Match-and-pop by identity: only pop if `self._history[-1] ==
_text_cap`; otherwise log and skip. Cheap, defensive.

**Test.** `test_rollback_skips_when_tail_mismatch` — schedule save;
mutate `self._history` to end with a different entry; trigger OSError;
assert `_history` unchanged.

---

### L-IC-9 — `_HistoryMixin._save_to_history` does not clamp `self._history` to `_MAX_HISTORY` before serialising — file grows unbounded if user disables dedup

**Location:** `_history.py:120-138`

**Problem.** `_load_history` clamps to `_MAX_HISTORY` (line 108), but
`_save_to_history` doesn't. The in-memory list grows past the cap until
next process restart, and the on-disk payload includes all of them. On
the *next* load the clamp prunes; but if the user submits many entries
in one session, the on-disk file can grow well past 5000 entries
between restarts.

**Fix.** After `self._history.append(text)`, do
`if len(self._history) > _MAX_HISTORY: self._history = self._history[-_MAX_HISTORY:]`.

**Test.** `test_save_to_history_clamps_in_memory` — pre-fill with 5000
entries; submit one more; assert `len(self._history) == _MAX_HISTORY`.

---

### L-IC-10 — `_compute_mode` ignores `AssistKind.PICKER` for mode resolution, but documentation in widget docstring says "PICKER falls through to NORMAL" — confusing for readers

**Location:** `widget.py:1068-1073`

**Problem.** The fall-through comment is correct but the structure
makes it look like an oversight: `assist == AssistKind.OVERLAY` is
checked explicitly, PICKER is not. A reader expects symmetry. Concept
doc §MODE table doesn't list PICKER as a mode value — the absence is
intentional. Make it explicit:

```python
# PICKER is intentionally NOT a mode — see composer-concept.md, MODE table.
```

**Fix.** Move the existing comment ABOVE the OVERLAY check so it reads
as "we considered PICKER and chose NORMAL". Pure documentation change.

---

## Summary

- **HIGH (3):** H-IC-1 paste source leak / discarded middle-click;
  H-IC-2 history rollback under stale-worker race; H-IC-3
  cursor_pos grapheme/codepoint mismatch.
- **MEDIUM (12):** subcommand value lowercase, main-thread serialise,
  locked-guard ordering, dym/skill counters not init, codepoint slicing
  in ghost suggestion + rev-apply, O(N²) rev-search match counting,
  clipboard teardown leaks paste-done, partial_json quadratic seek,
  dym hint allocation per keystroke, sync history load, _paste_in_flight
  released too early, broad except in PICKER rollback.
- **LOW (10):** missing `__init__` fields, fuzzy boundary chars,
  hardcoded fallback drift, defensive doc, mode/regex drift,
  ContextMenu focus-ref leak, accept-autocomplete grapheme,
  rollback identity check, history clamp, PICKER mode comment placement.

**Cross-cutting themes:**
1. **Grapheme vs codepoint slicing** is inconsistent across cursor math,
   ghost suggestion, rev-search apply, and accept. The codebase has
   `grapheme_*` helpers but uses them in only ~30% of the slice sites.
2. **Generation-counter discipline** for stale-callback guards is
   correct in some paths (`_path_search_token`, `_show_token`) but
   missing or lazy-initialised in others (`_dym_generation`,
   `_history_write_gen` proposed in H-IC-2, `_last_skill_hint_*`).
3. **Race-window discipline** around `_paste_in_flight` / `_paste_source`
   is fragile — the contract (who owns the lock, when does it clear)
   should be stated as a comment at the top of `widget.py` near the
   field declarations.

No re-entry / deadlock / single-write-site violations found in the
ASSIST axis — the `_resolve_assist` chokepoint holds.
