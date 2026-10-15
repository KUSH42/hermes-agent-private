# Renderer Registry — Fold Streaming Renderers (Move 2b) Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** consolidationplan.md Move 2b — fold legacy `StreamingBodyRenderer` hierarchy into the unified registry behind `pick_renderer`
**Prereqs:**
  - Move 3 (axis bus on `ToolCallViewState`) — `density: DensityTier`, `kind: ClassificationResult | None` fields exist
  - Move 1 (Density resolver) — `ToolCallViewState.density` is observable
  - Move 2a (registry signature + Phase C migration) — `pick_renderer(*, phase, density)` exists; `BodyRenderer.accepts(phase, density)` ABC method exists; default policy accepts `{COMPLETING, DONE}`
**Test file:** `tests/tui/test_renderer_registry_streaming.py`
**Estimated tests:** 44

---

## Summary

Today there are two renderer hierarchies living in the same package but talking
to different selectors:

- `BodyRenderer` ABC subclasses (`DiffRenderer`, `JsonRenderer`,
  `SearchRenderer`, `TableRenderer`, `CodeRenderer`, `LogRenderer`,
  `ShellOutputRenderer`, `EmptyStateRenderer`, `FallbackRenderer`) — selected
  through `pick_renderer(cls_result, payload, *, phase, density)` for Phase C
  (`COMPLETING|DONE`).
- `StreamingBodyRenderer` subclasses (`PlainBodyRenderer`, `ShellRenderer`,
  `CodeRenderer`, `FileRenderer`, `SearchRenderer`, `WebRenderer`,
  `AgentRenderer`, `TextRenderer`, `MCPBodyRenderer`) — selected through
  `StreamingBodyRenderer.for_category(category)`, indexed only by
  `ToolCategory`. Used during `STREAMING`.

Two selectors, two key spaces, one user-facing concept. 2a left this gap on
purpose — registry signature could grow in isolation, fold could land
afterwards once the new args were stable.

This spec folds the streaming hierarchy into the same `REGISTRY` and routes
all streaming-time selection through `pick_renderer`, keyed by
`payload.category` when classification has not yet fired (the default
condition during `STREAMING`). The `StreamingBodyRenderer` class becomes a
mixin of streaming-protocol methods on `BodyRenderer`; the eight streaming
subclasses become `BodyRenderer` subclasses with `accepted_phases` widened to
include `STREAMING`. `for_category` and `_RENDERERS` are deleted.

After this spec there is one registry, one selector, and one phase axis — no
hidden second tree of category-keyed renderers.

Five concrete call sites move from `for_category(...)` to
`pick_renderer(..., phase=STREAMING, density=...)`:

- `hermes_cli/tui/tool_blocks/_block.py:155` (`_render_diff_line`)
- `hermes_cli/tui/execute_code_block.py:290,341` (per-line highlight + `finalize_code`)
- `hermes_cli/tui/tool_panel/_footer.py:131` (footer preview renderer)
- `hermes_cli/tui/write_file_block.py:177,263` (per-line + final `finalize`)

The behaviour change is small and well-scoped: streaming-time selection now
flows through the same dispatch that Phase C uses, which means a future
density-aware streaming renderer (e.g. a compact-tier file streamer that
skips per-line Pygments) drops in without touching call sites.

---

## R-2B-1 — Streaming-protocol methods on `BodyRenderer` ABC

### Problem

`StreamingBodyRenderer` defines a streaming interface that `BodyRenderer`
does not have:

```python
# hermes_cli/tui/body_renderers/streaming.py:42-96
class StreamingBodyRenderer:
    @classmethod
    def for_category(cls, category): ...
    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable": ...
    def finalize(self, all_plain: list[str], **kwargs) -> "ConsoleRenderable | None": ...
    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable": ...
    def extract_sidecar(self, tool_call, all_plain) -> None: ...
```

Folding requires these methods to live on the unified base so that callers
can invoke them on whatever class `pick_renderer` returns, without
`isinstance(StreamingBodyRenderer)` branching.

### Fix

Lift the four general streaming methods into `BodyRenderer` as instance
methods with `NotImplementedError` defaults (for the two abstract-ish hooks)
or no-op defaults (for sidecar/preview). They become opt-in: a renderer that
has not been folded into the streaming path raises `NotImplementedError`
when called for streaming, and `pick_renderer` will not pick it for
`phase=STREAMING` because its `accepted_phases` does not include `STREAMING`
— the methods are unreachable in practice. This is by design: defaults are
load-bearing only as a guard, not as a real fallback.

```python
# hermes_cli/tui/body_renderers/base.py
class BodyRenderer(ABC):
    kind: ClassVar["ResultKind"]
    supports_streaming: ClassVar[bool] = False
    accepted_phases: ClassVar[frozenset["ToolCallState"]] = frozenset()

    # ... existing __init__, can_render, build, build_widget unchanged ...

    # ----- streaming protocol (R-2B-1) -----
    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        """Per-line streaming render. Override in renderers that accept STREAMING."""
        raise NotImplementedError(
            f"{type(self).__name__} did not opt into STREAMING; "
            "registry should not have selected it."
        )

    def finalize(
        self, all_plain: list[str], **kwargs: object
    ) -> "ConsoleRenderable | None":
        """Optional post-stream replacement. Default: no swap."""
        return None

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        """Lightweight preview (footer / collapsed body). Default: dim tail."""
        from rich.text import Text
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")

    def extract_sidecar(self, tool_call: object, all_plain: list[str]) -> None:
        """Optional post-finalize hook to mutate ToolCall fields."""
        return None
```

