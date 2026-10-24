# Tool Call System — Skin Contract Round 2 Spec (R4-2..R4-7)

**Status:** DRAFT
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** R4-2 [MED], R4-3 [MED], R4-4 [MED], R4-5 [LOW], R4-6 [LOW], R4-7 [LOW] from `docs/audit_tool_call_system_2026-04-27_round4.md`
**Test file:** `tests/tui/test_skin_contract_round2.py`
**Estimated tests:** 26

---

## Summary

Six skin / grammar / motion-channel contract leaks identified in Round 4 of the tool-call audit. Round 1's SCT-1/SCT-2 spec closed the highest-visibility leaks (stall warning, error-glyph dim variants); Round 2's spot-check missed these because they cluster in surfaces the renderer family doesn't include — footer pane, header flash, chevron column, microcopy gutter, feedback service plumbing.

Bundled into one spec because all six findings touch the same three centralisation points: `SkinColors`, `body_renderers/_grammar.py`, and `services/feedback.py`. Splitting them into six specs would multiply review overhead with no isolation benefit (no cross-finding rollback risk; all six are pure-mechanical replacements of hardcoded values with central lookups).

R4-8 (`_collect_hints` resolver-tier consultation) is **not** in this spec — it's a hint-pipeline polish item, not a skin/grammar leak, and belongs with future hint-pipeline work.

---

## R4-2 — Footer chip tones via `SkinColors`

### Problem

`hermes_cli/tui/tool_panel/_footer.py:32–38`:

```python
_TONE_STYLES: dict[str, str] = {
    "success": "bold green",
    "warning": "bold yellow",
    "error":   "bold red",
    "accent":  "",
    "neutral": "dim",
}
```

A skin defining custom `$success`/`$warning`/`$error` hex tokens sees those values applied everywhere except footer chip tones, which keep terminal-default ANSI hues. Round 1's SCT family explicitly stated *"all renderers use SkinColors"* (cross-cutting C-4); the check skipped the footer because it isn't in the renderer family.

### Fix

Move tone resolution to render time. In `FooterPane._render_footer` (`_footer.py:320`), resolve `SkinColors.from_app(self.app)` once and replace the `_TONE_STYLES` dict lookup with a small function:

```python
def _tone_style(tone: str, colors: SkinColors) -> str:
    if tone == "success": return f"bold {colors.success}"
    if tone == "warning": return f"bold {colors.warning}"
    if tone == "error":   return f"bold {colors.error}"
    if tone == "neutral": return "dim"
    return ""  # accent: empty (uses widget's default text color)
```

Delete the module-level `_TONE_STYLES` map. Pass `colors` through to whichever helper formats individual chips (existing call sites in `_footer.py` will need a `colors` argument; see R4-4 below for the same pattern on the header).

`accent` and `neutral` keep their current values because they are not skin-keyed (accent flashes are owned by the motion channel, not the visual semantic palette; `dim` is a Rich style modifier, not a colour).

### Tests (4)

- `test_footer_success_tone_uses_skin_hex` — mount a `FooterPane` with a custom skin where `colors.success == "#11ff22"`; render a chip with `tone="success"`; assert resolved style string contains `"#11ff22"`, not `"green"`.
- `test_footer_warning_tone_uses_skin_hex` — same shape, `tone="warning"`.
- `test_footer_error_tone_uses_skin_hex` — same shape, `tone="error"`.
- `test_footer_accent_and_neutral_unchanged` — `tone="accent"` returns empty style; `tone="neutral"` returns `"dim"`. Neither reads from `colors`.

---

## R4-3 — `EmptyStateRenderer` and `FallbackRenderer` go through `BodyFrame`

### Problem

