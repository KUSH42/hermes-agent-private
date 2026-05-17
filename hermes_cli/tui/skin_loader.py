"""Skin loader — JSON/YAML → Textual CSS variable dict.  # il-glyph-exempt: pre-DSR literal

Translates user-authored semantic skin keys (``fg``, ``bg``, ``accent``, …)
into the Textual CSS variable names that ``HermesApp.get_css_variables``
merges at render time.  Also passes through glass keys (``glass-tint``,
``glass-border``, ``glass-edge``) and raw ``vars`` blocks for users who want
direct control over Textual internals.

PyYAML is a declared dependency but is lazy-imported so JSON-only users never
pay the import cost.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)

# SKN2-17: canonical hex RE now lives in skin_loader (leaf module) and is imported
# by theme_manager to avoid duplication.  Matches #RRGGBB (7) and #RRGGBBAA (9) only;
# 3-char shorthand intentionally not accepted here (pipeline doesn't support it).
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
# CSS keyword or var() values are also valid (pass through without warning).
_CSS_VALUE_RE = re.compile(r"^(var\(|[a-z])", re.IGNORECASE)


def _warn_if_not_hex(key: str, value: str) -> None:
    """Emit a warning log when *value* looks like an intended hex colour but is malformed.

    Only checks values that start with '#'; other syntaxes (CSS vars, keywords) pass through.
    """
    if value.startswith("#") and not _HEX_RE.match(value):
        _log.warning(
            "skin_loader: key %r has malformed hex colour %r — "
            "expected #RRGGBB or #RRGGBBAA; value will propagate as-is",
            key, value,
        )


_SEMANTIC_MAP: dict[str, tuple[str, ...]] = {
    "fg":         ("foreground", "text"),
    "bg":         ("background", "surface", "panel"),
    "accent":     ("primary", "accent"),
    # SKN2-10: accent-dim intentionally fans to primary-darken-3 only.
    # To drive additional *-dim tokens, set them explicitly in the skin's `vars:` block.
    "accent-dim": ("primary-darken-3",),
    "success":    ("success",),
    "warning":    ("warning",),
    "error":      ("error",),
    "muted":      ("text-muted",),
    "border":     ("panel-lighten-1",),
    "selection":  ("boost",),
}

_GLASS_KEYS = {"glass-tint", "glass-border", "glass-edge"}


class SkinError(ValueError):
    """Raised when a skin file cannot be parsed or has an invalid structure."""


def load_skin_full(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Like ``load_skin()`` but also returns the ``component_vars`` dict.

    Returns
    -------
    tuple of (css_vars, component_vars) where:

    * ``css_vars``        — Textual CSS variable overrides (same as load_skin)
    * ``component_vars``  — raw dict from the ``component_vars`` key in the
                            skin file; empty dict if absent.  Callers
                            (``ThemeManager``) apply their own defaults on top.

    DESIGN.md inputs delegate to ``hermes_cli.skin_engine.load_design_md_payload``
    (parent DM-C). Legacy YAML/JSON keep the in-module parser below.
    """
    if path.name == "DESIGN.md":
        from hermes_cli.skin_engine import load_design_md_payload
        return load_design_md_payload(path).to_loader_tuple()
    data = _read_structured(path)
    if not isinstance(data, dict):
        raise SkinError(f"{path}: top level must be a mapping")

    # Extract component_vars before CSS var processing
    raw_component = data.get("component_vars", {})
    if not isinstance(raw_component, dict):
        raise SkinError(f"{path}: 'component_vars' must be a mapping")
    component_vars = {str(k): str(v) for k, v in raw_component.items()}

    out: dict[str, str] = {}

    # Pass 1 — raw vars win on conflict
    raw = data.get("vars", {})
    if not isinstance(raw, dict):
        raise SkinError(f"{path}: 'vars' must be a mapping")
    for k, v in raw.items():
        sv = str(v)
        _warn_if_not_hex(str(k), sv)  # SLO-1
        out[str(k)] = sv

    # Pass 2 — semantic keys fan out; component_vars key is intentionally skipped.
    # SK-M4: sort keys so collisions resolve the same way across runs regardless
    # of YAML/dict order. If two semantic keys map to the same target with
    # different values, log a warning so the conflict is observable.
    _target_writers: dict[str, tuple[str, str]] = {}
    for semantic in sorted(data.keys()):
        value = data[semantic]
        if semantic in ("vars", "component_vars") or not isinstance(value, str):
            continue
        _warn_if_not_hex(semantic, value)  # SLO-1
        for target in _SEMANTIC_MAP.get(semantic, ()):
            prior = _target_writers.get(target)
            if prior is not None and prior[1] != value:
                _log.warning(
                    "skin_loader: semantic collision on target %r — %r=%s wins; %r=%s ignored",
                    target, prior[0], prior[1], semantic, value,
                )
                continue
            out.setdefault(target, value)
            _target_writers[target] = (semantic, value)
        if semantic in _GLASS_KEYS:
            out.setdefault(semantic, value)

    # SKN-7: deprecation alias — remap old typo to canonical name
    if "drawille-canvas-color" in out and "drawbraille-canvas-color" not in out:
        _log.warning(
            "skin_loader: 'drawille-canvas-color' is deprecated; use 'drawbraille-canvas-color'"
        )
        out["drawbraille-canvas-color"] = out.pop("drawille-canvas-color")

    return out, component_vars


def load_skin(path: Path) -> dict[str, str]:
    """Load a JSON or YAML skin file and return a Textual CSS variable dict.

    Semantic keys fan out to all their Textual targets.  Raw ``vars`` take
    precedence (they are applied in pass 1 and ``setdefault`` is used for
    semantic expansion in pass 2).  Glass keys pass through unchanged.
    """
    data = _read_structured(path)
    if not isinstance(data, dict):
        raise SkinError(f"{path}: top level must be a mapping")

    out: dict[str, str] = {}

    # Pass 1 — raw vars win on conflict; user opt-out of semantic mapping.
    raw = data.get("vars", {})
    if not isinstance(raw, dict):
        raise SkinError(f"{path}: 'vars' must be a mapping")
    for k, v in raw.items():
        sv = str(v)
        _warn_if_not_hex(str(k), sv)  # SLO-1
        out[str(k)] = sv

    # Pass 2 — semantic keys fan out to all their Textual targets.
    for semantic, value in data.items():
        if semantic == "vars" or not isinstance(value, str):
            continue
        _warn_if_not_hex(semantic, value)  # SLO-1
        for target in _SEMANTIC_MAP.get(semantic, ()):
            out.setdefault(target, value)
        if semantic in _GLASS_KEYS:
            out.setdefault(semantic, value)

    # SKN-7: deprecation alias
    if "drawille-canvas-color" in out and "drawbraille-canvas-color" not in out:
        _log.warning(
            "skin_loader: 'drawille-canvas-color' is deprecated; use 'drawbraille-canvas-color'"
        )
        out["drawbraille-canvas-color"] = out.pop("drawille-canvas-color")

    return out


def _read_structured(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yml", ".yaml"):
        import yaml  # lazy — keeps JSON-only callers off the PyYAML import cost
        return yaml.safe_load(text)
    return json.loads(text)
