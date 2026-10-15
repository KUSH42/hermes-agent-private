# Tool Panel — R3-AFFORDANCE: User KIND Override Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit Round 3 § 8 (Cat. 10 Affordance gap); `docs/concept.md` line 79 ("a user override on the resolved KIND … `r` to cycle renderer on a focused block")
**Test file:** `tests/tui/test_kind_override.py` (new) + edits to existing `test_context_menu_v3.py`, `test_hover_peek.py`, `test_renderer_registry_context.py`
**Estimated tests:** 17 new + 11 migrated assertions + 1 stub-field deletion + 1 stub-field addition + 7 `_fake_pick` signature widenings (20 churn sites in 3 existing files)

---

## Summary

Add a user-controlled override on the resolved KIND axis of a tool block.
`docs/concept.md` (line 79, "What this frame buys" §3) frames every block as
`(PHASE × KIND × DENSITY)` with one resolver per axis; KIND is the only axis
with no user-facing affordance — once the classifier stamps `view.kind` at
COMPLETING, the renderer pick is final.

This spec adds:

1. A new field `view.user_kind_override: ResultKind | None` (default `None`)
   on `ToolCallViewState`.
2. A keybind `t` ("type") on `ToolPanel` that cycles the override through the
   ordered list `[None, CODE, JSON, DIFF, TABLE, LOG, SEARCH, TEXT]`.
3. `pick_renderer` consults the override before classifier output: when set,
   it builds a synthetic high-confidence `ClassificationResult` and dispatches
   on it. Override **beats** Rule 1 (SHELL) and the `_maybe_swap_renderer`
   TEXT/EMPTY/SHELL early-returns (see KO-2 and KO-3 below) so override→TEXT
   and override on SHELL blocks are observable, not silently dropped.
4. Reuses the existing `force_renderer` machinery
   (`tool_panel/_actions.py:639–665` + `_forced_renderer_kind` slot at
   `_core.py:132`). The legacy `_forced_renderer_kind` slot is **retired** —
   `view.user_kind_override` is the single source of truth. `force_renderer`
   becomes a thin shim that mutates the view-state field, then drives the
   existing swap.

The override is **independent** of the axis-bus mirror (`view.kind`). The
classifier's stamp stays as a record of "what we thought this was"; the
override is "what the user told us to render it as". Renderers are picked
from override-if-set, classifier-otherwise.

### Why `t` and not `r` (concept.md) or `K` (audit)?

`docs/concept.md` line 79 prescribes `r`; the audit recommended `K`. Both
collide:

- `K` → `scroll_body_page_up` (`tool_panel/_core.py:91`).
- `r` → `retry` (`tool_panel/_core.py:84`).

Re-binding either would break existing muscle memory. `t` is unbound on
`ToolPanel`, mnemonic for "type", and consistent with vim `:set ft=` /
VSCode "Change Language Mode". This spec **deviates** from concept.md's
suggested key on purpose — concept.md is updated as part of this spec
(see KO-5).

---

## KO-1 — Add `user_kind_override` field to `ToolCallViewState`

### Problem

`docs/concept.md` line 79 calls out KIND override as a state surface needed
for the last UI affordance. No such field exists on `ToolCallViewState`.
The existing `_forced_renderer_kind` lives on the **panel widget**
(`_core.py:132`), not the view-state, so it cannot be snapshot/restored,
cannot be observed by anything looking at the axis-bus, and cannot survive
panel re-mount.

### Fix

`hermes_cli/tui/services/tools.py` — extend `ToolCallViewState` (lines 39–64)
with `user_kind_override: ResultKind | None = None`. Insert immediately after
the `kind:` field (line 60), before `density:` (line 62), so the in-file
ordering becomes `kind, user_kind_override, density, _watchers`.

The field is **not** registered as an axis (no entry in the `AxisName`
Literal, no `set_axis(view, "user_kind_override", ...)`). Plain assignment
suffices — no observer needs to react beyond `_maybe_swap_renderer` reading
the value at swap time.

```python
@dataclass
class ToolCallViewState:
    ...
    # AXIS-2: KIND axis — stamped once at COMPLETING by the classifier.
    kind: "ClassificationResult | None" = None
    # KO-1: user override on resolved KIND. Set via `t` keybind, consumed by
    # pick_renderer ahead of `kind`. None = use classifier result.
    user_kind_override: "ResultKind | None" = None
    # AXIS-2: DENSITY axis — Move 1 replaces this mirror with the resolver.
    density: DensityTier = _field(default=DensityTier.DEFAULT)
    _watchers: ...
```

