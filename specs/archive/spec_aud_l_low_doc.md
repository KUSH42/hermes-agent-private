# Low-Priority Documentation, Dead Code, and Comment Fixes

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** L-AS-3, L-AS-6, L-AS-7, L-AS-8, L-AS-10, L-IC-1, L-IC-2, L-IC-3, L-IC-6, L-IC-7, L-IC-8, L-SR-2, L-TB-6, L-STA-1, L-STA-5, L-STA-7, L-STA-8, L-HY-1, L-HY-2, L-HY-3, L-HY-4, L-HY-5, L-HY-6, L-HY-7
**Dropped on review pass 2:**
- L-AS-5 — `app.py:1161` `screen.query("MinSizeBackdrop")` is already wrapped in `try/except ScreenStackError` with `il-ex-1-exempt` justification (HEAD `c998089cf`). No fix needed.
- L-IC-5 — `_history.py:91-118` `_load_history` has only one branch (`if _HISTORY_FILE.exists():`); no "file absent → create empty" path exists. Documenting nonexistent paths would be wrong.
- L-IC-9 — `input/widget.py:1195` already has `il-hex-1-exempt: CSS var fallback default; matches $chevron-shell token`. Closed by AUD-D.

**Test file:** `tests/tui/test_aud_l_low_doc.py`
**Estimated tests:** 10

---

## Summary

Twenty-four low-priority cleanups (3 dropped on review pass 2 — see header) that are purely documentation, dead-code removal, comment corrections, or gating additions. Production code changes: removing the dead `rule-accent-dim-color` token (L-STA-1), warning before clamp (L-STA-5), adding a `_log.debug` to a silent early-return (L-STA-7), clamping `pulse_phase_offset` offset (L-STA-8), adding `filterwarnings` to `pyproject.toml` (L-HY-6), fixing `il-glyph-exempt` vocabulary tokens (L-HY-4), renaming `tool_tips.reset` (L-HY-1). Everything else is a comment addition, comment correction, or comment removal. Tests are added only where the change has a detectable runtime effect.

Note: L-STA-4 (`_warned_sine_periods.clear` dedup) is already fixed as a side-effect of AUD-E (H-STA-2 `==` equality fix in the skin consumer registry). Not included.

---

## L-AS-3 — Document `stop()` join timeout assumption

### Problem

`hermes_cli/tui/session_manager.py:404-405` — `self._thread.join(timeout=1.0)`. The 1-second timeout is chosen arbitrarily; if the thread is doing disk I/O it can delay teardown by exactly 1s. No comment explains the choice.

### Fix

Add a comment explaining the budget:

```python
self._thread.join(timeout=1.0)  # 1s budget: avoids blocking teardown; thread is daemon so OS cleans up on exit
```

No code change. No tests.

---

## L-AS-6 — Document cross-module `inp._mode` read in keys.py

### Problem

`hermes_cli/tui/services/keys.py:118` — `if inp._mode is InputMode.BASH:` reads a private attribute across module boundary. This breaks encapsulation and will silently break if `_mode` is renamed.

### Fix

Either (a) expose `inp.mode` as a public property on `HermesInput` and use it here, or (b) add a comment acknowledging the coupling and tracking the cleanup:

```python
# FIXME: reads private inp._mode; expose as inp.mode property when refactoring HermesInput
if inp._mode is InputMode.BASH:
```

No tests.

---

## L-AS-7 — Document stdout read loop no-timeout assumption

### Problem

`hermes_cli/tui/services/bash_service.py:138-141` — the batch flush loop reads stdout line-by-line with no per-read timeout. If the subprocess hangs without closing stdout, this loop blocks forever. The current design assumes the subprocess is well-behaved.

### Fix

Add a comment:

```python
# No per-line timeout: assumes subprocess writes continuously or closes stdout.
# A hung subprocess will stall this reader; parent kill (BashService.kill) is the backstop.
```

No code change. No tests.

---

## L-AS-8 — Document `flush_output` event-loop budget

### Problem

