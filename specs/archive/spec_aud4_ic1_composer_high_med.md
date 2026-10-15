# Composer + Input — AUD4-IC1 Spec (HIGH + MED)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-CMP-1..4, M-CMP-1..15 (from `audit_2026_05_18_v2/partial_input_composer.md`)
**Test file:** `tests/tui/test_aud4_ic1_fixes.py`
**Estimated tests:** ~37
**Canonical doc:** `docs/composer-concept.md` v1.5 (ASSIST single-write-site invariant cited where relevant)

---

## Summary

Close 19 composer issues: four HIGHs (paste-lock regression that re-opens
H-IC-1, history-suggestion O(N·history) per-keystroke scan, history worker
success-path stale-overwrite race, and an `_update_autocomplete` re-entry
masked only by accident) plus 15 MEDs covering ASSIST single-write-site
ordering, paste discriminator races, rev-search semantics, slash/path
overlay accept paths, context-menu token guards, and slash subcommand
regex coverage.

LOW-only items (cosmetic, doc drift, micro-perf) split to AUD4-IC2.

---

## H-CMP-1 — `_on_paste` releases `_paste_in_flight` too early; reopens H-IC-1 paste-lock race

### Problem

`hermes_cli/tui/input/widget.py:887-911`

```python
async def _on_paste(self, event: events.Paste) -> None:
    self._paste_source = "clipboard"           # line 890
    self._paste_in_flight = False              # line 891  <-- BUG
    try:
        resolution = resolve_dropped_paths(event.text, multi_line=True)
    ...
    await super()._on_paste(event)             # line 910
    self._paste_source = None                  # line 911 (H-IC-1 fix)
```

The H-IC-1 contract (AUD3-IC): the in-flight middle-click subprocess
result must be locked out (`_paste_in_flight = True`) until
`_handle_paste_result` releases it. M-IC-2 then refined the mechanism so
the *source* (`_paste_source`) discriminates the lock owner: when the
clipboard path overrides a pending middle-click, the orphan callback
sees `_paste_source != "middleclick"` and discards itself.

Line 891 (`_paste_in_flight = False`) is "belt-and-braces" defeating the
lock entirely: between the assignment at line 891 and the
`await super()._on_paste(event)` returning at line 910, a *second*
middle-click `_on_click` (`widget.py:310`) sees `_paste_in_flight is False`,
passes the guard, and dispatches a second `safe_run`. The original
in-flight subprocess returns to `_handle_paste_result`, sees
`_paste_source != "middleclick"` (we set it to "clipboard"), discards
itself — good. But the **second** subprocess that we just spawned then
returns, sees `_paste_source` is whatever the second `_on_paste`/clipboard
flow has left it as, and either commits a stale paste or races
`insert_text` with the in-progress `await super()._on_paste(event)`.

The discriminator-based override is correct; the early lock release is
redundant **and** harmful — it converts a 1-paste-at-a-time invariant
back into "any number of subprocesses in flight".

### Fix

In `_on_paste` (`widget.py:887-911`), delete line 891:

```python
async def _on_paste(self, event: events.Paste) -> None:
    """Intercept terminal drag-and-drop before TextArea inserts raw path text."""
    # M-IC-2: flip source FIRST so any in-flight middle-click callback no-ops when it fires.
    # H-CMP-1: do NOT clear _paste_in_flight here — the source discriminator alone
    # neutralises the orphan middle-click callback; clearing the lock would re-admit
    # a second middle-click subprocess and re-open the H-IC-1 race.
    self._paste_source = "clipboard"
    try:
        ...
    await super()._on_paste(event)
    self._paste_source = None
```

The lock is released by whichever `_handle_paste_result` invocation runs
last (it sees `_paste_source != "middleclick"`, takes the `was_cancelled`
branch at line 329, and clears `_paste_in_flight = False`).

ASSIST single-write-site (composer-concept.md §3) is preserved: only
`_resolve_assist` writes `assist`; this fix touches `_paste_*` lock
state, not ASSIST.

### Behavior table

| Sequence                                       | `_paste_in_flight` after | `_paste_source` after | Insert calls |
|------------------------------------------------|--------------------------|-----------------------|--------------|
| middle-click → result                          | False                    | None                  | 1            |
| middle-click → terminal paste → result(MC) → super done | False           | None                  | 1 (clipboard only) |
| middle-click → terminal paste → second MC blocked → super done → result(MC) | False | None | 1 (clipboard only) |

### Tests (4)

- `test_clipboard_paste_does_not_clear_paste_in_flight` — set
  `_paste_in_flight = True, _paste_source = "middleclick"`; dispatch
  `_on_paste`; before `super()._on_paste` returns, assert
  `_paste_in_flight is True`.