`body_renderers/empty.py:62–66` returns a bare `Static(msg, classes="empty-state")`. `body_renderers/fallback.py:27–43` builds a Rich Text and falls through to the default `build_widget` (which wraps in `CopyableRichLog`, no frame). The other eight Phase-C renderers all return `BodyFrame(...)` with `body-frame--header` / `body-frame--body` / `body-frame--footer` slots and tier-aware density classes (`.body-frame--compact`, `.body-frame--hero`, `.body-frame--trace`).

User-visible consequence:
1. Tier classes don't apply — empty / fallback bodies render at full body size regardless of density.
2. The `BodyFooter` affordance row (`y copy`) is missing for empty / fallback.
3. The body slot lacks `body-frame--body`, so any skin selector targeting that class skips these two renderers.

### Fix

**EmptyStateRenderer** — wrap the existing `Static` in `BodyFrame`:

```python
def build_widget(self, *, density: DensityTier, ...) -> Widget:
    body = Static(self._message(), classes="empty-state")
    return BodyFrame(header=None, body=body, footer=None, density=density)
```

Footer is `None` because empty results have no copyable payload. The frame still applies its tier classes; the body slot still gets `body-frame--body`.

**FallbackRenderer** — override `build_widget` (currently inherits the default) to wrap in a frame with a `[y]copy` footer:

```python
def build_widget(self, *, density: DensityTier, ...) -> Widget:
    body = CopyableRichLog(...)  # existing rich-text construction
    body.write(self._format_text())
    footer = BodyFooter(("y", "copy"))
    return BodyFrame(header=None, body=body, footer=footer, density=density)
```

`BodyFooter` already exists in `_grammar.py` (per Round 1 RF-3); the affordance tuple is the same shape used by every other renderer's fallback affordance.

### Tests (5)

- `test_empty_renderer_returns_body_frame` — call `EmptyStateRenderer().build_widget(density=DEFAULT, ...)`; assert returned widget is a `BodyFrame` instance.
- `test_empty_renderer_density_class_applies` — same as above with `density=COMPACT`; assert the rendered widget has class `body-frame--compact`.
- `test_fallback_renderer_returns_body_frame` — call `FallbackRenderer().build_widget(density=DEFAULT, ...)`; assert `BodyFrame` instance.
- `test_fallback_renderer_has_copy_footer` — same as above; assert the frame's footer is a `BodyFooter` containing `("y", "copy")`.
- `test_all_renderers_return_body_frame` — property test over the renderer registry: for every registered `BodyRenderer` subclass, `build_widget(density=DEFAULT, payload=<minimal>)` returns a `BodyFrame` (or a widget mounted inside one). Catches future renderer additions that skip the frame.

---

## R4-4 — Header flash error tone via `SkinColors`

### Problem

`hermes_cli/tui/tool_blocks/_header.py:319–326`:

```python
if self._flash_tone == "error":
    try:
        _err_color = self.app.get_css_variables().get("status-error-color", "red")
    except Exception:
        _err_color = "red"
    _flash_style = f"dim {_err_color}"
```

When the app hasn't fully mounted, or when a worker calls `_flash_header(..., tone="error")` from outside the main loop, the CSS lookup fails and the flash falls back to bare ANSI `"red"`. Parallel to R4-2 but on the header surface.

The header already constructs `SkinColors` for the icon-color path immediately below this branch (`self._colors().error`), so the fallback chain is already available.

### Fix

Replace lines 322–326 with:

```python
_err_color = self._colors().error
_flash_style = f"dim {_err_color}"
```

Drop the `get_css_variables()` call entirely. `SkinColors.from_app` already handles the unmounted-app fallback at construction time, so the bare-`except` branch is no longer needed.

This change also removes a `bare except Exception: pass`-adjacent pattern (it was `except Exception: _err_color = "red"`, technically a swallow with a fallback — still violates the project rule that swallows must log or comment). Replacing it with `SkinColors` makes the rule moot.

### Tests (2)

