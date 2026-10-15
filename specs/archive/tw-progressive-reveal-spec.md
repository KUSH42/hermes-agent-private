# ThinkingWidget — Progressive Mode Reveal Spec

**Spec ID:** TW-PR
**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** ThinkingWidget dynamic line-count animation
**Test file:** `tests/tui/test_thinking_progressive_reveal.py`
**Estimated tests:** 14

---

## Summary

ThinkingWidget currently activates at its full configured height immediately.
The widget always starts at the same size regardless of how long the agent has
been thinking, which makes the spinner feel static. This spec adds a
*progressive reveal* where the widget starts at COMPACT (2 rows) and expands
to DEFAULT (3 rows) at the STARTED→WORKING transition (0.5 s), then optionally
to DEEP (5 rows) at `deep_after_s` (default 120 s). The ceiling is the mode
from `_resolve_mode()` — progressive reveal never expands past what the user
configured. A config knob `tui.thinking.progressive_reveal` (default `true`)
lets users opt out.

This also fixes a pre-existing silent bug: DEEP mode is never shown. The A4
gate in `_resolve_mode()` always returns COMPACT for `mode: deep` because
`_substate_start` is unset at activate time, making the elapsed check ≈ 0 s <
120 s. Since `_tick()` never re-calls `_resolve_mode()`, DEEP is silently
dropped. Progressive reveal absorbs this fix by scheduling the DEEP expansion
directly in `_tick()`.

---

## TW-PR-1 — Load `progressive_reveal` config flag

### Problem

`_load_config()` does not read a `progressive_reveal` key. The feature has no
opt-out path, so it cannot be added without one.

(`hermes_cli/tui/widgets/thinking.py`, lines 482–504)

### Fix

Add to `_load_config()`:

```python
self._cfg_progressive_reveal = bool(
    thinking.get("progressive_reveal", True)
)
```

Add class-level default:

```python
_cfg_progressive_reveal: bool = True
```

### Tests (2)

- `test_load_config_progressive_reveal_true` — `thinking.progressive_reveal: true`
  in raw config → `_cfg_progressive_reveal is True`
- `test_load_config_progressive_reveal_false` — key set to `false` →
  `_cfg_progressive_reveal is False`

---

## TW-PR-2 — Store ceiling mode; start at COMPACT when progressive reveal is on

### Problem

`activate()` resolves one mode from `_resolve_mode()` and applies it as the
CSS class immediately. There is no concept of a "ceiling" (the target mode) vs
the current display mode.

(`hermes_cli/tui/widgets/thinking.py`, `activate()` at line 683; resolved_mode logic at ~717)

### Fix

Add class-level instance variable:

```python
_ceiling_mode: ThinkingMode | None = None
```

In `activate()`, after `resolved_mode = self._resolve_mode(mode)`:

```python
self._ceiling_mode = resolved_mode

# Progressive reveal: start COMPACT for modes taller than COMPACT.
if (
    self._cfg_progressive_reveal
    and resolved_mode in (ThinkingMode.DEFAULT, ThinkingMode.DEEP)
):
    initial_mode = ThinkingMode.COMPACT
else:
    initial_mode = resolved_mode
```

Use `initial_mode` (not `resolved_mode`) when:
- looking up `anim_rows` via `_MODE_DIMS[initial_mode][1]`
- selecting the CSS class via `_MODE_CSS.get(initial_mode, "--mode-compact")`
- setting `self._current_mode = initial_mode`

`resolved_mode` (the ceiling) is still used for engine/effect pool resolution
so that the correct whitelist applies from the start.

### Behavior table

Final state (all TW-PR changes applied, including TW-PR-4A which removes the A4 gate):

| `_cfg_progressive_reveal` | ceiling | initial CSS class | `_anim_surface` created? |
|---------------------------|---------|-------------------|--------------------------|
| True                      | DEFAULT | `--mode-compact`  | yes (1 anim row)         |
| True                      | DEEP    | `--mode-compact`  | yes (1 anim row)         |
| True                      | COMPACT | `--mode-compact`  | yes (1 anim row)         |
| True                      | LINE    | `--mode-line`     | no                       |
| False                     | DEFAULT | `--mode-default`  | yes (2 anim rows)        |
| False                     | DEEP    | `--mode-deep`     | yes (4 anim rows) — A4 gate removed by TW-PR-4A; DEEP starts immediately |

### Tests (4)

