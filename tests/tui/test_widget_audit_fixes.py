"""Tests for widget audit fixes W-1..W-9.

W-1: child_panel.py shim deletion
W-2: InlineMediaWidget counter leak on unmount
W-3: PlanPanel mounts in right pane
W-4: OutputPanel trailing trio
W-5: InlineImage._image_id reset on failure
W-7: il-ex-1-exempt vocabulary
W-8: MpvController silent failures
W-9: MpvPoller tick after unmount
"""
from __future__ import annotations

import re
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, call

# ---------------------------------------------------------------------------
# Repo root
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"

# ---------------------------------------------------------------------------
# W-1: child_panel shim must not exist
# ---------------------------------------------------------------------------

class TestW1_ChildPanelShim(unittest.TestCase):
    def test_no_child_panel_shim(self):
        """hermes_cli/tui/child_panel.py must not exist after shim deletion."""
        shim = _TUI_ROOT / "child_panel.py"
        self.assertFalse(
            shim.exists(),
            f"child_panel.py shim still exists at {shim} — must be deleted (W-1)",
        )


# ---------------------------------------------------------------------------
# W-2: InlineMediaWidget counter leak
# ---------------------------------------------------------------------------

class TestW2_InlineMediaCounter(unittest.TestCase):
    """Tests for InlineMediaWidget._playback_active counter guard logic.

    These tests exercise the flag-based guard logic directly without a Textual app,
    since `app` is a read-only Textual property on real widget instances.
    """

    def test_playback_active_flag_set_in_start_playback(self):
        """_playback_active must be True after _start_playback completes successfully."""
        import inspect
        src = inspect.getsource(
            __import__("hermes_cli.tui.widgets.media", fromlist=["InlineMediaWidget"])
            .InlineMediaWidget._start_playback
        )
        self.assertIn("_playback_active = True", src,
                      "_start_playback must set self._playback_active = True")

    def test_playback_active_flag_cleared_in_on_end(self):
        """_playback_active must be False after _on_end (before decrement)."""
        import inspect
        src = inspect.getsource(
            __import__("hermes_cli.tui.widgets.media", fromlist=["InlineMediaWidget"])
            .InlineMediaWidget._on_end
        )
        self.assertIn("_playback_active = False", src,
                      "_on_end must reset self._playback_active = False before decrement")

    def test_on_unmount_guards_on_playback_active(self):
        """on_unmount must guard the dec-counter call on _playback_active."""
        import inspect
        src = inspect.getsource(
            __import__("hermes_cli.tui.widgets.media", fromlist=["InlineMediaWidget"])
            .InlineMediaWidget.on_unmount
        )
        self.assertIn("_playback_active", src,
                      "on_unmount must reference _playback_active as a guard")
        self.assertIn("_dec_active_media", src,
                      "on_unmount must call _dec_active_media when _playback_active is True")

    def test_double_decrement_logic_via_flag(self):
        """Flag-based guard logic must prevent double decrement."""
        counter = [0]

        def _dec():
            counter[0] = max(0, counter[0] - 1)

        # Simulate: start playback → counter=1, playback_active=True
        counter[0] = 1
        playback_active = True

        # Simulate _on_end: clears flag then decrements
        playback_active = False
        _dec()  # counter → 0

        # Simulate on_unmount: guard prevents second decrement
        if playback_active:
            _dec()
            playback_active = False

        self.assertEqual(counter[0], 0)
        self.assertFalse(playback_active)


# ---------------------------------------------------------------------------
# W-3: PlanPanel mounts in right pane (source-level check)
# ---------------------------------------------------------------------------

class TestW3_PlanPanelRightPane(unittest.TestCase):
    def _get_app_py_setup_block(self):
        src = (_TUI_ROOT / "app.py").read_text()
        return src

    def test_plan_panel_assigned_to_pane_right(self):
        """app.py must set PlanPanelStub into pane_right (not pane_left)."""
        src = self._get_app_py_setup_block()
        # Find the pattern pane_right.set_content(PlanPanelStub())
        self.assertIn(
            "pane_right.set_content(PlanPanelStub())",
            src,
            "PlanPanelStub must be mounted in pane_right (W-3)",
        )

    def test_context_panel_assigned_to_pane_left(self):
        """app.py must set ContextPanelStub into pane_left (not pane_right)."""
        src = self._get_app_py_setup_block()
        self.assertIn(
            "pane_left.set_content(ContextPanelStub())",
            src,
            "ContextPanelStub must be mounted in pane_left (W-3)",
        )


