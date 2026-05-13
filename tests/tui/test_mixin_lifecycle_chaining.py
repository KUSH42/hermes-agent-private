"""Tests for mixin super() chaining and MRO ordering (Spec 10)."""
import ast
import gc
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch


class TestPulseStopOnToolHeaderUnmount:
    """K1 — _pulse_stop called when ToolHeader unmounts."""
    def test_pulse_stop_called_on_unmount(self):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        from hermes_cli.tui.animation import PulseMixin

        # We test the chain via K3 (unit, no app) approach
        # If PulseMixin.on_unmount is in the chain, _pulse_stop will be called.
        # We verify PulseMixin.on_unmount calls super() by inspecting the source.
        src = Path("hermes_cli/tui/animation.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "PulseMixin":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "on_unmount":
                        fn_src = ast.get_source_segment(src, item) or ""
                        assert "super().on_unmount()" in fn_src, \
                            "PulseMixin.on_unmount must call super().on_unmount()"
                        return
        assert False, "PulseMixin.on_unmount not found"


class TestNoStaleAnimClockAfterUnmount:
    """K2 — AnimationClock subscription handle is stopped on ToolHeader unmount."""
    def test_pulse_stop_clears_timer(self):
        from hermes_cli.tui.animation import PulseMixin

        class FakeClock:
            def subscribe(self, interval, callback):
                sub = MagicMock()
                return sub

        class FakeWidget:
            def on_unmount(self):
                pass
            def refresh(self):
                pass

        class Stub(PulseMixin, FakeWidget):
            pass

        stub = object.__new__(Stub)
        stub._pulse_timer = None

        mock_clock = FakeClock()
        mock_sub = MagicMock()
        mock_clock.subscribe = MagicMock(return_value=mock_sub)

        # Simulate what _pulse_start does
        stub._pulse_timer = mock_clock.subscribe(1, stub.refresh)

        # Now call on_unmount — should call _pulse_stop which clears _pulse_timer
        stub._dismiss_tooltip = MagicMock() if hasattr(stub, "_dismiss_tooltip") else None
        stub._tooltip_timer = None

        stub.on_unmount()

        assert stub._pulse_timer is None, "_pulse_timer must be None after on_unmount"
        mock_sub.stop.assert_called_once()


class TestBothMixinCleanupsFire:
    """K3 — Both TooltipMixin and PulseMixin cleanup run on unmount (unit, no app)."""
    def test_both_cleanups_called(self):
        from hermes_cli.tui.tooltip import TooltipMixin
        from hermes_cli.tui.animation import PulseMixin

        class FakeWidget:
            def on_unmount(self):
                pass

        class Stub(TooltipMixin, PulseMixin, FakeWidget):
            pass

        stub = object.__new__(Stub)
        stub._tooltip_timer = None  # satisfy timer-stop guard
        stub._pulse_timer = None

        dismiss = MagicMock()
        pulse_stop = MagicMock()
        stub._dismiss_tooltip = dismiss
        stub._pulse_stop = pulse_stop

        stub.on_unmount()

        dismiss.assert_called_once()
        pulse_stop.assert_called_once()


class TestILMIXIN1Gate:
    """K4 — ILMIXIN-1 gate: all *Mixin on_unmount/on_mount methods chain super()."""

    EXEMPT = {
        # ManagedTimerMixin uses getattr(super(), ...) optional pattern
        ("ManagedTimerMixin", "on_unmount"),
    }

    def _check_file(self, py_path: Path, failures: list):
        src = py_path.read_text()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not node.name.endswith("Mixin"):
                continue
            for item in node.body:
                if not isinstance(item, ast.FunctionDef):
                    continue
                if item.name not in ("on_unmount", "on_mount"):
                    continue
                key = (node.name, item.name)
                if key in self.EXEMPT:
                    continue

                fn_src = ast.get_source_segment(src, item) or ""
                # Check for super().method() call
                has_super_call = (
                    f"super().{item.name}()" in fn_src
                )
                if not has_super_call:
                    failures.append(
                        f"{py_path}:{item.lineno} {node.name}.{item.name} "
                        f"missing super().{item.name}() call"
                    )

    def test_all_mixin_lifecycle_methods_chain_super(self):
        tui_root = Path("hermes_cli/tui")
        failures = []
        for py in tui_root.rglob("*.py"):
            self._check_file(py, failures)
        assert not failures, "ILMIXIN-1 failures:\n" + "\n".join(failures)


class TestAssertMixinOrder:
    """K5 — assert_mixin_order raises TypeError on wrong order."""

    def test_correct_order_does_not_raise(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order

        class A: pass
        class B: pass
        class C: pass
        class Good(A, B, C): pass

        assert_mixin_order(Good, "A", "B", "C")  # must not raise

    def test_wrong_order_raises_type_error(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order
        import pytest

        class A: pass
        class B: pass
        class C: pass
        class Bad(B, A, C): pass

        with pytest.raises(TypeError, match="mixin MRO out of order"):
            assert_mixin_order(Bad, "A", "B", "C")

    def test_missing_names_silently_skipped(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order

        class A: pass
        class C: pass
        class Partial(A, C): pass

        # "B" not in MRO — should not raise
        assert_mixin_order(Partial, "A", "B", "C")

    def test_tool_panel_order_at_import(self):
        # Importing tool_panel._core must not raise TypeError
        # (assert_mixin_order fires at module level on import)
        try:
            import importlib
            import hermes_cli.tui.tool_panel._core as m
            importlib.reload(m)
        except TypeError as e:
            raise AssertionError(f"tool_panel/_core.py assert_mixin_order failed: {e}")

    def test_hermes_input_order_at_import(self):
        try:
            import importlib
            import hermes_cli.tui.input.widget as m
            importlib.reload(m)
        except TypeError as e:
            raise AssertionError(f"input/widget.py assert_mixin_order failed: {e}")