- `test_second_middleclick_blocked_during_clipboard_paste` — same
  setup; while `_on_paste` is awaiting, simulate `_on_click` middle
  button; assert `safe_run` was **not** called a second time (guard at
  line 310 sees lock held).
- `test_orphan_middleclick_result_discarded` — `_paste_source = "middleclick"`,
  `_paste_in_flight = True`; run `_on_paste` (sets source to "clipboard");
  invoke `_handle_paste_result("orphan")`; assert `insert_text` not
  called and `_paste_in_flight` is False at end.
- `test_single_insert_when_clipboard_overrides_middleclick` — full
  end-to-end with both flows; assert exactly **one** `insert_text` lands
  (the clipboard payload from `super()._on_paste`).

---

## H-CMP-2 — `update_suggestion` O(N·history) prefix scan with per-entry split allocates ~1M chars per keystroke at cap

### Problem

`hermes_cli/tui/input/_history.py:609-682`

The scan loop:

```python
for entry in reversed(self._history):                              # line 676
    if entry.startswith(current) and entry != current:
        _apply_assist(self, AssistKind.GHOST, entry[len(current):])
        ...
# multi-line branch:
for entry in reversed(self._history):                              # line 653
    entry_last = entry.split("\n")[-1] if "\n" in entry else entry  # alloc per iteration
    if entry_last.startswith(last_line) and entry_last != last_line:
        ...
```

Called from `widget.py:988` (`on_text_area_changed`). With
`_MAX_HISTORY = 5000` and average entry ~200 chars, each keystroke
scans up to 5000 entries and `.split("\n")` allocates a list per entry
in the multi-line branch.

No perf budget guard. The autocomplete budget docstring (4ms) is
scoped to `_update_autocomplete`; `update_suggestion` is uncapped.

### Fix

Three changes in `_history.py`:

1. **Early length skip.** Before `startswith`, skip entries shorter than
   `current` / `last_line`. `len()` is O(1) on `str`.

   ```python
   _need = len(current)
   for entry in reversed(self._history):
       if len(entry) <= _need:
           continue
       if entry.startswith(current):
           _apply_assist(self, AssistKind.GHOST, entry[_need:])
           ...
   ```

2. **Cached last-line index.** Maintain `_history_last_lines: list[str]`
   parallel to `_history`, populated when entries are appended
   (`_save_to_history` line 162) and loaded (`_apply` line 121, and the
   list-clamp at line 165). Multi-line branch reads from the cache:

   ```python
   for idx, entry_last in enumerate(reversed(self._history_last_lines)):
       if len(entry_last) <= len(last_line):
           continue
       if entry_last.startswith(last_line):
           _apply_assist(self, AssistKind.GHOST, entry_last[len(last_line):])
           ...
   ```

   Wherever `self._history` is mutated, update `_history_last_lines` in
   the same statement (extract helper `_compute_last_line(entry)` =
   `entry.rsplit("\n", 1)[-1]`).

3. **Perf budget probe.** Wrap the call from `widget.py:988`:

   ```python
   from hermes_cli.tui.services import perf
   with perf.measure("update_suggestion", budget_ms=2.0, silent=True):
       self.update_suggestion()
   ```

   (silent=True means no toast; regressions surface in perf log.)

### Behavior table

| History size | Keystroke cost (before) | Keystroke cost (after) |
|--------------|-------------------------|------------------------|
| 100          | scan all                | early-out on most      |
| 5000, multi-line | ~1M chars + 5k splits | ~5k len-checks + few startswith |

### Tests (5)

- `test_update_suggestion_early_length_skip` — 1000 history entries all
  shorter than current text; assert no `startswith` is called (patch
  `str.startswith` via subclass + count).
- `test_history_last_lines_kept_in_sync` — `_save_to_history("a\nb")`;
  assert `_history_last_lines[-1] == "b"`.
- `test_history_last_lines_load_path` — invoke `_load_history` with a
  fixture file; assert `len(_history_last_lines) == len(_history)`.
- `test_history_last_lines_clamp_after_max` — append until
  `_MAX_HISTORY+1`; assert both lists clamp to `_MAX_HISTORY` together.
- `test_update_suggestion_perf_budget_logged` — patch `perf.measure`;
  trigger keystroke; assert called with `budget_ms=2.0`.

---

## H-CMP-3 — `_save_to_history` success path has no generation guard; stale worker can overwrite newer disk state

### Problem

`hermes_cli/tui/input/_history.py:142-247`

The H-IC-2 fix added `_history_write_gen` (line 151) and a stale-gen
guard in the **rollback** closure (line 201). The **success path**
(`os.replace(tmp_path, _HISTORY_FILE)` at line 187) has no equivalent
check. With `exclusive=True, group="history-save"`, Textual cancels the
prior worker at its `is_cancelled` checkpoints — but `os.replace` is an
atomic syscall with no checkpoint inside it.

