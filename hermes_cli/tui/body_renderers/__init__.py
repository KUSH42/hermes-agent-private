"""Body renderer registry — unified Phase C + streaming.

pick_renderer() selects the most appropriate BodyRenderer subclass
based on ClassificationResult, ToolPayload, phase, and density.

Registry order (most to least specific):
  Phase C:   BrowserNavigateRenderer, BrowserSnapshotRenderer, DiffRenderer, BrowserConsoleRenderer, JsonRenderer, SearchRenderer,
             TableRenderer, CodeRenderer, LogRenderer, ShellOutputRenderer,
             EmptyStateRenderer, FallbackRenderer
  Streaming: ShellRenderer, StreamingCodeRenderer, FileRenderer,
             StreamingSearchRenderer, WebRenderer, AgentRenderer,
             TextRenderer, MCPBodyRenderer
  (PlainBodyRenderer is NOT in REGISTRY — can_render always False; reached
  only via force-return in the streaming branch after the walk exhausts.)

pick_renderer() phase argument selects the renderer tier, not the
lifecycle position of the caller. Streaming-tier callers that invoke
pick_renderer after streaming ends (e.g. finalize_code, _rehighlight_body)
should pass phase=STREAMING to stay in the streaming tier.
"""
from __future__ import annotations

import dataclasses
import logging
from enum import Enum
from typing import TYPE_CHECKING

_log = logging.getLogger(__name__)

class RendererKind(str, Enum):
    """User-selectable renderer kind for `t` / `Shift+T` keybinds (LL-4).  # il-glyph-exempt: pre-DSR literal

    Definition order is NOT relied on for cycle order — use RENDERER_KIND_CYCLE.
    """
    DIFF  = "diff"
    CODE  = "code"
    PLAIN = "plain"
    JSON  = "json"   # TB3-13: expanded to avoid collapse of structured kinds
    TABLE = "table"  # TB3-13
    LOG   = "log"    # TB3-13


# TB5-1: canonical cycle order — DIFF → CODE → PLAIN → JSON → TABLE → LOG → (repeat).
# All callers must iterate this tuple instead of list(RendererKind).
RENDERER_KIND_CYCLE: tuple = (
    RendererKind.DIFF, RendererKind.CODE, RendererKind.PLAIN,
    RendererKind.JSON, RendererKind.TABLE, RendererKind.LOG,
)


# ARC2-3: public re-exports from internal modules for cross-package imports
from hermes_cli.tui.body_renderers._grammar import (  # noqa: F401
    GLYPH_NO_DATA,
    GLYPH_ERROR,
    GLYPH_META_SEP,
    GLYPH_WARNING,
    glyph,
    SkinColors,
    build_rule,
    build_path_header,
)
from hermes_cli.tui.body_renderers._frame import BodyFrame  # noqa: F401

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.body_renderers.read_file import ReadFileRenderer
from hermes_cli.tui.body_renderers.skill import SkillRenderer
from hermes_cli.tui.body_renderers.web_search import WebSearchRenderer
from hermes_cli.tui.body_renderers.web_extract import WebExtractRenderer
from hermes_cli.tui.body_renderers.search import SearchRenderer
from hermes_cli.tui.body_renderers.diff import DiffRenderer
from hermes_cli.tui.body_renderers.json import JsonRenderer
from hermes_cli.tui.body_renderers.table import TableRenderer
from hermes_cli.tui.body_renderers.code import CodeRenderer
from hermes_cli.tui.body_renderers.log import LogRenderer
from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
from hermes_cli.tui.body_renderers.empty import EmptyStateRenderer
from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
from hermes_cli.tui.body_renderers.binary import BinaryRenderer
from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer

# Streaming-tier renderers — now BodyRenderer subclasses
from hermes_cli.tui.body_renderers.streaming import (
    StreamingBodyRenderer,
    PlainBodyRenderer,
    ShellRenderer,
    StreamingCodeRenderer,
    FileRenderer,
    StreamingSearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
    _STREAMING_PHASES,
)

from hermes_cli.tui.content_classifier import THRESHOLDS as _CONF
from hermes_cli.tui.tool_panel.density import DensityTier

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ClassificationResult, ToolPayload
    from hermes_cli.tui.services.tools import ToolCallState