The annotation is string-quoted under
`from __future__ import annotations` (line 2 of `services/tools.py`), so
no runtime import of `ResultKind` is required at module-load time. If a
future refactor calls `typing.get_type_hints()` on `ToolCallViewState`, add
the import alongside the existing `ClassificationResult` reference.

### Tests (1)

- `test_view_state_user_kind_override_defaults_none` — fresh
  `ToolCallViewState` has `user_kind_override is None`.

---

## KO-2 — `pick_renderer` honors override

### Problem

`hermes_cli/tui/body_renderers/__init__.py:94–100` — `pick_renderer` takes
`(cls_result, payload, *, phase, density)` and dispatches on `cls_result.kind`
+ `cls_result.confidence`. The override has nowhere to enter.

Furthermore, **Rule 1 (lines 138–142)** short-circuits SHELL-category tools
to `ShellOutputRenderer` when `cls_result.kind == TEXT` or `confidence < 0.8`.
A naive synthetic result with the override kind would still hit Rule 1
because Rule 1 is keyed on `payload.category`, not `cls_result`. Override
would be silently dropped on every SHELL block.

### Fix

Add an optional kwarg `user_kind_override: ResultKind | None = None`. When
set **and** phase is post-streaming:

1. Synthesize `cls_result_eff = ClassificationResult(kind=user_kind_override,
   confidence=1.0)`.
2. **Bypass Rule 1 (SHELL).** When override is set, the user has explicitly
   requested a renderer that is not the shell pipeline; honoring that beats
   the shell short-circuit.
3. **Force override → TEXT and override → EMPTY to FallbackRenderer.**
   Both kinds short-circuit to FallbackRenderer without walking REGISTRY
   (TEXT because Fallback is the only legitimate "plain text" target;
   EMPTY because EmptyStateRenderer rendering on user request would
   silently overwrite real output with a placeholder — the cycle excludes
   EMPTY anyway, this branch is only reachable via direct API).
4. Run Rule 3 (specialized renderer via `accepts()` + `can_render()`) on the
   synthetic result for all other kinds. Confidence is 1.0, so disclosure
   flag is **not** stamped.
5. Fall through to FallbackRenderer when no specialized renderer accepts
   (e.g. override → BINARY with no BinaryRenderer registered).

The streaming branch (`phase ∈ _STREAMING_PHASES`) ignores the override
entirely — streaming dispatch keys on `payload.category`, not classification,
and a renderer swap mid-stream would race the render loop. The override
takes effect once phase reaches COMPLETING/DONE.

```python
def pick_renderer(
    cls_result: "ClassificationResult",
    payload: "ToolPayload",
    *,
    phase: "ToolCallState",
    density: "DensityTier",
    user_kind_override: "ResultKind | None" = None,
) -> type[BodyRenderer]:
    """...

    KO-2: when ``user_kind_override`` is set and ``phase`` is post-streaming,
    a synthetic high-confidence ClassificationResult replaces ``cls_result``
    for dispatch, AND Rules 1–2 (SHELL / EMPTY short-circuits) are bypassed
    so override→TEXT, override→CODE-on-SHELL, etc. are observable.
    The original ``cls_result`` (and the classifier's verdict on
    ``view.kind``) is left untouched.
    """
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult

    if phase in _STREAMING_PHASES:
        # streaming branch unchanged — override has no effect here
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r
        return PlainBodyRenderer

    # KO-2: synthesize override result, skip Rules 1–2, run Rule 3 directly.
    if user_kind_override is not None:
        cls_eff = ClassificationResult(
            kind=user_kind_override,
            confidence=1.0,
        )
        # Skip directly to Rule 3 — TEXT/EMPTY fall through to FallbackRenderer.
        # Skip FallbackRenderer AND ShellOutputRenderer in the walk: both have
        # `can_render` that returns True unconditionally (they are terminators
        # for their respective branches in the no-override path; without
        # filtering, ShellOutputRenderer would catch BINARY/any-unmatched-kind
        # and silently override the override). Explicit fallthrough below
        # keeps the override semantics ("user asked for X; specialized X
        # matched it" vs "fell through to fallback") legible.
        if cls_eff.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
            for r in REGISTRY:
                if r is FallbackRenderer or r is ShellOutputRenderer:
                    continue
                if not r.accepts(phase, density):
                    continue
                if r.can_render(cls_eff, payload):
                    return r
        # TEXT and EMPTY are intentionally short-circuited above (skip the
        # walk entirely). BINARY and any non-cycle kind reach this line via
        # walk fallthrough when no specialized renderer's can_render matched.
        return FallbackRenderer

    # No override — existing Rules 1–4 unchanged.
    ...
```

