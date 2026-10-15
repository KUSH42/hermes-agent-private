# Streaming Pipeline Hardening (SPEC-STR)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** STREAM-FENCE-LEAK, STREAM-PARTIAL-DETACH, STREAM-FOOTNOTE-CAP, STREAM-PARTIAL-CSI-LOSS, STREAM-FENCE-FLUSH-CODE, STREAM-REASONING-RACE, STARTUP-BANNER-RACE, CONTENT-CLASSIFY-NO-TIMEOUT, PARTIAL-JSON-UNICODE-RECOVERY, STREAM-CITE-STATE, PROSE-DOUBLE-EMIT-DEBUG, CACHE-INVALIDATE-FOR-RESIZE, EXEC-CURSOR-TIMER-SWALLOW, TTE-CACHE-LOAD-SWALLOW
**Test file:** `tests/tui/test_streaming_hardening.py`
**Estimated tests:** 27

---

## Summary

The streaming pipeline (`response_flow.py`, `partial_json.py`, `content_classifier.py`, `inline_prose.py`, plus the TTE startup gate) has accumulated lifecycle bugs across 14 distinct sites. The dominant root cause: **fence/partial/timer state spans 4 owners** for one open code fence — `ResponseFlowEngine._fence_opened_at`, `StreamingCodeBlock`, `CharacterPacer._timer`, header `ManagedTimerMixin` trackers — each path resets only what it knows. This spec consolidates fence-timer ownership into one place, fixes the silent-data-loss spots (orphaned CSI, footnote cap, citation overflow, bad `\uXXXX`), and tightens the TTE startup race.

---

## STR-1 — `_fence_opened_at` unconditional reset on state-change paths (closes STREAM-FENCE-LEAK, STREAM-FENCE-FLUSH-CODE)

### Problem

`response_flow.py:911-913` (`_handle_unknown_state`) and `response_flow.py:1254-1258` (`flush()` non-`IN_CODE` branches) conditionally clear `_fence_opened_at`. If reached while `IN_CODE`, the timer leaks; next `[STREAM-FENCE]` log computes negative/stale `elapsed_ms`.

### Fix

Encapsulate fence state behind a small helper:

```python
def _reset_fence_state(self) -> None:
    """Drop fence-timer + per-fence config. Idempotent. Safe from any state."""
    self._fence_opened_at = None
    self._fence_char = "`"   # reset to backtick default; avoids stale char on next fence
    self._fence_depth = 3     # reset to default; avoids stale depth on next fence
```

The fields `_fence_char` and `_fence_depth` are set when a fence opens (`_init_fields` initialises them to a single backtick / `3` at `response_flow.py:608-609`). If `_reset_fence_state` is called mid-fence they must be reset to defaults so the next fence open starts clean.

Call this unconditionally at:
- Top of `_handle_unknown_state`.
- `flush()` non-`IN_CODE` branches (lines 1254–1258).
- End of the `_dispatch_non_normal_state` `IN_CODE` close path (line 941; already resets `_fence_opened_at` — replace that single-field reset with the helper call).
- `feed()` `_detached` early-return (also clears any partial state).

### Tests (4)

- `test_fence_state_reset_in_unknown_state` — asserts `_fence_opened_at`, `_fence_char`, `_fence_depth` are all reset to defaults after `_handle_unknown_state` is invoked while `_fence_opened_at` is non-None
- `test_fence_state_reset_in_flush_indented_code_branch` — asserts same fields reset when `flush()` is called while state is `IN_INDENTED_CODE` with `_fence_opened_at` set
- `test_fence_elapsed_log_never_negative` — asserts the `[STREAM-FENCE]` elapsed_ms log value is never negative when `_reset_fence_state` is called before `_fence_opened_at` is read
- `test_reset_fence_state_idempotent` — asserts calling `_reset_fence_state()` twice in a row leaves fields at defaults without raising

---

## STR-2 — `feed()` partial dispatch checks `is_mounted` (closes STREAM-PARTIAL-DETACH)

### Problem

`response_flow.py:713-716`. `_route_partial(fragment)` calls `self._active_block.feed_partial(fragment)` without checking whether the block is still mounted. If the panel unmounts between `feed()` entry and the `_route_partial` dispatch, `feed_partial` crashes on the unmounted widget.

The actual signature (line 713) is `def _route_partial(self, fragment: str) -> None:`. The `feed()` caller (line 711) passes the cleaned fragment directly: `self._route_partial(clean)`.

### Fix

```python
def _route_partial(self, fragment: str) -> None:
    if self._state not in ("IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"):
        return
    block = self._active_block
    if block is None or not getattr(block, "is_mounted", True):
        return
    try:
        block.feed_partial(fragment)
    except Exception:
        _log.exception("_route_partial: feed_partial raised (block likely unmounted); clearing")
        self._reset_fence_state()
        self._active_block = None