Scenario:
1. Worker A starts; takes `_snapshot_A = list(_self._history)` (state S1).
2. User adds entry → worker B scheduled, snapshot S2.
3. Worker B reaches `os.replace` first (e.g. lighter payload, OS
   scheduling) and writes S2 to disk.
4. Worker A, already past any cancel checkpoint, runs `os.replace` with
   S1's payload. Disk now contains S1, missing B's entry.

In-memory state retains B (no rollback fires); on the next session load
(`_load_history`), the user sees a regressed history.

### Fix

Capture `_gen_cap` at scheduling (already present, line 152) and check
it inside the worker **immediately before** `os.replace`. Since the
check must read `_self._history_write_gen` from the worker thread, use
`safe_call_from_thread` to marshal a fast read, OR (simpler) write
both `_history_write_gen` and a private `_history_disk_gen` accessed
under a `threading.Lock`:

```python
import threading
...
class _InputMixinHistory:
    def __init__(...):
        self._history_write_gen = 0
        self._history_disk_lock = threading.Lock()
```

Inside `_write_fn`, just before `os.replace`:

```python
with _self._history_disk_lock:
    if _self._history_write_gen != _gen_cap:
        # newer worker scheduled; abandon this write
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:  # il-ex-1-exempt: best-effort tmp cleanup; nothing to recover
                pass
        _log.debug("history write skipped: stale gen=%d (current=%d)",
                   _gen_cap, _self._history_write_gen)
        return
    os.replace(tmp_path, _HISTORY_FILE)
```

The lock ensures that if worker A holds it during `os.replace`,
worker B's gen-bump is invisible until A finishes — but A's check
runs *under* the lock too, so B's bump (which happens on main thread
in `_save_to_history`) is sequenced via the GIL + lock acquisition order.
Net: only the highest-`_gen` worker writes to disk; older workers no-op.

### Tests (3)

- `test_history_write_skips_when_stale_gen` — start `_save_to_history`,
  monkey-patch `os.replace` to first wait on an event; bump
  `_history_write_gen` from main thread; release event; assert
  `os.replace` **not** invoked for the stale worker.
- `test_history_write_commits_when_current_gen` — single save, no
  preemption; assert `os.replace` called and file content matches snapshot.
- `test_history_write_stale_tmp_cleaned` — stale gen path; assert
  `tmp_path` file no longer exists after worker returns.

---

## H-CMP-4 — `_update_autocomplete` re-entry from `action_accept_autocomplete` masked only by accidental trigger-equality

### Problem

`hermes_cli/tui/input/_autocomplete.py:301-308`

```python
prev_loading = self._history_loading
self._history_loading = True
try:
    self.value = new_value         # triggers on_text_area_changed -> _update_autocomplete
    self.cursor_position = new_cursor
finally:
    self._history_loading = prev_loading
self._resolve_assist(AssistKind.NONE)
```

The `_history_loading = True` guard at line 302 short-circuits
`on_text_area_changed`'s history/stash branches (widget.py:918-919) but
does **not** stop `_update_autocomplete()` at line 986 — that line runs
unconditionally. The re-entry is suppressed *only* because the trigger
equality check inside `_update_autocomplete` (autocomplete.py:50) finds
the same trigger context.

But after a slash-accept, the new value typically has trailing space
(`c.command + " "`) which transitions context from SLASH_COMMAND to
NATURAL — different trigger, so the equality guard misses; a real second
`_update_autocomplete` runs. Today it resolves to `AssistKind.NONE`
(same as line 308), so the bug is masked. Any future detector that
opens a different overlay on the accepted text (e.g. PATH_REF on `@foo`)
fires a transient OVERLAY transition between accept-time and line 308,
violating ASSIST single-write-site
(composer-concept.md §3: "exactly one `_resolve_assist` call per user
action").

### Fix

Option (b) per audit: extend the `_history_loading` short-circuit at
`widget.py:986` to also skip `_update_autocomplete`. The
composer-concept treats `_history_loading=True` as a "do nothing
reactive" state (per ASSIST single-write-site, the synthetic write
must not provoke an ASSIST transition).

```python
# widget.py:983-988
self._mode = self._compute_mode()
self._cancel_dym_timer()
if not self._history_loading:  # H-CMP-4: synthetic accept-path writes must not re-enter
    self._update_autocomplete()
    if not self._rev_mode and self.assist is not AssistKind.OVERLAY:
        self.update_suggestion()
```

After the `finally:` at autocomplete.py:307 restores `_history_loading`,
the explicit `self._resolve_assist(AssistKind.NONE)` at line 308 is the
**single** ASSIST write for this user action.

### Behavior table

