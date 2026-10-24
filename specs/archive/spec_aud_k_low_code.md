# Low-Priority Code Changes — Renaming, Exception Narrowing, Small Fixes

**Status:** APPROVED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** L-AS-1, L-AS-2, L-AS-4, L-AS-9, L-SR-1, L-SR-3, L-SR-6, L-TB-3, L-TB-4, L-TB-5, L-IC-4, L-STA-2, L-STA-3, L-STA-9
**Dropped on review pass 2:** L-SR-4 (already fixed in HEAD `c998089cf` — `streaming.py:315` already calls `_log.debug(..., exc_info=True)`), L-SR-5 (no re-use path exists; renderer instances are constructed per tool call, `finalize()` already resets — no fix needed), L-TB-1 (`tool_group.py:203` `assert_exhaustive(s)` is intentionally per-state inside the safety-net branch; only fires for unknown enum values which is the desired forward-compat behavior).
**Test file:** `tests/tui/test_aud_k_low_code.py`
**Estimated tests:** 21

---

## Summary

Fourteen low-risk code changes: renaming two identifiers to match their actual semantics (`prose_separator` → `footnote_divider`, `_value` watcher param → `value`); narrowing two overly-broad exception handlers; adding a secondary tool-name index to make `_pop_pending_gen_for` O(1); adding counters/early-returns/cache; fixing ±1 rounding inconsistency between lerp helpers. Each fix is independent — any could be reverted without affecting others.