The four specialised methods that exist only on a subset of streaming
renderers (`render_diff_line`, `render_code_line`, `render_output_line`,
`highlight_line`, `finalize_code`) **stay where they are** — they are
caller-aware specialisations that make sense only on the renderer that
implements them. Callers that reach for them go through `pick_renderer` to
get the renderer class, then invoke the specialised method directly. The
type system (Protocol or `hasattr` check) is the contract.

### Behavior table

| Method | Where it lives after this spec | Default behaviour | Override site |
|--------|--------------------------------|-------------------|---------------|
| `render_stream_line(raw, plain)` | `BodyRenderer` | `NotImplementedError` | streaming-folded subclasses |
| `finalize(all_plain, **kw)` | `BodyRenderer` | returns `None` | renderers that swap on complete |
| `preview(all_plain, max_lines)` | `BodyRenderer` | dim tail | renderers with bespoke preview |
| `extract_sidecar(tool_call, all_plain)` | `BodyRenderer` | no-op | `SearchRenderer` only |
| `render_diff_line` / `render_code_line` / `render_output_line` / `highlight_line` / `finalize_code` | the renderer that owns it | n/a (caller-known) | n/a |

### Tests (5)

- `test_default_render_stream_line_raises_not_implemented` — bare `BodyRenderer` subclass that did not opt into STREAMING raises `NotImplementedError` from `render_stream_line`
- `test_default_finalize_returns_none` — default `finalize` returns `None`
- `test_default_preview_returns_dim_tail` — default `preview(["a","b","c"], 2)` returns `Text("b\nc", style="dim")`
- `test_default_extract_sidecar_noop` — default `extract_sidecar(stub, [...])` is a no-op (does not raise, does not mutate)
- `test_specialised_methods_not_on_base` — `BodyRenderer` ABC has no `render_diff_line`, `render_code_line`, `render_output_line`, `highlight_line`, or `finalize_code` attribute (these stay on owning subclasses)

---

## R-2B-2 — Streaming subclasses become `BodyRenderer` subclasses

### Problem

The eight streaming concrete classes inherit from `StreamingBodyRenderer`
(no relation to `BodyRenderer`), so they cannot live in the unified
`REGISTRY`. They must become `BodyRenderer` subclasses to be selectable
through `pick_renderer`.

```python
# hermes_cli/tui/body_renderers/streaming.py:104, 175, 278, 463, 539, 571, 591, 604, 671
class ShellRenderer(StreamingBodyRenderer): ...
class CodeRenderer(StreamingBodyRenderer): ...
class FileRenderer(StreamingBodyRenderer): ...
class SearchRenderer(StreamingBodyRenderer): ...
class WebRenderer(StreamingBodyRenderer): ...
class AgentRenderer(StreamingBodyRenderer): ...
class TextRenderer(StreamingBodyRenderer): ...
class MCPBodyRenderer(StreamingBodyRenderer): ...
class PlainBodyRenderer(StreamingBodyRenderer): ...
```

Two of these (`CodeRenderer`, `SearchRenderer`) collide with existing
ABC-tier classes of the same name in `body_renderers/code.py` and
`body_renderers/search.py`. The `__init__.py` already aliases the streaming
versions as `_StreamingCodeRenderer` and `_LegacySearchRenderer` to dodge
the clash, which means `for_category` returns one class while `pick_renderer`
returns another with the same name. After the fold there is one registry —
the two-class collision must be resolved by renaming the streaming ones.

### Fix

Three changes:

1. Each streaming class inherits from `BodyRenderer`, declares `kind`,
   `accepted_phases`, and implements `can_render(cls_result, payload)` by
   matching `payload.category`.
2. Rename `streaming.CodeRenderer` → `StreamingCodeRenderer` and
   `streaming.SearchRenderer` → `StreamingSearchRenderer` (both in their
   defining module and at the `__init__.py` re-exports). All other names
   stay (`ShellRenderer`, `FileRenderer`, `WebRenderer`, `AgentRenderer`,
   `TextRenderer`, `MCPBodyRenderer`, `PlainBodyRenderer` do not collide).
   **Also update `_build_renderers()` in the same commit** to use the new
   variable names (`StreamingCodeRenderer`, `StreamingSearchRenderer`) — the
   function references the class by variable name, so the rename causes a
   `NameError` on the first `for_category(CODE|SEARCH)` call if the dict
   is not updated. This keeps `for_category` operational through the
   R-2B-2 → R-2B-4 window.
3. The legacy `StreamingBodyRenderer` class is **left intact** (class body,
   `for_category` classmethod, `_CACHE` dict, and the monkey-patch block at
   lines 632–668 of `streaming.py`) through the R-2B-2 → R-2B-4 window.
   Only the inheritance base of the eight concrete subclasses changes. This
   is safe because `_build_renderers()` is an explicit `{ToolCategory →
   class}` dict — it does not use `__subclasses__()`, so removing classes
   from the `StreamingBodyRenderer` hierarchy does not break the dict or
   `for_category`.

   **Critical ordering constraint**: the alias `StreamingBodyRenderer =
   BodyRenderer` must NOT be introduced until R-2B-5, after the monkey-patch
   block is deleted. Introducing the alias in R-2B-2 while the bottom of
   `streaming.py` still contains `_orig_for_category =
   StreamingBodyRenderer.for_category.__func__` causes an `AttributeError`
   at import time (`BodyRenderer` has no `for_category`). The alias
   creation belongs in R-2B-5's commit, immediately after the deletion of
   the monkey-patch and `for_category` machinery.

   The alias — once created — lets any out-of-tree importers of
   `StreamingBodyRenderer` survive until they migrate. Remove the alias when
   all in-tree importers reference `BodyRenderer` directly (tracked in the
   R-2B-5 grep sweep).

