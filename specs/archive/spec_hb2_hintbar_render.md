# HintBar — Render & Phase Spec (HB-2)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** HB2-H1..HB2-H3, HB2-M1..HB2-M4, HB2-L1..HB2-L2
**Test file:** `tests/tui/test_hint_render.py`
**Estimated tests:** ~26

---

## Summary

`HintBar.render()` (status_bar.py:426-490) carries three regressions that
silently degrade hint legibility:

1. Markup is stripped from any `self.hint` value (line 454, 444-449),
   reducing flashes that contain `[bold]`, `[dim]`, or color tags to
   bracket-noise.
2. While streaming, the bar pins `Ctrl+C interrupt · Esc dismiss` to the
   left and only appends an active flash if the remaining width fits — so a
   priority-10 `status_error` flash can disappear on narrow terminals or
   render dim when it should be the brightest thing on screen.
3. The streaming-pinned hint hardcodes the long-form text regardless of
   width; the cached `_hints_for("stream", ...)` long/medium/short/minimal
   variants are unused while streaming, so 38-column terminals get clipped.

Several smaller issues compound these (CSS variable lookups duplicated
across three code paths with three different fallback hex codes; phase
recompute relies on `agent_running` watcher to clean up stale `"stream"`
phase; theme switches do not invalidate `_hint_cache`).

This spec rewrites `render()` around a single resolution function and adds
explicit phase-cleanup hooks. No CSS contract changes; no caller-facing API
changes (other than callers being able to set markup-bearing hints, which
they already attempt to do).

---

## HB2-H1 — `self.hint` markup stripped

### Problem

`status_bar.py:453-454`:

```python
if self.hint:
    return Text(self.hint)  # pre-existing: strips markup; fix deferred
```

`Text("...")` treats the input as a literal string — `[bold]X[/]` renders
as the seven-character string `[bold]X[/]`. Callers that emit markup
silently lose styling:

- `density_flash_text()` returns Rich markup (compact tier name dim, etc.).
- `app.py:2308` `"Compact ON  (/density to toggle)"` — currently no markup
  but could be styled.
- `_flash_hint` callers occasionally pass `[bold]` for emphasis.
- `on_status_error` flash text is built as `f"⚠ {value}"` plain — but
  *should* be bold-red so the error stands out (HB2-H2 follow-up).

The render path during streaming has the same defect (line 444-449):

```python
flash_t = Text(flash_hint, style="dim")
```

`flash_hint` is treated as plain text and additionally forced to `dim`,
which is wrong for an error flash. This streaming defect is addressed
transitively by HB2-H2, which replaces the entire streaming branch with
`_render_streaming()` using `_hint_to_text(flash.message)`.

### Fix

Always parse hint values as Rich markup; let callers be responsible for
escape-quoting any literal `[`. Add a helper:

```python
# status_bar.py
def _hint_to_text(raw: str, default_style: str | None = None) -> Text:
    """Parse Rich markup; fall back to plain text if parsing raises."""
    try:
        t = Text.from_markup(raw)
    except Exception:
        _log.debug("hint markup parse failed for %r", raw, exc_info=True)
        t = Text(raw)
    if default_style and not t.spans and not t.style:
        t.stylize(default_style)
    return t
```

Replace the non-streaming call site:

```python
# non-streaming (line 453-454)
if self.hint:
    return _hint_to_text(self.hint)
```

The streaming path is wholly replaced by HB2-H2's `_render_streaming()` which
reads flash text from `_peek_flash().message` (a `FlashState.message` string
already built by the watcher) rather than from `self.hint`. The streaming
snippet at line 442-449 is deleted as part of HB2-H2.

Caller fix-ups (one-shot escape audit during this spec):

- `density_flash_text()` already returns markup — works as-is.
- `on_status_error` (watchers.py:515) resolves the error color and wraps in markup:
  ```python
  # watchers.py — inside on_status_error, after resolving the color:
  _vars = getattr(self.app, "get_css_variables", lambda: {})() or {}
  err_color = _vars.get("status-error-color", "#EF5350")
  flash_text = f"[bold {err_color}]⚠ {value}[/]"
  ```
- All other plain-text callers unchanged (no `[` chars).

