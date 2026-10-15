# Animation + Color + Hygiene Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-STA-1, M-STA-3, M-STA-4, M-STA-5, M-STA-7, M-STA-8, M-HY-1, M-HY-2, M-HY-3, M-HY-4, M-HY-7
**Test file:** `tests/tui/test_aud_j_anim_hygiene.py`
**Estimated tests:** 29

### Cross-spec collision check

- **AUD-G** (tool_blocks / renderers / streaming): no file overlap.
- **AUD-H** (services / app.py): potential overlap at `services/theme.py` (M-STA-5 edits two comment lines at 391/400) and `services/watchers.py` (M-HY-4 edits ~10 inline comments). Coordinate merge order: if AUD-H lands first, re-confirm line numbers before applying M-STA-5/M-HY-4. Both edits are comment-only and structural code is untouched, so the conflict surface is minimal.
- **AUD-I** (overlays / _history.py): no file overlap.
- **`tests/tui/test_invariants.py`** is modified by M-HY-2 (regenerate baseline + add strict-equality test). Any other concurrent spec touching `_IL8_SPECIFICITY_BASELINE` must rebase on top of this spec, not parallel to it.

---

## Summary

Eleven medium-priority issues across animation, color utilities, and hygiene. M-STA-1 makes `lerp_color_oklab` non-endpoint-exact (breaks t=0/t=1 contracts). M-STA-3 swallows misrouted 3-digit `#abc` hex without an actionable warning. M-STA-4 lets the scipy SDF branch ignore the deadline parameter. M-STA-5 carries misleading "logged above" comments on two `theme.py` handlers. M-STA-7 carries the same misleading comment on `anim_orchestrator._make_engine`. M-STA-8 unconditionally clears a skin-invariant `lru_cache` on every skin swap. M-HY-1 swallows all exceptions around `bash_output_block`'s `kill()` call without diagnostic. M-HY-2 has a non-tightening IL-8 specificity ratchet. M-HY-3 logs CSS-var failures at DEBUG in surfaces that are always live. M-HY-4 has compound IL-8 justification comments in `watchers.py` that hurt auditability. M-HY-7 has `SuspicionDetector` escalation logic without any tests.

---

## M-STA-1 — `lerp_color_oklab` not endpoint-exact at t=0/1

### Problem

`hermes_cli/tui/animation.py:268-288` — Oklab round-trip converts `a` (or `b`) through floating-point and back. `lerp_color_oklab(a, b, 0.0)` does not return `a` exactly — ±1 channel offset is possible. This violates the caller's assumption that `t=0 → a` and `t=1 → b`. Any animation that relies on exact start/end colors (e.g. solid-to-solid transitions) shows a one-frame phantom color.

### Fix

Add early-returns before the Oklab conversion:

```python
def lerp_color_oklab(a: str, b: str, t: float) -> str:
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    # ... existing Oklab conversion
```

### Tests (4)

- `test_lerp_oklab_t0_returns_a_exact` — `lerp_color_oklab("#ff0000", "#0000ff", 0.0) == "#ff0000"`
- `test_lerp_oklab_t1_returns_b_exact` — `lerp_color_oklab("#ff0000", "#0000ff", 1.0) == "#0000ff"`
- `test_lerp_oklab_midpoint_differs_from_endpoints` — t=0.5 returns neither a nor b
- `test_lerp_oklab_negative_t_clamps_to_a` — t=-0.1 returns a (clamp at <=0)

---

## M-STA-3 — 3-digit `#abc` hex rejected without diagnostic in `_resolve_color`

### Problem

`hermes_cli/tui/color_utils.py:108-122` — `_resolve_color` resolves a `$var` CSS reference, then enforces `len(raw) in (7, 9)` on the resolved value. Per the SKN3-5 inline comment, shorthand `#RGB` is **intentionally** rejected by upstream validation and admitting it via a dead branch was deliberately avoided. Today, any short-hex value that still slips through (e.g. a hand-typed `$var` whose CSS-var raw is `#abc`) falls into the `_rich_to_hex(raw)` branch at line 122 — `rich.color.Color.parse("#abc")` raises, which is silently swallowed at line 81-82, returning the fallback cyan with only a DEBUG trace.