| Accepted candidate | Re-entry calls to `_update_autocomplete` | ASSIST writes |
|--------------------|------------------------------------------|---------------|
| SlashCandidate     | 0 (was 1, masked)                        | 1 (NONE)      |
| PathCandidate       | 0 (was 1, masked)                        | 1 (NONE)      |
| `@foo` → `@foo ` (PATH_REF on prefix) | 0 (was 1, flicker) | 1 (NONE) |

### Tests (3)

- `test_accept_path_does_not_re_enter_update_autocomplete` —
  patch `_update_autocomplete` with counter; run accept on
  PathCandidate; assert counter incremented exactly **once** (the
  pre-accept call from the user keystroke that opened the overlay).
- `test_accept_slash_single_assist_write` — spy on `_resolve_assist`;
  run accept on SlashCandidate; assert called exactly once with
  `AssistKind.NONE`.
- `test_history_loading_blocks_update_autocomplete_path` — set
  `_history_loading = True`; trigger `on_text_area_changed`; assert
  `_update_autocomplete` not invoked.

---

## M-CMP-1 — `_compute_mode` cursor-prefix slice unnecessary; `_BASH_PREFIX_RE` anchors at position 0

### Problem

`hermes_cli/tui/input/widget.py:1074-1089` and line 980.

`_BASH_PREFIX_RE = re.compile(r"!\w")` (`_constants.py:17`) only matches
at position 0. `_BASH_PREFIX_RE.match(self.value[:self.cursor_position])`
slices needlessly — `match` already anchors at start. `cursor_position`
is a derived property that walks `self.text.split("\n")` (O(N) in line
count).

### Fix

```python
# widget.py:980, 1081
_is_bash = bool(_BASH_PREFIX_RE.match(self.value))
```

Drop the `:cursor_position` slice in both sites.

### Tests (2)

- `test_compute_mode_no_cursor_position_call` — patch `cursor_position`
  property; trigger `_compute_mode`; assert property accessed 0 times.
- `test_bash_detection_unchanged` — `!ls`, `! ls`, `!important`,
  empty string; assert detection matches prior behaviour
  (`!ls` → True, `! ls` → False, `!important` → True).

---

## M-CMP-2 — `_handle_paste_result` mutates `_paste_source` before exit checks; ordering smell

### Problem

`hermes_cli/tui/input/widget.py:323-337`

```python
was_cancelled = self._paste_source != "middleclick"   # line 327
self._paste_source = None                             # line 328
if was_cancelled:
    self._paste_in_flight = False
    return
if not self.is_mounted or self.disabled:              # line 333
    self._paste_in_flight = False
    return
```

`_paste_source` is nulled (line 328) before mount/disabled checks. If a
concurrent `_on_paste` runs in this window (e.g. on a re-mount path),
it sees `_paste_source is None` but `_paste_in_flight` still True until
line 334 — inconsistent state.

### Fix

Probe-then-exit-then-mutate:

```python
def _handle_paste_result(self, out: str) -> None:
    prev_source = self._paste_source
    if not self.is_mounted or self.disabled:
        # do not commit; preserve lock state so the owning paste flow can clean up
        return
    was_cancelled = prev_source != "middleclick"
    self._paste_source = None
    if was_cancelled:
        self._paste_in_flight = False
        _log.debug("middle-click paste result discarded: cancelled by overriding paste")
        return
    self.insert_text(out)
    self._paste_in_flight = False
```

Note: the early-return on `disabled` no longer clears `_paste_in_flight`
or `_paste_source`. That is intentional — the owning paste path (the
one that set the lock) must release it; an unrelated lifecycle event
(disable) does not.

### Tests (2)

- `test_handle_paste_result_disabled_preserves_lock_state` — set
  `_paste_in_flight=True, _paste_source="middleclick"`,
  `disabled=True`; call `_handle_paste_result("x")`; assert both
  unchanged.
- `test_handle_paste_result_cancelled_clears_state` — set
  `_paste_source="clipboard"` (was overridden); call result; assert
  `_paste_source is None`, `_paste_in_flight is False`,
  `insert_text` not called.

---

## M-CMP-3 — `_path_search_token` bump must precede `_path_overlay_pending = False` to invalidate races

### Problem

`hermes_cli/tui/input/widget.py:521-524` (and same pattern at lines
540-544, 96-97).

```python
self._path_overlay_pending = False   # line 521
self._path_search_token += 1         # line 522
```

The worker's batch key includes the token (line 242:
`f"{token}:{request.batch_key}"`). If a batch arrives between lines 521
and 522, the token-equality check in `on_path_search_provider_batch`
(line 298) still passes (token unchanged) and `_path_overlay_pending`
is already False — the batch dispatches without the intended late-arrival
gate.

### Fix

Reorder: bump token **first**, then clear `_path_overlay_pending`. Apply
at all three sites:

```python
# widget.py:521-524 (_resolve_assist NONE branch)
self._path_search_token += 1
self._path_overlay_pending = False

# widget.py:540-544 (_resolve_assist OVERLAY entry)
self._path_search_token += 1
self._path_overlay_pending = ...

# hermes_cli/tui/input/_path_completion.py:86-97 (_hide_completion_overlay)
self._path_search_token += 1
self._path_overlay_pending = False
```

### Tests (2)

- `test_path_overlay_token_bumps_before_pending_clear` — patch both
  attributes with property mocks that log writes; trigger
  `_resolve_assist(AssistKind.NONE)`; assert token write precedes
  pending-flag write.
- `test_late_batch_dropped_by_token_check` — schedule a worker batch;
  before its `on_path_search_provider_batch` runs, call
  `_resolve_assist(AssistKind.NONE)`; dispatch the batch; assert
  `_push_to_list` not called.

---

## M-CMP-4 — `_rev_apply_match`'s `find` returns first occurrence; documented bash-mimic

### Problem

`hermes_cli/tui/input/_history.py:378-379`

`entry.find(query)` returns the first occurrence. For entries with
multiple matches, cycling through history shows only the first match
position. Bash's reverse-i-search does the same — this is intended
behaviour, not a bug, but undocumented.

### Fix

Add a doc comment at line 378 — no behaviour change:

```python
# M-CMP-4: bash-rev-search-mimic — first occurrence wins. Multi-match entries
# show the leftmost match; user refines the query to disambiguate.
pos = entry.find(query)
```

### Tests (1)

- `test_rev_apply_first_occurrence_documented` — entry `"a x b x c"`,
  query `"x"`; assert prefix `"a "` and suffix `" b x c"`. Test name
  encodes the documented behaviour.

---

## M-CMP-5 — `_rev_apply_match` `.index(idx)` is O(N); list is monotonic — use `bisect`

### Problem

`hermes_cli/tui/input/_history.py:399-403`

`_rev_match_positions` is built monotonically (`enumerate` filter at
line 519). `.index(idx)` is O(N). With 200 matches in a 5000-entry
history, each rev-search keystroke does up to 200 comparisons.

### Fix

```python
import bisect
...
ordinal = bisect.bisect_left(self._rev_match_positions, idx)
# defensive: confirm position holds (idx must be present by construction)
if ordinal == len(self._rev_match_positions) or self._rev_match_positions[ordinal] != idx:
    _log.warning("rev_apply_match: idx=%d not in positions; falling back to linear scan", idx)
    ordinal = self._rev_match_positions.index(idx)
```

### Tests (2)

- `test_rev_apply_match_uses_bisect` — patch `list.index` to raise if
  called; positions `[0, 5, 10, 20]`, idx=10; assert ordinal=2 returned.
- `test_rev_apply_match_fallback_on_inconsistency` — positions
  `[0, 5, 10]`, idx=7 (not present); assert warning logged and linear
  scan attempted (and raises ValueError).

---

## M-CMP-6 — Slash overlay accept path discards prefix; assert `trig.start == 1`

### Problem

`hermes_cli/tui/input/_autocomplete.py:267-274`

Slash branch implicitly sets `before = ""` (no prefix preservation).
The `_SLASH_RE` anchors `^/` so `trig.start` is always `1`, making this
safe today — but the assumption is unexercised.

### Fix

Add an explicit assert at line 267 to encode the contract:

```python
if isinstance(c, SlashCandidate):
    assert trig.start == 1, f"slash accept: trig.start={trig.start}, expected 1"
    after = self.value[self.cursor_position:]
    ...
```

### Tests (1)

- `test_slash_accept_asserts_trig_start_one` — synthesise a
  SlashCandidate with `trig.start=5`; assert `AssertionError` raised
  from `action_accept_autocomplete`.

---

## M-CMP-7 — Path completion list cleared before batch arrives; user sees empty list mid-debounce

### Problem

`hermes_cli/tui/input/_path_completion.py:248-257` (`_fire_path_search`).

`self._push_to_list([])` is called at the debounce-fire moment (line
251) — before the worker's first batch arrives. The list is empty for
the ~50ms first-batch latency. The doc comment at line 274-275 claims
selection is preserved across keystrokes; clearing here breaks the
intent.

### Fix

First, add a `batch_index` field to `PathSearchProvider.Batch` in
`hermes_cli/tui/path_search.py:84-97`:

```python
class Batch(Message):
    """Carries a slice of path candidates from the background walker."""
    __slots__ = ("query", "batch", "final", "batch_index")

    def __init__(
        self,
        query: str,
        batch: list[PathCandidate],
        final: bool,
        batch_index: int,  # NEW: track which batch this is in a multi-batch sequence
    ) -> None:
        super().__init__()
        self.query = query
        self.batch = batch
        self.final = final
        self.batch_index = batch_index
```