- `test_header_error_flash_uses_skin_hex` — mount a header with a custom skin where `colors.error == "#ee2233"`; trigger `_flash_header(tone="error")`; assert the resulting flash style string is `"dim #ee2233"`, not `"dim red"`.
- `test_header_error_flash_uses_fallback_when_unmounted` — call `_flash_header(tone="error")` on a header instance whose `self.app` returns a `SkinColors.default()` (mounted-but-default skin); assert the style uses `SkinColors.default().error`, the documented fallback. (Replaces the old "bare red" assertion.)

---

## R4-5 — Chevron glyphs in `_grammar.py`

### Problem

`hermes_cli/tui/tool_blocks/_header.py:303–313`. The chevron column for HERO tier is `"  ★"` inline. Collapsed and expanded chevrons (`▸`, `▾`) are also inline. None routes through `_grammar.glyph()`; `★` has no entry in `_ASCII_GLYPHS`.

Under accessibility mode (`HERMES_ACCESSIBLE=1`), `▸` and `▾` *do* get ASCII fallbacks elsewhere in the codebase (microcopy gutter via `glyph()`); the header chevron slot doesn't, and `★` falls through as raw `"star"` to a screen reader.

### Fix

Add three constants to `body_renderers/_grammar.py`:

```python
GLYPH_CHEVRON_HERO      = "★"
GLYPH_CHEVRON_COLLAPSED = "▸"
GLYPH_CHEVRON_EXPANDED  = "▾"
```

Add ASCII fallbacks to `_ASCII_GLYPHS`:

```python
_ASCII_GLYPHS = {
    ...,
    "★": "*",
    "▾": "v",
    # "▸" already present (R1 GV-2)
}
```

Replace inline literals at `_header.py:305–309` with `_glyph(GLYPH_CHEVRON_*)` calls (the file already imports `glyph as _glyph` per Round 1).

### Tests (3)

- `test_chevron_glyph_constants_exported` — `_grammar.GLYPH_CHEVRON_HERO == "★"`, `_grammar.GLYPH_CHEVRON_COLLAPSED == "▸"`, `_grammar.GLYPH_CHEVRON_EXPANDED == "▾"`.
- `test_chevron_ascii_fallbacks_present` — under `HERMES_ACCESSIBLE=1`, `glyph(GLYPH_CHEVRON_HERO) == "*"`, `glyph(GLYPH_CHEVRON_EXPANDED) == "v"`, `glyph(GLYPH_CHEVRON_COLLAPSED) == ">"` (the existing `▸` mapping).
- `test_header_chevron_uses_grammar_under_accessibility` — mount a header at HERO tier under `HERMES_ACCESSIBLE=1`; render; assert the chevron column contains `"*"`, not `"★"`. Repeat for collapsed (`>`) and expanded (`v`) cases.

---

## R4-6 — Microcopy gutter via `_grammar.py`

### Problem

`hermes_cli/tui/streaming_microcopy.py:65`:

```python
_GUTTER = "▸ "
```

This is an unannotated module-private constant. The header path-gutter uses `glyph("▸")` from `_grammar.py` — same character, but the two paths aren't connected. If `_grammar.py` ever changes the gutter glyph (or its ASCII fallback), microcopy keeps the old one.

### Fix

The file already imports `from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph, GLYPH_WARNING`. Extend the import to include `GLYPH_HEADER` and replace `_GUTTER` with a render-time helper:

```python
from hermes_cli.tui.body_renderers._grammar import (
    GLYPH_HEADER, GLYPH_META_SEP, GLYPH_WARNING,
    glyph as _glyph,
)

def _gutter() -> str:
    return f"{_glyph(GLYPH_HEADER)} "
```

Replace the call site at `_microcopy_text` (around `streaming_microcopy.py:90`) to use `_gutter()` instead of the module constant. Delete `_GUTTER`.

A function (not a constant) is required because `glyph()` consults `accessibility_mode()` at call time; a module-level constant would freeze the choice at import time and miss accessibility mode toggled mid-session.

### Tests (2)

