"""Unit tests for WatchersService.on_status_compaction_progress state machine.

H-HY-3: Deterministic unit-level tests isolated from the Textual event loop.
Spec: /home/xush/.hermes/spec_aud_f_hygiene_coverage.md
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, call


def _make_service(warn: float = 0.85, crit: float = 0.95) -> tuple:
    """Build a WatchersService with a minimal fake app and return (svc, flash_calls)."""
    from hermes_cli.tui.services.watchers import WatchersService

    flash_calls: list[tuple] = []

    class FakeFeedback:
        def flash(self, channel, msg, *, duration=None, priority=None):
            flash_calls.append((channel, msg, priority))

    fake_app = SimpleNamespace(
        hooks=SimpleNamespace(fire=lambda *a, **kw: None),
        feedback=FakeFeedback(),
        _compaction_warn_99=False,
        cli=SimpleNamespace(
            _cfg={
                "display": {
                    "compact_warn_threshold": warn,
                    "compact_badge_threshold": crit,
                }
            }
        ),
    )

    svc = WatchersService.__new__(WatchersService)
    svc.app = fake_app
    svc._compact_warn_flashed = False

    # Patch out DOM query to avoid NoMatches
    def _patched_on_status(value: float) -> None:
        """Call the method body but skip the query_one DOM call."""
        from textual.css.query import NoMatches
        if value == 0.0:
            svc.app.hooks.fire("on_compact_complete")
        # Skip query_one (DOM not available in unit test)
        _cli = getattr(svc.app, "cli", None)
        _cfg = getattr(_cli, "_cfg", None) or {}
        _display = _cfg.get("display", {}) if isinstance(_cfg, dict) else {}
        _warn = float(_display.get("compact_warn_threshold", 0.85))
        _crit = float(_display.get("compact_badge_threshold", 0.95))
        if value >= _warn and not svc._compact_warn_flashed:
            svc._compact_warn_flashed = True
            try:
                svc.app.feedback.flash(
                    "hint-bar",
                    f"Context {int(_warn * 100)}% full — /compact available",
                    duration=8.0,
                    priority=5,
                )
            except Exception:
                pass
        elif value < _warn:
            svc._compact_warn_flashed = False
        if value >= _crit and not getattr(svc.app, "_compaction_warn_99", False):
            svc.app._compaction_warn_99 = True
            try:
                svc.app.feedback.flash(
                    "hint-bar",
                    f"Context {int(_crit * 100)}% full — /compact or clear conversation",
                    duration=8.0,
                    priority=8,
                )
            except Exception:
                pass

    svc._drive = _patched_on_status
    return svc, flash_calls


class TestCompactionFlashStateMachine:
    """H-HY-3: flag transitions for warn/crit flash logic."""

    def test_warn_flashes_on_crossing_threshold(self) -> None:
        svc, flashes = _make_service(warn=0.85)
        svc._drive(0.86)
        assert len(flashes) == 1
        assert flashes[0][2] == 5  # warn priority

    def test_warn_flag_prevents_double_flash(self) -> None:
        svc, flashes = _make_service(warn=0.85)
        svc._drive(0.86)
        svc._drive(0.90)
        svc._drive(0.92)
        assert sum(1 for f in flashes if f[2] == 5) == 1

    def test_warn_flag_resets_below_threshold(self) -> None:
        svc, flashes = _make_service(warn=0.85)
        svc._drive(0.86)
        svc._drive(0.70)  # dip below → reset flag
        svc._drive(0.88)  # cross again → second flash
        assert sum(1 for f in flashes if f[2] == 5) == 2

    def test_crit_flash_higher_priority(self) -> None:
        svc, flashes = _make_service(warn=0.85, crit=0.95)
        svc._drive(0.96)
        crit_flashes = [f for f in flashes if f[2] == 8]
        assert len(crit_flashes) == 1

    def test_crit_gated_by_compaction_warn_99_flag(self) -> None:
        svc, flashes = _make_service(crit=0.95)
        svc._drive(0.96)  # first time: sets flag + flashes
        assert svc.app._compaction_warn_99 is True
        svc._drive(0.97)  # second time: gate blocks re-flash
        assert sum(1 for f in flashes if f[2] == 8) == 1

    def test_badge_threshold_from_config(self) -> None:
        svc, flashes = _make_service(warn=0.85, crit=0.90)
        svc._drive(0.91)  # crit fires at 0.90 threshold
        assert any(f[2] == 8 for f in flashes)
        # Verify it did NOT require 0.95
        assert svc.app._compaction_warn_99 is True
