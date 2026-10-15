# Streaming — AUD3-ST Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-ST-1..4, M-ST-1..13, L-ST-1..8 (see `aud3_streaming.md`)
**Test file:** `tests/tui/test_aud3_st_fixes.py`
**Estimated tests:** ~32

---

## Summary

Close the 25 issues AUD3 found in the streaming + content-rendering pipeline:
preserve prose log content on tail rewrite (I-3), deduplicate the
emoji-shortcode strip helper, harden `commit_paragraph` return-value contract,
serialise `play_effects_async` busy-check, and clean up MED/LOW threading,
naming, and dead-code findings. No new concept clauses.

---

## H-ST-1 — `_apply_write_to_log` drops prose outside 32-tail window

### Problem

`_apply_write_to_log` (`response_flow.py:1251-1272`) contains a tail-window
partial-rewrite branch that fires when
`logical_index >= len(self._log_texts) - 32`. When that branch runs and there
are no inline-image lines in the tail (`has_inline_in_tail` is False), it
calls `self._prose_log.clear()` (line 1269) then re-emits only
`_log_texts[tail_start:]` — the last 32 entries. Lines older than the
32-tail are removed from the rendered `RichLog` while `_log_texts` still
holds them. This breaks I-3 (parallel tracking): the rendered widget shows
fewer lines than `_logical_index` / `len(_log_texts)` indicate, so any
subsequent scroll-up, reflow replay, or `get_selection` over earlier indices
reads inconsistent state.