```python
# hermes_cli/tui/body_renderers/streaming.py
from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.services.tools import ToolCallState

# NOTE: StreamingBodyRenderer alias and for_category deletion happen in R-2B-5.
# During R-2B-2 the StreamingBodyRenderer class and its monkey-patch remain
# untouched so existing for_category callers keep working.

_STREAMING_PHASES = frozenset({
    ToolCallState.STARTED,
    ToolCallState.STREAMING,
})


class ShellRenderer(BodyRenderer):
    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        return payload.category == ToolCategory.SHELL

    def build(self):
        # Streaming-only renderer: build() is unreachable because Phase C
        # selection re-runs after streaming and returns ShellOutputRenderer
        # (the ABC sibling), not this. Defensive default returns dim text.
        from rich.text import Text
        text = (self.payload.output_raw or "").strip()
        return Text(text, style="dim")

    def render_stream_line(self, raw, plain):
        from rich.text import Text
        return Text.from_ansi(raw)

    def finalize(self, all_plain, **kw):
        # ... existing JSON/YAML detect logic, unchanged ...

    def preview(self, all_plain, max_lines):
        from rich.text import Text
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")
```

(Mechanical port for the other seven classes — same shape: declare
`accepted_phases = _STREAMING_PHASES`, `can_render` matches its category
(`FILE`, `CODE`, `SEARCH`, `WEB`, `AGENT`, `MCP`, `UNKNOWN`), `build()` is
defensive, streaming methods preserved verbatim from current implementation.)

`PlainBodyRenderer` is the streaming-tier fallback when a category has no
specialised renderer — it accepts no specific category (`can_render` returns
`False` for everything) and is reachable only by explicit fallback in the
registry (see R-2B-3).

### Behavior table

| Concrete renderer | `accepted_phases` | `can_render` predicate | Phase C sibling? |
|--------------------|---------------------|--------------------------|---|
| `ShellRenderer` | `{STARTED, STREAMING}` | `category == SHELL` | `ShellOutputRenderer` (different class) |
| `StreamingCodeRenderer` | `{STARTED, STREAMING}` | `category == CODE` | `CodeRenderer` (ABC tier) |
| `FileRenderer` | `{STARTED, STREAMING}` | `category == FILE` | none — diff/syntax handled by Phase C `DiffRenderer`/`CodeRenderer` |
| `StreamingSearchRenderer` | `{STARTED, STREAMING}` | `category == SEARCH` | `SearchRenderer` (ABC tier) |
| `WebRenderer` | `{STARTED, STREAMING}` | `category == WEB` | none |
| `AgentRenderer` | `{STARTED, STREAMING}` | `category == AGENT` | none |
| `TextRenderer` | `{STARTED, STREAMING}` | `category == UNKNOWN` | `FallbackRenderer` (Phase C catch-all) |
| `MCPBodyRenderer` | `{STARTED, STREAMING}` | `category == MCP` | none |
| `PlainBodyRenderer` | `{STARTED, STREAMING}` | `False` (never matches; fallback only) | n/a |

### Tests (7)

- `test_streaming_classes_inherit_body_renderer` — `issubclass(ShellRenderer, BodyRenderer) is True` for all 9 streaming classes
- `test_streaming_classes_accept_streaming_phase` — for each of the 8 category-bound streaming classes, `accepts(STREAMING, DEFAULT) is True` and `accepts(STARTED, DEFAULT) is True`
- `test_streaming_classes_reject_completing_done` — `ShellRenderer.accepts(COMPLETING, DEFAULT) is False`; same for `DONE` (Phase C is reserved for ABC-tier renderers)
- `test_streaming_can_render_keys_on_category` — for each of the 8, build a `ToolPayload` with matching/mismatching category; `can_render` returns `True` only on match
- `test_plain_body_renderer_can_render_returns_false` — `PlainBodyRenderer.can_render(any_cls, any_payload) is False`
- `test_streaming_code_renderer_renamed` — `from hermes_cli.tui.body_renderers.streaming import StreamingCodeRenderer` succeeds; the old name `streaming.CodeRenderer` no longer resolves to the streaming class (it now resolves to nothing — `AttributeError`)
- `test_streaming_search_renderer_renamed` — same as above for `StreamingSearchRenderer`

---

## R-2B-3 — `pick_renderer` routes streaming through `REGISTRY` with category fallback

### Problem

`pick_renderer` today expects a meaningful `ClassificationResult` — a
classifier ran, produced `kind`/`confidence`, and the registry walks
candidates by confidence. During `STREAMING`, no classification has fired
yet (classifier runs at `COMPLETING`, see Move 3 spec). The current Phase C
selection rules (Rule 1: SHELL short-circuit, Rule 3: confidence > 0.5) all
short-circuit before category-based dispatch.

The streaming hierarchy works around this by ignoring classification and
keying purely on `ToolCategory`. The fold has to give `pick_renderer` an
equivalent path for the no-classification case.

### Fix

Add a category-fallback rule that fires before existing rules **only when
phase ∈ accepted streaming phases**. The rule walks `REGISTRY` and returns
the first renderer whose `accepts(phase, density)` and `can_render(cls,
payload)` both return `True`. Because streaming renderers' `can_render`
keys on `payload.category`, this gives the same one-class-per-category
behaviour `for_category` did.