```

### Tests (2)

- `test_route_partial_skips_unmounted_block` — asserts `feed_partial` is not called when `block.is_mounted` is False
- `test_route_partial_logs_and_clears_on_exception` — asserts exception logged, `_active_block` cleared, `_fence_opened_at` cleared

---

## STR-3 — Footnote cap doesn't poison continuations (closes STREAM-FOOTNOTE-CAP)

### Problem

`response_flow.py:734-739`. When `len(self._footnote_defs) >= _MAX_FOOTNOTES`, the new-entry branch returns at line 739 without updating `_footnote_def_open`. The subsequent continuation check at line 744-745 then appends to `self._footnote_defs[self._footnote_def_open]` using the now-stale `_footnote_def_open` from the previous footnote — silently corrupting it.

### Fix

```python
if len(self._footnote_defs) >= _MAX_FOOTNOTES:
    _log.warning("footnote cap %d hit; dropping new ref %r", _MAX_FOOTNOTES, label)
    self._footnote_def_open = None  # critical: continuations no longer routed
    return
```

`_MAX_FOOTNOTES` is a module-level constant at `response_flow.py:57`, not a class attribute.

### Tests (2)

- `test_footnote_cap_clears_open_label` — asserts `engine._footnote_def_open is None` after `_handle_footnote` is called with a new label when the cap is already reached
- `test_continuation_after_cap_does_not_misroute` — asserts that a continuation line processed after cap is hit does not append to any footnote entry (previous `_footnote_def_open` was stale)

---

## STR-4 — Orphaned-CSI suppression logs at debug (closes STREAM-PARTIAL-CSI-LOSS)

### Problem

`response_flow.py:708-711`. `_ORPHANED_CSI_RE.sub("", self._partial)` removes CSI tokens silently into a local variable `clean` that is passed to `_route_partial` but never written back to `self._partial`. If `clean` becomes empty or shorter than `_partial`, user sees nothing flow until the line completes with no diagnostic.

### Fix

Replace the current block (lines 708-711):
```python
# current code
if self._partial:
    clean = _ORPHANED_CSI_RE.sub("", self._partial)
    if clean:
        self._route_partial(clean)
```

with:
```python
if self._partial:
    clean = _ORPHANED_CSI_RE.sub("", self._partial)
    if clean != self._partial:
        _log.debug(
            "[STREAM-BUF] orphan-CSI suppressed: len=%d → %d",
            len(self._partial), len(clean),
        )
        self._partial = clean  # keep _partial in sync so flush() sees the cleaned version
    if clean:
        self._route_partial(clean)
```

### Tests (1)

- `test_orphan_csi_suppression_logs_when_size_changes` — asserts `_log.debug` called with `[STREAM-BUF]` prefix and that `engine._partial` equals the cleaned string after `feed()` call

---

## STR-5 — `ReasoningFlowEngine._init_fields` wraps `get_css_variables` (closes STREAM-REASONING-RACE)

### Problem

`response_flow.py:1609-1612`. `_app_b1.get_css_variables()` is called after both a not-None check and a `hasattr` check, but the call itself can still raise (e.g., theme parser corruption, CSS variable resolution during teardown). The exception propagates uncaught out of `__init__`, leaving the engine in a half-constructed state.

### Fix

```python
try:
    css_vars = app_b1.get_css_variables() or {}
