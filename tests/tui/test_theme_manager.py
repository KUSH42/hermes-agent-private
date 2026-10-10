"""Tests for hermes_cli/tui/theme_manager.py and the load_skin_full extension."""

from __future__ import annotations

import copy
import json
import os
import queue
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.skin_loader import _SEMANTIC_MAP, SkinError, load_skin_full
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, ThemeManager


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "skin.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def _yaml(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "skin.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def _mock_app() -> MagicMock:
    return MagicMock(spec=["refresh_css", "workers"])


# ---------------------------------------------------------------------------
# load_skin_full — new function in skin_loader
# ---------------------------------------------------------------------------

class TestLoadSkinFull:
    def test_returns_tuple(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"fg": "#fff"})
        result = load_skin_full(p)
        assert isinstance(result, tuple) and len(result) == 2

    def test_semantic_skin_values_reach_all_current_css_consumers(self, tmp_path: Path) -> None:
        """Skin authors set one semantic key; every CSS consumer in _SEMANTIC_MAP must see it.

        Component variables must stay separate so they cannot overwrite semantic vars.
        """
        p = _json(tmp_path, {
            "fg": "#aabbcc",
            "accent": "#ff0000",
            "component_vars": {"cursor-color": "#112233"},
        })
        css_vars, comp_vars = load_skin_full(p)
        assert css_vars["primary"] == "#ff0000"
        assert css_vars["accent"] == "#ff0000"
        assert css_vars["foreground"] == "#aabbcc"
        assert css_vars["text"] == "#aabbcc"
        for target in _SEMANTIC_MAP["accent"]:
            assert css_vars[target] == "#ff0000"
        for target in _SEMANTIC_MAP["fg"]:
            assert css_vars[target] == "#aabbcc"
        assert comp_vars == {"cursor-color": "#112233"}
        assert "cursor-color" not in css_vars

    def test_component_vars_extracted(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {
            "fg": "#fff",
            "component_vars": {"cursor-color": "#gold", "cursor-selection-bg": "#navy"},
        })
        css_vars, comp_vars = load_skin_full(p)
        assert "cursor-color" in comp_vars
        assert comp_vars["cursor-color"] == "#gold"
        assert comp_vars["cursor-selection-bg"] == "#navy"
        # component_vars must NOT appear in css_vars
        assert "cursor-color" not in css_vars
        assert "component_vars" not in css_vars

    def test_empty_component_vars(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"fg": "#fff"})
        _, comp_vars = load_skin_full(p)
        assert comp_vars == {}

    def test_invalid_component_vars_raises(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"component_vars": "not-a-dict"})
        with pytest.raises(SkinError):
            load_skin_full(p)

    def test_yaml_parity(self, tmp_path: Path) -> None:
        data = {
            "fg": "#aabbcc",
            "component_vars": {"cursor-color": "#FFD700"},
        }
        json_path = _json(tmp_path, data)
        yaml_text = (
            "fg: '#aabbcc'\n"
            "component_vars:\n"
            "  cursor-color: '#FFD700'\n"
        )
        yaml_path = _yaml(tmp_path, yaml_text)
        j_css, j_comp = load_skin_full(json_path)
        y_css, y_comp = load_skin_full(yaml_path)
        assert j_css == y_css
        assert j_comp == y_comp


# ---------------------------------------------------------------------------
# ThemeManager — load / apply
# ---------------------------------------------------------------------------