### Behavior table

| `cls_result.kind` | `user_kind_override` | `phase`     | `payload.category` | Renderer picked              |
|-------------------|----------------------|-------------|--------------------|------------------------------|
| TEXT              | `None`               | DONE        | UNKNOWN            | FallbackRenderer (rule 4)    |
| TEXT              | CODE                 | DONE        | UNKNOWN            | CodeRenderer (override → rule 3) |
| TEXT              | TEXT                 | DONE        | UNKNOWN            | FallbackRenderer (override → rule 4) |
| JSON (conf 0.6)   | TABLE                | DONE        | UNKNOWN            | TableRenderer (override wins) |
| CODE              | `None`               | DONE        | UNKNOWN            | CodeRenderer (classifier)    |
| TEXT              | CODE                 | STREAMING   | UNKNOWN            | (streaming branch — override ignored) |
| TEXT              | CODE                 | DONE        | SHELL              | CodeRenderer (override beats Rule 1) |
| TEXT              | TEXT                 | DONE        | SHELL              | FallbackRenderer (override→TEXT path; SHELL bypassed) |
| TEXT              | `None`               | DONE        | SHELL              | ShellOutputRenderer (Rule 1) |

### Tests (4)

- `test_pick_renderer_override_replaces_kind` — `cls_result.kind=TEXT,
  user_kind_override=CODE, phase=DONE, category=UNKNOWN` returns
  `CodeRenderer`.
- `test_pick_renderer_override_text_returns_fallback` — `user_kind_override=TEXT,
  phase=DONE` returns `FallbackRenderer` (covers KO-3-A bug class —
  override→TEXT must be observable, not silently no-op).
- `test_pick_renderer_override_beats_shell_rule` —
  `payload.category=SHELL, cls_result.kind=TEXT, user_kind_override=CODE,
  phase=DONE` returns `CodeRenderer`, not `ShellOutputRenderer`.
- `test_pick_renderer_override_ignored_in_streaming` — `phase=STREAMING`,
  override=CODE, payload category=UNKNOWN → walks streaming REGISTRY,
  returns `PlainBodyRenderer` (or whatever streaming renderer matches),
  not `CodeRenderer`.

### Existing test migration — `_fake_pick` lambdas

`tests/tui/test_renderer_registry_context.py` has **seven** `_fake_pick`
lambdas (lines 259, 281, 298, 332, 381, 399, 417), all with signature
`(cls_result, payload, *, phase, density)`. KO-3 starts passing
`user_kind_override=…` to `pick_renderer`, which these patch fakes will
not accept, raising
`TypeError: unexpected keyword argument 'user_kind_override'`.

**Fix in this KO-2 commit** (early — defends KO-3 from regression):

```python
def _fake_pick(cls_result, payload, *, phase, density, user_kind_override=None):
    ...
```

Sweep: every `def _fake_pick` in the test tree gets the same widening;
grep `def _fake_pick` after the patch and confirm zero stragglers.
Behavioral parity holds because callers pre-KO-3 omit the kwarg
(default `None`).

---

## KO-3 — `_maybe_swap_renderer` consumes override

### Problem

`tool_panel/_completion.py:228–258` — `_maybe_swap_renderer` has three
short-circuits before `pick_renderer` is called:

1. **Line 244–245:** `if result.kind in (TEXT, EMPTY): return` — would
   silently drop override→CODE-on-classifier-TEXT (the most common case).
2. **Line 246–247:** `if self._category == ToolCategory.SHELL: return` —
   would silently drop override on every SHELL block.
3. The `pick_renderer` call at line 253 does not pass the override.

### Fix

Restructure the swap so the override is read first and the early returns are
gated on `override is None`. The `_view_state or _lookup_view_state()` pattern
(used at `_completion.py:321`, `_core.py:265`) is followed for symmetry:

```python
def _maybe_swap_renderer(
    self,
    result: "ClassificationResult",
    payload: "ToolPayload",
) -> None:
    try:
        self.remove_class("--streaming")  # type: ignore[attr-defined]
    except Exception:
        pass
    try:
        from hermes_cli.tui.tool_payload import ResultKind
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.services.tools import ToolCallState

        view = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
        override = view.user_kind_override if view is not None else None

        # KO-3-A: only honor TEXT/EMPTY/SHELL early-returns when no override.
        if override is None:
            if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
                return
            if self._category == ToolCategory.SHELL:  # type: ignore[attr-defined]
                return

        phase = view.state if view is not None else ToolCallState.COMPLETING
        density = view.density if view is not None else DensityTier.DEFAULT

        renderer_cls = pick_renderer(
            result, payload,
            phase=phase, density=density,
            user_kind_override=override,
        )
        # When override is set and pick_renderer returns Fallback, that IS
        # the user's choice — swap to it. When override is None and pick_renderer
        # returns Fallback, fall back to existing "no swap" behavior so the
        # default plain body stays.
        if override is None and renderer_cls is FallbackRenderer:
            return
        self._swap_renderer(renderer_cls, payload, result)
    except Exception:
        _log.debug("Tool body renderer swap failed", exc_info=True)
```

### Tests (5)

- `test_maybe_swap_renderer_threads_override` — view has
  `user_kind_override=CODE`, classifier kind stamped as TEXT;
  `_maybe_swap_renderer` picks `CodeRenderer`.
- `test_maybe_swap_renderer_override_on_shell_swaps` — view has
  `user_kind_override=CODE`, `self._category == SHELL`, classifier kind=TEXT;
  swap occurs (override beats SHELL early-return). Asserts the body widget
  is replaced.
- `test_maybe_swap_renderer_override_text_swaps_to_fallback` —
  `user_kind_override=TEXT`; `_swap_renderer` is called with
  `FallbackRenderer` (whereas `override=None + result.kind=TEXT` returns
  early without swapping).
- `test_maybe_swap_renderer_view_none_falls_through` — both
  `_view_state` and `_lookup_view_state()` return `None`; override resolves
  to `None`, the existing TEXT/EMPTY/SHELL early-returns fire as before
  (covers panel-mid-mount edge case).
- `test_maybe_swap_renderer_override_persists_across_reswaps` — call
  `_maybe_swap_renderer` twice in sequence with `user_kind_override=CODE` and
  the classifier result unchanged; both calls produce a `CodeRenderer` swap
  (covers the persistence motivation for view-state storage vs panel slot).

---

## KO-4 — Action handler `action_cycle_kind` + `t` binding + `force_renderer` migration

### Problem

`tool_panel/_core.py:70–98` BINDINGS list has no entry for KIND cycle.
`tool_panel/_actions.py:639` defines `force_renderer(kind)` which already
implements "synthesize ClassificationResult, call pick_renderer, swap" — but
it stores the choice on `self._forced_renderer_kind` (panel-local, not
view-state), so `_maybe_swap_renderer` does not see it on subsequent re-renders.

### Fix — three coordinated changes

**(a) Add binding** in `tool_panel/_core.py` BINDINGS (after the `r` retry
binding at line 84, for locality):

```python
Binding("t",     "cycle_kind",       "Render as",        show=False),
```

`show=False` matches every other ToolPanel binding. The app does **not**
mount a Textual `Footer` widget (verified in `app.py:compose`), so
`show=True` would be cosmetic-only. Discoverability is delivered via the
hand-curated `_build_hint_text` strip (`tool_panel/_actions.py:478–541`),
which the next sub-step extends.

**(a.1) Surface in the hint strip.** Edit
`_build_hint_text` (`_actions.py:478–541`). After the existing `contextual`
list assembly (around line 518–522), prepend a `t` entry **only when the
block is post-streaming and a result summary exists**:

```python
# KO-4: Render-as cycle hint, post-streaming only. Insert at front so
# the existing `contextual[:2]` truncation does not hide it behind
# `o`/`u`/`E` entries on wide panels. Gated on `not rs.is_error` so
# error blocks keep their existing `e (stderr)` and `r (retry)` hints
# in the top slots — render-override is far less load-bearing on errors
# than triage information.
if rs is not None and not _block_streaming and not rs.is_error:
    contextual.insert(0, ("t", "render as"))
```

`insert(0, …)` places the hint at the head of the contextual slot for
non-error blocks, surviving the `contextual[:2]` truncation at line 529.
On a narrow panel (<50 cols) the contextual slice is empty so the hint is
hidden; the binding still works regardless of error state.

**(b) Migrate `force_renderer` to write the view-state field.** Rewrite
`force_renderer` (`_actions.py:639–665`) so the legacy slot is eliminated.
The runtime imports of `ResultKind` and `ClassificationResult` are kept —
this avoids the TYPE_CHECKING-only `ResultKind` reference issue:

```python
def force_renderer(self, kind: "ResultKind | None") -> None:
    """Set the user KIND override on this panel's view-state and re-render.

    KO-4: writes view.user_kind_override (single source of truth). Legacy
    self._forced_renderer_kind slot is gone. Passing kind=None clears the
    override (cycle returns to classifier verdict).
    """
    try:
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.services.tools import ToolCallState

        view = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
        if view is not None:
            view.user_kind_override = kind

        output_raw = self.copy_content()  # type: ignore[attr-defined]
        payload = ToolPayload(
            tool_name=self._tool_name,             # type: ignore[attr-defined]
            category=self._category,               # type: ignore[attr-defined]
            args=self._tool_args or {},            # type: ignore[attr-defined]
            input_display=None,
            output_raw=output_raw,
            line_count=self._body_line_count(),    # type: ignore[attr-defined]
        )
        # Synthesize a result for the swap. When override is set, pick_renderer
        # uses the override; when None, it falls back to the classifier's
        # cached kind (read from view.kind, defaulting to TEXT).
        if kind is not None:
            cls_result = ClassificationResult(kind=kind, confidence=1.0)
        else:
            stamped = view.kind if view is not None else None
            cls_result = stamped or ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)

        phase = view.state if view is not None else ToolCallState.DONE
        density = view.density if view is not None else DensityTier.DEFAULT

        renderer_cls = pick_renderer(
            cls_result, payload,
            phase=phase, density=density,
            user_kind_override=kind,
        )
        # Asymmetry vs _maybe_swap_renderer (which guards
        # `if override is None and renderer_cls is FallbackRenderer: return`):
        # force_renderer is the ACTIVE entry point — the user pressed `t` or
        # called the API explicitly, so even when the result is FallbackRenderer
        # we replay the swap. This is the documented "clear override" semantics:
        # cycle wraps to None, body returns to whatever the classifier picked,
        # and the swap is observable as a fresh widget mount even if the
        # renderer class is identical to the prior one. _maybe_swap_renderer
        # is REACTIVE (called by `set_result_summary`); it stays conservative.
        self._swap_renderer(renderer_cls, payload, cls_result)  # type: ignore[attr-defined]
    except Exception:
        _log.exception("force_renderer failed for kind=%s", kind)
```

**Delete** `self._forced_renderer_kind` from `_core.py:132`. Grep all usages
and remove (none expected outside `force_renderer` itself; verify).

**(c) Add `action_cycle_kind`** in `tool_panel/_actions.py` (next to
`action_retry` at line 207 area, after `_flash_header`):

```python
def action_cycle_kind(self) -> None:
    """KO-4: cycle user KIND override on focused, post-streaming block.

    No-op during pre-completion phases (renderer is mid-flight). For each
    press, advance one step through the cycle. The mutation is performed by
    delegating to ``force_renderer``, which writes ``view.user_kind_override``
    and replays the swap.
    """
    from hermes_cli.tui.tool_payload import ResultKind
    from hermes_cli.tui.services.tools import ToolCallState

    # KO-4: cycle list defined inside the function so ResultKind is in scope
    # at runtime (the module-level import is TYPE_CHECKING-only).
    cycle: tuple["ResultKind | None", ...] = (
        None,
        ResultKind.CODE,
        ResultKind.JSON,
        ResultKind.DIFF,
        ResultKind.TABLE,
        ResultKind.LOG,
        ResultKind.SEARCH,
        ResultKind.TEXT,
    )

    view = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
    if view is None:
        self._flash_header("no block focused", tone="warning")
        return
    # Gate on "post-completion" rather than "not streaming": GENERATED has
    # no body to swap; REMOVED is mid-recycle. Only allow cycling once the
    # block reaches COMPLETING/DONE/ERROR/CANCELLED.
    _RENDERABLE = {
        ToolCallState.COMPLETING,
        ToolCallState.DONE,
        ToolCallState.ERROR,
        ToolCallState.CANCELLED,
    }
    if view.state not in _RENDERABLE:
        return  # silent — pressing during streaming is a common race;
                # also covers GENERATED (pre-output) and REMOVED (recycling).

    current = view.user_kind_override
    try:
        idx = cycle.index(current)
    except ValueError:
        # Defensive: current not in cycle (e.g. EMPTY/BINARY set via API).
        # Snap to None so cycling resumes from a known state.
        # debug-level: external callers setting EMPTY/BINARY is legitimate
        # use, not a bug — don't spam warnings.
        _log.debug("user_kind_override=%r not in cycle; snapping to None", current)
        idx = -1
    next_kind = cycle[(idx + 1) % len(cycle)]

    # Delegate to force_renderer — it writes view.user_kind_override and
    # drives the swap. Single mutation site, no duplication.
    self.force_renderer(next_kind)  # type: ignore[attr-defined]
    label = next_kind.value if next_kind is not None else "auto"
    self._flash_header(f"render as: {label}", tone="accent")
```