except Exception:
    _log.exception("ReasoningFlowEngine: get_css_variables failed; defaulting to empty")
    css_vars = {}
```

### Tests (1)

- `test_reasoning_engine_init_logs_on_css_var_failure_and_defaults_empty` — asserts `_log.exception` called during `ReasoningFlowEngine.__init__` when `app.get_css_variables()` raises, and that `self._skin_vars == {}`

---

## STR-6 — TTE startup race: `_tick` re-checks `STARTUP_BANNER_READY` before query (closes STARTUP-BANNER-RACE)

### Problem

`cli.py:5114-5155` (`_tick` closure). `STARTUP_BANNER_READY` is set in `StartupBannerWidget.on_mount` and cleared in `on_unmount`. The `_tick` closure caches `StartupBannerWidget` in `_widget_cache[0]` after the first successful `query_one`. If the widget unmounts after caching (e.g., early app shutdown), subsequent `_tick` calls use the stale `_widget_cache[0]` reference and call `set_frame` on an unmounted widget. `NoMatches` is already caught (line 5149), but stale `_widget_cache` references bypass the `query_one` call entirely, so `NoMatches` is never raised.

### Fix

At the top of `_tick`, before using `_widget_cache`, add a readiness guard:

```python
def _tick() -> None:
    from textual.css.query import NoMatches
    from hermes_cli.tui.widgets import StartupBannerWidget, STARTUP_BANNER_READY
    if not STARTUP_BANNER_READY.is_set():
        # Widget unmounted between cache fill and this tick; clear cache and stop.
        _widget_cache.clear()
        if timer_ref:
            timer_ref[0].stop()
        playback_done.set()
        logger.debug("TTE: STARTUP_BANNER_READY cleared mid-playback; stopping tick")
        return
    skipping = STARTUP_TTE_SKIP.is_set()
    # ... rest of existing _tick body unchanged ...
```

This check runs on the event loop (no threading concern) and is O(1). `STARTUP_BANNER_READY.is_set()` is thread-safe.

Note: `STARTUP_BANNER_READY` is defined at `widgets/__init__.py:817` alongside the class; this fix does not move either symbol.

### Tests (2)

- `test_set_frame_skips_when_ready_cleared` — asserts that when `STARTUP_BANNER_READY.is_set()` returns False at the top of `_tick`, `widget.set_frame` is not called and `playback_done` is set
- `test_set_frame_handles_nomatches` — asserts that `NoMatches` from `query_one` (when `_widget_cache` is empty) logs at debug and sets `playback_done` without propagating

---

## STR-7 — `classify_content` 50ms enforcement + length cap (closes CONTENT-CLASSIFY-NO-TIMEOUT)

### Problem

`content_classifier.py:39-140`. No 50ms timeout enforcement (memory entry SC-9 mentions one but it's not present). `json.loads` on full text (could be MB); regex `re.findall(r"^\s*\d+[:\-]\s")` no length cap. `lru_cache(maxsize=32)` may pin large strings.

### Fix

Add missing imports to `content_classifier.py` (currently has neither `logging` nor `time`):
```python
import logging
import time
_log = logging.getLogger(__name__)
```

1. **Length cap** — at function entry in `_cached_classify`, add `text = text[:_CLASSIFY_MAX_BYTES]` where `_CLASSIFY_MAX_BYTES = 65536` is a module-level constant.
2. **Timeout** — record `_deadline = time.monotonic() + 0.050` at the start of `_cached_classify`. Before each heavy operation (`json.loads`, `re.findall`, `_is_table`), check `if time.monotonic() > _deadline:` and return early. On timeout: `_log.warning("classify_content: 50ms budget exceeded for %d-byte payload", len(text))` then `return ClassificationResult(ResultKind.TEXT, 0.0)`. `ClassificationResult` takes `(kind: ResultKind, confidence: float, metadata: dict = {})` — there is no `reason` parameter.
3. **Cache pinning** — replace `lru_cache(maxsize=32)` with a `functools.lru_cache(maxsize=32)` applied to a wrapper that receives only `text[:_CLASSIFY_MAX_BYTES]` (already truncated by fix 1) rather than the raw full-length string. Because the string is truncated before caching, the cache can never pin strings larger than `_CLASSIFY_MAX_BYTES`. Do NOT use `hash()` as a cache key — Python's built-in `hash()` is randomised per-process (`PYTHONHASHSEED`) and produces false collisions across runs; use the truncated string directly as the cache argument.

### Tests (4)

- `test_classify_content_truncates_at_64k` — asserts that a 200 KB input is truncated to 65536 bytes before classification (verified by checking the `json.loads` call is never passed more than 65536 chars)
- `test_classify_content_returns_text_on_timeout` — asserts that when the elapsed-time mock exceeds 50ms mid-classification, the return value has `kind == ResultKind.TEXT` and `confidence == 0.0`
- `test_classify_content_logs_when_budget_exceeded` — asserts `_log.warning` called with "50ms budget exceeded" when timeout triggers
- `test_classify_cache_does_not_pin_large_strings` — asserts that after classifying a 200 KB string, the cached key is at most `_CLASSIFY_MAX_BYTES` chars long (not the full 200 KB original)

---

## STR-8 — `partial_json` bad `\uXXXX` logs warning (closes PARTIAL-JSON-UNICODE-RECOVERY)

### Problem

`partial_json.py:130-133`. On `int(self._unicode_buf, 16)` ValueError, four hex chars are appended verbatim — looks like real text but is wrong. No log.

### Fix

First, add module-level logger to `partial_json.py` (currently has none):
```python
import logging
_log = logging.getLogger(__name__)
```

Then replace lines 130-133:
```python
try:
    code = int(self._unicode_buf, 16)
    out.append(chr(code))
