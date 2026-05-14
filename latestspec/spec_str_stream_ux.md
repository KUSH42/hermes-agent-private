# Streaming / Thinking / Nameplate / Output Pane UX (SPEC-STR)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** STR-1..18
**Test file:** `tests/tui/test_stream_ux.py`
**Estimated tests:** ~24
**Concept doc:** None (no single concept doc owns the streaming surface).

---

## Summary

Five HIGH defects all stem from time-based logic where event-based would honour reality: thinking widget "Connecting…" expires on wall-clock not first token; nameplate decrypt plays full 5s even when content has already streamed; indented-code requires a preceding blank line; thinking shimmer never reaches its accent endpoint due to lerp aliasing; "↓ scrolled" badge has no count for non-streaming content arrivals.

This spec rewires the time-gates to event-gates and closes the secondary defects (banner non-removal, late-emoji full rewrite, narrow-resize demote, inline math regex).

TBV-2 (stall glyph header tier) is implemented in SPEC-TBV, not here. SPEC-STR's STR-5 (shimmer endpoint) and STR-7 (microcopy width) are independent fixes.

---

## STR-1 — Thinking "Connecting…" gates on first-token arrival, not wall clock

### Problem

`widgets/thinking.py:950-952, 915`. STARTED → WORKING transitions when `elapsed >= 0.5s`. No correlation with real liveness.

### Fix

Add a new property `_can_advance_from_started` to `ThinkingWidget`. At `thinking.py:950-952`, replace the `elapsed >= 0.5` check with `if not self._can_advance_from_started: return`. The property is:

```python
@property
def _can_advance_from_started(self) -> bool:
    if self._last_token_time is not None:
        return True  # any token arrived → advance immediately
    return (now() - self._started_at) >= 5.0  # deadline fallback
```

Keep the 5s fallback for never-arriving streams (network errors etc).

### Tests

- `test_thinking_stays_connecting_until_first_token`
- `test_thinking_advances_on_first_token`
- `test_thinking_advances_at_5s_deadline_fallback`

---

## STR-2 — `↓ scrolled` badge counts all content arrivals

### Problem

`widgets/output_panel.py:682, 273`. Counter only increments via `scroll_end_if_pinned` from streaming chunks. Tool-panel mounts, plan updates, image bars, banners don't increment.

### Fix

Create method `_increment_anchored_pending_count(self, count: int = 1) -> None` on `OutputPanel` that increments `self._anchored_pending_count` by `count` and calls `self.refresh()` to update the badge. Hook `ToolPanel.on_mount` and `MessagePanel.on_mount` to call this method on `OutputPanel` if the user is not at bottom. Badge renders `↓ N new`.

### Tests

- `test_badge_increments_on_tool_panel_mount`
- `test_badge_increments_on_streaming_chunk`
- `test_badge_clears_on_jump_to_bottom`
- `test_badge_zero_while_pinned`

---

## STR-3 — Nameplate decrypt snaps to IDLE on first `transition_to_active`

### Problem

`widgets/nameplate.py:520, 412, 249`. STARTUP keeps ticking until 5s _MIN_ANIM_S regardless of first content.

### Fix

Update signature to `def transition_to_active(self, label: str, *, tier: AccentTier | None = None) -> None:`. Add STARTUP check at the top: `if self._state == State.STARTUP: self._snap_to_idle()` (immediate, bypasses `_MIN_ANIM_S` gate). After that, if `tier is not None: self.set_tier(tier)`. Then continue with the existing morph from IDLE logic.

STR-13 requires the same signature change — see STR-13 below for details. STR-13 tests are implicitly covered by the `test_nameplate_startup_snaps_on_active` test here (which must also pass `tier` through).

### Tests

- `test_nameplate_startup_snaps_on_active`
- `test_nameplate_idle_morphs_normally`
- `test_nameplate_no_decrypt_during_stream`

---

## STR-4 — Indented-code detection accepts `:` intro label

### Problem

`response_flow.py:1437-1447` hard-gates `self._prev_raw.strip() == ""`. Skips real code following `Here is the function:`.

### Fix

```python
is_blank = self._prev_raw.strip() == ""
is_intro = self._is_code_intro_label(self._prev_raw)
if is_indented_line and (is_blank or is_intro):
    # treat as code
```

`_is_code_intro_label` already exists; widen the gate.

### Tests

- `test_indented_code_after_intro_label`
- `test_indented_code_after_blank`
- `test_indented_continuation_not_treated_as_code`

---

## STR-5 — Thinking shimmer reaches accent endpoint

### Problem

`streaming_microcopy.py:71-77` — `(t + i/n) % 1.0` per-char never hits exact 1.0. Color washed out. Known pitfall.

### Fix

Replace the per-char modulo with a clamped triangular wave:

```python
raw = (t + i / max(len(label), 1)) * 2
factor = raw % 2.0
if factor > 1.0:
    factor = 2.0 - factor  # fold back → explicit 1.0 at peak
color = lerp_color(chroma_a, chroma_b, factor)
```

This explicitly reaches `factor=1.0` at the wave peak.

### Tests

- `test_shimmer_reaches_accent_at_peak_phase`
- `test_shimmer_reaches_chroma_a_at_trough`
- `test_shimmer_no_endpoint_aliasing`

---

## STR-6 — Reserve-clear timer cancelable on rapid retry

### Problem

`widgets/output_panel.py:419-424`. `set_timer` lambda not registered with `_register_timer`; rapid `interrupt → new turn` leaves phantom row.

### Fix

Declare `self._reserve_clear_timer: object | None = None` in `OutputPanel.__init__`. Then register with:

```python
self._reserve_clear_timer = self._register_timer(
    0.2, self._clear_thinking_reserve, name="reserve-clear")
```

