"""_ToolPanelCompletionMixin — completion path and body-line helpers."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import dataclasses
import logging
import time
import traceback
from typing import TYPE_CHECKING, Any
from hermes_cli.tui.tool_panel.density import DensityTier
from ..transcript.live import build_renderer_widget
from ..transcript.resources import CapacityError, CAPACITY_TEXT

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4
    from hermes_cli.tui.tool_payload import ClassificationResult, ToolPayload, ResultKind

# Per-category discovery set: fires once per distinct category per session.
_DISCOVERY_SHOWN_CATEGORIES: "set[object]" = set()



def _fmt_arg_preview(s: object) -> str:
    text = str(s).replace("\n", " ").strip()
    return text[:120] + ("…" if len(text) > 120 else "")


class _ToolPanelCompletionMixin:
    """Completion path: set_result_summary, auto-collapse, renderer swap."""

    # ------------------------------------------------------------------
    # Footer / body helpers
    # ------------------------------------------------------------------

    def _has_footer_content(self) -> bool:  # type: ignore[return]
        rs = self._result_summary_v4  # type: ignore[attr-defined]
        if rs is None:
            return False
        return bool(
            rs.chips or rs.actions or rs.artifacts
            or (rs.exit_code not in (None, 0))
        )

    def _body_line_count(self) -> int:
        if self._block is None:  # type: ignore[attr-defined]
            return 0
        for attr in ("_content_line_count", "_total_received"):
            val = getattr(self._block, attr, None)  # type: ignore[attr-defined]
            if isinstance(val, int):
                return val
        for attr in ("_plain_lines", "_all_plain", "_content_lines"):
            lines = getattr(self._block, attr, None)  # type: ignore[attr-defined]
            if isinstance(lines, list):
                return len(lines)
        return 0

    def copy_content(self) -> str:
        if self._block is None:  # type: ignore[attr-defined]
            return ""
        fn = getattr(self._block, "copy_content", None)  # type: ignore[attr-defined]
        if fn is not None:
            try:
                return str(fn())
            except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
                pass
        for attr in ("_all_plain", "_content_lines", "_plain_lines"):
            lines = getattr(self._block, attr, None)  # type: ignore[attr-defined]
            if isinstance(lines, list):
                return "\n".join(lines)
        return ""

    # ------------------------------------------------------------------
    # B1: Collapsed action strip
    # ------------------------------------------------------------------

    def _refresh_collapsed_strip(self) -> None:
        strip = getattr(self, "_collapsed_strip", None)
        if strip is None:
            return
        import os
        if os.environ.get("HERMES_DETERMINISTIC"):
            strip.remove_class("--visible")
            return
        if not self.collapsed:  # type: ignore[attr-defined]
            strip.remove_class("--visible")
            return
        if not (self.has_focus or bool(list(self.query("*:focus")))):  # type: ignore[attr-defined]
            strip.remove_class("--visible")
            return
        if self._result_summary_v4 is None:  # type: ignore[attr-defined]
            strip.remove_class("--visible")
            return
        from ._footer import _get_collapsed_actions
        actions = _get_collapsed_actions(self._category)  # type: ignore[attr-defined]
        summary = self._result_summary_v4  # type: ignore[attr-defined]
        action_kinds = {a.kind for a in getattr(summary, "actions", ())}
        # Hotkey → set of action kinds that justify showing the hint.
        _HOTKEY_KINDS: dict[str, frozenset[str]] = {
            "o": frozenset({"open_first", "open_url"}),
            "c": frozenset({"copy_body", "copy_paths", "copy_invocation",
                            "copy_urls", "copy_json"}),
        }
        filtered = []
        for hotkey, label in actions:
            if hotkey == "r" and not getattr(summary, "is_error", False):
                continue
            if hotkey == "e" and not getattr(summary, "stderr_tail", ""):
                continue
            req_kinds = _HOTKEY_KINDS.get(hotkey)
            if req_kinds is not None and req_kinds.isdisjoint(action_kinds):
                continue
            filtered.append((hotkey, label))
        if not filtered:
            strip.remove_class("--visible")
            return
        from rich.text import Text
        t = Text()
        for hotkey, label in filtered:
            t.append(f"[{hotkey}]", style="dim bold")
            t.append(f" {label}  ", style="dim")
        if not strip.is_mounted:  # TB4-11: ChildPanel creates strip but doesn't yield it
            return
        strip.update(t)
        strip.add_class("--visible")

    # ------------------------------------------------------------------
    # B9: Discovery hint
    # ------------------------------------------------------------------

    def _maybe_show_discovery_hint(self) -> None:
        global _DISCOVERY_SHOWN_CATEGORIES
        from hermes_cli.tui.constants import accessibility_mode
        cat = getattr(self, "_category", None)
        if cat in _DISCOVERY_SHOWN_CATEGORIES or self._discovery_shown or accessibility_mode():  # type: ignore[attr-defined]
            return
        if self._result_summary_v4 is None:  # type: ignore[attr-defined]
            return
        self._discovery_shown = True  # type: ignore[attr-defined]
        _DISCOVERY_SHOWN_CATEGORIES.add(cat)
        try:
            from hermes_cli.tui.services import feedback as _fb_mod
            self.app.feedback.flash(  # type: ignore[attr-defined]
                "hint-bar",
                "  [?] or F1 → tool keys",  # il-glyph-exempt: pre-DSR literal
                duration=3.0,
                priority=_fb_mod.LOW,
                key="tool-discovery",
            )
        except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
            pass

    # ------------------------------------------------------------------
    # Age ticks
    # ------------------------------------------------------------------

    def _schedule_age_ticks(self) -> None:
        # Cancel any prior chain so re-completion / re-mount doesn't spawn
        # parallel timer chains that all fire forever.
        prior = getattr(self, "_age_timer", None)
        if prior is not None:
            try:
                prior.stop()
            except Exception:
                _log.debug("age tick prior-timer stop failed", exc_info=True)
        self._age_timer = self.set_timer(10.0, self._tick_age)  # type: ignore[attr-defined]  # il-timer-exempt: stored in handle; stopped before re-arming; callback has is_mounted guard

    def _tick_age(self) -> None:
        if not self.is_mounted:  # type: ignore[attr-defined]
            return
        completed_at = getattr(self, "_completed_at", None)
        if completed_at is None:
            return
        elapsed = int(time.monotonic() - completed_at)
        block = getattr(self, "_block", None)
        if block is None or not getattr(block, "is_mounted", False):
            return

        # Reschedule cadence matches display granularity:
        #   <60s  → 10s   (matches "Ns ago")
        #   <1h   → 30s   (matches "Nm ago")
        #   ≥1h   → 600s  (matches "Nh ago")
        if elapsed < 60:
            next_delay = 10.0
        elif elapsed < 3600:
            next_delay = 30.0
        else:
            next_delay = 600.0
        self._age_timer = self.set_timer(next_delay, self._tick_age)  # type: ignore[attr-defined]  # il-timer-exempt: self-rescheduling; callback has is_mounted guard

    # ------------------------------------------------------------------
    # Tool args
    # ------------------------------------------------------------------

    def set_tool_args(self, args: dict | None) -> None:
        self._tool_args = args  # type: ignore[attr-defined]
        header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
        if header is not None:
            header._header_args = dict(args or {})
            header.refresh()

    def _format_arg_summary(self) -> str:
        from hermes_cli.tui._arg_restate import _arg_summary_skip_keys
        args = dict(self._tool_args or {})  # type: ignore[attr-defined]
        skip = _arg_summary_skip_keys(getattr(self, "_tool_name", None) or "")  # type: ignore[attr-defined]
        for k in skip:
            args.pop(k, None)
        if not args:
            return ""
        for key in ("command", "cmd", "shell_command", "path", "pattern", "query", "url"):
            val = args.get(key)
            if val is not None:
                return _fmt_arg_preview(val)
        first = next(iter(args.values()), None)
        if first is True:
            return "yes"
        if first is False:
            return "no"
        return _fmt_arg_preview(first) if first is not None else ""

    # ------------------------------------------------------------------
    # Content classifier / renderer swap
    # ------------------------------------------------------------------

    def _history_requires_paged_body(self) -> bool:
        return bool(getattr(getattr(self, "_block", None), "_history_paged_output", False))

    def _record_completed_kind(self, view, result):
        if view is not None and hasattr(view, "_watchers"):
            from hermes_cli.tui.services.tools import set_axis
            set_axis(view, "kind", result)
        elif view is not None:
            view.kind = result  # il-axis-1-exempt: SimpleNamespace test views have no axis watcher contract.

    def _update_kind_from_classifier(self, line_count: int) -> None:
        if self._history_requires_paged_body():
            from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
            from hermes_cli.tui.transcript.resources import PAGED_CAPTION
            lookup = getattr(self, "_lookup_view_state", lambda: None)
            view = getattr(self, "_view_state", None) or lookup()
            result = getattr(view, "kind", None) or ClassificationResult(ResultKind.TEXT, 0)
            if view is not None and getattr(view, "kind", None) is None:
                self._record_completed_kind(view, result)
            self.border_subtitle = PAGED_CAPTION
            return
        try:
            # il-arc-3-exempt: classifier pool helper is a service-layer private intentionally shared with the tool_panel completion path (TB-2); promoting it widens the public API for a single caller
            from hermes_cli.tui.services.tools import _classify_with_timeout
            from hermes_cli.tui.tool_payload import ToolPayload
            output_raw = ""
            block = self._block  # type: ignore[attr-defined]
            if block is not None:
                # Prefer _renderer_output_raw (untruncated, set in close_streaming_tool_block)
                # over _all_plain, which caps each line at _LINE_BYTE_CAP (2000 B).
                # Single-blob results (web search JSON) become one truncated line in
                # _all_plain → invalid JSON → classifier falls back to TEXT → no swap.
                _untrunc = getattr(block, "_renderer_output_raw", None)
                if _untrunc or self._tool_name in WEB_TOOL_NAMES and _untrunc is not None:
                    output_raw = _untrunc
                elif self._tool_name not in WEB_TOOL_NAMES:
                    for attr in ("_all_plain", "_content_lines", "_plain_lines"):
                        lines = getattr(block, attr, None)
                        if isinstance(lines, list):
                            output_raw = "\n".join(lines)
                            break
            if self._tool_name in WEB_TOOL_NAMES:
                line_count = len(output_raw.splitlines())
            payload = ToolPayload(
                tool_name=self._tool_name,  # type: ignore[attr-defined]
                category=self._category,    # type: ignore[attr-defined]
                args=self._tool_args or {}, # type: ignore[attr-defined]
                input_display=None,
                output_raw=output_raw,
                line_count=line_count,
            )
            result = _classify_with_timeout(payload)
            # TB4-7: single writer for view.kind axis. Stamp BEFORE _maybe_swap_renderer
            # consumes view.kind. _maybe_swap_renderer must not re-write this axis.
            _lookup = getattr(self, "_lookup_view_state", lambda: None)
            view = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
            self._record_completed_kind(view, result)
            self._maybe_swap_renderer(result, payload)
        except Exception as exc:
            _log.debug("classifier failed: %s", exc, exc_info=True)

    def _emit_diff_stat_for_renderer(self, renderer: "Any") -> None:
        """PG-3 / SC-1: iterate renderer.diff_lines and post per-line DiffStatUpdate.

        Renderer purity (concept §renderer-purity rule 5) requires that build()
        not post messages. The panel owns the bus; it calls this after build_widget().
        """
        try:
            from hermes_cli.tui.tool_group import ToolGroup as _TG
            app = getattr(self, "app", None)  # type: ignore[attr-defined]
            if app is None:
                return
            for line in renderer.diff_lines:
                if line.startswith("+") and not line.startswith("+++"):
                    app.post_message(_TG.DiffStatUpdate(add=1, del_=0))
                elif line.startswith("-") and not line.startswith("---"):
                    app.post_message(_TG.DiffStatUpdate(add=0, del_=1))
        except Exception:
            _log.debug("_emit_diff_stat_for_renderer failed", exc_info=True)

    def _swap_renderer(
        self,
        new_renderer_cls: type,
        payload: "ToolPayload",
        cls_result: "ClassificationResult",
    ) -> None:
        from hermes_cli.tui.perf import measure

        with measure("renderer_swap_ms", budget_ms=50.0, silent=True):
            self._swap_renderer_impl(new_renderer_cls, payload, cls_result)

    def _swap_renderer_impl(
        self,
        new_renderer_cls: type,
        payload: "ToolPayload",
        cls_result: "ClassificationResult",
    ) -> None:
        if getattr(self._body_pane, "_err_body_locked", False):  # type: ignore[attr-defined]
            return  # TB3-6: don't disturb err-locked body
        if self._body_pane is None:  # type: ignore[attr-defined]
            # compose() hasn't run yet — defer until on_mount().
            self._pending_renderer_swap = (new_renderer_cls, payload, cls_result)  # type: ignore[attr-defined]
            _log.debug("_swap_renderer deferred (body_pane not yet mounted)")
            return
        # ExecuteCodeBlock (and future block-owns-rendering blocks) manage their
        # own body widgets. Assigning body_pane._renderer here would cause
        # _mount_body_with_deadline to destroy the block on next apply_density
        # and mount a bare renderer widget over it (showing "(no output)" when
        # the block's output is in CodeSection/OutputSection rather than
        # payload.output_raw).
        _block_ref = self._block  # type: ignore[attr-defined]
        if _block_ref is not None and getattr(_block_ref, "_owns_rendering", False):
            return
        # APV-E-2: thread view_state into renderer so FileRenderer can show
        # the awaiting-approval placeholder instead of proposed file content.
        _lookup = getattr(self, "_lookup_view_state", lambda: None)
        view_state = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
        # DTH-1: thread the resolver-computed decision so renderer.build() can
        # read resolver state (reason, clamp_rows) instead of synthesising it.
        decision = getattr(getattr(self, "_resolver", None), "_last_decision", None)
        if decision is None:
            # Resolver hasn't run yet for this block (pre-resolve race) — synthesise
            # at the call site with reason "swap-pre-resolve" so the source is
            # traceable. This is the ONLY synthesis path post-DTH inside _swap_renderer.
            # DTH-1-synthesis-allowed
            from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
            from hermes_cli.tui.services.tools import ToolCallState
            phase = view_state.state if view_state is not None else ToolCallState.COMPLETING
            density = view_state.density if view_state is not None else DensityTier.DEFAULT
            has_footer = self._has_footer_content()
            decision = LayoutDecision(
                tier=density, footer_visible=has_footer,
                width=0,  # unknown pre-resolve; matches LayoutInputs.width default
                reason="swap-pre-resolve", clamp_rows=None,
            )
        renderer = new_renderer_cls(payload, cls_result, app=self.app, view_state=view_state, decision=decision)  # type: ignore[attr-defined]
        # AUD7-JSON: clear streaming-tier raw content before building the Phase-C widget
        # when the incoming renderer cannot meaningfully stream (supports_streaming=False).
        # This prevents raw result JSON from persisting alongside or above the clean render.
        # AUD8-SKL H-SKL-2: set _renderer_swapped BEFORE the first clear so that any
        # late-arriving chunks (delivered via call_from_thread after this point) are
        # dropped and do not bleed into the Phase-C render.
        if not getattr(new_renderer_cls, "supports_streaming", True):
            if hasattr(self._block, "_renderer_swapped"):  # type: ignore[attr-defined]
                self._block._renderer_swapped = True  # type: ignore[attr-defined]
            body_pane = self._body_pane  # type: ignore[attr-defined]
            if body_pane is not None and hasattr(body_pane, "clear_streaming_lines"):
                body_pane.clear_streaming_lines()
                # L-A1: the clear removed the old body's logs; it is no longer previewable.
                body_pane._set_installed_renderer(None)
        # AUD8-SNP H-SNP-1: apply per-renderer visible_cap_override before building
        # the Phase-C body widget so OmissionBar thresholds fire correctly.
        override = getattr(renderer, "visible_cap_override", None)
        if override is not None and self._block is not None:  # type: ignore[attr-defined]
            self._block._visible_cap = int(override)  # type: ignore[attr-defined]
        # Capture the live renderer BEFORE any swap attempt so that double-failure
        # can truly revert to the original (STR-1 fix: was captured after first assignment).
        saved_renderer = self._body_pane._renderer  # type: ignore[attr-defined]
        try:
            new_widget = build_renderer_widget(self, renderer)
            self._body_pane._renderer = renderer  # only on success  # type: ignore[attr-defined]
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self._block._history_paged_output = True  # type: ignore[attr-defined]
            self.app._flash_hint(CAPACITY_TEXT, 2)
            return
        except Exception:
            _log.exception(
                "_swap_renderer: build_widget failed for %r; falling back to FallbackRenderer",
                type(renderer).__name__,
            )
            _lookup = getattr(self, "_lookup_view_state", lambda: None)
            view_state = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
            if view_state is not None:
                view_state.failed_renderer_classes.add(type(renderer))
            from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
            fallback_cls = dataclasses.replace(cls_result, confidence=0.0)
            fallback = FallbackRenderer(payload, fallback_cls, app=self.app, view_state=view_state, decision=decision)  # type: ignore[attr-defined]
            fell_back = False
            try:
                new_widget = build_renderer_widget(self, fallback)
                self._body_pane._renderer = fallback  # only on success  # type: ignore[attr-defined]
                fell_back = True
            except Exception:
                _log.warning(
                    "_swap_renderer: fallback build_widget also raised; reverting to previous renderer",
                    exc_info=True,
                )
                self._body_pane._renderer = saved_renderer  # truly the original  # type: ignore[attr-defined]
                return  # leave existing body intact
        if hasattr(renderer, "diff_lines"):
            self._emit_diff_stat_for_renderer(renderer)
        effective_renderer = self._body_pane._renderer  # fallback if fell_back, else renderer  # type: ignore[attr-defined]
        plain_text = (
            effective_renderer.copy_text()
            if hasattr(effective_renderer, "copy_text")
            else payload.output_raw
        )
        old_block = self._block  # type: ignore[attr-defined]
        if old_block is not None and hasattr(old_block, "replace_body_widget"):
            try:
                old_block.replace_body_widget(new_widget, plain_text=plain_text)
            except Exception:
                _log.exception("replace_body_widget() failed; keeping original body")
                return
            self._block = old_block  # type: ignore[attr-defined]
            self._body_pane._block = old_block  # type: ignore[attr-defined]
        else:
            # Fallback: no ToolBlock wrapper present — mount directly and update refs.
            existing = [
                c for c in self._body_pane.children  # type: ignore[attr-defined]
                if not getattr(c, "_is_placeholder", False)
            ]
            if existing:
                _log.warning(
                    "_swap_renderer: body_pane already has %d child(ren) before mount; "
                    "previous renderer was not cleaned up. stack:\n%s",
                    len(existing),
                    "".join(traceback.format_stack()),
                )
                for _child in existing:
                    _child.remove()
            self._body_pane.mount(new_widget)  # type: ignore[attr-defined]
            self._block = new_widget  # type: ignore[attr-defined]
            self._body_pane._block = new_widget  # type: ignore[attr-defined]
            # TB5-11: notify parent hierarchy that _block changed so any cached
            # parent._block references can be refreshed.
            try:
                from hermes_cli.tui.tool_blocks._shared import BlockSwapped
                _panel_id = getattr(self, "id", None)  # type: ignore[attr-defined]
                self.post_message(BlockSwapped(panel_id=_panel_id, new_block=new_widget))  # type: ignore[attr-defined]
            except Exception:
                _log.debug("TB5-11: BlockSwapped post failed", exc_info=True)
        # L-A1: replace/mount returned; the effective renderer's body is attached.
        self._body_pane._set_installed_renderer(effective_renderer)  # type: ignore[attr-defined]
        self._body_pane._history_renderer_owned = True  # type: ignore[attr-defined]
        # AUD8-SKL H-SKL-2: second clear after mount/build to sweep any lines that
        # arrived between the pre-mount clear and the DOM mutation completing.
        if not getattr(new_renderer_cls, "supports_streaming", True):
            _body_pane2 = self._body_pane  # type: ignore[attr-defined]
            if _body_pane2 is not None and hasattr(_body_pane2, "clear_streaming_lines"):
                _body_pane2.clear_streaming_lines()
        # APV-D-2: surface fallback in header glyph when FallbackRenderer was used.
        # No body-line separator is emitted; the ↶ glyph in the header suffix is the sole indicator.
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer as _FR
        _eff_renderer = getattr(self._body_pane, "_renderer", None)  # type: ignore[attr-defined]
        if isinstance(_eff_renderer, _FR):
            _fallback_hdr = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
            if _fallback_hdr is not None and hasattr(_fallback_hdr, "set_fallback_mode"):
                _fallback_hdr.set_fallback_mode(True)

    def _maybe_swap_renderer(
        self,
        result: "ClassificationResult",
        payload: "ToolPayload",
    ) -> None:
        if self._history_requires_paged_body():
            from hermes_cli.tui.transcript.resources import PAGED_CAPTION
            self.border_subtitle = PAGED_CAPTION
            return
        try:
            self.remove_class("--streaming")  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: remove_class may fail on partially initialized widget; swap continues; intentional_fire_and_forget
            pass
        try:
            from hermes_cli.tui.tool_payload import ResultKind
            from hermes_cli.tui.tool_category import ToolCategory
            from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
            from hermes_cli.tui.services.tools import ToolCallState

            _lookup = getattr(self, "_lookup_view_state", lambda: None)
            view = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
            override = view.user_kind_override if view is not None else None
            phase = view.state if view is not None else ToolCallState.COMPLETING
            density = view.density if view is not None else DensityTier.DEFAULT

            # TB4-7: view.kind axis is now owned by the classifier path (_update_kind_from_classifier);
            # _maybe_swap_renderer must not write it. Sanity-check in debug builds.
            if __debug__ and view is not None:
                if view.kind is not None and view.kind is not result:
                    _log.debug(
                        "_maybe_swap_renderer: result %r but view.kind is %r "
                        "(axis writer drift?)", result, view.kind,
                    )

            web_tool = payload.tool_name in WEB_TOOL_NAMES
            renderer_cls = pick_renderer(
                result, payload,
                phase=phase, density=density,
                user_kind_override=override,
            )

            if web_tool and getattr(self._block, "_renderer_output_raw", None) is None:
                # Received display data is inspectable but cannot establish completion.
                renderer_cls = FallbackRenderer
                received = getattr(self._block, "_all_rich", ())
                payload = dataclasses.replace(payload, output_raw="\n".join(line.plain for line in received))

            # H-RND-1: tool-name-keyed renderers (_kind_axis_keyed=False) must fire
            # regardless of classifier verdict — they are registered for exact tool names
            # (skill, browser_navigate, browser_snapshot) and pre-date the kind axis.
            # KO-3-A: only honor TEXT/EMPTY/SHELL early-returns when no override AND not name-keyed.
            is_tool_name_keyed = not getattr(renderer_cls, "_kind_axis_keyed", True)
            if not is_tool_name_keyed and override is None and not web_tool:
                if result.kind in (ResultKind.TEXT, ResultKind.EMPTY):
                    return
                if self._category == ToolCategory.SHELL:  # type: ignore[attr-defined]
                    return

            # TBC-2: if renderer_cls previously failed build_widget on this block,
            # skip it and use FallbackRenderer directly.
            if view is not None and renderer_cls in getattr(view, "failed_renderer_classes", frozenset()):
                renderer_cls = FallbackRenderer
            # When override is set and pick_renderer returns Fallback, that IS
            # the user's choice — swap to it. When override is None and
            # pick_renderer returns Fallback, fall back to existing "no swap"
            # behavior so the default plain body stays.
            if override is None and renderer_cls is FallbackRenderer and not web_tool:
                return
            self._swap_renderer(renderer_cls, payload, result)
        except Exception:
            _log.debug("Tool body renderer swap failed", exc_info=True)

    def _maybe_activate_mini(self, summary: "ResultSummaryV4") -> None:
        try:
            cli = getattr(self.app, "cli", None)  # type: ignore[attr-defined]
            if cli is None:
                return
            cfg = getattr(cli, "_cfg", None) or {}
            display_cfg = cfg.get("display", {}) if isinstance(cfg, dict) else {}
            if not display_cfg.get("auto_mini_mode", False):
                return
            from hermes_cli.tui.tool_category import ToolCategory
            exit_code = getattr(summary, "exit_code", None)
            stderr_raw = getattr(summary, "stderr_tail", None) or ""
            line_count = self._body_line_count()
            if self._category != ToolCategory.SHELL:  # type: ignore[attr-defined]
                return
            if exit_code != 0:
                return
            if line_count > 3:
                return
            if stderr_raw:
                return
            self.add_class("--minified")  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
            pass

    # ------------------------------------------------------------------
    # Auto-collapse
    # ------------------------------------------------------------------

    def _apply_complete_auto_collapse(self) -> None:
        from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS
        from hermes_cli.tui.tool_panel.density import DensityInputs
        from hermes_cli.tui.services.tools import ToolCallState

        # Only run after completion; no-op during live streaming.
        if self._result_summary_v4 is None:  # type: ignore[attr-defined]
            return

        threshold = _CATEGORY_DEFAULTS[self._category].default_collapsed_lines  # type: ignore[attr-defined]
        try:
            from hermes_cli.tui.tool_category import spec_for as _spec_for
            spec = _spec_for(self._tool_name or "")  # type: ignore[attr-defined]
            if spec.primary_result == "diff":
                threshold = 20
        except Exception:
            _log.debug("spec_for failed for %r", self._tool_name, exc_info=True)  # type: ignore[attr-defined]

        user_scrolled_up = False
        try:
            from textual.css.query import NoMatches
            output = self.app.query_one("#output-panel")  # type: ignore[attr-defined]
            if getattr(output, "_user_scrolled_up", False):
                user_scrolled_up = True
        except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
            pass

        has_focus = self.has_focus or bool(list(self.query("*:focus")))  # type: ignore[attr-defined]
        if has_focus:
            self._should_auto_collapse = True  # type: ignore[attr-defined]
            return

        _lookup = getattr(self, "_lookup_view_state", lambda: None)
        _vs = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
        phase = _vs.state if _vs is not None else ToolCallState.DONE
        _vs_kind = getattr(_vs, "kind", None) if _vs is not None else None
        kind = _vs_kind.kind if _vs_kind is not None else None

        # TB-6: read user_collapse_override from view-state when available; fall back to widget attr
        _view_collapse_override = (
            getattr(_vs, "user_collapse_override", None)
            if _vs is not None else None
        )
        _effective_collapse_override = (
            _view_collapse_override
            if _view_collapse_override is not None
            else getattr(self, "_user_collapse_override", False)  # type: ignore[attr-defined]
        )

        inputs = DensityInputs(
            phase=phase,
            is_error=bool(self._result_summary_v4.is_error),  # type: ignore[attr-defined]
            has_focus=False,  # focus check done above
            user_scrolled_up=user_scrolled_up,
            user_override=_effective_collapse_override,
            user_override_tier=self._user_override_tier,  # type: ignore[attr-defined]
            body_line_count=self._body_line_count(),
            threshold=threshold,
            row_budget=None,
            kind=kind,
            parent_clamp=self._parent_clamp_tier,  # type: ignore[attr-defined]
            is_streaming=(phase in (ToolCallState.STARTED, ToolCallState.STREAMING)),
        )
        prev_tier = self._resolver.tier  # type: ignore[attr-defined]
        self._resolver.resolve(inputs)  # type: ignore[attr-defined]

        # Flash only on auto-collapse transitions, not on user-driven resolves.
        if (not _effective_collapse_override
                and self._resolver.tier == DensityTier.COMPACT  # type: ignore[attr-defined]
                and prev_tier != DensityTier.COMPACT):
            line_count = self._body_line_count()
            if self._saved_visible_start is None and self._block is not None:  # type: ignore[attr-defined]
                visible_cap = int(getattr(self._block, "_visible_cap", 200) or 200)  # type: ignore[attr-defined]
                self._saved_visible_start = max(0, line_count - visible_cap)  # type: ignore[attr-defined]
            self._flash_header(f"▾ auto-collapsed ({line_count} lines)", tone="success")  # type: ignore[attr-defined]  # il-glyph-exempt: pre-DSR literal

    # ------------------------------------------------------------------
    # Main completion entry point
    # ------------------------------------------------------------------

    def set_result_summary(self, summary: "ResultSummaryV4") -> None:
        self._result_summary_v4 = summary  # type: ignore[attr-defined]
        self._completed_at = time.monotonic()  # type: ignore[attr-defined]

        final_state = "error" if summary.is_error else "ok"
        if summary.is_error:
            self.add_class("tool-panel--error")  # type: ignore[attr-defined]
            self.remove_class("--completed")  # type: ignore[attr-defined]
            # Eager uncollapse — resolver (_apply_complete_auto_collapse) is never called for
            # error completions (_post_complete_tidy returns early). This write is the sole owner.
            self.collapsed = False  # type: ignore[attr-defined]
        else:
            self.remove_class("tool-panel--error")  # type: ignore[attr-defined]
            self.add_class("--completed")  # type: ignore[attr-defined]
        header = getattr(self._block, "_header", None)  # type: ignore[attr-defined]
        line_count = self._body_line_count()
        if header is not None:
            header._is_complete = True
            header._tool_icon_error = summary.is_error
            if self._completed_at is not None:
                elapsed = self._completed_at - self._start_time  # type: ignore[attr-defined]
                header._duration = f"{elapsed:.1f}s"
                header._duration_seconds = elapsed
            header._line_count = line_count
            header._has_affordances = line_count > 3
            if summary.primary is not None:
                header._primary_hero = summary.primary
            header._error_kind = summary.error_kind
            header._exit_code = getattr(summary, "exit_code", None)
            header._header_chips = []
            header.refresh()

        if not summary.is_error:
            block_microcopy_shown = getattr(self._block, "_microcopy_shown", True)  # type: ignore[attr-defined]
            if not block_microcopy_shown and header is not None:
                try:
                    self.app.feedback.flash(  # type: ignore[attr-defined]
                        f"tool-header::{self.id}",  # type: ignore[attr-defined]
                        "done",
                        duration=0.5,
                        tone="success",
                    )
                except KeyError:  # il-ex-1-exempt: swallow
                    _log.debug(
                        "tool-header channel missing for 'done' flash on panel id=%r — "
                        "decorative; if seen post-fix this is an adoption re-registration desync",
                        self.id,  # type: ignore[attr-defined]
                    )
                except Exception:
                    _log.exception(
                        "tool-header 'done' flash failed on panel id=%r",
                        self.id,  # type: ignore[attr-defined]
                    )

        self._update_kind_from_classifier(line_count)

        if self._footer_pane is not None:  # type: ignore[attr-defined]
            promoted: frozenset[str] = frozenset()
            if summary.primary and summary.primary.startswith("✓"):  # il-glyph-exempt: pre-DSR literal
                promoted = frozenset(
                    c.text for c in summary.chips if c.text in summary.primary
                )
            self._footer_pane.update_summary_v4(summary, promoted_chip_texts=promoted)  # type: ignore[attr-defined]

        # ER-1: body owns stderr evidence — propagate stderr_tail to ToolBodyContainer
        body = getattr(self._block, "_body", None)  # type: ignore[attr-defined]
        if body is not None and hasattr(body, "set_stderr_tail"):
            body.set_stderr_tail(summary.stderr_tail or None)

        if getattr(self, '_footer_pane', None) is not None:
            show = self._has_footer_content()
            self._footer_pane.styles.display = "block" if show else "none"  # type: ignore[attr-defined]

        self.post_message(self.__class__.Completed())  # type: ignore[attr-defined]

        self._schedule_age_ticks()

        import os as _os
        if _os.environ.get("HERMES_DETERMINISTIC"):
            self._post_complete_tidy(summary)
        else:
            try:
                self.add_class("--completing")  # type: ignore[attr-defined]
            except AttributeError:  # il-ex-1-exempt: noqa: bare-except
                pass
            self.call_after_refresh(self._post_complete_tidy, summary)  # type: ignore[attr-defined]

    def set_result_summary_v4(self, summary: "ResultSummaryV4") -> None:
        self.set_result_summary(summary)

    def _post_complete_tidy(self, summary: "ResultSummaryV4") -> None:
        try:
            self.remove_class("--completing")  # type: ignore[attr-defined]
        except AttributeError:  # il-ex-1-exempt: noqa: bare-except
            pass

        if summary.is_error:
            # set_result_summary is the sole writer of collapsed=False for errors;
            # writing it again here would cause duplicate writes when call_after_refresh
            # runs synchronously (e.g. in tests with HERMES_DETERMINISTIC or fake panels).
            return

        did_collapse = False
        # TB-6: prefer view-state for user_collapse_override; fall back to widget attr
        _lookup = getattr(self, "_lookup_view_state", lambda: None)
        _vs = getattr(self, "_view_state", None) or _lookup()  # type: ignore[attr-defined]
        _collapse_override = (
            getattr(_vs, "user_collapse_override", None)
            if _vs is not None else None
        )
        if _collapse_override is None:
            _collapse_override = getattr(self, "_user_collapse_override", False)  # type: ignore[attr-defined]
        if not _collapse_override:
            before = self.collapsed  # type: ignore[attr-defined]
            self._apply_complete_auto_collapse()
            did_collapse = self.collapsed and not before  # type: ignore[attr-defined]

        self._maybe_activate_mini(summary)

        if self._footer_pane is not None:  # type: ignore[attr-defined]
            self._footer_pane._refresh_visibility()  # type: ignore[attr-defined]

    # ------------------------------------------------------------------
    # C2 (Spec 38): BlockSwapped handler — keep cached refs coherent
    # after _swap_renderer reassigns self._block to a new widget.
    # ------------------------------------------------------------------

    def on_block_swapped(self, message) -> None:  # type: ignore[override]
        """Handle BlockSwapped — refresh self._block / body-pane / footer caches.

        Posted by _swap_renderer's no-ToolBlock fallback path. The post site
        updates self._block and self._body_pane._block synchronously; this
        handler covers any other panel-level caches and prompts a footer refresh
        so a stale "still streaming" read (now guarded by _block_alive) clears.
        """
        try:
            new_block = getattr(message, "new_block", None)
            _panel_id = getattr(message, "panel_id", None)
            # Confirm this BlockSwapped is for us (panel_id match) before mutating.
            if _panel_id is not None and getattr(self, "id", None) != _panel_id:  # type: ignore[attr-defined]
                return
            if new_block is not None:
                # Both already updated at post-time; idempotent re-assign is safe.
                self._block = new_block  # type: ignore[attr-defined]
                if self._body_pane is not None:  # type: ignore[attr-defined]
                    self._body_pane._block = new_block  # type: ignore[attr-defined]
            # Footer's _is_streaming computation depends on _block flags; refresh.
            if self._footer_pane is not None:  # type: ignore[attr-defined]
                try:
                    self._footer_pane._rebuild_chips()  # type: ignore[attr-defined]
                except Exception:  # il-ex-1-exempt: footer detached/unavailable during swap; safe to skip; intentional_fire_and_forget
                    pass
        except Exception:
            _log.debug("on_block_swapped: handler failed", exc_info=True)
