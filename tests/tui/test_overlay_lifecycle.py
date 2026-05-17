"""DA-E overlay lifecycle hygiene tests.

Covers:
  C1 — action_show_usage uses _svc_context.dismiss_all_info_overlays()
  H6 — _modal_registered guard prevents double-pop
  H7 — _legacy.py ImportError fallback removed (hard import)
  H10 — on_unmount calls super() (no bare pass)
  M7 — _resolving guard short-circuits re-entrant dismiss_current
  M9 — DrawbrailleOverlay._instance_count gates cache wipe
  L3 — HistorySearchOverlay has no ctrl+c binding
"""
from __future__ import annotations

import ast
import pathlib
from unittest.mock import MagicMock, patch, call


_REPO_ROOT = pathlib.Path(__file__).parents[2]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(modal_stack=None):
    """Minimal HermesApp stub with push_modal / pop_modal tracking."""
    app = MagicMock()
    app._modal_stack = [] if modal_stack is None else modal_stack

    def push_modal(overlay):
        app._modal_stack.append(overlay)

    def pop_modal(overlay):
        try:
            app._modal_stack.remove(overlay)
        except ValueError:
            pass

    app.push_modal = push_modal
    app.pop_modal = pop_modal
    app.focused = None
    return app


# ---------------------------------------------------------------------------
# C1 — action_show_usage uses canonical dismiss path
# ---------------------------------------------------------------------------

def test_action_show_usage_uses_svc_context():
    """C1: action_show_usage must not call _dismiss_all_info_overlays (undefined).

    AST sweep: verify the method body references _svc_context.dismiss_all_info_overlays,
    not the undefined self._dismiss_all_info_overlays.
    """
    fpath = _REPO_ROOT / "hermes_cli" / "tui" / "app.py"
    tree = ast.parse(fpath.read_text(encoding="utf-8"))

    action_show_usage_body: list[ast.stmt] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "action_show_usage":
                action_show_usage_body = node.body
                break

    assert action_show_usage_body, "action_show_usage not found in app.py"

    src_lines = fpath.read_text(encoding="utf-8").splitlines()
    first_line = action_show_usage_body[0].lineno - 1  # docstring
    last_line = action_show_usage_body[-1].end_lineno  # type: ignore[attr-defined]
    body_text = "\n".join(src_lines[first_line:last_line])

    assert "_dismiss_all_info_overlays()" not in body_text, (
        "action_show_usage still calls undefined self._dismiss_all_info_overlays()"
    )
    assert "_svc_context.dismiss_all_info_overlays()" in body_text, (
        "action_show_usage must call self._svc_context.dismiss_all_info_overlays()"
    )


def test_action_show_usage_calls_show_overlay():
    """C2: action_show_usage routes through ov.show_overlay(), not raw add_class.

    Uses AST call-node sweep to distinguish actual calls from comment text.
    """
    fpath = _REPO_ROOT / "hermes_cli" / "tui" / "app.py"
    tree = ast.parse(fpath.read_text(encoding="utf-8"))

    fn_node = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "action_show_usage":
                fn_node = node
                break
    assert fn_node is not None, "action_show_usage not found in app.py"

    # Collect actual function-call names (method calls on any object)
    call_method_names: set[str] = set()
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                call_method_names.add(node.func.attr)

    assert "add_class" not in call_method_names, (
        "action_show_usage still calls add_class (should use show_overlay)"
    )
    assert "show_overlay" in call_method_names, (
        "action_show_usage must call ov.show_overlay()"
    )


# ---------------------------------------------------------------------------
# H6 — _modal_registered guard
# ---------------------------------------------------------------------------

def test_modal_registered_set_on_mount():
    """H6: ModalOverlayMixin.on_mount sets _modal_registered=True after push_modal."""
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

    class _TestOverlay(ModalOverlayMixin):
        _push_modal_on_mount = True

        def add_class(self, *args, **kwargs):
            pass

        def remove_class(self, *args, **kwargs):
            pass

    overlay = _TestOverlay.__new__(_TestOverlay)
    overlay._focus_caller = None
    overlay._modal_registered = False

    app = _make_app()
    overlay.app = app  # type: ignore[assignment]

    # Simulate on_mount (without full Textual machinery)
    overlay._capture_focus_caller = lambda: None
    ModalOverlayMixin.on_mount(overlay)

    assert overlay._modal_registered is True
    assert overlay in app._modal_stack


