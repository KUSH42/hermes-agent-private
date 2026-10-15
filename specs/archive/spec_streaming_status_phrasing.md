# SS — Streaming Status Phrasing Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-09 MED-7 (`… tok/s` placeholder), MED-8 (`Working hard… (128s)` collision with tool timing)
**Test file:** `tests/tui/test_ss_phrasing.py`
**Estimated tests:** ~10

---

## Summary

Two streaming-status surfaces use phrasing that confuses the reader:

1. **Reasoning header tok/s placeholder** — uses em-ellipsis `…` (`… tok/s · 43.2s`) before the first chunk produces a measurable rate. Other "no-data-yet" placeholders in the codebase use `—`; `…` incorrectly signals "loading / continuing" rather than "not available yet."
2. **`Working hard… (128s)`** — appears when one tool already completed in 15.8s and another in 7s, yet the long-wait label reads as "this thing has been working for 128 s," which the reader naturally attributes to the *currently rendered* tool. The 128s is the overall wall-clock for the streaming reply.

This spec normalises the placeholder character and disambiguates the long-wait label with explicit scope.

**Freeze compatibility:** SS-PH-M1 touches only `renderers.py` and `body_renderers/_grammar.py` (source file constants only — no concept.md clause). SS-PH-M2 touches `thinking.py` and `status_bar.py` — the status/hint surface explicitly identified as out-of-scope for the tool-block freeze (`docs/concept.md` line 911: "belongs to a session strip / status bar surface, not the tool block's axes"). Neither issue introduces new axis values, new PHASE/KIND/DENSITY vocabulary, or new concept.md contract clauses. Both are in-scope under the v3.6 freeze.

---

## SS-PH-M1 — Standardise no-data placeholder character

### Problem

`hermes_cli/tui/widgets/renderers.py:876` (`_response_metrics_text`) renders `… tok/s` when streaming is active but no rate measurement has arrived yet:

```python
# renderers.py:874-876
if self._response_tok_s is not None:
    parts.append(f"{self._response_tok_s:.0f} tok/s")
elif self._response_streaming:
    parts.append("… tok/s")   # ← uses … (U+2026 HORIZONTAL ELLIPSIS)
```

The glyph channel already uses `…` for "truncation / elision" (e.g. `…+N more`, `… N earlier` in concept.md §Body truncation contract). Using `…` here for "no data yet" creates a semantic collision: a user expecting `…` to mean "more content below" will mis-read the header. Other "no data" positions in the codebase render `—` (em dash, U+2014).

No `status_bar.py` call site renders `… tok/s`; the sole location is `renderers.py:876`.

### Fix

1. Add `GLYPH_NO_DATA = "—"` to `hermes_cli/tui/body_renderers/_grammar.py` alongside existing glyph constants (e.g. after `GLYPH_WARNING = "⚠"` at line 32). Do **not** add a concept.md changelog entry — the rule is a local code convention, not a new axis contract.

2. In `renderers.py`, import `GLYPH_NO_DATA` from `body_renderers._grammar` and replace the `… tok/s` literal:

```python
# renderers.py — replace line 876
elif self._response_streaming:
    parts.append(f"{GLYPH_NO_DATA} tok/s")
```

3. No other call sites require changes in this issue (SS-PH-M1 scope is limited to the `_response_metrics_text` path).

### Tests (3)

- `test_reasoning_header_uses_dash_when_no_rate` — construct a `TitledRule` instance (class at `renderers.py:791`) with `_response_streaming=True`, `_response_tok_s=None`; call `_response_metrics_text()`; assert the result contains `"— tok/s"` and does not contain `"…"`.
- `test_reasoning_header_replaces_dash_on_first_chunk` — call `set_response_metrics(tok_s=42.0, elapsed_s=5.5, streaming=True)` on the same stub; assert `_response_metrics_text()` returns `"42 tok/s · 5.5s"` (no dash; elapsed ≥ 5s so `_format_duration_v4` returns `"5.5s"`).
- `test_glyph_no_data_constant_is_em_dash` — import `GLYPH_NO_DATA` from `body_renderers._grammar`; assert `GLYPH_NO_DATA == "—"` (U+2014, not U+2015 or U+2212).