`hermes_cli/tui/services/io.py:227` — the comment `# SVC4-4: 10-attempt retry (50ms total) before head-drop.` mentions the 50ms budget but doesn't clarify this is a worst-case that blocks the event loop.

### Fix

Expand the comment:

```python
# SVC4-4: up to 10 × 5ms retry (50ms total worst-case) on the event loop before head-drop.
# This is acceptable for end-of-turn flush; do NOT call mid-stream.
```

No code change. No tests.

---

## L-AS-10 — Document stale `_pending_resize` ref (benign)

### Problem

`hermes_cli/tui/app.py:1129` — inside `_flush_resize`, after `self._pending_resize = None`, the local `event` variable still holds a reference to the resize event object. The reference is harmless (the event is short-lived) but a future reader may re-investigate.

### Fix

Add a brief comment confirming the benign status so future readers don't re-investigate:

```python
self._pending_resize = None
# `event` local ref is harmless — event object is short-lived, GC'd after this frame
```

No code change. No tests.

---

## L-IC-1 — Document `_modal_mixin.py` BINDINGS as non-functional

### Problem

`hermes_cli/tui/overlays/_modal_mixin.py:53-55` — `BINDINGS = [Binding("escape", "dismiss_modal", ...)]` is declared on a mixin class, but Textual's BINDINGS mechanism only works on `Widget` subclasses in the DOM, not on plain mixin classes. The binding is invisible to the key dispatcher.

### Fix

Add a comment explaining this and document that each concrete overlay must declare its own `escape` binding:

```python
# NOTE: BINDINGS on a mixin are invisible to Textual's key dispatcher.
# Each concrete overlay (SessionOverlay, ConfigOverlay, etc.) must declare
# its own Binding("escape", ...) in its BINDINGS class attribute.
BINDINGS = [...]  # dead — kept as documentation of intent only
```

No tests (static declaration).

---

## L-IC-2 — Document `_compute_mode` PICKER fallthrough to NORMAL

### Problem

`hermes_cli/tui/input/widget.py:1057-1068` — `_compute_mode` has explicit branches for LOCKED, REV_SEARCH, BASH, COMPLETION (`assist == AssistKind.OVERLAY`), and a final `return InputMode.NORMAL`. **There is no explicit PICKER branch** — when `assist == AssistKind.PICKER`, control falls through the `OVERLAY` check and returns NORMAL. This is architecturally correct (PICKER lives on the ASSIST axis, not the MODE axis) but confusing because the fallthrough is silent.

### Fix

Add a comment immediately before the final `return InputMode.NORMAL` (line 1067):

```python
# AssistKind.PICKER intentionally falls through here: PICKER is an ASSIST-axis
# state, not a MODE-axis state. The skill picker overlay controls its own focus;
# the input widget's mode is NORMAL underneath it.
return InputMode.NORMAL
```

No code change. No tests.

---

## L-IC-3 — Document Arabic bidi mark stripping as intentional

### Problem

`hermes_cli/tui/input/_constants.py:39` — `unicodedata.category(ch).startswith("C")` strips all control characters, including LRM (U+200E) and RLM (U+200F) bidi marks. This may be surprising for users pasting Arabic or Hebrew text with directional marks.

### Fix

Add a comment:

```python
# Category "C" includes Cf (format chars: LRM U+200E, RLM U+200F, ZWJ U+200D, etc.).
# These are stripped intentionally — they are invisible and can cause confusion in the TUI.
# If bidi support is needed, revisit this filter.
```

No code change. No tests.

---

## L-IC-6 — Document `on_key` no `prevent_default()` in InterruptOverlay

### Problem

`hermes_cli/tui/overlays/interrupt.py:804-847` — `on_key` handles some keys but doesn't call `event.prevent_default()` for unmatched keys, allowing them to bubble. This is intentional (the interrupt overlay is transparent to unrecognised keys).

### Fix

Add a comment:

```python
# Intentionally no event.prevent_default() on unmatched keys:
# the interrupt overlay is transparent — unrecognised keys bubble to the app.
```

No code change. No tests.

---

## L-IC-7 — Fix overstated safety claim comment in `_history.py`

### Problem