except ValueError:
    _log.warning("partial_json: bad \\u escape %r — emitting literal", self._unicode_buf)
    out.append("\\u" + self._unicode_buf)  # explicitly literal, not garbled
```

### Tests (2)

- `test_partial_json_bad_unicode_escape_logs_warning` — asserts `_log.warning` called with "bad \\u escape" when `_unicode_buf` contains a non-hex sequence (e.g. `"ZZZZ"`)
- `test_partial_json_bad_unicode_emits_literal_not_garbled` — asserts the returned string contains `"\\uZZZZ"` (literal backslash-u prefix) rather than the raw hex chars appended verbatim

---

## STR-9 — Citation overflow surfaces user-visible omission count (closes STREAM-CITE-STATE)

### Problem

`response_flow.py:755-760`. Citations dropped past `_MAX_CITATIONS` log a warning, but the user-visible `SourcesBar` silently omits the refs with no indication that more exist.

### Fix

1. Add `self._dropped_citation_count: int = 0` in `_init_fields`.
2. In `_handle_citation_line` (line 756), increment the counter on each cap-hit drop:
   ```python
   if _n not in self._cite_entries and len(self._cite_entries) >= _MAX_CITATIONS:
       _log.warning(
           "citation buffer cap (%d entries) reached; dropping citation %d",
           _MAX_CITATIONS, _n,
       )
       self._dropped_citation_count += 1
       return True
   ```
3. Pass `dropped=self._dropped_citation_count` to `SourcesBar.__init__` in `_mount_sources_bar` (`response_flow.py:1290`).
4. In `SourcesBar.__init__` (`widgets/status_bar.py:1151`), accept `dropped: int = 0` and store as `self._dropped = dropped`. In `SourcesBar.compose`, after the citation chips, if `self._dropped > 0` yield `Label(f"+{self._dropped} more sources truncated", classes="--cite-overflow")`.
5. Reset `self._dropped_citation_count = 0` in `flush()` alongside `self._cite_entries.clear()`.

`SourcesBar` already has its own `DEFAULT_CSS`; add a rule for `.--cite-overflow` with `color: $text-muted`.

### Tests (2)

- `test_citation_overflow_increments_drop_counter` — asserts `engine._dropped_citation_count == N` after N citations beyond cap
- `test_sources_bar_renders_omission_when_drops_present` — asserts `SourcesBar(entries, dropped=2).compose()` yields a Label containing "+2 more sources truncated"

---

## STR-10 — Prose DOUBLE-EMIT debug resets on flush (closes PROSE-DOUBLE-EMIT-DEBUG)

### Problem

`response_flow.py:667-672`. `_last_prose_plain` is set in `_write_prose` but is never initialised or cleared in `flush()`. The field persists for the engine's lifetime, so the first time a repeated prose line appears at the start of a new turn it falsely logs `DOUBLE-EMIT detected` — a cross-turn false-positive.

Note: the `if plain.strip():` guard at line 668 already excludes blank lines from the DOUBLE-EMIT path, so blank lines are not the issue. The only change needed is the `flush()` reset.

### Fix

At the top of `flush()`, add:
```python
self._last_prose_plain = None  # reset per-turn; avoids cross-turn DOUBLE-EMIT false-positives
```

### Tests (2)

- `test_double_emit_skips_blank_lines` — asserts that `_write_prose` called twice with `""` (empty string) does not log `DOUBLE-EMIT`; documents that the existing blank-line guard is preserved
- `test_double_emit_resets_on_flush` — asserts that after `flush()`, a repeated non-blank prose line does not trigger DOUBLE-EMIT on the first occurrence in the next turn (i.e. `_last_prose_plain` is None after flush)

---

## STR-11 — `InlineImageCache.invalidate_for_resize` wraps cell_px call (closes CACHE-INVALIDATE-FOR-RESIZE)

### Problem

`inline_prose.py:171-180`. `_cell_px()` is called at line 174 before any stale-entry iteration. If it raises (e.g. during terminal teardown when the ioctl call fails), the exception propagates uncaught to the caller; no entries are evicted and no diagnostic is produced. Dangling Kitty image IDs accumulate because the caller (typically an `on_resize` handler) does not re-try after an exception.

### Fix

```python
def invalidate_for_resize(self) -> None:
    from hermes_cli.tui.kitty_graphics import _cell_px
    try:
        cw, ch = _cell_px()
    except Exception:
        logger.exception("invalidate_for_resize: _cell_px failed; skipping resize invalidation")
        return
    stale = [
        k for k in self._entries
        if k[3].cell_px_w != cw or k[3].cell_px_h != ch
    ]
    for k in stale:
        self._drop_entry(k)
