"""tests/tui/test_plan_panel_chokepoint.py — PP-1–5 chokepoint + watcher cascade tests.

Pure-unit, no run_test / async needed.
"""
from __future__ import annotations

import ast
import os
import unittest
from unittest.mock import MagicMock, PropertyMock, call, patch

# Deterministic mode: suppress timer paths
os.environ.setdefault("HERMES_DETERMINISTIC", "1")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_planned_call(state_name: str, label: str = "do_stuff",
                       tool_name: str = "tool_x", tool_call_id: str = "tcid-001",
                       depth: int = 0, started_at=None):
    from hermes_cli.tui.plan_types import PlanState
    c = MagicMock()
    c.state = getattr(PlanState, state_name)
    c.label = label
    c.tool_name = tool_name
    c.tool_call_id = tool_call_id
    c.depth = depth
    c.started_at = started_at
    return c


def _make_header():
    """Return a _PlanPanelHeader with all child widgets mocked via query_one."""
    from hermes_cli.tui.widgets.plan_panel import _PlanPanelHeader, _ChipSegment
    h = _PlanPanelHeader.__new__(_PlanPanelHeader)
    # Build stub child widgets keyed by id
    _chip_title = MagicMock(spec=["update", "display"])
    _chip_title.update = MagicMock()
    _chip_running = MagicMock(spec=["display", "update"])
    _chip_done = MagicMock(spec=["display", "update"])
    _chip_errors = MagicMock(spec=["display", "update"])
    _chip_cost = MagicMock(spec=["display", "update"])
    _header_label = MagicMock(spec=["update", "display"])
    _f9_badge = MagicMock(spec=["display"])
    _stub_map = {
        "#plan-chip-title": _chip_title,
        "#chip-running": _chip_running,
        "#chip-done": _chip_done,
        "#chip-errors": _chip_errors,
        "#chip-cost": _chip_cost,
        "#plan-header-label": _header_label,
        "#plan-f9-badge": _f9_badge,
    }
    _type_map = {
        ("plan-chip-title", None): _chip_title,
        ("chip-running", _ChipSegment): _chip_running,
        ("chip-done", _ChipSegment): _chip_done,
        ("chip-errors", _ChipSegment): _chip_errors,
        ("chip-cost", _ChipSegment): _chip_cost,
        ("plan-header-label", None): _header_label,
        ("plan-f9-badge", None): _f9_badge,
    }

    def _query_one(selector, widget_type=None):
        # strip leading #
        key = selector.lstrip("#")
        for (k, t), v in _type_map.items():
            if k == key:
                return v
        return _stub_map.get(selector, MagicMock())

    h.query_one = _query_one
    h._chip_title = _chip_title
    return h


# ---------------------------------------------------------------------------
# TestPP1Chokepoint
# ---------------------------------------------------------------------------

class TestPP1Chokepoint(unittest.TestCase):
    """PP-1: _show_chip must call chip_title.update exactly once."""

    def test_show_chip_single_title_write(self):
        """chip_title.update called exactly once per _show_chip invocation, pending > 0."""
        h = _make_header()
        h._show_chip("▸", running=0, pending=3, done=0, errors=0, cost_usd=0.0,
                     next_tool_name="read_file")
        self.assertEqual(h._chip_title.update.call_count, 1,
                         "chip_title.update must be called exactly once")

    def test_show_chip_pending_suffix_included(self):
        """When pending > 0, the string passed to chip_title.update contains '⏵'."""
        h = _make_header()
        h._show_chip("▸", running=0, pending=2, done=0, errors=0, cost_usd=0.0,
                     next_tool_name="search")
        args, _ = h._chip_title.update.call_args
        self.assertIn("⏵", args[0], "pending suffix '⏵' must be in chip title text")


# ---------------------------------------------------------------------------
# TestPP2WatcherCascade
# ---------------------------------------------------------------------------