# L-3: canonical streaming-tier tuple — single source of truth.
# REGISTRY is built by unpacking this below so classes are never listed twice.
# PlainBodyRenderer intentionally NOT here: its can_render always returns False,
# so the walk never selects it. The streaming branch force-returns it directly
# after exhausting the walk. Phase C never reaches it (accepted_phases excludes
# COMPLETING/DONE).
_STREAMING_TIER_RENDERERS: "tuple[type[BodyRenderer], ...]" = (
    SkillRenderer,             # tool_name-keyed; must precede AgentRenderer/MCPBodyRenderer
    ShellRenderer,
    StreamingCodeRenderer,
    FileRenderer,
    StreamingSearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
)

# Phase-C renderers in specificity order (high → low).
_PHASE_C_RENDERERS: "tuple[type[BodyRenderer], ...]" = (
    ReadFileRenderer,
    SkillRenderer,             # tool_name-keyed; must precede FallbackRenderer
    BrowserNavigateRenderer,   # must come before JsonRenderer
    BrowserSnapshotRenderer,   # must come before JsonRenderer
    DiffRenderer,
    BrowserConsoleRenderer,    # tool_name check; before JsonRenderer
    WebSearchRenderer,
    WebExtractRenderer,
    JsonRenderer,
    SearchRenderer,
    TableRenderer,
    CodeRenderer,
    LogRenderer,
    ShellOutputRenderer,
    EmptyStateRenderer,
    BinaryRenderer,
    FallbackRenderer,
)

REGISTRY: list[type[BodyRenderer]] = [
    *_PHASE_C_RENDERERS,
    *_STREAMING_TIER_RENDERERS,
]

# Sentinel ClassificationResult for streaming call sites where no classification
# has fired yet. The streaming branch in pick_renderer ignores classification
# and keys on payload.category, so any valid value works here.
def _make_streaming_empty_cls() -> "ClassificationResult":
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)

# Eagerly created — ClassificationResult is a simple frozen dataclass with no
# circular import risk at this point in the import chain.
_STREAMING_EMPTY_CLS = _make_streaming_empty_cls()


def _build_streaming_lookup() -> "dict":
    """TBM-6: build category→renderer map for the streaming branch.  # il-glyph-exempt: pre-DSR literal

    Each streaming-tier renderer's can_render checks payload.category == X for
    exactly one ToolCategory; probe once at import to avoid the per-chunk
    linear walk. Phase-C renderers (Fallback, ShellOutput, etc.) are excluded
    because their can_render is intentionally permissive.
    """
    from hermes_cli.tui.tool_category import ToolCategory as _TC
    result: dict = {}
    for cls in _STREAMING_TIER_RENDERERS:
        for cat in _TC:
            class _FakePayload:
                category = cat
            try:
                matched = cls.can_render(_STREAMING_EMPTY_CLS, _FakePayload())  # type: ignore[arg-type]
            except AttributeError as exc:
                # L-TB2-9: renderer probe needs more than `category` — surface as build error,
                # do not silently demote to PlainBodyRenderer.
                _log.warning(
                    "_build_streaming_lookup: %s.can_render for %r raised AttributeError "
                    "(probe payload only sets `category`)",
                    cls.__name__, cat,
                    exc_info=True,
                )
                matched = False
            except Exception:  # il-ex-1-exempt: non-Attribute probe failure is genuine no-match; safe to skip
                # best-effort probe: streaming renderers may raise on synthetic payload; treat as no-match
                _log.debug(
                    "_build_streaming_lookup: can_render probe for %s/%r raised; treated as no-match",
                    cls.__name__, cat, exc_info=True,
                )
                matched = False
            if matched:
                if cat in result:
                    raise RuntimeError(
                        f"_build_streaming_lookup: duplicate streaming renderer for {cat}: "
                        f"{result[cat].__name__} and {cls.__name__}"
                    )
                result[cat] = cls
                break
    return result


_STREAMING_RENDERER_BY_CATEGORY: "dict" = _build_streaming_lookup()


