# Microcopy + animation skin-palette compliance spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M3, SKIN-M1
**Test file:** `tests/tui/test_microcopy_skin_compliance.py`
**Estimated tests:** 8

---

## Summary

`streaming_microcopy.py` embeds hardcoded hex literals for the Thinking shimmer
(`ACCENT = "#00ff99"`, `DIM = "#446644"`) that bypass the skin palette.
`concept.md §285–311` declares the visual channel a closed semantic palette
resolved through `SkinColors`. Today, a skin that recolors `accent` or `muted`
cannot retheme the thinking pulse shimmer. The fix threads the already-resolved
`SkinColors` object (passed by `_streaming.py:670` into `microcopy_line`) through
to `_thinking_shimmer`, replacing the two module-level constants.

`animation.py:279` contains the same hex pair but inside the `PulseMixin` class
docstring (a usage example only); it is not production code and requires no fix.

---

## TB-M3 / SKIN-M1 — `streaming_microcopy.py` hardcoded shimmer hex

### Problem

`hermes_cli/tui/streaming_microcopy.py:60-61`:

```python
ACCENT = "#00ff99"
DIM = "#446644"
```

`_thinking_shimmer` (called from `microcopy_line` on `ToolCategory.AGENT`) uses
these literals unconditionally:

```python
color = lerp_color(DIM, ACCENT, char_t)
```

`microcopy_line` already receives `colors: SkinColors | None` (SCT-1, wired at
`_streaming.py:670`) and threads it to `_stall_text`. The gap is that
`_thinking_shimmer` is called without the resolved colors object. A skin
recoloring `accent` or `muted` cannot affect the shimmer.

`_grammar.py:41` also defines `_ERROR_FG_FALLBACK = "#E06C75"` as the fallback
when `colors is None`; `_stall_text` already reads `colors.error` when colors
is available (line 104), so no change is needed there — the fallback is the
documented "no-app" path, not a bug.

### Fix

1. Add `colors: SkinColors | None = None` parameter to `_thinking_shimmer`:

   ```python
   def _thinking_shimmer(
       shimmer_phase: float,
       elapsed_s: float = 0.0,
       *,
       colors: "SkinColors | None" = None,
   ) -> Text:
       from hermes_cli.tui.animation import lerp_color
       accent = colors.accent if colors is not None else "#00ff99"
       dim    = colors.muted  if colors is not None else "#446644"
       label = "Thinking…"
       phase = shimmer_phase % 2.0
       t = phase if phase <= 1.0 else 2.0 - phase
       result = Text("▸ ", style="dim")
       for i, ch in enumerate(label):
           char_t = (t + i / len(label)) % 1.0
           color = lerp_color(dim, accent, char_t)
           result.append(ch, style=f"bold {color}")
       elapsed_str = f"  {int(elapsed_s)}s" if elapsed_s >= 1.0 else ""
       result.append(elapsed_str, style="dim")
       return result
   ```

   Fallbacks (`"#00ff99"` / `"#446644"`) preserve current behaviour when no
   app is available (same values as the deleted module-level constants).

2. Delete the two module-level constants `ACCENT` and `DIM` from
   `streaming_microcopy.py:60-61`. (The file's `_ERROR_STYLE` and `_STALL_STYLE`
   constants remain — they are the documented fallbacks for the `colors is None`
   branch in `_stall_text`, not a skin compliance gap.)

3. In `microcopy_line` (same file), thread `colors` to the `_thinking_shimmer`
   call:

   ```python
   result = _thinking_shimmer(shimmer_phase, state.elapsed_s, colors=colors)
   ```

No change is required to `_streaming.py:670`; it already resolves
`SkinColors.from_app(self.app)` and passes the result as `colors=colors` to
`microcopy_line`.

### Behavior table

| `colors` value | `accent` used | `dim` used |
|----------------|---------------|------------|
| `None` (no app) | `"#00ff99"` (hardcoded fallback) | `"#446644"` (hardcoded fallback) |
| `SkinColors` object | `colors.accent` | `colors.muted` |

### Tests (5)

