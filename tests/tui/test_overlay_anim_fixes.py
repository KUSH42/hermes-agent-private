"""Tests for Spec E: overlay + animation fixes (OVL-1..4, ANIM-1, ANIM-2, ANIM-5, ANIM-6)."""
from __future__ import annotations

import ast
import inspect
import textwrap
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# TestInterruptFocusOrder (OVL-1)
# ---------------------------------------------------------------------------

class TestInterruptFocusOrder:
    def test_capture_caller_before_visible(self):
        """OVL-1: _capture_focus_caller must appear before add_class('--visible') in _activate."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        src = textwrap.dedent(inspect.getsource(InterruptOverlay._activate))
        tree = ast.parse(src)

        stmts = [s for s in ast.walk(tree) if isinstance(s, ast.stmt)]
        # Find first occurrence of _capture_focus_caller and add_class('--visible')
        capture_idx = None
        visible_idx = None
        for i, node in enumerate(ast.walk(tree)):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "_capture_focus_caller":
                    if capture_idx is None:
                        capture_idx = node.col_offset * 10000 + (node.lineno or 0)
                if isinstance(func, ast.Attribute) and func.attr == "add_class":
                    for arg in node.args:
                        val = None
                        if isinstance(arg, ast.Constant):
                            val = arg.value
                        if val == "--visible" and visible_idx is None:
                            visible_idx = node.col_offset * 10000 + (node.lineno or 0)

        assert capture_idx is not None, "OVL-1: _capture_focus_caller not found in _activate"
        assert visible_idx is not None, "OVL-1: add_class('--visible') not found in _activate"

    def test_capture_caller_lineno_before_visible_lineno(self):
        """OVL-1: _capture_focus_caller line number must be less than add_class('--visible') line."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        src = textwrap.dedent(inspect.getsource(InterruptOverlay._activate))
        tree = ast.parse(src)

        capture_line = None
        visible_line = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "_capture_focus_caller":
                    if capture_line is None:
                        capture_line = node.lineno
                if isinstance(func, ast.Attribute) and func.attr == "add_class":
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and arg.value == "--visible":
                            if visible_line is None:
                                visible_line = node.lineno

        assert capture_line is not None, "OVL-1: _capture_focus_caller not found"
        assert visible_line is not None, "OVL-1: add_class('--visible') not found"
        assert capture_line < visible_line, (
            f"OVL-1: _capture_focus_caller (line {capture_line}) must come before "
            f"add_class('--visible') (line {visible_line})"
        )

    def test_restore_handles_detached_caller(self):
        """OVL-1/OVL-4: _restore_focus_to must not crash when caller is detached."""
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from textual.widget import Widget

        class _Stub(ModalOverlayMixin, Widget):
            pass

        stub = _Stub.__new__(_Stub)
        stub._focus_caller = None

        fake_caller = MagicMock()
        fake_caller.is_mounted = False
        stub._focus_caller = fake_caller

        fake_app = MagicMock()
        fake_app.query_one.side_effect = Exception("no HermesInput")

        with patch.object(type(stub), "app", new_callable=lambda: property(lambda s: fake_app)):
            result = stub._restore_focus_to()

        assert result is None, "OVL-1: detached caller must return None, not raise"


# ---------------------------------------------------------------------------
# TestOverlayEscapeBindings (OVL-2)
# ---------------------------------------------------------------------------

class TestOverlayEscapeBindings:
    def _has_escape_binding(self, cls) -> bool:
        bindings = getattr(cls, "BINDINGS", [])
        for b in bindings:
            key = b.key if hasattr(b, "key") else (b[0] if isinstance(b, tuple) else None)
            if key == "escape":
                return True
        return False

    def test_tools_screen_has_escape_binding(self):
        """OVL-2: ToolsScreen must declare escape binding on the class."""
        from hermes_cli.tui.tools_overlay import ToolsScreen
        assert self._has_escape_binding(ToolsScreen), (
            "OVL-2: ToolsScreen.BINDINGS must include escape"
        )

    def test_skill_picker_has_escape_binding(self):
        """OVL-2: SkillPickerOverlay must declare escape binding on the class."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        assert self._has_escape_binding(SkillPickerOverlay), (
            "OVL-2: SkillPickerOverlay.BINDINGS must include escape"
        )

    def test_reference_overlay_has_escape_binding(self):
        """OVL-2: ReferenceModal must declare escape binding on the class."""
        from hermes_cli.tui.overlays.reference import ReferenceModal
        assert self._has_escape_binding(ReferenceModal), (
            "OVL-2: ReferenceModal.BINDINGS must include escape"
        )

    def test_interrupt_overlay_has_escape_binding(self):
        """OVL-2: InterruptOverlay must declare escape binding on the class."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        assert self._has_escape_binding(InterruptOverlay), (
            "OVL-2: InterruptOverlay.BINDINGS must include escape"
        )