def pick_renderer(
    cls_result: "ClassificationResult",
    payload: "ToolPayload",
    *,
    phase: "ToolCallState",
    density: "DensityTier",
    user_kind_override: "ResultKind | None" = None,
) -> type[BodyRenderer]:
    """Select best renderer for (cls_result, payload, phase, density).  # il-glyph-exempt: pre-DSR literal

    The ``phase`` argument selects the renderer *tier*, not the lifecycle
    position of the caller. Callers that run after streaming ends but want
    a streaming-tier renderer (e.g. finalize_code, _rehighlight_body) should
    pass phase=STREAMING explicitly.

    Streaming branch (phase ∈ {STARTED, STREAMING}):
      Walk REGISTRY for the first renderer whose accepts() and can_render()
      both return True. Because streaming renderers key can_render on
      payload.category, giving the same one-class-per-category dispatch.
      If no match, force-return PlainBodyRenderer.

    Phase C branch (phase ∈ {COMPLETING, DONE}):
    1. SHELL category: TEXT kind or confidence < KIND_HIGH_CONFIDENCE → ShellOutputRenderer.
    2. EMPTY → EmptyStateRenderer.
    3. confidence > KIND_MIN_CONFIDENCE AND non-TEXT/EMPTY → try specialized renderer via accepts().
       disclosure band: stamp _low_confidence_disclosed flag for renderer notice.
    4. TEXT, low-confidence, or no match → FallbackRenderer.

    KO-2: when ``user_kind_override`` is set and ``phase`` is post-streaming,
    a synthetic high-confidence ClassificationResult replaces ``cls_result``
    for dispatch, AND Rules 1–2 (SHELL / EMPTY short-circuits) are bypassed
    so override→TEXT, override→CODE-on-SHELL, etc. are observable. The
    original ``cls_result`` (and the classifier's verdict on ``view.kind``)
    is left untouched.
    """
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult

    # Streaming branch — runs when phase says we are still receiving lines.
    # Classification is typically empty/UNKNOWN here; key on category instead.
    # Override has no effect here — renderer swap mid-stream would race the
    # render loop; takes effect once phase reaches COMPLETING/DONE.
    if phase in _STREAMING_PHASES:
        # TBM-6: O(1) category lookup; fall back to linear walk for any
        # category not in the prebuilt map (or non-hashable synthetic categories).
        try:
            cls = _STREAMING_RENDERER_BY_CATEGORY.get(payload.category)
        except TypeError:  # il-ex-1-exempt: unhashable category causes dict lookup failure; swallow is correct — cls=None triggers linear-walk path below
            _log.debug("pick_renderer: unhashable category %r; falling back to linear walk", payload.category, exc_info=True)
            cls = None
        if cls is not None and cls.accepts(phase, density):
            return cls
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r
        # Exhausted: no streaming renderer matched this category.
        return PlainBodyRenderer

    # KO-2: override path — synthesize high-confidence cls_eff, skip Rules 1–2,
    # walk REGISTRY for specialized renderer; fall through to Fallback for
    # TEXT/EMPTY (intentional) or unmatched kinds.
    if user_kind_override is not None:
        # KO-C: stamp a *copy* of cls_result so module-level singletons (e.g.
        # _STREAMING_EMPTY_CLS) are never mutated across tool calls (STREAMING-EMPTY-CLS-MUTABLE).
        try:
            cls_result = dataclasses.replace(cls_result)
            object.__setattr__(cls_result, "_user_forced", True)
        except (AttributeError, TypeError):  # il-ex-1-swallow: non-dataclass or already-set; stamp is best-effort
            pass
        cls_eff = ClassificationResult(
            kind=user_kind_override,
            confidence=1.0,
        )
        # KO-C: annotate user-forced renders so renderers can show disclosure caption
        object.__setattr__(cls_eff, "_user_forced", True)
        # TEXT and EMPTY short-circuit to FallbackRenderer — TEXT because
        # Fallback is the only legitimate plain-text target; EMPTY because
        # rendering an empty-state placeholder over real output on user
        # request would silently overwrite content.
        if cls_eff.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
            for r in REGISTRY:
                # M-TB2-3: tool_name-keyed renderers (SkillRenderer) bypass KIND comparison.
                if not getattr(r, "_kind_axis_keyed", True):
                    if r.can_render(cls_eff, payload):
                        return r
                    continue
                # KO-2 skip-list: FallbackRenderer.can_render → True for any
                # kind; ShellOutputRenderer matches any SHELL-category payload.
                # Without this filter, override would be silently caught by one
                # of them instead of the intended specialized renderer.
                # EmptyStateRenderer is NOT listed here — it only matches
                # EMPTY kind, so it participates correctly in the override walk.
                # If a future renderer has can_render → True unconditionally,
                # add it to this condition.
                if r is FallbackRenderer or r is ShellOutputRenderer:
                    continue
                if not r.accepts(phase, density):
                    continue
                if r.can_render(cls_eff, payload):
                    return r
        return FallbackRenderer

    # Phase C branch.

    # Pre-rule: tool-name-keyed renderers ALWAYS fire, regardless of kind.
    # These renderers key on tool_name (can_render checks tool name, not KIND axis)
    # and must supersede kind-axis classification for their specific tools.
    # Unlike the override-path tool-name-keyed walk (lines 283-289), this walk
    # also gates on accepts() — consistent with the kind-axis Rule 3 walk.
    for r in REGISTRY:
        if not getattr(r, "_kind_axis_keyed", True):
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r

    # Rule 1: SHELL — TEXT always stays; non-TEXT with low confidence stays too
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
        if cls_result.kind == ResultKind.TEXT or cls_result.confidence < _CONF["KIND_HIGH_CONFIDENCE"]:
            if ShellOutputRenderer.accepts(phase, density):
                return ShellOutputRenderer

    # Rule 2: EMPTY → EmptyStateRenderer
    if cls_result.kind == ResultKind.EMPTY and EmptyStateRenderer.accepts(phase, density):
        return EmptyStateRenderer

    # Rule 3: confidence > KIND_MIN_CONFIDENCE AND non-TEXT/EMPTY → try specialized renderer
    if cls_result.confidence > _CONF["KIND_MIN_CONFIDENCE"] and cls_result.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
        if cls_result.confidence < _CONF["KIND_DISCLOSURE_BAND_HIGH"]:
            # STR2-2: replace before stamp to avoid mutating a shared singleton
            cls_result = dataclasses.replace(cls_result)
            # Stamp disclosure flag — object.__setattr__ bypasses frozen=True
            object.__setattr__(cls_result, "_low_confidence_disclosed", True)
        for r in REGISTRY:
            if not r.accepts(phase, density):
                continue
            if r.can_render(cls_result, payload):
                return r

    # Rule 4: TEXT, low-confidence, or no match → FallbackRenderer
    return FallbackRenderer


