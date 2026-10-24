# Tool panels — Width floor resolver spec (WFR)

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15 (split from `2026-10-13-web-markdown-acceptance-gap-spec.md`, WG-1 Fix steps 1-8)
**Branch base:** `feat/textual-migration`
**Addresses:** WFR-1; completion plan A3 (resolver part)
**Test file:** `tests/tui/test_density_resolver.py` (4 tests), `tests/tui/test_transcript_replay.py` (1 test), `tests/tui/test_output_panel.py` (1 test)
**Estimated tests:** 6
**Used by:** `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1, panel presentation)
**Recommended profile:** H. The "Recommended implementation order and model guidance" section of `specs/tool-placement-completion-plan.md` (order 7) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: these steps went through WG passes 1-5 inside WG-1. Split out on
2026-10-15 with the user's permission, so the deterministic resolver part can
converge apart from panel presentation. Pass 1 (2026-10-15) found 1 HIGH,
12 MEDIUM, 4 LOW; all applied; none rejected.

---

## Summary

Make the layout resolver decide the width floors that `docs/concept.md`
"Minimum viable width" requires, and report them as a presentation surface.
WG-1 applies the surface to panels. This spec changes the resolver, the
inputs of two of its four callers (`OutputPanel._resolve_pass` and archive
replay), and the renderer swap's decision source; it changes no panel
widget. The completion resolve and `action_toggle_collapse` keep their
inputs and rely on stored geometry (Fix step 3).

## Scope and contract owners

- `docs/concept.md:416`, "Minimum viable width," owns the floor contract,
  including "short-circuit the resolver entirely."
- `hermes_cli/tui/tool_panel/layout_resolver.py:61-62`, `THRESHOLDS`, owns
  `MIN_BLOCK_COLS` and `MIN_VIEWPORT_COLS`. Tests import these values.
- `docs/renderers-concept.md:175`, "Swap semantics," owns renderer
  replacement. Fix step 6 changes where the swap reads its decision; the user
  approved the matching doc edit on 2026-10-15 (Implementation order step 2).

### Flagged drift (comments corrected during implementation)

The inline comments at `layout_resolver.py:61-62` swap the two floor effects
relative to `docs/concept.md:416`: the code comment says the block floor gives
a placeholder and the viewport floor degrades. The concept says the opposite.
This spec follows the concept. The implementation corrects these comments;
no behavior depends on them.

## WFR-1 — The resolver ignores the width floors

### Problem

`ToolBlockLayoutResolver.resolve_full`, at `layout_resolver.py:396`, computes
density without checking either floor. `resolve`, at line 374, notifies only
when tier or reason changes, and stores `_last_decision` only then.
`LayoutInputs`, at line 261, has block width (`width: int = 0`, line 274) but
no viewport column count.

Four callers resolve layout, with different geometry:

| Caller | Block width | Viewport |
| --- | --- | --- |
| `OutputPanel._resolve_pass` (`widgets/output_panel.py:725`) | measured `block.size.width` (lines 753–754) | none |
| `ToolPanel` completion resolve (`tool_panel/_completion.py:607–622`) | none | none |
| `action_toggle_collapse` (`tool_panel/_actions.py:195–212`) | `self.size.width` | none |
| Archive replay (`transcript/replay.py:427–438`) | `self.app.size.width` | none |

`_swap_renderer_impl` passes `self._resolver._last_decision` to the renderer
build (`tool_panel/_completion.py:327`). The web renderers read `clamp_rows`
from it (`body_renderers/web_search.py:198`, `body_renderers/web_extract.py:179`).


### Fix

The resolver is the single owner of width-floor decisions. A floor is a
presentation surface over the last normal decision; it is not a density tier.

1. **Inputs.** Add `viewport_cols: int | None = None` and
   `floors_enabled: bool = True` to `LayoutInputs`. A viewport of `None` or
   0, and a block width of 0, mean "unknown." Consumers of `floors_enabled`:
   archive replay (Fix step 7) and WG-1 Fix step 12 (`ChildPanel` resolves).
2. **Decision.** Add `surface: Literal["normal", "degenerate",
   "viewport_placeholder"]` to `LayoutDecision`, default `"normal"`. Define
   this vocabulary only in `layout_resolver.py`.
3. **Known geometry.** The resolver stores `_known_block_cols` and
   `_known_viewport_cols`. On each `resolve_full`, a known input value
   replaces the stored value; an unknown input value keeps it. The floor test
   uses the stored values. The tier computation keeps using the raw inputs,
   exactly as today.
4. **Short circuit.** In `resolve_full`, when `floors_enabled` is True,
   check the stored viewport before the stored block width. Read both floors
   from `THRESHOLDS`. If a floor applies, return before `_compute_tier` with
   the tier and reason of `_last_normal_decision` (Fix step 6), or DEFAULT
   and `"initial"` when it is `None`, the matching `surface`,
   `footer_visible=False`,
   `clamp_rows=0`, and `width` set to the stored block width (0 when it is
   unknown). This follows the concept's "short-circuit the resolver
   entirely." When no floor applies, compute the decision as today with
   `surface="normal"`.
5. **Notification.** In `resolve`, keep the existing first-resolve rule and
   add surface: on the first resolve, notify when the tier moved from DEFAULT
   or the surface is not `"normal"`. Later, notify when tier, reason, or
   surface changes. Width alone does not notify. As today, `resolve` stores
   `_last_decision` and `_tier` only when it notifies, and stores them before
   calling listeners. The existing test
   `test_listener_does_not_fire_when_tier_unchanged`
   (`tests/tui/test_density_resolver.py:198–208`) stays valid unchanged.
6. **Last normal decision.** `resolve_full` stores `_last_normal_decision`
   on every call, notified or not: the result, when its surface is
   `"normal"`. In `_swap_renderer_impl` (`_completion.py:327`), if
   `_last_decision` has a surface other than `"normal"`, use
   `_last_normal_decision`; if that is `None`, use the existing synthesized
   pre-resolve decision. A floor decision never reaches a renderer build.
7. **Replay exemption.** `transcript/replay.py:427–438` reads only `.tier` and
   creates a fresh resolver per view. Pass `floors_enabled=False` there.
8. **Viewport supply.** In `OutputPanel._resolve_pass`, pass
   `self.app.screen.size.width` as `viewport_cols`; pass `None` when reading
   it raises `AttributeError` (the screen is not mounted, as
   `output_panel.py:713-719` already handles) or `textual.app.ScreenStackError`. Keep block width separate. Keep the existing bounded
   pressure passes and scroll-anchor logic.

### Behavior table (owner of the input → surface mapping)

"Viewport" and "block" mean the stored known values from Fix step 3. The
symbolic boundaries refer to `THRESHOLDS`. WG-1 owns what each surface looks
like on a panel.

| Row | Viewport columns | Block columns | `surface` |
| --- | --- | --- | --- |
| R1 | Below `MIN_VIEWPORT_COLS` | Any known positive width | `"viewport_placeholder"` |
| R2 | Below `MIN_VIEWPORT_COLS` | Unknown | `"viewport_placeholder"` |
| R3 | At least `MIN_VIEWPORT_COLS` | Below `MIN_BLOCK_COLS`, positive | `"degenerate"` |
| R4 | At least `MIN_VIEWPORT_COLS` | At least `MIN_BLOCK_COLS` | `"normal"` |
| R5 | At least `MIN_VIEWPORT_COLS` | Unknown | `"normal"` |
| R6 | Unknown | Below `MIN_BLOCK_COLS`, positive | `"degenerate"` |
| R7 | Unknown | At least `MIN_BLOCK_COLS` | `"normal"` |
| R8 | Unknown | Unknown | `"normal"` (today's computation; WG-1 Fix step 9 owns the later resolve) |
| R9 | Any, `floors_enabled=False` | Any | `"normal"` (archive replay) |

### Acceptance criteria

- Precondition: a fresh `ToolBlockLayoutResolver`. Action: call
  `resolve_full` and `resolve` with inputs for rows R1-R8 (built from
  imported thresholds), and with the call sequences named in the
  `test_floor_short_circuit_preserves_density_for_resize_recovery` bullet.
  Result: each `LayoutDecision` has the row's `surface`; floors have
  `footer_visible=False`, `clamp_rows=0`, the tier and reason from Fix step
  4, and the stored block width as `width`; listeners fire as Fix step 5
  states; `_last_normal_decision` follows Fix step 6. Failure: any field or
  notification differs. Verification: unit tests in `TestDRWidthFloors`;
  evidence is the pytest output recorded in the implementation report.
- Precondition: a collapsed archive replay view (which computes TRACE).
  Action: replay at an app width below `MIN_BLOCK_COLS`, with
  `ToolBlockLayoutResolver.resolve_full` wrapped by a spy. Result: tier
  TRACE, and the spied `LayoutInputs` has `floors_enabled=False`. Failure: a
  different tier, or `floors_enabled=True` (the condition that fails on
  pre-fix code, where the field does not exist). Verification:
  `test_replay_density_ignores_width_floors`; pytest output.
- Precondition: a panel whose last decision is a floor, in two variants:
  `_last_normal_decision` set, and `_last_normal_decision` `None`. Action:
  `_swap_renderer` (the public wrapper the existing threading tests call,
  `tests/tui/test_decision_threading.py:133`). Result: the renderer build
  receives `_last_normal_decision` in the first variant and the existing
  synthesized pre-resolve decision in the second; never the floor decision.
  Failure: a floor decision (`clamp_rows=0`) reaches the build.
  Verification: `test_floor_short_circuit_preserves_density_for_resize_recovery`;
  pytest output.
- Precondition: an `OutputPanel` with one mounted panel, in two variants:
  mounted screen, and `self.app.screen` raising `AttributeError`. Action:
  `_resolve_pass`. Result: the panel's resolver receives `viewport_cols`
  equal to the screen width, or `None`. Failure: any other value.
  Verification: `test_resolve_pass_supplies_viewport_columns`; pytest
  output.

### Tests (6)

- `tests/tui/test_density_resolver.py`, new class `TestDRWidthFloors` (the
  file uses `TestDR*` classes) (4):
  - `test_width_floors_override_density_to_keep_narrow_panels_readable` —
    rows R1-R8, viewport precedence, suppressed footer, and the floor
    decision's `width`. Why: the floor contract is the only legitimate way
    for content to disappear.
  - `test_floor_short_circuit_preserves_density_for_resize_recovery` —
    `_compute_tier` is bypassed for focused, error, and user-override
    inputs; these call sequences hold: (1) a wide resolve, then a resolve
    without width or viewport (the completion caller), then a narrow
    resolve: the floor keeps the wide decision's tier and reason; (2) a
    wide user-override TRACE `resolve_full`, then a narrow `resolve_full`:
    the floor has TRACE and `"user"`; (3) a first call that is already a
    floor: DEFAULT and `"initial"`. Also the third criterion. Why: a narrow
    moment must not lose the tier or build an empty body.
  - `test_surface_changes_notify_panels_without_a_density_change` — first
    notification for a floor surface, both floor transitions, restoration at
    the same tier, and `_last_normal_decision` updates on unnotified calls.
    Why: panels learn about floors only through notification.
  - `test_identical_layout_decisions_do_not_repeat_panel_work` — no second
    callback for unchanged inputs or a width-only change; a surface change
    reaches subscribers. Why: repeated notifications cost panel rebuilds.
- `tests/tui/test_transcript_replay.py` (1, module-level):
  - `test_replay_density_ignores_width_floors` — the second criterion. Why:
    without the exemption the short circuit would replace the replay tier.
- `tests/tui/test_output_panel.py` (1, module-level, as that file uses):
  - `test_resolve_pass_supplies_viewport_columns` — the fourth criterion.
    Why: without it the viewport floor never fires in production.

## Implementation order

1. Implement WFR-1 before WG-1; WG-1 consumes `surface`.
2. Update `docs/renderers-concept.md` "Swap semantics" in the same change as
   Fix step 6 (user-approved 2026-10-15): the swap reads the last normal
   decision when the last decision is a floor.

## Verification procedure

1. Baseline before change, through `scripts/run_tests.sh`, of these files
   under `tests/tui/`: `test_density_resolver.py`, `test_decision_threading.py`,
   `test_tool_panel.py`,
   `test_layout_resolver_pressure.py`, `test_transcript_replay.py`,
   `test_resize_output_panel.py`, `test_output_panel.py`, and
   `test_invariants.py`.
2. Run the 6 new tests with the single-test syntax.
3. Run the step-1 files again; no new failure is allowed.

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. A change to `surface`, to Fix step 1 (`floors_enabled`,
which WG-1 Fix step 12 also uses), or to Fix steps 3-6 returns WG-1 to
`DRAFT`. Implementation requires explicit user instruction.

## Test file layout

```python
# tests/tui/test_density_resolver.py   — class TestDRWidthFloors, 4 tests (WFR-1)
# tests/tui/test_transcript_replay.py  — 1 module-level test (WFR-1)
# tests/tui/test_output_panel.py       — 1 module-level test (WFR-1)
# Total: 6 tests
```