Notes:

- `_flash_header` is the standard ToolPanel toast (`_actions.py:111`); it is
  the canonical action-feedback surface. `_flash_hint` is App-level only.
- Cycle excludes `EMPTY` and `BINARY` because (1) `EMPTY` is meaningless as a
  user choice (would render an empty-state widget over real output), and
  (2) `BINARY` triggers `FallbackRenderer` indistinguishably from `TEXT`
  unless a future `BinaryRenderer` lands. The cycle stays tight on the
  rendererable choices.

### Behavior table

| Press | `view.user_kind_override` before | after | Body renderer (assumes UNKNOWN payload) |
|-------|----------------------------------|-------|------------------------------------------|
| 1     | `None`                           | CODE  | CodeRenderer  |
| 2     | CODE                             | JSON  | JsonRenderer  |
| 3     | JSON                             | DIFF  | DiffRenderer  |
| 4     | DIFF                             | TABLE | TableRenderer |
| 5     | TABLE                            | LOG   | LogRenderer   |
| 6     | LOG                              | SEARCH| SearchRenderer|
| 7     | SEARCH                           | TEXT  | FallbackRenderer (override→TEXT path) |
| 8     | TEXT                             | `None`| (whatever classifier picked: e.g., FallbackRenderer for default-TEXT) |
| any (state ∉ RENDERABLE) | -                | unchanged | unchanged |

### Tests (7 new + 11 migrated assertions + 2 stub-field edits + 7 _fake_pick widenings)

**New (`tests/tui/test_kind_override.py`):**

- `test_action_cycle_kind_advances_override` — fresh panel with completed
  block (state=DONE); press `t` once → `view.user_kind_override == CODE`;
  press 7 more times → wraps back to `None`.
- `test_action_cycle_kind_streaming_noop` — `view.state = STREAMING`; press
  `t` → `view.user_kind_override` stays `None`, `force_renderer` not called.
- `test_action_cycle_kind_generated_noop` — `view.state = GENERATED`;
  press `t` → no-op (covers the wider `_RENDERABLE` gate vs naive
  `_STREAMING_PHASES` check). Also covers `REMOVED` since `_RENDERABLE`
  excludes both — parametrize over `[GENERATED, STARTED, STREAMING, REMOVED]`.
- `test_action_cycle_kind_triggers_swap` — completed block with classifier
  kind=TEXT; `t` press → `_swap_renderer` called with `CodeRenderer`; body
  widget changes.
- `test_force_renderer_writes_view_state` — direct call
  `panel.force_renderer(ResultKind.JSON)` → `view.user_kind_override ==
  JSON`, body swap to `JsonRenderer`.
- `test_force_renderer_none_clears_override` — set
  `view.user_kind_override = ResultKind.CODE`, then call
  `panel.force_renderer(None)` → `view.user_kind_override is None`, swap
  occurs to whatever `pick_renderer` returns for the cached classifier
  result + `override=None`.
- `test_action_cycle_kind_snaps_to_none_for_off_cycle_value` — set
  `view.user_kind_override = ResultKind.EMPTY` (not in the cycle, set
  via direct API), then press `t` → `view.user_kind_override is None`
  (the `idx = -1` defensive branch landed at `cycle[0] = None`); covers
  the warning-suppressed snap-to-None path.

**Existing test migrations** — the `_forced_renderer_kind` slot deletion
breaks 11 assertions plus 1 stub-class field deletion plus 1 stub-class
field addition (KO-3 dependency) plus 7 `_fake_pick` widenings across 3
files (20 sites total). The new field lives on `view_state`,
which the existing test factories (`_make_panel` etc.) do **not** populate
— `panel._view_state` is `None` and `_lookup_view_state()` walks the DOM
looking for a service that is never mounted in unit tests. Therefore each
migrated test must **inject a stub view-state** before calling
`force_renderer`, then assert on `panel._view_state.user_kind_override`.

The injection pattern (one place, copy-paste into every migrated test):