- `test_thinking_shimmer_uses_skin_accent` — call `_thinking_shimmer` with a
  stub `SkinColors` whose `.accent = "#aabbcc"`; assert the returned `Text`
  contains a span styled with `"#aabbcc"`.
- `test_thinking_shimmer_uses_skin_muted` — stub `.muted = "#112233"`; assert
  a span contains `"#112233"` (the low-end lerp endpoint).
- `test_thinking_shimmer_fallback_when_no_colors` — pass `colors=None`; assert
  no crash and the returned `Text` is non-empty (fallback constants in use).
- `test_microcopy_line_threads_colors_to_shimmer` — call `microcopy_line` with
  a `AGENT`-category spec, `reduced_motion=False`, and a stub `SkinColors`
  with a distinctive `accent`; assert the returned `Text` contains that accent
  hex (proves the threading from `microcopy_line` to `_thinking_shimmer`).
- `test_skin_reload_causes_next_tick_to_use_new_color` — call `microcopy_line`
  with an AGENT-category spec, `reduced_motion=False`, `shimmer_phase=0.0`, and
  a stub `SkinColors` with `.accent = "#aabbcc"`; capture the returned `Text`;
  call again with `.accent = "#ddeeff"`; assert the first result contains
  `"#aabbcc"` and the second contains `"#ddeeff"`. This verifies that each
  `microcopy_line` call uses the colors passed in at call time — matching the
  per-call re-resolution in `_streaming.py:670` where `SkinColors.from_app` is
  called fresh on every `_update_microcopy` tick. No `StreamingToolBlock` mock
  is needed.

---

## Drift gate addition

Add a regex IL gate (or extend `_check_drift`): any `.py` file under
`hermes_cli/tui/` containing a `#[0-9a-fA-F]{6}` literal adjacent to
`lerp_color(`, `Style(`, `style=`, `color=`, `fg=`, or `bg=` must either:

(a) resolve that value from a `SkinColors` field or `get_css_variables()` call,
    or
(b) carry an `il-tok-1-exempt: <reason>` tag on the same line.

The gate sweeps `streaming_microcopy.py` and `animation.py`. `animation.py:279`
is inside a docstring and must be exempted with
`il-tok-1-exempt: docstring example only — not production code`.

Note: the gate targets *use-sites* — lines where a hex literal is passed to a
styling or color call. Bare constant definitions (e.g. `_ERROR_STYLE = "bold
#E06C75"`) are not matched because they don't contain `lerp_color(`, `Style(`,
`style=`, `color=`, `fg=`, or `bg=`. `_ERROR_STYLE` and `_STALL_STYLE` remain in
`streaming_microcopy.py` as the `colors is None` fallback path and are not a
drift violation.

### Tests (3)

- `test_no_unexempted_semantic_hex_in_microcopy` — read
  `streaming_microcopy.py`; assert zero lines match
  `r'lerp_color\(|Style\(|style=|color=|fg=|bg='` and also contain a bare
  `#[0-9a-fA-F]{6}` without an `il-tok-1-exempt` tag on the same line.
- `test_il_tok_1_exempt_tag_format_enforced` — for every line in the sweep
  files containing `il-tok-1-exempt:`, assert the text after the colon is
  non-empty (not a bare tag).
- `test_streaming_microcopy_module_level_hex_removed` — import
  `streaming_microcopy` and assert `hasattr(module, "ACCENT")` is `False` and
  `hasattr(module, "DIM")` is `False` (confirms module-level constants deleted).

---

## Implementation order

1. **TB-M3 / SKIN-M1** first — extend `_thinking_shimmer` signature, delete
   module-level constants, thread `colors` through `microcopy_line`.
2. **Drift gate** after the per-file fix (so the gate's own test starts green
   rather than immediately failing on the code it was written against).

---

## Test file layout

```python
# tests/tui/test_microcopy_skin_compliance.py

class TestStreamingMicrocopyPalette: ...   # 5 tests
class TestDriftGate: ...                   # 3 tests
# Total: 8 tests
```

All tests use `types.SimpleNamespace` or direct function calls with stub
`SkinColors` objects. No full app runs are required — `_thinking_shimmer` and
`microcopy_line` are pure functions.
