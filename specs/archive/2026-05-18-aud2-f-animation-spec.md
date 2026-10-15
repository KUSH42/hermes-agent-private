# Animation — AUD2-AN Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-AN-1, M-AN-1..8, L-AN-1..4 (13 issues from `/tmp/audit_animation.md`); L-AN-5 dropped (false positive — `Timer.stop()` raises nothing).
**Test file:** `tests/tui/test_aud2_an_animation.py`
**Estimated tests:** 13

---

## Summary

Closes 13 animation issues (L-AN-5 dropped as false positive). Single HIGH is
a visible one-tick snap-back after carousel crossfade. Mediums: managed-timer
contract violations, SDF morph None-guard, `CrossfadeEngine speed=0` permanent
crossfade, per-frame fallback re-instantiation, hardcoded `"dna"` default (10
occurrences, 7 replaced), per-frame `TrailCanvas` allocation, `CharacterPacer.flush`
not resetting failure count, CompositeEngine warning spam. Lows: comment-only
fixes to `_banner_geo_cache`, `stall_level`, `sdf_morph`, and `drawbraille_overlay`.

---

## H-AN-1 — `advance_carousel` never commits `engine_b` to `_current_engine_instance`

### Problem
`anim_orchestrator.py:271-301`. `get_carousel_engine` detects crossfade
complete at lines 272-281 but only updates `_carousel_idx`,
`_current_engine_key`, and `_carousel_key`. `_current_engine_instance`
is left pointing at the old engine. The next call's guard at line 294-300
sees `_current_engine_key` matches the carousel index, skips
re-instantiation, and returns the stale `_current_engine_instance` for
one tick → visible snap-back. By contrast, `on_phase_signal` (line 409-410)
correctly sets `self._current_engine_instance = self._carousel_crossfade.engine_b`
before installing the new crossfade.

### Fix
In `get_carousel_engine`, inside the crossfade-done branch (after line 278
`self._carousel_idx %= len(self._carousel_engines)` and before line 281
`self._carousel_crossfade = None`), add:
```python
self._current_engine_instance = self._carousel_crossfade.engine_b
```
Full corrected block (lines 275-281):
```python
else:
    # Crossfade done — commit new engine key and instance
    if self._carousel_engines:
        self._carousel_idx %= len(self._carousel_engines)
        self._current_engine_key = self._carousel_engines[self._carousel_idx]
        self._carousel_key = self._current_engine_key
    self._current_engine_instance = self._carousel_crossfade.engine_b
    self._carousel_crossfade = None
```

### Tests (3)
- `test_h_an_1_crossfade_done_commits_engine_b` — assert that after crossfade `.progress` reaches 1.0, `_current_engine_instance is engine_b`.
- `test_h_an_1_next_tick_returns_engine_b_not_engine_a` — assert that the frame returned on the tick immediately after crossfade completion is from `engine_b.next_frame`, not `engine_a.next_frame`.
- `test_h_an_1_on_phase_signal_path_unchanged` — assert `on_phase_signal` still sets `_current_engine_instance = crossfade.engine_b` at progress >= 0.5 (regression guard).

---

## M-AN-1..8

