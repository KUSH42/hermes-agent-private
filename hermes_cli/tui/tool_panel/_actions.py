"""_ToolPanelActionsMixin — all keyboard action handlers for ToolPanel."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import logging
import sys
import time as _time
from pathlib import Path
from typing import TYPE_CHECKING, Any

_log = logging.getLogger(__name__)

from hermes_cli.tui.io_boundary import safe_open_url, safe_edit_cmd
from hermes_cli.tui.tool_panel.density import DensityTier
from ..transcript.copy import archive_copy

if TYPE_CHECKING:
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4
    from hermes_cli.tui.tool_payload import ResultKind


# TB-10: canonical kind cycle — single source of truth for both action cycle and label preview.
# Ordered cycle starting with None (revert to auto). Excludes TEXT (Fallback target) and
# EMPTY (meaningless override). Both _build_cycle_kinds and _next_kind_label read this tuple.
_CANONICAL_KIND_CYCLE: "tuple | None" = None


def _get_canonical_kind_cycle() -> "tuple":
    global _CANONICAL_KIND_CYCLE
    if _CANONICAL_KIND_CYCLE is None:
        from hermes_cli.tui.tool_payload import ResultKind
        _CANONICAL_KIND_CYCLE = (
            None,
            ResultKind.CODE,
            ResultKind.DIFF,
            ResultKind.SEARCH,
            ResultKind.LOG,
            ResultKind.JSON,
            ResultKind.TABLE,
        )
    return _CANONICAL_KIND_CYCLE


# TB-H2: KIND override cycle list — ordered cycle starting with None (revert).
# Delegates to _CANONICAL_KIND_CYCLE so action and label stay in sync (TB-10).
def _build_cycle_kinds() -> "list":
    return list(_get_canonical_kind_cycle())


def _next_kind(current: "ResultKind | None") -> "ResultKind | None":
    """Return the next KIND in the cycle after current, wrapping at end."""
    cycle = _get_canonical_kind_cycle()
    try:
        idx = cycle.index(current)
    except ValueError:  # il-ex-1-exempt: off-cycle value (e.g. EMPTY) snaps to idx=-1 → next=None; swallow is correct
        idx = -1
    return cycle[(idx + 1) % len(cycle)]

def _format_hint_render(key: str, label: str) -> str:
    """Return `[key]label`, truncated so the whole string is ≤14 chars."""
    full = f"[{key}]{label}"
    if len(full) <= 14:
        return full
    # Truncate label to fit; preserve `[key]` prefix and at least 1 label char.
    keep = max(1, 14 - len(key) - 2)
    return f"[{key}]{label[:keep]}"



# Debounce window to prevent rapid accidental double-press (150 ms).
_KIND_CYCLE_DEBOUNCE_S: float = 0.150

# States in which kind cycling is permitted (terminal / post-streaming).
_CYCLE_PERMITTED_STATES: frozenset = frozenset()


def _get_cycle_permitted_states() -> frozenset:
    global _CYCLE_PERMITTED_STATES
    if not _CYCLE_PERMITTED_STATES:
        from hermes_cli.tui.services.tools import ToolCallState
        _CYCLE_PERMITTED_STATES = frozenset({
            ToolCallState.COMPLETING,
            ToolCallState.DONE,
            ToolCallState.ERROR,
            ToolCallState.CANCELLED,
        })
    return _CYCLE_PERMITTED_STATES


# DC-1/DC-2: density cycle order (DEFAULT→COMPACT→TRACE→HERO→DEFAULT).
_DENSITY_CYCLE: "tuple | None" = None


def _density_cycle() -> "tuple":
    global _DENSITY_CYCLE
    if _DENSITY_CYCLE is None:
        _DENSITY_CYCLE = (
            DensityTier.DEFAULT,
            DensityTier.COMPACT,
            DensityTier.TRACE,
            DensityTier.HERO,
        )
    return _DENSITY_CYCLE


def _is_hero_row_legal(body_lines: int) -> bool:
    # DC-3: concept §H5 threshold — use THRESHOLDS dict as single source of truth.
    from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
    return body_lines >= THRESHOLDS["HERO_MIN_BODY_ROWS"]


def _next_legal_tier_static(
    start: "object",
    direction: int,
    body_lines: int,
) -> "object":
    """Skip HERO if row-budget forbids it; return nearest legal tier.

    direction: +1 = forward, -1 = reverse.
    Returns start if no legal tier found (all cycled without a legal candidate).
    """
    cycle = _density_cycle()
    try:
        idx = cycle.index(start)  # type: ignore[arg-type]
    except ValueError:  # il-ex-1-exempt: off-cycle tier resets to DEFAULT; snapping is correct
        return DensityTier.DEFAULT
    for _ in range(len(cycle)):
        idx = (idx + direction) % len(cycle)
        candidate = cycle[idx]
        if candidate != DensityTier.HERO or _is_hero_row_legal(body_lines):
            return candidate
        # HERO row-budget forbidden: skip and continue
    return start


class _ToolPanelActionsMixin:
    """Keyboard action handlers and their private helpers."""

    def build_renderer_payload(self) -> "Any":
        """Return current renderer input without using displayed copy text for web tools."""
        return _build_panel_payload(self)

    @staticmethod
    def _next_tier_in_cycle(current: "object") -> "object":
        """Advance to the next tier in the forward density cycle.  # il-glyph-exempt: pre-DSR literal

        Cycle: DEFAULT → COMPACT → TRACE → HERO → DEFAULT (concept §H5).
        Any tier outside the cycle resets to DEFAULT.
        """
        cycle = _density_cycle()
        try:
            idx = cycle.index(current)  # type: ignore[arg-type]
        except ValueError:  # il-ex-1-exempt: off-cycle tier resets to DEFAULT; snapping is correct
            return DensityTier.DEFAULT
        return cycle[(idx + 1) % len(cycle)]

    @staticmethod
    def _prev_tier_in_cycle(current: "object") -> "object":
        """Retreat one step in the density cycle (reverse of _next_tier_in_cycle).

        Any tier outside the cycle resets to DEFAULT.
        """
        cycle = _density_cycle()
        try:
            idx = cycle.index(current)  # type: ignore[arg-type]
        except ValueError:  # il-ex-1-exempt: off-cycle tier resets to DEFAULT; snapping is correct
            return DensityTier.DEFAULT
        return cycle[(idx - 1) % len(cycle)]

    def action_toggle_collapse(self) -> None:
        # R4-1A: binary toggle. COMPACT → DEFAULT (expand); anything else → COMPACT (collapse).
        from hermes_cli.tui.tool_panel.density import DensityInputs
        from hermes_cli.tui.services.tools import ToolCallState
        _resolver = getattr(self, "_resolver", None)  # type: ignore[attr-defined]
        _current_tier = getattr(_resolver, "tier", DensityTier.DEFAULT) if _resolver is not None else DensityTier.DEFAULT
        if _current_tier == DensityTier.COMPACT:
            _target = DensityTier.DEFAULT
            _label = "expanded"
        else:
            _target = DensityTier.COMPACT
            _label = "collapsed"
        self._user_override_tier = _target  # type: ignore[attr-defined]
        self._user_collapse_override = True  # type: ignore[attr-defined]
        self._auto_collapsed = False  # type: ignore[attr-defined]
        # TB-6: mirror write to view-state so override survives remount
        _lookup = getattr(self, "_lookup_view_state", lambda: None)
        _vs = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
        if _vs is not None:
            _vs.user_collapse_override = True
        if _resolver is not None:
            _phase = _vs.state if _vs is not None else ToolCallState.DONE
            _vs_kind = getattr(_vs, "kind", None) if _vs is not None else None
            _kind = _vs_kind.kind if _vs_kind is not None else None
            _w = getattr(getattr(self, "size", None), "width", 0)  # type: ignore[attr-defined]
            _inputs = DensityInputs(
                phase=_phase,
                is_error=bool(self._is_error()) if hasattr(self, "_is_error") else False,  # type: ignore[attr-defined]
                has_focus=False,
                user_scrolled_up=False,
                user_override=True,
                user_override_tier=_target,
                body_line_count=self._body_line_count() if hasattr(self, "_body_line_count") else 0,  # type: ignore[attr-defined]
                threshold=20,
                row_budget=None,
                kind=_kind,
                parent_clamp=getattr(self, "_parent_clamp_tier", None),  # type: ignore[attr-defined]
                is_streaming=False,
                width=_w,
            )
            try:
                _resolver.resolve(_inputs)
            except Exception:  # il-ex-1-exempt: resolver invocation best-effort; flash still fires
                _log.debug("action_toggle_collapse resolver.resolve failed", exc_info=True)
        self._flash_header(_label, tone="info")  # type: ignore[attr-defined]

    def action_open_primary(self) -> None:
        import os
        import shlex
        header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
        if header is not None and getattr(header, "_path_clickable", False) and header._full_path:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            try:
                self.app.ctx.open_path_action(header, header._full_path, opener, False)  # type: ignore[attr-defined]
                self._flash_header("opening…")
            except Exception:  # il-ex-1-exempt: open failure is safe; path may not be valid; intentional_fire_and_forget
                pass
            return
        paths = self._result_paths_for_action()
        if not paths:
            return
        target = paths[0]
        is_url = "://" in target
        editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")
        if editor and not is_url:
            safe_edit_cmd(
                self,
                shlex.split(editor),
                target,
                on_exit=lambda: self._flash_header("closed"),
                on_error=lambda exc: (
                    self._flash_header(
                        f"editor failed: {getattr(exc, 'reason', str(exc))}",
                        tone="error",
                    )
                    if self.is_mounted else None  # type: ignore[attr-defined]
                ),
            )
        else:
            self._flash_header("opening…")
            safe_open_url(
                self,
                target if is_url else Path(target).resolve().as_uri(),
                on_error=lambda exc: (
                    self._flash_header(f"could not open: {exc}", tone="error")
                    if self.is_mounted else None  # type: ignore[attr-defined]
                ),
            )

    def _result_paths_for_action(self) -> list[str]:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        paths: list[str] = []
        if rs is not None:
            for artifact in (rs.artifacts or ()):
                if artifact.kind in ("file", "url"):
                    paths.append(artifact.path_or_url)
        if not paths:
            paths = list(self._result_paths)  # type: ignore[attr-defined]
        return paths

    def _flash_header(self, msg: str, tone: str = "success") -> None:
        from hermes_cli.tui.services.feedback import NORMAL
        try:
            self.app.feedback.flash(  # type: ignore[attr-defined]
                f"tool-header::{self.id}",  # type: ignore[attr-defined]
                msg,
                duration=1.2,
                tone=tone,
                priority=NORMAL,
            )
        except Exception:  # il-ex-1-exempt: feedback service may not be attached; flash is optional; intentional_fire_and_forget
            pass

    def action_copy_body(self) -> None:
        if archive_copy(self.app, self):
            return
        text = self.copy_content()  # type: ignore[attr-defined]
        if not text:
            return
        self.app.theming.copy_text_with_hint(text)  # type: ignore[attr-defined]
        from hermes_cli.tui.streaming_microcopy import _human_size
        size = len(text.encode("utf-8"))
        size_suffix = f" ({_human_size(size)})" if size >= 1024 else ""
        self._flash_header(f"copied text{size_suffix}")

    def action_open_url(self) -> None:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        url: str | None = None
        if rs is not None:
            for action in (rs.actions or ()):
                if action.kind == "open_url" and action.payload:
                    url = action.payload
                    break
            if not url:
                for artifact in (rs.artifacts or ()):
                    if artifact.kind == "url":
                        url = artifact.path_or_url
                        break
        if not url:
            return
        self._flash_header("opening…")
        safe_open_url(
            self,
            url,
            on_error=lambda exc: (
                self._flash_header(f"open failed: {exc}", tone="error")
                if self.is_mounted else None  # type: ignore[attr-defined]
            ),
        )

    def action_edit_cmd(self) -> None:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        payload: str | None = None
        if rs is not None:
            for action in (rs.actions or ()):
                if action.kind == "edit_cmd" and action.payload:
                    payload = action.payload
                    break
        if not payload:
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one(HermesInput)  # type: ignore[attr-defined]
            existing = inp.text.strip() if hasattr(inp, "text") else ""
            if existing:
                try:
                    inp._save_to_history(existing)
                except Exception:  # il-ex-1-exempt: history save failure is safe to skip; intentional_fire_and_forget
                    pass
            inp.value = payload
            inp.focus()
            self._flash_header("edit cmd")
        except Exception:  # il-ex-1-exempt: best-effort editor open; failure surfaced via flash header
            _log.debug("tool_panel._actions:324: swallowed", exc_info=True)
            self._flash_header("edit unavailable")

    def action_copy_err(self) -> None:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        if rs is None:
            return
        payload = rs.stderr_tail
        if not payload:
            for action in (rs.actions or ()):
                if action.kind == "copy_err" and action.payload:
                    payload = action.payload
                    break
        if not payload:
            return
        self.app.theming.copy_text_with_hint(payload)  # type: ignore[attr-defined]
        self._flash_header("copied stderr")

    def action_copy_paths(self) -> None:
        paths = self._result_paths_for_action()
        if not paths:
            return
        self.app.theming.copy_text_with_hint("\n".join(paths))  # type: ignore[attr-defined]
        self._flash_header(f"copied paths ({len(paths)})")

    def _hero_rejection_reason(self, inp: "object") -> str:
        """Explain why a HERO tier request was downgraded (P-1 polish spec).

        Returns a human-readable reason string used in the rejection flash.
        """
        from hermes_cli.tui.tool_panel.layout_resolver import _HERO_KINDS, THRESHOLDS
        _ceiling = THRESHOLDS["HERO_INELIGIBILITY_CEILING"]
        _kind = getattr(inp, "kind", None)
        if _kind is None:
            return "kind unclassified"
        if _kind not in _HERO_KINDS:
            kind_name = getattr(_kind, "value", str(_kind)).lower()
            return f"kind {kind_name} not eligible"
        _body = getattr(inp, "body_line_count", 0)
        if _body == 0:
            return "no body content"
        if _body > _ceiling:
            return f"body too long ({_body} rows > {_ceiling})"
        _w = getattr(inp, "width", 0)
        _resolver = getattr(self, "_resolver", None)  # type: ignore[attr-defined]
        _hero_min = getattr(_resolver, "hero_min_width", 0) if _resolver is not None else 0
        if _w and _hero_min and _w < _hero_min:
            return f"terminal too narrow ({_w} < {_hero_min})"
        return "ineligible"

    def action_retry(self) -> None:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        if rs is None or not rs.is_error:
            # L-TB-9: non-error blocks — do not consume the keypress with a flash.
            self.app.bell()  # type: ignore[attr-defined]
            return
        _view = getattr(self, "_view_state", None)  # type: ignore[attr-defined]
        _tid = getattr(_view, "tool_call_id", None) if _view is not None else None
        if _tid is not None:
            # H-TB-1: per-tool retry via ToolRenderingService; retry_count managed there.
            try:
                self.app._svc_tools.retry_tool_call(_tid, view=_view)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: retry failure surfaced via flash header
                _log.warning("action_retry: retry_tool_call failed for %s", _tid, exc_info=True)
                self._flash_header("retry failed")
        else:
            # Fallback: no tool_call_id on view — use session-level retry.
            try:
                self.app._svc_commands.initiate_retry()  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: retry failure surfaced via flash header
                _log.debug("action_retry: initiate_retry fallback failed", exc_info=True)
                self._flash_header("retry failed")

    def action_copy_invocation(self) -> None:
        terminal_width = getattr(self.app, "size", None)  # type: ignore[attr-defined]
        terminal_width = terminal_width.width if terminal_width else 80
        try:
            from hermes_cli.tui.tool_category import spec_for, ToolCategory
            spec = spec_for(self._tool_name or "")  # type: ignore[attr-defined]
            is_shell = spec.category == ToolCategory.SHELL
            cat_name = spec.category.value
        except Exception:  # il-ex-1-exempt: tool spec unavailable; fallback to "tool" is correct
            _log.debug("tool_panel._actions:401: swallowed", exc_info=True)
            is_shell = False
            cat_name = "tool"
        label = self._tool_name or "tool"  # type: ignore[attr-defined]
        if is_shell:
            block = self._block  # type: ignore[attr-defined]
            cmd = ""
            if block is not None:
                args = getattr(block, "_header", None)
                args = getattr(args, "_header_args", {}) if args else {}
                cmd = str(args.get("command") or args.get("cmd") or "")
            header_line = f"{label} (shell)  $  {cmd}"
        else:
            primary_label = self._tool_name or "tool"  # type: ignore[attr-defined]
            block = self._block  # type: ignore[attr-defined]
            if block is not None:
                _hdr = getattr(block, "_header", None)
                if _hdr is not None:
                    primary_label = _hdr._label or primary_label
            header_line = f"{label} ({cat_name})    {primary_label}"
        sep_len = min(40, terminal_width - 4)
        separator = "─" * sep_len
        if archive_copy(self.app, self, prefix=header_line + "\n" + separator + "\n"):
            return
        body = self.copy_content()  # type: ignore[attr-defined]
        text = "\n".join([header_line, separator, body])
        self.app.theming.copy_text_with_hint(text)  # type: ignore[attr-defined]
        self._flash_header("copied invocation")

    def action_copy_ansi(self) -> None:
        if archive_copy(self.app, self):
            return
        import io
        from rich.console import Console
        terminal_width = getattr(self.app, "size", None)  # type: ignore[attr-defined]
        terminal_width = terminal_width.width if terminal_width else 80
        block = self._block  # type: ignore[attr-defined]
        if block is None:
            return
        all_rich = getattr(block, "_all_rich", None)
        if all_rich is None:
            try:
                from hermes_cli.tui.widgets import CopyableRichLog
                rl = block._body.query_one(CopyableRichLog)
                all_rich = getattr(rl, "_all_rich", None)
            except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; all_rich stays None; intentional_fire_and_forget
                pass
        if not all_rich:
            self.action_copy_body()
            return
        buf = io.StringIO()
        console = Console(force_terminal=True, width=terminal_width, file=buf, highlight=False)
        for t in all_rich:
            console.print(t, highlight=False)
        ansi_text = buf.getvalue()
        self.app.theming.copy_text_with_hint(ansi_text)  # type: ignore[attr-defined]
        from hermes_cli.tui.streaming_microcopy import _human_size
        size = len(ansi_text.encode("utf-8"))
        size_suffix = f" ({_human_size(size)})" if size >= 1024 else ""
        self._flash_header(f"copied ANSI{size_suffix}")

    def action_copy_html(self) -> None:
        if archive_copy(self.app, self, as_html=True):
            return
        import time as _time
        from rich.console import Console
        terminal_width = getattr(self.app, "size", None)  # type: ignore[attr-defined]
        terminal_width = terminal_width.width if terminal_width else 80
        block = self._block  # type: ignore[attr-defined]
        if block is None:
            return
        all_rich = getattr(block, "_all_rich", None)
        if all_rich is None:
            try:
                from hermes_cli.tui.widgets import CopyableRichLog
                rl = block._body.query_one(CopyableRichLog)
                all_rich = getattr(rl, "_all_rich", None)
            except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; all_rich stays None; intentional_fire_and_forget
                pass
        if not all_rich:
            return
        console = Console(record=True, width=terminal_width)
        for t in all_rich:
            console.print(t, highlight=False)
        html = console.export_html(inline_styles=True)
        try:
            _css = self.app.get_css_variables()  # type: ignore[attr-defined]
            # CSS-6: app-bg is the skin token; "background" is Textual's built-in fallback.
            bg_hex = _css.get("app-bg") or _css.get("background", "#1e1e2e")  # noqa: hex; il-hex-1-exempt: CSS var fallback default
        except Exception:  # il-ex-1-exempt: CSS variables unavailable; fallback to default background is correct
            _log.debug("tool_panel._actions:482: swallowed", exc_info=True)
            bg_hex = "#1e1e2e"  # noqa: hex; il-hex-1-exempt: CSS var fallback default
        html = html.replace('<pre style="', f'<pre style="background:{bg_hex}; ', 1)
        tmp_path = f"/tmp/hermes_copy_{int(_time.time())}.html"
        self.app.theming.copy_text_with_hint(html)  # type: ignore[attr-defined]
        from hermes_cli.tui.streaming_microcopy import _human_size as _hs
        _html_size = len(html.encode("utf-8"))
        _size_suffix = f" ({_hs(_html_size)})" if _html_size >= 1024 else ""
        try:
            with open(tmp_path, "w") as f:  # allow-sync-io: tempfile under 4KB, fallback path for pbcopy
                f.write(html)
            self._flash_header(f"copied HTML{_size_suffix}  (saved {tmp_path})")
        except Exception:  # il-ex-1-exempt: temp file write failure; fallback message surfaced via flash
            _log.debug("tool_panel._actions:494: swallowed", exc_info=True)
            self._flash_header(f"copied HTML{_size_suffix}")

    def action_copy_urls(self) -> None:
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        if rs is None:
            return
        urls = [a.path_or_url for a in rs.artifacts if a.kind == "url"]
        if not urls:
            return
        self.app.theming.copy_text_with_hint("\n".join(urls))  # type: ignore[attr-defined]
        self._flash_header(f"copied URLs ({len(urls)})")

    def action_copy_json(self) -> None:
        """TB3-4 + TB4-1: copy the raw JSON payload for MCP results.

        Raises SkipAction when no copy_json payload exists so Textual falls
        through to the next `j` binding (scroll_body_down).
        """
        if archive_copy(self.app, self):
            return
        from textual.actions import SkipAction
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        if rs is None:
            raise SkipAction
        payload: str | None = None
        for action in (rs.actions or ()):
            if action.kind == "copy_json" and action.payload:
                payload = action.payload
                break
        if not payload:
            raise SkipAction
        self.app.theming.copy_text_with_hint(payload)  # type: ignore[attr-defined]
        self._flash_header("JSON copied")

    def action_copy_full_path(self) -> None:
        header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
        if header is None:
            return
        path = getattr(header, "_full_path", None)
        if not path:
            return
        self.app.theming.copy_text_with_hint(path)  # type: ignore[attr-defined]
        self._flash_header("copied path")

    def action_dismiss_error_banner(self) -> None:
        try:
            if self._footer_pane is not None:  # type: ignore[attr-defined]
                self._footer_pane._remediation_row.update("")  # type: ignore[attr-defined]
                self._footer_pane._remediation_row.remove_class("footer-remediation--error")  # type: ignore[attr-defined]
                self._footer_pane.remove_class("has-remediation")  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: footer pane may not be mounted; dismiss is best-effort; intentional_fire_and_forget
            pass

    def action_show_context_menu(self) -> None:
        header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
        if header is None:
            return
        try:
            header._show_context_menu_at_center()
        except Exception:  # il-ex-1-exempt: context menu may not be attached; failure is safe; intentional_fire_and_forget
            pass

    def action_scroll_body_down(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            log.scroll_down(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_scroll_body_up(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            log.scroll_up(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_scroll_body_page_down(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            page = max(5, (self.size.height or 20) // 2)  # type: ignore[attr-defined]
            for _ in range(page):
                log.scroll_down(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_scroll_body_page_up(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            page = max(5, (self.size.height or 20) // 2)  # type: ignore[attr-defined]
            for _ in range(page):
                log.scroll_up(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_scroll_body_top(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            log.scroll_home(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_scroll_body_bottom(self) -> None:
        if self.collapsed:  # type: ignore[attr-defined]
            return
        try:
            from hermes_cli.tui.widgets import CopyableRichLog
            log = self._block._body.query_one(CopyableRichLog)  # type: ignore[attr-defined]
            log.scroll_end(animate=False)
        except Exception:  # il-ex-1-exempt: CopyableRichLog may not be mounted; scroll is optional; intentional_fire_and_forget
            pass

    def action_show_help(self) -> None:
        # Set the session-wide discovery flag
        from . import _completion as _comp_mod
        _comp_mod._DISCOVERY_GLOBAL_SHOWN = True
        from hermes_cli.tui.overlays import ToolPanelHelpOverlay
        from textual.css.query import NoMatches
        try:
            overlay = self.app.query_one(ToolPanelHelpOverlay)  # type: ignore[attr-defined]
            if overlay.has_class("--visible"):
                overlay.dismiss_overlay()
            else:
                overlay.show_overlay()
        except NoMatches:  # il-ex-1-exempt: overlay may not be mounted; intentional_fire_and_forget
            pass

    def on_focus(self) -> None:
        self._maybe_show_discovery_hint()  # type: ignore[attr-defined]
        self._refresh_collapsed_strip()  # type: ignore[attr-defined]
        if getattr(self, "_toggle_hint_shown", False):
            return
        block = getattr(self, "_block", None)
        if block is not None:
            header = getattr(block, "_header", None)
            if not getattr(header, "_has_affordances", False):
                return
        self._toggle_hint_shown = True  # type: ignore[attr-defined]
        self._flash_header("(Enter) toggle", tone="accent")

    def on_blur(self) -> None:
        strip = getattr(self, "_collapsed_strip", None)
        if strip is not None:
            strip.remove_class("--visible")

    def _available_width(self) -> int:
        """Return the content area width in terminal cells."""
        try:
            return self.content_region.width  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: content_region unavailable before layout; fallback to 80 is correct
            _log.debug("tool_panel._actions:656: swallowed", exc_info=True)
            return 80

    def _is_error(self) -> bool:
        """True when the panel is in a completed error state."""
        vs = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
        return vs.is_error_for_ui if vs is not None else False

    def _refresh_hint_row(self) -> None:
        """Recompute and apply hint row content based on focus and affordances state."""
        hint_row = getattr(self, "_hint_row", None)  # type: ignore[attr-defined]
        if hint_row is None:
            return
        show = getattr(self, "has_focus", False) or self.has_class("--has-affordances")  # type: ignore[attr-defined]
        if show:
            hint_row.update(self._build_hint_text())
            hint_row.add_class("--has-hint")
        else:
            hint_row.update("")
            hint_row.remove_class("--has-hint")

    def _truncate_hints(
        self,
        chips: "list[tuple[str, str]]",
        budget: int,
    ) -> "tuple[Any, int]":
        """Fit as many chips as possible within budget terminal cells."""
        from rich.text import Text
        t = Text()
        cell_used = 0
        fitted = 0
        for i, (key, label) in enumerate(chips):
            sep = "  " if i > 0 else ""
            chunk = f"{sep}" + _format_hint_render(key, label)
            chunk_cells = len(chunk)
            if cell_used + chunk_cells > budget and fitted > 0:
                break
            t.append(sep, style="dim")
            t.append(key, style="bold")
            t.append(f" {label}", style="dim")
            cell_used += chunk_cells
            fitted += 1
        return t, len(chips) - fitted

    def _render_hints(
        self,
        primary: "list[tuple[str, str]]",
        contextual: "list[tuple[str, str]]",
        width: int,
    ) -> "Any":
        """Render primary + contextual hints into a Rich Text."""
        from rich.text import Text
        narrow = width < 50
        t = Text()
        for i, (key, label) in enumerate(primary[:2]):
            if i > 0:
                t.append("  ", style="dim")
            rendered = _format_hint_render(key, label)
            t.append("[", style="dim")
            t.append(key, style="bold")
            t.append("]", style="dim")
            t.append(rendered[len(key) + 2:], style="dim")
        # L-TB2-4: split contextual into recovery and other; keep recovery under narrow
        _RECOVERY_KEYS = frozenset({"r", "a"})  # retry, edit-args — concept §Hint priority rule 1
        recovery_ctx = [(k, l) for (k, l) in contextual if k in _RECOVERY_KEYS]
        other_ctx = [(k, l) for (k, l) in contextual if k not in _RECOVERY_KEYS]
        if narrow:
            shown_contextual = recovery_ctx[:1]  # keep at most 1 recovery hint under narrow
        else:
            shown_contextual = (recovery_ctx + other_ctx)[:2]
        n_dropped = len(contextual) - len(shown_contextual)
        if shown_contextual:
            ctx_text, ctx_dropped = self._truncate_hints(shown_contextual, width - t.cell_len - 2)
            n_dropped += ctx_dropped
            if ctx_text.plain:
                t.append("  ", style="dim")
                t.append_text(ctx_text)
        if n_dropped > 0:
            t.append("  ", style="dim")
            t.append(f"+{n_dropped}", style="bold dim")
            t.append(" more", style="dim")
        return t

    @staticmethod
    def _next_kind_label(current: "Any") -> str:
        """Return the lowercase label of the kind cycling would advance to.

        TB-10: reads _CANONICAL_KIND_CYCLE so label matches what action_cycle_kind would produce.
        """
        cycle = _get_canonical_kind_cycle()
        try:
            idx = cycle.index(current)
        except ValueError:  # il-ex-1-exempt: unknown kind; fallback to idx=-1 (next=cycle[0]) is correct
            idx = -1
        nxt = cycle[(idx + 1) % len(cycle)]
        return nxt.value.lower() if nxt is not None else "auto"

    def watch_has_focus(self, value: bool) -> None:
        if self._hint_row is None:  # type: ignore[attr-defined]
            return
        self._hint_visible = value  # type: ignore[attr-defined]
        if value:
            self._hint_row.update(self._build_hint_text())  # type: ignore[attr-defined]
            self._hint_row.add_class("--has-hint")  # type: ignore[attr-defined]
            try:
                block = self._block  # type: ignore[attr-defined]
                if block is not None and getattr(block._header, "_path_clickable", False):
                    self.post_message(self.__class__.PathFocused(self))  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: PathFocused message may fail if not yet mounted; optional affordance; intentional_fire_and_forget
                pass
        else:
            self._hint_row.update("")  # type: ignore[attr-defined]
            self._hint_row.remove_class("--has-hint")  # type: ignore[attr-defined]

    def on_resize(self, event: object) -> None:
        width = getattr(getattr(event, "size", None), "width", 80)
        self._last_resize_w = width  # type: ignore[attr-defined]
        if self._hint_visible and self._hint_row is not None:  # type: ignore[attr-defined]
            self._hint_row.update(self._build_hint_text())  # type: ignore[attr-defined]

    def _visible_footer_action_kinds(self) -> "set[str]":
        """Return the set of action kind names currently visible as chips in the footer."""
        fp = getattr(self, "_footer_pane", None)
        if fp is None or fp.styles.display == "none":
            return set()
        try:
            return {
                getattr(b, "name", "") for b in fp._action_row.query(".--action-chip")
            } - {""}
        except Exception:  # il-ex-1-exempt: best-effort DOM query during layout; partial DOM expected at startup
            _log.debug("tool_panel._actions:775: swallowed", exc_info=True)
            return set()



    def _collect_hints(
        self,
    ) -> "tuple[list[tuple[str, str]], list[tuple[str, str]]]":
        """Return (primary, contextual) hint lists from current panel state."""
        rs = getattr(self, "_result_summary_v4", None)
        block = getattr(self, "_block", None)
        _block_streaming = (
            block is not None
            and hasattr(block, "_completed")
            and not block._completed
        )

        # M-TB-11: gate recovery hints on error_category (concept §"Error category taxonomy").
        _view_for_hints = getattr(self, "_view_state", None)
        _error_cat = getattr(_view_for_hints, "error_category", None) if _view_for_hints else None
        try:
            from hermes_cli.tui.tool_result_parse import _allowed_recovery as _ar
            _allowed = _ar(_error_cat)
        except Exception:  # il-ex-1-exempt: fallback to full set if import fails; safe
            _log.debug("_collect_hints: _allowed_recovery import failed", exc_info=True)
            _allowed = frozenset({"retry", "edit_args"})

        visible_action_kinds = self._visible_footer_action_kinds()

        primary: list[tuple[str, str]] = []
        if _block_streaming:
            primary.append(("Enter", "follow"))
            primary.append(("f", "tail"))
        else:
            enter_label = "expand" if getattr(self, "collapsed", False) else "collap"
            primary.append(("Enter", enter_label))
            if self._is_error():
                if "retry" in _allowed and "retry" not in visible_action_kinds:
                    primary.append(("r", "retry"))
            else:
                primary.append(("c", "copy"))

        contextual: list[tuple[str, str]] = []
        bar = self._get_omission_bar()
        if bar is not None:
            contextual.append(("*", "all"))

        if rs is not None:
            has_copy_err = rs.stderr_tail or any(
                a.kind == "copy_err" and a.payload for a in (rs.actions or ())
            )
            if has_copy_err and "copy_err" not in visible_action_kinds:
                contextual.append(("e", "stderr"))
            if self._result_paths_for_action() and "open_first" not in visible_action_kinds:
                contextual.append(("o", "open"))
            has_urls = any(a.kind == "url" for a in (rs.artifacts or ()))
            if has_urls:
                contextual.append(("u", "urls"))
            has_edit = any(a.kind == "edit_cmd" and a.payload for a in (rs.actions or ()))
            if has_edit:
                contextual.append(("E", "edit"))
            if (self._is_error() and "retry" in _allowed
                    and "retry" not in visible_action_kinds and ("r", "retry") not in primary):
                contextual.insert(0, ("r", "retry"))
            # M-TB-11: gate edit_args hint on error_category too.
            if (self._is_error() and "edit_args" in _allowed
                    and "edit_args" not in visible_action_kinds):
                contextual.append(("a", "edit-args"))
            if not _block_streaming and not self._is_error():
                _view = (
                    getattr(self, "_view_state", None)
                    or (getattr(self, "_lookup_view_state", lambda: None))()
                )
                _current_kind = getattr(_view, "user_kind_override", None) if _view else None
                _next_kind_label_fn = getattr(self, "_next_kind_label", None)
                if _next_kind_label_fn is not None:
                    _next_label = _next_kind_label_fn(_current_kind)
                    contextual.insert(0, ("t", f"as {_next_label}"))
                    if _current_kind is not None:
                        contextual.insert(1, ("T", "auto"))

        # DC-4: density cycle hints for complete, expanded blocks
        # H-TB-4: labels shortened to fit 14-char bracket-key contract.
        if not _block_streaming and not getattr(self, "collapsed", False):
            contextual.append(("D", "density↓"))  # 11 chars with brackets
            contextual.append(("shift+d", "dens↑"))  # 13 chars with brackets

        return primary, contextual

    def _build_hint_text(self) -> "Any":
        from rich.text import Text
        _mounted = getattr(self, "is_mounted", True)
        _size = getattr(self, "size", None)
        width = ((_size.width if _size is not None else 0) or 80) if _mounted else 80
        narrow = width < 50

        rs = self._result_summary_v4  # type: ignore[attr-defined]
        _power_keys_exist = bool(rs is not None)

        primary, contextual = self._collect_hints()
        primary = primary[:2]
        all_contextual = contextual
        shown_contextual = [] if narrow else all_contextual[:2]
        shown = list(primary) + shown_contextual

        # P-7: overflow marker — count hints that were collected but not shown
        _dropped = len(all_contextual) - len(shown_contextual)

        t = Text()
        for i, (key, label) in enumerate(shown):
            if i > 0:
                t.append("  ", style="dim")
            t.append(key, style="bold")
            t.append(f" {label}", style="dim")

        if _dropped > 0:
            t.append(f"  +{_dropped} more", style="dim")

        if _power_keys_exist:
            t.append("  F1", style="bold dim")

        return t

    def _get_omission_bar(self) -> "Any | None":
        try:
            from hermes_cli.tui.tool_blocks import OmissionBar as _OB
            block = self._block  # type: ignore[attr-defined]
            bar = getattr(block, "_omission_bar_bottom", None)
            if isinstance(bar, _OB) and getattr(block, "_omission_bar_bottom_mounted", False):
                return bar
        except Exception:  # il-ex-1-exempt: OmissionBar import or block access may fail; fallback to None is correct; intentional_fire_and_forget
            pass
        return None

    def action_expand_lines(self) -> None:
        bar = self._get_omission_bar()
        if bar is not None:
            # il-arc-3-exempt: pre-existing cross-subpkg import of tool_blocks private names; scheduled for cleanup
            from hermes_cli.tui.tool_blocks import _PAGE_SIZE
            bar._parent_block.rerender_window(
                bar._visible_start,
                min(bar._total, bar._visible_end + _PAGE_SIZE),
            )

    def action_collapse_lines(self) -> None:
        bar = self._get_omission_bar()
        if bar is None:
            return
        # il-arc-3-exempt: pre-existing cross-subpkg import of tool_blocks private names; scheduled for cleanup
        from hermes_cli.tui.tool_blocks import _PAGE_SIZE, _VISIBLE_CAP
        new_start = max(0, bar._visible_start - _PAGE_SIZE)
        new_end = max(_VISIBLE_CAP, bar._visible_end - _PAGE_SIZE)
        if new_start == bar._visible_start and new_end == bar._visible_end:
            self._flash_header("at minimum")
            return
        bar._parent_block.rerender_window(new_start, new_end)

    def action_expand_all_lines(self) -> None:
        bar = self._get_omission_bar()
        if bar is not None:
            bar._parent_block.rerender_window(bar._visible_start, bar._total)

    def action_toggle_tail_follow(self) -> None:
        block = self._block  # type: ignore[attr-defined]
        if not hasattr(block, '_follow_tail'):
            return
        if getattr(block, "_completed", False) is True:
            self._flash_header("tail-follow N/A", tone="warning")
            return
        block._follow_tail = not block._follow_tail
        state = "on" if block._follow_tail else "off"
        self._flash_header(f"tail: {state}")

    def action_copy_output(self) -> None:
        if archive_copy(self.app, self):
            return
        text = self.copy_content()  # type: ignore[attr-defined]
        if text:
            try:
                import pyperclip
                pyperclip.copy(text)
                self.app.notify("Copied output", timeout=1.5)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: copy failure surfaced via notify
                _log.debug("tool_panel._actions:936: swallowed", exc_info=True)
                self.app.notify("Copy failed — use mouse select", timeout=3)  # type: ignore[attr-defined]

    def action_copy_input(self) -> None:
        text = self._format_arg_summary()  # type: ignore[attr-defined]
        if text:
            try:
                import pyperclip
                pyperclip.copy(text)
                self.app.notify("Copied input", timeout=1.5)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: copy failure surfaced via notify
                _log.debug("tool_panel._actions:946: swallowed", exc_info=True)
                self.app.notify("Copy failed", timeout=3)  # type: ignore[attr-defined]

    def action_rerun(self) -> None:
        try:
            from hermes_cli.tui.messages import ToolRerunRequested
            self.post_message(ToolRerunRequested(panel=self))  # type: ignore[attr-defined]
            header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
            if header is not None:
                header.flash_success()
        except Exception:  # il-ex-1-exempt: rerun failure surfaced via notify
            _log.debug("tool_panel._actions:956: swallowed", exc_info=True)
            self.app.notify("Rerun not available", timeout=2)  # type: ignore[attr-defined]

    def action_omission_expand(self) -> None:
        try:
            from hermes_cli.tui.tool_blocks import OmissionBar
            bar = next(iter(self.query(OmissionBar)), None)  # type: ignore[attr-defined]
            if bar is not None:
                bar._do_expand_one()
        except Exception:  # il-ex-1-exempt: OmissionBar not yet mounted or expand failure; action is optional; intentional_fire_and_forget
            pass

    def action_omission_collapse(self) -> None:
        try:
            from hermes_cli.tui.tool_blocks import OmissionBar
            bar = next(iter(self.query(OmissionBar)), None)  # type: ignore[attr-defined]
            if bar is not None:
                bar._do_collapse_one()
        except Exception:  # il-ex-1-exempt: OmissionBar not yet mounted or collapse failure; action is optional; intentional_fire_and_forget
            pass

    def force_renderer(self, kind: "ResultKind") -> None:
        # TB-H2: write view state so override persists across density re-dispatch.
        view = getattr(self, "_view_state", None)  # type: ignore[attr-defined]
        if view is not None:
            from hermes_cli.tui.services.tools import set_user_kind_override
            set_user_kind_override(view, kind)
        self._forced_renderer_kind = kind  # type: ignore[attr-defined]
        if self._history_requires_paged_body():
            return
        try:
            from hermes_cli.tui.body_renderers import pick_renderer
            from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
            from hermes_cli.tui.services.tools import ToolCallState

            payload = _build_panel_payload(self)
            cls_result = ClassificationResult(kind=kind, confidence=1.0) if kind is not None else ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
            phase = view.state if view is not None else ToolCallState.COMPLETING
            density = view.density if view is not None else DensityTier.DEFAULT
            renderer_cls = pick_renderer(
                cls_result, payload,
                phase=phase, density=density,
                user_kind_override=kind,
            )
            self._swap_renderer(renderer_cls, payload, cls_result)  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: renderer swap failure; block stays with current renderer
            _log.debug("force_renderer swap failed for kind=%r", kind, exc_info=True)

    def action_density_cycle(self) -> None:
        """DC-1: advance one step forward in the density cycle (D key)."""
        self._do_density_step(+1)

    def action_density_cycle_reverse(self) -> None:
        """DC-2: retreat one step backward in the density cycle (shift+D key)."""
        self._do_density_step(-1)

    def _do_density_step(self, direction: int) -> None:
        """Shared impl for density_cycle / density_cycle_reverse.

        Computes the next legal tier, writes it to the body pane, and updates
        the view-state axis so the resolver reflects the user override.
        """
        from hermes_cli.tui.tool_panel.density import DensityTier
        view = getattr(self, "_view_state", None)  # type: ignore[attr-defined]
        current = view.density if view is not None else DensityTier.DEFAULT
        body_lines = self._body_line_count() if hasattr(self, "_body_line_count") else 0  # type: ignore[attr-defined]
        new_tier = _next_legal_tier_static(current, direction, body_lines)
        if new_tier == current:
            # M-6: flash no-op so user gets feedback at density floor/ceiling
            try:
                from hermes_cli.tui.services.feedback import NORMAL, HINT_KEY_DENSITY_CHANGE
                self.app.feedback.flash(  # type: ignore[attr-defined]
                    "hint-bar",
                    "density: no legal step",
                    tone="info",
                    priority=NORMAL,
                    key=HINT_KEY_DENSITY_CHANGE,
                )
            except Exception:  # il-ex-1-exempt: feedback flash on no-op is best-effort; intentional_fire_and_forget
                pass
            return  # no legal step available
        body_pane = getattr(self, "_body_pane", None)  # type: ignore[attr-defined]
        if body_pane is not None and not getattr(body_pane, "_err_body_locked", False):
            try:
                body_pane.apply_density(new_tier)
            except Exception:  # il-ex-1-exempt: density apply failure; body stays at current tier
                _log.debug("action density cycle apply_density failed", exc_info=True)

    def action_edit_args(self) -> None:
        """ER-5: populate composer with failed tool args so user can fix and retry."""
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        payload: str | None = None
        if rs is not None:
            for action in (rs.actions or ()):
                if action.kind == "edit_args" and action.payload:
                    payload = action.payload
                    break
        if not payload:
            # Fallback: JSON-serialise the tool's input args for the user to edit.
            import json
            tool_args = getattr(self, "_tool_args", None) or {}  # type: ignore[attr-defined]
            payload = json.dumps(tool_args, indent=2) if tool_args else None
        if not payload:
            return
        try:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one(HermesInput)  # type: ignore[attr-defined]
            existing = inp.text.strip() if hasattr(inp, "text") else ""
            if existing:
                try:
                    inp._save_to_history(existing)
                except Exception:  # il-ex-1-exempt: history save failure is safe to skip; intentional_fire_and_forget
                    pass
            inp.value = payload
            inp.focus()
            self._flash_header("edit args")
        except Exception:  # il-ex-1-exempt: best-effort; failure surfaced via flash header
            _log.debug("tool_panel._actions:1078: swallowed", exc_info=True)
            self._flash_header("edit unavailable")

    def on_tool_header_clicked(self, event: "object") -> None:
        getattr(event, "stop", lambda: None)()
        self.collapsed = not self.collapsed  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# TB-H2: KIND override cycle/revert actions for ToolPanel
# ---------------------------------------------------------------------------

class _ToolPanelKindMixin:
    """TB-H2: action_cycle_kind / action_kind_revert for ToolPanel.

    Owns the `t` / `T` binding resolution for post-streaming phases
    (COMPLETING / DONE / ERROR / CANCELLED).
    TB3-3: During STREAMING, StreamingToolBlock.action_cycle_kind intercepts
    the binding directly (Textual walks block before panel in bubble order),
    so the panel handler never fires during live streaming.
    """

    # Debounce timestamp — reset to 0.0 in tests to bypass the 150ms window.
    _cycle_kind_last_fired: float = 0.0

    def action_cycle_kind(self) -> None:
        view = getattr(self, "_view_state", None)  # type: ignore[attr-defined]
        if view is None:
            return
        # Guard: only cycle when in a terminal/post-streaming state.
        permitted = _get_cycle_permitted_states()
        if view.state not in permitted:
            return
        # Debounce.
        now = _time.monotonic()
        if now - self._cycle_kind_last_fired < _KIND_CYCLE_DEBOUNCE_S:
            return
        self._cycle_kind_last_fired = now  # type: ignore[attr-defined]

        current_kind = view.user_kind_override
        next_kind = _next_kind(current_kind)

        # M-6: if next_kind == current (cycle has ≤1 eligible entry), flash no-op and return
        if next_kind == current_kind:
            try:
                from hermes_cli.tui.services.feedback import NORMAL, HINT_KEY_KIND_NOOP
                self.app.feedback.flash(  # type: ignore[attr-defined]
                    "hint-bar",
                    "kind: no other choice",
                    tone="info",
                    priority=NORMAL,
                    key=HINT_KEY_KIND_NOOP,
                )
            except Exception:  # il-ex-1-exempt: kind no-op flash is best-effort; intentional_fire_and_forget
                pass
            return

        from hermes_cli.tui.services.tools import set_user_kind_override
        set_user_kind_override(view, next_kind)
        if not getattr(self, "_history_requires_paged_body", lambda: False)():
            self._maybe_swap_renderer(view.kind, _build_panel_payload(self))  # type: ignore[attr-defined]

    def action_kind_revert(self) -> None:
        view = getattr(self, "_view_state", None)  # type: ignore[attr-defined]
        if view is None:
            return
        from hermes_cli.tui.services.tools import set_user_kind_override
        set_user_kind_override(view, None)
        if not getattr(self, "_history_requires_paged_body", lambda: False)():
            self._maybe_swap_renderer(view.kind, _build_panel_payload(self))  # type: ignore[attr-defined]


def _build_panel_payload(panel: Any) -> "Any":
    """Build a ToolPayload from the panel's current block content."""
    try:
        from hermes_cli.tui.tool_payload import ToolPayload
        output_raw = panel.copy_content()
        line_count = panel._body_line_count()
        authoritative = getattr(panel._block, "_renderer_output_raw", None)
        if panel._tool_name in WEB_TOOL_NAMES or (panel._tool_name == "read_file" and authoritative is not None):
            output_raw = authoritative if authoritative is not None else ""
            line_count = len(output_raw.splitlines())
        return ToolPayload(
            tool_name=panel._tool_name,
            category=panel._category,
            args=panel._tool_args or {},
            input_display=None,
            output_raw=output_raw,
            line_count=line_count,
        )
    except Exception:
        _log.debug("_build_panel_payload failed", exc_info=True)
        from hermes_cli.tui.tool_payload import ToolPayload, ResultKind
        from hermes_cli.tui.tool_category import ToolCategory
        return ToolPayload(
            tool_name="",
            category=ToolCategory.FILE,
            args={},
            input_display=None,
            output_raw="",
            line_count=0,
        )
