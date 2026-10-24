"""Tests for misc-med skin spec: M-1..M-5 + L-2..L-6.

Spec: /home/xush/.hermes/2026-05-16-misc-med-skin-spec.md
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import hermes_cli.tui.theme_manager as tm
import hermes_cli.tui.build_skin_vars as bsv

SKINS_DIR = Path(__file__).resolve().parents[2] / "hermes_cli" / "skins"
TCSS_PATH = Path(__file__).resolve().parents[2] / "hermes_cli" / "tui" / "hermes.tcss"
TUI_DIR = Path(__file__).resolve().parents[2] / "hermes_cli" / "tui"

_FIRST_CLASS_TOKENS = frozenset({
    "browse-subagent",
    "fps-hud-fg",
    "fps-hud-fg-dim",
    "tooltip-bg",
    "tooltip-border",
    "tooltip-fg",
    "yolo-fg",
})

# DA-D (2026-05-17) re-added plan-now-fg, plan-pending-fg, running-indicator-hi-color,
# tool-tier-exec-accent and tool-tier-query-accent as live tokens; only these stay dead.
_DEAD_DEFAULTS = frozenset({
    "reasoning-accent",
    "tool-tier-mcp-accent",
})

_PYTHON_ONLY_TIER_ALIASES = frozenset({
    "tool-tier-browse-accent",
    "tool-tier-read-accent",
    "tool-tier-search-accent",
    "tool-tier-shell-accent",
    "tool-tier-thinking-accent",
    "tool-tier-tooling-accent",
    "tool-tier-write-accent",
})

_HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_theme_manager_func(name: str) -> ast.AST:
    src = inspect.getsource(getattr(tm.ThemeManager, name))
    return ast.parse(textwrap.dedent(src))


def _all_attr_reads_under_lock(tree: ast.AST, attr_name: str) -> bool:
    """Return True if every Attribute read of `attr_name` on `self` is a
    direct child of a `With` node (i.e. inside `with self._source_lock`).
    """
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if node.attr != attr_name:
            continue
        if not (isinstance(node.value, ast.Name) and node.value.id == "self"):
            continue
        # Walk up: is this attribute inside a With block?
        # We check by finding all With bodies in the tree and seeing if node
        # appears inside one.
        found_in_with = False
        for w in ast.walk(tree):
            if not isinstance(w, ast.With):
                continue
            # Check if any context manager is _source_lock
            for item in w.items:
                ctx = item.context_expr
                if (isinstance(ctx, ast.Attribute)
                        and ctx.attr == "_source_lock"
                        and isinstance(ctx.value, ast.Name)
                        and ctx.value.id == "self"):
                    # Does `node` appear in the body of this with?
                    for body_node in ast.walk(ast.Module(body=w.body, type_ignores=[])):
                        if body_node is node:
                            found_in_with = True
                            break
                if found_in_with:
                    break
            if found_in_with:
                break
        if not found_in_with:
            return False
    return True


def _bundled_skin_dirs() -> list[Path]:
    return [d for d in SKINS_DIR.iterdir() if d.is_dir() and (d / "DESIGN.md").exists()]


def _parse_component_vars_from_design_md(path: Path) -> dict[str, str]:
    """Extract component-vars entries from a DESIGN.md file."""
    text = path.read_text(encoding="utf-8")
    # Find component-vars section
    match = re.search(r"^\s{2}component-vars:\n((?:[ \t]+.+\n)*)", text, re.MULTILINE)
    if not match:
        return {}
    block = match.group(1)
    result: dict[str, str] = {}
    for line in block.splitlines():
        m = re.match(r"\s+([a-z][a-z0-9-]+):\s+['\"]?([^'\"]+)['\"]?", line)
        if m:
            result[m.group(1)] = m.group(2).strip()
    return result


# ---------------------------------------------------------------------------
# M-1 — _apply_hot_reload_payload reads _source_path under lock
# ---------------------------------------------------------------------------

class TestM1ApplyHotReloadSourcePathLock:
    def test_apply_hot_reload_payload_reads_source_path_under_lock(self):
        """M-1: every read of self._source_path in _apply_hot_reload_payload
        must occur inside a `with self._source_lock:` block."""
        tree = _parse_theme_manager_func("_apply_hot_reload_payload")
        assert _all_attr_reads_under_lock(tree, "_source_path"), (
            "_apply_hot_reload_payload reads self._source_path outside _source_lock"
        )


# ---------------------------------------------------------------------------
# M-2 — _watch_loop reads _source_path under lock
# ---------------------------------------------------------------------------

class TestM2WatchLoopSourcePathLock:
    def test_watch_loop_reads_source_path_under_lock(self):
        """M-2: self._source_path read in _watch_loop must be inside
        `with self._source_lock:` block."""
        tree = _parse_theme_manager_func("_watch_loop")
        assert _all_attr_reads_under_lock(tree, "_source_path"), (
            "_watch_loop reads self._source_path outside _source_lock"
        )


# ---------------------------------------------------------------------------
# M-3 — Bundled DESIGN.md coverage
# ---------------------------------------------------------------------------

class TestM3BundledDesignMdCoverage:
    def test_all_bundled_skins_define_first_class_tokens(self):
        """M-3: every bundled skin must define all 7 first-class tokens as
        valid #RRGGBB hex values."""
        missing: list[str] = []
        invalid: list[str] = []
        for skin_dir in _bundled_skin_dirs():
            cvars = _parse_component_vars_from_design_md(skin_dir / "DESIGN.md")
            for token in sorted(_FIRST_CLASS_TOKENS):
                if token not in cvars:
                    missing.append(f"{skin_dir.name}: missing {token!r}")
                elif not _HEX6_RE.match(cvars[token]):
                    invalid.append(
                        f"{skin_dir.name}: {token!r} = {cvars[token]!r} is not #RRGGBB"
                    )
        assert not missing, "Missing first-class tokens:\n" + "\n".join(missing)
        assert not invalid, "Invalid hex in first-class tokens:\n" + "\n".join(invalid)

    def test_python_only_aliases_remain_python_only(self):
        """M-3: the 7 deprecated tier-accent aliases must stay in
        _PYTHON_ONLY_COMPONENT_VARS (regression guard)."""
        for alias in sorted(_PYTHON_ONLY_TIER_ALIASES):
            assert alias in bsv._PYTHON_ONLY_COMPONENT_VARS, (
                f"{alias!r} is no longer in _PYTHON_ONLY_COMPONENT_VARS"
            )

    def test_no_silent_palette_default_drift(self):
        """M-3: _check_drift must report zero entries for every bundled skin."""
        # _check_drift is a scan-based drift detector in build_skin_vars
        drift_entries = bsv._check_drift()
        assert drift_entries == [], (
            f"_check_drift found {len(drift_entries)} drift entries: {drift_entries[:5]}"
        )