```

`inline_prose.py` uses `logger = logging.getLogger(__name__)` at line 23 (not `_log`).

The existing list comprehension already snapshots keys before the loop (dict is not mutated during the comprehension). The only new code is the `try/except` around `_cell_px()`. `_cell_px` is a free function imported from `kitty_graphics`, not a method.

### Tests (2)

- `test_invalidate_for_resize_snapshots_before_iteration` — asserts that when `_cell_px()` succeeds, stale entries (with mismatched `cell_px_w`/`cell_px_h` in the key) are dropped via `_drop_entry`, even if `_entries` is mutated during iteration (verifies the list comprehension snapshot)
- `test_invalidate_for_resize_logs_on_cell_px_exception` — asserts `logger.exception` called with "invalidate_for_resize" prefix when `_cell_px()` raises, and that no entries are mutated (no `_drop_entry` calls)

---

## STR-12 — `execute_code_block.finalize_code` wraps pacer flush+stop (closes EXEC-CURSOR-TIMER-SWALLOW)

### Problem

`execute_code_block.py:329-339`. Cursor stop is wrapped in try/except logging at debug. But pacer.flush() + stop() right below (lines 337-339) has no try/except. If `flush()` raises (on_reveal callback bug), finalization is half-done; OutputSection never reveals.

### Fix

Replace the bare pacer calls at lines 337-339:

```python
# Flush and stop pacer (canonical code supersedes streamed per-line output)
if self._pacer is not None:
    try:
        self._pacer.flush()
        self._pacer.stop()
    except Exception:
        _log.exception(
            "ExecuteCodeBlock.finalize_code: pacer flush/stop failed; "
            "revealing OutputSection directly"
        )
        # Bypass pacer; ensure OutputSection is visible so the user is not stuck
        try:
            self.query_one(OutputSection).display = True
        except NoMatches:
            pass  # OutputSection not yet mounted — safe to ignore during early finalization
