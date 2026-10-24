# Tool Block — Axis Bus Completion Spec

**Status:** APPROVED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool block axis audit L2, L4 (L7 split out to spec0)
**Test file:** `tests/tui/test_axis_bus_completion.py`
**Estimated tests:** 10

---

## Summary

Concept consolidation #3 ("per-block axis bus") is half-implemented:

- **DENSITY** mirrors to view-state via `set_axis(view, "density", tier)`.
- **KIND** mirrors only the classifier verdict (`set_axis(view, "kind", result)` at `services/tools.py:1338`); when the user forces a renderer via `t`, `force_renderer` writes `view.user_kind_override = kind` but does not update `view.kind`. So a "subscriber-of-the-bus" reading `view.kind` (e.g. spec1's `_collect_density_inputs` populating `DensityInputs.kind` for HERO eligibility) sees the classifier verdict regardless of override.
- Renderer `accepts(phase, density)` declares a density argument that no concrete renderer filters on. spec1 DT-3 adds the first three filters (Diff/Table/Search decline COMPACT) using full method overrides; the pattern is repetitive.

This spec finishes the bus by:

- **AB-A** — mirror the user-forced KIND to `view.kind` so all downstream consumers see the *effective* kind, and protect a user override from being clobbered by a late classifier write.
- **AB-B** — add a declarative `DECLINES_DENSITY` class attribute on `BodyRenderer` consulted *before* the existing phase check, and add COMPACT declines to `JsonRenderer` and `LogRenderer`.

Original spec6 also covered an `except` tuple cleanup (AB-C); that is now spec0 and ships first as a zero-risk warmup. This spec is the **last** PR in the 7-spec sequence (spec0 warmup + spec1–spec6) and depends on spec1 + spec4 — see Dependencies.

---

## Dependencies on other audit specs

This spec must land **after**:

- **spec1 DT-1** — adds the HERO clause that reads `inp.kind in _HERO_KINDS`. spec1 line 54 commits the contract: `ToolPanel._collect_density_inputs` reads `view.kind.kind`. AB-A's mirror exists to make that read see the user's override. (If spec1 is amended during its own review loop to read `view.user_kind_override` directly, this spec's AB-A becomes redundant — re-evaluate before merging spec1's changes; the spec0–spec6 sequence is fluid until each lands.)
- **spec1 DT-3** — adds `accepts(phase, density)` overrides on Diff/Table/Search. AB-B keeps those overrides working unchanged and adds two more declines via the new class attribute.
- **spec4 KO-C** — already stamps `_user_forced` on the `ClassificationResult` synthesized inside `force_renderer` (spec4 lines 117-118) and inside `pick_renderer` for the override path (spec4 line 125). AB-A reuses the already-stamped `cls_result` rather than re-stamping it.

If any prerequisite is not yet merged at the time this spec is picked up, **stop and check with the user**. Do not retro-implement the prerequisite inline.

---

## AB-A — Mirror user-forced KIND to `view.kind`

### Problem

In `hermes_cli/tui/tool_panel/_actions.py::ToolPanel.force_renderer` (line 643 on current HEAD):

- Line 658 writes `view.user_kind_override = kind`.
- Lines 669-673 build a `ClassificationResult` (`cls_result`) — when `kind is not None`, freshly synthesized; when `kind is None`, taken from `view.kind` if present, else a TEXT default.
- spec4 KO-C inserts `object.__setattr__(cls_result, "_user_forced", True)` after that synthesis when the kind is non-None.
- Line 686 calls `self._swap_renderer(renderer_cls, payload, cls_result)`. Method ends.

What is missing: nothing writes the synthesized `cls_result` back to `view.kind`. Consumers reading `view.kind` after a forced render still see the classifier verdict (or `None`).

Two complications are non-obvious and must be handled:

1. **`ClassificationResult` is `@dataclass(frozen=True)`** (`hermes_cli/tui/tool_payload.py:25`). The `_user_forced` attribute is set via `object.__setattr__` (KO-C convention), which means it **does not participate in `__eq__` or `__hash__`**. Two results with same `kind`+`confidence`+`metadata` compare equal regardless of `_user_forced` flag value. Naive code that gates writes on `old == value` will silently drop transitions of the user-forced flag.
2. **`set_axis` short-circuits on equality** (`services/tools.py:97-99`: `if old == value: return`). Combined with point 1, a classifier write whose value happens to compare equal to the current `view.kind` will silently fail to update any cache.

The desired contract:

- `view.kind` is the *effective* `ClassificationResult` — what should be rendered.
- `view.user_kind_override` is the *signal* — what the user asked for. Consumers that need to distinguish "classifier said X" from "user said X" branch on `getattr(view.kind, "_user_forced", False)`.
- A late classifier completion **must not** clobber an active user override on `view.kind`.
- Transitions of the `_user_forced` flag (even between otherwise-equal `ClassificationResult` instances) must fire watchers so subscribers react.

### Fix

Three coordinated edits — all KIND-axis policy lives in `set_axis`; `force_renderer` becomes a single `set_axis` call.

**1. Add `_classifier_verdict` field to `ToolCallViewState` (`services/tools.py` near line 60).** `ToolCallViewState` is a plain `@dataclass` (not `slots=True`). `services/tools.py:6` imports `field as _field`; reuse that alias for consistency with the existing fields:

```python
@dataclass
class ToolCallViewState:
    ...
    kind: "ClassificationResult | None" = None
    user_kind_override: "ResultKind | None" = None
    # AB-A: rolling cache of the most recent classifier-origin KIND write,
    # populated by set_axis when value._user_forced is False. Used by
    # force_renderer to restore the classifier verdict when the user cycles
    # override back to None. Lifetime = lifetime of the view state.
    _classifier_verdict: "ClassificationResult | None" = _field(default=None, repr=False, compare=False)
    ...
```

(Naming: keep `_classifier_verdict` despite the rolling-overwrite semantics — name documents *origin* of the cached value, not its mutability. Add a one-line field comment to make the rolling behavior explicit.)

**2. Replace the body of `set_axis` (`services/tools.py:91-105`) with KIND-aware logic.** All AB-A policy is centralized here so `force_renderer` does not need a bypass helper.

The "active override" signal `set_axis` consults is `view.user_kind_override is not None` — set by `force_renderer` *before* it calls `set_axis` (line 658 currently writes `view.user_kind_override = kind`, and the new mirror call comes after that). This lets `set_axis` distinguish a **late classifier write while override is active** (suppress) from a **deliberate restore initiated by `force_renderer(None)`** (allow), because the latter clears `user_kind_override` to `None` *before* calling `set_axis`.

```python
def set_axis(view: "ToolCallViewState", axis: "AxisName", value: Any) -> None:
    """Single mutation entry point that fires watchers.

    AB-A: KIND axis has special semantics because ClassificationResult is a
    frozen dataclass whose __eq__ does not see the _user_forced attribute
    (set via object.__setattr__). The early-return on equality is therefore
    not safe for KIND, and policy decisions about user override vs classifier
    origin must be enforced before any write or watcher dispatch.
    """
    old = getattr(view, axis)

    if axis == "kind":
        old_forced = getattr(old, "_user_forced", False)
        new_forced = getattr(value, "_user_forced", False)
        override_active = view.user_kind_override is not None

        # AB-A invariant 1: every classifier-origin KIND write updates the
        # cache, even when invariant 2 prevents the value from reaching
        # view.kind. Idempotent on equal values; costs one ref-store.
        if value is not None and not new_forced:
            view._classifier_verdict = value

        # AB-A invariant 2: while a user override is active, classifier-origin
        # writes do not overwrite view.kind. The cache update above still
        # fired so a later override-clear can restore the latest verdict.
        # Distinguishes "late classifier write" (override_active=True) from
        # "force_renderer(None) deliberate restore" (force_renderer clears
        # user_kind_override BEFORE calling set_axis, so override_active=False
        # here). When the deliberate-restore path runs, it falls through.
        if override_active and not new_forced:
            return

        # AB-A invariant 3: transitions of _user_forced must fire watchers
        # even when the underlying ClassificationResult compares equal.
        if old == value and old_forced == new_forced:
            return
    else:
        # Non-KIND axes: original semantics.
        if old == value:
            return

    setattr(view, axis, value)
    for w in list(view._watchers):
        try:
            w(view, axis, old, value)
        except Exception:
            logger.exception("axis watcher failed (axis=%s); continuing", axis)
```

(`logger` is the module-level logger declared at `services/tools.py:20` as `logger = logging.getLogger(__name__)`. The existing `set_axis` already uses this symbol in its watcher except block; the rewrite preserves it. Do not rename to `_log`.)

Rationale for each invariant:

- *Invariant 1* — caches even on equal-valued classifier writes so the cache is always current. Idempotent, costs one ref-store. Fixes the original concern that an `old == value` early-return would skip the cache update.
- *Invariant 2* — gate is `view.user_kind_override is not None`, **not** `old._user_forced`. Reason: `force_renderer(None)` clears `user_kind_override` first and *then* calls `set_axis(view, "kind", cached)`; at that moment `view.kind` still holds the old stamped (`_user_forced=True`) result, so a flag-based gate would block the deliberate restore. The override-active gate correctly allows it. Late classifier writes still trigger because the classifier path runs while `view.user_kind_override` is whatever the user last set.
- *Invariant 3* — handles the edge case where the user forces CODE on a block whose classifier result was also CODE: `old == value` (frozen dataclass eq) but `old_forced != new_forced`. Without this, the write is dropped and the `_user_forced` transition is invisible to watchers. With this, the watcher fires.

The `setattr` and watcher dispatch tail are unchanged. The non-KIND path (`state`, `density`) is also unchanged.

**Ordering contract for `force_renderer`.** Because Invariant 2 reads `view.user_kind_override`, the existing `view.user_kind_override = kind` write (line 658) must execute *before* the new `set_axis` mirror call. The Fix 3 snippet below preserves this ordering.

**Single-writer contract for `view.user_kind_override`.** Invariant 2 is durable only as long as `force_renderer` is the *only* field writer. To audit field writes (and exclude kwarg-style `user_kind_override=...` argument passes, which the simple grep would conflate with assignments), use the dot-prefixed pattern:

```
$ rg -n "\.user_kind_override\s*=" hermes_cli/tui/
hermes_cli/tui/tool_panel/_actions.py:658:                view.user_kind_override = kind
```

On current HEAD this returns exactly one site. The other matches in a naive `rg -n "user_kind_override\s*=" hermes_cli/tui/` (`_actions.py:681` and `tool_panel/_completion.py` if present) are kwarg argument names being passed into `pick_renderer`, not field writes — they are safe.

Document the single-writer contract next to the field declaration in step 1 (alongside the existing KO-1 comment): *"`user_kind_override` may be written only by `ToolPanel.force_renderer`. Any new writer must coordinate with `set_axis` (KIND axis) — see AB-A Invariant 2."* If the dot-prefixed grep ever returns more than one site, that contract has been broken; treat as a regression and raise.

**3. Mirror `cls_result` in `force_renderer`.** Edit `_actions.py::ToolPanel.force_renderer`. The local `view` binding is established at line 656: `view = self._view_state or self._lookup_view_state()`. The existing `view.user_kind_override = kind` write is at line 658. The `cls_result` synthesis is at lines 669-673 (and spec4 KO-C inserts the `_user_forced` stamp inside that block).

Insert the new mirror block:

- **after** the `view.user_kind_override = kind` write at line 658 (Invariant 2 reads `view.user_kind_override`; the override write must be visible by the time `set_axis` runs)
- **after** the `cls_result` synthesis at lines 669-673 and after spec4 KO-C's `_user_forced` stamp on `cls_result`
- **before** the existing `pick_renderer` call at line 678 and the `_swap_renderer` call at line 686 (subscribers observing the kind change during the swap should see a consistent state)

Concretely, the mirror block goes between the existing `cls_result` synthesis and the existing `pick_renderer` call:

```python
# (existing code at lines 669-673 builds cls_result; spec4 KO-C stamps it)

# AB-A: mirror cls_result back to view.kind via set_axis BEFORE the swap.
if view is not None:
    if kind is not None:
        # User override: cls_result already carries _user_forced=True.
        set_axis(view, "kind", cls_result)
    else:
        # Override cleared: restore cached classifier verdict if any.
        # No cache (no classifier ever ran) → leave view.kind alone;
        # the next classifier completion will overwrite via set_axis.
        cached = view._classifier_verdict
        if cached is not None:
            set_axis(view, "kind", cached)

# (existing pick_renderer / _swap_renderer block at lines 678-686 follows unchanged)
```

No `_set_kind_via_axis` helper; no direct `view.kind = …` assignment anywhere in `force_renderer`. All policy is in `set_axis`. The ordering — mirror before swap — guarantees that `_swap_renderer`'s consumers (e.g. spec4 KO-C's "manual override" caption logic) see the effective kind already in place.