Callers of `Batch()` in the `search()` worker must pass `batch_index`
starting at 0 and incrementing for each batch emitted in a single search query.

Then, move the clear into `on_path_search_provider_batch` at the *first*
batch boundary (when `message.batch_index == 0`):

```python
# _path_completion.py: on_path_search_provider_batch
if message.batch_index == 0:
    # M-CMP-7: clear stale items at the first batch boundary, not at debounce-fire
    self._push_to_list([])
# then push new batch items
```

Remove `self._push_to_list([])` from `_fire_path_search` line 251.

### Tests (2)

- `test_path_list_not_cleared_at_debounce_fire` — populate list with
  prior batch; trigger `_fire_path_search` for new query; assert items
  still populated until first batch arrives.
- `test_path_list_cleared_at_first_batch` — dispatch
  `on_path_search_provider_batch` with `batch_index=0`; assert
  `_push_to_list` called with `[]` exactly once.

---

## M-CMP-8 — `cwd_strip.strip_cwd` documentation hardening (no code fix)

### Problem

`hermes_cli/tui/cwd_strip.py:18-31`

The `__HERMES_CWD_<hex>__...__HERMES_CWD_<hex>__` regex matches anywhere
in output. A model/user-pasted token sequence can spoof CWD. Callers
must not use the returned cwd for filesystem-side-effecting actions
without independent validation.

### Fix

Add a module-level docstring caveat to `cwd_strip.py`:

```python
"""Strip Hermes CWD-update sentinel tokens from agent output.

The returned cwd is **advisory** — never use it for filesystem-side-effecting
actions (e.g. resolving `cd` paths) without independent validation. The
sentinel token has no authentication; a model or pasted chat content can
spoof the sequence. Callers that mutate state on cwd changes must verify
the path against an allow-list or HMAC the token at the source.
"""
```

Audit `strip_cwd` call sites (`rg "strip_cwd\(" hermes_cli/`) and confirm
no caller side-effects on the returned cwd. Document any findings in the
test.

### Tests (1)

- `test_strip_cwd_caller_audit_no_side_effects` — `rg` for `strip_cwd(`;
  for each call site, assert (manually-verified list in the test) that
  the returned cwd is used only for display, not for `cd`/`open`/etc.
  The test fails if `rg` finds a new call site not in the allow-list,
  forcing future authors to confirm.

---

## M-CMP-9 — `_save_to_history` synchronous-fallback rollback ignores `_MAX_HISTORY` clamp

### Problem

`hermes_cli/tui/input/_history.py:231-247`

If `run_worker` raises at scheduling (line 231), rollback at lines
238-247 pops the tail and reinserts `_removed_idx`. But the append at
line 162 may have triggered the clamp at line 164-165 (drops the head
entry). Rollback does not restore the dropped head.

### Fix

Snapshot the pre-append list before the append, restore on scheduling
failure:

```python
# _history.py:160-165
_prev_history_idx = self._history_idx
self._history_idx = -1
_pre_clamp_snapshot = list(self._history)  # M-CMP-9: capture for sync-fallback rollback
self._history.append(text)
if len(self._history) > _MAX_HISTORY:
    self._history = self._history[-_MAX_HISTORY:]
```

In the except (line 231-247):

```python
except Exception:
    _log.warning("history write worker scheduling failed; rolling back in-memory mutation", exc_info=True)
    self._history = _pre_clamp_snapshot  # M-CMP-9: restore full pre-append state including clamp-dropped head
    self._history_idx = _prev_history_idx
```

Drop the per-element pop/insert rollback in the sync-fallback path
(superseded by the full-snapshot restore).

### Tests (2)

- `test_sync_fallback_rollback_restores_clamped_head` — fill history to
  `_MAX_HISTORY`; record first entry; monkey-patch `run_worker` to
  raise; call `_save_to_history("new")`; assert first entry preserved
  AND `len(_history) == _MAX_HISTORY` (i.e. "new" not committed).
- `test_sync_fallback_rollback_no_dedup_drift` — fill history with
  unique entries; insert a duplicate; force scheduling failure; assert
  the duplicate's original position is restored.

---

## M-CMP-10 — `_rev_search_find` "had_match" sentinel uses stale `_rev_match_idx` instead of current positions

### Problem

`hermes_cli/tui/input/_history.py:546-562`

```python
had_match = 0 <= self._rev_match_idx < len(self._history)  # line 546
```

This reflects whether a *prior* search resolved to a valid idx. After
editing the query to one with zero matches, the prior idx may still be
in range, so the hint reads "no more matches" (cycling) when it should
read "no match" (zero hits for current query).

### Fix