```python
from types import SimpleNamespace
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_panel.density import DensityTier

def _attach_view_stub(panel, *, state=ToolCallState.DONE):
    """Test helper: give an unmounted panel a minimal view-state so
    force_renderer's `view is not None` branch fires."""
    panel._view_state = SimpleNamespace(
        state=state,
        kind=None,
        density=DensityTier.DEFAULT,
        user_kind_override=None,
    )
    return panel
```

(Place this helper at the top of each test file alongside `_make_panel`,
or in a shared `tests/tui/_helpers.py` if one exists; mirror whatever
convention the file uses.)

Migration list:

| File                                       | Lines                                            | Pattern |
|--------------------------------------------|--------------------------------------------------|---------|
| `tests/tui/test_context_menu_v3.py`        | 28, 34, 40, 46, 52, 58, 65, 72 (8 assertions)    | `p = _attach_view_stub(_make_panel())` instead of `p = _make_panel()`; replace `assert p._forced_renderer_kind == X` with `assert p._view_state.user_kind_override == X`. |
| `tests/tui/test_hover_peek.py`             | 51, 59, 96 (3 sites — 1 setter + 2 reads)        | At line 51, replace `panel._forced_renderer_kind = None` with `panel._view_state.user_kind_override = None` (assumes `_attach_view_stub` ran first); for the assertions at 59/96, replace as above. |
| `tests/tui/test_renderer_registry_context.py` | 358 (stub `_forced_renderer_kind = None` inside an inline test panel class) | Delete the stub line. The fake panel class already has `_lookup_view_state` returning a stub at line 360; ensure that stub returns an object with `user_kind_override` attr. |
| `tests/tui/test_renderer_registry_context.py` | 228–248 (`_make_completion_mixin._Stub` class) | Add `_view_state = None` to the `_Stub` class body. Required because KO-3 changes `_maybe_swap_renderer` to read `self._view_state or self._lookup_view_state()` — without the slot, the 3 tests in `TestCompletionCallSite` raise `AttributeError`. |

For `test_hover_peek.py`'s `test_force_renderer_unknown_kind_no_crash`
(62–76), the test asserts no crash but does **not** assert on
`_forced_renderer_kind` on every iteration. After migration, attach a
stub view-state at the start so the override-write branch executes and
the iteration still surfaces any crash; assertions remain "no exception".

**`_fake_pick` signature widening** — already specified under KO-2
(7 lambdas in `tests/tui/test_renderer_registry_context.py`). KO-4 does
not re-do the work; the implementer verifies the sweep is still green
after the `_forced_renderer_kind` deletion lands.

---

## KO-5 — Update `docs/concept.md`

### Problem

`docs/concept.md:79` reads:

> The remaining missing thing is small: a user override on the resolved KIND
> (`r` to cycle renderer on a focused block). That is a UI affordance, not
> an architectural change.

`r` is wrong post-implementation — `r` is `retry`, the cycle is bound to
`t`. Leaving the wrong key in the canonical concept doc creates a doc/code
race.

### Fix

Replace the parenthetical:

```diff
- The remaining missing thing is small: a user override on the resolved KIND (`r` to cycle renderer on a focused block). That is a UI affordance, not an architectural change.
+ The remaining missing thing is small: a user override on the resolved KIND (`t` to cycle renderer on a focused block; see `2026-04-25-r3-affordance-kind-override.md`). That is a UI affordance, not an architectural change.
```

### Tests

None — pure doc edit. Verified by `grep -n "to cycle renderer"
docs/concept.md` returning the new line.

---

## Implementation order

1. **KO-1** first — add the field. No behavioral change; pure data
   surface. Other steps depend on this field existing.
2. **KO-2** second — extend `pick_renderer` signature and dispatch logic.
   Migrate `_fake_pick` lambdas in the same commit. Default kwarg means
   real call sites remain valid before KO-3 lands.
3. **KO-3** third — thread override through `_maybe_swap_renderer` with the
   restructured early returns. Requires KO-1 + KO-2.
4. **KO-4** — bind the key, add `action_cycle_kind`, migrate
   `force_renderer`, delete `_forced_renderer_kind`, migrate the 11
   existing-test assertions. Requires KO-3.
5. **KO-5** — concept.md edit. Trivial, can land alongside KO-4.

KO-1 + KO-2 unit-testable on their own; KO-3 needs a view-state stub;
KO-4 needs a mounted `ToolPanel` pilot test (and depends on KO-1/2/3 to be
green).

### Risk / rollback

The `_forced_renderer_kind` deletion is the only non-additive change. If a
later regression points at it, restore the slot at `_core.py:132` and have
`force_renderer` write **both** `_forced_renderer_kind` and
`view.user_kind_override`; remove later once satisfied. All other changes
are additive and revertible per-step.

