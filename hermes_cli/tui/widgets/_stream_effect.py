"""Stream-effect config reader — extracted from widgets/__init__.py (ARC2-8)."""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


def _stream_effect_cfg() -> dict:
    """Read stream-effect config from hermes config.yaml + active skin."""
    try:
        from hermes_cli.config import read_raw_config
        raw = read_raw_config()
    except Exception:  # il-ex-1-exempt: swallow
        # config dict read failed; use empty defaults
        raw = {}
    terminal_cfg = raw.get("terminal", {}) if isinstance(raw, dict) else {}
    se_cfg = terminal_cfg.get("stream_effect", {}) if isinstance(terminal_cfg, dict) else {}
    if isinstance(se_cfg, str):
        effect_name = se_cfg
        se_cfg = {}
    else:
        effect_name = se_cfg.get("enabled", "none") if isinstance(se_cfg, dict) else "none"
    # Skin overrides — read from display.skin path in config, then theme_manager
    skin_path = None
    try:
        display_cfg = raw.get("display", {}) if isinstance(raw, dict) else {}
        skin_path = display_cfg.get("skin") if isinstance(display_cfg, dict) else None
    except Exception:  # il-ex-1-exempt: swallow
        # config dict access failed (raw.get("display") / display_cfg.get("skin")); skip silently
        pass
    if not skin_path:
        try:
            from hermes_cli.tui.theme_manager import _active_skin_path
            skin_path = _active_skin_path()
        except Exception:  # il-ex-1-exempt: swallow
            # CSS variable lookup unavailable; use default value
            pass
    skin_se_cfg: dict = {}
    if skin_path:
        try:
            import yaml
            with open(skin_path) as fh:  # allow-sync-io: skin init, one-shot at startup
                skin = yaml.safe_load(fh) or {}
            se_skin = skin.get("stream_effect")
            if isinstance(se_skin, str):
                effect_name = se_skin
            elif isinstance(se_skin, dict):
                effect_name = se_skin.get("enabled", effect_name)
                skin_se_cfg = {k: v for k, v in se_skin.items() if k != "enabled"}
        except Exception:  # il-ex-1-exempt: swallow
            # YAML parse or file-open failed (yaml.safe_load / open(skin_path)); skip gracefully
            _log.warning("_stream_effect_cfg: failed to load skin from %r", skin_path, exc_info=True)
            pass
    merged_se_cfg = {**se_cfg, **skin_se_cfg} if isinstance(se_cfg, dict) else skin_se_cfg
    result: dict = {
        "stream_effect": effect_name,
        "stream_effect_length": int(merged_se_cfg.get("length", 16)),
        "stream_effect_settle_frames": int(merged_se_cfg.get("settle_frames", 6)),
        "stream_effect_scramble_frames": int(merged_se_cfg.get("scramble_frames", 14)),
    }
    if "cascade_ticks" in merged_se_cfg:
        result["stream_effect_cascade_ticks"] = int(merged_se_cfg["cascade_ticks"])
    return result


__all__ = ["_stream_effect_cfg"]