Callers see wrong colour with no actionable WARNING — and the DEBUG trace at line 119 says "does not match strict hex" but does not call out that this is the 3-digit case in particular.

### Fix

**Do NOT** loosen the validation gate at line 110 — that would reverse the SKN3-5 design decision (validation is the canonical authority). Instead, surface the misrouted-shorthand case loudly so authors fix it at the DESIGN.md source:

1. In `_resolve_color`, between lines 117 and 122, detect the 4-char shorthand case explicitly and upgrade the log level from DEBUG to WARNING with a specific message naming "3-digit hex shorthand":

```python
elif raw:
    if len(raw) == 4 and raw.startswith("#"):
        _log.warning(
            "_resolve_color: 3-digit hex shorthand %r is rejected by SKN3-5 "
            "validation; expand to 6-digit (#aabbcc) at the DESIGN.md source",
            raw,
        )
        resolved_hex = _DRAWBRAILLE_FALLBACK
    else:
        _log.debug(
            "_resolve_color: raw value %r does not match strict hex; falling back",
            raw,
        )
        resolved_hex = _rich_to_hex(raw)
```

2. Do **not** call `_expand_short_hex` here — that helper exists for callers that have already validated input shape. Expansion at this site would silently mask the upstream validation contract.

This issue is scoped to the misrouted-shorthand diagnostic; it does not change validation policy.

### Tests (3)

- `test_resolve_short_hex_raw_logs_warning` — patch `app.get_css_variables()` to return `{"foo": "#abc"}`; call `_resolve_color("$foo", app)`; assert `_log.warning` called with a message containing `"3-digit hex shorthand"` AND result equals `_DRAWBRAILLE_FALLBACK`
- `test_resolve_long_hex_raw_does_not_warn` — patch with `{"foo": "#aabbcc"}`; assert no WARNING emitted, result is `"#aabbcc"`
- `test_resolve_short_hex_returns_fallback_not_expanded` — patch with `{"foo": "#abc"}`; assert result is `_DRAWBRAILLE_FALLBACK` (NOT `"#aabbcc"`); this verifies the fix did not silently loosen validation to accept expanded shorthand (regression guard against future "convenience" edits)

---

## M-STA-4 — scipy SDF path ignores `deadline` parameter

### Problem

`hermes_cli/tui/sdf_morph.py:43-51` — `_sdf_from_mask(mask, deadline=...)` accepts a `deadline` parameter that the numpy fallback `_dead_reckon_sdf` honours via `time.monotonic() >= deadline` checks (lines 62-63). The scipy branch (lines 46-49) calls `distance_transform_edt` synchronously and **ignores the deadline**. `distance_transform_edt` is a single C-level call that cannot be interrupted from Python. On a pathological mask, scipy may run far past the caller's `bake_timeout_s`, silently blocking the bake worker thread that called `bake() → _bake_char() → _sdf_from_mask()`.

There is no `future.result()` call in this file — the scipy work is inline, not pool-dispatched.

### Fix

Two parts:

1. **Document the gap.** Add an explicit comment in the scipy branch noting the deadline cannot be enforced once scipy is invoked:

```python
try:
    from scipy.ndimage import distance_transform_edt
    # NOTE: scipy's distance_transform_edt is a single C call; deadline cannot
    # interrupt it once started. Caller (bake worker) must rely on bake_timeout_s
    # at the worker-thread join level, not on per-mask deadline propagation.
    outside = distance_transform_edt(~mask).astype(np.float32)
    inside = distance_transform_edt(mask).astype(np.float32)
    return outside - inside
```

2. **Enforce timeout at the bake worker boundary.** In `SDFBaker.bake` (lines 92-113), wrap the per-character loop body so that if `time.monotonic() - self._start_time` exceeds `self._timeout_s` between glyphs, the loop breaks, partial cache is committed (via the existing local-swap pattern, line 109), and `self.failed` is set so callers know the bake aborted:

```python
def bake(self, chars: str) -> None:
    self._start_time = time.monotonic()
    deadline = self._start_time + self._timeout_s
    try:
        new_cache = dict(self._cache)
        timed_out = False
        for ch in set(chars):
            if ch in new_cache:
                continue
            if time.monotonic() >= deadline:
                timed_out = True
                break
            if len(new_cache) >= self._CACHE_MAX:
                oldest_key = next(iter(new_cache))
                new_cache.pop(oldest_key, None)
            new_cache[ch] = self._bake_char(ch, deadline=deadline)
        self._cache = new_cache
        if timed_out:
            logger.warning(
                "SDFBaker.bake: timed out after %.1fs; %d of %d glyphs baked",
                self._timeout_s, len(new_cache), len(set(chars)),
            )
            self.failed.set()
        else:
            self.ready.set()
    except Exception:
        logger.exception("_SDFBaker.bake: glyph baking failed; splash will fall back")
        self.failed.set()
```

This bounds total wall-clock at the granularity of "between glyphs", which is acceptable: scipy per-glyph is well under `bake_timeout_s` on any realistic mask; the deadline matters only when many glyphs queue up.

### Tests (3)

- `test_scipy_branch_documents_deadline_gap` — read `sdf_morph.py` source; assert the scipy branch contains a comment matching `r"deadline cannot interrupt"` (gate against silent removal of the documentation)
- `test_bake_aborts_when_per_glyph_loop_exceeds_timeout` — monkeypatch `_bake_char` to sleep 0.2s; construct `SDFBaker(timeout_s=0.1)`; call `bake("ABCDE")`; assert `self.failed.is_set()`, `self.ready.is_set() is False`, partial cache has < 5 entries
- `test_bake_completes_when_under_timeout` — fast `_bake_char` mock; `bake("AB")`; assert `self.ready.is_set()`, cache has 2 entries

---

## M-STA-5 — `_apply_override_dict` "logged above" comments are misleading

### Problem

`hermes_cli/tui/services/theme.py:391` and `:400` — both `except SkinValidationError` handlers carry the inline justification `# il-ex-1-exempt: typed user-input failure; warning logged above`. The phrase "logged above" suggests `_log.warning(...)` was called on a preceding line. In fact:

- Line 391 handler: the warning is emitted on the **next** line (392), not above. `_theme_manager.validate_skin_payload` (lines 385-390) does not emit a warning at WARNING level on validation failure — it raises `SkinValidationError`. The IL-8 gate accepts the justification because the handler body itself calls `_log.warning`, but a human reader following "logged above" cannot find the prior call.
- Line 400 handler: warning is on line 402 (also below). Same defect.

This is a comment-only defect (the code path logs correctly via `_log.warning` inside the handler body). It does not affect the IL-8 gate; it confuses code readers.

### Fix

Replace `# il-ex-1-exempt: typed user-input failure; warning logged above` with `# il-ex-1-exempt: typed user-input failure; logged in handler body via _log.warning` at both lines 391 and 400. No code change.

Owner of this comment fix is M-STA-5 only. `anim_orchestrator.py:90-97` carries a similar phrase and is owned by **M-STA-7** (see next section) — do not edit it from this section to avoid double-edit conflict.

### Tests (1)

- `test_theme_apply_override_comments_accurate` — read `services/theme.py` source; assert no occurrence of the substring `"warning logged above"` remains; assert the new substring `"logged in handler body"` appears at least twice. Pure source-text gate; no runtime behaviour change to verify.

---

## M-STA-7 — `anim_orchestrator._make_engine` "logged above" comment is misleading

### Problem

`hermes_cli/tui/anim_orchestrator.py:90-97` is the engine factory. The cited handler wraps `inst.on_mount(self._overlay)` (engine post-construction mount), not engine construction (`cls()` on line 91 — outside the try). The current handler already uses `_log.warning("engine on_mount failed for %r", key, exc_info=True)`, so the traceback **is** preserved by `exc_info=True`. No log-level upgrade is needed.