All three tests use direct method calls on `TitledRule` stubs (set `_response_streaming`, `_response_tok_s`, `_response_elapsed_s` directly — no DOM mount needed; `_response_metrics_text()` has no widget dependencies).

---

## SS-PH-M2 — Long-wait label disambiguation

### Problem

`hermes_cli/tui/widgets/thinking.py:897–915` (`_get_label_text`) renders elapsed-time labels that conflate per-reply wall-clock with per-tool wall-clock:

```python
# thinking.py:902-913 (current)
if self._substate == "LONG_WAIT" and self._cfg_show_elapsed:
    n = int(elapsed)
    if elapsed >= 120:
        prefix = "Working hard"    # line 907
    elif elapsed >= 60:
        prefix = "Still thinking"  # line 909
    elif elapsed >= 30:
        prefix = "Thinking deeply" # line 911
    else:
        prefix = "Thinking"        # line 913
    ...
    return f"{prefix}… ({n}s){stall_str}"
```

With multiple tool calls completing at 15.8s and 7s, a reader sees `Working hard… (128s)` and attributes 128s to the *currently rendered* tool block, not to the overall reply.

The label is correct for the "pure thinking" phase (no chunks yet, no tool active). But once `status_streaming` transitions to `True` in `app.py` (line 428, set at lines 2063/2067), the ThinkingWidget is hidden — so the conflation only arises during the LONG_WAIT→streaming transition window and when ThinkingWidget is still visible while a tool is concurrently active.

Two-part fix:

**Part A** — Retain existing phrasing variants in ThinkingWidget for the pure thinking phase, but change the elapsed format from `(128s)` to the short form produced by `format_elapsed_short` (see SS-PH-L1). The parenthesis wrapper is replaced by a `·` separator, matching the status bar's visual rhythm:

```
Before: "Working hard… (128s)"
After:  "Working hard… · 2:08"
```

**Part B** — The `StreamingStatusLine` section in `status_bar.py` (the "streaming" label rendered at lines ~988–993 in `StatusBar.render`) gains an elapsed suffix when `status_streaming` is `True`. A new app reactive `status_streaming_elapsed_s: reactive[float] = reactive(0.0)` is introduced on `app.py`. This reactive is updated on each streaming chunk in `_on_streaming_chunk` (same location as `status_tok_s` is updated, around line 2138). `StatusBar.render` reads `app.status_streaming_elapsed_s` and appends `· {format_elapsed_short(elapsed_s)}` to the streaming label when elapsed ≥ 8.0 s (threshold avoids cluttering short replies).

### Behavior table

| Phase | `status_streaming` | Tool active | ThinkingWidget visible | StatusBar streaming label |
|---|---|---|---|---|
| Pre-first-chunk, < LONG_WAIT threshold | `False` | No | No (hidden by CSS) | n/a (not streaming) |
| LONG_WAIT (≥ 30s, no chunks) | `False` | No | Yes | n/a (not streaming) |
| LONG_WAIT label (any prefix variant) | — | — | Yes | `{prefix}… · {format_elapsed_short(elapsed)}` |
| Streaming reply, elapsed < 8s | `True` | Either | No | `streaming` (no elapsed suffix) |
| Streaming reply, elapsed ≥ 8s | `True` | Either | No | `streaming · {format_elapsed_short(elapsed)}` |

**Out of scope for this spec:** stalled-streaming label in the status bar (no existing `status_stalled` reactive; introducing one is a separate spec).

### Tests (4)