`_actions.py:651-654` already imports `ClassificationResult`, `pick_renderer`, etc. inside the method body. Add `from hermes_cli.tui.services.tools import set_axis` to that same local import block; do not add it at module scope (avoids a circular-import risk surface; existing pattern in this method already keeps tools imports local).

### Behavior

| # | Scenario | view.user_kind_override | view.kind (effective) | view._classifier_verdict | watchers fire? (final transition only) |
| - | --- | --- | --- | --- | --- |
| 1 | Classifier completes, no override | `None` | classifier result (e.g. JSON) | classifier result | yes (`old=None → new=JSON`) |
| 2 | User presses `t` → CODE after classifier | `KIND.CODE` | synthesized CODE w/ `_user_forced=True` | classifier result (unchanged) | yes |
| 3 | User cycles back → None after classifier | `None` (cleared by force_renderer before mirror) | restored classifier result | classifier result (unchanged; cache invariant 1 idempotent re-write) | yes |
| 4 | User presses `t` → CODE before classifier | `KIND.CODE` | synthesized CODE w/ `_user_forced=True` | `None` | yes |
| 5 | User cycles back → None before classifier ever ran | `None` | unchanged from prior forced value | `None` | no (`set_axis` not entered; `force_renderer` `cached is not None` guard short-circuits before mirror call) |
| 6 | User forces CODE; classifier later writes JSON | `KIND.CODE` | unchanged forced CODE | JSON (cache updated by invariant 1) | no (suppressed by invariant 2) |
| 7 | User forces CODE; classifier later writes CODE (rare) | `KIND.CODE` | unchanged forced CODE | CODE (cache updated by invariant 1) | no (suppressed by invariant 2) |
| 8 | User forces CODE on a block whose classifier already wrote CODE | `KIND.CODE` | synthesized CODE w/ `_user_forced=True` | classifier CODE (unchanged) | yes (invariant 3 detects flag transition despite eq) |