### Tests (5)

- `test_hint_markup_parsed_non_streaming` — set `hint = "[bold]X[/]"`; render returns `Text("X")` with bold span.
- `test_hint_markup_parsed_streaming` — streaming + running, feedback returns FlashState(message="[bold red]err[/]", priority=0); `_render_streaming()` renders flash_t with bold-red span (not dim).
- `test_hint_invalid_markup_falls_back_to_plain` — `hint = "[unbalanced"`; render returns plain Text without raising.
- `test_status_error_flash_renders_bold` — trigger `status_error="boom"`; assert HintBar render Text contains "⚠ boom" with bold span on error color.
- `test_streaming_flash_no_forced_dim` — streaming + running, feedback returns FlashState(message="[bold]urgent[/]", priority=0); `_render_streaming()` right-anchors flash with bold span preserved (not forced dim).

---

## HB2-H2 — Error flash invisible/clipped during streaming

### Problem

While streaming + running, `render()` returns a `pinned` Text containing
`Ctrl+C interrupt · Esc dismiss`. An active flash is appended only if
`pinned.cell_len + sep.cell_len + flash_t.cell_len <= width` (line 447).

For a priority-10 `status_error` (`⚠ <40-char clipped message>`) on an
80-column terminal:

- `pinned` cell length is ~28 cells.
- `sep` is 5 cells.
- 80 - 33 = 47 cells available for the flash.
- The error message is truncated to 40 chars in `watchers.py:512-520`
  pre-flash — fine on width 80 but at width 60 the user sees only the
  pinned interrupt hint and *no error*.

Worse: the pinned text is left-anchored, so the user's eye lands on
`Ctrl+C` even though the bigger news is the error.

### Fix

Promote priority-≥NORMAL flashes during streaming: render them on the **left**,
followed by a compact `Ctrl+C` reminder, dropping `Esc dismiss` if width is
tight. Use `feedback.peek("hint-bar")` to access the priority directly via
a new private helper `_peek_flash()`:

```python
# status_bar.py  (add to HintBar class)
def _peek_flash(self) -> "FlashState | None":
    """Return the active FlashState on the hint-bar channel, or None."""
    _feedback = getattr(self.app, "feedback", None)
    if _feedback is None or not hasattr(_feedback, "peek"):
        return None
    try:
        return _feedback.peek("hint-bar")
    except Exception:
        _log.debug("HintBar._peek_flash: peek failed", exc_info=True)
        return None
```

```python
def render(self) -> RenderResult:
    streaming = getattr(self.app, "status_streaming", False)
    running = (
        getattr(self.app, "agent_running", False)
        or getattr(self.app, "command_running", False)
    )
    if streaming and running:
        return self._render_streaming(running=running)
    return self._render_phase(running=running)

def _render_streaming(self, *, running: bool) -> RenderResult:
    k = self._key_color()
    flash = self._peek_flash()
    width = self.content_size.width

    # Promote NORMAL-and-above flashes to left-anchor.
    if flash is not None and flash.priority >= _STREAMING_PROMOTE_PRIORITY:
        body = _hint_to_text(flash.message)   # already styled (bold-red etc.)
        # Append compact interrupt cue on the right, only if width allows.
        cue_full = Text.from_markup(
            f"  [dim]·[/dim]  [bold {k}]{KEY_CTRL_C}[/] [dim]interrupt[/dim]"
        )
        cue_min = Text.from_markup(f"  [dim]·[/dim]  [bold {k}]{KEY_CTRL_C}[/]")
        if body.cell_len + cue_full.cell_len <= width:
            body.append_text(cue_full)
        elif body.cell_len + cue_min.cell_len <= width:
            body.append_text(cue_min)
        return body

    # Default streaming layout — pinned interrupt + optional flash on the right.
    pinned = self._streaming_pinned_text(k, width)
    if flash is not None:
        sep = Text.from_markup("  [dim]|[/dim]  ")
        flash_t = _hint_to_text(flash.message)
        if pinned.cell_len + sep.cell_len + flash_t.cell_len <= width:
            pinned.append_text(sep)
            pinned.append_text(flash_t)
    return pinned
```