The defect is the comment only: `# il-ex-1-exempt: engine on_mount failure is non-fatal; logged above` — "logged above" is false; the log call is on the next line (within the handler body), not above. The IL-8 gate accepts this via the in-body log call, but a reader following "above" finds nothing.

Engine construction itself (line 91) is **not** wrapped — if `cls()` raises, the exception propagates to the caller. The audit's original framing ("engine init failure") was based on a misread; this section is rescoped to the comment-only fix.

### Fix

Replace `# il-ex-1-exempt: engine on_mount failure is non-fatal; logged above` (line 95) with `# il-ex-1-exempt: engine on_mount failure is non-fatal; logged in handler body via _log.warning`. No code change. Do not change the log call to `_log.exception` — `_log.warning(..., exc_info=True)` already attaches the traceback and the WARNING severity is correct for a non-fatal engine fallback.

Out of scope: wrapping `cls()` on line 91 — that would change failure semantics (today a broken engine class is a hard error; silencing it is a separate decision).

### Tests (1)

- `test_anim_orchestrator_make_engine_comment_accurate` — read `anim_orchestrator.py` source; assert no `"logged above"` near `_make_engine`; assert `"logged in handler body"` present on the line immediately preceding `except Exception:` inside `_make_engine`. Source-text gate.

---

## M-STA-8 — `_clear_rgb_cached` clears entire `lru_cache` on every skin swap

### Problem

`hermes_cli/tui/animation.py:143-145, 158` — `_clear_rgb_cached` is registered as a skin consumer and calls `cache.cache_clear()` on every skin change. The cache is keyed on hex strings — which are skin-invariant (the same `#ff0000` always parses the same). The entire cache is wiped unnecessarily, forcing a cold re-parse on every subsequent animation frame after each skin swap.

### Fix

Remove the `register_skin_consumer(_clear_rgb_cached)` call at `animation.py:158`. Also delete the `_clear_rgb_cached` wrapper at lines 143-145 if it has no remaining caller (verify with grep before deletion; if any test patches it, keep the function but drop only the registration line).

Do not introduce a replacement `_reset_color_cache()` helper in this spec — there is no current consumer. If a future hot-reload path needs it, add then.

**Scoped explicitly to `_clear_rgb_cached`.** The three other clearers registered in `_register_animation_skin_consumers` (`_clear_sine_table_cached`, `_warned_sine_periods.clear`, `_clear_rich_to_hex_cached`) are intentionally left alone:

- `_clear_sine_table_cached` and `_warned_sine_periods.clear` — sine math is skin-invariant, but the cost of leaving them registered is one O(128) clear per skin swap; not a hot path; out of scope.
- `_clear_rich_to_hex_cached` — SKN2-9 documents the rich color parser's dependence on theme state at the comment in `color_utils.py:75-76`; deregistration would require revisiting that contract.

Auditing the other three clearers belongs in a separate spec if perf data justifies it.

### Tests (3)

- `test_clear_rgb_cached_not_registered_as_skin_consumer` — inspect `_skin_consumers` list; assert `_clear_rgb_cached` not present
- `test_color_cache_not_cleared_on_skin_swap` — simulate skin swap; assert `cache_clear` not called on the RGB parse cache
- `test_color_cache_populated_across_skin_swaps` — parse same hex before and after skin swap; assert cache hit (no second parse)

---

## M-HY-1 — `bash_output_block.on_unmount` swallows `kill()` errors silently

### Problem

`hermes_cli/tui/widgets/bash_output_block.py:91-96`:

```python
if self.has_class("--running"):
    try:
        self.app._svc_bash.kill()
    except Exception:  # il-ex-1-exempt: swallow
        # best-effort process teardown; ignore if already dead
        pass
```

This is a process-kill site, not a DOM query — `NoMatches` cannot occur here. The expected failure modes for `_svc_bash.kill()` are: `AttributeError` (service torn down before widget), `ProcessLookupError` / `OSError` (process already exited), and (very rare) `PermissionError`. The current bare `Exception` swallows real bugs (e.g. `AttributeError: 'NoneType' object has no attribute 'kill'`) with no diagnostic.