Row 3 (deliberate restore): `force_renderer(None)` writes `view.user_kind_override = None` at line 658, then this spec's new code reaches `if cached is not None: set_axis(view, "kind", cached)`. Inside `set_axis`: `override_active = False` (just cleared), `new_forced = False` (cached is classifier-origin), so Invariant 2 does **not** fire. Invariant 1 idempotently re-caches `cached` (no-op semantically). Invariant 3 sees `old == value` False (old is the stamped CODE, value is unstamped JSON) → falls through to `setattr` + watcher dispatch.

Row 5 (override-clear with no cache): the cached-None guard inside `force_renderer` short-circuits the new mirror call; the new AB-A code path therefore does not invoke `set_axis` for this scenario. (`set_axis` is still invoked from other paths — e.g. `services/tools.py:1338` for classifier writes — that are unrelated to this row by hypothesis.) `view.kind` retains the last forced value because nothing in this code path wrote to it. No AB-A invariant runs.

Row 6 (late classifier while override active): classifier writes through `set_axis` at `services/tools.py:1338`. At that moment `view.user_kind_override` is still the user's choice (e.g. `KIND.CODE`), so `override_active = True`; `new_forced = False` (classifier verdict). Invariant 2 fires: cache updated by Invariant 1, then `return` — `setattr` skipped, watchers do not fire. `view.kind` retains the user-forced value.

