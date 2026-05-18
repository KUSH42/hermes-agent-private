"""Tests for H-STA-1, H-STA-2, M-STA-2, M-STA-6 fixes in services/theme.py."""
from __future__ import annotations

import gc
import threading
import types
import weakref
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.services.theme import (
    _consumer_matches,
    _is_dead,
    _skin_consumers,
    _skin_consumers_lock,
    refresh_skin_consumers,
    register_skin_consumer,
    unregister_skin_consumer,
)


def _clear_consumers() -> None:
    """Clear the global _skin_consumers list between tests."""
    with _skin_consumers_lock:
        _skin_consumers.clear()


@pytest.fixture(autouse=True)
def isolated_consumers():
    """Ensure each test starts with an empty _skin_consumers registry."""
    _clear_consumers()
    yield
    _clear_consumers()


# ---------------------------------------------------------------------------
# H-STA-1 — unregister removes bound method by equality
# ---------------------------------------------------------------------------

class TestUnregisterBoundMethod:
    def test_unregister_removes_bound_method_entry(self):
        """register then unregister via a second attribute access (different identity, same equality)."""
        obj = types.SimpleNamespace()
        obj.method = lambda: None
        # bind a real bound-method style via a class
        class _Host:
            def cb(self) -> None:
                pass
        host = _Host()

        register_skin_consumer(host.cb)  # first access
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 1

        unregister_skin_consumer(host.cb)  # second access — different identity
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 0, "entry should have been removed"

    def test_unregister_prunes_dead_weakmethod_as_side_effect(self):
        """Dead WeakMethod entries are pruned when unregister is called for another cb."""
        class _Host:
            def cb(self) -> None:
                pass
            def other(self) -> None:
                pass

        host_dead = _Host()
        host_live = _Host()

        register_skin_consumer(host_dead.cb)
        register_skin_consumer(host_live.other)
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 2

        # Kill host_dead so its WeakMethod entry goes dead
        del host_dead
        gc.collect()

        # Unregister host_live.other — dead entry should be pruned as side effect
        unregister_skin_consumer(host_live.other)
        with _skin_consumers_lock:
            remaining = list(_skin_consumers)
        assert len(remaining) == 0, (
            "dead entry should be pruned; live entry should be removed by unregister"
        )

    def test_unregister_logs_debug_when_no_match(self):
        """unregister_skin_consumer logs at DEBUG when no entry matches cb."""
        class _Host:
            def cb(self) -> None:
                pass
        host = _Host()
        # Nothing registered — unregister should log debug

        with patch("hermes_cli.tui.services.theme._log") as mock_log:
            unregister_skin_consumer(host.cb)
            mock_log.debug.assert_called_once()
            args = mock_log.debug.call_args[0]
            assert "no entry matched" in args[0]


# ---------------------------------------------------------------------------
# H-STA-2 — register dedup uses equality
# ---------------------------------------------------------------------------

class TestRegisterDedup:
    def test_register_dedup_bound_method(self):
        """Registering the same bound method twice yields exactly one entry."""
        class _Host:
            def cb(self) -> None:
                pass
        host = _Host()

        register_skin_consumer(host.cb)  # first attribute access
        register_skin_consumer(host.cb)  # second attribute access — different identity
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 1, "duplicate bound method must be deduped"

    def test_register_dedup_builtin_method(self):
        """Registering the same builtin method (e.g. set.clear) twice yields one entry."""
        s: set[int] = set()
        register_skin_consumer(s.clear)  # first access
        register_skin_consumer(s.clear)  # second access
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 1, "duplicate builtin method must be deduped"

    def test_register_uses_weakmethod_for_instance_methods(self):
        """Bound Python methods are stored as WeakMethod."""
        import inspect

        class _Host:
            def cb(self) -> None:
                pass
        host = _Host()

        register_skin_consumer(host.cb)
        with _skin_consumers_lock:
            entry = _skin_consumers[0]
        assert isinstance(entry, weakref.WeakMethod), (
            "bound method must be stored as WeakMethod"
        )

    def test_register_uses_plain_ref_for_module_functions(self):
        """Module-level (non-bound) callables are stored as plain references."""

        def plain_fn() -> None:
            pass

        register_skin_consumer(plain_fn)
        with _skin_consumers_lock:
            entry = _skin_consumers[0]
        assert not isinstance(entry, weakref.WeakMethod), (
            "plain function must NOT be stored as WeakMethod"
        )
        assert entry is plain_fn


# ---------------------------------------------------------------------------
# M-STA-2 — refresh_skin_consumers prunes dead entries
# ---------------------------------------------------------------------------

class TestRefreshPrunesDead:
    def test_refresh_prunes_dead_weakmethods(self):
        """Dead WeakMethod entries are removed from _skin_consumers during refresh."""
        class _Host:
            def cb(self) -> None:
                pass
        host = _Host()
        register_skin_consumer(host.cb)
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 1

        del host
        gc.collect()

        # refresh runs on main thread — already on main thread in tests
        refresh_skin_consumers()
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 0, "dead WeakMethod entry must be pruned"

    def test_refresh_still_calls_live_consumers(self):
        """Live consumers are called; dead entries are pruned; live entries remain after call."""
        class _Host:
            called: int = 0
            def cb(self) -> None:
                _Host.called += 1

        host_dead = _Host()
        host_live = _Host()

        register_skin_consumer(host_dead.cb)
        register_skin_consumer(host_live.cb)

        del host_dead
        gc.collect()

        _Host.called = 0
        refresh_skin_consumers()

        # Only one live consumer should have been called
        assert _Host.called == 1, "only live consumers must be called"

        # Dead entry pruned; live entry remains
        with _skin_consumers_lock:
            assert len(_skin_consumers) == 1, "dead entry must be pruned after refresh"


# ---------------------------------------------------------------------------
# M-STA-6 — PulseMixin fallback timer
# ---------------------------------------------------------------------------

class TestPulseMixinGate:
    def test_pulse_timer_stopped_normally_by_pulse_stop(self):
        """Normal _pulse_stop() cancels the fallback timer."""
        from hermes_cli.tui.animation import PulseMixin

        mock_timer = MagicMock()

        class _FakeWidget(PulseMixin):
            """Minimal widget stub — no Textual DOM, just duck-typed APIs."""
            def set_interval(self, interval, fn):  # noqa: ANN001
                return mock_timer
            def refresh(self):  # noqa: ANN201
                pass

        widget = _FakeWidget()
        widget._pulse_start()
        assert widget._pulse_timer is mock_timer

        widget._pulse_stop()
        mock_timer.stop.assert_called_once()
        assert widget._pulse_timer is None
