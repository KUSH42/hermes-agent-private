"""TUI-WIRE-16 — Unknown-slash UX wiring tests.

Covers:
  - WIRE-UNK-A: single-flash collapse (commands.py no longer flashes)
  - WIRE-UNK-B: oracle reconciliation helpers
  - WIRE-UNK-C: did-you-mean fuzzy suggestion (namespace-aware)
  - WIRE-UNK-D: registered-but-unwired precedence over did-you-mean
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.services._slash_oracle import (
    is_in_canonical_registry,
    is_in_tui_surface,
)
from hermes_cli.tui.services._slash_suggest import suggest_for_prefix


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_app_stub() -> types.SimpleNamespace:
    """Minimal app stub for CommandsService.handle_tui_command / KeyDispatchService."""
    app = types.SimpleNamespace()
    app._flash_hint = MagicMock()
    app.cli = types.SimpleNamespace()
    app.agent_running = False
    app._svc_bash = types.SimpleNamespace(is_running=False)
    app._svc_commands = types.SimpleNamespace()
    app._svc_watchers = types.SimpleNamespace(clear_attached_images=lambda: None)
    app.attached_images = []
    app.query_one = MagicMock(side_effect=Exception("no DOM"))
    app.query = MagicMock(return_value=[])
    return app


def _make_inp(slash_commands: list[str], subs: dict | None = None) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        _slash_commands=list(slash_commands),
        _slash_subcommands=dict(subs or {}),
        _resolve_assist=lambda *a, **k: None,
    )


# ---------------------------------------------------------------------------
# WIRE-UNK-A — double-flash collapse
# ---------------------------------------------------------------------------

class TestWireUnkADoubleFlash:
    def test_handle_tui_command_no_flash_on_unknown(self):
        """commands.py must no longer flash on unknown slash."""
        from hermes_cli.tui.services.commands import CommandsService
        app = _make_app_stub()
        svc = CommandsService(app)
        result = svc.handle_tui_command("/hep")
        assert result is False
        # commands.py is the chokepoint — must not flash unknowns
        for call in app._flash_hint.call_args_list:
            msg = call.args[0] if call.args else ""
            assert "Unknown command" not in msg, (
                f"commands.py still flashing unknown-slash hint: {msg!r}"
            )

    def test_unknown_slash_single_flash_only(self):
        """Full dispatch through KeyDispatchService results in exactly one flash."""
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        # Stub inp so dispatch_input_submitted's _is_known_slash_command sees an empty pool.
        inp = _make_inp(["/help", "/history"])

        def _query_one(cls):
            return inp
        app.query_one = _query_one
        # Avoid touching ThinkingWidget / images / agent paths
        app._interrupt_source = None

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/hep"))

        assert app._flash_hint.call_count == 1, (
            f"expected 1 flash, got {app._flash_hint.call_count}: "
            f"{app._flash_hint.call_args_list}"
        )
        msg = app._flash_hint.call_args_list[0].args[0]
        assert "/hep" in msg


# ---------------------------------------------------------------------------
# WIRE-UNK-B — oracle reconciliation
# ---------------------------------------------------------------------------

class TestWireUnkBOracleReconciliation:
    def test_tui_surface_subset_of_registry(self):
        """Every entry in the populated widget oracle resolves in COMMAND_REGISTRY."""
        from hermes_cli.commands import COMMAND_REGISTRY
        # Build the widget oracle the same way populate_slash_commands does.
        names: list[str] = []
        for cmd in COMMAND_REGISTRY:
            if cmd.gateway_only:
                continue
            names.append(f"/{cmd.name}")
            for alias in getattr(cmd, "aliases", []):
                names.append(f"/{alias}")
        # Pin: every TUI-surface entry must resolve canonically.
        for entry in names:
            assert is_in_canonical_registry(entry), (
                f"{entry} in surface but not in canonical registry"
            )

    def test_gateway_only_in_registry_not_in_surface(self, monkeypatch):
        """gateway_only commands resolve canonically but are absent from surface."""
        # /approve is genuinely gateway_only=True at hermes_cli/commands.py:116-117.
        assert is_in_canonical_registry("approve") is True
        inp = _make_inp(["/help", "/history"])  # no /approve
        assert is_in_tui_surface("/approve", inp) is False

    def test_oracle_helpers_normalise_case(self):
        """Lead-slash and bare inputs both normalise via _normalize_slash_key."""
        inp = _make_inp(["/help"])
        # Both branches inside is_in_tui_surface must coerce + normalise.
        assert is_in_tui_surface("/Help", inp) is True
        assert is_in_tui_surface("Help", inp) is True
        # And a token that is not present stays absent.
        assert is_in_tui_surface("/Bogus", inp) is False


# ---------------------------------------------------------------------------
# WIRE-UNK-C — did-you-mean fuzzy
# ---------------------------------------------------------------------------

class TestWireUnkCDidYouMean:
    def test_suggest_for_prefix_slash_returns_close_match(self):
        inp = _make_inp(["/help", "/history"])
        out = suggest_for_prefix("/hep", inp)
        assert "/help" in out

    def test_suggest_for_prefix_dollar_does_not_mix_slash_pool(self, monkeypatch):
        """$hep must not match /help — namespaces are disjoint."""
        inp = _make_inp(["/help"])
        # Force empty skill set.
        monkeypatch.setattr(
            "hermes_cli.tui.app_constants.get_known_skills",
            lambda: frozenset(),
        )
        out = suggest_for_prefix("$hep", inp)
        assert out == ""

    def test_suggest_for_prefix_caps_at_three(self):
        # 10 near-misses of "hep" — difflib will return at most 3.
        pool = [f"/help{i}" for i in range(10)]
        inp = _make_inp(pool)
        out = suggest_for_prefix("/help1", inp)
        if out:
            # comma-separated, each entry starts with "/"
            entries = [e.strip() for e in out.split(",")]
            assert len(entries) <= 3
            for e in entries:
                assert e.startswith("/")

    def test_unknown_slash_flash_appends_did_you_mean_when_match_exists(self):
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        inp = _make_inp(["/help", "/history"])
        app.query_one = lambda cls: inp

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/hep"))
        assert app._flash_hint.call_count == 1
        msg = app._flash_hint.call_args_list[0].args[0]
        assert "did you mean" in msg
        assert "/help" in msg

    def test_unknown_slash_flash_omits_suggestion_when_no_match(self):
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        inp = _make_inp(["/help"])
        app.query_one = lambda cls: inp

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/xqzzy"))
        assert app._flash_hint.call_count == 1
        msg = app._flash_hint.call_args_list[0].args[0]
        assert "did you mean" not in msg
        assert "F1 for help" in msg


# ---------------------------------------------------------------------------
# WIRE-UNK-D — registered-but-unwired distinction
# ---------------------------------------------------------------------------

class TestWireUnkDRegisteredUnwired:
    def test_registered_gateway_only_flashes_unwired_hint(self):
        """/approve is gateway_only=True; surface excludes it; flash names that case."""
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        # Surface oracle excludes /approve (it is gateway_only).
        inp = _make_inp(["/help", "/history"])
        app.query_one = lambda cls: inp

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/approve"))

        assert app._flash_hint.call_count == 1
        msg = app._flash_hint.call_args_list[0].args[0]
        assert "/approve is registered but not yet wired in this TUI surface" in msg

    def test_unknown_not_in_registry_flashes_didyoumean(self):
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        inp = _make_inp(["/help"])
        app.query_one = lambda cls: inp

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/hep"))

        assert app._flash_hint.call_count == 1
        msg = app._flash_hint.call_args_list[0].args[0]
        assert "registered but not yet wired" not in msg
        # /hep is close to /help → did-you-mean form
        assert "did you mean" in msg

    def test_unwired_hint_takes_precedence_over_suggestion(self):
        """/approve is in registry AND surface has a close-match /approval → unwired wins."""
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.services.keys import KeyDispatchService
        app = _make_app_stub()
        app._svc_commands = CommandsService(app)
        # Surface includes /approval (close match to /approve) but NOT /approve itself.
        inp = _make_inp(["/approval", "/help"])
        app.query_one = lambda cls: inp

        kds = KeyDispatchService(app)
        kds.dispatch_input_submitted(types.SimpleNamespace(value="/approve"))

        assert app._flash_hint.call_count == 1
        msg = app._flash_hint.call_args_list[0].args[0]
        # Unwired hint fires; did-you-mean is suppressed.
        assert "registered but not yet wired in this TUI surface" in msg
        assert "did you mean" not in msg