The current justification token "swallow" matches the IL-8 vocabulary, but the IL-8 gate does not validate handler narrowness here — the gate accepts the inline justification.

### Fix

Narrow to expected exceptions; log everything else at DEBUG with traceback. Ensure module has `import logging; _log = logging.getLogger(__name__)` at the top (verify before editing — add if missing).

```python
if self.has_class("--running"):
    try:
        self.app._svc_bash.kill()
    except (AttributeError, ProcessLookupError, OSError):  # il-ex-1-exempt: best-effort process teardown; service may be torn down or process already exited
        pass
    except Exception:
        _log.debug("bash_output_block.on_unmount: unexpected kill() failure", exc_info=True)
```

Do **not** widen the handler with `NoMatches` (it cannot occur at this site). Do **not** re-raise on the DEBUG path — `on_unmount` raising would crash teardown.

### Tests (2)

- `test_kill_attribute_error_swallowed_silently` — patch `self.app._svc_bash` to `None`; trigger `on_unmount`; assert no exception propagates and `_log.debug` is NOT called (expected path)
- `test_kill_unexpected_error_logs_debug` — patch `self.app._svc_bash.kill` to raise `RuntimeError("synthetic")`; trigger `on_unmount`; assert `_log.debug` called with `exc_info=True` and no exception propagates

---

## M-HY-2 — IL-8 specificity baseline is non-tightening ratchet

### Problem

`tests/tui/test_invariants.py:7616-7689` defines `_IL8_SPECIFICITY_BASELINE`. The active gate `test_il8_justification_specificity` (lines 7741-7760) only fails when `actual > allowed`. Baseline entries that exceed today's actual count create permanent slack — a future regression that lowers the count from N to N-3 then increases back to N still passes silently.

### Fix

Two-step rollout so the new strict-equality test does not RED-fail on day one:

1. **Sweep step (one-shot, lands first):** re-generate `_IL8_SPECIFICITY_BASELINE` from current actual counts. Run `_il8_specificity_violations(path)` over every file and update each baseline entry so `actual == baseline` immediately. Delete any baseline entry whose actual count is 0.

2. **Strict-equality gate (lands in the same commit as step 1):** add `test_il8_baseline_is_tight` that asserts `actual == baseline` for every key in `_IL8_SPECIFICITY_BASELINE`. After step 1, this passes; future drops in actual force the baseline to follow.

Both steps land in one commit so CI is never RED between them.

No helper script or Makefile target is required for this spec — baseline regeneration is a one-shot edit. (A regeneration helper may be added later in a separate spec if the baseline churns enough to warrant tooling.)

### Tests (2)

- `test_il8_baseline_entries_match_actual_counts` — for each `rel, allowed` in `_IL8_SPECIFICITY_BASELINE.items()`: compute `actual = _il8_specificity_violations(_REPO_ROOT / rel)`; assert `actual == allowed` with message naming `rel` and both counts
- `test_il8_baseline_has_no_zero_entries` — assert no baseline value is 0 (zero-count entries should be removed, not left as dead allowances)

---

## M-HY-3 — Input legend bar logs CSS-var failures at DEBUG (always)

### Problem

`hermes_cli/tui/widgets/input_legend_bar.py:50-52, 58-60, 124-125` — three `except Exception:` handlers log at `_log.debug(..., exc_info=True)`. The first two (`_key_color`, `_cmd_token_color`) run on every legend repaint; the third (`show_legend`) runs on every mode switch. A CSS-var failure here means the user sees the hard-coded `#5f87d7` fallback instead of the skin colour, but the cause is invisible at default log level (INFO/WARNING).

The call sites are reached only when the widget is alive (`show_legend` is invoked from key/mode events; the helpers are called from `_build_markup` inside `show_legend`). There is no realistic "unmounted teardown" path that hits these handlers — so a `self.is_mounted` branch (proposed in earlier draft) would be dead code.

### Fix

Upgrade all three handlers unconditionally from `_log.debug` to `_log.warning(..., exc_info=True)` with a specific message naming the failing helper. Do **not** add an `is_mounted` branch.