class TestPP2WatcherCascade(unittest.TestCase):
    """PP-2: watcher registration failures surface via _show_panel_unavailable."""

    def _make_panel_with_mock_app(self):
        """Return (panel, mock_app) with panel.app patched."""
        from hermes_cli.tui.widgets.plan_panel import PlanPanel
        from tests.tui._mock_factory import mock_app as _mock_app
        panel = PlanPanel.__new__(PlanPanel)
        # Seed _id so reactive descriptors don't raise ReactiveError
        object.__setattr__(panel, "_id", "plan-panel-test")
        panel._collapsed = True
        panel._active_hide_timer = None
        app = _mock_app()
        app.planned_calls = []
        app.plan_panel_collapsed = True
        app.turn_cost_usd = 0.0
        app.turn_tokens_in = 0
        app.turn_tokens_out = 0
        p = patch.object(type(panel), "app", new_callable=PropertyMock, return_value=app)
        p.start()
        return panel, app, p

    def test_watcher_failure_shows_placeholder(self):
        """Third panel.watch call raises RuntimeError → #plan-unavailable mounted."""
        from hermes_cli.tui.widgets.plan_panel import PlanPanel
        panel, app, p_app = self._make_panel_with_mock_app()

        # Mock panel.watch (not app.watch) — third call raises RuntimeError
        # side_effect mapping: 0=planned_calls, 1=turn_cost_usd, 2=turn_tokens_in (raises)
        panel.watch = MagicMock(side_effect=[None, None, RuntimeError("watcher-test")])

        mounted = []
        panel.mount = MagicMock(side_effect=lambda w: mounted.append(w))

        # query() must work for _show_panel_unavailable (returns empty iterable)
        panel.query = MagicMock(return_value=[])

        try:
            with patch("hermes_cli.tui.widgets.plan_panel._log.exception") as mock_exc:
                panel.on_mount()
                # _log.exception must have been called at least once
                self.assertTrue(mock_exc.called,
                                "_log.exception must be called on watcher failure")
                # The placeholder must have been mounted
                ids = [getattr(w, "id", None) for w in mounted]
                self.assertIn("plan-unavailable", ids,
                              "#plan-unavailable Static must be mounted")
        finally:
            p_app.stop()

    def test_all_watchers_registered_when_no_failure(self):
        """When no exception: panel.watch called 5 times, no unavailable placeholder."""
        from hermes_cli.tui.widgets.plan_panel import PlanPanel
        panel, app, p_app = self._make_panel_with_mock_app()

        # Mock panel.watch (not app.watch) so real Textual watcher path is bypassed
        panel_watch = MagicMock(return_value=None)
        panel.watch = panel_watch

        mounted = []
        panel.mount = MagicMock(side_effect=lambda w: mounted.append(w))

        # _rebuild and _on_collapse_changed do DOM queries; patch them out
        panel._rebuild = MagicMock()
        panel._on_collapse_changed = MagicMock()

        try:
            with patch("hermes_cli.tui.widgets.plan_panel._log.exception") as mock_exc:
                panel.on_mount()
                self.assertEqual(panel_watch.call_count, 5,
                                 "panel.watch must be called exactly 5 times")
                self.assertFalse(mock_exc.called,
                                 "_log.exception must not be called on success")
                ids = [getattr(w, "id", None) for w in mounted]
                self.assertNotIn("plan-unavailable", ids,
                                 "#plan-unavailable must not be mounted on success")
        finally:
            p_app.stop()


# ---------------------------------------------------------------------------
# TestPP3QueryType
# ---------------------------------------------------------------------------

class TestPP3QueryType(unittest.TestCase):
    """PP-3: compose yields _PlanEntry; show_call never takes the mount path."""

    def test_show_call_first_invocation_no_exception(self):
        """show_call finds existing _PlanEntry on first call; mount not called."""
        from hermes_cli.tui.widgets.plan_panel import _NowSection, _PlanEntry

        sec = _NowSection.__new__(_NowSection)
        sec._start_monotonic = 0.0
        sec._elapsed_s = 0
        sec._base_text = ""
        sec._timer_handle = None

        # query_one returns a mock _PlanEntry (simulating compose's yield)
        fake_entry = MagicMock(spec=_PlanEntry)
        sec.query_one = MagicMock(return_value=fake_entry)
        sec.mount = MagicMock()
        sec._ensure_timer = MagicMock()

        call_obj = _make_planned_call("RUNNING", label="my_tool", tool_call_id="t1")
        sec.show_call(call_obj)

        self.assertEqual(sec.mount.call_count, 0,
                         "mount must not be called — _PlanEntry already exists from compose")


# ---------------------------------------------------------------------------
# TestPP4NarrowExcept
# ---------------------------------------------------------------------------

class TestPP4NarrowExcept(unittest.TestCase):
    """PP-4 AST gate: no except (NoMatches, Exception) in plan_panel.py."""

    def test_plan_panel_no_double_except_exception(self):
        src_path = os.path.join(
            os.path.dirname(__file__),
            "../../hermes_cli/tui/widgets/plan_panel.py",
        )
        src_path = os.path.normpath(src_path)
        with open(src_path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source)
        violations = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.ExceptHandler,)):
                t = node.type
                if isinstance(t, ast.Tuple):
                    names = set()
                    for elt in t.elts:
                        if isinstance(elt, ast.Name):
                            names.add(elt.id)
                    if "NoMatches" in names and "Exception" in names:
                        violations.append(node.lineno)
        self.assertEqual(violations, [],
                         f"Found except (NoMatches, Exception) at lines: {violations}")


