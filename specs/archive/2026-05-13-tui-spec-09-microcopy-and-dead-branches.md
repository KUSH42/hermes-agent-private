# TUI Spec 09 — Microcopy chokepoint enforcement + dead-branch cleanup

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (STR-6, STR-8, STR-12, STR-13)
**Severity:** MED (STR-6); LOW (STR-8, STR-12, STR-13)
**Test file:** `tests/tui/test_microcopy_chokepoint.py`
**Estimated tests:** 7

---

## Summary

Four targeted fixes to the streaming microcopy pipeline: update the stale MCL-1.A producer comment and inline the `guardrail_active` intermediate variable in `_update_microcopy` (STR-6); delete the unreachable `header_has_timer` branch and parameter from `_microcopy_text` (STR-8); extend `_TRAILING_EMOJI_RE` to cover ZWJ/FE0F modifier residue (STR-12); fix `>=` boundary on stall thresholds (STR-13).

---

## STR-6 — `_update_microcopy` stale producer audit comment + import hygiene

### Problem

`services/tool_microcopy.py` line 7. The MCL-1.A producer audit comment still describes `_update_microcopy` as calling `self._body.set_microcopy` directly:

```python
# PRODUCER: tool_blocks/_streaming.py:678 — _update_microcopy: internal self._body.set_microcopy(text)
```

The actual current code (`_streaming.py` lines 709–714) already correctly calls `should_emit_microcopy` through the module:

```python
if text:
    from hermes_cli.tui.services.tool_microcopy import should_emit_microcopy, _guardrail_active_for
    guardrail_active = _guardrail_active_for(self.app, self._tool_call_id)
    if should_emit_microcopy(text, guardrail_banner_active=guardrail_active):
        self._body.set_microcopy(text)
        self._microcopy_shown = True
```

Two remaining issues:
1. The producer comment at line 7 is stale (wrong line number, wrong description).
2. `_update_microcopy` imports the private `_guardrail_active_for` directly rather than going through `emit_tool_microcopy`. The reason it cannot use `emit_tool_microcopy` directly is that it needs to set `self._microcopy_shown = True` (a field that `emit_tool_microcopy` has no visibility into). This is a known structural constraint documented at `tool_microcopy.py:14` (`MCL-1.C: no migration needed`). However, the intermediate `guardrail_active` local variable makes the intent less clear and the stale comment will mislead future auditors.

### Fix

Two changes:

**1.** Update the stale producer comment in `services/tool_microcopy.py` line 7:

```python
# Before:
# PRODUCER: tool_blocks/_streaming.py:678 — _update_microcopy: internal self._body.set_microcopy(text)

# After:
# PRODUCER: tool_blocks/_streaming.py — _update_microcopy: calls should_emit_microcopy predicate;
#   cannot use emit_tool_microcopy directly (needs to set _microcopy_shown on self). MCL-1.C exempt.
```

**2.** Inline the `guardrail_active` intermediate variable in `tool_blocks/_streaming.py` lines 710–714:

```python
# Before
    from hermes_cli.tui.services.tool_microcopy import should_emit_microcopy, _guardrail_active_for
    guardrail_active = _guardrail_active_for(self.app, self._tool_call_id)
    if should_emit_microcopy(text, guardrail_banner_active=guardrail_active):

# After
    from hermes_cli.tui.services.tool_microcopy import should_emit_microcopy, _guardrail_active_for
    if should_emit_microcopy(
        text,
        guardrail_banner_active=_guardrail_active_for(self.app, self._tool_call_id),
    ):
```

### Behavior table

| Condition | `should_emit_microcopy` result | Action |
|-----------|-------------------------------|--------|
| `guardrail_banner_active=True` | `False` | `set_microcopy` not called; `_microcopy_shown` unchanged |
| `guardrail_banner_active=False`, non-empty text | `True` | `set_microcopy(text)` called; `_microcopy_shown = True` |
| `text` is falsy (empty `Text`) | — | outer `if text:` guard prevents any call |

### Tests (2)

- `test_update_microcopy_calls_chokepoint_predicate` — mock `should_emit_microcopy` (in `hermes_cli.tui.tool_blocks._streaming`) to return `True`; call `_update_microcopy` on a minimal stub block; assert `_body.set_microcopy` was called once and `_microcopy_shown` is `True`.
- `test_update_microcopy_predicate_false_skips_set` — mock `should_emit_microcopy` to return `False`; call `_update_microcopy`; assert `_body.set_microcopy` was NOT called and `_microcopy_shown` remains `False`.