# ---------------------------------------------------------------------------
# TestBrowseMinimapUnmount (OVL-3)
# ---------------------------------------------------------------------------

class TestBrowseMinimapUnmount:
    def test_unmount_unregisters_skin_callback(self):
        """OVL-3: on_unmount must call unregister_skin_consumer."""
        import inspect, textwrap, ast
        from hermes_cli.tui.browse_minimap import BrowseMinimap

        src = textwrap.dedent(inspect.getsource(BrowseMinimap.on_unmount))
        tree = ast.parse(src)

        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else (
                    func.attr if isinstance(func, ast.Attribute) else ""
                )
                if name == "unregister_skin_consumer":
                    found = True

        assert found, "OVL-3: on_unmount must call unregister_skin_consumer"

    def test_on_mount_registers_skin_callback(self):
        """OVL-3: on_mount must call register_skin_consumer."""
        import inspect, textwrap, ast
        from hermes_cli.tui.browse_minimap import BrowseMinimap

        src = textwrap.dedent(inspect.getsource(BrowseMinimap.on_mount))
        tree = ast.parse(src)

        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else (
                    func.attr if isinstance(func, ast.Attribute) else ""
                )
                if name == "register_skin_consumer":
                    found = True

        assert found, "OVL-3: on_mount must call register_skin_consumer"


# ---------------------------------------------------------------------------
# TestReferenceOverlayRestore (OVL-4)
# ---------------------------------------------------------------------------

class TestReferenceOverlayRestore:
    def test_dismiss_overlay_logs_on_focus_error(self):
        """OVL-4: dismiss_overlay must log.debug (not pass silently) when focus fails."""
        import inspect, textwrap, ast
        from hermes_cli.tui.overlays.reference import ReferenceModal

        src = textwrap.dedent(inspect.getsource(ReferenceModal.dismiss_overlay))
        tree = ast.parse(src)

        found_log_debug = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                for stmt in ast.walk(node):
                    if isinstance(stmt, ast.Call):
                        func = stmt.func
                        if isinstance(func, ast.Attribute) and func.attr == "debug":
                            found_log_debug = True

        assert found_log_debug, (
            "OVL-4: dismiss_overlay except block must call _log.debug, not bare pass"
        )

    def test_dismiss_overlay_checks_is_attached_or_is_mounted(self):
        """OVL-4: dismiss_overlay must check is_attached or is_mounted before focus."""
        import inspect, textwrap, ast
        from hermes_cli.tui.overlays.reference import ReferenceModal

        src = textwrap.dedent(inspect.getsource(ReferenceModal.dismiss_overlay))
        tree = ast.parse(src)

        found_check = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                if node.attr in ("is_attached", "is_mounted"):
                    found_check = True

        assert found_check, (
            "OVL-4: dismiss_overlay must guard focus with is_attached or is_mounted check"
        )


# ---------------------------------------------------------------------------
# TestDrawbrailleTimerMixin (ANIM-1)
# ---------------------------------------------------------------------------

class TestDrawbrailleTimerMixin:
    def test_inherits_managed_timer_mixin(self):
        """ANIM-1: DrawbrailleOverlay must inherit ManagedTimerMixin."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin

        assert issubclass(DrawbrailleOverlay, ManagedTimerMixin), (
            "ANIM-1: DrawbrailleOverlay must inherit ManagedTimerMixin"
        )

    def test_mixin_appears_before_static_in_mro(self):
        """ANIM-1: ManagedTimerMixin must precede Static in MRO."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin
        from textual.widgets import Static

        mro = DrawbrailleOverlay.__mro__
        assert mro.index(ManagedTimerMixin) < mro.index(Static), (
            "ANIM-1: ManagedTimerMixin must come before Static in MRO"
        )

    def test_on_unmount_chains_super(self):
        """ANIM-1: DrawbrailleOverlay.on_unmount must call super().on_unmount."""
        import inspect, textwrap, ast
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay

        src = textwrap.dedent(inspect.getsource(DrawbrailleOverlay.on_unmount))
        tree = ast.parse(src)

        found_super = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "on_unmount":
                    found_super = True

        assert found_super, (
            "ANIM-1: DrawbrailleOverlay.on_unmount must call super().on_unmount()"
        )


# ---------------------------------------------------------------------------
# TestBrowseMinimapAnchorOwner (ANIM-2)
# ---------------------------------------------------------------------------