`_streaming_pinned_text` selects from cached `_hints_for("stream", k)` long/
medium/short/minimal variants based on width — see HB2-H3.

### Behavior table

| Width | Active flash (priority) | Layout |
|-------|------------------------|--------|
| 120 | none | `Ctrl+C interrupt · Esc dismiss` |
| 120 | LOW (p=0) | `Ctrl+C interrupt · Esc dismiss  \|  <hint>` (right-anchored) |
| 80 | status_error (p=10 = NORMAL) | `[bold red]⚠ msg[/]  ·  Ctrl+C interrupt` (left-promoted) |
| 60 | status_error (p=10) | `[bold red]⚠ msg[/]  ·  Ctrl+C` (left-promoted, cue min) |
| 40 | status_error (p=10) | `[bold red]⚠ msg[/]` (cue dropped) |
| 60 | LOW flash (p=0) | `Ctrl+C interrupt` (right-anchored; hint suppressed — width tight) |

Promotion boundary: `priority >= _STREAMING_PROMOTE_PRIORITY` (≥10). LOW (p=0) flashes
are never promoted; they appear on the right when width allows. NORMAL (p=10) and
above are always promoted to the left anchor.

`feedback.NORMAL` is 10; `feedback.WARN` is 20. `status_error` flashes at
priority=10 (`feedback.NORMAL`), so the promotion threshold must be
`<= feedback.NORMAL` to catch it. Tone-promotion threshold is exposed as a
module constant `_STREAMING_PROMOTE_PRIORITY = feedback.NORMAL` (value 10).
Any flash at priority ≥ 10 (NORMAL, WARN, ERROR, CRITICAL) is promoted; LOW
(0) flashes are not.

### Tests (5)

- `test_streaming_status_error_left_anchored_w120` — streaming + p=10 flash; render starts with `⚠ msg`.
- `test_streaming_status_error_drops_esc_w80` — width 80, p=10; cue contains `Ctrl+C` but not `Esc`.
- `test_streaming_status_error_drops_cue_w40` — width 40, p=10; only the error renders.
- `test_streaming_low_flash_right_anchored` — width 120, p=LOW (0) flash; pinned renders left, flash appended right-of-separator.
- `test_streaming_no_flash_pinned_only` — no flash; pinned renders alone, no trailing separator.

---

## HB2-H3 — Streaming hint hardcodes long form, ignoring width

### Problem

The streaming-pinned text is always:

```python
f"[bold {k}]{KEY_CTRL_C}[/] [dim]interrupt[/dim]  ·  [bold {k}]Esc[/] [dim]dismiss[/dim]"
```

(line 439-440 and the equivalent shimmer base in `_build_streaming_hint`,
line 167-185). On 38-column terminals the rendered text wraps or clips.

`_hints_for("stream", k)` already returns:

```python
long_     = "Ctrl+C interrupt · Esc dismiss"
short     = "Ctrl+C · Esc"
minimal   = "Ctrl+C"
```

These variants are computed but never consulted while streaming.

### Fix

Centralize the streaming-pinned text in a width-aware helper that reuses
the cached variants:

```python
def _streaming_pinned_text(self, key_color: str, width: int) -> Text:
    hints = _hints_for("stream", key_color)
    if width >= 78:
        markup = hints["long"]
    elif width >= 48:
        markup = hints["short"]
    else:
        markup = hints["minimal"]
    return Text.from_markup(markup)
```

`_build_streaming_hint` (used by the shimmer) similarly accepts a width
hint and degrades gracefully:

```python
def _build_streaming_hint(
    key_color: str, width: int = 120,
) -> tuple[Text, list[tuple[int, int]]]:
    text = Text()
    badges: list[tuple[int, int]] = []

    def badge(key: str, desc: str | None, sep: bool = False) -> None:
        if sep:
            text.append("  ·  ", style="dim")
        start = len(text)
        text.append(key, style=Style(color=key_color, bold=True))
        badges.append((start, len(text)))
        if desc:
            text.append(f" {desc}", style="dim")

    if width >= 78:
        badge(KEY_CTRL_C, "interrupt")
        badge("Esc", "dismiss", sep=True)
    elif width >= 48:
        badge(KEY_CTRL_C, None)
        badge("Esc", None, sep=True)
    else:
        badge(KEY_CTRL_C, None)
    return text, badges
```