---

## STR-8 — `_microcopy_text` elapsed branch is dead

### Problem

`streaming_microcopy.py` lines 120–138. `_microcopy_text` has a `header_has_timer: bool = True` parameter whose sole effect is enabling an elapsed-time display when `elapsed_s > 2.0 and not header_has_timer`. Every call site in `microcopy_line` passes the default (`True`) so this branch never executes. The `microcopy_line` docstring at line 152 (`D3: all categories append elapsed when state.elapsed_s > 2.0 and header_has_timer=False`) documents behaviour that cannot occur.

Confirmed by: all 9 `_microcopy_text(...)` call sites in `microcopy_line` pass no `header_has_timer` argument (grep: lines 169, 179, 181, 190, 198, 212, 222, 230, 246).

### Fix

1. Remove the `header_has_timer: bool = True` parameter from `_microcopy_text` (line 124).
2. Delete the dead branch (lines 133–135):

```python
# Delete these lines from _microcopy_text:
    if elapsed_s > 2.0 and not header_has_timer:
        t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(_format_duration_v4(elapsed_s * 1000), style=_ELAPSED_STYLE)
```

3. Delete the `D3` docstring line from `microcopy_line` (line 152):

```python
# Delete this line from the microcopy_line docstring:
    D3: all categories append elapsed when state.elapsed_s > 2.0 and header_has_timer=False.
```

No call-site changes required — all call sites already omit the parameter.

### Tests (2)

- `test_microcopy_text_no_header_has_timer_param` — use `inspect.signature(_microcopy_text)` and assert `"header_has_timer"` is not a parameter name.
- `test_microcopy_line_all_call_sites_no_timer_arg` — AST-parse `streaming_microcopy.py`; for every `Call` to `_microcopy_text`, assert no keyword argument named `header_has_timer` is present.

---

## STR-12 — `_TRAILING_EMOJI_RE` misses ZWJ/FE0F

### Problem

`response_flow.py` lines 240–242. The current pattern:

```python
_TRAILING_EMOJI_RE = re.compile(
    r"(?:\s*[\U0001F300-\U0001FAFF☀-➿])+\s*$"
)
```

does not include U+200D (ZWJ, zero-width joiner) or U+FE0F (variation selector-16). Both modifier codepoints fall outside the covered range, so they are not consumed by the character class. The `+` repetition matches only base-emoji codepoints (and optional preceding whitespace), so any intervening ZWJ or trailing FE0F breaks the match boundary and remains as residue:

- A ZWJ-sequence like `👨‍💻` (`\U0001f468‍\U0001f4bb`) — the regex can only match `\U0001f4bb` (the last base codepoint); `‍\U0001f468` before it is not consumed, leaving `👨‍` as residue.
- A base emoji followed by FE0F like `🚀️` (`\U0001f680️`) — the regex matches `\U0001f680` but the trailing `️` is not in the range and is left as residue.

### Fix

Extend the character class to include U+200D and U+FE0F so they are consumed as part of the trailing emoji cluster:

```python
_TRAILING_EMOJI_RE = re.compile(
    r"(?:\s*[\U0001F300-\U0001FAFF☀-➿‍️])+\s*$"
)
```

The two additions (`‍` = U+200D ZWJ, `️` = U+FE0F variation selector-16) allow the character class to consume modifier codepoints that immediately follow a base emoji codepoint inside the cluster.

### Behavior table

| Input string | Before fix | After fix |
|---|---|---|
| `"hello \U0001f468‍\U0001f4bb"` (👨‍💻, ZWJ sequence) | `"hello 👨‍"` residue | `"hello"` |
| `"hello \U0001f680️"` (🚀 + FE0F) | `"hello 🚀️"` residue | `"hello"` |
| `"hello world"` (no emoji) | `"hello world"` | `"hello world"` |
| `"hello \U0001f300"` (base emoji only) | `"hello"` | `"hello"` |

### Tests (2)

- `test_trailing_emoji_re_fe0f_stripped` — assert `_normalise_trailing_emoji("hello \U0001f680️")` == `"hello"`.
- `test_trailing_emoji_re_zwj_sequence_stripped` — assert `_normalise_trailing_emoji("hello \U0001f468‍\U0001f4bb")` == `"hello"`.

