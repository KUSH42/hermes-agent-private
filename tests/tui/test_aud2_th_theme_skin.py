"""AUD2-TH targeted tests: theme/skin/OSC fixes M-TH-1..6, L-TH-1..7."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# M-TH-1: apply_named_skin must not double-walk consumers via two apply() calls
# ---------------------------------------------------------------------------

class TestMTHThemeServiceFlow:
    """M-TH-1: _do_refresh_runtime_skin_consumers must not call apply() itself.

    Before the fix, apply_named_skin triggered:
      1) apply() inside load_skin (theme_manager.py:767)
      2) apply() inside _do_refresh_runtime_skin_consumers (theme.py:213, now deleted)

    This walked skin consumers twice, wasting CPU and risking double-flash.
    """

    def _make_theme_service(self) -> Any:
        """Return a ThemeService stub with a MagicMock theme_manager."""
        from hermes_cli.tui.services.theme import ThemeService

        svc = object.__new__(ThemeService)
        app = MagicMock()
        app._css_variables_cache = None
        # load_skin returns True and calls apply() once internally
        app._theme_manager.load_skin.return_value = True
        # call_after_refresh must call its argument immediately so we can test the
        # downstream _do_refresh_runtime_skin_consumers without an event loop.
        app.call_after_refresh.side_effect = lambda fn, *a, **kw: fn(*a, **kw)

        svc.app = app  # type: ignore[attr-defined]
        return svc

    def test_m_th_1_single_apply_per_skin_change(self) -> None:
        """apply_named_skin must not call app._theme_manager.apply() itself.

        The only apply() that should fire is the one inside load_skin (at
        theme_manager.py:767). The _do_refresh_runtime_skin_consumers method
        was incorrectly calling apply() a second time; that line has been removed.
        """
        svc = self._make_theme_service()

        # Patch the downstream imports so _do_refresh_runtime_skin_consumers
        # doesn't blow up in a headless test context.
        with (
            patch("hermes_cli.tui.widgets.status_bar.clear_hint_cache"),
            patch("hermes_cli.tui.services.theme.ThemeService._do_refresh_runtime_skin_consumers",
                  autospec=True) as mock_do_refresh,
        ):
            # Replace the mock with a direct call tracker instead
            pass

        # Direct approach: spy on apply via the theme_manager mock
        svc.app._theme_manager.load_skin.return_value = True
        apply_spy = MagicMock(return_value=True)
        svc.app._theme_manager.apply = apply_spy

        with (
            patch("hermes_cli.tui.widgets.status_bar.clear_hint_cache"),
        ):
            # Invoke _do_refresh_runtime_skin_consumers in isolation to assert
            # it does NOT call apply — the key behaviour we fixed.
            from hermes_cli.tui.services.theme import ThemeService
            do_refresh = ThemeService._do_refresh_runtime_skin_consumers
            try:
                # The method queries many things — patch the most likely failures
                svc.app.query_one.side_effect = Exception("NoMatches")
                do_refresh(svc)
            except Exception:
                pass  # DOM queries expected to fail in headless; we only care about apply

        # apply() must NOT have been called by _do_refresh_runtime_skin_consumers
        apply_spy.assert_not_called()

    def test_m_th_1_do_refresh_does_not_call_apply(self) -> None:
        """_do_refresh_runtime_skin_consumers must never call app._theme_manager.apply().

        This is the direct regression guard: the deleted lines 213-214 called
        apply() which triggered a second consumer walk. Asserting apply is never
        called from this method verifies the fix.
        """
        from hermes_cli.tui.services.theme import ThemeService

        svc = object.__new__(ThemeService)
        app = MagicMock()
        app._css_variables_cache = None
        app.query_one.side_effect = Exception("NoMatches")
        svc.app = app  # type: ignore[attr-defined]

        apply_spy = MagicMock(return_value=True)
        app._theme_manager.apply = apply_spy

        with patch("hermes_cli.tui.widgets.status_bar.clear_hint_cache"):
            try:
                ThemeService._do_refresh_runtime_skin_consumers(svc)
            except Exception:
                pass  # headless DOM queries fail — irrelevant; we only check apply

        apply_spy.assert_not_called()


# ---------------------------------------------------------------------------
# M-TH-2: OSC52 tmux wrap must double embedded ESC bytes
# ---------------------------------------------------------------------------

class TestMTHOSCWrap:
    """M-TH-2: tmux DCS passthrough requires doubling every \\x1b inside the payload.

    The old code did f"\\033Ptmux;\\033{seq}\\033\\\\" which embedded seq verbatim.
    Any future ESC bytes inside seq (e.g. sub-sequences) would corrupt the tmux
    passthrough. The fix adopts the double-ESC pattern from osc_progress._tmux_wrap.
    """

    def test_m_th_2_inner_esc_is_doubled(self) -> None:
        """Any ESC byte inside seq must be doubled when wrapping for tmux.

        Simulates a seq with an embedded \\x1b and applies the fixed tmux wrap
        logic directly. Verifies that:
        - The result starts with \\x1bPtmux;
        - The inner ESC (\\x1b]) becomes \\x1b\\x1b] (doubled)
        - The result ends with \\x1b\\\\
        """
        # Reproduce the fixed logic from osc52.py (lines 92-94 after fix)
        seq = "\x1b]52;c;ABC\a"  # representative OSC 52 sequence with leading ESC

        # Apply the fixed tmux wrap logic
        inner = seq.replace("\x1b", "\x1b\x1b")
        wrapped = f"\x1bPtmux;{inner}\x1b\\"

        assert wrapped.startswith("\x1bPtmux;"), (
            "tmux DCS wrapper must begin with \\x1bPtmux;"
        )
        assert "\x1b\x1b]52" in wrapped, (
            "The embedded ESC before ]52 must be doubled to \\x1b\\x1b"
        )
        assert wrapped.endswith("\x1b\\"), (
            "tmux DCS wrapper must end with \\x1b\\\\"
        )

    def test_m_th_2_osc52_applies_double_esc_in_tmux(self) -> None:
        """Integration: osc52.write() calls the fixed tmux wrap path."""
        from hermes_cli.tui import osc52

        captured: list[bytes] = []

        with (
            patch.dict(os.environ, {"TMUX": "1"}),
            patch("os.write", side_effect=lambda fd, b: captured.append(b)),
        ):
            osc52.write("hello", app=None)

        assert captured, "osc52 must emit bytes when TMUX is set"
        raw = captured[0].decode("ascii")
        assert raw.startswith("\x1bPtmux;"), "must use DCS wrapper in tmux"
        # The OSC payload starts with \x1b]52 — verify it's doubled inside the DCS
        assert "\x1b\x1b]52" in raw, (
            "\\x1b inside payload must be doubled (\\x1b\\x1b) in tmux DCS"
        )


# ---------------------------------------------------------------------------
# M-TH-3: write_osc signature accepts str
# ---------------------------------------------------------------------------

class TestMTHOSCWriterType:
    """M-TH-3: write_osc must accept both bytes and str without TypeError.

    kitty_graphics.py passes str to write_osc. The old annotation declared
    `seq: bytes` which violated the type contract even though the body handled
    str. The fix widens the annotation to `bytes | str`.
    """

    def test_m_th_3_write_osc_accepts_str(self) -> None:
        """write_osc(str) must not raise TypeError and must reach os.write."""
        from hermes_cli.tui._osc_writer import write_osc

        written: list[bytes] = []
        with patch("os.write", side_effect=lambda fd, b: written.append(b)):
            write_osc("\x1b]52;c;ABC\a", app=None)  # str, no app

        assert written, "write_osc(str) must pass through to os.write"

    def test_m_th_3_write_osc_accepts_bytes(self) -> None:
        """write_osc(bytes) must continue to work as before."""
        from hermes_cli.tui._osc_writer import write_osc

        written: list[bytes] = []
        with patch("os.write", side_effect=lambda fd, b: written.append(b)):
            write_osc(b"\x1b]52;c;ABC\a", app=None)

        assert written, "write_osc(bytes) must pass through to os.write"


# ---------------------------------------------------------------------------
# M-TH-4: load_dict must stop the hot-reload watcher thread
# ---------------------------------------------------------------------------

class TestMTHWatcherLifecycle:
    """M-TH-4: load_dict must call stop_hot_reload() before _swap_source(None).

    If a skin file was previously loaded and the watcher thread started, calling
    load_dict() must terminate that thread. Without the fix the watcher kept
    polling a stale or None path, leaking a background thread.
    """

    def test_m_th_4_load_dict_stops_watcher(self) -> None:
        """After load_dict({}), watcher stop event must be set and thread None."""
        from hermes_cli.tui.theme_manager import ThemeManager

        # Build a minimal ThemeManager without a real app
        tm = object.__new__(ThemeManager)
        tm._app = MagicMock()  # type: ignore[attr-defined]
        tm._app.refresh_css = MagicMock()
        tm._watcher_stop = threading.Event()
        tm._watcher_thread = None
        tm._watcher_interval_s = 1.0
        tm._source_path = None
        tm._source_mtime_ns = 0
        tm._source_digest = b""
        tm._source_lock = threading.Lock()
        tm._component_vars_lock = threading.Lock()
        tm._css_vars = {}
        tm._component_vars = {}

        # Simulate a running watcher by starting one
        def _fake_loop() -> None:
            tm._watcher_stop.wait()

        fake_thread = threading.Thread(target=_fake_loop, daemon=True)
        tm._watcher_thread = fake_thread
        fake_thread.start()

        # load_dict should stop it
        tm.load_dict({})  # type: ignore[arg-type]

        assert tm._watcher_stop.is_set(), (
            "stop_hot_reload() must set _watcher_stop event"
        )
        assert tm._watcher_thread is None, (
            "stop_hot_reload() must set _watcher_thread to None"
        )
        # Allow thread to join naturally (already signalled)
        fake_thread.join(timeout=2.0)


# ---------------------------------------------------------------------------
# M-TH-5: _resolve_color must narrow its except and re-raise unexpected errors
# ---------------------------------------------------------------------------

class TestMTHColorUtils:
    """M-TH-5: _resolve_color's except must be narrowed to (AttributeError, KeyError).

    The old `except Exception` swallowed programming errors inside
    get_css_variables(). Narrowing to only expected failure modes means
    RuntimeError (and other unexpected exceptions) now propagate, which
    surfaces bugs instead of silently using the fallback color.
    """

    def test_m_th_5_narrow_except_and_logs_unexpected(self) -> None:
        """RuntimeError from get_css_variables() must propagate; AttributeError must not."""
        from hermes_cli.tui import color_utils

        # Case 1: RuntimeError must propagate (unexpected — not AttributeError/KeyError)
        app_raises_runtime = MagicMock()
        app_raises_runtime.get_css_variables.side_effect = RuntimeError("unexpected")

        import pytest
        with patch.object(color_utils, "_log") as mock_log:
            with pytest.raises(RuntimeError):
                color_utils._resolve_color("$accent", app_raises_runtime)
            # The debug log must be called before re-raising
            mock_log.debug.assert_called_once()
            call_kwargs = mock_log.debug.call_args
            assert call_kwargs.kwargs.get("exc_info") is True, (
                "_log.debug must be called with exc_info=True before re-raising"
            )

    def test_m_th_5_attribute_error_swallowed(self) -> None:
        """AttributeError (e.g. no .app on widget at startup) must return fallback."""
        from hermes_cli.tui import color_utils

        app_no_method = object()  # has no get_css_variables → AttributeError
        result = color_utils._resolve_color("$accent", app_no_method)

        assert result == color_utils._DRAWBRAILLE_FALLBACK, (
            "AttributeError during CSS var lookup must return the fallback color"
        )


# ---------------------------------------------------------------------------
# M-TH-6: DESIGN.md selection→boost fan-out (false positive — regression guard)
# ---------------------------------------------------------------------------

class TestMTHSelectionFanOut:
    """M-TH-6: selection→boost mapping already correct in HEAD (false positive).

    These tests document the existing correct behaviour as regression guards.
    They were written because the spec originally flagged this as a bug but
    analysis confirmed the fan-out already works via skin_loader._SEMANTIC_MAP.
    """

    def test_m_th_6_yaml_path_unchanged(self) -> None:
        """skin_loader._SEMANTIC_MAP must map 'selection' to a tuple containing 'boost'."""
        from hermes_cli.tui.skin_loader import _SEMANTIC_MAP

        assert "selection" in _SEMANTIC_MAP, (
            "'selection' key must exist in _SEMANTIC_MAP"
        )
        assert "boost" in _SEMANTIC_MAP["selection"], (
            "'selection' must fan out to 'boost' via _SEMANTIC_MAP"
        )

    def test_m_th_6_design_md_selection_yields_boost_var(self, tmp_path: Path) -> None:
        """A DESIGN.md with colors.selection must produce boost in css_vars.

        This verifies the full fan-out path:
          DESIGN.md colors.selection → semantic_keys["selection"] → _SEMANTIC_MAP["selection"]
          → css_vars["boost"]
        """
        from hermes_cli.skin_engine import load_design_md_payload

        design_md = tmp_path / "DESIGN.md"
        design_md.write_text(
            "---\n"
            "name: test-skin\n"
            "colors:\n"
            "  selection: \"#aabbcc\"\n"
            "---\n"
            "# Test skin\n"
        )

        payload = load_design_md_payload(design_md)
        assert "boost" in payload.css_vars, (
            "colors.selection in DESIGN.md must fan out to css_vars['boost']"
        )
        assert payload.css_vars["boost"] == "#aabbcc", (
            "The fan-out value must match the selection color"
        )


# ---------------------------------------------------------------------------
# L-TH-3..7: Comment / doc regression guards
# ---------------------------------------------------------------------------

class TestLTHComments:
    """L-TH-3..7: Guard comment-level fixes against regressions."""

    def test_l_th_3_kitty_probe_comment_cites_aq(self) -> None:
        """kitty_graphics.py probe comment near _probe_seq must mention a=q.

        L-TH-3: the old comment said 'transmit a 1×1 white pixel PNG as a
        capability probe' without citing the 'a=q' query semantics. The updated
        comment documents the Kitty APC protocol parameter explicitly.
        """
        src = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "kitty_graphics.py"
        text = src.read_text()
        lines = text.splitlines()
        probe_line_idx = next(
            (i for i, l in enumerate(lines) if "_probe_seq" in l and "=" in l),
            None,
        )
        assert probe_line_idx is not None, "_probe_seq assignment not found in kitty_graphics.py"

        # Check ±3 lines for a=q mention
        window = lines[max(0, probe_line_idx - 3): probe_line_idx + 4]
        combined = "\n".join(window)
        assert "a=q" in combined, (
            "Comment near _probe_seq must cite 'a=q' Kitty query semantics"
        )

    def test_l_th_4_ansi_re_tmux_note(self) -> None:
        """ansi.py must have a comment near _ANSI_RE mentioning DCS or tmux.

        L-TH-4: _ANSI_RE does not strip tmux DCS passthrough sequences. This
        limitation must be documented so callers know to unwrap first.
        """
        src = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "ansi.py"
        text = src.read_text()
        lines = text.splitlines()
        re_line_idx = next(
            (i for i, l in enumerate(lines) if "_ANSI_RE = re.compile(" in l),
            None,
        )
        assert re_line_idx is not None, "_ANSI_RE definition not found in ansi.py"

        window = lines[re_line_idx: re_line_idx + 6]
        combined = "\n".join(window)
        assert "DCS" in combined or "tmux" in combined, (
            "Comment within 5 lines of _ANSI_RE must mention 'DCS' or 'tmux'"
        )

    def test_l_th_5_no_dollar_in_tcss_comments(self) -> None:
        """The 7 specific $-in-comment patterns must be gone from hermes.tcss.

        L-TH-5: These 7 specific comment patterns were fixed to remove the '$'
        prefix. This test guards those exact patterns against regression.
        The broader TCSS file legitimately uses $var references in explanatory
        comments; we only guard the specific 7 lines cited in the spec.
        """
        src = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
        text = src.read_text()

        # These exact dollar-prefixed strings must no longer appear in comments
        banned_patterns = [
            "$rev-search-accent per A4",
            "$body-indent = 2)",
            "$body-indent: 2 → 1",
            "$body-indent, also update",
            "$body-indent (2).",
            "half of $body-indent",
            "= $body-indent (2) total",
        ]
        for pattern in banned_patterns:
            assert pattern not in text, (
                f"Banned $-in-comment pattern still present in hermes.tcss: {pattern!r}"
            )

    def test_l_th_6_vte_comment_no_kitty(self) -> None:
        """osc8.py VTE-based terminal comment must not include 'Kitty'.

        L-TH-6: Kitty does not use VTE; it is detected separately via
        KITTY_WINDOW_ID. The misleading 'Kitty etc.' was removed from the
        comment on the line immediately before `if os.environ.get("VTE_VERSION")`.
        """
        src = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "osc8.py"
        text = src.read_text()
        # The fixed comment says "VTE-based terminals (GNOME Terminal, Tilix)"
        # Guard: the old text "Kitty etc." must not appear in any comment
        comment_lines = [l for l in text.splitlines() if l.strip().startswith("#")]
        kitty_vte_lines = [l for l in comment_lines if "VTE" in l and "Kitty" in l]
        assert not kitty_vte_lines, (
            f"VTE comment must not mention 'Kitty': {kitty_vte_lines}"
        )
        # Also verify the corrected comment is present (guards against accidental deletion)
        assert any("VTE-based terminals" in l for l in comment_lines), (
            "osc8.py must still have a VTE-based terminals comment"
        )

    def test_l_th_7_contrast_ratio_docstring(self) -> None:
        """contrast_ratio.__doc__ must document the expected input format.

        L-TH-7: the extended docstring adds Args/Returns/Raises sections so
        callers understand the format contract and what ValueError means.
        """
        from hermes_cli.tui.color_utils import contrast_ratio

        doc = contrast_ratio.__doc__ or ""
        assert "#rrggbb" in doc, (
            "contrast_ratio docstring must document the '#rrggbb' input format"
        )