| ID | File:line | Fix |
|----|-----------|-----|
| M-AN-1 | `drawbraille_overlay.py:587-589, 765-766, 777-779` | Replace the bare `.stop()` calls at lines 588, 766, and 778 with `self._deregister_timer(self._auto_hide_handle)`. At lines 589 and 779, `self._auto_hide_handle = None` already follows — keep those. At line 766, `self._auto_hide_handle` is immediately re-assigned at 767 via `self._register_timer(...)`, so no `= None` is needed between the deregister and re-register calls. |
| M-AN-2 | `sdf_morph.py:355-361` | After line 359 (`sdf_b = baker.get(s.char_b)`), insert `if sdf_a is None or sdf_b is None: return ""` before the arithmetic at line 361. |
| M-AN-3 | `anim_engines/_composite.py:44-48` | In `CrossfadeEngine.__init__`, replace `self.speed = speed` with `self.speed = max(1e-3, float(speed))`. |
| M-AN-4 | `anim_orchestrator.py:57-80, 153-158, 168-173` | (a) Add `self._sdf_failure_fallback: tuple[str, object] \| None = None` to `__init__` after the SDF warmup state fields (after line 71 `self._sdf_failure_reason`). Use a `(key, instance)` tuple so a config change to `cfg.sdf_warmup_engine` invalidates the cache. (b) At the permanently-failed branch (lines 153-158), replace `return _ENGINES[fallback]()` with: `if self._sdf_failure_fallback is None or self._sdf_failure_fallback[0] != fallback: self._sdf_failure_fallback = (fallback, self._make_engine(fallback)); return self._sdf_failure_fallback[1]`. (c) Apply the identical pattern at the baker-failed branch (lines 168-173) — both sites return `_ENGINES[fallback]()` and both must use the cache. |
| M-AN-5 | `anim_orchestrator.py:90, 155, 157, 170, 172, 177, 179, 345, 413, 433` | There are 10 `"dna"` literals in this file. Introduce `_DEFAULT_ENGINE_KEY: str = "dna"` at module level (after imports). Replace only the 7 occurrences that express "use dna when no other engine is available": lines 90, 157, 172, 179, 345, 413, 433. Leave lines 155, 170, 177 unchanged — those are `(cfg.sdf_warmup_engine if cfg else None) or "dna"` patterns where `"dna"` is a runtime fallback for a user-configured key, not the default engine key constant. Also add `next(iter(_ENGINES.values()))` fallback inside `_make_engine` for the case `_DEFAULT_ENGINE_KEY` itself is absent from an empty registry (test-only scenario). |
| M-AN-6 | `anim_engines/_flow.py:89`, `_organic.py:187` | For `PerlinFlowEngine`: add `self._trail: object \| None = None` and `self._trail_decay: float = -1.0` in `__init__`; in `next_frame` replace line 89 with `decay = 0.9 if params.trail_decay <= 0 else params.trail_decay; if self._trail is None or self._trail_decay != decay: self._trail = _make_trail_canvas(decay); self._trail_decay = decay; canvas = self._trail`. For `FlockSwarmEngine` (`_organic.py`): add `self._trail: object \| None = None` and `self._trail_decay: float = -1.0` in `__init__`; replace line 187 analogously. Add `self._trail = None` inside `FlockSwarmEngine._init` (line 140-149) so a dimension change also resets the canvas. |
| M-AN-7 | `character_pacer.py:83-89` | In `flush`, after `self._on_reveal(data)` succeeds (no exception raised), add `self._reveal_failure_count = 0`. Wrap the reveal call in try/except to avoid losing the reset on transient raise: `try: self._on_reveal(data) \n except Exception: _log.exception("CharacterPacer.flush: on_reveal raised") \n else: self._reveal_failure_count = 0`. |
| M-AN-8 | `anim_engines/_composite.py:16-22, 25-33` | In `CompositeEngine.__init__`, add `self._warned = False` before `self.layers = layers` (line 22). In `next_frame`, gate the warning at lines 29-33 with `if not self._warned: _log.warning(...); self._warned = True`. The `__init__` warning at lines 17-21 already fires once on construction and can remain as-is. |

**Tests (8, named):**
- `test_m_an_1_deregister_timer_called_not_stop` — patch `_deregister_timer`; assert called at each of the 3 `_auto_hide_handle` stop sites; assert bare `.stop()` is not called.
- `test_m_an_2_none_sdf_returns_empty_string` — call `_render_frame` with a baker whose `get()` returns `None`; assert result is `""`.
- `test_m_an_3_crossfade_speed_zero_clamped` — construct `CrossfadeEngine(a, b, speed=0)`; assert `engine.speed >= 1e-3`; call `next_frame` 10 times; assert `progress` advances.
- `test_m_an_4_fallback_instance_cached` — force `_sdf_permanently_failed = True`; call `get_engine` twice; assert the returned instance is the same object both times (no per-call instantiation).
- `test_m_an_5_default_engine_key_constant` — assert `_DEFAULT_ENGINE_KEY == "dna"` exists; assert `_ENGINES["dna"]` resolves via it; assert no bare `"dna"` string appears in the 7 replaced call sites (AST scan).
- `test_m_an_6_trail_not_reallocated_per_frame` — call `next_frame` twice on `PerlinFlowEngine`; assert `_make_trail_canvas` called exactly once (patch it); assert second call reuses `self._trail`.
- `test_m_an_7_flush_resets_failure_count` — set `_reveal_failure_count = 2`; call `flush`; assert `_reveal_failure_count == 0`.
- `test_m_an_8_composite_warned_flag_suppresses_spam` — construct `CompositeEngine` with 4 layers; call `next_frame` 3 times; assert `_log.warning` called exactly once (not 3 times).