```python
# lines 50-52 (_key_color)
except Exception:
    _log.warning("input_legend_bar._key_color: CSS var lookup failed; using fallback", exc_info=True)
    return "#5f87d7"  # il-hex-1-exempt: CSS var fallback default
```

Apply analogous changes at lines 58-60 (`_cmd_token_color`) and 124-125 (`show_legend` markup parse). The fallback return values and `il-hex-1-exempt` comments are unchanged.

If a future teardown-path call site is added, that site should pass a `quiet=True` flag and the helper should branch internally — out of scope here.

### Tests (3)

- `test_key_color_logs_warning_on_css_var_failure` — patch `self.app.get_css_variables` to raise `RuntimeError`; call `_key_color()`; assert `_log.warning` called with `exc_info=True` AND return value equals `"#5f87d7"`
- `test_cmd_token_color_logs_warning_on_css_var_failure` — same pattern for `_cmd_token_color()`
- `test_show_legend_logs_warning_on_markup_failure` — patch `Text.from_markup` to raise; call `show_legend("ghost")`; assert `_log.warning` called with `exc_info=True` AND `self.update` is called with the raw string (existing fallback path)

---

## M-HY-4 — Compound IL-8 justification comments in `watchers.py` are hard to audit

### Problem

`hermes_cli/tui/services/watchers.py` carries several `il-ex-1-exempt:` comments of the form `"non-critical; failure is safe to ignore, intentional_fire_and_forget"` (lines 43, 317, 324, 329, 368, 381, 567, 591, 678, 691). All of these **do** match `_IL8_JUSTIFICATION_RE` — both `safe`, `non-critical`, and `intentional_fire_and_forget` are explicit vocab entries (test_invariants.py:896-902). The match is fine; the gate is satisfied.

The defect is **readability**: each comment chains 2–3 vocab tokens with semicolons and commas, making it harder for a reviewer to extract the single canonical justification. The IL-8 specificity gate (M-HY-2) also counts "explanation words after the first vocab token" — compound chains inflate that count without adding signal.

This is a hygiene-only issue; the gate behaviour does not change.

### Fix

Walk every `il-ex-1-exempt:` comment in `watchers.py` whose text contains both `safe` and `intentional_fire_and_forget`. Rewrite each to a single canonical form with a brief specific reason (>= 6 words after the token, per the M-HY-2 specificity gate):

```python
# Before:
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget

# After:
except Exception:  # il-ex-1-exempt: intentional_fire_and_forget — git/fs poll cycle; next tick retries
```

Apply mechanically. Do **not** edit `NoMatches`-only comments (lines 130, 199, 207, 286, 294, 299, 339, 352, 392, 404, 415, 444, 551, 612, 621, 659) — those are well-formed.

Counter-check after the sweep: re-run `_il8_specificity_violations` on `watchers.py`; the actual count must not increase (it may decrease). Update the M-HY-2 baseline entry for `watchers.py` (currently 4) to the post-sweep actual.

### Tests (1)

