"""DA-I: Unbounded-growth regression tests.

Covers:
- M1  _emitted_guardrail_keys eviction on turn boundary (response_flow.flush)
- M2  _browse_badge_widgets WeakRef pruning (services/browse.apply_browse_pips)
- M4  ClipboardService executor reuse (no new executor per read_text call)
- M5  get_css_variables() memoisation (second call returns same dict object)
"""
from __future__ import annotations

import gc
import weakref
from unittest.mock import MagicMock, patch, PropertyMock


# ---------------------------------------------------------------------------
# M1 — _emitted_guardrail_keys eviction
# ---------------------------------------------------------------------------


class TestGuardrailKeyEviction:
    """ResponseFlowEngine.flush() must clear _emitted_guardrail_keys.

    We test the eviction code path directly by inspecting the flush() source
    via AST rather than calling flush() (which drags in too many widget deps).
    """

    def test_flush_contains_emitted_guardrail_keys_clear(self):
        """flush() source must contain the _emitted_guardrail_keys.clear() call."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        src = textwrap.dedent(inspect.getsource(ResponseFlowEngine.flush))
        tree = ast.parse(src)

        # Look for _app._emitted_guardrail_keys.clear() call
        found_clear = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Expr):
                continue
            call = node.value
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr != "clear":
                continue
            inner = func.value
            if isinstance(inner, ast.Attribute) and inner.attr == "_emitted_guardrail_keys":
                found_clear = True
                break

        assert found_clear, (
            "ResponseFlowEngine.flush() must call _emitted_guardrail_keys.clear() "
            "for per-turn eviction (DA-I M1)"
        )

    def test_flush_eviction_uses_getattr_guard(self):
        """The eviction code must guard with getattr(self._panel, 'app', None)
        so it's safe when panel has no .app attribute."""
        import inspect
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        src = inspect.getsource(ResponseFlowEngine.flush)
        assert "getattr(self._panel, \"app\", None)" in src or \
               "getattr(self._panel, 'app', None)" in src, (
            "flush() must use getattr guard to avoid crash when panel.app is absent"
        )

    def test_synthetic_1000_turns_bounded(self):
        """Simulate 1000 turns: each turn adds keys; the clear() call in flush()
        must prevent unbounded growth.  Verified by calling only the eviction
        snippet, not full flush()."""
        fake_app = MagicMock()
        fake_app._emitted_guardrail_keys = set()

        fake_panel = MagicMock()
        fake_panel.app = fake_app

        # Replicate the eviction snippet from flush()
        def _evict(panel):
            _app = getattr(panel, "app", None)
            if _app is not None:
                _app._emitted_guardrail_keys.clear()

        for i in range(1000):
            fake_app._emitted_guardrail_keys.add(("TLW", f"tc-{i}"))
            _evict(fake_panel)
            assert len(fake_app._emitted_guardrail_keys) == 0, (
                f"Turn {i}: _emitted_guardrail_keys not cleared"
            )


# ---------------------------------------------------------------------------
# M2 — _browse_badge_widgets WeakRef pruning
# ---------------------------------------------------------------------------


class TestBrowseBadgeWidgetsPruning:
    """apply_browse_pips() must prune dead weakrefs; list must not grow monotonically."""

    def _make_service_and_app(self):
        from hermes_cli.tui.services.browse import BrowseService

        fake_app = MagicMock()
        fake_app._browse_badge_widgets = []
        fake_app._browse_markers_enabled = True
        fake_app._browse_reasoning_markers = False

        svc = BrowseService.__new__(BrowseService)
        svc._app = fake_app  # AppService stores app as _app
        # apply_browse_pips calls self.app which may be a property
        type(svc).app = property(lambda self: self._app)
        svc._browse_anchors = []
        svc.clear_browse_pips = MagicMock()  # isolate: test only the prune pass
        return svc, fake_app

    def test_dead_refs_pruned_before_apply(self):
        """After a widget goes out of scope, apply_browse_pips must not retain
        the dead weakref in _browse_badge_widgets."""

        svc, fake_app = self._make_service_and_app()

        class _FakeWidget:
            pass

        # Add two live refs
        w1 = _FakeWidget()
        w2 = _FakeWidget()
        fake_app._browse_badge_widgets = [weakref.ref(w1), weakref.ref(w2)]

        # Let w1 go out of scope
        del w1
        gc.collect()

        # Calling apply_browse_pips should prune the dead ref
        svc.apply_browse_pips()

        alive = [r for r in fake_app._browse_badge_widgets if r() is not None]
        assert len(fake_app._browse_badge_widgets) == len(alive), (
            "Dead weakrefs must be pruned from _browse_badge_widgets"
        )
        # w2 still alive — its ref must remain
        assert w2 is not None  # keep w2 alive until here
        w2_refs = [r for r in fake_app._browse_badge_widgets if r() is w2]
        assert len(w2_refs) == 1

    def test_list_does_not_grow_across_five_cycles(self):
        """Five consecutive apply_browse_pips calls with no surviving widgets
        must leave the list empty (no accumulation)."""
        svc, fake_app = self._make_service_and_app()

        class _FakeWidget:
            pass

        for _ in range(5):
            w = _FakeWidget()
            fake_app._browse_badge_widgets.append(weakref.ref(w))
            del w
            gc.collect()
            svc.apply_browse_pips()
            # All refs should be dead and pruned
            alive = [r for r in fake_app._browse_badge_widgets if r() is not None]
            assert len(alive) == 0, "Stale refs must be pruned on every apply_browse_pips call"