`hermes_cli/tui/input/_history.py:135` — the current comment on the `self._history_idx = -1` line reads:

```python
self._history_idx = -1  # CMO4-8: reset before append so any interleaved reader sees consistent state
```

The "any interleaved reader sees consistent state" phrasing implies thread-safety guarantees that aren't actually provided — Python attribute writes are not atomic across compound statements, and `_history_idx` and `_history` are written non-atomically across lines 135 and 136. The reset is purely a *single-thread invariant*: clears the cursor so the post-append state has a well-defined "no current index" value before the next read.

### Fix

Rewrite to describe the single-thread invariant accurately:

```python
self._history_idx = -1  # CMO4-8: reset cursor to "no current index" before appending the new entry; single-thread invariant for the subsequent navigation reads
```

No code change.

No tests.

---

## L-IC-8 — Document PICKER teardown asymmetry / re-entry contract

### Problem

`hermes_cli/tui/input/widget.py:507-508` — `_resolve_assist(PICKER)` opens the skill picker but `_resolve_assist(NONE)` from within a PICKER state has a different teardown path than from OVERLAY state. The asymmetry can confuse readers.

### Fix

Add a comment above the PICKER branch documenting the re-entry contract:

```python
# PICKER teardown: _dismiss_skill_picker() handles GC and focus; no _path_overlay_pending reset needed.
# Re-entry: calling _resolve_assist(PICKER) while already in PICKER is a no-op (picker already open).
```

No code change. No tests.

---

## L-SR-2 — Unicode math fallback missing event-loop comment

### Problem

`hermes_cli/tui/response_flow.py` — the `_mount_math_unicode` method (the event-loop-side handler invoked via `call_from_thread` from the math render worker) mutates engine state (`_sync_prose_log`, `_dup_trace`, `_commit_to_log`) without a comment reminding readers it must run on the event loop. The current docstring documents *that* it is called via `call_from_thread` but does not assert the invariant or label the mutated state.

### Fix

Find the `_mount_math_unicode` method by grep (`grep -n 'def _mount_math_unicode' hermes_cli/tui/response_flow.py`). After the existing docstring, add a one-line trailing comment that names the invariant:

```python
# Event-loop only: mutates _commit_to_log / _logical_index / _log_texts / _log_plains.
```

Do **not** add a runtime assertion — `call_from_thread` is the contract and adding `assert threading.current_thread() is threading.main_thread()` here would only fire under test setups that don't honour Textual's threading model.

No tests (documentation only).

---

## L-TB-6 — `set_user_kind_override` lingering stale comment

### Problem

`hermes_cli/tui/services/tools.py` — `set_user_kind_override` (lines following `_copy_user_overrides` at ~242-249) has the comment:

```python
# TB5-9: source_widget kwarg removed — it was dead (always ignored).
# Header refresh is driven by the axis watcher in attach_stream_axis_watcher.
```

The "TB5-9: source_widget kwarg removed" half is historical commit-message detail (now in `git log`/changelog). Only the live invariant ("header refresh driven by axis watcher") is useful at the call site.

### Fix

Replace the two-line comment with a single live-invariant line:

```python
# Header refresh is driven by the axis watcher in attach_stream_axis_watcher;
# this setter only mutates the axis field.
```

No code change.

No tests.

---

## L-STA-1 — Remove dead `rule-accent-dim-color` token

### Problem

`hermes_cli/tui/theme_manager.py:339` declares `"rule-accent-dim-color": "#B8860B"` in the skin token map. `hermes.tcss` declares a matching CSS variable. Neither is consumed by any component. Dead tokens cause confusion in skin audits.

### Fix

Remove `rule-accent-dim-color` from **all** sites (confirmed via `grep -rn 'rule-accent-dim-color' .` on HEAD `c998089cf`):