- `test_microcopy_gutter_uses_grammar` — call `_gutter()` (or render `microcopy_line(...)` and inspect the leading characters); assert the leading character matches `_grammar.glyph(GLYPH_HEADER)`. With accessibility off, `"▸ "`; with on, `"> "`.
- `test_microcopy_gutter_constant_removed` — `getattr(streaming_microcopy, "_GUTTER", _SENTINEL) is _SENTINEL`. Static guard against the constant resurfacing.

---

## R4-7 — `feedback.py` exception swallow sweep

### Problem

`hermes_cli/tui/services/feedback.py` has 13 `except Exception: pass` swallows (audit lines 93, 237, 311, 393, 419, 446, 451, 478, 484, 523, 549, 573). Most wrap `state.on_expire(reason)` callbacks or `adapter.restore()` calls.

Project rule (`.claude/CLAUDE.md`): `except Exception: pass` is **always wrong**. UX impact is real: feedback is the system's main "did this affordance work?" signal. Silent swallows turn buggy adapters into unexplained UI inconsistencies (a flash that vanished early, a widget that didn't restore, no log line saying why).

### Fix

The 13 instances cluster into three patterns. Replace each per pattern, not en bloc:

**Pattern A (callbacks):** `state.on_expire(reason)` calls.

```python
# before:
try:
    state.on_expire(reason)
except Exception:
    pass

# after:
try:
    state.on_expire(reason)
except Exception:
    _log.exception(
        "feedback: on_expire callback failed (channel=%s, state_id=%s, reason=%s)",
        state.channel, state.id, reason,
    )
```

**Pattern B (restore calls):** `adapter.restore()`. Restore can't undo the state mutation, so loud logging is correct.

```python
try:
    adapter.restore()
except Exception:
    _log.exception(
        "feedback: adapter.restore failed (channel=%s, adapter=%s)",
        state.channel, type(adapter).__name__,
    )
```

**Pattern C (timer stop, line 93 only):** `_TimerCancelToken.stop()`. A stopped timer raising on second `.stop()` is harmless; this is the *one* legitimate non-loud swallow on the list. Replace with a debug-level log + comment:

```python
try:
    self._timer.stop()
except Exception:
    # Idempotent .stop() — Textual raises on a stopped timer; harmless.
    _log.debug("feedback: timer.stop after expiry", exc_info=True)
```

Confirm the file has `import logging; _log = logging.getLogger(__name__)` at the top; if not, add it (per project rule, "no module-level logger = no right to swallow exceptions").

### Tests (8)

One test per pattern × representative call sites + one negative.