For Phase C the existing rules are unchanged — the new branch is
guarded by phase membership in a new module-level constant
`_STREAMING_PHASES = {ToolCallState.STARTED, ToolCallState.STREAMING}`.

`PlainBodyRenderer` is the streaming-tier last resort: after the loop
exhausts all REGISTRY entries without a match, the streaming branch
force-returns `PlainBodyRenderer` directly — it is NOT in `REGISTRY`
(its `can_render` always returns `False`, so including it would be
misleading; Phase C would also skip it since `accepted_phases` excludes
`COMPLETING`/`DONE`). The force-return is the only code path that reaches
it.

```python
# hermes_cli/tui/body_renderers/__init__.py
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.body_renderers.streaming import (
    StreamingBodyRenderer,        # = BodyRenderer alias (after R-2B-5)
    PlainBodyRenderer,
    ShellRenderer,
    StreamingCodeRenderer,
    FileRenderer,
    StreamingSearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
    _STREAMING_PHASES,            # single source of truth — defined in streaming.py
)

REGISTRY: list[type[BodyRenderer]] = [
    # Phase C — high-specificity first
    DiffRenderer,
    JsonRenderer,
    SearchRenderer,
    TableRenderer,
    CodeRenderer,
    LogRenderer,
    ShellOutputRenderer,
    EmptyStateRenderer,
    FallbackRenderer,
    # Streaming-tier — category-keyed, order does not matter (no two match same category)
    ShellRenderer,
    StreamingCodeRenderer,
    FileRenderer,
    StreamingSearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
    # PlainBodyRenderer intentionally NOT in REGISTRY: its can_render always
    # returns False, so the walk never selects it. The streaming branch
    # force-returns it directly after exhausting the walk. Phase C never
    # reaches it because accepted_phases excludes COMPLETING/DONE.
]


def pick_renderer(
    cls_result: "ClassificationResult",
    payload: "ToolPayload",
    *,
    phase: ToolCallState,
    density: DensityTier,
) -> type[BodyRenderer]:
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ResultKind

    # Streaming branch — runs when phase says we are still receiving lines.
    # Classification is typically empty/UNKNOWN here; key on category instead.
    if phase in _STREAMING_PHASES:
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r
        # Exhausted: fall through to PlainBodyRenderer (which accepts
        # streaming phases via accepted_phases but can_render==False).
        # Force-return rather than NoneType: PlainBodyRenderer is registered
        # specifically as the streaming-tier last resort.
        return PlainBodyRenderer

    # Phase C branch — existing R-2A-2 logic, unchanged.
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
        if cls_result.kind == ResultKind.TEXT or cls_result.confidence < 0.8:
            if ShellOutputRenderer.accepts(phase, density):
                return ShellOutputRenderer

    if cls_result.kind == ResultKind.EMPTY and EmptyStateRenderer.accepts(phase, density):
        return EmptyStateRenderer

    if cls_result.confidence > 0.5 and cls_result.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
        if cls_result.confidence < 0.7:
            object.__setattr__(cls_result, "_low_confidence_disclosed", True)
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r

    return FallbackRenderer
```

The Phase C walk picks up `accepts()` filtering from R-2A-2. Streaming
renderers' `accepts` rejects `COMPLETING`/`DONE`, so they cannot leak into
Phase C selection — even though they share `REGISTRY` with the ABC tier.

### Behavior table

| `phase` | `payload.category` | `cls_result` (typical at this phase) | Selected renderer |
|---------|---------------------|---------------------------------------|--------------------|
| `STREAMING` | `SHELL` | `(UNKNOWN, 0.0)` | `ShellRenderer` (streaming tier) |
| `STREAMING` | `CODE` | `(UNKNOWN, 0.0)` | `StreamingCodeRenderer` |
| `STREAMING` | `FILE` | `(UNKNOWN, 0.0)` | `FileRenderer` |
| `STREAMING` | `SEARCH` | `(UNKNOWN, 0.0)` | `StreamingSearchRenderer` |
| `STREAMING` | `WEB` | `(UNKNOWN, 0.0)` | `WebRenderer` |
| `STREAMING` | `AGENT` | `(UNKNOWN, 0.0)` | `AgentRenderer` |
| `STREAMING` | `MCP` | `(UNKNOWN, 0.0)` | `MCPBodyRenderer` |
| `STREAMING` | `UNKNOWN` | `(UNKNOWN, 0.0)` | `TextRenderer` |
| `STREAMING` | hypothetical-new-category | `(UNKNOWN, 0.0)` | `PlainBodyRenderer` (no class matched) |
| `COMPLETING` | `SHELL` | `(TEXT, 1.0)` | `ShellOutputRenderer` (Phase C, unchanged) |
| `COMPLETING` | `FILE` | `(JSON, 0.9)` | `JsonRenderer` (Phase C, unchanged) |
| `STARTED` | `SHELL` | `(UNKNOWN, 0.0)` | `ShellRenderer` (same as STREAMING — `_STREAMING_PHASES` covers both) |

### Tests (10)