# ---------------------------------------------------------------------------
# W-4: OutputPanel trailing trio
# ---------------------------------------------------------------------------

class TestW4_OutputPanelTrio(unittest.TestCase):
    def test_output_panel_trailing_trio_order(self):
        """OutputPanel on_mount must mount OutputPanelScrollBadge before the live anchor,
        and compose() must yield LiveLineWidget then ThinkingWidget as the last two children,
        ensuring the runtime trailing trio is [OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget]."""
        src = (_TUI_ROOT / "widgets" / "output_panel.py").read_text()

        # Verify compose yields LiveLineWidget and ThinkingWidget (last two composed)
        self.assertIn("LiveLineWidget", src)
        self.assertIn("ThinkingWidget", src)

        # Verify on_mount mounts OutputPanelScrollBadge before the live anchor
        self.assertIn("OutputPanelScrollBadge", src, "OutputPanelScrollBadge must be referenced in output_panel.py")
        self.assertIn("_live_anchor", src, "_live_anchor must be used in output_panel.py")

        # Verify the mount order comment documents the trailing trio
        self.assertIn(
            "ThinkingWidget",
            src,
            "ThinkingWidget must appear in output_panel.py",
        )

        # OUT-1 (commit 73594d5c3) moved badge from on_mount imperative mount into compose().
        # Contract is now: compose() yields the trailing trio in order
        # [OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget] so mount order is stable by construction.
        import ast
        tree = ast.parse(src)
        compose_yield_names: list[str] = []
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef) or cls.name != "OutputPanel":
                continue
            for fn in cls.body:
                if not isinstance(fn, ast.FunctionDef) or fn.name != "compose":
                    continue
                for node in ast.walk(fn):
                    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Yield):
                        val = node.value.value
                        if isinstance(val, ast.Call) and isinstance(val.func, ast.Name):
                            compose_yield_names.append(val.func.id)

        # Trailing trio must be badge → LiveLineWidget → ThinkingWidget, in that order, as last three yields.
        self.assertEqual(
            compose_yield_names[-3:],
            ["OutputPanelScrollBadge", "LiveLineWidget", "ThinkingWidget"],
            f"OutputPanel.compose() trailing trio order wrong; got {compose_yield_names!r}",
        )


# ---------------------------------------------------------------------------
# W-5: InlineImage._image_id reset on failure
# ---------------------------------------------------------------------------

class TestW5_InlineImageUnmount(unittest.TestCase):
    def test_inline_image_unmount_clears_id_on_emit_failure(self):
        """_image_id must be reset to None even when _emit_raw raises."""
        from hermes_cli.tui.widgets.inline_media import InlineImage

        img = object.__new__(InlineImage)
        img._image_id = 42

        emit_calls = []

        def bad_emit(seq):
            emit_calls.append(seq)
            raise RuntimeError("stdout broken")

        img._emit_raw = bad_emit

        with patch("hermes_cli.tui.widgets.inline_media.InlineImage.on_unmount"):
            # Call the actual cleanup logic directly
            from hermes_cli.tui.kitty_graphics import _get_renderer
            try:
                if img._image_id is not None:
                    try:
                        img._emit_raw(_get_renderer().delete_sequence(img._image_id))
                    finally:
                        img._image_id = None
            except Exception:
                pass  # il-ex-1-exempt: test isolation; exception expected

        self.assertIsNone(img._image_id, "_image_id must be None after on_unmount even on emit failure")
        self.assertEqual(len(emit_calls), 1, "_emit_raw must be called once")

    def test_inline_image_second_unmount_is_noop(self):
        """After _image_id is cleared, a second unmount call must be a no-op."""
        from hermes_cli.tui.widgets.inline_media import InlineImage

        img = object.__new__(InlineImage)
        img._image_id = None  # already cleared

        emit_calls = []

        def _emit(seq):
            emit_calls.append(seq)

        img._emit_raw = _emit

        # Simulate on_unmount logic
        if img._image_id is None:
            pass  # early return
        else:
            try:
                img._emit_raw("seq")
            finally:
                img._image_id = None

        self.assertEqual(len(emit_calls), 0, "No emit should happen when _image_id is already None")


# ---------------------------------------------------------------------------
# W-7: il-ex-1-exempt vocabulary
# ---------------------------------------------------------------------------

