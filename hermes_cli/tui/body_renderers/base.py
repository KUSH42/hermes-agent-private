"""BodyRenderer abstract base class — Phase C."""
from __future__ import annotations

import logging
import math
from numbers import Real
import traceback
from abc import ABC, abstractmethod
from typing import ClassVar, Literal, TYPE_CHECKING

from hermes_cli.tui.tool_panel.density import DensityTier

_log = logging.getLogger(__name__)
_TOOL_DENIED_FG_FALLBACK = "#ff6b6b"  # il-hex-1-exempt: APV-DM-2 fallback; mirrors COMPONENT_VAR_DEFAULTS["tool-denied-fg"].default

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload
    from textual.widget import Widget
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState
    from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
    from rich.console import ConsoleRenderable
    from rich.text import Text


def priority_indices(count: int, keep_count: int, scores=None) -> list[int]:
    """Select highest scores with stable ties, then restore source order."""
    if scores is not None:
        if len(scores) != count or any(
            not isinstance(score, Real) or not math.isfinite(score) for score in scores
        ):
            raise ValueError("scores must contain one finite number per candidate")
        ranked = sorted(range(count), key=lambda index: scores[index], reverse=True)
    else:
        ranked = list(range(count))
    return sorted(ranked[:max(0, min(count, keep_count))])


def tail_indices(count: int, keep_count: int) -> list[int]:
    """Keep the newest candidates under the shared tail-bias contract."""
    return list(range(max(0, count - max(0, keep_count)), count))


def web_omission_marker(entries: int, malformed: int = 0, fields: int = 0,
                        *, width: int, snippet_rows: int = 0,
                        pages: bool = False, page_errors: int = 0,
                        content_rows: int = 0, error_rows: int = 0) -> str:
    """Own web omission wording; shorten labels before numeric counts."""
    from rich.cells import cell_len
    from hermes_cli.tui.body_renderers._grammar import GLYPH_ELLIPSIS, GLYPH_META_SEP
    from hermes_cli.tui.web_result_model import NO_PAGES, NO_RESULTS
    unit = "pages" if pages else "results"
    parts = [f"{GLYPH_ELLIPSIS}+{entries} {unit} omitted"] if entries else []
    if page_errors:
        parts.append(f"{page_errors} page errors")
    if malformed:
        parts.append(f"{malformed} malformed")
    if fields:
        parts.append(f"{fields} field{'s' if fields != 1 else ''} omitted")
    if snippet_rows:
        parts.append(f"{GLYPH_ELLIPSIS}+{snippet_rows} snippet rows omitted")
    if content_rows:
        parts.append(f"{GLYPH_ELLIPSIS}+{content_rows} content rows omitted")
    if error_rows:
        parts.append(f"{GLYPH_ELLIPSIS}+{error_rows} error rows omitted")
    if not entries and not snippet_rows and not content_rows and not error_rows:
        parts.insert(0, NO_PAGES if pages else NO_RESULTS)
    marker = f" {GLYPH_META_SEP} ".join(parts)
    if cell_len(marker) > width:
        marker = marker.replace("results omitted", "omitted").replace("snippet rows omitted", "rows omitted")
        marker = marker.replace("content rows omitted", "rows omitted").replace("error rows omitted", "error rows")
    if cell_len(marker) > width:
        marker = marker.replace("malformed", "bad").replace("fields omitted", "fields").replace("field omitted", "field")
    return marker