- `test_streaming_phase_routes_to_streaming_tier_for_shell` — `pick_renderer(empty_cls, shell_payload, phase=STREAMING, density=DEFAULT) is ShellRenderer`
- `test_streaming_phase_routes_for_each_category` — parameterised over 8 categories; each returns the corresponding streaming renderer
- `test_streaming_phase_unknown_category_falls_back_to_plain` — payload with a hypothetical category (use `unittest.mock.sentinel`); returns `PlainBodyRenderer`
- `test_streaming_phase_started_same_as_streaming` — `pick_renderer(empty_cls, shell_payload, phase=STARTED, density=DEFAULT) is ShellRenderer`
- `test_streaming_phase_ignores_classification` — `cls_result=(JSON, 1.0)` with `category=SHELL` and `phase=STREAMING` still returns `ShellRenderer` (streaming branch keys on category, not classification)
- `test_completing_phase_unchanged_routing` — for every fixture in 2a's regression set, `pick_renderer(cls, payload, phase=COMPLETING, density=DEFAULT)` returns the same class as 2a (no Phase C drift)
- `test_done_phase_unchanged_routing` — same as above for `phase=DONE`
- `test_streaming_renderer_not_picked_at_completing` — `ShellRenderer.accepts(COMPLETING, DEFAULT) is False`; calling `pick_renderer(cls_result, shell_payload, phase=COMPLETING, density=DEFAULT)` routes to the Phase C branch (streaming branch never entered), so the Phase C walk never invokes `can_render` on any streaming renderer; assert result is `ShellOutputRenderer`, not `ShellRenderer`
- `test_phase_c_fallback_unaffected_by_streaming_classes` — payload that no Phase C renderer can render at `phase=DONE` still returns `FallbackRenderer`, not any streaming class
- `test_registry_order_streaming_after_phase_c` — `REGISTRY.index(ShellRenderer) > REGISTRY.index(FallbackRenderer)` (streaming tier sits after all Phase C entries; `PlainBodyRenderer not in REGISTRY`)

---

## R-2B-4 — Migrate the four streaming call sites

### Problem

Four call sites still reach for `StreamingBodyRenderer.for_category(...)`:

1. `hermes_cli/tui/tool_blocks/_block.py:155` — `_render_diff_line` calls
   `for_category(ToolCategory.FILE).render_diff_line(plain)`.
2. `hermes_cli/tui/execute_code_block.py:290,341` — per-line Pygments
   highlight via `for_category(CODE).highlight_line` and full-body
   `for_category(CODE).finalize_code`.
3. `hermes_cli/tui/tool_panel/_footer.py:131` — footer pre-binds the
   renderer once at `__init__` via `for_category(category)`.
4. `hermes_cli/tui/write_file_block.py:177,263` — per-line streaming via
   `for_category(FILE).render_stream_line` and final
   `for_category(FILE).finalize`.

Each one assumes a single category-keyed renderer. After R-2B-3 the right
shape is `pick_renderer(empty_cls, payload, phase=STREAMING, density=...)`
which returns the same class because `can_render` is category-keyed.

### Fix

Replace each `for_category(category)` with a `pick_renderer` call. The
ClassificationResult passed at the streaming call site is an "empty"
result (`ResultKind.UNKNOWN`, confidence `0.0`) — the streaming branch in
R-2B-3 ignores classification, so any value works as long as it satisfies
the `ClassificationResult` dataclass shape. Provide a single
module-level constant `_STREAMING_EMPTY_CLS = ClassificationResult(
ResultKind.UNKNOWN, 0.0)` in `body_renderers/__init__.py` so all four
call sites share it.

Density is read from `ToolCallViewState` exactly as in 2a's R-2A-4 / R-2A-5:
`view = self._lookup_view_state()`; `density = view.density if view is
not None else DensityTier.DEFAULT`. Where the call site has no panel
context (e.g. `tool_blocks/_block.py` is a non-tool-panel block), default
to `DensityTier.DEFAULT`.

After the migration, callers invoke specialised methods directly on the
returned class. The registry guarantees the class has the method (because
`can_render` matched only on its category):

```python
# hermes_cli/tui/tool_blocks/_block.py — after fix
def _render_diff_line(self, plain: str) -> "Text | None":
    try:
        from hermes_cli.tui.body_renderers import (
            pick_renderer, _STREAMING_EMPTY_CLS, FileRenderer,
        )
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_payload import ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory

        payload = ToolPayload(
            tool_name="", category=ToolCategory.FILE, args={},
            input_display=None, output_raw="", line_count=0,
        )
        renderer_cls = pick_renderer(
            _STREAMING_EMPTY_CLS, payload,
            phase=ToolCallState.STREAMING, density=DensityTier.DEFAULT,
        )
        if not isinstance(renderer_cls, type) or not issubclass(renderer_cls, FileRenderer):
            return None
        return renderer_cls(payload, _STREAMING_EMPTY_CLS).render_diff_line(plain)
    except Exception:
        _log.exception("diff-line render failed")
        return None
```

`execute_code_block.py:290` (`_highlight_line`):

```python
from hermes_cli.tui.body_renderers import pick_renderer, _STREAMING_EMPTY_CLS
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_payload import ToolPayload
from hermes_cli.tui.tool_category import ToolCategory

payload = ToolPayload(
    tool_name="execute_code", category=ToolCategory.CODE,
    args={}, input_display=None, output_raw="", line_count=0,
)
renderer_cls = pick_renderer(
    _STREAMING_EMPTY_CLS, payload,
    phase=ToolCallState.STREAMING, density=DensityTier.DEFAULT,
)
return renderer_cls(payload, _STREAMING_EMPTY_CLS).highlight_line(line, theme)
```

(Same shape for `finalize_code` and `_footer.py` and `write_file_block.py`
— mechanical port. `_footer.py` keeps the renderer cached on `self._renderer`
exactly as today; the only change is the construction site.)

