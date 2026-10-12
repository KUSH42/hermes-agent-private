"""Spec 07 — Renderer-swap revert + emoji-image dedup chokepoints.

Spec: /home/xush/.hermes/2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md
Fixes: STR-1, STR-2, STR-3, STR-4, STR-10, STR-15
"""
from __future__ import annotations

import ast
import pathlib
import textwrap
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"
_COMPLETION_PATH = _TUI_ROOT / "tool_panel" / "_completion.py"
_RESPONSE_FLOW_PATH = _TUI_ROOT / "response_flow.py"


class _ProseLogStub:
    """Minimal prose log stub that records write calls."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.scrollable_content_region = MagicMock(width=80)

    def write_with_source(self, rich_text, plain: str, *args, **kwargs) -> None:
        self.calls.append(("wws", plain))

    def write_inline(self, spans) -> None:
        self.calls.append(("inline", spans))

    def write(self, content, *args, **kwargs) -> None:
        self.calls.append(("write", content))

    def clear(self) -> None:
        self.calls.append(("clear",))


def _make_flow_engine() -> tuple[ResponseFlowEngine, _ProseLogStub]:
    """Return a minimal ResponseFlowEngine wired to a prose log stub."""
    from collections import deque

    prose_log = _ProseLogStub()
    # flow_panel: lightweight stub for ResponseFlowEngine (not an OutputPanel spec mock)
    flow_panel = MagicMock()
    flow_panel.current_prose_log.return_value = prose_log
    flow_panel.show_response_rule = MagicMock()
    import threading
    flow_panel.app._thread_id = threading.get_ident()
    flow_panel.app.call_from_thread = MagicMock()

    eng = ResponseFlowEngine(panel=flow_panel)
    eng._prose_log = prose_log
    eng._tracked_prose_log = prose_log
    return eng, prose_log


def _make_emoji_engine() -> tuple[ResponseFlowEngine, _ProseLogStub]:
    """Return engine wired with a registry stub that recognises 'rocket' and 'check'."""
    eng, prose_log = _make_flow_engine()

    registry = MagicMock()

    def _get(name):
        if name in ("rocket", "check", "snake"):
            entry = MagicMock()
            entry.path = f"/fake/{name}.png"
            entry.cell_width = 2
            entry.cell_height = 1
            return entry
        return None

    registry.get.side_effect = _get
    eng._emoji_registry = registry
    eng._emoji_images_enabled = True
    eng._has_image_support = lambda: True
    return eng, prose_log


# ---------------------------------------------------------------------------
# TestSwapRendererRevert — STR-1
# ---------------------------------------------------------------------------

class TestSwapRendererRevert:

    def _make_panel(self):
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory

        panel = _ToolPanelCompletionMixin()
        panel._block = MagicMock()
        panel._body_pane = MagicMock()
        panel.app = MagicMock()

        payload = ToolPayload(
            tool_name="bash",
            category=ToolCategory.SHELL,
            args={},
            input_display=None,
            output_raw="output",
            line_count=0,
        )
        cls_result = ClassificationResult(ResultKind.TEXT, 0.5)
        return panel, payload, cls_result

    def test_swap_renderer_revert_on_double_failure(self):
        """STR-1: when both build_widget() calls raise, _body_pane._renderer reverts to
        the original renderer (renderer0), NOT the failed renderer1."""
        panel, payload, cls_result = self._make_panel()

        # Set original renderer on body pane
        renderer0 = MagicMock(name="renderer0")
        panel._body_pane._renderer = renderer0

        class _FailRenderer:
            def __init__(self, p, c, *, app=None):
                pass

            def build_widget(self):
                raise RuntimeError("intentional failure")

        class _FailFallback:
            def __init__(self, p, c, *, app=None):
                pass

            def build_widget(self):
                raise RuntimeError("fallback also fails")

        with patch(
            "hermes_cli.tui.body_renderers.fallback.FallbackRenderer",
            _FailFallback,
        ):
            panel._swap_renderer(_FailRenderer, payload, cls_result)

        # Must revert to renderer0, not renderer1
        assert panel._body_pane._renderer is renderer0, (
            "Expected _body_pane._renderer to be the original renderer0 after double failure; "
            f"got {panel._body_pane._renderer!r}"
        )

    def test_swap_renderer_fallback_success(self):
        """STR-1: when primary fails but fallback succeeds, _body_pane._renderer is
        the fallback instance (not renderer1 or renderer0)."""
        panel, payload, cls_result = self._make_panel()

        renderer0 = MagicMock(name="renderer0")
        panel._body_pane._renderer = renderer0
        panel._block = MagicMock(spec=["replace_body_widget"])
        panel._block.replace_body_widget = MagicMock()

        class _FailRenderer:
            def __init__(self, p, c, *, app=None):
                pass

            def build_widget(self):
                raise RuntimeError("primary fails")

        _fallback_instances: list = []

        class _GoodFallback:
            def __init__(self, p, c, *, app=None):
                _fallback_instances.append(self)

            def build_widget(self):
                return MagicMock(name="fallback_widget")

            def copy_text(self):
                return "fallback output"

        with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer", _GoodFallback), \
             patch.object(panel, "_emit_diff_stat_for_renderer", MagicMock(), create=True):
            panel._swap_renderer(_FailRenderer, payload, cls_result)

        assert len(_fallback_instances) == 1
        assert panel._body_pane._renderer is _fallback_instances[0], (
            "Expected _body_pane._renderer to be the fallback instance after primary failure"
        )


# ---------------------------------------------------------------------------
# TestEmojiInlineChokepoint — STR-2
# ---------------------------------------------------------------------------

class TestEmojiInlineChokepoint:

    def test_emoji_own_commit_calls_assert_log_invariant(self):
        """STR-2: own-commit path in _write_prose_inline_emojis calls _assert_log_invariant
        via _commit_to_log_inline (not the manual append path that bypassed it)."""
        eng, prose_log = _make_emoji_engine()
        invariant_calls: list[str] = []
        orig = eng._assert_log_invariant

        def _spy(site: str) -> None:
            invariant_calls.append(site)
            orig(site)

        eng._assert_log_invariant = _spy

        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()):
            result = eng._write_prose_inline_emojis(Text("hello :snake:"), "hello :snake:")

        assert result is True
        assert "_commit_to_log_inline" in invariant_calls, (
            "_assert_log_invariant must be called with site='_commit_to_log_inline'"
        )

    def test_emoji_own_commit_ispd1_dedup(self):
        """STR-2: _commit_to_log_inline runs ISPD-1 dedup; committing an emoji-variant
        of the last line must not produce a second log entry."""
        eng, prose_log = _make_emoji_engine()

        # Commit base plain via normal _commit_to_log path
        eng._commit_to_log(Text("hello 🚀"), "hello 🚀")
        assert len(eng._log_plains) == 1

        # Now commit "hello ✅" — same normalised key (both are single emoji suffix)
        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()), \
             patch("hermes_cli.tui.response_flow._normalise_trailing_emoji") as mock_norm:
            # Make both normalise to the same key (simulating emoji variant)
            mock_norm.side_effect = lambda s: s.replace("🚀", "EMOJI").replace("✅", "EMOJI")
            eng._commit_to_log_inline([], Text("hello ✅"), "hello ✅")

        # Should still be 1 entry (ISPD-1 dedup fired)
        assert len(eng._log_plains) == 1, (
            "ISPD-1 dedup in _commit_to_log_inline must prevent duplicate emoji-variant entry"
        )


# ---------------------------------------------------------------------------
# TestInlineImagePrefixExtension — STR-15
# ---------------------------------------------------------------------------

class TestInlineImagePrefixExtension:

    def test_prefix_extension_does_not_overwrite_image_line(self):
        """STR-15: if prev_idx has an ImageSpan, _apply_write_to_log must NOT be
        called; the new line must commit as a fresh entry."""
        eng, prose_log = _make_emoji_engine()

        from hermes_cli.tui.inline_prose import ImageSpan, TextSpan

        # Build a fake prev_text with an ImageSpan in _spans.
        # prev_plain is "hello " (no emoji token), so the new line "hello :snake:"
        # starts with prev_plain → prefix-extension branch.
        prev_text = Text("hello ")
        fake_image_span = MagicMock(spec=ImageSpan)
        # Rich Text stores spans in _spans; inject our fake image span
        try:
            prev_text._spans.append(fake_image_span)
        except AttributeError:
            object.__setattr__(prev_text, "_spans", [fake_image_span])

        # Wire engine: prev_idx = 0 pointing to this image line
        eng._log_texts.append(prev_text)
        eng._log_plains.append("hello ")
        eng._logical_index = 1
        eng._last_prose_idx = 0

        apply_write_calls: list = []

        with patch.object(eng, "_apply_write_to_log", side_effect=lambda *a: apply_write_calls.append(a)), \
             patch("hermes_cli.tui.inline_prose.ImageSpan", ImageSpan), \
             patch("hermes_cli.tui.inline_prose.TextSpan", TextSpan):
            # "hello :snake:" starts with "hello " → prefix-extension match
            # "snake" is in registry so found_image=True → function proceeds
            eng._write_prose_inline_emojis(Text("hello :snake:"), "hello :snake:")

        assert len(apply_write_calls) == 0, (
            "_apply_write_to_log must not be called when prev line has an ImageSpan; "
            f"apply_write_calls={apply_write_calls}"
        )
        # A fresh commit must have been made (log grows to 2)
        assert len(eng._log_plains) == 2, (
            f"Expected 2 log entries after fresh commit; got {eng._log_plains}"
        )

    def test_prefix_extension_non_image_line_still_applies_write(self):
        """STR-15: for a plain (non-image) prev line, the existing _apply_write_to_log
        path still fires on prefix-extension."""
        eng, prose_log = _make_emoji_engine()

        from hermes_cli.tui.inline_prose import ImageSpan, TextSpan

        # Plain text prev line (no ImageSpan in _spans)
        prev_text = Text("hello ")
        # Ensure _spans is empty (no image spans)
        if hasattr(prev_text, "_spans"):
            prev_text._spans.clear()

        eng._log_texts.append(prev_text)
        eng._log_plains.append("hello ")
        eng._logical_index = 1
        eng._last_prose_idx = 0

        apply_write_calls: list = []

        with patch.object(eng, "_apply_write_to_log", side_effect=lambda *a: apply_write_calls.append(a)), \
             patch("hermes_cli.tui.inline_prose.ImageSpan", ImageSpan), \
             patch("hermes_cli.tui.inline_prose.TextSpan", TextSpan):
            # "hello :snake:" starts with "hello " → prefix-extension; prev has no image
            eng._write_prose_inline_emojis(Text("hello :snake:"), "hello :snake:")

        assert len(apply_write_calls) == 1, (
            "_apply_write_to_log must be called for plain (non-image) prefix-extension; "
            f"apply_write_calls={apply_write_calls}"
        )


# ---------------------------------------------------------------------------
# TestHeadingFlushOrder — STR-3
# ---------------------------------------------------------------------------

class TestHeadingFlushOrder:

    def test_heading_flushed_before_fence(self):
        """STR-3: a stashed heading must appear before fence code in log order.

        Verifies that _flush_pending_heading() is called BEFORE _state is set
        to IN_CODE in the fence-open branch of _dispatch_normal_state.
        """
        eng, prose_log = _make_flow_engine()

        # Stash a heading manually (simulates "# Title" having been processed)
        eng._pending_heading = (Text("Title"), "Title")
        eng._sync_prose_log = MagicMock()

        # Mock _open_code_block to avoid requiring a DOM app context
        mock_code_block = MagicMock()
        mock_code_block.append_line = MagicMock()
        eng._open_code_block = MagicMock(return_value=mock_code_block)

        # Trigger fence-open: this should flush the heading then open the code state
        result = eng._dispatch_normal_state("```py", intro_candidate=False)

        assert result is True
        # Heading must have been committed (flushed before state transition)
        heading_plains = [p for p in eng._log_plains if "Title" in p]
        assert heading_plains, (
            f"Heading 'Title' must be in _log_plains after fence-open; got {eng._log_plains}"
        )
        # State must now be IN_CODE
        assert eng._state == "IN_CODE"

    def test_heading_flushed_before_indented_code(self):
        """STR-3: a stashed heading must appear before indented-code block in log order."""
        eng, prose_log = _make_flow_engine()

        # Stash heading and set up blank prev_raw so the indented-code gate opens
        eng._pending_heading = (Text("Title"), "Title")
        eng._sync_prose_log = MagicMock()
        eng._prev_raw = ""  # blank prev line required by is_indented_code gate

        mock_code_block = MagicMock()
        mock_code_block.append_line = MagicMock()
        eng._open_code_block = MagicMock(return_value=mock_code_block)

        result = eng._dispatch_normal_state("    indented_code_line", intro_candidate=False)

        assert result is True
        heading_plains = [p for p in eng._log_plains if "Title" in p]
        assert heading_plains, (
            f"Heading 'Title' must be in _log_plains after indented-code open; got {eng._log_plains}"
        )
        assert eng._state == "IN_INDENTED_CODE"


# ---------------------------------------------------------------------------
# TestShortcodeSubstitution — STR-4
# ---------------------------------------------------------------------------

class TestShortcodeSubstitution:

    def _make_engine_no_image_registry(self):
        """Engine with an EMPTY image registry so _substitute_unicode_shortcodes
        actually substitutes shortcodes (it skips tokens owned by the image registry)."""
        eng, prose_log = _make_flow_engine()
        # Registry returns None for everything → shortcode_to_unicode fallback fires
        empty_registry = MagicMock()
        empty_registry.get.return_value = None
        eng._emoji_registry = empty_registry
        return eng, prose_log

    def test_footnote_shortcode_substituted(self):
        """STR-4: footnote body must have :rocket: resolved to 🚀 before commit."""
        eng, prose_log = self._make_engine_no_image_registry()

        # Inject a footnote definition with a shortcode
        eng._footnote_defs = {"1": "see :rocket: for context"}
        eng._footnote_order = ["1"]

        eng._render_footnote_section()

        committed_plains = eng._log_plains
        # STR-4 fix: :rocket: must be resolved to 🚀 before commit
        for p in committed_plains:
            assert ":rocket:" not in p, (
                f"Footnote shortcode ':rocket:' was not substituted; committed plain: {p!r}"
            )
        # At least one entry must contain the emoji (separator line is also committed)
        footnote_plains = [p for p in committed_plains if "🚀" in p]
        assert footnote_plains, (
            f"Expected at least one plain with 🚀 after substitution; got {committed_plains}"
        )

    def test_fence_fallback_shortcode_substituted(self):
        """STR-4: single-line fence-fallback prose path applies shortcode substitution."""
        eng, prose_log = self._make_engine_no_image_registry()

        # Single line → takes the else branch (single-line path) in _flush_code_fence_buffer
        eng._code_fence_buffer = [":fire: hot line"]
        eng._flush_code_fence_buffer()

        committed_plains = eng._log_plains
        # :fire: should be resolved to 🔥; raw ":fire:" must not survive
        for p in committed_plains:
            assert ":fire:" not in p, (
                f"Fence single-line shortcode ':fire:' was not substituted; committed plain: {p!r}"
            )
        fire_plains = [p for p in committed_plains if "🔥" in p]
        assert fire_plains, (
            f"Expected committed plain with 🔥 after substitution; got {committed_plains}"
        )


# ---------------------------------------------------------------------------
# TestEmitRuleDupRing — STR-10
# ---------------------------------------------------------------------------

class TestEmitRuleDupRing:

    def test_emit_rule_combined_key_in_ring(self):
        """STR-10: after _emit_rule with a pending heading, _dup_body_ring must contain
        both the heading key and the combined heading+rule key."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji

        eng, prose_log = _make_flow_engine()

        # Use a plain long enough to exceed _DUP_BODY_MIN_LEN (40 chars)
        plain = "## This is a section title that is long enough"
        rt = Text(plain)
        eng._pending_heading = (rt, plain)
        eng._sync_prose_log = MagicMock()

        heading_key = _normalise_trailing_emoji(plain)
        combined_key = _normalise_trailing_emoji(plain + "\n---")

        eng._emit_rule()

        assert heading_key in eng._dup_body_ring, (
            f"heading_key={heading_key!r} must be in _dup_body_ring"
        )
        assert combined_key in eng._dup_body_ring, (
            f"combined_key={combined_key!r} must be in _dup_body_ring after STR-10 fix"
        )

    def test_emit_rule_solo_heading_not_suppressed_after_rule(self):
        """STR-10: emitting a solo heading after heading+rule must NOT be suppressed,
        because the combined key (heading+rule) is in the ring but the solo heading
        key alone should still allow a fresh heading emit."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji

        eng, prose_log = _make_flow_engine()

        plain = "## This is a section title that is long enough"
        rt = Text(plain)

        # Turn 1: emit heading + rule
        eng._pending_heading = (rt, plain)
        eng._sync_prose_log = MagicMock()
        eng._emit_rule()

        len_after_rule = len(eng._log_plains)

        # Turn 2: emit solo heading (no rule follows)
        # The heading should NOT be suppressed (heading_key is in ring, BUT
        # _flush_pending_heading emits via _write_prose, which doesn't check dup_body_ring)
        eng._pending_heading = (rt.copy(), plain)
        eng._flush_pending_heading()

        # The solo heading must appear — len should grow by at least 1
        assert len(eng._log_plains) > len_after_rule, (
            "Solo heading after heading+rule must not be suppressed"
        )


# ---------------------------------------------------------------------------
# TestILSTREAM1 — invariant gate (AST sweeps)
# ---------------------------------------------------------------------------

class TestILSTREAM1:

    def test_str1_gate_saved_renderer_before_try(self):
        """STR-1 gate: every self._body_pane._renderer = ... inside _completion.py
        is either (a) inside a try block with saved_renderer captured at same scope,
        or (b) reading from saved_renderer in an except/else block."""
        src = _COMPLETION_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)

        # Walk function bodies to find _swap_renderer
        swap_fn = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_swap_renderer":
                swap_fn = node
                break

        assert swap_fn is not None, "_swap_renderer function not found in _completion.py"

        # Find all assignments of the form `self._body_pane._renderer = ...`
        renderer_assigns: list[ast.Assign] = []
        for node in ast.walk(swap_fn):
            if not isinstance(node, ast.Assign):
                continue
            for tgt in node.targets:
                if (
                    isinstance(tgt, ast.Attribute)
                    and tgt.attr == "_renderer"
                    and isinstance(tgt.value, ast.Attribute)
                    and tgt.value.attr == "_body_pane"
                ):
                    renderer_assigns.append(node)

        assert len(renderer_assigns) >= 3, (
            f"Expected at least 3 renderer assignments in _swap_renderer; found {len(renderer_assigns)}"
        )

        # Find `saved_renderer = self._body_pane._renderer` assignment
        saved_captures = []
        for node in ast.walk(swap_fn):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "saved_renderer":
                        # Check it reads from self._body_pane._renderer
                        val = node.value
                        if (
                            isinstance(val, ast.Attribute)
                            and val.attr == "_renderer"
                            and isinstance(val.value, ast.Attribute)
                            and val.value.attr == "_body_pane"
                        ):
                            saved_captures.append(node)

        assert len(saved_captures) >= 1, (
            "saved_renderer = self._body_pane._renderer capture must exist in _swap_renderer"
        )

        # The saved_renderer capture line must appear BEFORE the first try block
        # (i.e. it must have a lower lineno than the first try node in _swap_renderer)
        try_nodes = [n for n in ast.walk(swap_fn) if isinstance(n, ast.Try)]
        assert try_nodes, "No try block found in _swap_renderer"
        first_try_line = min(n.lineno for n in try_nodes)
        capture_line = saved_captures[0].lineno
        assert capture_line < first_try_line, (
            f"saved_renderer capture (line {capture_line}) must precede first try block "
            f"(line {first_try_line}) in _swap_renderer"
        )

    def test_str2_gate_no_direct_log_appends_in_inline_emojis(self):
        """STR-2 gate: _write_prose_inline_emojis must not contain direct
        _log_texts.append or _log_plains.append calls."""
        src = _RESPONSE_FLOW_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)

        inline_fn = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_write_prose_inline_emojis":
                inline_fn = node
                break

        assert inline_fn is not None, "_write_prose_inline_emojis not found in response_flow.py"

        violations: list[str] = []
        for node in ast.walk(inline_fn):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            # Match self._log_texts.append(...) or self._log_plains.append(...)
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "append"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr in ("_log_texts", "_log_plains")
            ):
                violations.append(
                    f"line {node.lineno}: direct {func.value.attr}.append() in _write_prose_inline_emojis"
                )

        assert not violations, (
            "STR-2 gate: direct log appends found in _write_prose_inline_emojis:\n"
            + "\n".join(violations)
        )

    def test_str3_gate_flush_heading_in_three_branches(self):
        """STR-3 gate: in _dispatch_normal_state, the block-math-open, fence-open, and
        indented-code-start branches all call _flush_pending_heading before transitioning
        self._state."""
        src = _RESPONSE_FLOW_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)

        dispatch_fn = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_dispatch_normal_state":
                dispatch_fn = node
                break

        assert dispatch_fn is not None, "_dispatch_normal_state not found in response_flow.py"

        # Collect all state assignments (self._state = ...) and all _flush_pending_heading calls
        # within the function body. For each state assignment, check that a
        # _flush_pending_heading call exists at a strictly lower line number within the same
        # if-block scope.
        #
        # Strategy: collect (lineno, kind) pairs in order, then for each state assignment
        # that isn't "IN_CODE recovery" verify the preceding flush call exists.

        events: list[tuple[int, str]] = []

        for node in ast.walk(dispatch_fn):
            # _flush_pending_heading() calls
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "_flush_pending_heading"
            ):
                events.append((node.lineno, "flush"))

            # self._state = "..." assignments
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and tgt.attr == "_state"
                        and isinstance(tgt.value, ast.Name)
                        and tgt.value.id == "self"
                    ):
                        if isinstance(node.value, ast.Constant):
                            events.append((node.lineno, f"state_assign:{node.value.value}"))

        events.sort(key=lambda e: e[0])

        # For each state assignment to IN_MATH, IN_CODE, IN_INDENTED_CODE,
        # assert there is a preceding flush at a lower lineno
        wanted_states = {"IN_MATH", "IN_CODE", "IN_INDENTED_CODE"}
        missing: list[str] = []
        flush_lines_seen: list[int] = []

        for lineno, kind in events:
            if kind == "flush":
                flush_lines_seen.append(lineno)
            elif kind.startswith("state_assign:"):
                state_val = kind.split(":", 1)[1]
                if state_val in wanted_states:
                    # Check at least one flush appears before this line
                    preceding = [fl for fl in flush_lines_seen if fl < lineno]
                    if not preceding:
                        missing.append(
                            f"No _flush_pending_heading before self._state = {state_val!r} "
                            f"at line {lineno}"
                        )

        assert not missing, (
            "STR-3 gate failures:\n" + "\n".join(missing)
        )