Caller in `_shimmer_start` passes `self.content_size.width` (or 120 fallback
during pre-mount).

### Tests (4)

- `test_streaming_pinned_long_at_w120` — width 120, returns long form including "interrupt" and "dismiss".
- `test_streaming_pinned_short_at_w60` — width 60, returns "Ctrl+C · Esc" (no descs).
- `test_streaming_pinned_minimal_at_w38` — width 38, returns just "Ctrl+C".
- `test_shimmer_base_respects_width` — `_build_streaming_hint(k, width=60)` returns base text matching short variant; `badges` list contains 2 ranges.

---

## HB2-M1 — CSS variable resolution duplicated across paths

### Problem

`render()` calls `self.app.get_css_variables()` directly twice (line 435,
459), and `_get_key_color()` separately (line 284-291). Three different
fallback strategies:

- `_get_key_color`: `accent-interactive` → `primary` → `#5f87d7`.
- line 435: `accent-interactive` → `#5f87d7` (no `primary` fallback).
- line 459: `spinner-shimmer-dim` → `#6e6e6e`, `spinner-shimmer-peak` →
  `#909090`.

A skin that defines `primary` but not `accent-interactive` produces
inconsistent results between idle and streaming paths.

### Fix

Single resolver method on the widget:

```python
def _vars(self) -> dict[str, str]:
    """Return CSS vars dict with empty-dict fallback. Cached per-render only."""
    try:
        return self.app.get_css_variables() or {}
    except Exception:
        _log.debug("get_css_variables failed in HintBar", exc_info=True)
        return {}

def _key_color(self, vars_: dict[str, str] | None = None) -> str:
    v = vars_ if vars_ is not None else self._vars()
    return v.get("accent-interactive", v.get("primary", "#5f87d7"))

def _shimmer_colors(self, vars_: dict[str, str] | None = None) -> tuple[str, str]:
    v = vars_ if vars_ is not None else self._vars()
    return (
        v.get("spinner-shimmer-dim",  "#6e6e6e"),
        v.get("spinner-shimmer-peak", "#909090"),
    )
```

`render()` calls `self._vars()` once at the top and threads the dict
through. `_get_key_color` becomes a thin alias for backward compatibility
(deprecated; remove after 2026-06-30).

### Tests (3)

- `test_key_color_uses_accent_interactive` — vars define both; returns `accent-interactive`.
- `test_key_color_falls_back_to_primary` — vars define only `primary`; returns it.
- `test_key_color_hardcoded_fallback` — vars empty; returns `#5f87d7`.

---

## HB2-M2 — `_hint_cache` not invalidated on theme change

### Problem

`_hint_cache: dict[tuple[str, str], dict[str, str]]` (module-level, line 47)
is keyed on `(phase, key_color)`. Switching skins changes the resolved
`accent-interactive`, so the cache key naturally changes and stale entries
remain in memory but become unreachable. With 11 bundled skins × 8 phases =
88 entries max — bounded.

But: the cache grows monotonically and is never cleared on `/skin reload`
or test teardown. Tests that call `_hints_for("idle", "#aaa")` 1000 times
with synthesised colors leak entries.

### Fix

Bound the cache at 32 entries with simple FIFO eviction. Clear-on-skin
helper exposed for tests:

```python
_HINT_CACHE_MAX = 32

def _hints_for(phase: str, key_color: str) -> dict[str, str]:
    cache_key = (phase, key_color.lower())
    if cache_key in _hint_cache:
        return _hint_cache[cache_key]
    if len(_hint_cache) >= _HINT_CACHE_MAX:
        # FIFO: drop oldest insertion (dict preserves insertion order).
        oldest = next(iter(_hint_cache))
        _hint_cache.pop(oldest, None)
    _hint_cache[cache_key] = _build_hints(phase, key_color)
    return _hint_cache[cache_key]


def _clear_hint_cache() -> None:
    """Test/utility hook — clear cached hint variants."""
    _hint_cache.clear()
```