- `test_watchers_compound_il8_comments_simplified` — read `watchers.py`; assert no line contains the substring `"safe to ignore, intentional_fire_and_forget"`; assert every `il-ex-1-exempt:` line still matches `_IL8_JUSTIFICATION_RE` (regression: don't break the gate)

---

## M-HY-7 — `SuspicionDetector` escalation gates untested

### Problem

`hermes_cli/tui/perf.py:218-298` — `SuspicionDetector` has three escalation triggers (severe single event, burst threshold, consecutive threshold) plus a cooldown reset. The logic was fixed in TDB-A (A-2), but the fix's correctness is only implied by the "A-2 confirmed fixed" audit note. No behavioral tests exist for the state machine.

### Fix

Add `TestSuspicionDetector` covering all branches of the escalation logic.

### Tests (6)

All tests construct `SuspicionDetector("test", budget_ms=10.0, severe_ms=50.0, burst_count=2, burst_window=4, streak_count=2, cooldown_s=15.0, burst_multiplier=1.5, now_fn=fake_clock)` where `fake_clock` is a controllable `lambda: t` capturing a local `t` (advance manually between calls). `observe()` returns `"error"`, `"warning"`, or `None`.

- `test_severe_event_triggers_error_level` — single `observe(60.0)` (>= severe_ms 50.0); assert return value `== "error"`
- `test_burst_triggers_warning_level` — `observe(15.0)` then `observe(16.0)` (both > budget_ms 10.0 * burst_multiplier 1.5 == 15.0); assert second call returns `"warning"`
- `test_consecutive_triggers_warning_level` — `observe(11.0)` then `observe(11.0)` (both over budget but below burst_multiplier * budget == 15.0; streak_count == 2 trips); assert second call returns `"warning"`
- `test_cooldown_suppresses_non_severe_reescalation` — trigger consecutive escalation (returns `"warning"`); advance `fake_clock` by 5.0s (< cooldown_s 15.0); `observe(11.0)`, `observe(11.0)` again; assert return `None` (cooldown active); advance to 16.0s; repeat; assert `"warning"` again
- `test_cooldown_does_not_suppress_severe` — trigger consecutive escalation; advance 1.0s (in cooldown); call `observe(60.0)` (severe); assert return `"error"` (severe bypasses cooldown per line 277: `if in_cooldown and not severe: return None`)
- `test_no_escalation_below_all_thresholds` — single `observe(11.0)` (over budget but only 1 sample, not burst, not consecutive, not severe); assert return `None`

---

## Implementation order

Order respects dependencies: comment-only edits land first, then narrow runtime fixes, then the IL-8 baseline tightening which must run **last** (it absorbs the count drop from M-HY-4).

1. **M-STA-5** — `theme.py` comment fix at lines 391, 400; zero runtime risk
2. **M-STA-7** — `anim_orchestrator.py:95` comment fix; zero runtime risk
3. **M-HY-1** — narrow `bash_output_block.on_unmount` kill() handler; add module logger if missing
4. **M-HY-4** — rewrite compound `il-ex-1-exempt:` comments in `watchers.py` (10 sites); zero behaviour change
5. **M-HY-3** — upgrade three legend bar handlers to `_log.warning(..., exc_info=True)`
6. **M-STA-1** — endpoint early-returns in `lerp_color_oklab`; isolated to animation math
7. **M-STA-3** — add 3-digit-shorthand WARNING branch in `_resolve_color`; do NOT loosen validation
8. **M-STA-8** — deregister `_clear_rgb_cached` from skin consumer registry; verify no callers rely on swap-time clear
9. **M-STA-4** — scipy path comment + bake-loop timeout in `SDFBaker.bake`
10. **M-HY-7** — `SuspicionDetector` behavioural tests; pure test additions
11. **M-HY-2** — regenerate `_IL8_SPECIFICITY_BASELINE` from current actuals and add strict-equality test; lands **last** so all prior count-reducing fixes are absorbed in the regenerated baseline. Both regeneration and new test land in one commit so CI is never RED in between.

---

## Test file layout

```python
# tests/tui/test_aud_j_anim_hygiene.py

class TestLerpOklabEndpoints:         # 4 tests  (M-STA-1)
class TestShortHexResolveDiagnostic:  # 3 tests  (M-STA-3)
class TestSdfBakeTimeout:             # 3 tests  (M-STA-4)
class TestThemeOverrideCommentAccuracy: # 1 test  (M-STA-5)
class TestAnimOrchestratorCommentAccuracy: # 1 test (M-STA-7)
class TestColorCacheNotCleared:       # 3 tests  (M-STA-8)
class TestBashOutputBlockKillHandler: # 2 tests  (M-HY-1)
class TestIl8BaselineTightness:       # 2 tests  (M-HY-2)
class TestInputLegendBarLogLevel:     # 3 tests  (M-HY-3)
class TestWatchersCompoundComments:   # 1 test   (M-HY-4)
class TestSuspicionDetector:          # 6 tests  (M-HY-7)
# Total: 29 tests
```

All tests use direct unit calls. Skin-consumer tests mock `ThemeService` registration. No full app mounts required.