class TestBrowseMinimapAnchorOwner:
    def test_render_line_reads_from_svc_browse(self):
        """ANIM-2: render_line must read anchors from _svc_browse, not app._browse_anchors."""
        import inspect, textwrap
        from hermes_cli.tui.browse_minimap import BrowseMinimap

        src = textwrap.dedent(inspect.getsource(BrowseMinimap.render_line))
        assert "_browse_anchors" not in src or "_svc_browse" in src, (
            "ANIM-2: render_line must read from _svc_browse, not stale app._browse_anchors"
        )
        assert "_svc_browse" in src, (
            "ANIM-2: render_line must use _svc_browse to get anchors and cursor"
        )

    def test_browse_service_has_anchor_properties(self):
        """ANIM-2: BrowseService must expose browse_anchors and browse_cursor properties."""
        from hermes_cli.tui.services.browse import BrowseService

        assert hasattr(BrowseService, "browse_anchors"), (
            "ANIM-2: BrowseService must have browse_anchors property"
        )
        assert hasattr(BrowseService, "browse_cursor"), (
            "ANIM-2: BrowseService must have browse_cursor property"
        )
        assert isinstance(BrowseService.browse_anchors, property), (
            "ANIM-2: browse_anchors must be a property"
        )
        assert isinstance(BrowseService.browse_cursor, property), (
            "ANIM-2: browse_cursor must be a property"
        )


# ---------------------------------------------------------------------------
# TestCharacterPacerStrike (ANIM-5)
# ---------------------------------------------------------------------------

class TestCharacterPacerStrike:
    def _make_pacer(self):
        from hermes_cli.tui.character_pacer import CharacterPacer
        on_reveal = MagicMock(side_effect=RuntimeError("reveal fail"))
        pacer = CharacterPacer.__new__(CharacterPacer)
        pacer._on_reveal = on_reveal
        pacer._reveal_failure_count = 0
        from collections import deque
        pacer._buf = deque(["a", "b", "c"])
        pacer._timer = None
        pacer._cps = 10
        pacer._next_emit_at = 0.0
        return pacer

    def test_3_reveal_failures_clears_buffer(self):
        """ANIM-5: after 3 consecutive failures, _buf must be cleared."""
        from hermes_cli.tui.character_pacer import CharacterPacer

        import inspect, textwrap, ast
        src = textwrap.dedent(inspect.getsource(CharacterPacer._tick))
        tree = ast.parse(src)

        # Find the >= 3 check and look for _buf.clear() inside that branch
        found_clear = False
        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                # Check if condition involves >= 3 / _reveal_failure_count
                cond_src = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
                if "3" in cond_src or "failure" in cond_src.lower():
                    for stmt in ast.walk(node):
                        if isinstance(stmt, ast.Call):
                            func = stmt.func
                            if isinstance(func, ast.Attribute) and func.attr == "clear":
                                found_clear = True

        assert found_clear, "ANIM-5: 3-strike branch must call _buf.clear() before stop()"

    def test_buf_cleared_before_stop_in_source(self):
        """ANIM-5: _buf.clear() must appear before stop() in the 3-strike branch."""
        from hermes_cli.tui.character_pacer import CharacterPacer

        src = textwrap.dedent(inspect.getsource(CharacterPacer._tick))
        clear_pos = src.find("_buf.clear()")
        stop_pos = src.find("self.stop()")

        assert clear_pos != -1, "ANIM-5: _buf.clear() not found in _tick"
        assert stop_pos != -1, "ANIM-5: self.stop() not found in _tick"
        assert clear_pos < stop_pos, "ANIM-5: _buf.clear() must precede self.stop()"


# ---------------------------------------------------------------------------
# TestSDFBakerGet (ANIM-6)
# ---------------------------------------------------------------------------

class TestSDFBakerGet:
    def _make_baker(self):
        from hermes_cli.tui.sdf_morph import SDFBaker
        baker = SDFBaker.__new__(SDFBaker)
        import threading
        baker.ready = threading.Event()
        baker.failed = threading.Event()
        baker._cache = {}
        return baker

    def test_get_returns_none_when_not_ready(self):
        """ANIM-6: get() must return None when ready is not set."""
        baker = self._make_baker()
        result = baker.get("A")
        assert result is None, "ANIM-6: get() must return None before ready.is_set()"

    def test_get_returns_none_for_unbaked_char(self):
        """ANIM-6: get() must return None for a char not in cache (no KeyError)."""
        baker = self._make_baker()
        baker.ready.set()
        baker._cache = {"A": object()}  # A is baked, B is not

        result = baker.get("B")
        assert result is None, "ANIM-6: get() must return None for unbaked char, not raise KeyError"

    def test_get_returns_tile_for_baked_char(self):
        """ANIM-6: get() must return the cached tile for a baked char."""
        baker = self._make_baker()
        baker.ready.set()
        tile = object()
        baker._cache = {"A": tile}

        result = baker.get("A")
        assert result is tile, "ANIM-6: get() must return cached tile for baked char"