The `isinstance(..., FileRenderer)` guard in `_block.py` (and equivalent
guards at the other three sites) is defensive: if a future registry change
causes `pick_renderer` to return something other than a `FileRenderer` for
a `FILE`-category streaming payload, the call site degrades gracefully
rather than blowing up on an undefined `render_diff_line`. Log via
`_log.exception` (for `try/except Exception`) — silent degradation is
project-rule-violating.

### Behavior table

| Call site | Pre-spec selection | Post-spec selection | Specialised method invoked |
|-----------|---------------------|----------------------|----------------------------|
| `tool_blocks/_block.py:_render_diff_line` | `for_category(FILE)` → `FileRenderer` | `pick_renderer(empty, file_payload, STREAMING, ?density)` → `FileRenderer` | `render_diff_line` |
| `execute_code_block.py:_highlight_line` | `for_category(CODE)` → `StreamingCodeRenderer` (was `CodeRenderer`) | `pick_renderer(empty, code_payload, STREAMING, ?density)` → `StreamingCodeRenderer` | `highlight_line` |
| `execute_code_block.py:finalize_code` | `for_category(CODE)` → `StreamingCodeRenderer` | `pick_renderer(empty, code_payload, COMPLETING, ?density)` → still `StreamingCodeRenderer` (accepted_phases includes STREAMING but **not** COMPLETING — see Open Issue 1) | `finalize_code` |
| `tool_panel/_footer.py:__init__` | `for_category(self._category)` once | `pick_renderer(empty, category_payload, STREAMING, density)` once | `render_stream_line` / `preview` |
| `write_file_block.py:_consume_pacer_line` | `for_category(FILE)` → `FileRenderer` | `pick_renderer(empty, file_payload, STREAMING, density)` → `FileRenderer` | `render_stream_line` |
| `write_file_block.py:_rehighlight_body` | `for_category(FILE)` → `FileRenderer` | `pick_renderer(empty, file_payload, COMPLETING, density)` (see Open Issue 1) | `finalize` |

### Open Issue 1 — `finalize_code` and `_rehighlight_body` phase

Both `execute_code_block.finalize_code` and `write_file_block._rehighlight_body`
fire **after streaming ends**. Conceptually they belong to `COMPLETING`.
But the streaming renderers' `accepted_phases` is `{STARTED, STREAMING}`,
so calling `pick_renderer(..., phase=COMPLETING, ...)` falls through to the
Phase C registry — which has no `FileRenderer`/`StreamingCodeRenderer`.

Two options:
- **(A)** Widen `accepted_phases` on `FileRenderer`/`StreamingCodeRenderer`
  to `{STARTED, STREAMING, COMPLETING}`. Drives both call sites through
  the same path. Risk: low — it just means Phase C's `pick_renderer` can
  now return these classes, and the existing `_completion._maybe_swap_renderer`
  logic (R-2A-4) doesn't care which class it gets back as long as it's a
  `BodyRenderer`. But: the Phase C SHELL/EMPTY/confidence rules already
  return early for these payloads; the only way `FileRenderer` would be
  picked is if some other Phase C renderer's `can_render` returned `False`
  and `FileRenderer.can_render` (category=FILE) returned `True` first. That
  could shift Phase C selection.
- **(B)** Keep `accepted_phases = {STARTED, STREAMING}`. Have the two
  finalize call sites pass `phase=ToolCallState.STREAMING` explicitly even
  though the call fires post-stream. The selector returns the right class;
  the actual lifecycle phase is irrelevant to the registry lookup at the
  call site.

Pick **(B)**. Reasons: keeps Phase C selection identical to 2a; the
`phase` argument to `pick_renderer` is documented as "what tier of
renderer do you want?", not "where am I in the lifecycle?" Two distinct
concepts that 2a and 2b both pretend are the same. Surfacing this in
docstring and naming is follow-up work — out of scope here.

Spec deliverable: docstring update on `pick_renderer` clarifying that
`phase` selects the renderer tier, not the call-site lifecycle position.

### Tests (12)

- `test_block_render_diff_line_uses_pick_renderer` — patch `pick_renderer` with a capture; `_block._render_diff_line("+ foo")` invokes it once with `phase=STREAMING`, `category=FILE`
- `test_block_render_diff_line_returns_text_on_match` — real `pick_renderer`; returns `Text` instance equal to `FileRenderer().render_diff_line("+ foo")`
- `test_block_render_diff_line_logs_on_failure` — `pick_renderer` raises; `_log.exception` called; method returns `None`
- `test_execute_code_highlight_line_uses_pick_renderer` — patch capture; `_highlight_line("x = 1")` invokes `pick_renderer` with `category=CODE`, `phase=STREAMING`
- `test_execute_code_finalize_code_uses_pick_renderer` — `finalize_code("def f():\n    return 1")` invokes `pick_renderer` with `phase=STREAMING` (per Open Issue 1), `category=CODE`
- `test_footer_init_uses_pick_renderer` — `BodyPane(block=stub, category=ToolCategory.FILE)` constructs renderer via `pick_renderer`; `self._renderer` is `FileRenderer` instance
- `test_footer_init_no_category_renderer_is_none` — `BodyPane(block=stub, category=None)` → `self._renderer is None` (existing behaviour preserved)
- `test_footer_init_falls_back_to_plain_on_failure` — patch `pick_renderer` to raise; `_renderer` is `PlainBodyRenderer` instance, `_renderer_degraded is True`
- `test_write_file_consume_pacer_uses_pick_renderer` — `_consume_pacer_line("import os")` invokes `pick_renderer` with `category=FILE`, `phase=STREAMING`
- `test_write_file_rehighlight_uses_pick_renderer` — `_rehighlight_body()` invokes `pick_renderer` with `phase=STREAMING` (Open Issue 1); the existing `lang=` kwarg is passed as `renderer_cls(payload, _STREAMING_EMPTY_CLS).finalize(all_plain, lang=self._lang)` and flows through `finalize`'s `**kwargs` to the underlying syntax highlighter unchanged
- `test_write_file_density_from_view_state` — patch `_lookup_view_state` to return view with `density=COMPACT`; captured `pick_renderer` kwargs include `density=COMPACT`
- `test_write_file_density_default_when_no_view_state` — `_lookup_view_state` returns `None`; captured kwargs include `density=DEFAULT`