- `test_activate_progressive_ceiling_default` — ceiling=DEFAULT, reveal=True →
  `--mode-compact` in classes, `--mode-default` absent
- `test_activate_progressive_ceiling_deep` — ceiling=DEEP, reveal=True →
  `--mode-compact` in classes
- `test_activate_reveal_disabled_default` — reveal=False, ceiling=DEFAULT →
  `--mode-default` in classes immediately
- `test_activate_line_never_expands` — ceiling=LINE → `--mode-line`; `_anim_surface
  is None`

---

## TW-PR-3 — Expand to DEFAULT at STARTED→WORKING transition

### Problem

`_tick()` transitions substate from STARTED to WORKING at elapsed ≥ 0.5 s, but
does not change the CSS mode class. With progressive reveal, this is the
natural moment to expand from COMPACT to DEFAULT.

(`hermes_cli/tui/widgets/thinking.py`, lines 929–932)

### Fix

Extend the existing STARTED→WORKING block:

```python
if self._substate == "STARTED" and elapsed >= 0.5:
    self._substate = "WORKING"
    # D-2: swap flash effect to configured effect
    if self._label_line is not None:
        try:
            from hermes_cli.stream_effects import make_stream_effect
            self._label_line._effect = make_stream_effect(
                {"stream_effect": self._resolved_effect},
                lock=self._label_line._lock,
            )
        except Exception:
            logger.debug("ThinkingWidget: effect swap failed", exc_info=True)
    # TW-PR: expand height if ceiling is DEFAULT or DEEP
    if (
        self._cfg_progressive_reveal
        and self._ceiling_mode in (ThinkingMode.DEFAULT, ThinkingMode.DEEP)
        and self._anim_surface is not None
    ):
        self.set_mode(ThinkingMode.DEFAULT)
```

`set_mode()` already removes old mode classes and applies the new one; no
structural change to `_AnimSurface` is needed because its `height: 1fr` fills
the new ThinkingWidget height automatically.

### Tests (3)

- `test_tick_started_to_working_expands_default` — ceiling=DEFAULT, reveal=True,
  elapsed=0.6 → after tick `--mode-default` in classes, `--mode-compact` absent
- `test_tick_started_to_working_expands_deep_ceiling` — ceiling=DEEP, reveal=True,
  elapsed=0.6 → `--mode-default` (not DEEP yet)
- `test_tick_started_to_working_compact_ceiling_no_expand` — ceiling=COMPACT,
  reveal=True, elapsed=0.6 → still `--mode-compact`

---

## TW-PR-4 — Expand to DEEP at `deep_after_s`; fix A4 silent bug

### Problem (two-part)

**Part A — A4 silent bug**: `_resolve_mode()` gates DEEP mode by checking
`elapsed < self._cfg_deep_after_s` where elapsed is computed against
`_substate_start`. At activate time `_substate_start` is not set, so the
fallback `getattr(self, "_substate_start", time.monotonic())` returns the
current timestamp, making elapsed ≈ 0 s. The check always fires and returns
COMPACT. Since `_tick()` never re-calls `_resolve_mode()`, DEEP is silently
dropped regardless of user config.

**Part B**: Even with progressive reveal, the WORKING→LONG\_WAIT block swaps
engines and effects (existing TW-A / TW-C logic) but does not expand to DEEP.
DEEP expansion should happen later, at `elapsed >= deep_after_s`.

(`hermes_cli/tui/widgets/thinking.py`, lines 530–534 and 941–963)

### Fix

**Part A** — Remove the A4 gate from `_resolve_mode()`:

```python
# Before (lines 531–534) — DELETE:
if resolved == ThinkingMode.DEEP:
    elapsed = time.monotonic() - getattr(self, "_substate_start", time.monotonic())
    if elapsed < self._cfg_deep_after_s:
        return ThinkingMode.COMPACT
```

The A4 gate is now enforced exclusively inside `_tick()` (Part B below), which
has accurate elapsed time.

**Part B** — Add a DEEP expansion check in `_tick()`, after the WORKING→LONG\_WAIT
block:

```python
# TW-PR: expand to DEEP once deep_after_s elapsed
if (
    self._substate == "LONG_WAIT"
    and self._ceiling_mode == ThinkingMode.DEEP
    and self._cfg_progressive_reveal
    and self._anim_surface is not None
    and self._current_mode != ThinkingMode.DEEP
    and elapsed >= self._cfg_deep_after_s
):
    self.set_mode(ThinkingMode.DEEP)
```