Row 8 (force-equal-to-classifier flag transition): `old == value` True (both CODE results, frozen-dataclass eq blind to `_user_forced`); `old_forced != new_forced`. Invariant 3 sees `old_forced == new_forced` False → falls through to `setattr` + watcher dispatch. Subscribers receive `(old, new)` with `getattr(new, "_user_forced", False) is True`.

### Tests (6)

All in `tests/tui/test_axis_bus_completion.py::TestKindMirror`. Use the real `ToolCallViewState` dataclass (not a fake) so the `_watchers` list and field shape match production. Two of the six tests (`test_set_axis_*` family) exercise `set_axis` directly with no `ToolPanel` involvement and need only the view helper. Three tests (`test_force_renderer_*` family) call `panel.force_renderer(...)` and need a panel harness — see Panel harness recipe below.

```python
def _make_view():
    from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
    return ToolCallViewState(
        tool_call_id="t1", gen_index=0, tool_name="x", label="x", args={},
        state=ToolCallState.DONE, block=None, panel=None,
        parent_tool_call_id=None, category="default", depth=0, start_s=0.0,
    )

def _stamp(cls_result, forced=True):
    object.__setattr__(cls_result, "_user_forced", forced)
    return cls_result
```

**Panel harness recipe.** `ToolPanel.force_renderer` (`_actions.py:643-688`) calls several `self.*` methods and reads several `self.*` slots: `self._view_state` / `self._lookup_view_state()`, `self.copy_content()`, `self._body_line_count()`, `self._tool_name`, `self._category`, `self._tool_args`, `self._swap_renderer(...)`. Most of these are set in `ToolPanel.__init__` and not visible on the class itself, so `MagicMock(spec=ToolPanel)` would raise `AttributeError` on access — use a **plain `MagicMock()`** (no spec) with attributes wired explicitly, and invoke `force_renderer` as an unbound method:

```python
from unittest.mock import MagicMock
from hermes_cli.tui.tool_panel._actions import ToolPanel

def _make_panel(view):
    panel = MagicMock()
    panel._view_state = view
    panel._tool_name = "x"
    panel._category = "default"
    panel._tool_args = {}
    panel.copy_content.return_value = ""
    panel._body_line_count.return_value = 0
    panel._lookup_view_state.return_value = view
    # _swap_renderer is exercised but its side effects (Widget mounting) are
    # irrelevant for KIND-mirror tests — let MagicMock auto-stub it.
    return panel

def _force(panel, kind):
    """Invoke force_renderer as an unbound method against the mock panel."""
    return ToolPanel.force_renderer(panel, kind)
```

Tests then do `_force(panel, ResultKind.CODE)` and assert against `panel._view_state.kind` (the real `ToolCallViewState`). This bypasses the Widget machinery while exercising the full body of `force_renderer` against the real `set_axis` and real view-state. The trade-off: no spec validation, so a typo in an attribute name silently auto-mocks rather than raising. Acceptable for a 3-test harness; flag if the harness grows.

`pick_renderer` is a free function imported locally inside `force_renderer` (line 651) and runs against the real registry — no mocking needed there. The local `set_axis` import added in Fix 3 also runs against the real implementation, which is exactly what these tests want to exercise.

Caveat: `force_renderer`'s top-level `try/except Exception: _log.exception(...)` (line 687-688, where `_log` is `_actions.py`'s module logger at line 11) swallows any failure inside the method. If a test asserts `view.kind` and the harness is missing a code path the method depends on, the swallow can mask the real cause. Mitigation: in test setup, monkeypatch `hermes_cli.tui.tool_panel._actions._log.exception` to call `pytest.fail` (or assert it was not called) so harness mismatches are loud:

```python
@pytest.fixture(autouse=True)
def fail_on_force_renderer_exception(monkeypatch):
    from hermes_cli.tui.tool_panel import _actions
    def _fail(msg, *args, **kwargs):
        pytest.fail(f"force_renderer logged exception: {msg % args}")
    monkeypatch.setattr(_actions._log, "exception", _fail)
```