Note: L-STA-4 (`_warned_sine_periods.clear` bound-method dedup) is already fixed as a side effect of AUD-E (H-STA-2's `==` equality fix). Not included here.

---

## L-SR-1 — Rename `prose_separator` → `footnote_divider`

### Problem

`hermes_cli/tui/response_flow.py:79` — the field is listed in the export tuple as `"prose_separator"` but the comment says `_render_footnote_section — divider line`. The name `prose_separator` implies it separates prose sections, but it is only ever used as the visual divider before the footnote/citation block. The misleading name makes the field hard to find.

### Fix

Rename `prose_separator` → `footnote_divider` in two sites in `response_flow.py`:
1. Line 79: export-tuple entry `"prose_separator"` → `"footnote_divider"` (comment stays same).
2. Line 2356: `self._dup_trace("prose_separator", "─" * 40)` → `self._dup_trace("footnote_divider", "─" * 40)`.

The `_dup_trace` name is a runtime identifier visible in logs and may appear in test fixtures. Run `grep -rn '\bprose_separator\b' .` after the rename and confirm zero matches. No behaviour change.

### Tests (1)

- `test_footnote_divider_in_export_tuple` — import the engine module; assert `"footnote_divider"` in the tracked-fields export tuple and `"prose_separator"` absent

---

## L-AS-4 — `_value` watcher parameter should be `value`

### Problem

`hermes_cli/tui/app.py:2378` — `def watch_browse_index(self, _value: int) -> None:` uses the underscore-prefixed name `_value`, signalling to readers that the parameter is unused. Textual watcher convention is `value`. The underscore-prefix suppresses linters and hides the fact that the watcher could use the new value.

### Fix

Rename the parameter and the body call site: at app.py:2379 the body is `self._svc_browse.on_browse_index(_value)` — rename both occurrences in signature and body to `value`. No behaviour change.

### Tests (1)

- `test_watch_browse_index_parameter_named_value` — inspect `watch_browse_index.__code__.co_varnames`; asserts `"value"` present and `"_value"` absent

---

## L-AS-1 — `pane_manager.apply_center_split` broad except

### Problem

`hermes_cli/tui/pane_manager.py:246` — `apply_center_split` wraps two `app.query_one(...)` calls in `except Exception as exc:  # il-ex-1-exempt: query failure; warns and returns`. The only expected failure from `query_one` is `NoMatches`. Catching all `Exception` hides bugs like `AttributeError` from a renamed widget class.

### Fix

Narrow to `except NoMatches` and remove the `il-ex-1-exempt` token (no longer needed since the catch is specific and `NoMatches` is in `_IL8_NARROW_TYPE_ALLOWLIST`). Add the import `from textual.css.query import NoMatches` if not already present:

```python
except NoMatches as exc:
    _log.warning("apply_center_split: pane widget missing: %s", exc)
    return
```

The two `query_one` calls are the only raise sites in the try body; no second handler needed.

### Tests (2)

- `test_no_matches_swallowed_apply_center_split` — trigger `NoMatches` from query, assert no re-raise
- `test_attribute_error_propagates_apply_center_split` — trigger `AttributeError` in body, assert it propagates

---

## L-AS-2 — Startup crash should flash hint to user

### Problem

`hermes_cli/tui/app.py` lines 1267-1272 — the `_run_startup` worker body:

```python
@work(thread=True, group="startup")
def _run_startup(self) -> None:
    if self._startup_fn is None:
        return
    try:
        self._startup_fn()
    except Exception:
        logger.exception("_startup_fn crashed")
```

When the user-supplied startup function crashes, the failure is logged but never surfaced to the UI. The user sees a frozen screen with no feedback.

### Fix

After `logger.exception(...)`, marshal a flash to the UI thread (worker runs on a thread so direct call to `self._flash_hint` is unsafe):

```python
except Exception:
    logger.exception("_startup_fn crashed")
    try:
        self.call_from_thread(
            self._flash_hint, "Startup error — see log for details"
        )
    except RuntimeError:  # il-ex-1-exempt: app loop already torn down; flash unavailable, safe to skip
        pass
```

Use `_flash_hint`'s existing 2-arg signature (it accepts message-only — see feedback.py). No `level=` kwarg.

### Tests (1)

- `test_startup_crash_marshals_flash` — patch `_run_startup`'s `logger.exception` and `self.call_from_thread`; trigger crash inside `_startup_fn`; assert `call_from_thread` invoked with `_flash_hint` as the callable and the error message string

---

## L-AS-9 — `dismiss_top_modal` exception handling readability

### Problem

`hermes_cli/tui/app.py:737-757` — `dismiss_top_modal` has three nested `try/except Exception` blocks (the outer `top.dismiss_overlay()` plus two cleanup attempts in its handler: `pop_modal` and `HermesInput` refocus). Each uses `# il-ex-1-exempt:` because the catch is intentionally broad. The structure is dense but the WARNING-level logging + `pop_modal` fallback chain is load-bearing.

### Fix

This is purely a **readability cleanup**, not a behavior change. Extract the inner two `try/except` blocks (after the outer `dismiss_overlay` fails) into a single helper that preserves the existing WARNING + DEBUG severities and the `pop_modal` fallback semantics:

```python
def _force_pop_and_refocus(self, top: object) -> None:
    """Best-effort cleanup after a botched dismiss_overlay call.

    Mirrors the behavior of the inline blocks at WID2-18/CMO3-7: try pop_modal,
    then try refocus HermesInput. Each step is independently best-effort.
    """
    try:
        self.pop_modal(top)  # WID2-18: fallback clear so stale entry is removed
    except Exception:  # il-ex-1-exempt: pop also failed; stack may be inconsistent, intentional_fire_and_forget
        logger.warning(
            "dismiss_top_modal: pop_modal fallback also failed for %r", top,
            exc_info=True,
        )
    try:
        from hermes_cli.tui.input.widget import HermesInput
        self.query_one(HermesInput).focus()
    except Exception:  # il-ex-1-exempt: HermesInput unmounted; user must click composer, intentional_fire_and_forget
        logger.debug("dismiss_top_modal: HermesInput refocus failed", exc_info=True)
```

Then `dismiss_top_modal` becomes:

```python
try:
    top.dismiss_overlay()
except Exception:  # il-ex-1-exempt: overlay may be in inconsistent state; fallback pop so a broken overlay can still be cleared
    logger.warning("dismiss_top_modal: dismiss_overlay raised for %r — forcing pop_modal", top, exc_info=True)
    self._force_pop_and_refocus(top)
    return False
return True
```

WARNING severity for outer + pop_modal stays. DEBUG for refocus stays. No change in observable behavior.

### Tests (1)

- `test_force_pop_and_refocus_calls_pop_modal` — app stub with mocked `pop_modal` (returns OK) and `query_one`; call `_force_pop_and_refocus(top)`; assert `pop_modal` called once with `top` and `query_one(HermesInput).focus()` called once

---

## L-SR-3 — `_emoji_mounts` cap not decremented on widget removal

### Problem

`hermes_cli/tui/response_flow.py:834` — `self._emoji_mounts: int = 0` (declared in `ResponseFlowEngine.__init__`) is incremented when an emoji widget mounts but is never decremented on widget removal. Over a long session with many `/clear` cycles or many mounts, the counter grows unboundedly and (when used to gate mounts) eventually blocks new emoji widgets.

### Fix

Add a `decrement_emoji_mount()` method to `ResponseFlowEngine`:

```python
def decrement_emoji_mount(self) -> None:
    self._emoji_mounts = max(0, self._emoji_mounts - 1)
```

The mount call site of the emoji widget (search response_flow.py for `_emoji_mounts +=` or `_emoji_mounts += 1`) is the point at which the engine reference is available; capture it in a closure passed to the widget. Concretely: before mounting the widget, capture `engine_ref = weakref.ref(self)`; in the widget's `on_unmount` (or via a watcher passed through), call:

```python
eng = engine_ref()
if eng is not None:
    eng.decrement_emoji_mount()
```

If no emoji-widget class exists yet (sweep returns only `_emoji_mounts` integer manipulation, not a class), this issue collapses to: **add `decrement_emoji_mount()` and call it from whatever code path removes mounted emoji widgets** (search for sites that decrement other mount counters as a pattern). If no such removal path exists either, close this as a preventive change with the method added but unused; reviewer should re-check.

### Tests (2)

- `test_decrement_emoji_mount_decreases` — set `_emoji_mounts = 3`; call `decrement_emoji_mount()`; assert `_emoji_mounts == 2`
- `test_decrement_emoji_mount_floor_at_zero` — set `_emoji_mounts = 0`; call `decrement_emoji_mount()`; assert `_emoji_mounts == 0` (no underflow)

---

## L-SR-6 — `_strip_trailing_emoji_shortcodes` should be `@lru_cache`

### Problem

`hermes_cli/tui/response_flow.py:175-177` — this pure-function string transform is called once per committed line. The same string is often committed twice (EOPD dedup replay). Adding `@lru_cache(maxsize=512)` makes dedup replays free.

### Fix

```python
@functools.lru_cache(maxsize=512)
def _strip_trailing_emoji_shortcodes(s: str) -> str:
    return _EMOJI_RE.sub("", s).rstrip()
```

Add `import functools` if not already present.

### Tests (1)

- `test_strip_emoji_cache_hit` — patch `_EMOJI_RE.sub` via `monkeypatch.setattr` on the module-level `_EMOJI_RE.sub` reference (use `mock.patch.object(response_flow._EMOJI_RE, "sub", wraps=response_flow._EMOJI_RE.sub)`); clear the lru_cache; call the wrapped function twice with same input; assert the wrapped `sub` mock was called exactly once

---

## L-TB-3 — `_pop_pending_gen_for` FIFO walk is O(n) per tool-name

### Problem

`hermes_cli/tui/services/tools.py:1197-1210` — `_pop_pending_gen_for`:
- The primary lookup `self._tool_views_by_gen_index.get(gen_index)` is already O(1).
- The **fallback** FIFO walk (`for gi, view in list(self._tool_views_by_gen_index.items())`) iterates the entire pending-views dict to find the oldest matching `tool_name`. With N pending tool calls of different names, this is O(N) per fallback call.

### Fix

Maintain a secondary index `_pending_gen_by_name: dict[str, collections.deque[int]]` that records the `gen_index` of every GENERATED view keyed by `tool_name`. Push on registration, pop oldest on FIFO fallback:

```python
from collections import deque
# in service __init__:
self._pending_gen_by_name: dict[str, deque[int]] = {}

# on registration (open_tool_generation, etc.):
self._pending_gen_by_name.setdefault(tool_name, deque()).append(gen_index)

# in _pop_pending_gen_for, replace the FIFO walk:
queue = self._pending_gen_by_name.get(tool_name)
while queue:
    gi = queue.popleft()
    view = self._tool_views_by_gen_index.get(gi)
    if view is not None and view.state == ToolCallState.GENERATED:
        del self._tool_views_by_gen_index[gi]
        return view
return None
```

The `while` loop drains stale entries (gen_index already adopted or removed) — amortised O(1) per pop. Also remove the matching gen_index from the queue on the exact-match success path so the FIFO stays accurate.

### Tests (2)

- `test_pop_pending_gen_for_exact_match` — register `(gen=5, tool="X", state=GENERATED)`; call `_pop_pending_gen_for("X", gen_index=5)`; assert view returned, view removed from both dict and name queue
- `test_pop_pending_gen_for_fifo_oldest_first` — register views (gen=1,"X"), (gen=2,"X"), (gen=3,"Y"); call `_pop_pending_gen_for("X")` (no gen_index); assert gen=1 view returned (oldest of "X"); second call returns gen=2; third call returns None

---

## L-TB-4 — `_GUARDRAIL_LINE_RE` silent drop adds no counter or log

### Problem

`hermes_cli/tui/services/tools.py:106, 1153` — when a line matches `_GUARDRAIL_LINE_RE`, it is silently returned with no log, no counter, no metric. This makes it impossible to know in production how often guardrail lines are being dropped.

### Fix

Add a module-level counter to `services/tools.py` and log at DEBUG on every match. `hermes_cli/tui/perf.py` has no `counter_inc` API in HEAD (verified) — use a plain module-local `int`. The counter is observability-only; never read by production code.

Near the top of `services/tools.py`, alongside the existing `_GUARDRAIL_LINE_RE` definition:

```python
_guardrail_drop_count: int = 0  # L-TB-4: observability counter; bump on every guardrail-line suppression
```

At line 1148-1149:

```python
if _GUARDRAIL_LINE_RE.match(line):
    global _guardrail_drop_count
    _guardrail_drop_count += 1
    logger.debug("guardrail line suppressed (#%d): %r", _guardrail_drop_count, line[:80])
    return
```

(`services/tools.py:27` defines `logger = logging.getLogger(__name__)` — use `logger`, not `_log`.)

Module globals normally clash with the project's "no module-state" preference, but observability counters are a recognised exception — the same pattern is used elsewhere (e.g. `_warned_sine_periods` in `animation.py`).

### Tests (2)

- `test_guardrail_drop_increments_counter` — import `hermes_cli.tui.services.tools as tools`; reset `tools._guardrail_drop_count = 0`; call the relevant code path (or directly invoke the matcher branch via test harness); assert `tools._guardrail_drop_count == 1` afterwards
- `test_guardrail_drop_logs_at_debug` — patch `tools.logger.debug`; trigger same path; assert called with format string starting `"guardrail line suppressed"`

---

## L-TB-5 — HERO width-gate skips check at `inp.width == 0`

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:488` — `if want_hero and inp.width and inp.width < self._hero_min_width:`. When `inp.width == 0` (first mount, layout not yet measured), `inp.width` is falsy, so the width gate is skipped and `want_hero` stays True. The block renders as HERO with zero width for one frame.

### Fix

Use the `is not None` form. Treats width=0 as a measured-but-tiny width that fails the min-width check (HERO turned off), while still skipping the gate when width hasn't been measured at all (None):

```python
if want_hero and inp.width is not None and inp.width < self._hero_min_width:
    # Auto-promote width gate. User override (handled above) bypasses
    # this, but auto-promote does not.
    want_hero = False
```

Semantics: `inp.width=0` → gate engages (`0 < _hero_min_width` is True) → HERO blocked. `inp.width=None` → gate skipped, HERO survives. Prefer the `is not None` form over `inp.width or 0` so the intent is explicit at the call site.

### Tests (2)

- `test_hero_blocked_at_zero_width` — `inp.width=0`, eligible block; assert density != HERO
- `test_hero_allowed_above_min_width` — `inp.width=200`, `_hero_min_width=100`; assert HERO eligibility unchanged (no regression)

---

## L-IC-4 — `_raw_candidates` not cleared per search

### Problem

`hermes_cli/tui/input/_path_completion.py:258-278` — `_raw_candidates` accumulates entries across searches without being cleared. A new search that finds fewer results than the previous one retains stale entries from the prior run in the tail.

### Fix

Clear `_raw_candidates` inside `_fire_path_search` (the post-debounce, post-staleness-check site that already clears the visible list via `_push_to_list([])`). Do **not** clear in `_show_path_completions` — its CMP-7 comment explicitly forbids that location, and the deferred clear is intentional so mid-navigation selection survives keystrokes.

At `input/_path_completion.py` ~line 247 (inside `_fire_path_search`), add the accumulator clear immediately before the existing `_push_to_list([])` call:

```python
self._current_batch_key = request.batch_key
# CMP-7: clear the list now (at debounce fire time), not on each keystroke,
# so mid-navigation selection highlight is preserved until results arrive.
self._raw_candidates.clear()  # L-IC-4: drop stale candidates from prior search
self._push_to_list([])
```

`_push_to_list` mutates the visible list; the new line clears the accumulator (`_raw_candidates`) that feeds re-ranking. Both must reset together at the same firing point.

### Tests (2)

- `test_raw_candidates_cleared_on_new_search` — run two searches with different result counts; assert only current-search results present after second search
- `test_raw_candidates_populated_after_search` — run one search; assert `_raw_candidates` contains expected results

---

## L-STA-2 — `_skin_consumers_lock` is `RLock` with no reentrant path

### Problem

`hermes_cli/tui/services/theme.py:43` — `_skin_consumers_lock: threading.RLock = threading.RLock()`. An `RLock` is only needed when the same thread may re-acquire the lock within a critical section. No reentrant path exists here. `RLock` has slightly higher overhead than `Lock`.

### Fix

Downgrade to `threading.Lock()` and update the annotation:

```python
_skin_consumers_lock: "threading.Lock" = threading.Lock()
```

(`threading.Lock` is a factory function, not a class — quote the annotation to keep it as a type hint without importing extras. Behaviour unchanged.)

### Tests (1)

- `test_skin_consumers_lock_is_not_rlock` — `theme._skin_consumers_lock` must not be a `threading.RLock` instance: assert `type(theme._skin_consumers_lock).__name__ == "lock"` (the C-level Lock type) **and** `not isinstance(theme._skin_consumers_lock, type(threading.RLock()))`. The factory-vs-class distinction means `isinstance(..., threading.Lock)` is unreliable; use type-name comparison.

---

## L-STA-3 — `_lerp_hex` uses `int()` truncation vs `animation.py` `round()`

### Problem

`hermes_cli/tui/color_utils.py:61-63` — `_lerp_hex` computes channel values with `int(ar + (br - ar) * t)` (truncation). `hermes_cli/tui/animation.py:200-203` uses `round()` for the same computation. The two lerp functions can disagree by ±1 on channel values for the same inputs, causing subtle color inconsistency in animations that mix both.

### Fix

Align `_lerp_hex` to use `round()`:

```python
r = round(ar + (br - ar) * t)
g = round(ag + (bg - ag) * t)
b_ = round(ab + (bb - ab) * t)
```

### Tests (2)

- `test_lerp_hex_and_animation_lerp_agree` — for same inputs at t=0.5, assert both functions return same channel values
- `test_lerp_hex_round_not_truncate` — at t=0.9 with channel delta of 3, assert rounded result (not truncated)

---

## L-STA-9 — `_apply_alpha` redundant lerp call when `fade_in=True` and `alpha == 1.0`

### Problem

`hermes_cli/tui/drawbraille_renderer.py:88-96`:

```python
def _apply_alpha(self, hex_color: str, alpha: float, fade_in: bool) -> str:
    if fade_in:
        return lerp_color("#000000", hex_color, alpha)
    if alpha >= 1.0:
        return hex_color
    ...
```

The `fade_in=False` branch already short-circuits at `alpha >= 1.0`. The `fade_in=True` branch unconditionally calls `lerp_color` even at `alpha == 1.0` where the result equals `hex_color` (a redundant per-frame computation, not a math bug — `lerp_color(black, h, 1.0)` returns `h` via `round(...)`).

### Fix

Hoist the `alpha >= 1.0` short-circuit above the `fade_in` branch:

```python
def _apply_alpha(self, hex_color: str, alpha: float, fade_in: bool) -> str:
    if alpha >= 1.0:
        return hex_color  # L-STA-9: full opacity short-circuits both branches
    if fade_in:
        return lerp_color("#000000", hex_color, alpha)  # il-hex-1-exempt: CSS var fallback default
    r, g, b = _hex_to_rgb(hex_color)
    return "#{:02x}{:02x}{:02x}".format(round(r * alpha), round(g * alpha), round(b * alpha))
```

### Tests (1)

- `test_apply_alpha_short_circuits_at_full_opacity` — patch `lerp_color` in the module; call `_apply_alpha("#ff8800", 1.0, fade_in=True)`; assert returned value is `"#ff8800"` exactly and `lerp_color` was not called

---

## Implementation order

1. **L-AS-4**, **L-SR-1** — pure renames; zero risk; do first so diffs are clean
2. **L-AS-1** — exception narrowing; self-contained
3. **L-STA-2**, **L-STA-3** — theme/color fixes; independent of streaming
4. **L-STA-9**, **L-SR-6** — performance micro-fixes; independent
5. **L-TB-3**, **L-TB-4**, **L-TB-5** — tool block; same file cluster
6. **L-SR-3** — emoji-mount counter decrement; isolated
7. **L-IC-4** — input path; isolated
8. **L-AS-2**, **L-AS-9** — app.py changes; most file-wide impact, last to minimise merge noise

---

## Test file layout

```python
# tests/tui/test_aud_k_low_code.py

class TestRenameFootnoteDivider:     # 1  (L-SR-1)
class TestWatcherParamName:          # 1  (L-AS-4)
class TestNarrowExceptCenterSplit:   # 2  (L-AS-1)
class TestStartupCrashFlash:         # 1  (L-AS-2)
class TestForcePopAndRefocus:        # 1  (L-AS-9)
class TestEmojiMountsDecrement:      # 2  (L-SR-3)
class TestStripEmojiCache:           # 1  (L-SR-6)
class TestPopPendingFifo:            # 2  (L-TB-3)
class TestGuardrailDropCounter:      # 2  (L-TB-4)
class TestHeroWidthZero:             # 2  (L-TB-5)
class TestRawCandidatesCleared:      # 2  (L-IC-4)
class TestSkinLockDowngrade:         # 1  (L-STA-2)
class TestLerpRounding:              # 2  (L-STA-3)
class TestApplyAlphaShortCircuit:    # 1  (L-STA-9)
# Total: 21 tests
```

All tests use direct unit calls or `types.SimpleNamespace` stubs. No full app mounts.