`elapsed` here is `self.elapsed_s()` — seconds since `activate()` was called, not
since LONG\_WAIT entry. This is a deliberate semantic shift from the original A4 gate
(which measured from `_substate_start`, i.e. LONG\_WAIT entry). With defaults of
`long_wait_after_s=8` and `deep_after_s=120`, DEEP fires at 120 s since activation,
which is 112 s after entering LONG\_WAIT — a reasonable approximation that avoids
needing a second elapsed reference. The behavior table below uses "elapsed since
activation" throughout.

`set_mode()` updates `_current_mode` so the check does not re-fire.

When `progressive_reveal=False` and ceiling=DEEP: `_resolve_mode()` no longer
gates DEEP, so `activate()` starts in DEEP immediately. That is the correct
opt-out behavior.

### Behavior table

| Elapsed | ceiling | reveal | current\_mode | Action |
|---------|---------|--------|---------------|--------|
| 0.4 s   | DEEP    | True   | COMPACT       | none (STARTED phase) |
| 0.6 s   | DEEP    | True   | COMPACT       | → DEFAULT (TW-PR-3) |
| 8 s     | DEEP    | True   | DEFAULT       | engine/effect swap only |
| 120 s   | DEEP    | True   | DEFAULT       | → DEEP |
| 120 s   | DEFAULT | True   | DEFAULT       | no change (ceiling) |
| 0 s     | DEEP    | False  | DEEP          | activate starts at DEEP |

### Tests (5)

- `test_a4_bug_fixed_deep_resolves_without_substate_start` — `_resolve_mode()`
  with config DEEP and no `_substate_start` set → returns DEEP (not COMPACT)
- `test_tick_deep_expansion_fires_at_deep_after_s` — ceiling=DEEP, reveal=True,
  substate=LONG\_WAIT, elapsed=121 → `set_mode` called with DEEP
- `test_tick_deep_expansion_not_before_deep_after_s` — same but elapsed=60 →
  `set_mode` NOT called with DEEP
- `test_tick_deep_expansion_ceiling_default_no_deep` — ceiling=DEFAULT, elapsed=121 →
  no DEEP expansion
- `test_reveal_false_deep_starts_immediately` — reveal=False, ceiling=DEEP →
  activate applies `--mode-deep` CSS class at once

---

## Implementation order

1. **TW-PR-1** first — config flag with no behavior change; safe baseline.
2. **TW-PR-4 Part A** — remove A4 gate from `_resolve_mode()`; standalone fix
   with no dependencies. Verify `_resolve_mode()` unit tests pass.
3. **TW-PR-2** — ceiling storage + initial COMPACT for reveal=True. Depends on
   TW-PR-1 (needs `_cfg_progressive_reveal` readable) and TW-PR-4A (so reveal=False
   + DEEP starts correctly).
4. **TW-PR-3** — STARTED→WORKING expansion in `_tick()`. Depends on TW-PR-2
   (needs `_ceiling_mode` set).
5. **TW-PR-4 Part B** — LONG\_WAIT→DEEP expansion in `_tick()`. Depends on
   TW-PR-2 and TW-PR-3.

---

## Non-goals

- No CSS `transition: height` animation — Textual's layout engine reflows on
  integer height changes; animating this is a separate concern.
- No intermediate mode between DEFAULT and DEEP (e.g. a 4-row mode) — existing
  `_MODE_DIMS` table is unchanged.
- No change to engine/effect pool selection logic at expand time — the pools
  resolved at `activate()` stay in force.
- No change to `_LabelLine` — label height is always 1 row regardless of mode.
- No change to reduced-motion / narrow-terminal demotion — `_resolve_mode()` still
  returns LINE/COMPACT for those cases; progressive reveal never expands past the
  ceiling returned by `_resolve_mode()`.

---

## Test file layout

```python
# tests/tui/test_thinking_progressive_reveal.py

class TestLoadConfig:           # 2 tests — TW-PR-1
class TestActivateInitialMode:  # 4 tests — TW-PR-2
class TestStartedToWorking:     # 3 tests — TW-PR-3
class TestDeepExpansion:        # 5 tests — TW-PR-4
# Total: 14 tests
```

All tests mock `ThinkingWidget` at the unit level using `types.SimpleNamespace`
/ `unittest.mock.MagicMock` for `self.app`, `self.set_mode`, and timer
registration. No full Textual app run required — `activate()` and `_tick()`
are called directly after patching `_register_timer` and `set_interval`.
