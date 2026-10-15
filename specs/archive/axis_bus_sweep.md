# Axis Bus Sweep Spec

**Status:** IMPLEMENTED (commit 9786046ad, 2026-04-27)
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** convergence-plan Step 3A. Audit findings H2 (KIND override doesn't clear streaming hint), M14 (`is_error` double-write after state transition).
**Test file:** `tests/tui/test_axis_bus_sweep.py`
**Estimated tests:** 9

> **Note on `user_kind_override`.** This field is *not* in `AxisName` (`services/tools.py:116` enumerates only `state | kind | density | streaming_kind_hint`). It is mutated by direct assignment (`view.user_kind_override = kind` at `tool_panel/_actions.py:1064` and `:1188`), never via `set_axis()`. AB-1 therefore has no override-axis watcher branch; instead, the writer sites explicitly clear the hint via `set_axis(view, "streaming_kind_hint", None)` *before* the direct assignment, and the existing `streaming_kind_hint` watcher branch picks up the clear and refreshes. Adding `user_kind_override` to `AxisName` is **out of scope** (see Out of scope §).

---

## Summary

Two remaining axis-bus discipline violations after the IL gates landed. The IL-1 gate already retired H1 (sibling-private cross-reads) by introducing the `has_partial_visible_lines()` composer-public escape. The IL-7 gate retired M20 (set_axis ordering) by asserting the in-function line ordering. What's left:

1. **H2** — `ToolHeader._on_axis_change` clears `streaming_kind_hint` on state transitions but not on KIND-axis changes. When the user presses `t` during STREAMING to override KIND, the hint icon and `~<kind>` chip linger, conflicting with the user's new icon. Concept §user authority on KIND: user wins; existing classifier-driven hint must yield.
2. **M14** — `services/tools.py::_terminalize_tool_view:825` writes `view.is_error = is_error` *after* `_set_view_state(view, terminal_state)` returns. Comment claims "double-write kept from original for safety" but the contract (R3-AXIS-03) is that all view mutations must be stable *before* the state write so the first axis watcher sees final values. The pre-state write at line 802 is correct; the post-state write is the violation and must be deleted.

This spec is small (9 tests) because the IL gates absorbed most of the originally-scoped axis-bus work during their implementation. The remaining sweep is targeted: one watcher branch added, one redundant write deleted.

---

## AB-1 — Streaming KIND hint clears on KIND-axis change

### Problem

`hermes_cli/tui/tool_blocks/_header.py:199-218`:

```python
def _on_axis_change(self, view, axis, old, new) -> None:
    if axis == "streaming_kind_hint":
        self._streaming_kind_hint = new
        if self.is_attached:
            self.refresh()
        return
    if axis == "state":
        # SK-2 defensive clear on terminal/resolving states
        ...
    # NO BRANCH FOR axis == "kind" OR axis == "user_kind_override"
```

When the user presses `t` mid-stream:
- `force_renderer()` (`tool_panel/_actions.py:1049`) directly assigns `view.user_kind_override = kind` at line 1064. There is no axis dispatch.
- The classifier-driven hint set during the sniff window (`services/tools.py:1342` via `set_axis(view, "streaming_kind_hint", hint)`) is now stale: `pick_renderer` will resolve to the user's override but the header still shows `~<kind>` + classifier-suggested icon next to the user's new icon — visible conflict.
- Symmetric problem when the classifier later writes `set_axis(view, "kind", result)` (`services/tools.py:1523`): the hint is the pre-classification guess; once `kind` arrives, the hint is also stale.

Concept §user authority on KIND: "When classification disagrees with the user, the user wins." The streaming hint is classifier-driven; on user override or classifier resolution it must yield.

### Fix

**Two-site fix; no change to `AxisName`.**

**(a) Header watcher — react to the `kind` axis.** Add a branch in `_on_axis_change`:

```python
if axis == "kind":
    # SLR-3 + user-authority-on-KIND: classifier resolution invalidates the
    # pre-classification hint. Mirror the SK-2 state-side clear pattern.
    if self._streaming_kind_hint is not None:
        self._streaming_kind_hint = None
        if self.is_attached:
            self.refresh()
    return
```

Branch placement: after the `streaming_kind_hint` branch and before the `state` branch. Order matters because all three branches early-return.

**(b) Writer side — clear hint on user override.** Because `user_kind_override` is mutated by direct assignment (not `set_axis`), the *writer* must publish the hint clear explicitly. Update both override-write sites in `tool_panel/_actions.py`:

```python
# _actions.py:1064 (force_renderer, set override)
from hermes_cli.tui.services.tools import set_axis
if view.streaming_kind_hint is not None:
    set_axis(view, "streaming_kind_hint", None)
view.user_kind_override = kind
```

```python
# _actions.py:1188 (revert path, e.g. action_clear_kind_override)
if view.streaming_kind_hint is not None:
    set_axis(view, "streaming_kind_hint", None)
view.user_kind_override = None
```

Both writes must happen *before* the direct assignment so the existing `_on_axis_change("streaming_kind_hint", ...)` branch echoes the clear and refreshes the header before any subsequent re-render driven by `force_renderer`'s body-replace path.

> Why not add `"user_kind_override"` to `AxisName`? That would be a v3.7-class concept change (new published axis, new watcher contract, broader audit). This sweep follows the existing direct-assignment pattern; see Out of scope §.

### Behavior table

| Trigger | Old behavior | New behavior |
|---------|-------------|--------------|
| `set_axis(view, "kind", new_kind)` while streaming | hint persists, conflicts with classifier icon | hint cleared, header refreshed |
| `force_renderer("log")` (user presses `t`) while streaming | hint persists; conflict with override icon | writer clears hint via `set_axis`; existing `streaming_kind_hint` branch refreshes; then direct override assignment proceeds |
| `force_renderer(None)` (revert via `T`) | hint persists if STREAMING | writer clears hint; classifier may re-emit a new hint later via the existing sniff path; that's correct |
| `set_axis(view, "state", COMPLETING)` | hint cleared (existing SK-2) | unchanged |
| `set_axis(view, "streaming_kind_hint", "json")` | hint mirrored, refresh | unchanged |

### Tests (5)

- `test_kind_axis_change_clears_streaming_hint` — header has hint set, `_on_axis_change("kind", ...)` fires; hint becomes None, refresh called.
- `test_kind_axis_when_no_hint_present_no_op` — header has hint=None, `_on_axis_change("kind", ...)` fires; no refresh attempted (early return without action).
- `test_kind_axis_change_with_unmounted_header_does_not_refresh` — `is_attached=False`; assignment happens, refresh not called.
- `test_force_renderer_clears_hint_before_override_write` — call `force_renderer("log")` on a panel whose view has `streaming_kind_hint="text"`; assert (via call-order spy or `set_axis` patch) that `set_axis(view, "streaming_kind_hint", None)` is invoked *before* `view.user_kind_override` is mutated to `"log"`.
- `test_force_renderer_revert_clears_hint` — call `force_renderer(None)` on a panel with hint set; assert the hint is cleared via `set_axis` (covers `_actions.py:1188` revert site) before `view.user_kind_override` becomes `None`.

---

## AB-2 — Delete `view.is_error` post-state-write

### Problem

`hermes_cli/tui/services/tools.py:824-825`:

```python
self._set_view_state(view, terminal_state)
view.is_error = is_error  # double-write kept from original for safety
```

Line 802 already wrote `view.is_error = is_error` before the state write, which is the correct R3-AXIS-03 ordering. Line 825 is a stray re-write executed after watchers have already fired on the state transition. Two failure modes:

1. **CSS class race.** A subscriber observing the state transition reads `view.is_error` at line 824's watcher dispatch. If the subscriber runs synchronously and re-reads `is_error` later (e.g., in a layout pass), the value is stable. If asynchronously, the post-write at 825 races with subscriber-side reads.
2. **Contract violation.** R3-AXIS-03 documents view mutations as stable before `set_axis`. Future subscribers will be written assuming this; any tolerance for the second write degrades the invariant.

The "safety" comment is unsubstantiated — the pre-state write covers all subscribers; the post-state write covers no one new.

### Fix

Delete line 825. Update the comment block at 798-800 to remove the claim that there's a follow-up write:

```python
# Step 9: write terminal state via axis bus (fires watchers + PlanSyncBroker).
# Mirror is_error and dur_ms onto view BEFORE the state write so the broker
# reads the final values when dispatching mark_plan_done/cancelled (R3-AXIS-03).
if view is not None:
    view.is_error = is_error
    if dur_ms is not None:
        view.dur_ms = dur_ms
    # (P-5 + ER-1 mirroring as today)
    ...
    self._set_view_state(view, terminal_state)
    # NOTE: no post-state mutations on `view`. Subscribers must see final
    # values on first watcher notification (R3-AXIS-03).
```

The pre-state write block stays unchanged. Only line 825 + the trailing comment removed.

### Tests (3)

- `test_terminalize_writes_is_error_before_state` — observe `view.is_error` at the moment a state-axis watcher fires; assert it equals the final terminal value.
- `test_terminalize_no_post_state_writes` — AST inspection of `_terminalize_tool_view` source body: zero attribute writes to `view.*` after the `_set_view_state` call. (Mechanical, repeatable, also acts as regression test.)
- `test_double_write_meta_inverse_caught` — synthetic source with a post-state write fails the AST check. (Sanity that the AST walker actually flags violations.)

---

## AB-3 — Sweep companion test

### Problem

H2 and M14 are two examples of a class: "axis state mutated outside the documented choke-point" or "axis-bus subscriber doesn't react to all relevant axes." A future PR could regress similarly without IL gates catching it (IL gates focus on lint shapes; AB issues are *semantic* — they touch correct axes but at wrong times).

### Fix

One sweep test that enumerates every `add_axis_watcher` caller and asserts each registered watcher has a branch for every axis name in `AxisName`, or carries an explicit opt-out annotation.

**Current scope.** Only one production watcher exists today: `ToolHeader._on_axis_change`, registered via `attach_stream_axis_watcher` (called from `services/tools.py:1317` `_register_header_hint_watcher`). The test below works correctly with N=1 watcher; it is forward-looking infrastructure that catches regressions when future specs add new watchers.

### Tests (1)

- `test_axis_watchers_handle_all_view_axes` — at import time, walk `hermes_cli/tui/` source for `add_axis_watcher(...)` call sites and resolve the watcher callable's source; AST-walk each watcher body and assert it has an `axis == "<name>"` (or `axis in (...)`) branch for every name in `AxisName` (`state`, `kind`, `density`, `streaming_kind_hint`). Watchers may explicitly opt out of an axis with a `# AB-3: <axis> not relevant: <reason>` comment on the function body. Test must assert that **at least one** watcher was discovered (guards against a "found nothing, vacuously passed" failure mode).

This is intentionally a structural test, not a behavioral one — behavioral coverage of every (watcher, axis) pair is combinatorial. The test enforces "every watcher accounts for every axis in `AxisName`" and lets the comment annotation declare intent. The axis list is derived from `AxisName` itself (via `typing.get_args`) so adding a new axis automatically extends coverage requirements without spec churn.

---

## Implementation order

1. **AB-2 first.** Pure deletion; smallest diff; lowest risk. Land alone so any test fallout is isolated.
2. **AB-1 second.** Two-site change (header watcher + writer side); tests touch both. The hint-clear writer-side call may surface a small refactor opportunity; absorb it locally rather than splitting into another spec.
3. **AB-3 last.** The sweep test will likely flag at least one missing branch beyond AB-1; address each as a one-line annotation or branch addition. Do not bundle those addressing edits into AB-1 — they should land under AB-3 with explicit rationale per watcher.

---

## Test file layout

```python
# tests/tui/test_axis_bus_sweep.py
"""AB-1..AB-3 — axis bus sweep follow-up to IL gates (Step 3A)."""

class TestAB1KindAxisClearsStreamingHint:    # 5 tests
class TestAB2NoPostStateWrites:              # 3 tests
class TestAB3WatcherCoversAllAxes:           # 1 test
# Total: 9 tests
```

All tests use `types.SimpleNamespace` view fakes + `unittest.mock.MagicMock(spec=ToolHeader)` for header. AB-2 + AB-3 use Python `ast` module on the source files. Target run-time: <1 second total. No `App.run_test()`, no widget mounts.

---

## Out of scope

- **Adding a new axis.** Concept doc is frozen v3.6 (commit a7ec8e51d). New axes — including promoting `user_kind_override` from direct-assignment to a published axis — wait for v3.7. AB-1 deliberately works around the direct-assignment pattern via writer-side `set_axis(streaming_kind_hint, None)` calls instead of changing `AxisName`.
- **Refactoring `_on_axis_change` into per-axis handler dispatch.** Tempting but premature; the if-chain is 4 branches deep. Revisit if AB-3's sweep test ever lists 7+ branches.
- **Lock coverage on view-state reads.** That's Step 3B (`tools_lifecycle_hygiene.md`); concurrency tests need infrastructure beyond this spec.
- **PlanSyncBroker tick atomicity.** Same — Step 3B.

---

## Acceptance

This spec is IMPLEMENTED when:

1. `tests/tui/test_axis_bus_sweep.py` exists with 9 tests passing.
2. `tests/tui/test_invariants.py` (IL gates) still 25/25 green.
3. AB-1 fix verified: pressing `t` during a STREAMING block clears hint immediately (manual smoke test, one keystroke).
4. AB-2 fix verified: `_terminalize_tool_view` source has zero `view.*` mutations after `_set_view_state` (asserted by AB-2 test).
5. Spec header → `Status: IMPLEMENTED` with merge commit reference.
6. Memory entry under "Axis Bus Sweep" with file pointer + commit + summary of the 9 tests.
7. tui-development skill changelog entry capturing the AB-3 watcher-coverage convention (`# AB-3: <axis> not relevant: <reason>` annotation).