- `test_thinking_label_long_wait_format` — construct a `ThinkingWidget` stub; set `_substate="LONG_WAIT"`, `_cfg_show_elapsed=True`, `_last_token_time=None`; call `_get_label_text(128.0)`; assert result equals `"Working hard… · 2:08"` (not `"(128s)"`).
- `test_thinking_label_still_thinking_format` — same setup with `elapsed=75.0`; assert result equals `"Still thinking… · 1:15"`.
- `test_status_bar_streaming_label_no_suffix_below_threshold` — build a `types.SimpleNamespace` app with `status_streaming=True`, `status_streaming_elapsed_s=5.0`, all other `status_*` defaults; call `StatusBar.render()` via `_FakeTP` (size 80×1); assert the string `"streaming"` appears and the elapsed suffix `"· "` does **not** follow it.
- `test_status_bar_streaming_label_with_elapsed` — same setup with `status_streaming_elapsed_s=128.0`; assert render output contains the substring `"streaming · 2:08"`.

No full DOM mount required for M2 Part A tests (direct `_get_label_text` calls with field injection). Part B tests use `_FakeTP` subclass pattern per `feedback_textual_widget_test_stubs.md`.

---

## SS-PH-L1 — Format helper for elapsed seconds

### Problem

Multiple call sites format elapsed seconds with inconsistent output:
- `thinking.py` renders `(128s)` (parenthesized raw seconds).
- `_format_duration_v4` in `tool_blocks/_shared.py:311` renders `128s` for <600s, `2m8s` for ≥600s — this is tool-duration vocabulary, not reply-elapsed vocabulary.
- `_format_elapsed_compact` in `widgets/utils.py:368` delegates to `_format_duration_v4` which produces `2m8s` format, not `2:08`.

The desired reply-elapsed format is: `12.3s` for < 60s, `2:08` for ≥ 60s (mm:ss colon-separated), `1:02:08` for ≥ 3600s. `_format_elapsed_compact` does **not** produce this — it produces `2m8s` via `_format_duration_v4`. A new `format_elapsed_short` function is required (not a rename of the existing one, which has callers expecting `2m8s` output).

### Fix

Add `format_elapsed_short(seconds: float) -> str` in `hermes_cli/tui/widgets/utils.py` after `_format_elapsed_compact` (after line 375):

```python
def format_elapsed_short(seconds: float) -> str:
    """Format reply elapsed time in short human form.

    < 60s  → '12.3s'
    < 3600s → '2:08'  (mm:ss, zero-padded seconds)
    ≥ 3600s → '1:02:08'  (hh:mm:ss)
    """
    s = max(0.0, float(seconds))
    if s < 60.0:
        return f"{s:.1f}s"
    total_s = int(s)
    if total_s < 3600:
        return f"{total_s // 60}:{total_s % 60:02d}"
    return f"{total_s // 3600}:{(total_s % 3600) // 60:02d}:{total_s % 60:02d}"
```

Export via `hermes_cli/tui/widgets/__init__.py` re-export block (line ~53 area).

### Tests (3)

- `test_format_elapsed_short_seconds` — `format_elapsed_short(12.3)` → `"12.3s"`.
- `test_format_elapsed_short_minutes` — `format_elapsed_short(128.0)` → `"2:08"`.
- `test_format_elapsed_short_hours` — `format_elapsed_short(3728.0)` → `"1:02:08"`.

All tests are pure unit tests with no mocking required.

---

## Implementation order

1. **SS-PH-L1** first — `format_elapsed_short` is a dependency of SS-PH-M2 Part A and Part B.
2. **SS-PH-M1** — placeholder character change in `renderers.py` and `_grammar.py`. Independent of M2.
3. **SS-PH-M2** — long-wait label disambiguation. Depends on L1 (for `format_elapsed_short`). Part A modifies `thinking.py`; Part B adds `status_streaming_elapsed_s` reactive to `app.py` and reads it in `StatusBar.render`.

---

## Test file layout

```python
# tests/tui/test_ss_phrasing.py

class TestNoDataDashPlaceholder: ...   # 3 tests  (SS-PH-M1)
class TestLongWaitLabel: ...           # 4 tests  (SS-PH-M2)
class TestFormatElapsedShort: ...      # 3 tests  (SS-PH-L1)
# Total: 10 tests
```

All tests use `types.SimpleNamespace` / `_FakeTP` stubs for widget-level tests and direct method calls for pure-function tests. No full app runs (no `run_test`/pilot). The `_FakeTP` pattern follows `feedback_textual_widget_test_stubs.md`.