---

## R-2B-5 — Delete `for_category`, `_RENDERERS`, and lazy-init shim

### Problem

`StreamingBodyRenderer.for_category` and the `_RENDERERS` /
`_ensure_renderers` / `_lazy_for_category` machinery in
`body_renderers/streaming.py:632-668` are dead after R-2B-4 lands. Leaving
them creates a second selection path that competes with `pick_renderer`
and rots silently.

```python
# hermes_cli/tui/body_renderers/streaming.py:632-668 — to delete
def _build_renderers(): ...
_RENDERERS: dict = {}
def _ensure_renderers(): ...
_orig_for_category = StreamingBodyRenderer.for_category.__func__
@classmethod
def _lazy_for_category(cls, category): ...
StreamingBodyRenderer.for_category = _lazy_for_category
```

### Fix

Four changes in one commit:

1. Delete `_RENDERERS`, `_build_renderers`, `_ensure_renderers`,
   `_orig_for_category`, `_lazy_for_category`, and the
   `StreamingBodyRenderer.for_category = _lazy_for_category` assignment
   (the monkey-patch block at lines 632–668).
2. Delete the `for_category` classmethod body from `class StreamingBodyRenderer`.
3. Delete the `_CACHE` class attribute from `StreamingBodyRenderer`.
4. **Replace the now-empty `StreamingBodyRenderer` class body with the alias**:
   `StreamingBodyRenderer = BodyRenderer`. This must happen in the same
   commit as steps 1–3; introducing the alias while the monkey-patch block
   is present causes an import-time `AttributeError` (see R-2B-2 constraint).

The alias lets out-of-tree importers of `StreamingBodyRenderer` survive
until they migrate. Remove when all in-tree callers import `BodyRenderer`
directly (verified by the R-2B-5 grep sweep below).

### Tests (6)

- `test_for_category_removed` — `hasattr(StreamingBodyRenderer, "for_category") is False`
- `test_renderers_dict_removed` — `from hermes_cli.tui.body_renderers.streaming import _RENDERERS` raises `ImportError`
- `test_no_for_category_callers` — `subprocess.run(["grep", "-RIn", "--include=*.py", "for_category", "hermes_cli/", "tests/"], cwd=repo_root, capture_output=True)` returns exit code 1 (no matches); `repo_root` is resolved relative to the test file via `pathlib.Path(__file__).parents[2]`
- `test_streaming_body_renderer_alias_still_works` — `from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer; assert StreamingBodyRenderer is BodyRenderer` (compat preserved; this test belongs here, not in R-2B-2, because the alias is created in this commit)
- `test_cache_class_attribute_removed` — `hasattr(StreamingBodyRenderer, "_CACHE") is False`
- `test_build_renderers_removed` — `from hermes_cli.tui.body_renderers.streaming import _build_renderers` raises `ImportError`

---

## R-2B-6 — Existing tests sweep

### Problem

Tests that exercise the streaming hierarchy directly call `for_category` or
import `StreamingBodyRenderer` subclasses by name. After this spec they
must use `pick_renderer` or the new class names.

Discovery sweep (run during spec authoring):

```bash
grep -RIn "StreamingBodyRenderer\|for_category\|streaming.CodeRenderer\|streaming.SearchRenderer" tests/tui/
```

Hits live in (at minimum):
- `tests/tui/test_body_renderer.py`
- `tests/tui/test_body_renderers.py`
- `tests/tui/test_tool_panel.py`
- `tests/tui/test_ux_phase1.py`
- any test fixture that builds a streaming renderer directly

### Fix

Mechanical sweep:

- Replace `StreamingBodyRenderer.for_category(cat)` with
  `pick_renderer(_STREAMING_EMPTY_CLS, payload_with_cat, phase=STREAMING, density=DEFAULT)`
- Replace `from hermes_cli.tui.body_renderers.streaming import CodeRenderer` with `StreamingCodeRenderer`; same for `SearchRenderer` → `StreamingSearchRenderer`
- Tests that construct streaming renderers directly via `ShellRenderer()` etc. now must pass `(payload, cls_result)` because `BodyRenderer.__init__` requires them. Wrap with `from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS` and a stub `ToolPayload`.

This is one editor sweep per test file. No new test logic.

### Tests (4 — sweep verification, not new behaviour)

- `test_test_body_renderer_passes` — subprocess integration test: `subprocess.run(["python", "-m", "pytest", "-q", "tests/tui/test_body_renderer.py"], cwd=repo_root, ...)` returns exit code 0; mark with `@pytest.mark.slow` to exclude from default runs
- `test_test_body_renderers_passes` — same for `tests/tui/test_body_renderers.py`; mark `@pytest.mark.slow`
- `test_no_remaining_for_category_in_tests` — `subprocess.run(["grep", "-RIn", "--include=*.py", "for_category", "tests/tui/"], cwd=repo_root, capture_output=True)` returns exit code 1 (no matches)
- `test_no_remaining_streaming_dot_coderenderer_in_tests` — `subprocess.run(["grep", "-RIn", "--include=*.py", r"streaming\.CodeRenderer\|streaming\.SearchRenderer", "tests/tui/"], ...)` returns exit code 1