```python
had_match = bool(self._rev_match_positions)  # M-CMP-10: zero positions => zero matches for current query
```

### Tests (2)

- `test_rev_search_no_match_hint_for_empty_query` — query `"x"` matches
  3 entries; cycle past end; edit query to `"zzzzz"`; assert hint
  message contains "no match" not "no more matches".
- `test_rev_search_no_more_matches_when_positions_non_empty` — query
  matches 2 entries; cycle past second; assert hint contains "no more
  matches" (cycle boundary, not zero-hit).

---

## M-CMP-11 — file-drop detection runs after `_sync_height_to_content`; one-frame layout flash

### Problem

`hermes_cli/tui/input/widget.py:915-953`

`_sync_height_to_content` (line 917) runs first; if the dropped text is
multi-line, the widget briefly grows then reverts when the file-drop
branch (lines 937-953) clears the text. Visible one-frame flash.

### Fix

Move the file-drop detection block (lines 937-953) ahead of
`_sync_height_to_content` at line 917. Detection is a regex on the head
of the text — cheap relative to layout.

```python
def on_text_area_changed(self, event: TextArea.Changed) -> None:
    # M-CMP-11: detect file-drop BEFORE layout sync to avoid a transient multi-row flash
    raw = self.text
    if detect_file_drop_text(raw):
        # ... existing handling (now at top)
        return
    self._sync_height_to_content()
    if self._sanitizing:
        return
    ...
```

### Tests (2)

- `test_file_drop_detected_before_layout_sync` — patch
  `_sync_height_to_content` with counter; paste multi-line file path;
  assert counter is 0 (detection short-circuits before sync).
- `test_non_file_drop_still_runs_layout_sync` — paste plain multi-line
  text; assert `_sync_height_to_content` called.

---

## M-CMP-12 — `_idle_placeholder` not refreshed on skin-change

### Problem

`hermes_cli/tui/input/widget.py:404-409` and `on_resize` line 294.

Placeholder refresh fires only on `on_resize`. If a skin update changes
the placeholder text without a resize, narrow form persists at wide
widths.

### Fix

Wire `_refresh_placeholder` into the skin-change subscriber. The
skin-change hook is `ThemeService._refresh_runtime_skin_consumers`
(per `feedback_textual_theme_reactive.md`). Add the composer widget as
a consumer via `_inject_bash_prefix_style`'s sibling registration:

```python
# widget.py: in on_mount or _register_skin_consumer
self.app._svc_theme.register_skin_consumer(self._refresh_placeholder)
```

Verify the consumer registry uses `WeakMethod` to avoid widget leaks
(per AUD3-AL M-AL-N — `_skin_consumers` pruning).

### Tests (2)

- `test_placeholder_refresh_on_skin_change` — mock skin change; assert
  `_refresh_placeholder` invoked.
- `test_placeholder_consumer_uses_weakmethod` — register consumer;
  delete widget; trigger skin change; assert no exception and consumer
  list is pruned.

---

## M-CMP-13 — Context-menu `show()` token guard missing immediately before `--visible` mount

### Problem

`hermes_cli/tui/context_menu.py:210-308`

`show` checks `_show_token` at lines 267 and 294 — both before the final
mount step at lines 307-308 (`add_class("--visible")`, `self.focus()`).
A `dismiss_overlay` (line 331) that bumps `_show_token` between line
294 and line 307 has no effect; the menu becomes visible with no modal
stack entry.

### Fix

Add a third token check immediately before line 307:

```python
# context_menu.py: just before add_class("--visible")
if self._show_token != token:
    _log.debug("context_menu.show aborted at final mount: stale token")
    return
self.add_class("--visible")
self.focus()
```

### Tests (1)

- `test_context_menu_dismiss_before_visible_aborts_show` — start
  `show()` coroutine; intercept just before the final token check;
  call `dismiss_overlay`; resume; assert menu does NOT have
  `--visible` class.

---

## M-CMP-14 — Slash subcommand regex rejects fragments containing `.`

### Problem

`hermes_cli/tui/input/completion_context.py:57`

```python
_SLASH_SUBCMD_RE = r"^/([\w-]+)\s+([\w-]*)$"
```

A model name like `claude-3.5-sonnet` contains `.` (not in `\w` or
`-`), so `/model claude-3.5` falls back to SLASH_COMMAND instead of
SLASH_SUBCOMMAND, missing the completion overlay.

### Fix

```python
_SLASH_SUBCMD_RE = r"^/([\w-]+)\s+([\w.\-]*)$"
```

### Tests (2)

- `test_slash_subcmd_accepts_dot_in_fragment` — `detect_context("/model claude-3.5")`;
  assert returns `SLASH_SUBCOMMAND` with fragment `"claude-3.5"`.