---

## L-AN-1..5

- L-AN-1 `drawbraille_overlay.py:463-464` — `reactive(list)` is the correct factory form (Textual calls `list()` per instance). The existing comment at line 463 already documents this. No code change required. Strengthen the existing comment at line 463 to make the anti-pattern explicit: replace `# reactive(list) uses factory form to avoid shared mutable default.` with `# reactive(list) uses callable-factory form — Textual calls list() per instance. Do not change to reactive([]) which would share one list across all instances.`
- L-AN-2 `_banner_geo_cache.py:85` — add collision-risk comment matching `_tte_cache.py:92-96`. Insert the following two lines immediately before the `return` at line 85: `# 12 hex chars = 48-bit prefix; collision risk accepted: birthday-paradox P ≈ N²/2⁴⁹` and `# — negligible for expected N (cache entries) < 50.`
- L-AN-3 `stall_level.py:3-6` — the docstring circular-import chain `streaming_microcopy → body_renderers → tool_blocks → _streaming → streaming_microcopy` is accurate: `tool_blocks/_streaming.py` imports `stall_level` at module level, and `streaming_microcopy` imports from `stall_level` as a re-export. The chain is not stale. Replace "remove stale `_streaming` link" with: add a one-line note that `_streaming` refers to `hermes_cli.tui.tool_blocks._streaming` to disambiguate from `services/_streaming.py`. Exact replacement for line 4: `  streaming_microcopy → body_renderers → tool_blocks._streaming → streaming_microcopy  # tool_blocks._streaming, not services/_streaming`
- L-AN-4 `sdf_morph.py:199-209` — add one-line comment above `@functools.lru_cache(maxsize=200)` at line 199: `# Cache global by design — content depends only on (w, h, t_q), not on input text.`
- L-AN-5 `managed_timer_mixin.py:75-77` — `Textual.Timer.stop()` does not raise `RuntimeError` or `AttributeError` (implementation: returns early if `_task is None`). The broad `except Exception: pass` is correct here because `timer` is duck-typed (may not be a real `Timer`). The existing `il-ex-1-exempt` comment is sufficient. No code change required; this issue is a false positive and is dropped.

**Tests (2, named):**
- `test_l_an_2_and_4_collision_comments_present` — read `_banner_geo_cache.py` source; assert the collision-risk comment text (`48-bit prefix`) appears before the `return` in `_make_geo_key`. Read `sdf_morph.py` source; assert the `# Cache global by design` comment appears before `@functools.lru_cache(maxsize=200)` on `_noise_grid`.
- `test_l_an_3_stall_level_docstring_disambiguated` — read `stall_level.py`; assert line 4 of the module docstring contains `tool_blocks._streaming` (not just `_streaming`).
L-AN-1 (comment-only strengthening) and L-AN-5 (dropped) produce no additional tests.

---

## Implementation order

1. **H-AN-1** — first; visible regression.
2. **M-AN-1, M-AN-8** — `anim_engines/_composite.py` + `drawbraille_overlay.py` (independent).
3. **M-AN-2, M-AN-4, M-AN-5** — `anim_orchestrator.py` + `sdf_morph.py` cluster. M-AN-4 must be done before M-AN-5 (both touch `get_sdf_engine`; do in a single pass to avoid merge conflicts).
4. **M-AN-3, M-AN-6** — `anim_engines/` cluster. M-AN-6 requires adding `_trail` to `__init__` before modifying `next_frame`.
5. **M-AN-7** — `character_pacer.py` (independent).
6. **L-AN-2, L-AN-3, L-AN-4** — batch (comment-only changes). L-AN-1 is a comment addition with no code change. L-AN-5 is dropped.

---

## Test file layout

```python
class TestHAN1CarouselSnapBack: ...        # 3  (H-AN-1)
class TestMANTimerContract: ...            # 2  (M-AN-1, M-AN-7)
class TestMANRobustness: ...               # 3  (M-AN-2, M-AN-4, M-AN-6)
class TestMANConfigClamps: ...             # 3  (M-AN-3, M-AN-5, M-AN-8)
class TestLANPolish: ...                   # 2  (L-AN-2+L-AN-4 combined, L-AN-3)
# Total: 13 tests across 5 classes
# L-AN-1 (no code change, comment-only) and L-AN-5 (dropped) add 0 tests.
```