- `test_on_expire_failure_is_logged` — install an `on_expire` that raises `ValueError("boom")`; trigger expiry; assert `_log.exception` was called once with the channel name and state id in the format string args. (Pattern A; one test covers all 7 Pattern-A sites since the wrapping is uniform.)
- `test_on_expire_failure_does_not_break_service` — same setup; assert the feedback service continues processing the next state in queue (the swallow's behaviour is preserved; only the silent part changes).
- `test_adapter_restore_failure_is_logged` — install an adapter whose `restore()` raises; trigger restore; assert `_log.exception` was called with channel name and adapter class name. (Pattern B; one test for representative site.)
- `test_adapter_restore_failure_does_not_break_subsequent_restores` — two adapters queued, first raises on restore; assert second's restore still runs.
- `test_timer_stop_double_call_logs_at_debug` — call `_TimerCancelToken.stop()` twice; assert the second call results in `_log.debug` being called with `exc_info=True` (or runs without log if Textual stops idempotently — capture the actual behaviour).
- `test_timer_stop_does_not_log_at_warning_or_above` — same setup; assert `_log.warning`, `_log.error`, `_log.exception` are *not* called for the timer-stop path.
- `test_module_level_logger_present` — `feedback._log` exists and is a `logging.Logger` named `hermes_cli.tui.services.feedback`.
- `test_no_bare_except_pass_remains` — AST-walk over `feedback.py`; collect every `try/except` block; assert no `except Exception: pass` (or `except Exception: ...` whose body is a single `Pass` node) remains. Catches regression on this whole class of bug.

---

## Concept doc updates

The motion channel section in `concept.md:243` claims `services/feedback.py` is "single owner of flashes/pulses; uniform tone per channel; queue guard." Add one line acknowledging the exception-logging contract:

> Failures in user callbacks (`on_expire`, adapter `restore`) are logged with `_log.exception` carrying channel name and state id; never swallowed silently. A bug in an external callback surfaces in logs, not as an unexplained UI inconsistency.

Add a corresponding row to the redundant-signal table noting that the `accent` palette role is what footer/header tones now read uniformly (R4-2 + R4-4).

Bump the version line and changelog (likely v3.7 if streaming_legibility lands first; v3.6 otherwise).

---

## Non-goals

- **Do not change the chip vocabulary or microcopy contract.** Glyphs and labels are unchanged; only their resolution path moves through grammar/SkinColors.
- **Do not refactor `BodyFrame`.** R4-3 wraps existing renderer outputs in the existing frame; the frame itself isn't touched.
- **Do not change footer tone semantics.** `accent`/`neutral`/`success`/`warning`/`error` set is unchanged. Only the resolution from tone → style string changes.
- **Do not address R4-8** (resolver-tier consultation in `_collect_hints`). Hint-pipeline polish, separate spec.
- **Do not rewrite the feedback service architecture.** R4-7 is purely a swallow-replacement sweep; the queue, timer, and adapter contracts are unchanged.

---

## Implementation order

1. **R4-7 first** (feedback exception sweep). Lowest blast radius — pure plumbing, no UI surface visible during the change. Lands the project-rule compliance fix and the test-suite check (`test_no_bare_except_pass_remains`) before any other change risks introducing new swallows.
2. **R4-5 + R4-6 next** (grammar centralisation). Pure mechanical replacements. Land together because R4-5 adds new constants to `_grammar.py` and R4-6 imports from `_grammar.py`; doing them in one pass avoids a transient half-imported state.
3. **R4-2 + R4-4 next** (SkinColors centralisation in footer + header). Both are tone-resolution moves to render time. Land together because they share the `SkinColors.from_app` plumbing pattern; reviewers verify the pattern once.
4. **R4-3 last** (BodyFrame wrapping for empty + fallback). Highest visual impact — the property test `test_all_renderers_return_body_frame` is the catch-all that ratchets the renderer-family contract. Lands last so it runs against everything else this spec touched.

---

## Test file layout

```python
# tests/tui/test_skin_contract_round2.py

class TestFooterToneSkinColors:
    """R4-2: footer chip tones via SkinColors."""
    # 4 tests

class TestEmptyAndFallbackBodyFrame:
    """R4-3: empty + fallback renderers go through BodyFrame."""
    # 5 tests

class TestHeaderFlashSkinColors:
    """R4-4: header error flash via SkinColors."""
    # 2 tests

class TestChevronGrammar:
    """R4-5: chevron glyphs in _grammar.py with ASCII fallbacks."""
    # 3 tests

class TestMicrocopyGutterGrammar:
    """R4-6: microcopy gutter via _grammar.glyph()."""
    # 2 tests

class TestFeedbackExceptionLogging:
    """R4-7: feedback.py swallow → log.exception sweep."""
    # 8 tests
# Total: 24 tests + 2 cross-cutting checks (AST walk, all-renderer property) = 26
```

All tests use targeted mocks; no full app run. Skin tests construct ad-hoc `SkinColors` instances with custom hex values rather than loading a YAML skin. AST tests use `ast.walk` over the file's source tree (file path resolved via `inspect.getsourcefile(feedback)`). Property tests over the renderer registry use `RENDERER_REGISTRY` directly (per Round 1 R-2A/R-2B).