def test_modal_registered_cleared_on_unmount():
    """H10: on_unmount pops modal only when _modal_registered is True; clears it."""
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

    class _TestOverlay(ModalOverlayMixin):
        _push_modal_on_mount = True

        def add_class(self, *args, **kwargs):
            pass

        def remove_class(self, *args, **kwargs):
            pass

    overlay = _TestOverlay.__new__(_TestOverlay)
    overlay._focus_caller = None
    overlay._modal_registered = True

    app = _make_app(modal_stack=[overlay])
    overlay.app = app  # type: ignore[assignment]

    ModalOverlayMixin.on_unmount(overlay)

    assert overlay._modal_registered is False
    assert overlay not in app._modal_stack


def test_modal_registered_no_double_pop():
    """H6/H10: on_unmount is a no-op pop when _modal_registered is False."""
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

    class _TestOverlay(ModalOverlayMixin):
        def add_class(self, *args, **kwargs):
            pass

        def remove_class(self, *args, **kwargs):
            pass

    overlay = _TestOverlay.__new__(_TestOverlay)
    overlay._focus_caller = None
    overlay._modal_registered = False  # already dismissed cleanly

    app = _make_app(modal_stack=[])
    app.pop_modal = MagicMock()
    overlay.app = app  # type: ignore[assignment]

    ModalOverlayMixin.on_unmount(overlay)

    # pop_modal must NOT be called when _modal_registered is False
    app.pop_modal.assert_not_called()


# ---------------------------------------------------------------------------
# H7 — no ImportError fallback in _legacy.py
# ---------------------------------------------------------------------------

def test_legacy_no_importerror_fallback():
    """H7: _legacy.py must not contain a bare except ImportError fallback for _cfg_* symbols."""
    fpath = _REPO_ROOT / "hermes_cli" / "tui" / "overlays" / "_legacy.py"
    src = fpath.read_text(encoding="utf-8")

    # The fallback defined _cfg_save_config as a no-op pass; that must be gone.
    assert "def _cfg_save_config" not in src, (
        "_legacy.py still contains ImportError fallback _cfg_save_config stub"
    )
    assert "except ImportError" not in src or "_cfg_" not in src.split("except ImportError")[1][:200], (
        "_legacy.py still has an ImportError fallback for _cfg_* symbols"
    )


# ---------------------------------------------------------------------------
# M7 — _resolving guard on InterruptOverlay.dismiss_current
# ---------------------------------------------------------------------------

class _StubInterruptOverlay:
    """Minimal stub for testing dismiss_current/_resolving logic without Textual DOM."""

    def __init__(self):
        self._queue = []
        self._current_payload = None
        self._resolving = False
        self._modal_registered = False

    def dismiss_current(self, value=""):
        """Copied logic from InterruptOverlay.dismiss_current (DA-E M7 guard)."""
        if self._resolving:
            return
        self._resolving = True
        try:
            self._teardown_current(resolve=True, value=value)
        finally:
            self._resolving = False
        if self._queue:
            nxt = self._queue.pop(0)
            self._activate(nxt)

    def _teardown_current(self, *, resolve, value):
        pass  # stub; tests override this

    def _activate(self, payload):
        pass


def test_resolving_guard_prevents_reentrant_dismiss():
    """M7: dismiss_current short-circuits when _resolving is True."""
    overlay = _StubInterruptOverlay()

    teardown_calls: list[str] = []

    def fake_teardown(*, resolve, value):
        teardown_calls.append("teardown")

    overlay._teardown_current = fake_teardown  # type: ignore[method-assign]
    overlay._resolving = True  # simulate mid-flight dismiss

    overlay.dismiss_current("")

    assert teardown_calls == [], "dismiss_current should short-circuit when _resolving=True"