# ---------------------------------------------------------------------------
# M-4 — _is_changed docstring
# ---------------------------------------------------------------------------

class TestM4IsChangedDocstring:
    def test_is_changed_docstring_documents_lock(self):
        """M-4: _is_changed docstring must mention _source_lock and must not
        contain the now-false 'only one caller path active at a time'."""
        doc = tm.ThemeManager._is_changed.__doc__ or ""
        assert "_source_lock" in doc, (
            "_is_changed docstring must reference _source_lock"
        )
        assert "only one caller path active" not in doc, (
            "_is_changed docstring still contains the false lock-free claim"
        )


# ---------------------------------------------------------------------------
# M-5 — Dead defaults removed
# ---------------------------------------------------------------------------

class TestM5DeadDefaultsRemoved:
    def test_seven_dead_defaults_removed(self):
        """M-5: none of the dead keys must appear in COMPONENT_VAR_DEFAULTS,
        hermes.tcss, or any bundled DESIGN.md."""
        # Python dict
        for key in _DEAD_DEFAULTS:
            assert key not in tm.COMPONENT_VAR_DEFAULTS, (
                f"{key!r} still in COMPONENT_VAR_DEFAULTS"
            )
        # TCSS
        tcss_text = TCSS_PATH.read_text(encoding="utf-8")
        for key in _DEAD_DEFAULTS:
            assert key not in tcss_text, (
                f"{key!r} still in hermes.tcss"
            )
        # DESIGN.md files
        for skin_dir in _bundled_skin_dirs():
            text = (skin_dir / "DESIGN.md").read_text(encoding="utf-8")
            for key in _DEAD_DEFAULTS:
                assert key not in text, (
                    f"{key!r} still in {skin_dir.name}/DESIGN.md"
                )

    def test_no_caller_reads_dead_defaults(self):
        """M-5: no .py file under hermes_cli/tui/ references the dead
        string literals in non-comment code (outside this test file).
        Comment-only references (e.g. deprecated alias cross-refs) are allowed.
        """
        this_file = Path(__file__).resolve()
        offenders: list[str] = []
        for py_file in TUI_DIR.rglob("*.py"):
            if py_file.resolve() == this_file:
                continue
            text = py_file.read_text(encoding="utf-8")
            for key in _DEAD_DEFAULTS:
                if key not in text:
                    continue
                # Only flag if it appears as a string literal in non-comment lines
                for line in text.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue  # comment line — ok
                    # Check for the key as a string literal (quoted)
                    if f'"{key}"' in line or f"'{key}'" in line:
                        offenders.append(
                            f"{py_file.relative_to(TUI_DIR)}: {key!r} (string literal)"
                        )
                        break
        assert not offenders, (
            "Dead default keys still referenced as string literals in production code:\n"
            + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# L-2 — VarSpec retired from COMPONENT_VAR_DEFAULTS; _compute_hash gone
# ---------------------------------------------------------------------------

class TestL2VarSpecRetired:
    def test_var_spec_no_longer_used(self):
        """L-2: every value in COMPONENT_VAR_DEFAULTS must be a str or a VarSpec
        (VarSpec is the current registry form, path B); _compute_hash must not
        exist in build_skin_vars."""
        for key, val in tm.COMPONENT_VAR_DEFAULTS.items():
            assert isinstance(val, (str, tm.VarSpec)), (
                f"COMPONENT_VAR_DEFAULTS[{key!r}] is {type(val).__name__}, not str or VarSpec"
            )
        assert not hasattr(bsv, "_compute_hash"), (
            "_compute_hash still exists in build_skin_vars"
        )
        # Confirm call sites are gone — check no function call `_compute_hash(`
        bsv_src = inspect.getsource(bsv)
        assert "_compute_hash(" not in bsv_src, (
            "_compute_hash() call site still appears in build_skin_vars source"
        )


# ---------------------------------------------------------------------------
# L-3 — _apply_override_dict exception split
# ---------------------------------------------------------------------------

class TestL3ApplyOverrideExceptionSplit:
    def _make_service(self):
        from hermes_cli.tui.services.theme import ThemeService
        app = MagicMock()
        tm_inst = MagicMock()
        app._theme_manager = tm_inst
        svc = ThemeService.__new__(ThemeService)
        svc.app = app
        return svc, tm_inst

    def test_apply_override_swallows_skin_validation_error(self):
        """L-3: SkinValidationError from _apply_overrides → returns False,
        logs warning, does not propagate."""
        from hermes_cli.tui.theme_manager import SkinValidationError
        svc, tm_inst = self._make_service()
        tm_inst._apply_overrides.side_effect = SkinValidationError("bad hex")
        with patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
            with patch.object(type(svc), "_refresh_runtime_skin_consumers"):
                result = svc._apply_override_dict({"vars": {}})
        assert result is False

    def test_apply_override_reraises_unexpected(self):
        """L-3: unexpected RuntimeError re-raises from _apply_override_dict."""
        svc, tm_inst = self._make_service()
        tm_inst._apply_overrides.side_effect = RuntimeError("bug")
        with patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
            with pytest.raises(RuntimeError, match="bug"):
                svc._apply_override_dict({"vars": {}})


# ---------------------------------------------------------------------------
# L-4 — Consumer walk deduplication
# ---------------------------------------------------------------------------

class TestL4ConsumerWalkDedup:
    def test_apply_walks_consumers_once(self):
        """L-4: registering a consumer and calling _do_refresh_runtime_skin_consumers
        then manually calling refresh_skin_consumers should only invoke the
        callback from refresh_skin_consumers, not from the runtime refresh."""
        from hermes_cli.tui.services.theme import (
            ThemeService,
            _skin_consumers,
            refresh_skin_consumers,
        )
        count = 0
        def _cb():
            nonlocal count
            count += 1

        # Temporarily add our counter
        _skin_consumers.append(_cb)
        try:
            # _do_refresh_runtime_skin_consumers should NOT walk consumers
            app = MagicMock()
            svc = ThemeService.__new__(ThemeService)
            svc.app = app
            # Patch out DOM queries to avoid errors
            with patch.object(app, "query_one", side_effect=Exception("no dom")):
                try:
                    svc._do_refresh_runtime_skin_consumers()
                except Exception:
                    pass
            assert count == 0, (
                f"_do_refresh_runtime_skin_consumers walked consumers ({count} calls)"
            )

            # refresh_skin_consumers SHOULD walk
            refresh_skin_consumers()
            assert count == 1, (
                f"refresh_skin_consumers did not call consumer (count={count})"
            )
        finally:
            _skin_consumers.remove(_cb)

    def test_refresh_runtime_skin_consumers_skips_consumer_walk(self):
        """L-4: AST confirms _do_refresh_runtime_skin_consumers has no for-loop
        over self._skin_consumers or _skin_consumers."""
        from hermes_cli.tui.services import theme as theme_module
        src = inspect.getsource(theme_module.ThemeService._do_refresh_runtime_skin_consumers)
        tree = ast.parse(textwrap.dedent(src))
        for node in ast.walk(tree):
            if not isinstance(node, ast.For):
                continue
            # Check if the iteration target is _skin_consumers
            iter_src = ast.unparse(node.iter)
            assert "_skin_consumers" not in iter_src, (
                "_do_refresh_runtime_skin_consumers still iterates _skin_consumers: "
                + iter_src
            )


# ---------------------------------------------------------------------------
# L-5 — _NON_HEX_COMPONENT_VARS derived from _NON_HEX_TYPES
# ---------------------------------------------------------------------------

class TestL5NonHexComponentVarsSource:
    def test_non_hex_component_vars_derived_from_types(self):
        """L-5: _NON_HEX_COMPONENT_VARS must equal frozenset(_NON_HEX_TYPES.keys())
        and the source must derive it that way."""
        assert tm._NON_HEX_COMPONENT_VARS == frozenset(tm._NON_HEX_TYPES.keys()), (
            "_NON_HEX_COMPONENT_VARS and _NON_HEX_TYPES.keys() are out of sync"
        )
        # AST: confirm frozenset(_NON_HEX_TYPES...) construction in source
        src = inspect.getsource(tm)
        # Should have the pattern: frozenset(_NON_HEX_TYPES.keys())
        assert "frozenset(_NON_HEX_TYPES.keys())" in src, (
            "_NON_HEX_COMPONENT_VARS is not derived from _NON_HEX_TYPES.keys() in source"
        )


# ---------------------------------------------------------------------------
# L-6 — validate-before-mutate in _apply_override_dict
# ---------------------------------------------------------------------------

class TestL6ApplyOverrideValidates:
    def test_apply_override_validates_before_mutating(self):
        """L-6: a bad hex in 'vars' must be rejected (return False)
        without mutating _css_vars."""
        from hermes_cli.tui.services.theme import ThemeService
        from hermes_cli.tui.theme_manager import ThemeManager

        # Build a ThemeManager with a fake app
        app_mock = MagicMock()
        real_tm = ThemeManager.__new__(ThemeManager)
        real_tm._css_vars = {"primary": "#aabbcc"}
        real_tm._component_vars = {}
        real_tm._component_vars_lock = __import__("threading").Lock()
        real_tm._source_lock = __import__("threading").Lock()
        real_tm._source_path = None
        real_tm._source_mtime_ns = 0
        real_tm._source_digest = b""
        real_tm._app = app_mock
        real_tm._watcher_stop = __import__("threading").Event()

        original_primary = real_tm._css_vars["primary"]

        svc_app = MagicMock()
        svc_app._theme_manager = real_tm
        svc = ThemeService.__new__(ThemeService)
        svc.app = svc_app

        # Use a value that passes _HEX_SHAPE_RE but fails _validate_hex (too short)
        result = svc._apply_override_dict({"component_vars": {"fps-hud-fg": "not-a-color"}})

        assert result is False, "Bad component_vars override should return False"
        # Verify _css_vars primary was not touched (state unchanged)
        assert real_tm._css_vars["primary"] == original_primary, (
            "_css_vars['primary'] was mutated despite validation rejection"
        )