- `test_force_renderer_mirrors_kind_to_view` — instantiate a ToolPanel against `_make_view()`, call `panel.force_renderer(ResultKind.CODE)` → `view.kind.kind == ResultKind.CODE` and `getattr(view.kind, "_user_forced", False) is True`.
- `test_force_renderer_none_restores_classifier_verdict` — pre-populate `view._classifier_verdict = ClassificationResult(kind=ResultKind.JSON, confidence=0.9)` and `view.kind = _stamp(ClassificationResult(kind=ResultKind.CODE, confidence=1.0))`. (Initial `view.user_kind_override` value is irrelevant — `force_renderer` overwrites it to `None` at line 658 before reaching the mirror call.) Invoke `_force(panel, None)` → `view.kind is view._classifier_verdict` (object identity).
- `test_force_renderer_none_without_cache_leaves_kind_unchanged` — `view._classifier_verdict is None`. Force CODE (sets view.kind to stamped CODE), then force None → `view.kind` is still the stamped CODE result from the first call (no-cache branch leaves it alone; behavior-table row 5).
- `test_set_axis_caches_classifier_verdict` — call `set_axis(view, "kind", ClassificationResult(kind=ResultKind.JSON, confidence=0.8))` → `view._classifier_verdict is view.kind` and watchers fired once with `(None, JSON_result)`.
- `test_set_axis_protects_user_forced_from_late_classifier` — pre-set `view.user_kind_override = ResultKind.CODE` and `view.kind = _stamp(ClassificationResult(kind=ResultKind.CODE, confidence=1.0))`. Register a recorder watcher. Call `set_axis(view, "kind", ClassificationResult(kind=ResultKind.JSON, confidence=0.8))` → `view._classifier_verdict.kind == ResultKind.JSON`, `view.kind.kind == ResultKind.CODE` (unchanged), recorder saw zero calls (invariant 2 suppresses; behavior-table row 6). The `user_kind_override` setup is essential — invariant 2 keys on it; without it, this test would not exercise the suppression path.
- `test_set_axis_fires_on_user_forced_flag_transition` — pre-set `view.kind = ClassificationResult(kind=ResultKind.CODE, confidence=1.0)` (no flag). Set up a recording watcher via `add_axis_watcher(view, recorder)`. Call `set_axis(view, "kind", _stamp(ClassificationResult(kind=ResultKind.CODE, confidence=1.0)))` → recorder saw exactly one call; `getattr(call.new, "_user_forced", False) is True`, `getattr(call.old, "_user_forced", False) is False` (behavior-table row 8).

The fifth and sixth tests pin the protection and flag-transition contracts respectively — without them the invariants are unverified.

---

## AB-B — `DECLINES_DENSITY` short-circuit on `BodyRenderer.accepts`

### Problem

`hermes_cli/tui/body_renderers/base.py:24-33` defines `accepts(phase, density)` whose default body checks only `phase` against `accepted_phases`. spec1 DT-3 adds three subclass overrides of `accepts` that call `super().accepts(phase, density)` and add a `density != COMPACT` guard. JsonRenderer and LogRenderer should also decline COMPACT (one-row collapsed view of structured/log content is misleading), and the per-subclass override pattern is repetitive.

### Fix

**1. Add a `DECLINES_DENSITY` short-circuit to the base `accepts`.** Edit `body_renderers/base.py:24-33`:

```python
class BodyRenderer(ABC):
    kind: ClassVar["ResultKind"]
    supports_streaming: ClassVar[bool] = False

    accepted_phases: ClassVar[frozenset["ToolCallState"]] = frozenset()

    # AB-B: densities at which this renderer is unwilling to render. Empty by
    # default. Subclasses that already override accepts() must call
    # super().accepts(phase, density) for DECLINES_DENSITY to take effect.
    DECLINES_DENSITY: ClassVar[frozenset["DensityTier"]] = frozenset()

    @classmethod
    def accepts(cls, phase: "ToolCallState", density: "DensityTier") -> bool:
        """Return True iff this renderer is willing to render at (phase, density).

        Default policy:
          1. If density in DECLINES_DENSITY → False (short-circuit).
          2. Otherwise, accept any phase in accepted_phases (or {COMPLETING, DONE} if empty).

        Subclasses may extend by setting DECLINES_DENSITY (preferred for "decline
        COMPACT") or by overriding accepts() directly. If you override accepts(),
        call super().accepts() first to preserve DECLINES_DENSITY.
        """
        if density in cls.DECLINES_DENSITY:
            return False
        allowed = cls.accepted_phases or _DEFAULT_ACCEPTED_PHASES
        return phase in allowed
```

Strictly additive: existing `accepted_phases` mechanism preserved verbatim, default phase set ({COMPLETING, DONE}) unchanged, subclasses that override `accepts` directly continue to work *iff they call `super()`*. Confirmed against spec1 DT-3 (sibling spec, line 141: each of Diff/Table/Search overrides invokes `super().accepts(phase, density)` before the density check). If during implementation that contract has changed in spec1, treat it as a blocker — do not ship AB-B until DT-3's overrides chain to `super()`.

`_DEFAULT_ACCEPTED_PHASES` is a new module-level frozenset declared at the top of `body_renderers/base.py` to avoid the per-call import that the previous body did. Add it next to the existing imports:

```python
# At module scope (replacing the per-call `from hermes_cli.tui.services.tools import ToolCallState` inside the old accepts body):
from hermes_cli.tui.services.tools import ToolCallState as _ToolCallState
_DEFAULT_ACCEPTED_PHASES: "frozenset[ToolCallState]" = frozenset(
    {_ToolCallState.COMPLETING, _ToolCallState.DONE}
)
```

If `services/tools.py` cannot be imported at module-scope from `body_renderers/base.py` due to a circular-import chain (verify with a quick import check during implementation; the `TYPE_CHECKING` block at the top of `base.py` suggests the project already considered this), fall back to lazy initialization with a module-level `None` sentinel and a `_get_default_phases()` helper. The lazy fallback is acceptable but is hot-path code, so prefer the eager import if possible.

**2. Add COMPACT declines to JsonRenderer and LogRenderer.** Locate them via two greps (`rg -l "class JsonRenderer" hermes_cli/tui/body_renderers/` and `rg -l "class LogRenderer" hermes_cli/tui/body_renderers/`). On current HEAD they live in (verify):

- `hermes_cli/tui/body_renderers/json.py` — class `JsonRenderer`
- `hermes_cli/tui/body_renderers/log.py` — class `LogRenderer`

In each, add:

```python
DECLINES_DENSITY: ClassVar[frozenset[DensityTier]] = frozenset({DensityTier.COMPACT})
```

Import `ClassVar` and `DensityTier` if not already imported.

**3. Do not migrate the spec1 DT-3 subclasses.** Diff/Table/Search keep their existing `accepts` overrides unchanged. Both mechanisms coexist: `DECLINES_DENSITY` short-circuits first; if absent or non-matching, the subclass override (if any) runs. A future cleanup spec may consolidate DT-3's three overrides onto `DECLINES_DENSITY` after this spec ships and is stable. Out of scope here.

### Behavior

| Renderer | Mechanism | Effect |
| --- | --- | --- |
| DiffRenderer | (unchanged) `accepts` override from spec1 DT-3, calls `super()` | declines COMPACT |
| TableRenderer | (unchanged) `accepts` override from spec1 DT-3, calls `super()` | declines COMPACT |
| SearchRenderer | (unchanged) `accepts` override from spec1 DT-3, calls `super()` | declines COMPACT |
| JsonRenderer | new `DECLINES_DENSITY = {COMPACT}` | declines COMPACT |
| LogRenderer | new `DECLINES_DENSITY = {COMPACT}` | declines COMPACT |
| CodeRenderer | unchanged | accepts all densities |
| ShellOutputRenderer | unchanged | accepts all densities |
| ShellRenderer (`body_renderers/streaming.py`) | unchanged | streaming renderer; `accepted_phases = _STREAMING_PHASES` excludes COMPACT consumers; no change |
| EmptyStateRenderer | unchanged | already minimal |
| FallbackRenderer | unchanged | terminal fallback; must accept everything |

Total: 5 renderers decline COMPACT (3 from DT-3 + 2 from this spec). Fall-through to FallbackRenderer is exercised by spec1 DT-3 tests; AB-B does not change the registry.

### Tests (4)

All in `tests/tui/test_axis_bus_completion.py::TestRendererDensityDecline`.

- `test_json_declines_compact` — `JsonRenderer.accepts(ToolCallState.DONE, DensityTier.COMPACT) is False`.
- `test_log_declines_compact` — `LogRenderer.accepts(ToolCallState.DONE, DensityTier.COMPACT) is False`.
- `test_code_accepts_compact` — `CodeRenderer.accepts(ToolCallState.DONE, DensityTier.COMPACT) is True`. Explicit guard against over-declining.
- `test_declines_density_class_attr_drives_accepts` — define a throwaway `_DummyRenderer(BodyRenderer)` with `accepted_phases = frozenset({ToolCallState.DONE})` and `DECLINES_DENSITY = frozenset({DensityTier.HERO})`. Assert `accepts(DONE, HERO) is False` and `accepts(DONE, COMPACT) is True`. Pure-mechanism test for the base-class short-circuit.