---

## Implementation order

1. **R-2B-1** first — adds streaming-protocol methods to `BodyRenderer`
   ABC. Does not change any behaviour because no existing renderer's
   `accepted_phases` includes `STREAMING` yet. Lands as no-op refactor.
2. **R-2B-2** second — streaming subclasses become `BodyRenderer`
   subclasses (inheritance base changes from `StreamingBodyRenderer` →
   `BodyRenderer`). `StreamingBodyRenderer` class and its `for_category`
   monkey-patch are **left untouched**; both selection paths exist in
   parallel. Phase C registry still skips streaming classes because they
   reject `COMPLETING`/`DONE`. The `StreamingBodyRenderer = BodyRenderer`
   alias is NOT created here — that happens in R-2B-5.
3. **R-2B-3** third — `pick_renderer` gains the streaming branch.
   `for_category` callers still use the old path; new path is dormant.
   Tests in R-2B-3 prove it works without touching existing call sites.
4. **R-2B-4** fourth — migrate the four call sites. After this commit
   `for_category` has no in-tree callers but is still alive as a function.
5. **R-2B-5** fifth — in one commit: delete `for_category`, the monkey-patch
   block, `_CACHE`, and all lazy-init machinery; then replace the now-empty
   `StreamingBodyRenderer` class with `StreamingBodyRenderer = BodyRenderer`.
   These deletions and the alias creation must be a single atomic commit —
   splitting them would cause an import-time crash in the intermediate state.
6. **R-2B-6** in the same PR as 2B-4 — test sweep so CI is green at every
   commit boundary.

The 2-3-4-5 sequence is the dangerous part: 2B-3 and 2B-4 must ship in
separate commits but the same PR (otherwise main is broken between them).
2B-5 is a safe follow-up commit in the same PR.

---

## Non-goals (explicit)

- **No new streaming renderers.** Eight existing categories, eight
  streaming renderers — no new ones added here.
- **No density-aware streaming behaviour.** All streaming renderers'
  `accepts(STREAMING, density)` returns `True` for every density tier.
  Tier-aware streaming (e.g. `StreamingCodeRenderer` skipping Pygments at
  COMPACT) is a follow-up spec.
- **No classifier-during-streaming.** Streaming-time selection still keys
  on `payload.category`. Running classification mid-stream to refine
  selection is a separate move (Move 4 territory).
- **No removal of specialised methods** like `render_diff_line`,
  `render_code_line`, `finalize_code`, `highlight_line`. They stay where
  they are; callers reach them through the class returned by
  `pick_renderer`.
- **No widening of `accepted_phases` on Phase C renderers.** They keep
  `{COMPLETING, DONE}`. Streaming and Phase C remain disjoint at the phase
  axis.

---

## Risk

Medium-high — this is the riskiest of the four moves, exactly as the
consolidation plan flagged.

Mitigations:

- Eight streaming renderers × `can_render(category)` = eight independent
  one-line predicates. Bugs are localised.
- R-2B-3 streaming-branch fallback to `PlainBodyRenderer` matches today's
  behaviour for the unknown-category case (`for_category` already returned
  `TextRenderer` for `UNKNOWN`; `PlainBodyRenderer` is the equivalent
  catch-all).
- Phase C selection is unchanged because streaming renderers reject
  `COMPLETING`/`DONE` in `accepted_phases`. R-2B-3 test
  `test_completing_phase_unchanged_routing` parameterised over the 2a
  fixture set is the contract.
- `StreamingBodyRenderer` name alias means out-of-tree forks survive the
  rename until all in-tree importers reference `BodyRenderer` directly
  (tracked in the R-2B-5 grep sweep).
- Two name collisions (`CodeRenderer`, `SearchRenderer`) resolved by
  rename — explicit, grep-able, no hidden type clash.

The class-rename in R-2B-2 is the part most likely to bite: any test or
caller importing `from hermes_cli.tui.body_renderers.streaming import
CodeRenderer` will silently get the wrong class (the ABC tier sibling
re-exported from `body_renderers/code.py` has the same name — but only if
the import resolves through `__init__.py`; a direct `from .streaming import
CodeRenderer` will simply `ImportError`). R-2B-6 sweep covers this.

---

## Test file layout

```python
# tests/tui/test_renderer_registry_streaming.py

class TestStreamingProtocolDefaults:    ...   #  5 tests  (R-2B-1)
class TestStreamingClassesAsBodyRenderer: ... #  7 tests  (R-2B-2)
class TestPickRendererStreamingBranch:  ...   # 10 tests  (R-2B-3)
class TestCallSiteMigration:             ...  # 12 tests  (R-2B-4)
class TestForCategoryRemoval:            ...  #  6 tests  (R-2B-5; includes alias test)
class TestExistingTestSweep:             ...  #  4 tests  (R-2B-6 — meta)
# Total: 44 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` for view-state stubs,
real `ToolPayload` / `ClassificationResult` dataclasses (cheap to
construct), and real `pick_renderer` invocation. The four call-site tests
in `TestCallSiteMigration` mount the relevant block (`ExecuteCodeBlock`,
`WriteFileBlock`, `BodyPane`) under `pilot` only when the call happens
from a Textual lifecycle hook; pure-function call sites
(`_render_diff_line`) are tested without a mounted DOM.