# ---------------------------------------------------------------------------
# TestPP5OnUnmount
# ---------------------------------------------------------------------------

class TestPP5OnUnmount(unittest.TestCase):
    """PP-5: no manual getattr(super(), 'on_unmount', None) patterns."""

    def test_plan_panel_on_unmount_no_manual_super_call(self):
        src_path = os.path.join(
            os.path.dirname(__file__),
            "../../hermes_cli/tui/widgets/plan_panel.py",
        )
        src_path = os.path.normpath(src_path)
        with open(src_path, "r", encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn(
            'getattr(super(), "on_unmount", None)',
            source,
            "Manual super().on_unmount lookup must be removed",
        )


# ---------------------------------------------------------------------------
# TestPendingStateRegression
# ---------------------------------------------------------------------------

class TestPendingStateRegression(unittest.TestCase):
    """Regression suite for pending-count and chip-write behaviour."""

    def test_show_chip_no_pending_no_suffix(self):
        """When pending==0, chip title text must not contain '⏵'."""
        h = _make_header()
        h._show_chip("▸", running=1, pending=0, done=0, errors=0, cost_usd=0.0)
        args, _ = h._chip_title.update.call_args
        self.assertNotIn("⏵", args[0],
                         "When pending==0, '⏵' must not appear in chip title")

    def test_show_chip_pending_zero_does_not_double_write(self):
        """When pending==0, chip_title.update called exactly once."""
        h = _make_header()
        h._show_chip("▸", running=0, pending=0, done=2, errors=0, cost_usd=0.0)
        self.assertEqual(h._chip_title.update.call_count, 1,
                         "chip_title.update must be called exactly once when pending==0")

    def test_rebuild_triggers_show_chip(self):
        """_rebuild with a running call eventually calls _NowSection.show_call."""
        from hermes_cli.tui.widgets.plan_panel import PlanPanel, _NowSection
        from tests.tui._mock_factory import mock_app as _mock_app

        panel = PlanPanel.__new__(PlanPanel)
        object.__setattr__(panel, "_id", "plan-panel-test-rebuild")
        panel._collapsed = True
        panel._active_hide_timer = None

        running_call = _make_planned_call("RUNNING")
        app = _mock_app()
        app.planned_calls = [running_call]
        app.plan_panel_collapsed = True
        app.turn_cost_usd = 0.0
        app.turn_tokens_in = 0
        app.turn_tokens_out = 0

        p_app = patch.object(type(panel), "app", new_callable=PropertyMock, return_value=app)
        p_app.start()

        now_sec = MagicMock(spec=_NowSection)
        panel.query_one = MagicMock(side_effect=lambda cls: now_sec if cls is _NowSection else MagicMock())
        panel._rebuild_header = MagicMock()
        panel._rebuild_next = MagicMock()

        try:
            panel._rebuild_now([running_call])
            now_sec.show_call.assert_called_once_with(running_call)
        finally:
            p_app.stop()

    def test_watcher_all_five_fire_on_change(self):
        """panel.watch is called once per reactive (5 total) when no error occurs."""
        from hermes_cli.tui.widgets.plan_panel import PlanPanel
        from tests.tui._mock_factory import mock_app as _mock_app

        panel = PlanPanel.__new__(PlanPanel)
        object.__setattr__(panel, "_id", "plan-panel-test-watchers")
        panel._collapsed = True
        panel._active_hide_timer = None

        app = _mock_app()
        app.planned_calls = []
        app.plan_panel_collapsed = True
        app.turn_cost_usd = 0.0
        app.turn_tokens_in = 0
        app.turn_tokens_out = 0

        p_app = patch.object(type(panel), "app", new_callable=PropertyMock, return_value=app)
        p_app.start()

        # Mock panel.watch to capture calls without triggering real Textual paths
        panel_watch = MagicMock(return_value=None)
        panel.watch = panel_watch
        panel._rebuild = MagicMock()
        panel._on_collapse_changed = MagicMock()

        try:
            panel.on_mount()
        finally:
            p_app.stop()

        watched_reactives = [c.args[1] for c in panel_watch.call_args_list]
        for name in ("planned_calls", "turn_cost_usd", "turn_tokens_in",
                     "turn_tokens_out", "plan_panel_collapsed"):
            self.assertIn(name, watched_reactives,
                          f"Expected '{name}' to be watched but was not")
        self.assertEqual(panel_watch.call_count, 5,
                         "panel.watch must be called exactly 5 times")