class TestThemeManagerLoad:
    def test_load_path_sets_css_vars(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"accent": "#7C3AED"})
        app = _mock_app()
        tm = ThemeManager(app)
        assert tm.load(p) is True
        # accent fans out to primary via semantic map
        assert tm.css_variables["primary"] == "#7C3AED"

    def test_load_dict_no_component_vars(self) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        tm.load_dict({"primary": "#ff0000"})
        assert tm.css_variables["primary"] == "#ff0000"
        # Component var defaults are still present
        assert "cursor-color" in tm.css_variables

    def test_load_dict_component_vars(self) -> None:
        """A valid component override must apply without replacing the primary color."""
        app = _mock_app()
        tm = ThemeManager(app)
        tm.load_dict({
            "primary": "#ff0000",
            "component_vars": {"cursor-color": "#aabbcc"},
        })
        assert tm.css_variables["cursor-color"] == "#aabbcc"
        # Primary was not popped as component_var
        assert tm.css_variables["primary"] == "#ff0000"

    def test_load_dict_does_not_mutate_caller(self) -> None:
        """Callers reuse their skin dicts; load_dict must not pop or edit nested data."""
        app = _mock_app()
        tm = ThemeManager(app)
        original = {"primary": "#ffffff", "component_vars": {"cursor-color": "#aabbcc"}}
        before = copy.deepcopy(original)
        tm.load_dict(original)
        assert tm.css_variables["primary"] == "#ffffff"
        assert tm.css_variables["cursor-color"] == "#aabbcc"
        assert original == before

    def test_component_var_defaults_preserved_without_skin(self) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        for key, val in COMPONENT_VAR_DEFAULTS.items():
            # val may be a plain string or a VarSpec object; extract .default if needed
            expected = val.default if hasattr(val, "default") else val
            assert tm.css_variables[key] == expected, (
                f"{key}: expected {expected!r}, got {tm.css_variables[key]!r}"
            )

    def test_component_vars_override_defaults(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {
            "component_vars": {"cursor-color": "#FF0000"},
        })
        app = _mock_app()
        tm = ThemeManager(app)
        tm.load(p)
        assert tm.css_variables["cursor-color"] == "#FF0000"
        # Other defaults still intact
        assert tm.css_variables["cursor-selection-bg"] == COMPONENT_VAR_DEFAULTS["cursor-selection-bg"]

    def test_fallback_chain_first_wins(self, tmp_path: Path) -> None:
        """The first valid skin path must win so a later fallback cannot override the user's choice."""
        good = _json(tmp_path, {"accent": "#aaaaaa"})
        bad = tmp_path / "missing.json"
        app = _mock_app()
        tm = ThemeManager(app)
        with patch.object(tm, "_load_path", wraps=tm._load_path) as spy:
            assert tm.load([good, bad]) is True
        assert tm.css_variables["primary"] == "#aaaaaa"
        spy.assert_called_once_with(good)

    def test_fallback_chain_second_wins(self, tmp_path: Path) -> None:
        """A missing first path must fall through to the next valid skin."""
        bad = tmp_path / "missing.json"
        good = _json(tmp_path, {"accent": "#bbbbbb"})
        app = _mock_app()
        tm = ThemeManager(app)
        assert tm.load([bad, good]) is True
        assert tm.css_variables["primary"] == "#bbbbbb"

    def test_fallback_chain_all_fail(self, tmp_path: Path) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        assert tm.load([tmp_path / "a.json", tmp_path / "b.json"]) is False

    def test_apply_calls_refresh_css(self) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        tm.apply()
        app.refresh_css.assert_called_once()

    def test_apply_swallows_refresh_error(self) -> None:
        app = _mock_app()
        app.refresh_css.side_effect = RuntimeError("boom")
        tm = ThemeManager(app)
        tm.apply()  # must not raise

    def test_list_skins_returns_names(self) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        with patch(
            "hermes_cli.skin_engine.list_skins",
            return_value=[
                {"name": "default", "description": "", "source": "builtin"},
                {"name": "aurora", "description": "", "source": "user"},
            ],
        ):
            assert tm.list_skins() == ["default", "aurora"]

    def test_named_skin_load_updates_theme_state(self, tmp_path: Path) -> None:
        # Named skins resolve to DESIGN.md only (YAML skins were removed).
        skin_path = tmp_path / "DESIGN.md"
        skin_path.write_text(
            "---\n"
            "name: aurora\n"
            "description: test skin\n"
            "colors:\n"
            '  foreground: "#cdd6f4"\n'
            '  background: "#1e1e2e"\n'
            '  accent: "#123456"\n'
            "x-hermes:\n"
            "  component-vars:\n"
            '    cursor-color: "#abcdef"\n'
            "---\n",
            encoding="utf-8",
        )
        app = _mock_app()
        tm = ThemeManager(app)

        with patch(
            "hermes_cli.skin_engine.set_active_skin",
            return_value=MagicMock(component_vars={"cursor-color": "#111111"}),
        ) as mock_set_active_skin, patch(
            "hermes_cli.skin_engine._resolve_skin_path",
            return_value=skin_path,
        ):
            assert tm.load_skin("aurora") is True

        mock_set_active_skin.assert_called_once_with("aurora")
        app.refresh_css.assert_called_once()
        assert tm.css_variables["primary"] == "#123456"
        assert tm.css_variables["cursor-color"] == "#abcdef"
        assert tm._source_path == skin_path


# ---------------------------------------------------------------------------
# ThemeManager — hot reload
# ---------------------------------------------------------------------------

