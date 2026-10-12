"""Tests for LIFE-V2-4: HermesInput and PathSearchProvider cancel workers on unmount.

COMP-AUDIT-H7: path walker workers cancelled on unmount.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch


class TestHermesInputUnmount:
    """LIFE-V2-4-A: HermesInput.on_unmount bumps token and cancels path-search workers."""

    def test_hermes_input_unmount_bumps_token_and_cancels(self):
        """LIFE-V2-4: _path_search_token incremented and provider.workers.cancel_group called."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.path_search import PathSearchProvider

        workers_mock = MagicMock()
        provider_mock = MagicMock(spec=PathSearchProvider)
        provider_mock.workers = workers_mock

        stub = types.SimpleNamespace(
            _path_debounce_timer=None,
            _path_search_token=5,
            app=types.SimpleNamespace(
                query_one=MagicMock(return_value=provider_mock)
            ),
        )

        HermesInput.on_unmount(stub)

        assert stub._path_search_token == 6, "_path_search_token must be incremented"
        workers_mock.cancel_group.assert_called_once_with("path-search")

    def test_hermes_input_unmount_stops_debounce_timer(self):
        """LIFE-V2-4: on_unmount stops the debounce timer."""
        from hermes_cli.tui.input.widget import HermesInput

        timer_mock = MagicMock()
        stub = types.SimpleNamespace(
            _path_debounce_timer=timer_mock,
            _path_search_token=0,
            app=types.SimpleNamespace(
                query_one=MagicMock(side_effect=Exception("no provider"))
            ),
        )

        HermesInput.on_unmount(stub)

        timer_mock.stop.assert_called_once()
        assert stub._path_debounce_timer is None

    def test_hermes_input_unmount_tolerates_missing_provider(self):
        """LIFE-V2-4: on_unmount logs debug and continues when provider not found."""
        from hermes_cli.tui.input.widget import HermesInput

        stub = types.SimpleNamespace(
            _path_debounce_timer=None,
            _path_search_token=0,
            app=types.SimpleNamespace(
                query_one=MagicMock(side_effect=Exception("NoMatches"))
            ),
        )

        # Must not raise
        HermesInput.on_unmount(stub)
        assert stub._path_search_token == 1


class TestPathSearchProviderUnmount:
    """LIFE-V2-4-B: PathSearchProvider.on_unmount cancels worker group."""

    def test_path_search_provider_on_unmount_cancels(self):
        """LIFE-V2-4: PathSearchProvider.on_unmount calls workers.cancel_group('path-search')."""
        from hermes_cli.tui.path_search import PathSearchProvider

        workers_mock = MagicMock()
        stub = types.SimpleNamespace(workers=workers_mock)

        PathSearchProvider.on_unmount(stub)

        workers_mock.cancel_group.assert_called_once_with("path-search")