__all__ = [
    # ARC2-3: public re-exports from internal modules
    "GLYPH_NO_DATA",
    "GLYPH_ERROR",
    "GLYPH_META_SEP",
    "GLYPH_WARNING",
    "glyph",
    "SkinColors",
    "build_rule",
    "build_path_header",
    "BodyFrame",
    # ABC (new build API) renderers
    "BodyRenderer",
    "ReadFileRenderer",
    "SkillRenderer",
    "BrowserNavigateRenderer",
    "BrowserSnapshotRenderer",
    "BrowserConsoleRenderer",
    "WebSearchRenderer",
    "WebExtractRenderer",
    "SearchRenderer",
    "DiffRenderer",
    "JsonRenderer",
    "TableRenderer",
    "CodeRenderer",
    "LogRenderer",
    "ShellOutputRenderer",
    "EmptyStateRenderer",
    "FallbackRenderer",
    "BinaryRenderer",
    "REGISTRY",
    "pick_renderer",
    "RendererKind",
    "_STREAMING_EMPTY_CLS",
    # Streaming-tier renderers
    "StreamingBodyRenderer",
    "PlainBodyRenderer",
    "ShellRenderer",
    "StreamingCodeRenderer",
    "FileRenderer",
    "StreamingSearchRenderer",
    "WebRenderer",
    "AgentRenderer",
    "TextRenderer",
    "MCPBodyRenderer",
]