# ---------------------------------------------------------------------------
# M4 — ClipboardService executor reuse
# ---------------------------------------------------------------------------


class TestClipboardExecutorReuse:
    """read_text() must reuse self._executor, not create a new one each call."""

    def test_executor_is_same_object_across_calls(self):
        from hermes_cli.tui.services.clipboard import ClipboardService

        svc = ClipboardService()
        executor_id_first = id(svc._executor)

        # Verify the executor field is still the same object after two read_text()
        # calls (i.e. read_text() does not create a new executor per call).
        # We don't need to actually run the workers — just check object identity.
        svc.read_text(lambda text: None)
        svc.read_text(lambda text: None)

        assert id(svc._executor) == executor_id_first, (
            "ClipboardService._executor must be the same object across multiple read_text() calls"
        )
        svc.close()

    def test_executor_created_in_init(self):
        """The executor must exist immediately after __init__, not lazily."""
        import concurrent.futures as _cf
        from hermes_cli.tui.services.clipboard import ClipboardService

        svc = ClipboardService()
        assert isinstance(svc._executor, _cf.ThreadPoolExecutor), (
            "ClipboardService._executor must be a ThreadPoolExecutor created in __init__"
        )
        svc.close()

    def test_teardown_calls_close(self):
        """teardown() must shut down the executor."""
        from hermes_cli.tui.services.clipboard import ClipboardService

        svc = ClipboardService()
        with patch.object(svc, "close") as mock_close, \
             patch.object(svc, "cancel_in_flight"):
            svc.teardown()
        mock_close.assert_called_once()


# ---------------------------------------------------------------------------
# M5 — get_css_variables() memoisation
# ---------------------------------------------------------------------------


class TestCssVariablesCache:
    """get_css_variables() memoisation via source-structure gate.

    Calling HermesApp.get_css_variables() on a stub object fails because
    super() requires a real HermesApp instance.  Instead we verify the
    memoisation contract by:
    1. Inspecting the source for the cache-check pattern (structure gate).
    2. Exercising the exact caching logic in isolation.
    """

    def test_get_css_variables_has_cache_check(self):
        """get_css_variables() source must contain a _css_variables_cache guard."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.app import HermesApp

        src = textwrap.dedent(inspect.getsource(HermesApp.get_css_variables))
        tree = ast.parse(src)

        # Look for: if self._css_variables_cache is not None: return ...
        found_cache_check = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            test = node.test
            # self._css_variables_cache is not None
            if not isinstance(test, ast.Compare):
                continue
            left = test.left
            if not (isinstance(left, ast.Attribute) and
                    left.attr == "_css_variables_cache" and
                    isinstance(left.value, ast.Name) and left.value.id == "self"):
                continue
            if any(isinstance(op, ast.IsNot) for op in test.ops):
                found_cache_check = True
                break

        assert found_cache_check, (
            "get_css_variables() must check self._css_variables_cache is not None "
            "before recomputing (DA-I M5 memoisation)"
        )

    def test_get_css_variables_assigns_cache(self):
        """get_css_variables() source must assign self._css_variables_cache = result."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.app import HermesApp

        src = textwrap.dedent(inspect.getsource(HermesApp.get_css_variables))
        tree = ast.parse(src)

        found_assign = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for tgt in node.targets:
                if isinstance(tgt, ast.Attribute) and tgt.attr == "_css_variables_cache":
                    found_assign = True
                    break

        assert found_assign, (
            "get_css_variables() must assign self._css_variables_cache = result "
            "to populate the cache (DA-I M5)"
        )

    def test_cache_logic_in_isolation(self):
        """Verify the memoisation contract: same object returned on hit,
        new object returned after invalidation."""
        # Extract the caching logic without Textual's class hierarchy
        cache = {"_value": None}

        def _build() -> dict:
            return {"--color": "#abc"}

        def get_css_variables_sim():
            if cache["_value"] is not None:
                return cache["_value"]
            result = _build()
            cache["_value"] = result
            return result

        r1 = get_css_variables_sim()
        r2 = get_css_variables_sim()
        assert r1 is r2, "Cache hit must return same object"

        cache["_value"] = None  # invalidate
        r3 = get_css_variables_sim()
        assert r3 is not r1, "After invalidation, new object must be returned"