`hermes_cli.tui.theme_manager` calls `_clear_hint_cache()` from the
`apply_skin` exit point so render after skin change uses fresh colors.

### Tests (3)

- `test_hint_cache_bounded` — call `_hints_for` with 40 distinct key colors; assert `len(_hint_cache) <= 32`.
- `test_hint_cache_clears_on_skin_change` — populate cache, call `_clear_hint_cache()`, assert empty.
- `test_hint_cache_fifo_eviction_order` — first inserted entry is the first evicted at overflow.

---

## HB2-M3 — Stale phase fallback only triggers on next render

### Problem

`render()` lines 475-478 contain a defensive guard:

```python
if phase in ("stream", "file") and not _running:
    self._phase = "idle"
    phase = "idle"
```

This is reactive cleanup — phase remains "stream" until the next render
fires. If `_on_streaming_change(False)` happens before `agent_running`
reactive flips (race window observed during fence-end), the bar may show
stream-phase text for one frame.

### Fix

Make `set_phase` and `_on_streaming_change` actively recompute:

```python
def _on_streaming_change(self, streaming: bool = False) -> None:
    if streaming and self._shimmer_timer is not None:
        self._shimmer_stop()
    elif not streaming:
        running = (
            getattr(self.app, "agent_running", False)
            or getattr(self.app, "command_running", False)
        )
        # Phase eviction: drop stale stream/file phase the moment streaming ends
        # if neither agent nor command is running.
        if not running and self._phase in ("stream", "file"):
            self._phase = "idle"
        elif self._phase in ("stream", "file") and getattr(self.app, "_animations_enabled", True):
            self._shimmer_start()
    self.refresh()
```

The render-time guard remains as a belt-and-braces fallback (handles edge
cases where neither watcher fires), but is no longer the primary path.

### Tests (3)

- `test_streaming_end_evicts_stale_stream_phase` — streaming False, running False, phase was "stream"; after `_on_streaming_change(False)` phase is "idle".
- `test_streaming_end_keeps_stream_phase_when_running` — running True; phase stays "stream", shimmer restarts.
- `test_render_guard_still_resets_orphan_phase` — bypass watcher (set _phase manually); render() resets it. (Belt-and-braces.)

---

## HB2-M4 — `set_phase` short-circuit prevents shimmer restart

### Problem

`set_phase` line 366-367:

```python
if phase == self._phase:
    return  # shimmer-state changes driven by _on_streaming_change, not set_phase
```

If `set_phase("stream")` is called while phase is already "stream" but
shimmer was stopped (e.g. `reduced-motion` was just toggled off), the
shimmer doesn't restart. Today this is masked because callers also flip
`agent_running` which triggers `_on_streaming_change`. After
HB2-M3 the dependency is explicit; remove the short-circuit pitfall by
checking shimmer state too:

```python
def set_phase(self, phase: str) -> None:
    same_phase = (phase == self._phase)
    if same_phase and self._shimmer_state_consistent_with_phase(phase):
        return
    self._shimmer_stop()
    self._phase = phase
    streaming = getattr(self.app, "status_streaming", False)
    if phase in ("stream", "file") and not streaming and self._should_shimmer():
        self._shimmer_start()
    else:
        self.refresh()
```

Helpers:

```python
def _should_shimmer(self) -> bool:
    running = (
        getattr(self.app, "agent_running", False)
        or getattr(self.app, "command_running", False)
    )
    return running and getattr(self.app, "_animations_enabled", True)

def _shimmer_state_consistent_with_phase(self, phase: str) -> bool:
    if phase in ("stream", "file") and self._should_shimmer():
        return self._shimmer_timer is not None
    return self._shimmer_timer is None
```

### Tests (2)

- `test_set_phase_same_phase_restarts_shimmer_when_inconsistent` — phase already "stream", shimmer stopped, animations re-enabled; `set_phase("stream")` starts shimmer.
- `test_set_phase_same_phase_no_op_when_consistent` — phase already "idle", shimmer stopped (correct); `set_phase("idle")` does not refresh or touch timer.

---

## HB2-L1 — Idle-phase hint dedup via `key=`

### Problem