Cancel-and-restart on `flush_live`.

### Tests

- `test_reserve_clear_cancelled_on_re_flush`
- `test_reserve_clear_fires_once`

---

## STR-7 — Width-aware microcopy line

### Problem

`streaming_microcopy.py:135-141`. Full segments always appended; narrow terminals wrap awkwardly.

### Fix

Add `width: int = 120` parameter to `microcopy_line` at `streaming_microcopy.py:147`. After assembling the full text, while `cell_len(text) > width - 2`, drop segments in priority order: rate first, then bytes, then elapsed.

### Tests

- `test_microcopy_full_at_120`
- `test_microcopy_drops_rate_at_70`
- `test_microcopy_drops_bytes_at_50`

---

## STR-8 — Section-rule blank only marked consumed on commit

### Problem

`response_flow.py:912-924`. `_section_rule_pending_blank` consumed before re-entrant `_commit_to_log`; if dedup eats the blank, user gets no separator.

### Fix

Capture `old_len = len(self._log_plains)` before calling `_commit_to_log`. After commit, set `self._section_rule_pending_blank = False` only if `len(self._log_plains) > old_len`.

### Tests

- `test_section_rule_blank_committed`
- `test_section_rule_blank_retained_when_dedup_consumes`

---

## STR-9 — Emoji-suffix rewrite short-circuits and batches

### Problem

`response_flow.py:1020-1026, 1793`. Every late emoji-suffix update rewrites the full prose log.

### Fix

At the start of the emoji-suffix update: `if new_text.plain == self._log_plains[idx]: return  # style-only, skip rewrite`. Batch contiguous updates via `self.call_after_refresh(self._flush_emoji_updates)`.

### Tests

- `test_emoji_suffix_noop_when_plain_equal`
- `test_emoji_suffix_batched_within_one_refresh`

---

## STR-10 — TurnWarningBanner auto-removes on next turn

### Problem

`widgets/output_panel.py:331-347`. Banner stays mounted; stacks across turns.

### Fix

Use option (a): mount `TurnWarningBanner` as a child of the current `MessagePanel` (not `OutputPanel`), so MessagePanel removal on the next turn automatically removes the banner.

### Tests

- `test_banner_removed_on_next_turn`
- `test_banner_no_stacking`

---

## STR-11 — Thinking demote on resize

### Problem

`widgets/thinking.py:530-534`. `_resolve_mode` runs only at `activate()`. Mid-turn resize from 120 → 60 cols leaves DEFAULT mode eating viewport.

### Fix

Add a new `on_resize` handler to `ThinkingWidget`. Check `self._state == State.ACTIVE` and `self._active_mode != self._resolve_mode(self._ceiling_mode)` before calling `self.set_mode(...)`:

```python
def on_resize(self, event) -> None:
    if self._state == State.ACTIVE and self._active_mode != self._resolve_mode(self._ceiling_mode):
        self.set_mode(self._resolve_mode(self._ceiling_mode))
```

### Tests

- `test_thinking_demotes_on_narrow_resize`
- `test_thinking_promotes_on_wide_resize`

---

## STR-12 — Inline math regex accepts ASCII operators

### Problem

`response_flow.py:1582-1583, 162`. `_INLINE_MATH_RE` requires `\frac`/`\left`/etc. Simple `$E=mc^2$` skipped; rendered as italic.

### Fix

The current `_INLINE_MATH_RE` at `response_flow.py:163-167` uses `([^$\n]{1,120})` which technically matches `^` and `_`. The real issue is the regex requires known LaTeX patterns via a look-ahead OR just a long-enough body. Validate with a unit test: `$E=mc^2$` should match. If it does, STR-12 is a no-op — leave a comment in the test and mark resolved. If it doesn't, add `^` and `_` as required body chars.

### Tests

- `test_inline_math_simple_caret` — asserts `$E=mc^2$` matches; if the test passes without code change, mark with `# STR-12 confirmed no-op`
- `test_inline_math_simple_underscore`
- `test_currency_not_treated_as_math`

---

## STR-13 — Nameplate tier on `transition_to_active`

### Problem

`widgets/nameplate.py:256-267`. `set_tier` exists but not called from `transition_to_active`. Tool-category color not honoured during running.

### Fix

STR-3 and STR-13 require the same signature change on `transition_to_active` at `nameplate.py:256`. The full merged fix is described in STR-3. Specifically for STR-13: after the STARTUP snap, if `tier is not None: self.set_tier(tier)`. Caller passes tier derived from current tool category.

### Tests

- `test_nameplate_accepts_tier`
- `test_nameplate_uses_tier_after_transition`

Note: these tests are in addition to (not replacements for) the STR-3 tests. The `test_nameplate_startup_snaps_on_active` test in STR-3 must also exercise tier passing.

---

## STR-14..18 — LOW

- **STR-14** — `widgets/image_bar.py:60-84` consults `self.app.has_class("reduced-motion")` before shimmer.
- **STR-15** — `widgets/prose.py:600-601` logs warning (once) when prefix-sum rebuild triggers in production.
- **STR-16** — `character_pacer.py:60, 104` — single warning location.
- **STR-17** — `response_flow.py:173, 249` — shortcode and emoji dedup run both normalisers before comparison.
- **STR-18** — Reserve-clear timer cancelled by `cancel_streaming` action.

### Tests

- one per LOW item.

---

## Out of scope

- Voice/wording (SPEC-VOC).
- Motion arbiter (SPEC-MOT).

## Rollout

Two PRs: STR-A = HIGH 1-5 (event-gates) + LOW 14-18. STR-B = MED 6-13 (banner/resize/regex polish).