class TestThemeManagerHotReload:
    def test_no_reload_without_source(self) -> None:
        app = _mock_app()
        tm = ThemeManager(app)
        assert tm.check_for_changes() is False

    def test_no_reload_when_mtime_unchanged(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"accent": "#aaa"})
        app = _mock_app()
        tm = ThemeManager(app)
        tm.load(p)
        app.refresh_css.reset_mock()
        assert tm.check_for_changes() is False
        app.refresh_css.assert_not_called()

    def test_reload_when_mtime_increases(self, tmp_path: Path) -> None:
        """An edited skin file must reload once its real mtime advances, so users see edits."""
        p = _json(tmp_path, {"accent": "#aaaaaa"})
        app = _mock_app()
        tm = ThemeManager(app)
        assert tm.load(p) is True
        assert tm.css_variables["primary"] == "#aaaaaa"
        app.refresh_css.reset_mock()

        recorded_ns = p.stat().st_mtime_ns
        p.write_text(json.dumps({"accent": "#bbbbbb"}), encoding="utf-8")
        new_ns = recorded_ns + 1_000_000_000
        os.utime(p, ns=(new_ns, new_ns))

        assert tm.check_for_changes() is True
        app.refresh_css.assert_called_once()
        assert tm.css_variables["primary"] == "#bbbbbb"

    def test_reload_missing_file_returns_false(self, tmp_path: Path) -> None:
        p = _json(tmp_path, {"accent": "#aaa"})
        app = _mock_app()
        tm = ThemeManager(app)
        tm.load(p)
        # Simulate file deletion
        tm._source_mtime = 0.0
        p.unlink()
        assert tm.check_for_changes() is False

    def test_background_watcher_reloads_off_thread(self, tmp_path: Path) -> None:
        """Disk reads must stay off the UI thread; CSS apply must run on it."""
        import hermes_cli.tui.theme_manager as tm_mod

        main_id = threading.get_ident()
        p = _json(tmp_path, {"accent": "#aaaaaa"})
        app = _mock_app()
        calls: queue.Queue = queue.Queue()
        app.call_from_thread = lambda fn, *args, **kw: calls.put((fn, args, kw))
        refresh_threads: list[int] = []
        app.refresh_css.side_effect = lambda *a, **k: refresh_threads.append(threading.get_ident())
        read_threads: list[int] = []
        real_load = tm_mod.load_skin_full

        def _recording_load(path):
            read_threads.append(threading.get_ident())
            return real_load(path)

        tm = ThemeManager(app)
        assert tm.load(p) is True
        assert tm.css_variables["primary"] == "#aaaaaa"
        app.refresh_css.reset_mock()
        refresh_threads.clear()
        read_threads.clear()

        recorded_ns = p.stat().st_mtime_ns
        p.write_text(json.dumps({"accent": "#bbbbbb"}), encoding="utf-8")
        new_ns = recorded_ns + 1_000_000_000
        os.utime(p, ns=(new_ns, new_ns))

        with patch.object(tm_mod, "load_skin_full", _recording_load):
            tm.start_hot_reload(0.1)
            try:
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline and not app.refresh_css.called:
                    try:
                        fn, args, kw = calls.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    fn(*args, **kw)  # drain on the test's main thread
            finally:
                tm.stop_hot_reload()

        assert tm.css_variables["primary"] == "#bbbbbb"
        assert app.refresh_css.called
        assert read_threads and all(t != main_id for t in read_threads)
        assert refresh_threads and all(t == main_id for t in refresh_threads)


# ---------------------------------------------------------------------------
# HermesApp integration — ThemeManager wired into get_css_variables
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_app_get_css_variables_includes_component_defaults(tmp_path: Path) -> None:
    """ThemeManager defaults flow through to HermesApp.get_css_variables()."""
    from hermes_cli.tui.app import HermesApp

    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        css_vars = app.get_css_variables()
        for key in COMPONENT_VAR_DEFAULTS:
            assert key in css_vars, f"Missing component var: {key}"


@pytest.mark.asyncio
async def test_app_apply_skin_path_uses_theme_manager(tmp_path: Path) -> None:
    """apply_skin(Path) routes through ThemeManager and respects component_vars."""
    from hermes_cli.tui.app import HermesApp

    p = _json(tmp_path, {
        "accent": "#7C3AED",
        "component_vars": {"cursor-color": "#FFD700"},
    })

    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.theming.apply_skin(p)
        await pilot.pause()
        css_vars = app.get_css_variables()
        assert css_vars["primary"] == "#7C3AED"
        assert css_vars["cursor-color"] == "#FFD700"


@pytest.mark.asyncio
async def test_app_apply_skin_dict_preserves_component_defaults(tmp_path: Path) -> None:
    """apply_skin(dict) keeps COMPONENT_VAR_DEFAULTS for un-overridden keys."""
    from hermes_cli.tui.app import HermesApp

    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.theming.apply_skin({"primary": "#ff0000"})
        await pilot.pause()
        css_vars = app.get_css_variables()
        assert css_vars["cursor-color"] == COMPONENT_VAR_DEFAULTS["cursor-color"]


# ---------------------------------------------------------------------------
# V8 — accent-interactive in COMPONENT_VAR_DEFAULTS
# ---------------------------------------------------------------------------