```

`OutputSection` is already imported in the same file (line 51). `NoMatches` is already imported via `textual.css.query`.

### Tests (2)

- `test_finalize_code_logs_on_pacer_failure` — asserts `_log.exception` called with "pacer flush/stop failed" message when `pacer.flush()` raises
- `test_finalize_code_force_reveals_when_pacer_fails` — asserts `OutputSection.display` is set to `True` when pacer raises

---

## STR-13 — TTE cache load OSError logged + cache disabled per run (closes TTE-CACHE-LOAD-SWALLOW)

### Problem

`_tte_cache.py:121-127`. The outer `except Exception` at line 121 logs and tries `path.unlink(missing_ok=True)`, then swallows any `OSError` on the unlink (line 125-126). If the file cannot be unlinked (e.g., permissions error), the next call re-enters the same code path, re-fails to unlink, and loops forever: every startup re-opens the corrupt file, re-logs, and re-fails the unlink silently.

The `except OSError: pass` blocks at lines 104-107 and 110-114 are correct and intentional — they guard against concurrent deletion races (`path.unlink(missing_ok=True)` on a file that another process already deleted). Those must not be changed.

The failing site is the unlink inside the outer `except Exception` block (lines 123-126).

### Fix

Inside the outer `except Exception` block (lines 121-127), replace:
```python
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # file may have been deleted between check and unlink — ignore
    return None
```
with:
```python
    try:
        path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass  # raced with another process — fine
    except OSError:
        _log.warning(
            "tte_cache: cannot unlink corrupt cache file %s; disabling cache for this run",
            path, exc_info=True,
        )
        _CACHE_DISABLED_FOR_RUN.set()
    return None
```

Add `import threading` to the module imports (not currently imported) and a module-level sentinel `_CACHE_DISABLED_FOR_RUN = threading.Event()`.

Add guards at the top of both `load_tte_frames` and `save_tte_frames`:
```python
if _CACHE_DISABLED_FOR_RUN.is_set():
    return None  # load_tte_frames
# or
if _CACHE_DISABLED_FOR_RUN.is_set():
    return       # save_tte_frames
```

### Tests (1)

- `test_tte_cache_disables_for_run_on_oserror` — asserts that when `path.unlink` raises `OSError`, `_CACHE_DISABLED_FOR_RUN` is set and a subsequent `load_tte_frames` call returns `None` immediately without touching the filesystem

---

## Implementation order

1. **STR-1** first — fence-state helper unblocks STR-2.
2. **STR-2** — partial-detach guard.
3. **STR-3 + STR-4** — silent-data-loss fixes; small.
4. **STR-5** — single try/except.
5. **STR-7 + STR-8 + STR-9 + STR-10** — independent fixes; parallel.
6. **STR-11 + STR-12 + STR-13** — independent fixes; parallel.
7. **STR-6** last — touches startup path; biggest blast radius if it regresses.

---

## Test file layout

```python
# tests/tui/test_streaming_hardening.py

class TestFenceStateReset: ...           # 4   STR-1
class TestRoutePartialDetach: ...        # 2   STR-2
class TestFootnoteCap: ...               # 2   STR-3
class TestOrphanCsiLog: ...              # 1   STR-4
class TestReasoningEngineInit: ...       # 1   STR-5
class TestTteProducerSafety: ...         # 2   STR-6
class TestClassifyContentLimits: ...     # 4   STR-7
class TestPartialJsonUnicode: ...        # 2   STR-8
class TestCitationOverflow: ...          # 2   STR-9
class TestProseDoubleEmit: ...           # 2   STR-10
class TestInlineImageCacheResize: ...    # 2   STR-11
class TestExecCodeFinalize: ...          # 2   STR-12
class TestTteCacheDisable: ...           # 1   STR-13
# Total: 27
```

Tests use `_FakeApp`/`_FakeStreamingBlock` for engine-only paths; `Pilot` for inline-prose and exec-code paths.