The three existing DT-3 tests (Diff/Table/Search decline COMPACT) live in `test_density_tier_realization.py` and are not duplicated here. Because AB-B does not migrate those subclasses, the DT-3 tests must continue to pass without modification — running them as a regression check is part of the AB-B implementation PR's verification.

---

## Implementation order

Within the single AB commit:

1. **AB-B mechanism first** — add `DECLINES_DENSITY` class attribute and short-circuit on the base class. Add Json + Log declines. Run `test_density_tier_realization.py` as a regression check; all DT-3 tests must pass without modification.
2. **AB-A second** — add `_classifier_verdict` field, replace `set_axis` body with KIND-aware logic, wire `force_renderer`. Run new TestKindMirror tests.

Land both items in a single commit on a worktree branched from `feat/textual-migration`. Recommended commit message: `feat(tui): axis-bus completion (AB-A KIND mirror + AB-B accepts attr)`.

Note: line numbers throughout this spec reflect HEAD as of 2026-04-25 and **will drift** as spec1–spec5 land before this one. Verify every cited line via `rg` at implementation time and pin the surrounding *symbol name* (e.g. `def force_renderer`, `def set_axis`) rather than the line number.

---

## Test file layout

```python
# tests/tui/test_axis_bus_completion.py

class TestKindMirror:                    # 6 tests (AB-A)
    def test_force_renderer_mirrors_kind_to_view(self): ...
    def test_force_renderer_none_restores_classifier_verdict(self): ...
    def test_force_renderer_none_without_cache_leaves_kind_unchanged(self): ...
    def test_set_axis_caches_classifier_verdict(self): ...
    def test_set_axis_protects_user_forced_from_late_classifier(self): ...
    def test_set_axis_fires_on_user_forced_flag_transition(self): ...

class TestRendererDensityDecline:        # 4 tests (AB-B)
    def test_json_declines_compact(self): ...
    def test_log_declines_compact(self): ...
    def test_code_accepts_compact(self): ...
    def test_declines_density_class_attr_drives_accepts(self): ...

# Total: 10 tests
```

---

## Risks & rollback

- **AB-A risk:** medium. Adds three invariants in `set_axis` for the KIND axis. The non-KIND path (`state`, `density`) is unchanged — no regression risk for other axes. Pre-merge audit: `rg -n "user_kind_override" hermes_cli/tui/`. Known readers on current HEAD: `_actions.py:658,681,719`. Any reader that simulates the AB-A contract by branching on `user_kind_override is not None` to pick a kind itself can be simplified to read `view.kind` directly — out of scope here; flag with TODOs in the PR description.
- **`_user_forced` flag fragility:** `object.__setattr__` on `frozen=True` works at runtime but `dataclasses.replace(cls_result, ...)` would strip the flag. Audit: `rg -n "dataclasses.replace.*ClassificationResult\|replace\(.*kind=" hermes_cli/tui/` — at audit time, no such call exists. If one is added later it becomes that author's responsibility to re-stamp; document in the spec4 KO-C trail.
- **AB-B risk:** low. Strictly additive on the base class; the existing `accepts` semantics are preserved when `DECLINES_DENSITY` is empty (default). Only behavior delta: Json + Log decline COMPACT, gated by `pick_renderer` fall-through (already exercised).
- **Rollback:** revert the commit. View-state objects do not persist across runs, so the `_classifier_verdict` field's absence on rollback is invisible to users.
- **Interaction with spec0:** none. spec0 touches `tool_blocks/_header.py`; this spec touches `tool_panel/_actions.py`, `services/tools.py`, and `body_renderers/`.

---

## Out of scope

- Migrating spec1 DT-3's three `accepts` overrides onto `DECLINES_DENSITY`. Belongs in a follow-up cleanup spec.
- Replacing `user_kind_override` readers with `view.kind` reads. Belongs in a follow-up cleanup spec.
- Wider audit of `accepts()` filtering for HERO or TRACE densities. spec1 DT-1 owns HERO eligibility; TRACE is currently identity-passthrough.
- Persisting `_classifier_verdict` across panel re-mounts. View-state lifetime equals tool-call lifetime.
- Surfacing a separate "classifier-verdict-changed" event for subscribers that want to react when the cached verdict updates while a user override is active. If/when a UI wants this (e.g. a notification "classifier now thinks JSON, override active"), introduce a new event channel rather than firing axis watchers from a non-write path.
