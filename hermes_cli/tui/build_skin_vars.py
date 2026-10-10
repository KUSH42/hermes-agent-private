"""CSS variable single-source-of-truth scanner + generator.

Implements RX3 spec (/home/xush/.hermes/2026-04-22-tui-v2-RX3-css-var-single-source-spec.md).
RX3 CLI drift gate retired 2026-05-12; use _check_drift() in build_skin_vars as the single drift gate.

Entry points:
    python -m hermes_cli.tui.build_skin_vars           # regenerate blocks
    python -m hermes_cli.tui.build_skin_vars --fill-skin <path>
    python -m hermes_cli.tui.build_skin_vars --matrix  # audit report
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path
from typing import Iterable

from hermes_cli.tui.theme_manager import _NON_HEX_COMPONENT_VARS, VarSpec

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_REPO = Path(__file__).resolve().parents[2]
TCSS_PATH = _REPO / "hermes_cli" / "tui" / "hermes.tcss"
SKIN_ENGINE_PATH = _REPO / "hermes_cli" / "skin_engine.py"
SKINS_DIR = _REPO / "hermes_cli" / "skins"
TUI_DIR = _REPO / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# VarSpec — re-exported from theme_manager (single definition, S-5)
# ---------------------------------------------------------------------------

# VarSpec is imported from theme_manager above; re-export so callers that
# import from build_skin_vars continue to work without change.

def _default_of(x: "str | VarSpec") -> str:
    """Unwrap a COMPONENT_VAR_DEFAULTS value to its hex default."""
    return x if isinstance(x, str) else x.default


# ---------------------------------------------------------------------------
# Textual built-in allowlist
# ---------------------------------------------------------------------------

# Hand-enumerated fallback used when App().get_css_variables() is unavailable
# (e.g. import-time error paths). Kept as a machine-generated snapshot of
# Textual 8.2.3 so the lint tool still works in degraded environments.
TEXTUAL_BUILTIN_VARS_FALLBACK: frozenset[str] = frozenset({
    # Base palette (each has -lighten-1/2/3, -darken-1/2/3, -muted variants)
    "accent", "background", "boost", "error", "foreground", "panel",
    "primary", "secondary", "success", "surface", "warning",
    # Text auto-contrast
    "text", "text-accent", "text-disabled", "text-error", "text-muted",
    "text-primary", "text-secondary", "text-success", "text-warning",
    # Scrollbar
    "scrollbar", "scrollbar-active", "scrollbar-background",
    "scrollbar-background-active", "scrollbar-background-hover",
    "scrollbar-corner-color", "scrollbar-hover",
    # Block cursor
    "block-cursor-background", "block-cursor-blurred-background",
    "block-cursor-blurred-foreground", "block-cursor-blurred-text-style",
    "block-cursor-foreground", "block-cursor-text-style",
    # Input / selection
    "input-cursor-background", "input-cursor-foreground",
    "input-cursor-text-style", "input-selection-background",
    # Link
    "link-background", "link-background-hover", "link-color",
    "link-color-hover", "link-style", "link-style-hover",
    # Footer / misc
    "footer-background", "footer-description-background",
    "footer-description-foreground", "footer-foreground",
    "footer-item-background", "footer-key-background", "footer-key-foreground",
    "border", "border-blurred",
})


def _get_textual_builtins() -> frozenset[str]:
    """Introspect Textual built-in CSS variables at call time.

    Raises AssertionError if Textual major/minor doesn't match the pinned
    version — forces the maintainer to audit the allowlist on upgrade.
    Falls back to TEXTUAL_BUILTIN_VARS_FALLBACK on any error.
    """
    try:
        import textual
        ver = textual.__version__
        assert ver.startswith("8."), (
            f"TEXTUAL_BUILTIN_VARS was pinned for Textual 8.x; "
            f"installed {ver}. Audit build_skin_vars.TEXTUAL_BUILTIN_VARS_FALLBACK "
            f"and bump the pin."
        )
        # SK-L1: fallback snapshot was taken at 8.2.3; warn if installed minor
        # drifts so a maintainer audits the fallback list rather than silently
        # diverging.
        import logging as _logging
        _PINNED_FALLBACK_VER = "8.2.3"
        if ver != _PINNED_FALLBACK_VER:
            _logging.getLogger(__name__).warning(
                "TEXTUAL_BUILTIN_VARS_FALLBACK snapshot is pinned to %s; "
                "installed Textual is %s. Audit the fallback list when convenient.",
                _PINNED_FALLBACK_VER, ver,
            )
        from textual.app import App

        class _Probe(App):  # type: ignore[misc]
            pass

        return frozenset(_Probe().get_css_variables().keys())
    except AssertionError:
        raise
    except Exception:  # il-ex-1-exempt: Textual unavailable or introspection failed — use static fallback list
        return TEXTUAL_BUILTIN_VARS_FALLBACK


TEXTUAL_BUILTIN_VARS: frozenset[str] = _get_textual_builtins()


# ---------------------------------------------------------------------------
# Scanners
# ---------------------------------------------------------------------------

_VAR_REF_RE = re.compile(r"\$([a-z][a-z0-9-]*)")
_VAR_DECL_RE = re.compile(r"^\s*\$([a-z][a-z0-9-]*)\s*:\s*([^;]+);", re.MULTILINE)
_TCSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_DEFAULT_CSS_RE = re.compile(
    r'DEFAULT_CSS\s*(?::\s*[^\n=]+)?=\s*(?:r?["\']{3})(.+?)["\']{3}',
    re.DOTALL,
)


def scan_tcss_references(path: Path = TCSS_PATH) -> set[str]:
    """All $var-name tokens in selectors/rules (excluding declaration LHS and comments)."""
    text = path.read_text(encoding="utf-8")
    # Strip TCSS comments first — they often mention `$var` generically
    text = _TCSS_COMMENT_RE.sub("", text)
    # Strip declaration LHS so we only count *references*
    stripped = _VAR_DECL_RE.sub("", text)
    return set(_VAR_REF_RE.findall(stripped))


def scan_tcss_declarations(path: Path = TCSS_PATH) -> dict[str, str]:
    """All `$name: value;` declarations in hermes.tcss."""
    text = path.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for name, val in _VAR_DECL_RE.findall(text):
        out[name] = val.strip()
    return out


def scan_default_css_references(tui_dir: Path = TUI_DIR) -> dict[str, set[Path]]:
    """All $var-name tokens inside DEFAULT_CSS triple-string blocks.

    Returns {var_name: {source_paths_where_referenced}}.
    """
    refs: dict[str, set[Path]] = {}
    for py in tui_dir.rglob("*.py"):
        try:
            text = py.read_text(encoding="utf-8")
        except OSError:  # il-ex-1-exempt: swallow
            continue
        if "DEFAULT_CSS" not in text:
            continue
        for block in _DEFAULT_CSS_RE.findall(text):
            for name in _VAR_REF_RE.findall(block):
                refs.setdefault(name, set()).add(py)
    return refs


def scan_skin_keys(skin_path: Path) -> set[str]:
    """Keys under `component_vars:` (legacy YAML) or `x-hermes.component-vars`
    (DESIGN.md) in a bundled/user skin file. DM-F2.
    """
    try:
        import yaml  # type: ignore
    except ImportError:  # il-ex-1-exempt: swallow
        return set()
    try:
        text = skin_path.read_text(encoding="utf-8")
    except OSError:  # il-ex-1-exempt: swallow
        return set()

    # DESIGN.md: parse YAML front matter
    if skin_path.name == "DESIGN.md":
        from hermes_cli.skin_engine import _parse_frontmatter, SkinError as _SE
        try:
            data = _parse_frontmatter(text, str(skin_path))
        except _SE:
            # Malformed → propagate via empty so resolver/test can detect
            raise
        x_hermes = data.get("x-hermes", {}) if isinstance(data, dict) else {}
        cv = x_hermes.get("component-vars", {}) if isinstance(x_hermes, dict) else {}
        if not isinstance(cv, dict):
            return set()
        return {str(k) for k in cv.keys()}

    # Legacy YAML
    try:
        data = yaml.safe_load(text) or {}
    except Exception:  # il-ex-1-exempt: YAML parse error in skin file — treat as having no component_vars keys
        return set()
    cv = data.get("component_vars", {}) if isinstance(data, dict) else {}
    if not isinstance(cv, dict):
        return set()
    return {str(k) for k in cv.keys()}


def _resolve_bundled_skin_file(skins_dir: Path, name: str) -> Path | None:
    """DM-B precedence resolver shared by scanner + runtime.

    Returns <skins_dir>/<name>/DESIGN.md when present, else <skins_dir>/<name>.yaml.
    """
    dm = skins_dir / name / "DESIGN.md"
    if dm.is_file():
        return dm
    yaml_path = skins_dir / f"{name}.yaml"
    if yaml_path.is_file():
        return yaml_path
    return None


def scan_bundled_skins(skins_dir: Path = SKINS_DIR) -> dict[str, set[str]]:
    """{skin_name: {component_var_keys}} for each bundled skin.

    Uses the DM-B resolver (_resolve_bundled_skin_file) so DESIGN.md wins over
    the legacy YAML when both exist.
    """
    out: dict[str, set[str]] = {}
    if not skins_dir.exists():
        return out
    # Names: union of <stem>.yaml and <name>/DESIGN.md directories.
    names: set[str] = set()
    for yf in skins_dir.glob("*.yaml"):
        names.add(yf.stem)
    for sub in skins_dir.iterdir():
        if sub.is_dir() and (sub / "DESIGN.md").is_file():
            names.add(sub.name)
    for name in sorted(names):
        path = _resolve_bundled_skin_file(skins_dir, name)
        if path is None:
            continue
        out[name] = scan_skin_keys(path)
    return out


def scan_docstring_keys(path: Path = SKIN_ENGINE_PATH) -> set[str]:
    """Keys listed in the `component_vars:` section of skin_engine.py docstring."""
    text = path.read_text(encoding="utf-8")
    # Scoped search — find the `component_vars:` marker inside docstring context
    # and collect 2-space-indented `<name>:` lines until a non-indented line.
    out: set[str] = set()
    idx = text.find("component_vars:")
    if idx < 0:
        return out
    # Walk forward line-by-line
    remainder = text[idx:].splitlines()
    for line in remainder[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # A key line inside docstring: `  name:   "#hex"   # comment`
        m = re.match(r"\s{2,}([a-z][a-z0-9-]+)\s*:\s*", line)
        if m:
            out.add(m.group(1))
            continue
        # Any line not matching the pattern breaks the block
        if not line.startswith(" "):
            break
    return out


# ---------------------------------------------------------------------------
# Matrix / audit
# ---------------------------------------------------------------------------


def build_matrix(defaults: dict[str, "str | VarSpec"]) -> list[dict]:
    """Build an audit matrix row per unique name."""
    tcss_refs = scan_tcss_references()
    tcss_decls = scan_tcss_declarations()
    default_css_refs = scan_default_css_references()
    docstring = scan_docstring_keys()
    skins = scan_bundled_skins()

    all_names: set[str] = set()
    all_names.update(tcss_refs)
    all_names.update(tcss_decls.keys())
    all_names.update(default_css_refs.keys())
    all_names.update(defaults.keys())
    all_names.update(docstring)
    for keys in skins.values():
        all_names.update(keys)

    rows: list[dict] = []
    for name in sorted(all_names):
        referenced = name in tcss_refs or name in default_css_refs
        is_builtin = name in TEXTUAL_BUILTIN_VARS
        row = {
            "name": name,
            "referenced": referenced,
            "in_tcss_decl": name in tcss_decls,
            "in_py_default": name in defaults,
            "in_docstring": name in docstring,
            "builtin": is_builtin,
        }
        for skin_name, keys in skins.items():
            row[f"skin_{skin_name}"] = name in keys
        rows.append(row)
    return rows


def print_matrix(rows: list[dict]) -> None:
    """Print the audit matrix as a readable report."""
    skins = sorted({k[len("skin_"):] for r in rows for k in r if k.startswith("skin_")})
    header = ["name", "ref", "tcss", "py", "doc", "builtin"] + skins
    widths = [max(len(h), 3) for h in header]
    for r in rows:
        widths[0] = max(widths[0], len(r["name"]))
    fmt = "  ".join("{:<%d}" % w for w in widths)
    print(fmt.format(*header))
    print(fmt.format(*("-" * w for w in widths)))
    drift_count = 0
    for r in rows:
        vals = [
            r["name"],
            "✓" if r["referenced"] else "—",  # il-glyph-exempt: pre-DSR literal
            "✓" if r["in_tcss_decl"] else "—",  # il-glyph-exempt: pre-DSR literal
            "✓" if r["in_py_default"] else "—",  # il-glyph-exempt: pre-DSR literal
            "✓" if r["in_docstring"] else "—",  # il-glyph-exempt: pre-DSR literal
            "B" if r["builtin"] else "—",
        ]
        for s in skins:
            vals.append("✓" if r.get(f"skin_{s}", False) else "—")  # il-glyph-exempt: pre-DSR literal
        print(fmt.format(*vals))
        if _row_has_drift(r, skins):
            drift_count += 1
    print()
    print(f"drift rows: {drift_count}/{len(rows)}")


def _row_has_drift(row: dict, skins: list[str]) -> bool:
    if row["builtin"]:
        return False
    if not row["in_py_default"]:
        return row["referenced"] or any(row.get(f"skin_{s}") for s in skins)
    # In py default: expect tcss decl, docstring, every bundled skin
    if not row["in_tcss_decl"]:
        return True
    if not row["in_docstring"]:
        return True
    for s in skins:
        if not row.get(f"skin_{s}"):
            return True
    return False


# ---------------------------------------------------------------------------
# Generator — TCSS block
# ---------------------------------------------------------------------------

_TCSS_BEGIN = "/* ====== GENERATED: component-vars BEGIN (do not edit; see COMPONENT_VAR_DEFAULTS) ====== */"
_TCSS_END = "/* ====== GENERATED: component-vars END ==================================================== */"
_TCSS_BLOCK_RE = re.compile(
    re.escape(_TCSS_BEGIN) + r"(.+?)" + re.escape(_TCSS_END),
    re.DOTALL,
)

_DOC_BEGIN = "# BEGIN:generated-component-vars  (do not edit; run build_skin_vars)"
_DOC_END = "# END:generated-component-vars"
_DOC_BLOCK_RE = re.compile(
    re.escape(_DOC_BEGIN) + r"(.+?)" + re.escape(_DOC_END),
    re.DOTALL,
)


def _as_specs(defaults: dict[str, "str | VarSpec"]) -> dict[str, VarSpec]:
    """Coerce str entries to VarSpec during migration."""
    out: dict[str, VarSpec] = {}
    for name, v in defaults.items():
        if isinstance(v, VarSpec):
            out[name] = v
        else:
            out[name] = VarSpec(default=v, description="", category="misc")
    return out



_HEX_HASH_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
_FORBIDDEN_GENERATOR_KEYS: frozenset[str] = frozenset({"syntax-theme", "syntax-scheme"})
# Non-color vars that are skipped silently in the TCSS hex-only generator.
# Keep this aligned with theme_manager's validation allowlist so DESIGN.md
# export doesn't regress when new non-hex runtime knobs are added.
_SKIP_GENERATOR_KEYS: frozenset[str] = _NON_HEX_COMPONENT_VARS - _FORBIDDEN_GENERATOR_KEYS


class GeneratorError(ValueError):
    """Raised when DESIGN.md TCSS generator inputs are invalid."""


def render_design_md_tcss_block(defaults: dict[str, "str | VarSpec"]) -> str:
    """DM-F1 generator: emit ``$name: #hex;`` declarations only.

    - Right-hand side must be a literal hex value; no ``$``, no ``{`` refs.
    - Insertion order preserved (DM-F decision, not alphabetical).
    - syntax-theme / syntax-scheme are rejected (DM-F3): they live in
      x-hermes runtime config, not in TCSS.
    """
    lines = [_TCSS_BEGIN, "/* DESIGN.md generator (DM-F1): literal hex only */"]
    for name, raw in defaults.items():
        value = _default_of(raw)
        if name in _FORBIDDEN_GENERATOR_KEYS:
            raise GeneratorError(
                f"{name}: syntax-theme/syntax-scheme are non-hex string config; "
                f"do not add to COMPONENT_VAR_DEFAULTS (DM-F3)"
            )
        if name in _SKIP_GENERATOR_KEYS:
            continue
        if "$" in value or "{" in value:
            raise GeneratorError(
                f"{name}: TCSS declaration RHS must be a literal hex, got {value!r}"
            )
        if not _HEX_HASH_RE.match(value):
            raise GeneratorError(
                f"{name}: non-hex default {value!r} cannot become a TCSS declaration"
            )
        lines.append(f"${name}: {value};")
    lines.append(_TCSS_END)
    return "\n".join(lines) + "\n"


def render_tcss_block(defaults: dict[str, "str | VarSpec"]) -> str:
    """Render the TCSS generated block content (between markers, inclusive).

    L-2: _compute_hash removed; _check_drift() is the authoritative drift gate.
    """
    specs = _as_specs(defaults)
    by_cat: dict[str, list[tuple[str, VarSpec]]] = {}
    for name in sorted(specs):
        by_cat.setdefault(specs[name].category, []).append((name, specs[name]))

    lines = [_TCSS_BEGIN]
    for cat in sorted(by_cat):
        lines.append(f"/* category: {cat} */")
        for name, s in by_cat[cat]:
            comment = f"  /* {s.description} */" if s.description else ""
            lines.append(f"${name}: {s.default};{comment}")
    lines.append(_TCSS_END)
    return "\n".join(lines) + "\n"


def render_docstring_block(defaults: dict[str, "str | VarSpec"]) -> str:
    """Render the skin_engine.py docstring component_vars block.

    L-2: _compute_hash removed; hash comment omitted.
    """
    specs = _as_specs(defaults)
    lines = [_DOC_BEGIN, "component_vars:"]
    by_cat: dict[str, list[tuple[str, VarSpec]]] = {}
    for name in sorted(specs):
        by_cat.setdefault(specs[name].category, []).append((name, specs[name]))
    for cat in sorted(by_cat):
        lines.append(f"  # category: {cat}")
        for name, s in by_cat[cat]:
            suffix = f"   # {s.description}" if s.description else ""
            lines.append(f'  {name}: "{s.default}"{suffix}')
    lines.append(_DOC_END)
    return "\n".join(lines) + "\n"


def write_tcss(defaults: dict[str, "str | VarSpec"], path: Path = TCSS_PATH) -> bool:
    """Replace generated block in hermes.tcss. Returns True if file changed."""
    text = path.read_text(encoding="utf-8")
    new_block = render_tcss_block(defaults)
    if _TCSS_BLOCK_RE.search(text):
        new_text = _TCSS_BLOCK_RE.sub(lambda _m: new_block.rstrip("\n"), text)
    else:
        # Append at end of file (first-run install); developer will move the
        # block to its intended location inside hermes.tcss on review.
        sep = "" if text.endswith("\n") else "\n"
        new_text = text + sep + "\n" + new_block
    if new_text == text:
        return False
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return True


def write_docstring(defaults: dict[str, "str | VarSpec"], path: Path = SKIN_ENGINE_PATH) -> bool:
    text = path.read_text(encoding="utf-8")
    new_block = render_docstring_block(defaults)
    if _DOC_BLOCK_RE.search(text):
        new_text = _DOC_BLOCK_RE.sub(lambda _m: new_block.rstrip("\n"), text)
    else:
        # Not installed yet — append at end of module docstring section.
        # Developer manually splices on first install.
        return False
    if new_text == text:
        return False
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return True


# ---------------------------------------------------------------------------
# --fill-skin
# ---------------------------------------------------------------------------


def fill_skin(skin_path: Path, defaults: dict[str, "str | VarSpec"]) -> int:
    """Add missing component_vars keys to a skin YAML. Returns count added."""
    import yaml  # type: ignore
    text = skin_path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{skin_path}: top level not a mapping")
    cv = data.setdefault("component_vars", {})
    if not isinstance(cv, dict):
        raise ValueError(f"{skin_path}: component_vars not a mapping")
    added = 0
    for name in sorted(defaults):
        if name in cv:
            continue
        cv[name] = _default_of(defaults[name])
        added += 1
    if added == 0:
        return 0
    # Re-serialize preserving existing top-level keys where possible by
    # appending an auto-generated block at the end of component_vars.
    new_text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False)
    skin_path.write_text(new_text, encoding="utf-8", newline="\n")
    return added


# --- Exemption lists for _check_drift() ---
#
# _PYTHON_ONLY_COMPONENT_VARS  — in COMPONENT_VAR_DEFAULTS; consumed from Python;
#                                 no $var: declaration in hermes.tcss by design.
# _INVERSE_ALLOWLIST           — declared as $var: in hermes.tcss; no entry in
#                                 COMPONENT_VAR_DEFAULTS (layout integers, not colors).
# _NON_HEX_COMPONENT_VARS      — (in theme_manager.py) in COMPONENT_VAR_DEFAULTS;
#                                 value is not a hex color; exempt from hex validation.

# Keys in COMPONENT_VAR_DEFAULTS that have no TCSS $var: literal by design.
# These are injected at runtime via get_css_variables() from COMPONENT_VAR_DEFAULTS
# but the TCSS declaration is a no-op (SKIN-3 deletes the misleading decls).
_PYTHON_ONLY_COMPONENT_VARS: frozenset[str] = frozenset({
    "nameplate-idle-color",
    "nameplate-active-color",
    "nameplate-decrypt-color",  # S-4: Python css.get() only; buried TCSS decl deleted
    "accent-interactive",       # S-4: Python css.get() only; buried TCSS decl deleted
    "pane-title-fg",            # S-7: no TCSS rule consumer; $var: declaration deleted
    "pane-divider",             # S-7: no TCSS rule consumer; $var: declaration deleted
    "completion-empty-bg",      # consumed via Python css.get() only
    "user-echo-bullet-color",   # consumed via Python css.get() only
    "primary-darken-3",         # consumed via Python css.get() only (renderers.py)
    "tool-denied-fg",           # consumed via Python css.get() only (body_renderers/base.py)
    "slash-cmd-color",          # consumed via Python css.get() only (input_legend_bar.py)
    "spinner-shimmer-dim",      # deprecated alias of shimmer-dim; normalised in theme_manager
    # drawbraille-fg moved to hermes.tcss $var: block by DA-D; no longer Python-only
    # SKN2-6: deprecated tool-tier aliases removed from TCSS (SKN2-6), live in
    # COMPONENT_VAR_DEFAULTS only for backwards-compat runtime resolution
    "tool-tier-read-accent",
    "tool-tier-write-accent",
    "tool-tier-search-accent",
    "tool-tier-shell-accent",
    "tool-tier-browse-accent",
    "tool-tier-thinking-accent",
    "tool-tier-tooling-accent",
})

# TCSS $var declarations that intentionally have no Python default in
# COMPONENT_VAR_DEFAULTS (e.g. layout integers, not hex colours).
# sub-agent-connector is a $-ref (to $text-muted) resolved by Textual; SkinColors
# holds its hex fallback, so no COMPONENT_VAR_DEFAULTS entry exists.
_INVERSE_ALLOWLIST: frozenset[str] = frozenset({"body-indent", "sub-agent-connector"})

_BORDER_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,6}")


def _scan_hardcoded_border_hex(path: Path = TCSS_PATH) -> list[str]:
    """Return drift strings for any hardcoded hex literal on a border property line."""
    drifts: list[str] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not re.match(r"border[^:]*:", stripped):
            continue
        rhs = stripped.split(":", 1)[1]
        for m in _BORDER_HEX_RE.finditer(rhs):
            drifts.append(
                f"DRIFT: hardcoded hex {m.group(0)!r} in border declaration at {path.name}:{line_no}"
            )
    return drifts


def _scan_default_css_hex(tui_dir: Path = TUI_DIR) -> list[str]:
    """Return drift strings for hardcoded hex literals in DEFAULT_CSS triple-strings in .py files.

    Only reports bare hex literals (not $var references) on border property lines.
    """
    drifts: list[str] = []
    for py_file in sorted(tui_dir.rglob("*.py")):
        text = py_file.read_text(encoding="utf-8", errors="replace")
        for css_block_m in _DEFAULT_CSS_RE.finditer(text):
            css_block = css_block_m.group(1)
            # Count line offset to the start of the CSS block in the original file
            prefix = text[: css_block_m.start(1)]
            base_line = prefix.count("\n") + 1
            for rel_no, line in enumerate(css_block.splitlines(), 0):
                stripped = line.strip()
                if not re.match(r"border[^:]*:", stripped):
                    continue
                rhs = stripped.split(":", 1)[1]
                for m in _BORDER_HEX_RE.finditer(rhs):
                    abs_line = base_line + rel_no
                    rel = py_file.relative_to(tui_dir.parent.parent)
                    drifts.append(
                        f"DRIFT: hardcoded hex {m.group(0)!r} in DEFAULT_CSS border at "
                        f"{rel}:{abs_line}"
                    )
    return drifts


def _check_design_md_drift() -> list[str]:
    """SK-M3: Bundled DESIGN.md drift gate.

    Each key under `x-hermes.component-vars:` in a bundled skin DESIGN.md must
    exist in COMPONENT_VAR_DEFAULTS — otherwise the skin is silently overriding
    a typo'd or removed component var (the rule in
    feedback_skin_design_md_overrides_tcss.md becomes enforced rather than
    policy).

    Returns a list of drift descriptions, or [] if everything is in sync.
    """
    from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _defaults, _NON_HEX_COMPONENT_VARS as _non_hex
    drifts: list[str] = []
    # SKN2-Drift-Gate: union with _NON_HEX_COMPONENT_VARS so syntax-theme/syntax-scheme
    # (valid non-hex skin keys) don't get falsely flagged
    known = set(_defaults.keys()) | _non_hex
    bundled_root = Path(__file__).resolve().parent.parent / "skins"
    if not bundled_root.is_dir():
        return drifts
    for skin_dir in sorted(bundled_root.iterdir()):
        design = skin_dir / "DESIGN.md"
        if not design.is_file():
            continue
        keys = scan_skin_keys(design)
        unknown = sorted(keys - known)
        for k in unknown:
            drifts.append(
                f"DRIFT: bundled skin {skin_dir.name}/DESIGN.md sets component-var "
                f"{k!r} that has no entry in COMPONENT_VAR_DEFAULTS"
            )
    return drifts


_VAR_USAGE_RE = re.compile(r"\$([a-z][a-z0-9-]*)")


def _scan_tcss_var_usage_typos(path: Path = TCSS_PATH) -> list[str]:
    """Flag $var usages in property values that don't resolve to a known var name.

    Scans all non-declaration, non-comment lines in hermes.tcss for $name tokens
    used as property values. Each must appear in python_keys ∪ TEXTUAL_BUILTIN_VARS ∪
    _INVERSE_ALLOWLIST or be a var *declaration* (handled by the inverse pass).

    SKN2-19: catches typos like ``color: $some-typo-var;`` that silently fall
    back to the Textual default with no drift report.
    """
    from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _defaults
    known = set(_defaults.keys()) | TEXTUAL_BUILTIN_VARS | _INVERSE_ALLOWLIST
    decl_re = re.compile(r"^\s*\$[a-z][a-z0-9-]*\s*:")
    comment_re = re.compile(r"^\s*(/\*|//|\*)")
    drifts = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if decl_re.match(line):
            continue  # skip declaration lines — covered by forward/inverse passes
        if comment_re.match(line):
            continue  # skip comment lines to avoid false positives on $var in docs
        for name in _VAR_USAGE_RE.findall(line):
            if name not in known:
                drifts.append(
                    f"DRIFT: hermes.tcss:{line_no}: ${name} used in property value "
                    f"but not defined in COMPONENT_VAR_DEFAULTS or builtins"
                )
    return drifts


_SKIN_VARS_SECTION_KEYS: frozenset[str] = frozenset({
    "preview-syntax-theme",
    "syntax-theme",
    "syntax-scheme",
})

# Keys looked up via get_css_variables() that are intentionally NOT in
# COMPONENT_VAR_DEFAULTS or Textual built-ins — runtime-injected values
# passed through the CSS variable dict by non-skin machinery (e.g. grammar
# renderer tier_accents dict, Catppuccin's $base theme var, diff-marker colors
# injected by syntax highlighting). These are exempt from the SKV-4 gate.
_PYTHON_GATE_EXEMPT_KEYS: frozenset[str] = frozenset({
    "base",              # Catppuccin Textual theme var — not in hermes Textual build
    "tier_accents",      # Dict injected by _grammar.py; not a hex color var
    "addition-marker-fg",  # Diff syntax marker — injected by skin at runtime, not CVARS
    "deletion-marker-fg",  # Diff syntax marker — injected by skin at runtime, not CVARS
})


def _scan_python_skin_var_lookups(root: Path) -> list[str]:
    """AST-scan Python files for skin var lookups that aren't in COMPONENT_VAR_DEFAULTS.

    Finds string-literal keys in these call patterns across hermes_cli/tui/**/*.py
    (excluding response_flow.py):
      1. <expr>.get_css_variables().get("key", ...)
      2. COMPONENT_VAR_DEFAULTS["key"] or _CVARS["key"] direct subscript
      3. <local>.get("key", ...) where <local> was assigned from get_css_variables()

    Returns a list of error strings (empty = clean).

    SKV-4: widens the typo gate to Python skin-var lookups.
    """
    import ast
    from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _cvars

    known_cvars = set(_cvars.keys())
    allowed = known_cvars | TEXTUAL_BUILTIN_VARS | _SKIN_VARS_SECTION_KEYS | _PYTHON_GATE_EXEMPT_KEYS

    errors: list[str] = []

    # Walk all .py files under root, excluding response_flow.py
    for py_file in sorted(root.rglob("*.py")):
        if py_file.name == "response_flow.py":
            continue
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError:  # il-ex-1-exempt: unparseable files are skipped — not hermes code
            continue
        except OSError:  # il-ex-1-exempt: unreadable file — skip
            continue

        # Collect names assigned from get_css_variables() within each function
        # so we can resolve <local>.get("key", ...) calls.
        def _find_css_var_locals(func_node: ast.AST) -> set[str]:
            """Return names bound to get_css_variables() call results."""
            locals_set: set[str] = set()
            for node in ast.walk(func_node):
                if not isinstance(node, ast.Assign):
                    continue
                # match: <name> = <expr>.get_css_variables()
                val = node.value
                if (
                    isinstance(val, ast.Call)
                    and isinstance(val.func, ast.Attribute)
                    and val.func.attr == "get_css_variables"
                    and not val.args
                    and not val.keywords
                ):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name):
                            locals_set.add(tgt.id)
            return locals_set

        # Gather function-scope locals first (covers local css = self.app.get_css_variables())
        css_var_locals: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                css_var_locals |= _find_css_var_locals(node)

        try:
            rel = py_file.relative_to(root.parent.parent)
        except ValueError:  # il-ex-1-exempt: file outside repo root — use absolute path, safe fallback
            rel = py_file

        for node in ast.walk(tree):
            key: str | None = None

            # Pattern 1 & 2 (chained): <expr>.get_css_variables().get("key", ...)
            # Pattern 3: <local>.get("key", ...) where local is a css-var dict
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                arg_key = node.args[0].value
                callee = node.func.value
                # Check if callee is get_css_variables() or a local bound to it
                is_css_get = (
                    isinstance(callee, ast.Call)
                    and isinstance(callee.func, ast.Attribute)
                    and callee.func.attr == "get_css_variables"
                ) or (
                    isinstance(callee, ast.Name)
                    and callee.id in css_var_locals
                )
                if is_css_get:
                    key = arg_key

            # Pattern: COMPONENT_VAR_DEFAULTS["key"] or _CVARS["key"]
            elif (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id in ("COMPONENT_VAR_DEFAULTS", "_CVARS")
                and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)
            ):
                key = node.slice.value

            if key is not None and key not in allowed:
                line_no = getattr(node, "lineno", "?")
                errors.append(
                    f"{rel}:{line_no}: key {key!r} not in COMPONENT_VAR_DEFAULTS, "
                    f"Textual built-ins, or skin vars-section keys"
                )

    return errors


def _check_drift() -> list[str]:
    """Return a list of drift descriptions, or [] if everything is in sync.  # il-glyph-exempt: pre-DSR literal

    1. Python→TCSS: each hex key in COMPONENT_VAR_DEFAULTS must match its
       $var: literal in hermes.tcss.
    2. TCSS→Python (inverse): each $var: declaration in hermes.tcss must have
       a corresponding Python default (or be in _INVERSE_ALLOWLIST / builtins).
    3. Border scan: no hardcoded hex literals on border property lines.
    4. Bundled DESIGN.md: each component-var key exists in COMPONENT_VAR_DEFAULTS.
    5. TCSS var-usage typo scan: $var references in property values must be known.

    Used by the test suite to guard against edit-one-file-forget-the-other bugs.
    Does NOT require the GENERATED block marker to be present.
    """
    from hermes_cli.tui.theme_manager import (
        COMPONENT_VAR_DEFAULTS as _defaults,
        _NON_HEX_COMPONENT_VARS as _skip,
    )
    tcss_decls = scan_tcss_declarations()
    drifts: list[str] = []

    # --- forward pass: Python → TCSS ---
    for name, raw in _defaults.items():
        if name in _skip or name in _PYTHON_ONLY_COMPONENT_VARS:
            continue
        py_val = _default_of(raw).strip().lower()
        tcss_val = tcss_decls.get(name, "").strip().lower()
        if not tcss_val:
            drifts.append(f"DRIFT: {name!r} has no $var: declaration in hermes.tcss")
        elif tcss_val != py_val:
            drifts.append(
                f"DRIFT: {name!r} Python={py_val!r} vs TCSS={tcss_val!r}"
            )

    # --- inverse pass: TCSS → Python (SKIN-M4) ---
    tcss_var_names = set(tcss_decls.keys())
    python_keys = set(_defaults.keys())
    builtins = TEXTUAL_BUILTIN_VARS
    orphans = tcss_var_names - python_keys - builtins - _INVERSE_ALLOWLIST
    for name in sorted(orphans):
        drifts.append(
            f"DRIFT: ${name} declared in hermes.tcss but has no Python default in COMPONENT_VAR_DEFAULTS"
        )

    # --- border hex scan (SKIN-H2) ---
    drifts.extend(_scan_hardcoded_border_hex())

    # --- DEFAULT_CSS border hex scan (ILSKIN-1) ---
    drifts.extend(_scan_default_css_hex())

    # --- bundled DESIGN.md component-var drift (SK-M3) ---
    drifts.extend(_check_design_md_drift())

    # --- TCSS var-usage typo scan (SKN2-19) ---
    drifts.extend(_scan_tcss_var_usage_typos())

    return drifts


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="build_skin_vars", description=__doc__)
    ap.add_argument("--matrix", action="store_true", help="Print audit matrix")
    ap.add_argument("--fill-skin", metavar="PATH", help="Add missing keys to a skin YAML")
    args = ap.parse_args(argv)

    # Lazy import so this module is callable without the TUI stack available.
    from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS

    if args.matrix:
        rows = build_matrix(COMPONENT_VAR_DEFAULTS)
        print_matrix(rows)
        return 0

    if args.fill_skin:
        added = fill_skin(Path(args.fill_skin), COMPONENT_VAR_DEFAULTS)
        print(f"added {added} keys to {args.fill_skin}")
        return 0

    tcss_changed = write_tcss(COMPONENT_VAR_DEFAULTS)
    doc_changed = write_docstring(COMPONENT_VAR_DEFAULTS)
    print(f"hermes.tcss: {'updated' if tcss_changed else 'unchanged'}")
    print(f"skin_engine.py: {'updated' if doc_changed else 'unchanged (no block marker)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