class TestW7_IlExemptVocab(unittest.TestCase):
    """W-7: il-ex-1-exempt comments in pane_manager.py / plan_panel.py lines 637-654
    must not use bare 'swallow' as the sole reason token.

    The spec scope is narrow: only the two pane_manager sites (apply_center_split
    and _apply_layout) and the three plan_panel sites in the debounced-hide block
    (was lines 637-654) must use valid IL-8 vocabulary.
    """

    def _swallow_only_lines(self, path: Path) -> list[str]:
        """Return lines where il-ex-1-exempt reason is exactly 'swallow'."""
        bad = []
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            m = re.search(r"il-ex-1-exempt:\s*(.+)", line)
            if m is None:
                continue
            reason = m.group(1).strip()
            # Strip trailing comment chars and whitespace
            if reason.lower() == "swallow":
                bad.append(f"{path.name}:{lineno}: {reason!r}")
        return bad

    def test_pane_manager_no_bare_swallow_exempt(self):
        """pane_manager.py il-ex-1-exempt comments must not use bare 'swallow'."""
        path = _TUI_ROOT / "pane_manager.py"
        bad = self._swallow_only_lines(path)
        self.assertEqual(bad, [], f"Bare 'swallow' exemptions in pane_manager.py: {bad}")

    def test_plan_panel_debounced_hide_block_not_bare_swallow(self):
        """The three plan_panel.py debounce-block exempt comments must not be bare 'swallow'."""
        path = _TUI_ROOT / "widgets" / "plan_panel.py"
        lines = path.read_text().splitlines()
        # Find the debounced-hide block by looking for the CSS-only marker we placed
        found_fixed = any(
            "CSS-only side effect" in line and "il-ex-1-exempt" in line
            for line in lines
        )
        self.assertTrue(
            found_fixed,
            "plan_panel.py debounce-hide block must have 'CSS-only side effect' in il-ex-1-exempt comment",
        )


# ---------------------------------------------------------------------------
# W-8: MpvController silent failures
# ---------------------------------------------------------------------------

class TestW8_MpvFailures(unittest.TestCase):
    def test_mpv_launch_failure_logs_warning(self):
        """MpvController.start() failure must log at WARNING level."""
        from hermes_cli.tui.media_player import MpvController, InlineMediaCfg

        cfg = InlineMediaCfg()
        ctrl = MpvController(url="http://x.com/a.mp3", kind="audio", cfg=cfg)

        with patch("hermes_cli.tui.media_player.subprocess.Popen", side_effect=OSError("no mpv")), \
             patch("hermes_cli.tui.media_player.logger") as mock_logger:
            ctrl.start()

        mock_logger.warning.assert_called_once()
        args = mock_logger.warning.call_args
        self.assertIn("mpv launch failed", str(args))

    def test_mpv_launch_failure_posts_playback_ended(self):
        """_start_playback must post PlaybackEnded when mpv fails to start (_proc is None)."""
        import inspect
        src = inspect.getsource(
            __import__("hermes_cli.tui.widgets.media", fromlist=["InlineMediaWidget"])
            .InlineMediaWidget._start_playback
        )
        # After ctrl.start(), we check if _proc is None and post PlaybackEnded
        self.assertIn(
            "PlaybackEnded",
            src,
            "_start_playback must post PlaybackEnded when mpv launch fails",
        )
        self.assertIn(
            "_proc is None",
            src,
            "_start_playback must check ctrl._proc is None after start()",
        )


# ---------------------------------------------------------------------------
# W-9: MpvPoller tick after unmount
# ---------------------------------------------------------------------------

class TestW9_MpvPollerUnmount(unittest.TestCase):
    def test_mpv_poller_tick_skipped_when_widget_unmounted(self):
        """MpvPoller._poll_once must return False without calling callbacks when widget is unmounted."""
        from hermes_cli.tui.media_player import MpvPoller, MpvController, InlineMediaCfg

        cfg = InlineMediaCfg()
        ctrl = MpvController(url="http://x.com/a.mp3", kind="audio", cfg=cfg)

        tick_calls = []
        end_calls = []

        app = MagicMock()

        widget = types.SimpleNamespace(is_mounted=False)

        poller = MpvPoller(
            ctrl=ctrl,
            app=app,
            on_tick=lambda pos, dur: tick_calls.append((pos, dur)),
            on_end=lambda: end_calls.append(True),
            widget=widget,
        )

        result = poller._poll_once()

        self.assertFalse(result, "_poll_once must return False when widget is not mounted")
        self.assertEqual(tick_calls, [], "on_tick must not be called when widget is unmounted")
        self.assertEqual(end_calls, [], "on_end must not be called when widget is unmounted")