def test_accent_interactive_in_component_var_defaults() -> None:
    """COMPONENT_VAR_DEFAULTS must contain 'accent-interactive' = '#00bcd4'."""
    assert "accent-interactive" in COMPONENT_VAR_DEFAULTS, (
        "'accent-interactive' missing from COMPONENT_VAR_DEFAULTS"
    )
    assert COMPONENT_VAR_DEFAULTS["accent-interactive"] == "#00bcd4", (
        f"accent-interactive is {COMPONENT_VAR_DEFAULTS['accent-interactive']!r}, expected '#00bcd4'"
    )


# ---------------------------------------------------------------------------
# Phase 1 — Pane layout CSS variables
# ---------------------------------------------------------------------------

_PANE_VARS = ["pane-border", "pane-border-focused", "pane-title-fg", "pane-divider"]


def test_pane_component_vars_in_defaults() -> None:
    """All 4 pane-* keys must be present in COMPONENT_VAR_DEFAULTS."""
    for key in _PANE_VARS:
        assert key in COMPONENT_VAR_DEFAULTS, (
            f"'{key}' missing from COMPONENT_VAR_DEFAULTS"
        )


def test_matrix_skin_has_pane_vars(tmp_path: Path) -> None:
    """hermes_cli/skins/matrix/DESIGN.md must expose all 4 pane-* component_vars."""
    from hermes_cli.skin_engine import load_skin
    skin = load_skin("matrix")
    for key in _PANE_VARS:
        assert key in skin.component_vars, f"'{key}' missing from matrix skin component_vars"


def test_pane_vars_declared_in_tcss() -> None:
    """hermes.tcss must declare TCSS-consumed $pane-* CSS variables.

    pane-border and pane-border-focused are referenced in TCSS rules and
    must be declared.  pane-title-fg and pane-divider are Python-only vars
    (consumed via css.get() / COMPONENT_VAR_DEFAULTS); their TCSS declarations
    were deleted by S-7 (Spec 25-hygiene-iii) since no TCSS rule consumes them.
    """
    tcss_path = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    assert tcss_path.exists(), f"hermes.tcss not found at {tcss_path}"
    content = tcss_path.read_text()
    # Only TCSS-rule-consuming vars require a $var: declaration in hermes.tcss
    for var in ["$pane-border", "$pane-border-focused"]:
        assert var in content, f"'{var}' not declared in hermes.tcss"
    # Python-only vars must NOT have a buried TCSS declaration (S-7 contract)
    for var in ["$pane-title-fg", "$pane-divider"]:
        assert var not in content, (
            f"'{var}' is a Python-only component var; its TCSS $var: declaration "
            f"was deleted by S-7 and must not be reintroduced. "
            f"If it now has a TCSS rule consumer, add it to the TCSS-rule list above."
        )


def test_all_bundled_skins_have_pane_vars() -> None:
    """All bundled skins must contain all 4 pane-* component_vars."""
    import yaml
    skins_dir = Path(__file__).parent.parent.parent / "skins"
    for skin_file in skins_dir.glob("*.yaml"):
        data = yaml.safe_load(skin_file.read_text())
        comp = data.get("component_vars", {})
        for key in _PANE_VARS:
            assert key in comp, (
                f"'{key}' missing from {skin_file.name} component_vars"
            )


# ---------------------------------------------------------------------------
# SKN6-1: ThemeManager.load() must call apply() on every success path
# ---------------------------------------------------------------------------

class TestSKN61LoadCallsApply:
    """SKN6-1: load() must push the skin to the app via apply() on success."""

    def test_skn6_1_load_calls_apply_on_success(self, tmp_path: Path) -> None:
        """load() must call apply() after a successful skin load."""
        p = _json(tmp_path, {"accent": "#7C3AED"})
        app = _mock_app()
        tm = ThemeManager(app)
        apply_calls = []
        original_apply = tm.apply
        tm.apply = lambda: (apply_calls.append(1), original_apply())  # type: ignore[method-assign]
        result = tm.load(p)
        assert result is True
        assert len(apply_calls) == 1, (
            "SKN6-1: load() must call apply() exactly once on the success path"
        )

    def test_skn6_1_apply_not_called_on_failure(self, tmp_path: Path) -> None:
        """load() must NOT call apply() if all paths fail."""
        missing = tmp_path / "no_such_file.json"
        app = _mock_app()
        tm = ThemeManager(app)
        apply_calls = []
        tm.apply = lambda: apply_calls.append(1)  # type: ignore[method-assign]
        result = tm.load(missing)
        assert result is False
        assert len(apply_calls) == 0, (
            "SKN6-1: load() must not call apply() when all paths fail"
        )
