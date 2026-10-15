# Tool Calls — Polish Pass Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issues D-2 (axis hotkey conflict — partial; the full fix is in hint-pipeline H-4), D-4 (truncation marker — handled in H-3), D-5 (F1 not pinned at narrow widths — handled in H-3), Y-3 (HERO override silent), Y-4 (TRACE armed-pending invisible), Y-5 (density cycle order opaque), A-2 (stall vs pulse — partial overlap with CL-4), E-2 (action auto-injection contract), E-3 (`is_error` defined three ways), V-3 (chip format split — handled in GV-4)
**Test file:** `tests/tui/test_tool_polish_pass.py`
**Estimated tests:** 26

**Net new issues addressed:** Y-3, Y-4, Y-5, E-2, E-3 (D-2/D-4/D-5/V-3 deferred to their primary specs and cross-referenced for tracking only; A-2 fully handled by CL-4 and not duplicated here).

---

## Summary

The remaining audit findings are individually small but each adds friction. They cluster as a polish pass because none requires architectural change — they're surface-level improvements that the higher-leverage specs leave in place. Bundled here so a single worktree closes them in one commit cycle.

---

## P-1 — HERO override flash explains the reason (Y-3)

### Problem

`tool_panel/_actions.py:79–80`:

```python
if requested_tier == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:
    self._flash_header("hero unavailable", tone="warning")
```

When `LayoutResolver._compute_tier` rejects a HERO request (kind not in `_HERO_KINDS` or body line count outside `[1, 8]`), the user sees `"hero unavailable"` for 1.2s. Pressing again gives the same flash. No reason surfaced. The resolver already computes a `LayoutDecision.reason` (`auto`, `user`, `error_override`, etc.) but not the *eligibility* reason for the rejection.

### Fix

Compute the rejection reason from the inputs and pass it to the flash.

`action_toggle_collapse` builds `DensityInputs` without a `width` argument (defaults to 0). Add `width=self.size.width` to that `DensityInputs(...)` call (and the identical one in `action_density_trace`) so the narrow-terminal branch can fire:

```python
# _actions.py — action_toggle_collapse DensityInputs call (~line 62):
# Add width= to existing call:
inputs = DensityInputs(
    ...,
    parent_clamp=self._parent_clamp_tier,
    width=self.size.width,   # NEW — required for _hero_rejection_reason width check
)
```

Then replace the rejection branch (~line 83):

```python
# _actions.py — replacement for action_toggle_collapse rejection branch (~line 83)

if requested_tier == DensityTier.HERO and self._resolver.tier != DensityTier.HERO:
    msg = self._hero_rejection_reason(inputs)
    self._flash_header(f"hero unavailable — {msg}", tone="warning")

def _hero_rejection_reason(self, inp: "DensityInputs") -> str:
    """Explain why a HERO tier request was downgraded."""
    from hermes_cli.tui.tool_panel.layout_resolver import _HERO_KINDS, _HERO_MAX_LINES
    if inp.kind not in _HERO_KINDS:
        kind_name = inp.kind.value if inp.kind is not None else "unclassified"
        return f"kind {kind_name} not eligible"
    if inp.body_line_count == 0:
        return "no body content"
    if inp.body_line_count > _HERO_MAX_LINES:
        return f"body too long ({inp.body_line_count} > {_HERO_MAX_LINES})"
    if inp.width and inp.width < self._resolver.hero_min_width:
        return f"terminal too narrow ({inp.width} < {self._resolver.hero_min_width})"
    return "ineligible"
```

Same swap in `action_density_trace` (line 113–122) for parity:

```python
elif inputs.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
    self._flash_header("trace pending — block still streaming", tone="warning")
```

(That message is already informative; no change.)

### Tests (5)

- `test_hero_rejected_kind_message`
- `test_hero_rejected_no_body_message`
- `test_hero_rejected_too_long_message`
- `test_hero_rejected_too_narrow_message`
- `test_hero_rejected_unclassified_kind_default`

---

## P-2 — TRACE-armed-pending visible on header (Y-4)

### Problem

`_actions.py:117–118`:

```python
elif inputs.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
    self._flash_header("trace pending — block still streaming", tone="warning")
    # Flags stay set; post-completion resolve will promote to TRACE.
```

The flash fades after 1.2s. The `_user_collapse_override` and `_user_override_tier` flags persist. The user has no visible indicator that TRACE is queued; if they press TRACE again, they get the same flash with no signal that it's already armed.

### Fix

Add a `"trace queued"` chip to the header tail when flags indicate TRACE is pending and phase is still pre-terminal:

```python
# _header.py — _render_v4, after the existing exit chip block (around line 386)

if self._panel is not None and not self._is_complete:
    panel = self._panel
    user_armed_trace = (
        getattr(panel, "_user_collapse_override", False)
        and getattr(panel, "_user_override_tier", None) is not None
        and panel._user_override_tier.value == "trace"
    )
    if user_armed_trace:
        tail_segments.append(("trace_pending", Text(
            "  trace queued",
            style=f"dim italic {self._colors().warning_dim}",
        )))
```

Add `"trace_pending"` to all three drop-order arrays at high priority (it's a state indicator — preserve longer than decorative segments):

```python
# layout_resolver.py

_DROP_ORDER_DEFAULT: list[str] = [
    "chip", "linecount", "duration", "kind", "flash",
    "chevron", "diff", "hero",
    "trace_pending",   # NEW — preserve when armed; dropped only if exit must survive
    "exit",
]

_DROP_ORDER_HERO: list[str] = [
    "chip", "linecount", "duration", "kind", "flash",
    "diff", "chevron",
    "trace_pending",   # NEW
    "exit",
]

_DROP_ORDER_COMPACT: list[str] = [
    "chip", "linecount", "flash", "kind", "diff", "hero",
    "chevron", "duration",
    "trace_pending",   # NEW
    "exit",
]
```

Clear behavior on terminal entry: when `_streaming_phase` flips to False (from CL-3) the chip naturally disappears because the `not self._is_complete` guard fails.

### Tests (3)

- `test_trace_queued_chip_when_armed_streaming`
- `test_trace_queued_chip_absent_when_not_armed`
- `test_trace_queued_chip_clears_on_complete`

---

## P-3 — Density cycle flashes destination tier name (Y-5)

### Problem

`_actions.py:32–41` `_next_tier_in_cycle` returns the next tier silently. The user presses Enter / D and the body changes — but they don't know which tier they're in. The cycle is `DEFAULT → COMPACT → HERO → DEFAULT`, but TRACE is excluded; users have no way to discover this.

### Fix

After the resolver call in `action_toggle_collapse` and `action_density_cycle` (the new H-4 binding), flash the destination:

```python
# _actions.py — action_toggle_collapse, append at end of method (after line 80)

# Flash the resulting tier so the cycle position is visible.
self._flash_header(self._resolver.tier.value, tone="info")
```

(For `action_density_cycle` — defined in hint-pipeline H-4 — this is already part of the spec.)

For consistency, `action_toggle_collapse` and `action_density_cycle` share the same flash format. The rejection-reason flashes from P-1 take precedence (warning tone, not info).

**Dependency note:** `action_density_cycle` is introduced by hint-pipeline spec H-4. P-3's flash for that action cannot land until H-4 merges. `action_toggle_collapse` flash is independent and can land earlier.

### Tests (3)

- `test_action_toggle_collapse_flashes_destination_tier`
- `test_density_cycle_flashes_compact_then_hero_then_default`
- `test_rejection_flash_does_not_combine_with_destination_flash`

---

## P-4 — Auto-injection moves to parse time (E-2)

### Problem

`_footer.py:354–375`:

```python
actions_to_render = list(summary.actions)
if summary.is_error and not any(a.kind == "retry" for a in actions_to_render):
    ...
    actions_to_render.insert(0, _Action(...))

if summary.stderr_tail and not any(a.kind == "copy_err" for a in actions_to_render):
    ...
    actions_to_render.append(_Action(...))
```

`_render_footer` mutates the action list at render time. A caller that constructs `ResultSummaryV4(actions=[...])` and inspects `summary.actions` sees a different list than what the footer renders. Tests asserting len(actions) become inconsistent.

### Fix

`tool_result_parse.py` has 20+ `ResultSummaryV4(...)` construction sites spread across per-category parsers. Patching each is impractical and error-prone. The correct injection point is `services/tools.py` — it has exactly **two** `panel.set_result_summary_v4(summary)` call sites (lines ~500 and ~543, inside `close_streaming_tool_block` and `close_streaming_tool_block_with_diff`). These are the only paths that hand a parsed summary to a panel.

Add a module-level helper in `tool_result_parse.py`. The file currently only has `from dataclasses import dataclass, field` — add a bare `import dataclasses` alongside it (needed for `dataclasses.replace`):

```python
# tool_result_parse.py — add at top-level imports (alongside existing from-dataclasses import):
import dataclasses

# tool_result_parse.py — new top-level helper

def inject_recovery_actions(summary: "ResultSummaryV4") -> "ResultSummaryV4":
    """Ensure retry + copy_err are present on error summaries. Idempotent.

    Call once, at hand-off to the panel (services/tools.py), not at each
    per-category construction site.
    """
    actions = list(summary.actions)
    changed = False
    if summary.is_error and not any(a.kind == "retry" for a in actions):
        actions.insert(0, Action(label="retry", hotkey="r", kind="retry", payload=None))
        changed = True
    if summary.stderr_tail and not any(a.kind == "copy_err" for a in actions):
        actions.append(Action(label="copy err", hotkey="e", kind="copy_err", payload=None))
        changed = True
    if not changed:
        return summary
    return dataclasses.replace(summary, actions=tuple(actions))
```

Then at both `set_result_summary_v4` call sites in `services/tools.py`:

```python
# services/tools.py — both call sites (~lines 500 and 543):
from hermes_cli.tui.tool_result_parse import inject_recovery_actions
panel.set_result_summary_v4(inject_recovery_actions(summary))
```

Then delete the render-time injection in `_footer.py` lines **354–375** (the two `if summary.is_error ...` / `if summary.stderr_tail ...` blocks that build `actions_to_render`). Update `_render_footer` to use `actions_to_render = list(summary.actions)` without mutation.

### Behavior table

| State                        | Before                            | After                              |
|------------------------------|-----------------------------------|------------------------------------|
| `summary.actions = []`, error | render mutates list to `[retry]` | parse injects → `summary.actions == [retry]` |
| `summary.actions = [retry]`  | no double-inject (idempotent)      | no double-inject (idempotent)      |
| no error, no stderr          | actions unchanged                  | actions unchanged                  |

### Tests (5)

- `test_parse_injects_retry_when_error`
- `test_parse_injects_copy_err_when_stderr_tail`
- `test_parse_does_not_double_inject_retry`
- `test_render_footer_no_longer_injects` — patch the parse helper to return a known list; render output matches input list.
- `test_summary_actions_contract_stable` — `len(summary.actions)` matches what footer renders.

---

## P-5 — Single `is_error_for_ui()` helper on ToolCallViewState (E-3)

### Problem

Three definitions:

1. `_actions.py:541–544`:
   ```python
   def _is_error(self) -> bool:
       rs = getattr(self, "_result_summary_v4", None)
       return rs is not None and rs.exit_code not in (None, 0)
   ```
2. `services/tools.py` `ToolCallViewState.is_error` — boolean field set by terminalize.
3. `tool_result_parse.py` `ResultSummaryV4.is_error` — separate field.

They overlap but disagree on edge cases (CANCELLED phase, ERROR phase with exit_code=None).

### Fix

`ToolCallViewState` (a `@dataclass` in `services/tools.py`) has no `result_summary` or `exit_code` field — those live on the panel's `_result_summary_v4`. The view state does carry `is_error: bool` (set at terminalize time) and `state: ToolCallState`.

Add `exit_code: int | None = None` to `ToolCallViewState` and populate it in `_terminalize_tool_view` alongside the existing `is_error` field write:

```python
# services/tools.py — ToolCallViewState dataclass: add field after is_error:
exit_code: int | None = None      # set by _terminalize_tool_view; None until terminal

# services/tools.py — _terminalize_tool_view (or its immediate caller):
# Wherever is_error is written to the view state, also write exit_code:
view.exit_code = summary.exit_code if summary is not None else None
```

Then add the canonical property (no import needed — `ToolCallState` is defined in the same file):

```python
# services/tools.py — extend ToolCallViewState

@property
def is_error_for_ui(self) -> bool:
    """Single source of truth for 'should this block be styled as errored?'

    True when:
      - state == ERROR, OR
      - exit_code is set and non-zero (DONE with non-zero exit)
    False when:
      - state == CANCELLED
      - state in {GENERATED, STARTED, STREAMING, COMPLETING, DONE} with no non-zero exit
    """
    if self.state == ToolCallState.ERROR:
        return True
    if self.state == ToolCallState.CANCELLED:
        return False
    return self.exit_code not in (None, 0)
```

Replace the three call sites:

```python
# _actions.py — _is_error becomes:
def _is_error(self) -> bool:
    vs = self._view_state or self._lookup_view_state()
    return vs.is_error_for_ui if vs is not None else False

# _footer.py — replace summary.is_error with the view state read where the
# panel is in scope; for sites that only have the summary, keep summary.is_error
# (parse-time field, used for action injection in P-4).

# services/tools.py — keep ToolCallViewState.is_error field (set by terminalize)
# but mark it as the legacy parse-level signal; UI code reads is_error_for_ui.
```

### Behavior table

| state      | exit_code | is_error_for_ui |
|------------|-----------|-----------------|
| GENERATED  | None      | False           |
| STARTED    | None      | False           |
| STREAMING  | None      | False           |
| COMPLETING | None      | False           |
| DONE       | 0         | False           |
| DONE       | 1         | True            |
| DONE       | None      | False           |
| ERROR      | any       | True            |
| CANCELLED  | any       | False           |

### Tests (5)

- `test_is_error_for_ui_done_zero`
- `test_is_error_for_ui_done_nonzero`
- `test_is_error_for_ui_error_state`
- `test_is_error_for_ui_cancelled_state`
- `test_is_error_for_ui_streaming_state`

---

## P-6 — Pin F1 cross-spec verification (D-5)

### Problem

The hint-pipeline spec H-3 pins F1 in `_render_hints`. This polish pass adds an additional regression test to ensure F1 survives the *narrowest* width any test exercises.

### Fix

Test-only addition:

```python
def test_f1_present_at_width_30():
    """F1 hint pinned even when budget forces all contextual hints out."""
```

### Tests (1)

- `test_f1_pinned_at_width_30` — width=30; rendered hint plain text contains `"F1"`.

(Cross-references hint-pipeline H-3; included here so polish-pass closes the audit row.)

---

## P-7 — Truncator `+N more` regression test (D-4)

### Problem

The hint-pipeline spec H-3 introduces `+N more`. Polish pass adds a test that asserts the marker is consistent across narrow → wide widths.

### Fix

Test-only:

```python
def test_truncation_marker_count_matches_dropped():
    """Across widths 30..120, +N matches actual dropped contextual hints."""
```

### Tests (1)

- `test_truncation_marker_count_matches_dropped`

---

## P-8 — Density cycle TRACE not in user-cycle (Y-5 documentation)

### Problem

TRACE is intentionally excluded from `_next_tier_in_cycle` (only DEFAULT → COMPACT → HERO). Users discover this only by experiment. Documentation gap.

### Fix

Add a docstring to `_next_tier_in_cycle` explaining the exclusion:

```python
# _actions.py — _next_tier_in_cycle docstring

@staticmethod
def _next_tier_in_cycle(current: "object") -> "object":
    """Advance to the next tier in the user-facing density cycle.

    Cycle: DEFAULT → COMPACT → HERO → DEFAULT.

    TRACE is intentionally excluded — it is a diagnostic tier reachable
    only via `alt+t` (action_density_trace). Adding it to the cycle would
    expose unbounded row counts to users who just want a slightly tighter
    layout. See action_density_trace for the explicit-opt-in path.
    """
    ...
```

Documentation only. No tests beyond a sanity check that the cycle still produces three tiers.

### Tests (1)

- `test_density_cycle_excludes_trace`

---

## P-9 — Cross-spec docstring sweep

### Problem

Several modules reference deleted constructs after sister specs land:

- `_DROP_ORDER` legacy alias in `_header.py:49` becomes redundant after the layout_resolver changes (DF-3 in density spec, ML-1 in mode spec, P-2 in this spec all add new entries — alias drifts further).
- `_select_hint_set` and `_format` are deleted by H-1; any docstring referencing them needs updating.

### Fix

Mechanical grep + delete pass:

```bash
grep -rn '_DROP_ORDER\b\|_select_hint_set\|_format\b' hermes_cli/tui/
```

Update or remove any non-test doc references. Keep the `_DROP_ORDER` alias as a one-release deprecation shim (delete in next worktree).

**Dependency note:** `_select_hint_set` and `_format` are deleted by hint-pipeline H-1. P-9 must land after H-1 merges; run P-9 tests only on H-1's branch or later.

### Tests (2)

- `test_drop_order_alias_still_resolves` — back-compat for one release.
- `test_select_hint_set_removed` — `assert not hasattr(module, "_select_hint_set")` (removing a function causes `AttributeError` on use, not `ImportError` on module load).

---

## Implementation order

1. **P-5** first — `is_error_for_ui` property + `exit_code` field on `ToolCallViewState`. Foundational; other items reference it.
2. **P-4** — `inject_recovery_actions` helper + `services/tools.py` call sites + delete footer injection (lines 354–375).
3. **P-1** — HERO rejection flash + `width=self.size.width` added to both `DensityInputs` calls. User-visible.
4. **P-2** — TRACE-armed chip in `_header.py._render_v4`. Uses `not self._is_complete` gate; coordinate with CL-3 if `_streaming_phase` is preferred post-merge.
5. **P-3** — `action_toggle_collapse` destination flash (independent). `action_density_cycle` flash deferred until hint-pipeline H-4 merges.
6. **P-8** — `_next_tier_in_cycle` docstring. Mechanical.
7. **P-6 / P-7** — verification tests. Requires hint-pipeline H-3 to have landed.
8. **P-9** — cleanup sweep. Requires hint-pipeline H-1 to have landed.

---

## Test file layout

```python
# tests/tui/test_tool_polish_pass.py

class TestHeroRejectionReason:        # P-1, 5 tests
class TestTraceArmedChip:              # P-2, 3 tests
class TestDensityCycleFlash:           # P-3, 3 tests
class TestRecoveryActionAtParseTime:   # P-4, 5 tests
class TestIsErrorForUi:                # P-5, 5 tests
class TestF1Pinned:                    # P-6, 1 test
class TestTruncationMarker:            # P-7, 1 test
class TestDensityCycleExcludesTrace:   # P-8, 1 test
class TestLegacyAliasMigration:        # P-9, 2 tests
# Total: 26 tests
```

---

## Cross-references

- **Hint pipeline spec H-3**: P-6, P-7 verify the truncator and F1 pinning.
- **Hint pipeline spec H-4**: P-3 lands the destination flash on the new `D` binding.
- **Density footer spec DF-3**: P-2 inserts `trace_pending` after the new `_DROP_ORDER_COMPACT`.
- **Recovery contract spec ER-2**: P-2 must not collide with the `stderrwarn` / `remediation` deletions; trace_pending is independent of those names.
- **Mode legibility ML-1**: kind segment is added near `trace_pending` in the drop-order; coordinate position.
- **Canonical liveness CL-3**: P-2 uses `_streaming_phase` once available; before CL-3 lands, fall back to `not self._is_complete`.

---

## Cumulative test count across all seven specs

| Spec                                         | Tests |
|----------------------------------------------|-------|
| 1. Hint pipeline                             | 14    |
| 2. Density footer budget                     | 28    |
| 3. Error recovery contract                   | 18    |
| 4. Canonical liveness                        | 16    |
| 5. Glyph vocabulary                          | 12    |
| 6. Mode legibility                           | 18    |
| 7. Polish pass (this spec)                   | 26    |
| **Total**                                    | **132** |

All specs target `feat/textual-migration`. Each is a separate worktree per project rule (feedback_worktree_workflow).