1. `hermes_cli/tui/theme_manager.py:339` — defaults dict
2. `hermes_cli/tui/hermes.tcss:145` — `$rule-accent-dim-color: #B8860B;`
3. `hermes_cli/skin_engine.py:165` — skin engine baseline
4. All 11 skin `DESIGN.md` files (one entry each):
   - `hermes_cli/skins/solarized-dark/DESIGN.md:183`
   - `hermes_cli/skins/poseidon/DESIGN.md:204`
   - `hermes_cli/skins/slate/DESIGN.md:172`
   - `hermes_cli/skins/matrix/DESIGN.md:193`
   - `hermes_cli/skins/hermes/DESIGN.md:189`
   - `hermes_cli/skins/sisyphus/DESIGN.md:207`
   - `hermes_cli/skins/ares/DESIGN.md:231`
   - `hermes_cli/skins/catppuccin/DESIGN.md:188`
   - `hermes_cli/skins/charizard/DESIGN.md:204`
   - `hermes_cli/skins/tokyo-night/DESIGN.md:182`
   - `hermes_cli/skins/mono/DESIGN.md:174`
5. `tests/tui/test_dead_code_sweep.py:74` — entry in dead-token baseline; remove from baseline
6. `tests/tui/test_mech_sweep_css_skin.py:209` — entry in CSS-skin sweep allowlist; remove
7. `skills/tui-development/skin-reference.md:106` — skill doc; remove the table row
8. `skills/tui-development/SKILL.md:413` — replace the reference to `rule-accent-dim-color` with the new anchor token (use `rule-streaming-color` since that's what AUD precedent inserted after; the line is descriptive, not load-bearing)

After all removals, run `grep -rn 'rule-accent-dim-color' .` and confirm zero matches.

### Tests (1)

- `test_rule_accent_dim_color_fully_removed` — walk every file in step 1-4 above; assert the literal string `rule-accent-dim-color` does NOT appear in any of them

---

## L-STA-5 — `_get_sine_table` warns on clamped period, hides original

### Problem

`hermes_cli/tui/animation.py` — the clamp lives in the wrapper `_get_sine_table`:

```python
def _get_sine_table(period: int) -> tuple[float, ...]:
    period = min(max(int(period), 1), 2048)
    return _get_sine_table_cached(period)
```

The warning then fires inside `_get_sine_table_cached` (line ~149) using the already-clamped value:

```python
if period > _SINE_TABLE_WARN_THRESHOLD and period not in _warned_sine_periods:
    _log.warning("_get_sine_table: unusually large period %d", period)
```

By the time the warning runs, the original caller-supplied period is lost. Operators see "unusually large period 2048" — never the actual offending value (e.g. 5000).

### Fix

Move the warning into `_get_sine_table` (the only site that still has the unclamped value) and log both unclamped and clamped values:

```python
def _get_sine_table(period: int) -> tuple[float, ...]:
    original = int(period)
    clamped = min(max(original, 1), 2048)
    if clamped > _SINE_TABLE_WARN_THRESHOLD and clamped not in _warned_sine_periods:
        if original != clamped:
            _log.warning(
                "_get_sine_table: period %d out of range; clamped to %d",
                original, clamped,
            )
        else:
            _log.warning("_get_sine_table: unusually large period %d", clamped)
        _warned_sine_periods.add(clamped)
    return _get_sine_table_cached(clamped)
```

Then remove the warning block from `_get_sine_table_cached`.

No tests (log-message text correctness; manual operator check).

---

## L-STA-7 — `_apply_hot_reload_payload` silent early return when `_source_path` is None

### Problem

`hermes_cli/tui/theme_manager.py:936-937` — `if current_source != path: return` — when `_source_path` is None and `path` is a real file, this silently returns. Callers cannot distinguish "not ready" from "wrong file".

### Fix

Add debug log:

```python
if current_source != path:
    _log.debug(
        "_apply_hot_reload_payload: skipping — current_source=%r != path=%r",
        current_source, path,
    )
    return
```

### Tests (1)

- `test_hot_reload_skips_logs_when_source_mismatch` — call with mismatched path; assert `_log.debug` called

---

## L-STA-8 — `pulse_phase_offset` `offset` parameter not clamped

### Problem

`hermes_cli/tui/animation.py:82` — `pulse_phase_offset(tick, offset, period=30)` (note: NOT `pulse_phase` at line 72 — that one has no `offset` parameter). The docstring at line 90 states `offset ∈ [0, 1): 0.0 = no shift, 0.5 = half-cycle ahead` but the body uses `offset` unclamped:

```python
return (math.sin(2.0 * math.pi * (tick / period + offset)) + 1.0) / 2.0
```

A caller passing `1.5` produces a valid sine value but violates the documented contract. Because `sin` is 2π-periodic and `period` is multiplied in, modding `offset` by `1.0` at function entry is mathematically equivalent for in-range inputs and safer for out-of-range inputs.

### Fix

Clamp at function entry of `pulse_phase_offset` (line 82):

```python
def pulse_phase_offset(tick: int, offset: float, period: int = 30) -> float:
    """[existing docstring]"""
    offset = offset % 1.0  # L-STA-8: enforce documented [0, 1) range
    return (math.sin(2.0 * math.pi * (tick / period + offset)) + 1.0) / 2.0
```

No new tests (the modulo is self-validating and existing in-range callers are unaffected).

---

## L-HY-1 — `tool_tips.py` module-global mutable state not gated in production

### Problem

`hermes_cli/tui/services/tool_tips.py:14-15` — `_tips = list(POWER_KEY_TIPS)` and `_idx: int = 0` are module-level mutable state. A `reset()` function exists for tests but is accessible from production code. Careless callers could reset the tip rotation mid-session.

### Fix

Add a `_TESTING_ONLY` guard or rename `reset()` to `_reset_for_testing()` to make the test-only contract explicit:

```python
def _reset_for_testing() -> None:
    """Call only from tests — resets rotation state."""
    global _tips, _idx
    _tips = list(POWER_KEY_TIPS)
    _idx = 0
```

Update all test call sites to use `_reset_for_testing()`.

No tests (naming change only).

---

## L-HY-2 — Resolve TODO items in production code

### Problem

`hermes_cli/tui/completion_overlay.py:125` and `hermes_cli/tui/body_renderers/fallback.py:3` — two `# TODO:` comments in production code (path note: `completion_overlay.py` lives at `hermes_cli/tui/completion_overlay.py`, not inside an `input/` subdir). Production TODOs rot; they should either become spec issues or be removed.

### Fix

For each TODO:
1. Read the comment.
2. If the work is tracked (in a spec or audit item), replace with `# tracked: <spec-id> — <one-line description>`.
3. If the work is not tracked and not worth speccing, remove the comment.

No tests.

---

## L-HY-3 — `test_partial_json.py` docstring overstates coverage

### Problem

`tests/tui/test_partial_json.py:1` — the docstring claims broad coverage but the file only tests `reset()`. This is misleading.

### Fix

Update the module docstring to accurately describe the current coverage:

```python
"""Tests for partial_json.py — currently covers reset() only.
Extended coverage (surrogates, escapes, cross-chunk) tracked in AUD-F (H-HY-2).
"""
```

No code change to tests. No new tests (broader coverage was added in AUD-F).

---

## L-HY-4 — `turn_warning_banner.py` `il-glyph-exempt` uses non-vocab token "intentional"

### Problem

`hermes_cli/tui/widgets/turn_warning_banner.py:38, 41` — both lines end with `# il-glyph-exempt: warning banner literal; intentional`. The bare word `intentional` is NOT in `_IL8_JUSTIFICATION_RE` (verified at `tests/tui/test_invariants.py:895-905`). The vocab token `intentional_fire_and_forget` *is* in the list, but the underscore form changes meaning here.

### Fix

Use the vocab token **`decorative`** (already in `_IL8_JUSTIFICATION_RE` — appropriate for a banner literal, since the warning text is the human-facing decoration that the channel rule explicitly carves out):

```python
# il-glyph-exempt: warning banner literal; decorative
```

Confirmed: `decorative` matches the regex `\bdecorative\b` and IL-8 specificity gate accepts it.

### Tests (1)

- `test_turn_warning_banner_il_glyph_tokens_in_vocab` — read `hermes_cli/tui/widgets/turn_warning_banner.py`; for each line ending in `# il-glyph-exempt:`, extract the post-colon reason text and assert `_IL8_JUSTIFICATION_RE.search("# " + reason)` is not None (the `# ` prefix matches the regex's required leading hash)

---

## L-HY-5 — `il-*-exempt` comments inside docstrings

### Problem

Multiple files have `il-*-exempt` tokens inside triple-quoted docstrings. Unlike the `_legacy.py:635` case (H-HY-1, which caused DeprecationWarning from `\ ` in a non-docstring string), docstrings don't trigger DeprecationWarning — but the exempt token inside a docstring is never seen by the AST gate (`ast.Constant` check catches literals, and docstrings are `ast.Constant` nodes too).

### Fix

Run the AST sweep added by AUD-F (`test_no_il_exempt_inside_string_literal`) to find all affected files. For each hit: move the `il-*-exempt` comment to the line immediately preceding the problematic code, outside the string.

No new tests (AUD-F gate already covers this).

---

## L-HY-6 — `pyproject.toml` missing DeprecationWarning policy

### Problem

`pyproject.toml` — no `filterwarnings = ["error::DeprecationWarning:hermes_cli.*"]` entry exists. Python 3.14 promotes invalid escape sequences (and other deprecated patterns) to `SyntaxError`. Adding the filter now catches regressions early in CI.

### Fix

Add to `[tool.pytest.ini_options]` in `pyproject.toml`:

```toml
filterwarnings = [
    "error::DeprecationWarning:hermes_cli.*",
]
```

Run the test suite once after adding to confirm no new failures (AUD-F H-HY-1 fix should have eliminated the `_legacy.py` DeprecationWarning already).

### Tests (1)

- `test_filterwarnings_configured` — read `pyproject.toml`; assert `error::DeprecationWarning:hermes_cli.*` present in `filterwarnings`

---

## L-HY-7 — `_is_exempted` 3-char reason boundary not tested

### Problem

`hermes_cli/tui/io_boundary.py:651` — `_is_exempted` checks `if len(reason_part) >= 3` (verified at HEAD `c998089cf`). This boundary condition (reason of length 0, 1, 2, 3) is not covered by any test.

### Fix

Add boundary tests using the actual `>= 3` threshold.

### Tests (6)

- `test_is_exempted_empty_reason_rejected` — reason `""` → not exempted
- `test_is_exempted_one_char_reason_rejected` — reason `"x"` → not exempted
- `test_is_exempted_two_char_reason_rejected` — reason `"ok"` (length 2) → not exempted (below threshold)
- `test_is_exempted_three_char_reason_accepted` — reason `"abc"` (length 3, the boundary) → exempted
- `test_is_exempted_long_reason_accepted` — reason `"detailed explanation"` → exempted
- `test_is_exempted_whitespace_only_rejected` — reason `"  "` (2 spaces) → not exempted (`.strip()` reduces length below 3)

---

## Implementation order

1. **Comment-only changes** (L-AS-3/6/7/8/10, L-IC-1/2/3/6/7/8, L-SR-2, L-TB-6, L-HY-1/2/3/5) — batch in one commit; no tests needed
2. **L-HY-4** — fix vocab token to `decorative`; run IL-8 gate to verify
3. **L-STA-5**, **L-STA-7**, **L-STA-8** — animation/theme small fixes
4. **L-STA-1** — remove dead token across all 19+ sites; run skin token gate after
5. **L-HY-6** — add pyproject.toml filter; run full targeted suite to check for regressions
6. **L-HY-7** — add `_is_exempted` boundary tests

---

## Test file layout

```python
# tests/tui/test_aud_l_low_doc.py

class TestDeadTokenRemoved:          # 1  (L-STA-1)
class TestHotReloadSkipLog:          # 1  (L-STA-7)
class TestIlGlyphVocabToken:         # 1  (L-HY-4)
class TestFilterWarningsConfigured:  # 1  (L-HY-6)
class TestIsExemptedBoundary:        # 6  (L-HY-7)
# Total: 10 tests  (most items are comment-only; no tests)
```

All tests use direct module inspection or file reads. No full app mounts.