The comment at line 1254 ("Earlier entries are already scrolled off screen;
no clear needed") is self-contradicting — it acknowledges that `clear()` is
not needed but clear() is called anyway.

Note: when `has_inline_in_tail` is True, the code already takes the safe path
(`_rewrite_text_at`) and does NOT call `clear()`. The bug is confined to the
`not has_inline_in_tail` sub-branch.

### Fix

In the `not has_inline_in_tail` sub-branch (line 1268-1272): replace the
`self._prose_log.clear()` + tail-only re-emit with a full replay from
`_log_texts[0:]` (matching what the deep-rewrite path at line 1282-1284
already does). The `clear()` + full-replay approach keeps the method simple
and avoids the need to introduce `_prose_log.lines[idx]` mutation which is
not part of `CopyableRichLog`'s public API. The fix is one-line: change
`_log_texts[tail_start:]` to `_log_texts` (and `_log_plains[tail_start:]` to
`_log_plains`).

Exact change site: `response_flow.py:1270` — change
`zip(self._log_texts[tail_start:], self._log_plains[tail_start:])` to
`zip(self._log_texts, self._log_plains)`.

### Tests (4)

- `test_aud3_st1_full_log_preserved_after_rewrite` — build engine with
  `CopyableRichLog` stub; commit 64 prose paragraphs so
  `len(_log_texts) == 64`; trigger `_apply_write_to_log(63, ...)` (tail
  rewrite, no inline lines in log); assert stub received 64 `write_with_source`
  calls on replay (not 32).
- `test_aud3_st1_visible_count_matches_log_texts` — same setup; after
  rewrite assert `len(_log_texts) == stub.write_count` (rendered line count
  equals engine's tracking arrays).
- `test_aud3_st1_no_spurious_clear_when_inline_absent` — patch
  `CopyableRichLog.clear`; commit 40 prose paragraphs (no inline lines);
  trigger tail rewrite; assert `clear.call_count == 1` (the one clear() at
  start of replay is expected) and `write_with_source.call_count == 40`.
- `test_aud3_st1_rewrite_at_boundary` — rewrite triggered at index 31
  (boundary: `len(_log_texts) - 32 == 0`) replays all rows 0..31 (32 rows),
  not just the single last row.

---

## H-ST-2 — emoji-shortcode strip duplicated between `response_flow.py` and `_dedup_utils.py`

### Problem

The following symbols are defined in **both** files with a literal "keep in
sync" comment in `_dedup_utils.py:13-14`:

- `response_flow.py:172` — `_EMOJI_RE`
- `response_flow.py:176-178` — `_strip_trailing_emoji_shortcodes` (with
  `@lru_cache(maxsize=512)`)
- `response_flow.py:252-259` — `_EMOJI_BASE`, `_EMOJI_MOD`,
  `_TRAILING_EMOJI_RE`, `_normalise_trailing_emoji`

- `_dedup_utils.py:15` — `_EMOJI_RE`
- `_dedup_utils.py:17-19` — `_EMOJI_BASE`, `_EMOJI_MOD`, `_TRAILING_EMOJI_RE`
- `_dedup_utils.py:23-29` — `_normalise_trailing_emoji`,
  `_strip_trailing_emoji_shortcodes` (with `@lru_cache(maxsize=128)`)

M-SR-6 created `_dedup_utils` to eliminate this drift; the helper then
re-introduced parallel copies. Concept I-2 FM-3 cites mismatched-norm drift
as the dup-class this consolidation closes.

### Fix

1. In `_dedup_utils.py`: bump `_strip_trailing_emoji_shortcodes` cache to
   `maxsize=512` (matching the copy in `response_flow.py`).
2. In `response_flow.py`: delete lines 172-178 (the `_EMOJI_RE` assignment,
   blank lines, `@lru_cache(maxsize=512)` decorator, and the
   `_strip_trailing_emoji_shortcodes` function body). Replace with:
   `from hermes_cli.tui._dedup_utils import (_EMOJI_RE, _strip_trailing_emoji_shortcodes)`
   at the top of the imports section.
3. For lines 252-259 (`_EMOJI_BASE`, `_EMOJI_MOD`, `_TRAILING_EMOJI_RE`,
   `_normalise_trailing_emoji`): these are also used by `_STRAY_ROLE_GLYPH_RE`
   at line 268. Delete lines 252-259 **and** add
   `_EMOJI_BASE, _EMOJI_MOD, _TRAILING_EMOJI_RE, _normalise_trailing_emoji`
   to the import from `_dedup_utils`. Confirm `_STRAY_ROLE_GLYPH_RE` at
   line 266 still compiles (it uses `_EMOJI_BASE` which is now imported from
   `_dedup_utils`).

### Tests (2)

- `test_aud3_st2_single_source_of_truth` — AST walk over
  `response_flow.py`; assert zero `FunctionDef` nodes named
  `_strip_trailing_emoji_shortcodes` and zero `Assign` nodes whose target
  name matches `_EMOJI_RE|_EMOJI_BASE|_EMOJI_MOD|_TRAILING_EMOJI_RE|_normalise_trailing_emoji`.
- `test_aud3_st2_response_flow_imports_from_dedup` — import
  `hermes_cli.tui.response_flow`; assert
  `response_flow._strip_trailing_emoji_shortcodes` is the same object as
  `_dedup_utils._strip_trailing_emoji_shortcodes` (identity check, not just
  equal value).

---

## H-ST-3 — `commit_paragraph` advances index on truthy-but-skipped writes

### Problem

`commit_paragraph` (`response_flow.py:970`) accepts an optional `write_fn`
callable. At line 1073-1075, the result is checked:

```python
result = write_fn(rich_text, plain)
if result is False:
    return False
```

Only an explicit `False` aborts counter advancement. Any other value —
including `None` (which `_DimRichLogProxy.write_inline` returns, since it has
no `return` statement at line 647-669) — passes the guard and advances
`_logical_index`. If a future `write_inline` variant silently drops the write
(e.g. widget-detach race) and returns `None`, the engine's `_log_texts` /
`_logical_index` advances while the widget has one fewer line, breaking I-3.

The `InlineProseLog.write_inline` implementations return `False` on dedup
(correct), but `_DimRichLogProxy.write_inline` has an implicit `None` return,
making the contract implicit rather than enforced.

### Fix

Tighten the `write_fn` contract: the callable must return `True` on
successful write and `False` (or any falsy value) to signal skip/dup. Change
line 1075 from `if result is False:` to `if not result:`. This makes `None`
returns from `_DimRichLogProxy.write_inline` treat the write as skipped — the
safe direction. Update `_DimRichLogProxy.write_inline` (line 647-669) to
return `True` after a successful write. Update the `write_fn` docstring in
`commit_paragraph` to say "must return True on successful append; any falsy
value (False, None) is treated as dedup/skip and the index is not advanced."

Do NOT introduce a `WriteResult` enum — the callers are internal lambdas and
the boolean contract is sufficient. The enum approach would require migrating
callers across multiple files for no additional safety benefit.

### Tests (3)

- `test_aud3_st3_skipped_does_not_advance_index` — pass `write_fn=lambda rt, p: False`
  to `commit_paragraph`; assert `engine._logical_index` unchanged and
  `len(engine._log_texts)` unchanged.
- `test_aud3_st3_wrote_advances_index` — pass `write_fn=lambda rt, p: True`;
  assert `_logical_index` incremented by 1.
- `test_aud3_st3_none_return_does_not_advance` — pass
  `write_fn=lambda rt, p: None` (simulating `_DimRichLogProxy.write_inline`
  before the fix); assert `_logical_index` unchanged after the fix is applied
  (i.e. `if not result:` catches `None`).

---

## H-ST-4 — `play_effects_async` busy-check race

### Problem

`play_effects_async` (`services/io.py:277`) checks `_suspend_busy` at line 287
and sets it at line 290. The two operations are not atomic. Two coroutines
scheduled back-to-back on the event loop can both observe `False` at line 287
before either reaches line 290, causing both to enter `with self.app.suspend()`
— a programming error on Textual (nested suspend). Concept §io: suspend should
be exclusive.

The method is `async def` and runs on the event loop, so a single coroutine's
check-and-set is safe across `await` only when there is no `await` between the
check and the set — which is true today (line 287-290 are sequential, no
`await`). However, `play_effects_blocking` calls `run_coroutine_threadsafe`
from worker threads, which can schedule two coroutines that both run before
either's `_suspend_busy = True` stores.

### Fix

Add `app._suspend_lock: asyncio.Lock` (initialised in `app.py` alongside
`_suspend_busy`). In `play_effects_async`, replace the bare flag check with:

```python
if self.app._suspend_busy:
    return False
if not self.app._suspend_lock.locked():
    async with self.app._suspend_lock:
        self.app._suspend_busy = True
        try:
            ...
        finally:
            self.app._suspend_busy = False
else:
    return False
```

Or more simply: use `asyncio.Lock.locked()` as the guard and
`acquire()`/`release()` explicitly. The lock must be acquired before any
`await` in the protected body.

### Tests (2)

- `test_aud3_st4_concurrent_callers_serialise` — create two coroutines both
  calling `play_effects_async`; run them concurrently via `asyncio.gather`;
  assert exactly one returns `True` and one returns `False`.
- `test_aud3_st4_busy_flag_cleared_on_exception` — patch
  `loop.run_in_executor` to raise; call `play_effects_async`; assert
  `app._suspend_busy` is `False` after the exception.

---

## MED-tier fixes (M-ST-1..13)

### M-ST-1 — `_pool_inflight_count` and cache counters mutated without lock

**Location:** `services/tools.py:42, 69, 85`; `content_classifier.py:52-64, 196-204`

**Problem:** `_pool_inflight_count` is a module-level `int` incremented at
line 69 and decremented at line 85 inside `_classify_with_timeout`.
`_classify_cache_hits` / `_classify_cache_misses` are module-level ints
mutated inside `_cached_classify` (line 53-60), which runs on classifier
worker threads (`_CLASSIFIER_EXECUTOR`, max_workers=6). `global counter += 1`
is not atomic across Python threads; two workers can observe the same
pre-value and both write the same post-value, dropping increments and
producing wrong cache stats.

**Fix:** The `_classify_cache_lock` introduced by M-ST-7 (see below) covers
`_classify_cache_hits` and `_classify_cache_misses` — no separate lock needed
for those counters. For `_pool_inflight_count` in `tools.py`, a separate
`threading.Lock` guards the increment (line 69) and decrement (line 85).
Note: the CPython GIL makes single-int `+= 1` operations mostly safe in
practice, but an explicit lock ensures correctness under any interpreter.

**Dependency:** implement M-ST-7 first, then M-ST-1 reuses its lock.

**Test:** `test_m_st1_counter_accuracy` — run 100 concurrent
`_cached_classify` calls hitting the same key; assert
`cache_info().hits + cache_info().misses == 100` exactly.

---

### M-ST-2 — `_sixel_warned` module-global mutated from worker thread

**Location:** `inline_prose.py:99, 264-265`

**Problem:** `_sixel_warned: bool = False` (line 99) is written at line 265
inside `_render`, which can be called from a worker thread via the halfblock
pre-render path. Two workers can both see `False`, both warn, both write
`True`. The duplicate warning is minor, but the write is racy (no
memory-barrier guarantee).

**Fix:** Gate the `_sixel_warned` write behind a `threading.Lock`. Declare a
module-level `_sixel_warn_lock = threading.Lock()` in `inline_prose.py`.
In `_render`, replace the bare write with:
```python
global _sixel_warned
if not _sixel_warned:
    with _sixel_warn_lock:
        if not _sixel_warned:
            warnings.warn("Sixel graphics not supported; falling back", stacklevel=2)
            _sixel_warned = True
```
(double-checked locking pattern — safe for a write-once flag).

**Test:** `test_m_st2_sixel_warned_once` — two threads call `_render` with
`SIXEL` cap concurrently on a fresh cache; assert exactly one
`warnings.warn` call observed via `pytest.warns`.

---

### M-ST-3 — Dead `total_lines` / `total_bytes` fields on `StreamingState`

**Location:** `streaming_microcopy.py:35-36`

**Problem:** `total_lines: int | None = None` and
`total_bytes: int | None = None` are declared on `StreamingState` but have
zero read callers. They are remnants of an abandoned "show N/M lines"
microcopy variant.

**Fix:** Delete both fields from the dataclass.

**Test:** `test_m_st3_streaming_state_no_dead_fields` — call
`dataclasses.fields(StreamingState)` and assert neither `"total_lines"` nor
`"total_bytes"` appears in the field names.

---

### M-ST-4 — `_mount_math_unicode`/`_mount_math_image` missing detach guard

**Location:** `response_flow.py:2432-2453`

**Problem:** `_mount_math_unicode` (line 2432) and `_mount_math_image`
(line 2445) are called via `safe_call_from_thread` from `_render_worker`
(line 2417-2425) after a potentially multi-second PIL render. By the time
the event-loop dispatch runs, `self._detached` may be `True` (teardown
called). Neither method checks `self._detached` before calling
`self._sync_prose_log` or `self._commit_to_log`. Result: a late math block
lands on a cleared or swapped engine, possibly appending to reset log arrays
out of order.

**Fix:** Add `if self._detached: return` as the first statement in both
`_mount_math_unicode` and `_mount_math_image`. Mirror the pattern at line 1485
(`if self._detached: return`) used in `feed`.

**Test:** `test_m_st4_mount_math_unicode_detach_guard` — build engine, commit
some paragraphs, call `engine.teardown()`, then call `engine._mount_math_unicode("x²")`
directly; assert no exception and `len(engine._log_plains)` unchanged.

---

### M-ST-5 — I-3 invariant violation only logged at WARNING; not raised in test mode

**Location:** `response_flow.py:942-968`

**Problem:** `_assert_log_invariant` warns on I-3 skew (line 957-960) but
never raises. Concept `streaming-concept.md:133` notes "a future hardening
spec may promote one or both to assertion-level." With H-ST-1 in this spec,
the gate would have caught the drop — but only as a log line CI never reads.

**Fix:** Add a class-level `_STRICT_INVARIANT: bool = False` to
`ResponseFlowEngine`. In `_assert_log_invariant`, when
`_STRICT_INVARIANT is True` and an I-3 skew is detected, raise
`AssertionError` instead of (or in addition to) logging at WARNING.
Test fixtures that want strict checking set `engine._STRICT_INVARIANT = True`.
Production code never sets it.

**Test:** `test_m_st5_strict_invariant_raises` — build engine; set
`engine._STRICT_INVARIANT = True`; append directly to `engine._log_texts`
(bypassing `commit_paragraph`) to create a skew; call
`engine._assert_log_invariant("test")`; assert `AssertionError` is raised.

---

### M-ST-6 — ISPD-1 drops longer inline variant instead of rewriting it

**Location:** `response_flow.py:1018-1028`

**Problem:** The ISPD-1 trailing-emoji dedup branch at lines 1018-1028 checks:

```python
if len(plain) > len(_last) and kind == "prose":
    self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
```

When `kind == "inline"` and the incoming `plain` is longer than `_last`
(trailing emoji stripped), the branch falls through to `return False` without
rewriting. The longer inline variant is silently dropped. `_rewrite_text_at`
(used in the `has_inline_in_tail` path at line 1263-1264) can safely update
an inline line's content without destroying ImageSpans — it is the correct
tool here.

| Case | kind | len(plain) > len(_last) | Current | Expected |
|------|------|------------------------|---------|----------|
| Prose, longer | prose | yes | rewrite via `_apply_write_to_log` | same |
| Prose, shorter | prose | no | drop (`return False`) | same |
| Inline, longer | inline | yes | **drop** (bug) | rewrite via `_rewrite_text_at` |
| Inline, shorter | inline | no | drop (`return False`) | same |

**Fix:** Extend the ISPD-1 branch to handle `kind == "inline"` when
`len(plain) > len(_last)`:

```python
if len(plain) > len(_last):
    if kind == "prose":
        self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
    elif kind == "inline" and hasattr(self._prose_log, "_rewrite_text_at"):
        self._prose_log._rewrite_text_at(
            len(self._log_plains) - 1, rich_text, plain
        )
```

**Test:** `test_m_st6_ispd1_inline_rewrite` — commit plain `"foo May 17"`
then `"foo May 17 🐸"` via `_commit_to_log_inline`; assert the rendered last
line is the longer string (rewritten in place), not the shorter one.

---

### M-ST-7 — `_classify_cache` OrderedDict mutated from worker pool without lock

**Location:** `content_classifier.py:48-65`

**Problem:** `_classify_cache` (an `OrderedDict`) is mutated from classifier
worker threads (`_CLASSIFIER_EXECUTOR`, max_workers=6). The read-then-`move_to_end`
sequence at lines 56-57 can interleave: thread A reads key, thread B evicts
it, thread A's `move_to_end` raises `KeyError`. Individual dict ops are
CPython-GIL-atomic, but check-then-mutate sequences are not.

**Fix:** Introduce a single `threading.Lock` (`_classify_cache_lock`) in
`content_classifier.py`. Structure `_cached_classify` to hold the lock only
around the LRU bookkeeping and counter increments — not around the
`_classify_uncached` call (which takes up to 50ms and must not block other
workers):

```python
with _classify_cache_lock:
    if _key in _classify_cache:
        _classify_cache.move_to_end(_key)
        _classify_cache_hits += 1
        return _classify_cache[_key]
    _classify_cache_misses += 1

result = _classify_uncached(...)  # runs outside the lock

with _classify_cache_lock:
    if len(_classify_cache) >= _CLASSIFY_CACHE_MAXSIZE:
        _classify_cache.popitem(last=False)
    _classify_cache[_key] = result
return result
```

This same lock pattern covers M-ST-1's hit/miss counter increments.

**Test:** `test_m_st7_classify_cache_no_key_error` — run 50 concurrent
`classify_content` calls on distinct keys near capacity (16); assert no
`KeyError` raised and `len(_classify_cache) <= 16`.

---

### M-ST-8 — `_dispatch_prose` state assert stripped by `python -O`

**Location:** `response_flow.py:1860-1862`

**Problem:**
```python
assert self._state == "NORMAL", (  # noqa: S101
    f"_dispatch_prose called with _state={self._state!r}; expected NORMAL"
)
```
`python -O` strips `assert` statements. If the state machine ever falls
through with stale state, `_dispatch_prose` runs silently and writes prose to
a partially-active code-block context, breaking I-1/I-3.

**Fix:** Replace the `assert` with:
```python
if self._state != "NORMAL":
    _log.error(
        "_dispatch_prose called with _state=%r; expected NORMAL — dropping line",
        self._state,
    )
    return
```

**Test:** `test_m_st8_dispatch_prose_wrong_state` — set
`engine._state = "IN_CODE"`; call `engine._dispatch_prose("foo", False)`;
assert `_log.error` was called and no prose write happened (use
`mock.patch.object` on `_log`).

---

### M-ST-9 — `_classify_with_cancel` cancel is entry-only; slow runs ignore it

**Location:** `services/tools.py:45-57`; deadline checks inside
`content_classifier._classify_uncached` at lines 89, 102, 149

**Problem:** `_classify_with_cancel` checks `cancel_event` once at entry
(line 55 of `tools.py`). If the classifier is already running (inside
`_classify_uncached`), the cancel event is ignored for the full 50ms budget.
Under burst, pool workers hold CPU slots for up to 50ms after cancel, starving
subsequent classifiers that fall back to TEXT.

**Fix:** Propagate `cancel_event` from `_classify_with_cancel` into
`_classify_uncached` (or pass it as a thread-local / thread argument). Add
`if cancel_event.is_set(): return ClassificationResult(kind=ResultKind.TEXT,
confidence=0.0)` after each of the three deadline checks in
`content_classifier._classify_uncached` (lines 89, 102, 149 in
`content_classifier.py`). This requires threading the event through the
`classify_content` / `_classify_uncached` call chain.

**Test:** `test_m_st9_cancel_mid_classify` — patch `_classify_uncached` to
sleep 100ms; set cancel_event before the sleep completes; assert the call
returns within 10ms (not 100ms).

---

### M-ST-10 — `_make_rule` allocates a new `Text` object on every call

**Location:** `response_flow.py:402-421`

**Problem:** `_make_rule` creates `Text("─" * w, style="dim")` on every
invocation. `_emit_rule` is called per markdown `---` line and per CSDP-2.A
heading+rule. On a 4K terminal (w≈400), each call allocates a 400-char string
and a Rich Text object. A long document with 50 rules generates ~20KB of
short-lived objects per turn.

**Fix:** Wrap `_make_rule` with `@functools.lru_cache(maxsize=4)` keyed on
the resolved `w` value. The signature must change to accept `w: int` directly
(computed by the caller from `_resolve_log_width`) rather than a widget
reference, since widget objects are not hashable.

**Test:** `test_m_st10_make_rule_cached` — call the (refactored)
`_make_rule(w)` 100 times with the same `w`; assert the returned `Text`
objects are all the same object (`is` identity).

---

### M-ST-11 — `_emoji_mounts` never decremented on unmount; cap silently drops emoji

**Location:** `response_flow.py:835, 2123-2130, 2150-2156, 2264`

**Problem:** `decrement_emoji_mount` (line 2123) exists but has 0 production
callers. `_emoji_mounts` is incremented at line 2156 inside `_do_mount` and
reset only in `flush()` (line 2264) — once per turn. A turn that streams
more than `_MAX_EMOJI_MOUNTS` emoji-bearing lines hits the cap at line 2150
and silently drops every subsequent emoji image (logged at DEBUG only). The
user sees text gaps where images should be.

**Fix:** Wire `decrement_emoji_mount` to the emoji widget's `on_unmount`
handler: add `on_unmount = lambda: engine.decrement_emoji_mount()` (or a
proper `on_unmount` method) when the emoji widget is mounted in `_do_mount`.

**Test:** `test_m_st11_emoji_mount_decrement_wired` — mount 50 emoji widgets
(stub), unmount 25, attempt to mount 25 more; assert `_emoji_mounts` is
at most 25 and all 25 new mounts succeed (not dropped).

---

### M-ST-12 — `inject_osc8` calls `os.getcwd()` on every prose line

**Location:** `osc8.py:103-110`

**Problem:** `inject_osc8` is called per prose line. `_cwd = os.getcwd()`
at line 105 is computed inside the function, so a 10k-line response with
relative paths makes 10k `getcwd()` syscalls.

**Fix:** Lift `_cwd` to a module-level `@functools.lru_cache(maxsize=1)`
wrapper (or a cached global) that is invalidated on `/cd` command. The cache
key is irrelevant (no args); TTL is not needed since hermes only changes cwd
explicitly.

**Test:** `test_m_st12_getcwd_cached` — mock `os.getcwd`; call
`inject_osc8` 1000 times with relative-path content; assert
`os.getcwd.call_count <= 2` (once for initial warm, once if invalidated).

---

### M-ST-13 — `_render_worker` continues PIL render after teardown

**Location:** `response_flow.py:2406-2430`

**Problem:** `_render_worker` (line 2406) is spawned via
`_app.run_worker(..., thread=True)` and can run `_get_math_renderer().render_block`
(matplotlib PIL render — seconds for complex equations). If `teardown()` sets
`_detached = True` mid-render, the worker continues to completion and uses
CPU/memory for a result that M-ST-4's guard will discard. Matplotlib figure
handles can also leak if the worker is interrupted mid-`savefig`.

**Fix (depends on M-ST-4 being applied first):** Pass a
`threading.Event stop_event` into `_render_worker`. At the top of the
worker, check `if self._detached or stop_event.is_set(): return`. In
`teardown()`, call `stop_event.set()` so any in-flight worker exits early
at its next check-point. Store the stop event on the engine so `teardown()`
can reach it.

**Test:** `test_m_st13_render_worker_stops_on_teardown` — patch
`_get_math_renderer().render_block` to sleep 5s; call
`engine._flush_math_block("x^2")`; immediately call `engine.teardown()`;
assert worker exits within 200ms (via join on the stop_event).

---

## LOW-tier fixes (L-ST-1..8)

### L-ST-1 — `_DUP_BODY_MIN_LEN` is a test-only constant living in production code

**Location:** `response_flow.py:271`

**Problem:** Comment says "no production callsites remain; retained only for
legacy test imports." A test-only constant in production code is hygiene
drift.

**Fix:** Move to `tests/tui/_streaming_test_fixtures.py` (create file if
absent). Update every test file importing `_DUP_BODY_MIN_LEN` from
`response_flow` to import from the new path. Delete line 271 from
`response_flow.py`.

**Test:** `test_l_st1_dup_body_min_len_not_in_prod` — AST walk over
`hermes_cli/tui/response_flow.py`; assert no `Assign` node with target name
`_DUP_BODY_MIN_LEN`.

---

### L-ST-2 — `_TURN_ABORT_SENTINEL` typed as `object`; erodes queue type

**Location:** `services/io.py:32`

**Problem:** `_TURN_ABORT_SENTINEL: object = object()` widens `_output_queue`
to `str | None | object`. Static analysers cannot flag wrong types enqueued.

**Fix:** Define a sentinel via `enum.Enum`:
```python
class _Sentinel(enum.Enum):
    TURN_ABORT = "_TURN_ABORT_SENTINEL"

_TURN_ABORT_SENTINEL = _Sentinel.TURN_ABORT
```
Update queue type annotation to `asyncio.Queue[str | None | _Sentinel]`.
Update the two `is _TURN_ABORT_SENTINEL` checks at lines 75 and 270.

**Test:** `test_l_st2_sentinel_is_enum` — assert
`isinstance(_TURN_ABORT_SENTINEL, enum.Enum)` and
`_TURN_ABORT_SENTINEL is not None`.

---

### L-ST-3 — `_emoji_mounts` not reset on `teardown()`

**Location:** `response_flow.py:885-902, 2264`

**Problem:** `teardown()` clears many fields (lines 890-902) but not
`_emoji_mounts`. If `teardown()` is called without a preceding `flush()`,
the next turn starts with a non-zero counter, eating the emoji budget.

**Fix:** Add `self._emoji_mounts = 0` to `teardown()` (line ~902, alongside
the other field resets).

**Test:** `test_l_st3_teardown_resets_emoji_mounts` — set
`engine._emoji_mounts = 25`; call `engine.teardown()`; assert
`engine._emoji_mounts == 0`.

---

### L-ST-4 — Internal call sites use deprecated `_commit_with_ring` alias

**Location:** `response_flow.py:1093` (alias def); `1144, 1176, 1198`
(callers); `docs/streaming-concept.md:83` (naming note)

**Problem:** `commit_paragraph` is the post-EOPD canonical name per
`streaming-concept.md:83`. Three internal call sites at lines 1144, 1176, and
1198 still use `_commit_with_ring`. New contributors will not know which is
canonical.

**Fix:** Rewrite lines 1144, 1176, and 1198 to call `commit_paragraph`
directly. Keep the `_commit_with_ring = commit_paragraph` alias at line 1093
and mark it:
```python
_commit_with_ring = commit_paragraph  # DEPRECATED — backwards-compat alias; use commit_paragraph
```

**Test:** `test_l_st4_no_internal_commit_with_ring_calls` — AST walk over
`hermes_cli/tui/response_flow.py`; collect all `Attribute` and `Name` nodes
that reference `_commit_with_ring`; assert only the alias assignment and
the `DEPRECATED` comment remain (no call-site usage outside tests).

---

### L-ST-5 — `_DUP_TRACE_SITES` re-exported as class attribute redundantly

**Location:** `response_flow.py:77-86` (module-level); `800` (class-level
re-export)

**Problem:** Two names for the same tuple. The class-level re-export at
line 800 (`_DUP_TRACE_SITES: tuple[str, ...] = _DUP_TRACE_SITES`) adds
confusion about which is canonical.

**Fix:** Delete the class-level re-export at line 800. Any test or caller
that accesses `ResponseFlowEngine._DUP_TRACE_SITES` should be updated to
import `_DUP_TRACE_SITES` from the module directly.

**Test:** `test_l_st5_no_class_dup_trace_sites` — assert
`"_DUP_TRACE_SITES" not in ResponseFlowEngine.__dict__`.

---

### L-ST-6 — `MathRenderer` is a stateless singleton; lazy-init machinery is unnecessary

**Location:** `math_renderer.py:100-130`; `response_flow.py:231-239`

**Problem:** `MathRenderer.render_unicode` and `render_block` have no
instance state. The singleton + lazy-init pattern (lines 234-239) exists only
to defer import, but the import is cheap (matplotlib not imported until
`render_block` is called regardless).

**Fix:** Replace `MathRenderer` class with module-level functions
`render_unicode_math(latex: str) -> str` and
`render_block_math(latex: str, dpi: int) -> Path`. Delete the class.
Remove the `_math_renderer` global and `_get_math_renderer()` factory from
`response_flow.py:231-239`. Update the 6 call sites in `response_flow.py`
(lines 2355, 2366, 2382, 2394, 2412, 2416).

**Test:** `test_l_st6_math_renderer_is_functions` — import
`hermes_cli.tui.math_renderer`; assert `hasattr(math_renderer,
"render_unicode_math")` and `not hasattr(math_renderer, "MathRenderer")`.

---

### L-ST-7 — `Phase.TOOL_EXEC` is declared but never assigned in the streaming pipeline

**Location:** `agent_phase.py:17`

**Problem:** The IO consumer sets `status_phase` to `IDLE`, `REASONING`, and
`STREAMING` only. `TOOL_EXEC` is presumably set by tool handlers but the
streaming consumer never observes it. Who owns `TOOL_EXEC` vs `STREAMING`
transitions is undocumented.

**Fix:** Audit `app.status_phase =` assignments project-wide. Add a docstring
to `Phase` enum in `agent_phase.py` documenting which component owns each
phase transition. No production code change required if the assignment is
found in tool handlers — the fix is documentation.

**Test:** `test_l_st7_phase_tool_exec_has_owner` — grep
`hermes_cli/` for `status_phase.*TOOL_EXEC\|TOOL_EXEC.*status_phase`; assert
at least one assignment site exists (documents that TOOL_EXEC is wired, or
fails fast if it's truly dead).

---

### L-ST-8 — `osc52.write` returns `success=True` when `_osc_writer.write_osc` silently fails

**Location:** `osc52.py:97-104`; `_osc_writer.py:35-41`

**Problem:** `_osc_writer.write_osc` falls back to `os.write` silently when
`driver.write` raises (line 35-36: `except Exception: pass`). The `os.write`
can also raise `OSError` (line 40-41: `except OSError: pass`). Neither
exception propagates, so `osc52.write` returns `CopyResult(success=True, ...)`
even when the OSC sequence was never written.

**Fix:** Change `_osc_writer.write_osc` signature to return `bool` (True on
successful write). If `driver.write` succeeds: return True. If driver raises
and `os.write` succeeds: return True. If both fail: return False. In
`osc52.write`, propagate the return value to `CopyResult(success=...)`.

**Test:** `test_l_st8_copy_result_reflects_failure` — patch
`_osc_writer.write_osc` to return `False`; call `osc52.write("x", app=mock_app)`;
assert `result.success is False`.

---

## Implementation order

1. **H-ST-2** first (mechanical dedup, no behaviour change) — unblocks
   subsequent audits of the emoji pipeline.
2. **H-ST-1** (preserve log content) — user-visible bug; fix is one line.
3. **H-ST-3** (tighten write_fn contract) — before H-ST-4 since both touch
   return-value contracts in io/response_flow.
4. **H-ST-4** (busy-check lock).
5. **M-ST-4** before **M-ST-13** — the detach guard in `_mount_math_unicode`
   must exist before the worker stop-event is useful.
6. **M-ST-1 + M-ST-7** together (same lock in `content_classifier.py`).
7. Remaining MED issues in any order.
8. LOW issues in any order.

## Test file layout

```
tests/tui/test_aud3_st_fixes.py
  TestHStLogPreservation       # H-ST-1 (4)
  TestHStEmojiDedup            # H-ST-2 (2)
  TestHStWriteResult           # H-ST-3 (3)
  TestHStBusyLock              # H-ST-4 (2)
  TestMedSt                    # M-ST-1..13 (13 tests, one per issue)
  TestLowSt                    # L-ST-1..8 (8 tests, one per issue)
```