The existing `force_renderer` reads `self._lookup_view_state()` (bare); the
spec switches to the `self._view_state or self._lookup_view_state()`
pattern. This affects only the case where both attrs are set with **different
non-None values** — no current test exercises that, but verify by re-running
`TestForceRendererCallSite` (in `test_hover_peek.py`) after the change.

---

## Test file layout

```python
# tests/tui/test_kind_override.py  (NEW)

class TestViewStateField:
    """KO-1: data surface."""
    # 1 test

class TestPickRendererOverride:
    """KO-2: pick_renderer behavior with user_kind_override kwarg."""
    # 4 tests

class TestSwapRendererOverride:
    """KO-3: _maybe_swap_renderer threads override + restructured early returns."""
    # 5 tests

class TestActionCycleKind:
    """KO-4: t keybind + cycle ordering + state guard + force_renderer migration."""
    # 7 tests
# Total in new file: 17 tests
```

Plus migrated assertions in existing files (no new tests; conversion only):

- `tests/tui/test_context_menu_v3.py` — 8 assertion updates
- `tests/tui/test_hover_peek.py` — 3 assertion updates (1 setter + 2 read)
- `tests/tui/test_renderer_registry_context.py` — 1 stub-field deletion
  (`_forced_renderer_kind`) + 1 stub-field addition (`_view_state = None`
  on `_make_completion_mixin._Stub`) + 7 `_fake_pick` signature widenings

Tests use `_FakeBlock` for the panel inner widget, `types.SimpleNamespace`
for view stubs in KO-2/3, and `App.run_test()` + `pilot.press("t")` for KO-4
(real DOM needed for `_maybe_swap_renderer` re-render verification).

---

## Skill / doc updates (post-implementation)

1. `~/.claude/skills/tui-development/SKILL.md` — append changelog entry:
   `t` keybind on `ToolPanel`; `view.user_kind_override` field;
   `_forced_renderer_kind` deleted in favor of view-state field;
   `pick_renderer` accepts `user_kind_override` kwarg that bypasses Rules
   1–2 (SHELL / EMPTY short-circuits).
2. `~/.claude/projects/.../memory/MEMORY.md` — add project entry under
   "Tool Call State Machine" section.

(`docs/concept.md` line 79 is updated as part of the implementation under
KO-5, not deferred.)

---

## Out of scope

- **Persistence across runs.** Override is per-`ToolCallViewState`, lives
  only as long as the view-state does. Restoring overrides from session
  scrollback is a separate ergonomics question; not addressed here.
- **Snapshot serialization.** `ToolCallViewState` snapshots used elsewhere
  for telemetry/restore currently cover `state`, `kind`, `density`. Adding
  `user_kind_override` as a non-axis field means it is **silently absent**
  from any future snapshot/restore. Acknowledged gap; revisit if/when
  snapshot fidelity becomes a requirement.
- **Re-classification triggered by override.** The classifier verdict on
  `view.kind` is left untouched; override is a *display* preference, not a
  re-classification request.
- **Density override.** `concept.md` mentions density override only as a
  future possibility; not addressed by this spec.
- **EMPTY / BINARY in cycle.** Excluded for the reasons in KO-4 notes;
  external callers can still set them via direct `force_renderer` API.
- **REMOVED-phase reset of override.** When the view-state lifecycle ends
  (REMOVED), the entire view-state object is recycled by the service; no
  explicit `user_kind_override` clearing is needed. Confirmed not addressed.
- **Streaming-press feedback.** Pressing `t` while
  `view.state in {GENERATED, STARTED, STREAMING, REMOVED}` is a silent
  no-op (early return in `action_cycle_kind`). A "wait for completion"
  toast is intentionally **not** added — the hint strip already hides the
  `t` entry until post-completion (per `_block_streaming` guard in
  `_build_hint_text`), so the user does not see the affordance until the
  binding is meaningful.
- **TEXT→None visual indistinguishability.** When the classifier landed on
  TEXT-confidence-0.0 and the user cycles `... → TEXT → None → CODE`, the
  TEXT and None steps render identical bodies (both → FallbackRenderer).
  The flash text differs (`"render as: text"` vs `"render as: auto"`), so
  the action *is* observable; the body is not. Acknowledged; spec ships
  with this UX rather than over-engineering a "no-op detected" path.
- **`R3-NESTED` / `R3-VOCAB` / `R3-AXIS-04` orthogonal items** — separate
  specs per audit triage.