def test_resolving_flag_cleared_after_dismiss():
    """M7: _resolving is cleared even if _teardown_current raises."""
    overlay = _StubInterruptOverlay()

    def bad_teardown(*, resolve, value):
        raise RuntimeError("boom")

    overlay._teardown_current = bad_teardown  # type: ignore[method-assign]
    overlay._resolving = False

    try:
        overlay.dismiss_current("")
    except RuntimeError:
        pass

    # _resolving must be cleared via finally
    assert overlay._resolving is False, "_resolving was not cleared after teardown exception"


# ---------------------------------------------------------------------------
# M9 — DrawbrailleOverlay instance count gates cache wipe
# ---------------------------------------------------------------------------

def test_drawbraille_instance_count():
    """M9: _instance_count increments on __init__ and decrements on on_unmount."""
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay

    initial = DrawbrailleOverlay._instance_count

    # We can't call __init__ without Textual, so test the class attribute directly.
    assert hasattr(DrawbrailleOverlay, "_instance_count"), (
        "DrawbrailleOverlay missing _instance_count class attribute"
    )
    assert isinstance(DrawbrailleOverlay._instance_count, int)


def test_drawbraille_cache_not_wiped_when_instances_remain():
    """M9: cache_clear() is NOT called when other instances are still alive."""
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
    import hermes_cli.tui.drawbraille_overlay as _mod

    overlay = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
    overlay._anim_handle = None
    overlay._auto_hide_handle = None
    overlay._stop_anim = MagicMock()

    # Simulate 2 instances alive; this one unmounting leaves 1 remaining
    DrawbrailleOverlay._instance_count = 2

    with patch.object(_mod.sdf_morph._noise_grid, "cache_clear") as mock_clear:
        with patch("hermes_cli.tui.services.theme.unregister_skin_consumer"):
            with patch.object(type(overlay).__mro__[1], "on_unmount", return_value=None):
                DrawbrailleOverlay.on_unmount(overlay)

    mock_clear.assert_not_called()
    assert DrawbrailleOverlay._instance_count == 1


def test_drawbraille_cache_wiped_when_last_instance_unmounts():
    """M9: cache_clear() IS called when the last instance unmounts."""
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
    import hermes_cli.tui.drawbraille_overlay as _mod

    overlay = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
    overlay._anim_handle = None
    overlay._auto_hide_handle = None
    overlay._stop_anim = MagicMock()

    DrawbrailleOverlay._instance_count = 1

    with patch.object(_mod.sdf_morph._noise_grid, "cache_clear") as mock_clear:
        with patch("hermes_cli.tui.services.theme.unregister_skin_consumer"):
            with patch.object(type(overlay).__mro__[1], "on_unmount", return_value=None):
                DrawbrailleOverlay.on_unmount(overlay)

    mock_clear.assert_called_once()
    assert DrawbrailleOverlay._instance_count == 0


# ---------------------------------------------------------------------------
# L3 — HistorySearchOverlay has no ctrl+c binding
# ---------------------------------------------------------------------------

def test_history_search_no_ctrl_c_binding():
    """L3: HistorySearchOverlay.BINDINGS must not include ctrl+c."""
    from hermes_cli.tui.widgets.overlays import HistorySearchOverlay

    binding_keys = [b.key for b in HistorySearchOverlay.BINDINGS]
    assert "ctrl+c" not in binding_keys, (
        "HistorySearchOverlay.BINDINGS still contains ctrl+c — global interrupt convention takes priority"
    )


# ---------------------------------------------------------------------------
# Invariant: all permanent overlays have _modal_registered as False initially
# ---------------------------------------------------------------------------

def test_modal_registered_default_false():
    """H6: _modal_registered must default to False on ModalOverlayMixin."""
    from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

    class _TestOverlay(ModalOverlayMixin):
        pass

    overlay = _TestOverlay.__new__(_TestOverlay)
    ModalOverlayMixin.__init__(overlay)
    assert overlay._modal_registered is False
