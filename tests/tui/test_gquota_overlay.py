"""WIRE-13b — /gquota overlay tests.

Covers:
  - WIRE-GQ-OVERLAY-CLASS  (3) — MRO, on_mount bypass, app compose
  - WIRE-GQ-WORKER-FETCH   (6) — worker calls, marshal, MED-1, MED-2
  - WIRE-GQ-SLASH          (3) — dispatch, no-args, cli_only flip
  - WIRE-GQ-AUTH-ERROR     (3) — auth flash, no API call, MED-3
  - WIRE-GQ-API-ERROR      (1) — api flash
  - WIRE-GQ-EMPTY-TIER     (1) — legacy-tier copy
  - WIRE-GQ-PROGRESS-BAR   (2) — glyph counts, sort order
Total: 19 tests
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _static_text(widget) -> str:
    """Extract the text content of a Textual Static widget."""
    # Textual stores the constructor content at name-mangled `_Static__content`.
    val = getattr(widget, "_Static__content", None)
    if val is None:
        val = getattr(widget, "renderable", widget)
    return str(val)


def _make_bucket(model_id: str, token_type: str = "", remaining_fraction: float = 1.0):
    """SimpleNamespace QuotaBucket fixture; mirrors agent/google_code_assist.py:341."""
    return SimpleNamespace(
        model_id=model_id,
        token_type=token_type,
        remaining_fraction=remaining_fraction,
        reset_time_iso="",
        raw={},
    )


def _make_overlay(*, visible: bool = False, with_scroll: bool = True):
    """Construct GQuotaOverlay sidestepping Textual Widget.__init__.

    We avoid mounting through an App to keep tests lightweight (per spec
    "No full app mount — overlay instantiated standalone").
    """
    from hermes_cli.tui.overlays.gquota import GQuotaOverlay

    overlay = GQuotaOverlay.__new__(GQuotaOverlay)
    overlay._fetch_inflight = False
    overlay._modal_registered = False
    overlay._focus_caller = None
    # Textual Widget internals required by border_title/refresh paths.
    overlay._is_mounted = False
    overlay.refresh = MagicMock()

    # Stub class-membership/state methods Textual would normally provide.
    classes: set[str] = set()
    if visible:
        classes.add("--visible")

    def _has_class(name: str) -> bool:
        return name in classes

    def _add_class(*names: str) -> None:
        classes.update(names)

    def _remove_class(*names: str) -> None:
        for n in names:
            classes.discard(n)

    overlay.has_class = _has_class  # type: ignore[attr-defined]
    overlay.add_class = _add_class  # type: ignore[attr-defined]
    overlay.remove_class = _remove_class  # type: ignore[attr-defined]
    overlay._classes_set = classes  # test introspection

    # Mock query_one — returns a tracking Static-like stub by id.
    scroll = MagicMock()
    scroll.mounted_children = []

    def _mount(*kids):
        scroll.mounted_children.extend(kids)

    scroll.mount.side_effect = _mount
    scroll.remove_children.side_effect = lambda: scroll.mounted_children.clear()

    header = MagicMock()
    header.update = MagicMock()

    def _query_one(selector, _cls=None):
        if not with_scroll:
            from textual.css.query import NoMatches
            raise NoMatches(selector)
        if selector == "#gquota-scroll":
            return scroll
        if selector == "#gquota-header":
            return header
        if selector == "#gquota-footer":
            return MagicMock()
        # Fallback
        return MagicMock()

    overlay.query_one = _query_one  # type: ignore[attr-defined]
    overlay._test_scroll = scroll  # test introspection
    overlay._test_header = header

    # capture/restore focus helpers (no-ops in tests).
    overlay._capture_focus_caller = lambda: None  # type: ignore[attr-defined]
    overlay._restore_focus_to = lambda: None  # type: ignore[attr-defined]
    overlay.focus = MagicMock()

    # Mock app with _flash_hint + push/pop modal.
    app = MagicMock()
    app._flash_hint = MagicMock()
    app.push_modal = MagicMock()
    app.pop_modal = MagicMock()
    overlay._test_app = app
    # Textual widgets resolve .app via the screen; we stub directly.
    type(overlay).app = property(lambda self: self._test_app)

    # border_title is a real Textual property; expose as plain attr for tests.
    overlay.border_title = ""

    return overlay


# ===========================================================================
# WIRE-GQ-OVERLAY-CLASS — class structure (3)
# ===========================================================================

class TestOverlayClass:
    def test_overlay_class_inherits_modal_mixin(self):
        """MRO contains ModalOverlayMixin (mirrors SessionOverlay layering)."""
        from hermes_cli.tui.overlays.gquota import GQuotaOverlay
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        from hermes_cli.tui.overlays._legacy import SessionOverlay

        assert ModalOverlayMixin in GQuotaOverlay.__mro__
        # First non-self base should be ModalOverlayMixin (same as SessionOverlay).
        gq_first = GQuotaOverlay.__mro__[1]
        sess_first = SessionOverlay.__mro__[1]
        assert gq_first is sess_first is ModalOverlayMixin

    def test_overlay_on_mount_bypasses_modal_mixin(self):
        """on_mount must skip ModalOverlayMixin.on_mount (permanent widget)."""
        from hermes_cli.tui.overlays.gquota import GQuotaOverlay
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

        # Permanent-widget marker matches SessionOverlay convention.
        assert GQuotaOverlay._push_modal_on_mount is False

        # The class's on_mount source must NOT invoke
        # ModalOverlayMixin.on_mount; it must walk past mixin in MRO.
        src = inspect.getsource(GQuotaOverlay.on_mount)
        assert "super(ModalOverlayMixin, self)" in src, (
            "on_mount must bypass ModalOverlayMixin via MRO walk"
        )

    def test_overlay_mounted_in_app_compose(self):
        """app.py compose yields GQuotaOverlay(id='gquota-overlay')."""
        import pathlib
        # Read app.py source rather than importing (avoids Textual app boot).
        repo_root = pathlib.Path(__file__).resolve().parents[2]
        app_src = (repo_root / "hermes_cli" / "tui" / "app.py").read_text()
        assert 'GQuotaOverlay(id="gquota-overlay")' in app_src, (
            "app.py compose must yield GQuotaOverlay with id 'gquota-overlay'"
        )
        # And imported from the overlays package.
        assert "GQuotaOverlay" in app_src.split("from hermes_cli.tui.overlays import")[1].split(")")[0]


# ===========================================================================
# WIRE-GQ-WORKER-FETCH — worker behaviour (6)
# ===========================================================================

class TestWorkerFetch:
    def _run_worker_body(self, overlay):
        """Strip the @work decorator and call the raw function with overlay as self."""
        from hermes_cli.tui.overlays.gquota import GQuotaOverlay
        fn = GQuotaOverlay._fetch_quota_worker
        # textual.work wraps the original — locate it.
        raw = getattr(fn, "__wrapped__", fn)
        # If still wrapped, descend until we hit the user function.
        while hasattr(raw, "__wrapped__") and raw.__wrapped__ is not raw:
            raw = raw.__wrapped__
        raw(overlay)

    def test_worker_calls_get_valid_access_token(self):
        overlay = _make_overlay(visible=True)
        with patch("agent.google_oauth.get_valid_access_token", return_value="tok") as m_tok, \
             patch("agent.google_oauth.load_credentials", return_value=None), \
             patch("agent.google_code_assist.retrieve_user_quota", return_value=[]), \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"):
            self._run_worker_body(overlay)
        assert m_tok.called

    def test_worker_passes_project_id_from_creds(self):
        overlay = _make_overlay(visible=True)
        creds = SimpleNamespace(project_id="proj-42")
        with patch("agent.google_oauth.get_valid_access_token", return_value="tok"), \
             patch("agent.google_oauth.load_credentials", return_value=creds), \
             patch("agent.google_code_assist.retrieve_user_quota", return_value=[]) as m_q, \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"):
            self._run_worker_body(overlay)
        m_q.assert_called_once_with("tok", project_id="proj-42")

    def test_worker_marshals_buckets_via_scft(self):
        overlay = _make_overlay(visible=True)
        buckets = [_make_bucket("gemini-2.5-pro", remaining_fraction=0.7)]
        with patch("agent.google_oauth.get_valid_access_token", return_value="tok"), \
             patch("agent.google_oauth.load_credentials", return_value=None), \
             patch("agent.google_code_assist.retrieve_user_quota", return_value=buckets), \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as m_scft:
            self._run_worker_body(overlay)
        # Last marshalled call should be _render_buckets with (buckets, project_id="").
        last = m_scft.call_args
        assert last.args[1] == overlay._render_buckets
        assert last.args[2] == buckets
        assert last.args[3] == ""

    def test_worker_no_creds_passes_empty_project_id(self):
        overlay = _make_overlay(visible=True)
        with patch("agent.google_oauth.get_valid_access_token", return_value="tok"), \
             patch("agent.google_oauth.load_credentials", return_value=None), \
             patch("agent.google_code_assist.retrieve_user_quota", return_value=[]) as m_q, \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"):
            self._run_worker_body(overlay)
        m_q.assert_called_once_with("tok", project_id="")

    def test_worker_unknown_exception_marshals_render_error_unknown(self):
        """MED-1: catch-all wraps worker; unexpected exception → _render_error('unknown', exc)."""
        overlay = _make_overlay(visible=True)
        boom = RuntimeError("boom")
        with patch("agent.google_oauth.get_valid_access_token", return_value="tok"), \
             patch("agent.google_oauth.load_credentials", return_value=None), \
             patch("agent.google_code_assist.retrieve_user_quota", side_effect=boom), \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as m_scft, \
             patch("hermes_cli.tui.overlays.gquota._log") as m_log:
            self._run_worker_body(overlay)
        assert m_log.exception.called, "MED-1: _log.exception must be called on catch-all"
        # _scft called with _render_error, "unknown", exc (last arg is exc instance).
        last = m_scft.call_args
        assert last.args[1] == overlay._render_error
        assert last.args[2] == "unknown"
        assert last.args[3] == boom

    def test_reentrant_open_does_not_spawn_second_worker(self):
        """MED-2: open_overlay while _fetch_inflight=True must not spawn a 2nd worker."""
        overlay = _make_overlay(visible=False)
        # First open: spawn worker once. Patch the bound work method.
        with patch.object(overlay, "_fetch_quota_worker") as m_worker:
            overlay.open_overlay()
            assert overlay._fetch_inflight is True
            assert m_worker.call_count == 1
            # Second open while inflight: must not spawn again.
            overlay.open_overlay()
            assert m_worker.call_count == 1


# ===========================================================================
# WIRE-GQ-SLASH — slash dispatch (3)
# ===========================================================================

class TestSlashDispatch:
    def _make_app_stub(self):
        from hermes_cli.tui.overlays.gquota import GQuotaOverlay
        app = SimpleNamespace()
        app._flash_hint = MagicMock()
        app.cli = SimpleNamespace()
        app.agent_running = False
        # query_one returns a mock overlay with open_overlay.
        gqo_mock = MagicMock(spec=GQuotaOverlay)

        def _query_one(cls):
            if cls is GQuotaOverlay:
                return gqo_mock
            raise AssertionError(f"unexpected query_one({cls!r})")

        app.query_one = _query_one
        app._gqo_mock = gqo_mock
        return app

    def test_slash_gquota_opens_overlay(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = self._make_app_stub()
        svc = CommandsService(app)
        result = svc.handle_tui_command("/gquota")
        assert result is True
        assert app._gqo_mock.open_overlay.called

    def test_slash_gquota_with_args_flashes_hint(self):
        from hermes_cli.tui.services.commands import CommandsService
        app = self._make_app_stub()
        svc = CommandsService(app)
        result = svc.handle_tui_command("/gquota foo")
        assert result is True
        # Did NOT open the overlay.
        assert not app._gqo_mock.open_overlay.called
        # Flash hint mentions no-arguments.
        calls = [c.args[0] if c.args else "" for c in app._flash_hint.call_args_list]
        assert any("takes no arguments" in c for c in calls), calls

    def test_commands_registry_no_cli_only(self):
        from hermes_cli.commands import COMMAND_REGISTRY
        gq = next((c for c in COMMAND_REGISTRY if c.name == "gquota"), None)
        assert gq is not None, "gquota must be in COMMANDS registry"
        assert gq.cli_only is False, "WIRE-GQ-SLASH: cli_only must be False after TUI wire"


# ===========================================================================
# WIRE-GQ-AUTH-ERROR — auth-error flash (3)
# ===========================================================================

class TestAuthError:
    def test_auth_error_closes_overlay_and_flashes(self):
        overlay = _make_overlay(visible=True)
        overlay._modal_registered = True
        exc = Exception("Not signed in")
        overlay._render_error("auth", exc)
        # Overlay hidden.
        assert "--visible" not in overlay._classes_set
        # Flash called with nudge mentioning sign-in.
        assert overlay._test_app._flash_hint.called
        msg = overlay._test_app._flash_hint.call_args.args[0]
        assert "Sign in" in msg and "Google Gemini" in msg

    def test_auth_error_does_not_call_retrieve_user_quota(self):
        """Worker exits before quota call when GoogleOAuthError is raised."""
        from agent.google_oauth import GoogleOAuthError
        overlay = _make_overlay(visible=True)
        with patch("agent.google_oauth.get_valid_access_token",
                   side_effect=GoogleOAuthError("nope")), \
             patch("agent.google_oauth.load_credentials") as m_creds, \
             patch("agent.google_code_assist.retrieve_user_quota") as m_q, \
             patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as m_scft:
            TestWorkerFetch()._run_worker_body(overlay)
        assert not m_q.called, "retrieve_user_quota must not be called after auth failure"
        assert not m_creds.called, "load_credentials must not be called after auth failure"
        # _scft invoked once with _render_error("auth", exc).
        last = m_scft.call_args
        assert last.args[1] == overlay._render_error
        assert last.args[2] == "auth"

    def test_render_error_after_dismiss_is_noop(self):
        """MED-3: dismissed overlay → _render_error returns w/o flashing, clears _fetch_inflight."""
        overlay = _make_overlay(visible=False)  # NOT visible (dismissed)
        overlay._fetch_inflight = True
        overlay._render_error("auth", Exception("late"))
        assert overlay._fetch_inflight is False, "_fetch_inflight must be cleared"
        assert not overlay._test_app._flash_hint.called, "No flash after dismiss"


# ===========================================================================
# WIRE-GQ-API-ERROR — api-error flash (1)
# ===========================================================================

class TestApiError:
    def test_api_error_closes_overlay_and_flashes(self):
        overlay = _make_overlay(visible=True)
        overlay._render_error("api", Exception("503 upstream"))
        assert "--visible" not in overlay._classes_set
        assert overlay._test_app._flash_hint.called
        msg = overlay._test_app._flash_hint.call_args.args[0]
        assert "Quota lookup failed" in msg


# ===========================================================================
# WIRE-GQ-EMPTY-TIER — empty bucket copy (1)
# ===========================================================================

class TestEmptyTier:
    def test_empty_buckets_renders_legacy_tier_copy(self):
        overlay = _make_overlay(visible=True)
        overlay._render_buckets([], project_id="proj-x")
        # First (and only) mounted child carries the legacy-tier copy.
        kids = overlay._test_scroll.mounted_children
        assert kids, "must mount a Static row"
        # rich Static's renderable lives in ._renderable (or constructor arg).
        # Easiest: stringify via the constructor call.
        # We mounted Static(_EMPTY_COPY); the Static has .renderable attr in Textual.
        # Fall back to checking the constructor argument captured by MagicMock
        # is unreliable since we instantiated real Static. Inspect ._content.
        rendered_text = _static_text(kids[0])
        assert "No quota buckets reported" in str(rendered_text)
        assert "legacy/unmetered tier" in str(rendered_text)


# ===========================================================================
# WIRE-GQ-PROGRESS-BAR — bar rendering (2)
# ===========================================================================

class TestProgressBar:
    def test_progress_bar_glyph_counts_match_fraction(self):
        overlay = _make_overlay(visible=True)
        bucket = _make_bucket("gemini-2.5-pro", token_type="input", remaining_fraction=0.5)
        overlay._render_buckets([bucket], project_id="p")
        kids = overlay._test_scroll.mounted_children
        assert len(kids) == 1
        line = _static_text(kids[0])
        # fraction=0.5 → 10 filled, 10 empty (width=20).
        assert line.count("▓") == 10
        assert line.count("░") == 10
        assert "gemini-2.5-pro [input]" in line
        assert "50%" in line

    def test_progress_bar_sorted_by_model_then_token_type(self):
        overlay = _make_overlay(visible=True)
        # Out of order: same model, different token_types; plus another model.
        b1 = _make_bucket("gemini-2.5-pro", token_type="output", remaining_fraction=1.0)
        b2 = _make_bucket("gemini-2.0-flash", token_type="input", remaining_fraction=1.0)
        b3 = _make_bucket("gemini-2.5-pro", token_type="input", remaining_fraction=1.0)
        overlay._render_buckets([b1, b2, b3], project_id="p")
        kids = overlay._test_scroll.mounted_children
        lines = [_static_text(k) for k in kids]
        # Expected order: ("gemini-2.0-flash","input"), ("gemini-2.5-pro","input"), ("gemini-2.5-pro","output")
        assert "gemini-2.0-flash" in lines[0]
        assert "gemini-2.5-pro [input]" in lines[1]
        assert "gemini-2.5-pro [output]" in lines[2]