When the agent transitions IDLE → typing → IDLE rapidly, watchers issue
multiple `set_hint_phase` calls. The cached `_hints_for("idle", k)` dict
is reused, but every transition still triggers a `refresh()`. Cosmetic;
no user-visible bug.

### Fix

Acceptable as-is. Documented for completeness; no code change. Optional
micro-optimization: `set_hint_phase` returns early when phase unchanged
(already does — line 366).

### Tests

None — closed by inspection.

---

## HB2-L2 — `KEY_*` constants exported

### Problem

`KEY_ENTER`, `KEY_TAB`, etc. are module-locals in `status_bar.py`. Tests
in `test_hint_render.py` need to import them.

### Fix

Already exported via `widgets/__init__.py` ToDo list — verify, add if
missing:

```python
# widgets/__init__.py
from .status_bar import (
    KEY_ENTER, KEY_TAB, KEY_SPACE, KEY_ESC, KEY_UP, KEY_DOWN,
    KEY_CTRL_C, KEY_CTRL_F, KEY_CTRL_SHIFT_H, KEY_CTRL_J, KEY_CTRL_Z,
    HINT_MAX_PRIMARY,
)
```

### Tests (1)

- `test_key_constants_importable` — all `KEY_*` and `HINT_MAX_PRIMARY` importable from `hermes_cli.tui.widgets`.

---

## Implementation order

1. **HB2-M1** — CSS var resolver consolidation. Pure refactor; no behavior change. Lands first to give later issues a clean variable plumbing.
2. **HB2-M2** — cache bounding + clear hook. Independent.
3. **HB2-H1** — markup parsing helper + `_hint_to_text`. Caller fix-up in `watchers.py:515` resolves `status-error-color` from `get_css_variables()`; land after M1 so the resolver pattern is established.
4. **HB2-H3** — width-aware streaming pinned text. Independent of H1.
5. **HB2-H2** — error promotion during streaming. Depends on H1 (markup) + H3 (width-aware pinned text) + access to `feedback.peek` priority field.
6. **HB2-M3** — phase eviction in `_on_streaming_change`. Independent.
7. **HB2-M4** — `set_phase` shimmer-state guard. Depends on M3 helpers (`_should_shimmer`).
8. **HB2-L2** — export check. Trailing.

---

## Test file layout

```python
# tests/tui/test_hint_render.py

class TestMarkupParsing:           # 5  (HB2-H1)
class TestStreamingErrorPromotion: # 5  (HB2-H2)
class TestStreamingWidthVariants:  # 4  (HB2-H3)
class TestCssVarResolver:          # 3  (HB2-M1)
class TestHintCache:                # 3  (HB2-M2)
class TestPhaseEviction:           # 3  (HB2-M3)
class TestSetPhaseShimmer:         # 2  (HB2-M4)
class TestKeyConstantExports:      # 1  (HB2-L2)
# Total: 26
```

Tests use `_FakeApp` with stub `feedback`, `get_css_variables`, and the
existing `_FakeTP` widget-stub pattern (see
`feedback_textual_widget_test_stubs.md`). One test per class uses
`run_test()` to verify mounted-DOM rendering for the pinned-streaming layout.

---

## Risk / rollback

- Each issue is a self-contained commit.
- Markup parsing change (H1) is the only user-visible visual change; could
  surface accidental literal-bracket strings in callers as styled output.
  Audit script: grep for `feedback.flash.*"\[` to enumerate every
  markup-bearing flash string before merge — all are intentional.
- HB2-H2 changes the streaming layout when an error is active. Keep
  feature flag `_STREAMING_PROMOTE_PRIORITY = feedback.NORMAL`; setting to
  `999` (unreachable) reverts to legacy right-anchored behavior without
  a code revert.

---

## Cross-reference

- HB-1 (`spec_hb1_hint_channel_discipline.md`) is a **prerequisite** for the
  `feedback.peek("hint-bar")` reads in HB2-H2 to be authoritative. Land HB-1
  first; HB-2 can land independently after.
- `docs/concept.md` — unaffected (frozen; tool-block subsystem only).
- `docs/composer-concept.md` — unaffected.
- Project memory `feedback_textual_widget_test_stubs.md` — applies to test
  stubs used here; no update needed.