class BodyRenderer(ABC):
    kind: ClassVar["ResultKind"]
    supports_streaming: ClassVar[bool] = False  # streaming-tier subclasses override to True; see _STREAMING_TIER_RENDERERS
    truncation_bias: ClassVar[Literal["head", "tail", "priority", "hunk-aware"]] = "tail"
    kind_icon: ClassVar[str] = "⬜"

    # Phases at which this renderer is willing to be picked. Subclasses may
    # override to narrow further; empty frozenset means {COMPLETING, DONE}.
    accepted_phases: ClassVar[frozenset["ToolCallState"]] = frozenset()

    # AUD8-SNP H-SNP-1: per-renderer _visible_cap override. None means
    # "inherit the block's configured default". Non-None values are written
    # to StreamingToolBlock._visible_cap by _swap_renderer before build_widget().
    visible_cap_override: ClassVar[int | None] = None

    # APV-OP-3: True when this renderer has a proposed-content preview (FileRenderer only).
    previewable: ClassVar[bool] = False

    @classmethod
    def accepts(cls, phase: "ToolCallState", density: "DensityTier") -> bool:
        """Return True iff this renderer is willing to render at (phase, density).

        Default policy: accept any phase in {COMPLETING, DONE} at any density.
        Override accepted_phases to widen; override accepts() to add density logic.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        allowed = cls.accepted_phases or frozenset({ToolCallState.COMPLETING, ToolCallState.DONE})
        return phase in allowed

    def __init__(
        self,
        payload: "ToolPayload | None" = None,
        cls_result: "ClassificationResult | None" = None,
        *,
        app=None,
        decision: "LayoutDecision | None" = None,
        view_state: "ToolCallViewState | None" = None,
    ) -> None:
        self.payload = payload  # type: ignore[assignment]
        self.cls_result = cls_result  # type: ignore[assignment]
        self._app = app
        self._decision = decision
        self._view_state = view_state
        self._colors: "SkinColors | None" = None

    @property
    def colors(self) -> "SkinColors":
        if self._colors is None:
            from hermes_cli.tui.body_renderers._grammar import SkinColors
            self._colors = SkinColors.from_app(self._app) if self._app else SkinColors._fallback()
        return self._colors

    def decision_or_default(
        self,
        *,
        phase: "ToolCallState",
        density: "DensityTier",
        width: int,
        has_footer_content: bool = False,
    ) -> "LayoutDecision":
        """Return the stored decision, or synthesise one from explicit args."""
        if self._decision is not None:
            return self._decision
        # DTH-2: post-DTH-1 _swap_renderer always threads decision. Hitting this
        # branch means construction bypassed _swap_renderer (tests, direct mounts,
        # legacy paths). Synthesise with reason="bypass-default" so the source
        # is traceable in logs.
        _log.warning(
            "%s.decision_or_default: bypassed _swap_renderer; synthesising decision. "
            "Caller stack:\n%s",
            type(self).__name__,
            "".join(traceback.format_stack(limit=6)),
        )
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
        return LayoutDecision(
            tier=density,
            footer_visible=has_footer_content,
            width=width,
            reason="bypass-default",
            clamp_rows=None,
        )

    @classmethod
    @abstractmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        ...

    @abstractmethod
    def build(self):
        """Returns Rich renderable. Called in worker for >200 lines."""
        ...

    def _user_forced_caption_renderable(self) -> "Text | None":
        """Return caption Text if this render was manually forced by the user, else None."""
        if not getattr(self.cls_result, "_user_forced", False):
            return None
        from hermes_cli.tui.body_renderers._grammar import user_forced_caption
        return user_forced_caption(self.cls_result.kind)

    def payload_row_count(self) -> int:
        """Line count of payload.output_raw, or 0 if empty."""
        return len((self.payload.output_raw or "").splitlines())

    def summary_line(
        self,
        *,
        density: "DensityTier | None" = None,
        cls_result: "ClassificationResult | None" = None,
    ) -> "str | None":
        """One-line COMPACT summary. Override per kind for richer signal.

        TB5-15: returns None when the renderer payload is empty; callers should
        fall back to the block's actual line count. '(no output)' is reserved
        for legitimately empty results and should not be used as a sentinel.
        """
        # Subclasses may use density and cls_result; base is intentionally generic.
        rows = self.payload_row_count()
        return f"({rows} rows)" if rows else None

    def _earlier_chip(self, n: int) -> str:
        return f"[muted]…{n} earlier[/muted]"

    def _later_chip(self, n: int) -> str:
        return f"[muted]…+{n} more[/muted]"

    def _apply_clamp(self, rows: "list[str]", clamp: int) -> "list[str]":
        if len(rows) <= clamp:
            return rows
        bias = self.truncation_bias
        if bias == "tail":
            return self._tail_clamp(rows, clamp)
        if bias == "head":
            kept = rows[: clamp - 1]
            return kept + [self._later_chip(len(rows) - len(kept))]
        if bias == "hunk-aware":
            return self._hunk_aware_clamp(rows, clamp)
        if bias == "priority":
            return self._priority_clamp(rows, clamp)
        return rows

    def _tail_clamp(self, rows: "list[str]", clamp: int) -> "list[str]":
        kept = [rows[index] for index in tail_indices(len(rows), clamp - 1)]
        return [self._earlier_chip(len(rows) - len(kept))] + kept

    def _hunk_aware_clamp(self, rows: "list[str]", clamp: int) -> "list[str]":
        hunk_starts = [i for i, r in enumerate(rows) if r.startswith("@@")]
        if not hunk_starts:
            return self._tail_clamp(rows, clamp)
        kept_from = len(rows)
        for hi in reversed(hunk_starts):
            candidate = rows[hi:]
            if len(candidate) + 1 <= clamp:
                kept_from = hi
            else:
                break
        elided_rows = rows[:kept_from]
        elided_hunks = sum(1 for r in elided_rows if r.startswith("@@"))
        chip = f"[muted]…+{elided_hunks} hunks (+{len(elided_rows)} lines)[/muted]"
        return [chip] + rows[kept_from:]

    def _priority_clamp(self, rows: "list[str]", clamp: int) -> "list[str]":
        scores = getattr(self, "_hit_scores", None) or None
        keep_n = clamp - 1
        kept = [rows[index] for index in priority_indices(len(rows), keep_n, scores)]
        suppressed = len(rows) - keep_n
        chip = f"[muted]…+{suppressed} hits[/muted]"
        return kept + [chip]

    def _render_denied_marker(self) -> "Text":
        """APV-DM-2: single-line denied indicator shown in place of result."""
        from rich.text import Text
        fg = _TOOL_DENIED_FG_FALLBACK
        if self._app is not None:
            try:
                fg = self._app.get_css_variables().get("tool-denied-fg", _TOOL_DENIED_FG_FALLBACK)
            except Exception:  # il-ex-1-exempt: best-effort skin lookup; fallback color is correct; intentional_fire_and_forget
                pass
        return Text("⊘ Denied by user", style=fg)

    def build_widget(self, density: "DensityTier | None" = None, clamp_rows: "int | None" = None) -> "Widget":
        """Override for renderers needing custom Widget (e.g. VirtualSearchList).
        Default: wraps build() in CopyableRichLog."""
        from hermes_cli.tui.widgets import CopyableRichLog
        rl = CopyableRichLog(highlight=False, markup=True)
        caption = self._user_forced_caption_renderable()
        if caption is not None:
            rl.write(caption)
        if getattr(self.cls_result, "_low_confidence_disclosed", False):
            rl.write(self._low_confidence_caption())
        # APV-DM-2: denied takes precedence over awaiting and normal result.
        if getattr(self._view_state, "denied", False):
            rl.write(self._render_denied_marker())
            return rl
        if clamp_rows is not None:
            rows = (self.payload.output_raw or "").splitlines()
            clamped = self._apply_clamp(rows, clamp_rows)
            from rich.text import Text
            rl.write(Text("\n".join(clamped)))
        else:
            rl.write(self.build())
        return rl

    def _low_confidence_caption(self) -> "Text":
        """Return low-confidence disclosure caption (concept M6). Event loop only."""
        from rich.text import Text
        return Text(
            f"⚠ low-confidence: {self.cls_result.kind.value} (press t to cycle)",  # il-glyph-exempt: pre-DSR literal
            style=self.colors.muted,
        )

    def refresh_incremental(self, chunk: str) -> None:
        raise NotImplementedError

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

    def clear_streaming_caption(self) -> None:
        """Terminal-transition hook. Override in renderers that own a streaming caption widget."""
        return

