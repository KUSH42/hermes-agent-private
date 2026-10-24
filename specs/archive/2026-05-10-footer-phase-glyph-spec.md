# TitledRule — Footer Phase Glyph Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Decision:** Approach (c) — color-by-phase — confirmed by user. Proceed directly to implementation; do not re-confirm before writing code.
**Addresses:** Audit 2026-05-10 MED-2 — footer `⟁ Matrix` shows no phase signal for color after the response completes (brand glyph shape is frozen by design; color carries no phase information). Header (response label, top-left) correctly cycles both shape and color by phase.
**Test file:** `tests/tui/test_nameplate_and_polish.py` (extend)
**Estimated tests:** 5

---

## Summary

`TitledRule._compute_phase_glyph` (`renderers.py:865-878`) has two glyph-source paths:

- `show_state=False` (response header) → shape from `_PHASE_GLYPH[idle/streaming/settled/error]` = `●/▶/◆/⚠`
- `show_state=True` (input rule / footer) → returns `self._brand_glyph` (extracted from skin's `response_label`, fallback `●`)

For the Matrix skin, `response_label` is `' ⟁ Matrix'`, so the brand glyph is `⟁`. The audit shows `⟁ Matrix` in the footer after a completed response — the brand glyph shape is intentional (per `project_nep_nameplate_polish.md`), but there is no phase signal in the color: idle, streaming, and settled all look identical.

Per `project_nep_nameplate_polish.md`: "Input-rule (show_state=True) already carries right-side phase indicators (▶▶▶ sweep or ⟳ spinner). Its left-side glyph is the skin brand identity; only swap it out on error." So the shape freeze is intentional. This spec resolves the audit concern by cycling the brand glyph through phase tones via **color** (not shape), keeping brand identity intact.

---

## FPG-1 — Phase-aware color for footer brand glyph

### Problem

`renderers.py:865-878`:

```python
def _compute_phase_glyph(self) -> str:
    if self._glyph_error:
        return _PHASE_GLYPH["error"]
    if self._show_state:
        return self._brand_glyph        # shape frozen — no phase in color either
    if getattr(self.app, "agent_running", False):
        return _PHASE_GLYPH["streaming"]
    if self._settled:
        return _PHASE_GLYPH["settled"]
    return _PHASE_GLYPH["idle"]
```

When `show_state=True`, the brand glyph is returned and `_render_normal` applies `glyph_color` computed by the existing block (`renderers.py:1005-1010`), which produces identical colors for streaming, settled, and idle states. A user looking at the footer cannot distinguish "agent is mid-stream" from "agent just settled" from "idle for minutes."

### Fix

**Step 1 — Add `_compute_phase_color()` to `TitledRule`:**

Takes the already-resolved `v` dict from `_render_normal` as a parameter to avoid a second `get_css_variables()` call per render and to keep the fallback hex values consistent with the surrounding code.

```python
def _compute_phase_color(self, v: dict[str, str]) -> str:
    """Return phase-keyed glyph color for show_state=True (footer) instances only."""
    if self._glyph_error:
        return v.get("status-error-color", "#EF5350")
    if getattr(self.app, "agent_running", False):
        return v.get("rule-streaming-color", v.get("primary", "#5f87d7"))
    if self._settled:
        return v.get("rule-settled-color", v.get("primary-darken-3", "#4a7aaa"))
    return v.get("brand-glyph-color", v.get("primary-darken-3", "#2d4a6e"))
```

`v` is the CSS variable dict already in scope at the injection point (`renderers.py:1011`). No try/except needed inside the method — the caller's block already handles `get_css_variables()` failure by leaving `v = {}`, so all `.get()` calls fall through to their hardcoded defaults.

**Fallback sync note:** the `status-error-color` fallback here (`"#EF5350"`) must stay in sync with `glyph_err`'s fallback at `renderers.py:997` (`"#EF5350"`) and the except-branch at line 1002. If either is changed, update both. They are not DRY by design — `_compute_phase_color` is a standalone method with no access to the local `glyph_err` variable. Case is irrelevant for Rich hex parsing (`"#EF5350"` and `"#ef5350"` are equivalent); standardize to uppercase `"#EF5350"` to match the existing literal at line 997. Do NOT normalize `COMPONENT_VAR_DEFAULTS:258` to uppercase — its mixed-case `"#ef5350"` is pre-existing and out of scope for this spec; changing it would create an unrelated diff.

**Idle fallback divergence (intentional):** in the `get_css_variables()` exception path, `v = {}`. `_compute_phase_color` idle branch returns `v.get("brand-glyph-color", v.get("primary-darken-3", "#2d4a6e"))` = `"#2d4a6e"` (dark navy). Meanwhile, the header exception branch sets `glyph_idle = _skin_color("banner_title", "#FFD700")` (gold). The divergence is intentional: the footer's fallback mirrors the skin's brand-glyph identity (typically dim/dark), while the header's fallback uses the title highlight color. These serve different visual roles.

Token mapping:

| Phase | CSS var used | Status |
|---|---|---|
| error | `status-error-color` | Already in `COMPONENT_VAR_DEFAULTS:258` — no new token |
| streaming | `rule-streaming-color` (fallback: `primary`) | New — add to `COMPONENT_VAR_DEFAULTS` |
| settled | `rule-settled-color` (fallback: `primary-darken-3`) | New — add to `COMPONENT_VAR_DEFAULTS` |
| idle | `brand-glyph-color` (fallback: `primary-darken-3`) | Already in `COMPONENT_VAR_DEFAULTS:284` — no new token |

Insert after `rule-accent-dim-color` (line 275), adjacent to the existing `rule-*-color` group in `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`:

```python
"rule-streaming-color": "#5f87d7",   # footer brand glyph while agent runs
"rule-settled-color":   "#4a7aaa",   # footer brand glyph 2 s after agent stops
```

Per `feedback_skin_design_md_overrides_tcss.md`: any skin that wants to override these must add matching entries to its `DESIGN.md` `component_vars`; TCSS `$var` definitions are not required because `_compute_phase_color` reads via `get_css_variables()`, not TCSS variable references.

**Skin-specific values:** The Matrix skin (`hermes_cli/skins/matrix/DESIGN.md`) already overrides every other `rule-*-color` token against its green palette but lacks these two. Without override, it inherits the blue defaults (`#5f87d7`, `#4a7aaa`). In this implementation session: either add Matrix-appropriate overrides (e.g. green accent for streaming, dimmer green for settled) or leave the defaults and document the omission as intentional. Leaving them at default is acceptable for the initial landing.

**Step 2 — Wire into `_render_normal()` after the existing `glyph_color` block:**

Current `renderers.py:1005-1010`:

```python
if self._glyph_error:
    glyph_color = glyph_err
elif self._pulse_t > 0:
    glyph_color = lerp_color(glyph_idle, glyph_active, self._pulse_t)
else:
    glyph_color = glyph_idle
```

Append immediately after (before line 1012):

```python
if self._show_state:
    glyph_color = self._compute_phase_color(v)
```

This overrides the unconditionally computed `glyph_color` for footer instances only. The header path (`show_state=False`) is unaffected — shape and existing color logic continue unchanged.

**Step 3 — `_on_state_change` / refresh:** No changes needed. `_on_state_change` already calls `self.refresh()` at `renderers.py:907`; the color will update on every state transition automatically.

### Behavior table

`_compute_phase_glyph` checks `_glyph_error` before `_show_state` (`renderers.py:866-867`), so when both are `True` the error shape (`⚠`) always wins — brand identity is suppressed on hard error to make the failure unmistakable.

`command_running=True` (with `agent_running=False`) intentionally does not change the brand glyph color. The right-side suffix shows `⟳` to signal the running command; the left-side brand glyph stays at idle tone. This keeps the color signal reserved for agent-level state.

**Pulse suppression (intentional):** when `agent_running=True` and `show_state=True`, `_on_state_change` calls `_pulse_start()`, making `_pulse_t > 0`. Without this fix, the brand glyph would lerp from `glyph_idle` → `glyph_active` on every tick. The injection `glyph_color = self._compute_phase_color(v)` replaces that lerp with a static `rule-streaming-color`. The brand glyph no longer pulses — the streaming animation cue is carried exclusively by the right-side ▶▶▶ sweep. This is intentional: the footer brand glyph communicates state via color, not motion.

**Priority when `agent_running=True` AND `_settled=True`:** this state is impossible at runtime — `_on_state_change` clears `_settled` at `renderers.py:892` before any `agent_running=True` transition completes. However, tests using `object.__new__` can set both simultaneously. In that case `_compute_phase_color` returns `rule-streaming-color` (the `agent_running` branch fires first). The table below only covers reachable runtime states; the impossible combination resolves to `agent_running` winning.

| `show_state` | `_glyph_error` | `agent_running` | `cmd_running` | `_settled` | Glyph | Color source |
|---|---|---|---|---|---|---|
| True | True | * | * | * | `⚠` | `status-error-color` |
| True | False | True | * | * | brand | `rule-streaming-color` (→ `primary`); lerp suppressed¹ |
| True | False | False | True | False | brand | `brand-glyph-color` (→ `primary-darken-3`); lerp suppressed¹ |
| True | False | False | False | True | brand | `rule-settled-color` (→ `primary-darken-3`) |
| True | False | False | False | False | brand | `brand-glyph-color` (→ `primary-darken-3`) |
| False | True | * | * | * | `⚠` | unchanged (glyph_err path) |
| False | False | True | * | * | `▶` | unchanged (pulse lerp path) |
| False | False | False | * | True | `◆` | unchanged (glyph_idle path) |
| False | False | False | * | False | `●` | unchanged (glyph_idle path) |

¹ When `agent_running=True` or `command_running=True`, `_pulse_t > 0` (pulse is active). The injection `glyph_color = self._compute_phase_color(v)` overrides the lerp result with a static color. The right-side ▶▶▶ sweep or ⟳ spinner carries the animation signal.

### Tests (5)

Extend `tests/tui/test_nameplate_and_polish.py`, new class `TestFooterPhaseColor`.

All unit tests call `_compute_phase_color(v)` directly with a controlled `v` dict and assert the return value. All tests construct `TitledRule` with `object.__new__` (matching existing test helpers in the file), then set instance attributes directly. `agent_running` lives on `self.app`, not on the rule — inject it via the stub app: `app = _make_app(agent_running=True); rule = _make_titled_rule(app=app)` (or set `app.agent_running = True` on the existing stub). Do NOT `setattr(rule, "agent_running", ...)`.

- `test_footer_brand_glyph_streaming_uses_streaming_color` — create stub app with `agent_running=True`; set `rule._glyph_error = False`, `rule._settled = False`; pass `v={"rule-streaming-color": "#5f87d7"}`; assert `_compute_phase_color(v)` returns `"#5f87d7"`. (`_compute_phase_color` does not check `_show_state`; no need to set it for this unit test.)
- `test_footer_brand_glyph_settled_uses_settled_color` — stub app with `agent_running=False`; set `rule._settled = True`, `rule._glyph_error = False`; pass `v={"rule-settled-color": "#4a7aaa"}`; assert return is `"#4a7aaa"`.
- `test_footer_brand_glyph_idle_uses_idle_color` — stub app with `agent_running=False`; set `rule._settled = False`, `rule._glyph_error = False`; pass `v={"brand-glyph-color": "#FFD700"}`; assert return is `"#FFD700"`.
- `test_footer_brand_glyph_error_uses_error_color` — set `rule._glyph_error = True`; pass `v={"status-error-color": "#EF5350"}`; assert return is `"#EF5350"`.
- `test_header_phase_glyph_unchanged_by_color_logic` — requires `_compute_phase_color` to already exist (implementation step 2 must complete before this test is written). Create rule with `show_state=False`; stub app with `agent_running=True`. Use `unittest.mock.patch.object(rule, "_compute_phase_color")` — `patch.object` on an instance sets the attribute in the instance `__dict__`, shadowing the class method; this is the correct pattern and matches usage elsewhere in the test file (e.g. line 260). Call `_render_normal()`; assert the mock was NOT called. Also assert the first character of the returned `Text` is `▶` (streaming shape from `_PHASE_GLYPH`). Rich span styles are resolved hex strings, never CSS var key names — do not assert on var names in span styles.

---

## Implementation order

1. Add `"rule-streaming-color"` and `"rule-settled-color"` to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`.
2. Add `_compute_phase_color(self, v: dict[str, str]) -> str` method to `TitledRule` in `renderers.py`.
3. Insert the `if self._show_state: glyph_color = self._compute_phase_color(v)` override after `renderers.py:1010`.
4. Write `TestFooterPhaseColor` tests (5).
5. Update module docstring in `test_nameplate_and_polish.py`: add `TestFooterPhaseColor   5  (FPG-1)` to the class breakdown list and update the total from 14 → 19.

---

## Test file layout

```python
# tests/tui/test_nameplate_and_polish.py — APPEND

class TestFooterPhaseColor:  # 5 tests
    def test_footer_brand_glyph_streaming_uses_streaming_color(self): ...
    def test_footer_brand_glyph_settled_uses_settled_color(self): ...
    def test_footer_brand_glyph_idle_uses_idle_color(self): ...
    def test_footer_brand_glyph_error_uses_error_color(self): ...
    def test_header_phase_glyph_unchanged_by_color_logic(self): ...
# Total appended: 5
```