---

## STR-13 — Stall thresholds use `>` not `>=`

### Problem

`stall_level.py` lines 35–42. `_stall_level_for` uses strict `>` comparisons against `STALL_SOFT_THRESHOLD_S = 5.0` and `STALL_THRESHOLD_S = 30.0`. This means `_stall_level_for(5.0)` returns `NONE` and `_stall_level_for(30.0)` returns `SOFT`, contradicting the documented boundaries in the enum (`SOFT: 5 – 30 s`, `LIKELY: 30 – 90 s`) which imply the boundary values belong to the higher level.

Current code:

```python
def _stall_level_for(elapsed_s: float) -> StallLevel:
    if elapsed_s > STALL_DEAD_THRESHOLD_S:
        return StallLevel.DEAD
    if elapsed_s > STALL_THRESHOLD_S:
        return StallLevel.LIKELY
    if elapsed_s > STALL_SOFT_THRESHOLD_S:
        return StallLevel.SOFT
    return StallLevel.NONE
```

### Fix

Change all three comparisons from `>` to `>=`:

```python
def _stall_level_for(elapsed_s: float) -> StallLevel:
    if elapsed_s >= STALL_DEAD_THRESHOLD_S:
        return StallLevel.DEAD
    if elapsed_s >= STALL_THRESHOLD_S:
        return StallLevel.LIKELY
    if elapsed_s >= STALL_SOFT_THRESHOLD_S:
        return StallLevel.SOFT
    return StallLevel.NONE
```

### Behavior table

| Input (`elapsed_s`) | Before fix | After fix |
|---------------------|-----------|-----------|
| `4.999` | `NONE` | `NONE` |
| `5.0` | `NONE` | `SOFT` |
| `5.001` | `SOFT` | `SOFT` |
| `29.999` | `SOFT` | `SOFT` |
| `30.0` | `SOFT` | `LIKELY` |
| `30.001` | `LIKELY` | `LIKELY` |
| `89.999` | `LIKELY` | `LIKELY` |
| `90.0` | `LIKELY` | `DEAD` |

### Tests (1)

- `test_stall_level_boundary_values` — assert `_stall_level_for(4.999) == StallLevel.NONE`; `_stall_level_for(5.0) == StallLevel.SOFT`; `_stall_level_for(30.0) == StallLevel.LIKELY`; `_stall_level_for(90.0) == StallLevel.DEAD`.

---

## Implementation order

1. **STR-13** first — standalone, no dependencies; confirms boundary behaviour before other tests reference stall levels.
2. **STR-8** second — signature-only change; no cross-file dependencies.
3. **STR-12** third — single-file regex constant; no dependencies.
4. **STR-6** last — depends on understanding the predicate path (STR-8 cleanup removes confusion about timer params before touching `_update_microcopy`).

---

## Test file layout

```python
# tests/tui/test_microcopy_chokepoint.py

class TestSTR6MicrocopyChokepoint:     # 2 tests
    ...

class TestSTR8DeadBranch:              # 2 tests
    ...

class TestSTR12TrailingEmojiRE:        # 2 tests
    ...

class TestSTR13StallBoundaries:        # 1 test
    ...

# Total: 7 tests
```

All tests use `types.SimpleNamespace` / direct module imports / targeted mocks. No full app runs required.

---

## 5. Invariant gate

`TestILMCL1` extension in `tests/tui/test_invariants.py`:
- AST-check that `_update_microcopy` in `tool_blocks/_streaming.py` does not contain a bare `self._body.set_microcopy` call without a preceding `should_emit_microcopy` guard.
- AST-check that `streaming_microcopy._microcopy_text` signature contains no `header_has_timer` parameter.

---

## 6. Risks

STR-6: the inlined gate is functionally equivalent to the chokepoint predicate today. The migration consolidates ownership but does not change runtime behaviour. No smoke-test risk expected.

STR-13: boundary-value change at exactly 5.0 s, 30.0 s, 90.0 s. These are floating-point timings driven by `time.monotonic()`; hitting an exact boundary in production is extremely unlikely. Test-only impact.

---

## 7. Acceptance

- All 7 tests pass.
- ILMCL-1 extended gate passes.
- No regressions in `test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`, `test_invariants.py`.
