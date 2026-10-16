"""Stream-effect config reader — extracted from widgets/__init__.py (ARC2-8)."""
from __future__ import annotations

import logging
from collections.abc import Mapping

from hermes_cli.stream_effects import STREAM_EFFECT_SCHEMA, normalize_stream_effect_config

_log = logging.getLogger(__name__)


def _stream_effect_cfg() -> dict:
    """Read stream-effect config from hermes config.yaml + active skin."""
    try:
        from hermes_cli.config import read_raw_config
        raw = read_raw_config()
    except Exception:
        _log.warning("_stream_effect_cfg: failed to read config; using defaults", exc_info=True)
        raw = {}
    terminal_cfg = raw.get("terminal", {}) if isinstance(raw, dict) else {}
    se_cfg = terminal_cfg.get("stream_effect", {}) if isinstance(terminal_cfg, dict) else {}
    public_keys = ("enabled", *STREAM_EFFECT_SCHEMA)
    if isinstance(se_cfg, str):
        merged_se_cfg = {"enabled": se_cfg}
    elif isinstance(se_cfg, Mapping):
        merged_se_cfg = {key: se_cfg[key] for key in public_keys if key in se_cfg}
    else:
        merged_se_cfg = {}
    # Skin overrides — resolve skin name from config to a real file path
    skin_path = None
    try:
        from hermes_cli.skin_engine import _resolve_skin_path
        display_cfg = raw.get("display", {}) if isinstance(raw, dict) else {}
        skin_name = display_cfg.get("skin") if isinstance(display_cfg, dict) else None
        if skin_name:
            resolved = _resolve_skin_path(str(skin_name))
            if resolved is not None:
                skin_path = resolved
    except Exception:
        _log.warning("_stream_effect_cfg: failed to resolve skin; keeping config", exc_info=True)
    if skin_path:
        try:
            import yaml
            with open(skin_path, encoding="utf-8") as fh:  # allow-sync-io: skin init, one-shot at startup
                if skin_path.name == "DESIGN.md":
                    from hermes_cli.skin_engine import _parse_frontmatter
                    skin = _parse_frontmatter(fh.read(), str(skin_path))
                else:
                    skin = yaml.safe_load(fh) or {}
            extensions = skin.get("x-hermes", {})
            se_skin = (
                extensions.get("stream_effect", skin.get("stream_effect"))
                if isinstance(extensions, Mapping) else skin.get("stream_effect")
            )
            if isinstance(se_skin, str):
                merged_se_cfg["enabled"] = se_skin
            elif isinstance(se_skin, Mapping):
                merged_se_cfg.update({key: se_skin[key] for key in public_keys if key in se_skin})
        except Exception:
            _log.warning("_stream_effect_cfg: failed to load skin from %r", skin_path, exc_info=True)
    return normalize_stream_effect_config(merged_se_cfg)


__all__ = ["_stream_effect_cfg"]