- `test_slash_subcmd_still_rejects_space_in_fragment` — `detect_context("/model foo bar")`;
  assert does NOT match SLASH_SUBCOMMAND (fragment `"foo"` only, or
  fallback).

---

## M-CMP-15 — `parse_slash_command` bare-`/` does not call `flash_fn`; inconsistent feedback

### Problem

`hermes_cli/tui/services/_slash_parse.py:35-44`

Bare `/` logs a warning but does not flash. The shlex-fallback path
(lines 40-44) flashes. Both are user-input errors; only one surfaces.

### Fix

Add a flash for the bare-`/` case:

```python
# _slash_parse.py:35-37
if raw.strip() == "/":
    _log.debug("parse_slash_command: bare '/' with no command")
    if flash_fn is not None:
        flash_fn("Type a command after /", 1.5)
    return None
```

### Tests (1)

- `test_bare_slash_calls_flash_fn` — `parse_slash_command("/", flash_fn=mock)`;
  assert `mock` called once with a non-empty hint and a duration.

---

## Implementation order

1. **H-CMP-1** first — most user-visible, single-line delete, no dependencies. Blocks any regression test against the H-IC-1 contract.
2. **H-CMP-3** — disk-write correctness; independent.
3. **H-CMP-2** — needs `_history_last_lines` field added; touches `_save_to_history` + `_load_history`. Conflicts with M-CMP-9 (both modify `_save_to_history`) — do M-CMP-9 in the same commit.
4. **H-CMP-4** — small widget.py change; preserves ASSIST single-write-site invariant.
5. **M-CMP-1, M-CMP-2, M-CMP-3** — widget.py refactor batch.
6. **M-CMP-7, M-CMP-13** — overlay/menu token guards.
7. **M-CMP-4, M-CMP-5, M-CMP-6, M-CMP-10** — `_history.py` + `_autocomplete.py` semantics.
8. **M-CMP-8, M-CMP-11, M-CMP-12, M-CMP-14, M-CMP-15** — independent, batch last.

---

## Test file layout

```python
# tests/tui/test_aud4_ic1_fixes.py

class TestHCMP1PasteLock: ...          # 4 tests
class TestHCMP2HistoryScanPerf: ...    # 5 tests
class TestHCMP3HistoryWriteGen: ...    # 3 tests
class TestHCMP4AutocompleteReentry: ... # 3 tests
class TestMCMP1ComputeMode: ...        # 2 tests
class TestMCMP2PasteResultOrdering: ... # 2 tests
class TestMCMP3PathTokenOrdering: ...  # 2 tests
class TestMCMP4RevFirstOccurrence: ... # 1 test
class TestMCMP5RevApplyBisect: ...     # 2 tests
class TestMCMP6SlashAcceptAssert: ...  # 1 test
class TestMCMP7PathListClear: ...      # 2 tests
class TestMCMP8CwdStripDocs: ...       # 1 test
class TestMCMP9SyncRollbackClamp: ...  # 2 tests
class TestMCMP10RevSearchSentinel: ... # 2 tests
class TestMCMP11FileDropOrder: ...     # 2 tests
class TestMCMP12PlaceholderSkin: ...   # 2 tests
class TestMCMP13ContextMenuToken: ...  # 1 test
class TestMCMP14SlashSubcmdDot: ...    # 2 tests
class TestMCMP15BareSlashFlash: ...    # 1 test
# Total: 37 tests (estimate; some MED items have 1 test each)
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks.
No full app runs unless the widget requires a mounted DOM.

---

## ASSIST single-write-site invariant references

Per `docs/composer-concept.md` §3 (ASSIST single-write-site):

- **H-CMP-1**: this fix touches `_paste_*` lock state; ASSIST unaffected.
- **H-CMP-4**: directly enforces single-write-site by preventing a re-entrant `_update_autocomplete` from issuing a second ASSIST write inside the same user action.
- **M-CMP-3**: token-bump ordering ensures stale worker batches cannot issue a second ASSIST OVERLAY write after a NONE resolve.
- **M-CMP-7**: list-clear timing — does not affect ASSIST, but preserves the user's mental selection across debounce.
- **M-CMP-13**: context-menu token guard prevents the menu from forcibly mounting outside the ASSIST/Focus state machine.

---

## Exception handling per project rules

All new `except` blocks must either re-raise, log with full traceback,
or carry an explicit `il-ex-1-exempt:` comment with a reason from
`_IL8_JUSTIFICATION_RE`. Specific sites:

- H-CMP-3 stale-tmp cleanup: `except OSError:  # il-ex-1-exempt: best-effort tmp cleanup; nothing to recover`
- M-CMP-5 bisect fallback: `_log.warning(...)` then re-raise via linear scan (which raises ValueError naturally — log + fall through, no swallow).

No bare `except Exception: pass` is introduced.
