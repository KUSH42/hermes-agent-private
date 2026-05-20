"""WIRE-2: MCPPickerOverlay + /mcp + /reload-mcp slash dispatch.

Spec: /home/xush/.hermes/spec_tui_wire_mcp_picker_overlay.md

Test layout (28):
  TestMCPPickerOverlayClass        — 10 (WIRE-MCP-OVERLAY-CLASS)
  TestMCPSlashBase                 — 6  (WIRE-MCP-SLASH-BASE)
  TestMCPSlashReload               — 6  (WIRE-MCP-SLASH-RELOAD)
  TestMCPListLoadAndStatus         — 3  (LIST-LOAD + STATUS-RENDER)
  TestMCPOverlayLifecycle          — 3  (mount/show/dismiss integration)
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fake_server(*, ready: bool = True, transport: str = "stdio", tool_names=None):
    """SimpleNamespace stub of MCPServerTask with the attrs the overlay reads."""
    evt = threading.Event()
    if ready:
        evt.set()
    return SimpleNamespace(
        _ready=evt,
        transport=transport,
        _registered_tool_names=list(tool_names or []),
    )


class _LockProbe:
    """Context-manager mock that records enter/exit ordering vs other calls."""

    def __init__(self) -> None:
        self.enters: int = 0
        self.exits: int = 0
        self.exit_before: list[str] = []
        self.events: list[str] = []

    def __enter__(self):
        self.enters += 1
        self.events.append("enter")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.exits += 1
        self.events.append("exit")
        return False


def _patch_mcp_module(servers: dict, errors: dict | None = None, lock=None):
    """Patch tools.mcp_tool._servers/_server_error_counts/_lock for the test.

    Returns the (patches list, lock_probe) tuple; callers must start patches.
    """
    from tools import mcp_tool as _mt
    lock = lock if lock is not None else _LockProbe()
    return [
        patch.object(_mt, "_servers", servers),
        patch.object(_mt, "_server_error_counts", errors if errors is not None else {}),
        patch.object(_mt, "_lock", lock),
    ], lock


def _bare_overlay():
    """Build an MCPPickerOverlay without composing it (no DOM)."""
    from hermes_cli.tui.overlays.mcp_picker import MCPPickerOverlay
    ov = MCPPickerOverlay.__new__(MCPPickerOverlay)
    ov._filter = ""
    ov._snapshot = []
    ov._errors = {}
    ov._focus_caller = None
    ov._modal_registered = False
    return ov


# ===========================================================================
# WIRE-MCP-OVERLAY-CLASS — 10 tests
# ===========================================================================


class TestMCPPickerOverlayClass:

    def test_overlay_class_exists_and_imports(self):
        from hermes_cli.tui.overlays.mcp_picker import MCPPickerOverlay
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from textual.widget import Widget
        assert issubclass(MCPPickerOverlay, ModalOverlayMixin)
        assert issubclass(MCPPickerOverlay, Widget)

    def test_compose_yields_horizontal_with_filter_and_list(self):
        from hermes_cli.tui.overlays.mcp_picker import MCPPickerOverlay
        from textual.containers import Horizontal
        from textual.widgets import Input, OptionList, Static
        ov = MCPPickerOverlay()
        children = list(ov.compose())
        assert any(isinstance(c, Horizontal) for c in children)
        assert any(isinstance(c, Static) for c in children)
        # Walk _pending_children (pre-mount tree) recursively.
        h = next(c for c in children if isinstance(c, Horizontal))

        def _all_descendants(w):
            for child in getattr(w, "_pending_children", None) or []:
                yield child
                yield from _all_descendants(child)

        descendants = list(_all_descendants(h))
        assert any(isinstance(d, Input) and d.id == "picker-filter" for d in descendants)
        assert any(isinstance(d, OptionList) and d.id == "picker-list" for d in descendants)

    def test_refresh_rows_reads_mcp_servers_under_lock(self):
        ov = _bare_overlay()
        servers = {
            "alpha": _fake_server(ready=True),
            "beta": _fake_server(ready=False),
        }
        patches, lock = _patch_mcp_module(servers, errors={})
        with patches[0], patches[1], patches[2], \
             patch.object(ov, "_rebuild_list"):
            ov._refresh_rows()
        assert lock.enters == 1
        assert lock.exits == 1
        assert set(dict(ov._snapshot).keys()) == {"alpha", "beta"}

    def test_glyph_connected_when_ready_event_set(self):
        ov = _bare_overlay()
        ov._errors = {}
        srv = _fake_server(ready=True)
        assert ov._glyph_for("alpha", srv) == "●"

    def test_glyph_disconnected_when_ready_event_clear(self):
        ov = _bare_overlay()
        ov._errors = {}
        srv = _fake_server(ready=False)
        assert ov._glyph_for("alpha", srv) == "○"

    def test_glyph_error_when_server_error_counts_gt_zero(self):
        ov = _bare_overlay()
        ov._errors = {"alpha": 3}
        # Even if ready is set, error precedence wins.
        srv = _fake_server(ready=True)
        assert ov._glyph_for("alpha", srv) == "!"

    def test_refresh_rows_snapshots_under_lock_then_releases(self):
        """Lock must exit before _rebuild_list (widget mutation) runs."""
        ov = _bare_overlay()
        servers = {"alpha": _fake_server()}
        patches, lock = _patch_mcp_module(servers, errors={})

        rebuild_called_at: list[int] = []

        def _spy_rebuild():
            rebuild_called_at.append(lock.exits)

        with patches[0], patches[1], patches[2], \
             patch.object(ov, "_rebuild_list", side_effect=_spy_rebuild):
            ov._refresh_rows()
        assert rebuild_called_at == [1], \
            f"_rebuild_list must run after lock release; lock.exits at call = {rebuild_called_at}"

    def test_render_detail_shows_tool_count_from_registered_tool_names(self):
        ov = _bare_overlay()
        srv = _fake_server(tool_names=["t1", "t2", "t3"])
        ov._snapshot = [("alpha", srv)]
        ov._errors = {}
        # Stub the DOM lookup with a fake container that records mounted widgets.
        mounted: list = []
        container = MagicMock()
        container.remove_children = MagicMock()
        container.mount = lambda *ws: mounted.extend(ws)
        with patch.object(ov, "query_one", return_value=container):
            ov._render_detail("alpha")
        rendered_text = " ".join(str(getattr(w, "content", "")) for w in mounted)
        assert "Tools: 3" in rendered_text

    def test_render_detail_empty_when_no_selection(self):
        ov = _bare_overlay()
        ov._snapshot = []
        mounted: list = []
        container = MagicMock()
        container.remove_children = MagicMock()
        container.mount = lambda *ws: mounted.extend(ws)
        with patch.object(ov, "query_one", return_value=container):
            ov._render_detail(None)
        assert any(
            "No MCP servers configured" in str(getattr(w, "content", ""))
            for w in mounted
        )

    def test_esc_dismisses_overlay(self):
        ov = _bare_overlay()
        with patch.object(ov, "dismiss_overlay") as dm:
            ov.action_dismiss_picker()
        dm.assert_called_once()

    def test_filter_input_narrows_list(self):
        ov = _bare_overlay()
        ov._snapshot = [
            ("alpha", _fake_server()),
            ("beta", _fake_server()),
            ("alphabet", _fake_server()),
        ]
        ov._filter = "alp"
        filtered = ov._filtered_snapshot()
        names = sorted(n for (n, _) in filtered)
        assert names == ["alpha", "alphabet"]


# ===========================================================================
# WIRE-MCP-SLASH-BASE — 6 tests
# ===========================================================================


def _make_commands_service():
    """Build a CommandsService against a SimpleNamespace-ish app stub."""
    from hermes_cli.tui.services.commands import CommandsService
    app = MagicMock()
    app.ctx = MagicMock()
    app._flash_hint = MagicMock()
    app._open_mcp_picker = MagicMock(return_value=True)
    # Stub query_one/query so unrelated dispatch lines (e.g. /help branch) don't error
    from textual.css.query import NoMatches
    app.query_one = MagicMock(side_effect=NoMatches("no dom"))
    app.query = MagicMock(return_value=[])
    svc = CommandsService(app)
    return svc, app


class TestMCPSlashBase:

    def test_slash_mcp_returns_true_and_opens_overlay(self):
        svc, app = _make_commands_service()
        result = svc.handle_tui_command("/mcp")
        assert result is True
        app._open_mcp_picker.assert_called_once()

    def test_slash_mcp_calls_dismiss_all_info_overlays_first(self):
        svc, app = _make_commands_service()
        svc.handle_tui_command("/mcp")
        app.ctx.dismiss_all_info_overlays.assert_called_once()

    def test_slash_mcp_list_opens_overlay(self):
        svc, app = _make_commands_service()
        result = svc.handle_tui_command("/mcp list")
        assert result is True
        app._open_mcp_picker.assert_called_once()

    def test_slash_mcp_connect_flashes_unsupported(self):
        svc, app = _make_commands_service()
        result = svc.handle_tui_command("/mcp connect alpha")
        assert result is True
        app._flash_hint.assert_called_once()
        msg = app._flash_hint.call_args[0][0]
        assert "not implemented" in msg.lower() or "reload-mcp" in msg

    def test_slash_mcp_disconnect_flashes_unsupported(self):
        svc, app = _make_commands_service()
        result = svc.handle_tui_command("/mcp disconnect alpha")
        assert result is True
        app._flash_hint.assert_called_once()
        msg = app._flash_hint.call_args[0][0]
        assert "not implemented" in msg.lower() or "reload-mcp" in msg

    def test_unknown_mcp_subcommand_flashes_help(self):
        svc, app = _make_commands_service()
        result = svc.handle_tui_command("/mcp wat")
        assert result is True
        app._flash_hint.assert_called_once()
        assert "Usage" in app._flash_hint.call_args[0][0]


# ===========================================================================
# WIRE-MCP-SLASH-RELOAD — 6 tests
# ===========================================================================


class TestMCPSlashReload:

    def test_slash_reload_mcp_returns_true(self):
        svc, app = _make_commands_service()
        app.cli = SimpleNamespace(_reload_mcp=lambda: None)
        result = svc.handle_tui_command("/reload-mcp")
        assert result is True

    def test_slash_reload_mcp_underscore_alias_handled(self):
        svc, app = _make_commands_service()
        app.cli = SimpleNamespace(_reload_mcp=lambda: None)
        result = svc.handle_tui_command("/reload_mcp")
        assert result is True

    def test_handle_reload_mcp_calls_cli_reload(self):
        svc, app = _make_commands_service()
        called = []
        app.cli = SimpleNamespace(_reload_mcp=lambda: called.append(1))
        # run_worker runs the function inline so we can observe the call.
        app.run_worker = lambda fn, **kw: fn()
        from tools import mcp_tool as _mt
        with patch.object(_mt, "_servers", {}), \
             patch.object(_mt, "_lock", _LockProbe()):
            svc.handle_reload_mcp()
        assert called == [1]

    def test_handle_reload_mcp_runs_in_worker_thread(self):
        svc, app = _make_commands_service()
        app.cli = SimpleNamespace(_reload_mcp=lambda: None)
        captured = {}

        def _spy_run_worker(fn, **kw):
            captured.update(kw)

        app.run_worker = _spy_run_worker
        svc.handle_reload_mcp()
        assert captured.get("thread") is True
        assert captured.get("group") == "mcp-reload"

    def test_handle_reload_mcp_flashes_count_summary_on_success(self):
        svc, app = _make_commands_service()
        app.cli = SimpleNamespace(_reload_mcp=lambda: None)
        app.run_worker = lambda fn, **kw: fn()
        # call_from_thread runs inline for testability
        app.call_from_thread = lambda fn, *a, **kw: fn(*a, **kw)
        from tools import mcp_tool as _mt
        servers = {
            "alpha": _fake_server(tool_names=["x", "y"]),
            "beta": _fake_server(tool_names=["z"]),
        }
        with patch.object(_mt, "_servers", servers), \
             patch.object(_mt, "_lock", _LockProbe()):
            svc.handle_reload_mcp()
        app._flash_hint.assert_called()
        msg = app._flash_hint.call_args[0][0]
        assert "2 server" in msg and "3 tool" in msg

    def test_handle_reload_mcp_flashes_warning_when_no_cli(self):
        svc, app = _make_commands_service()
        app.cli = None  # no active CLI
        svc.handle_reload_mcp()
        app._flash_hint.assert_called_once()
        assert "No active CLI" in app._flash_hint.call_args[0][0]


# ===========================================================================
# WIRE-MCP-LIST-LOAD + WIRE-MCP-STATUS-RENDER — 3 tests
# ===========================================================================


class TestMCPListLoadAndStatus:

    def test_refresh_rows_empty_list_when_no_servers_configured(self):
        ov = _bare_overlay()
        # Patch the OptionList query and capture added options.
        added: list = []
        opt_list = MagicMock()
        opt_list.clear_options = MagicMock()
        opt_list.add_option = lambda opt: added.append(opt)
        from tools import mcp_tool as _mt
        with patch.object(_mt, "_servers", {}), \
             patch.object(_mt, "_server_error_counts", {}), \
             patch.object(_mt, "_lock", _LockProbe()), \
             patch.object(ov, "query_one", return_value=opt_list):
            ov._refresh_rows()
        # Should have added the empty-state option (disabled placeholder).
        assert len(added) == 1
        prompt = str(added[0].prompt)
        assert "No MCP servers configured" in prompt

    def test_status_glyph_falls_back_to_disconnected_when_ready_attr_missing(self):
        ov = _bare_overlay()
        ov._errors = {}
        # Server stub without _ready attribute at all
        srv = SimpleNamespace(transport="stdio", _registered_tool_names=[])
        assert ov._glyph_for("noready", srv) == "○"

    def test_status_column_width_capped_at_2_cells(self):
        ov = _bare_overlay()
        ov._errors = {}
        ov._snapshot = [("alpha", _fake_server(ready=True))]
        # Patch OptionList; capture row text
        added: list = []
        opt_list = MagicMock()
        opt_list.clear_options = MagicMock()
        opt_list.add_option = lambda opt: added.append(opt)
        with patch.object(ov, "query_one", return_value=opt_list):
            ov._rebuild_list()
        assert len(added) == 1
        text = str(added[0].prompt)
        # "● alpha" — glyph + single space + name (status column = 2 cells)
        assert text.startswith("● ")
        # Glyph + space is exactly 2 chars before the name begins
        assert text[:2] == "● "


# ===========================================================================
# Lifecycle integration — 3 tests
# ===========================================================================


class TestMCPOverlayLifecycle:

    def test_open_mcp_picker_mounts_when_absent(self):
        """app._open_mcp_picker mounts a fresh MCPPickerOverlay if none mounted."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.overlays.mcp_picker import MCPPickerOverlay

        app = MagicMock(spec=HermesApp)
        empty_query = MagicMock()
        empty_query.__len__ = lambda self: 0
        app.query.return_value = empty_query

        mounted: list = []
        app.mount.side_effect = lambda w: mounted.append(w)

        result = HermesApp._open_mcp_picker(app)
        assert result is True
        assert len(mounted) == 1
        assert isinstance(mounted[0], MCPPickerOverlay)

    def test_open_mcp_picker_refreshes_when_present(self):
        """app._open_mcp_picker reuses + refreshes an existing overlay."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        existing = MagicMock()
        non_empty = MagicMock()
        non_empty.__len__ = lambda self: 1
        non_empty.first.return_value = existing
        app.query.return_value = non_empty

        result = HermesApp._open_mcp_picker(app)
        assert result is True
        existing._refresh_rows.assert_called_once()
        existing.show_overlay.assert_called_once()
        app.mount.assert_not_called()

    def test_open_mcp_picker_returns_false_on_mount_failure(self):
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        empty_query = MagicMock()
        empty_query.__len__ = lambda self: 0
        app.query.return_value = empty_query
        app.mount.side_effect = Exception("mount exploded")

        result = HermesApp._open_mcp_picker(app)
        assert result is False
