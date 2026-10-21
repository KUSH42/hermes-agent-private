"""Disk cache for slow banner data inputs: unavailable_toolsets, mcp_status, skills_by_category.

Cache key: SHA-1[:12] of (format_ver, sys.executable, install_path).
Stored as JSON with a unix-epoch timestamp; TTL = 24 h.
Atomic write via .tmp + rename.  GC deletes orphaned .tmp files older than TTL.

Usage:
    _cached = load_banner_data()
    if _cached is not None:
        # use _cached["unavailable_toolsets"], ["mcp_status"], ["skills_by_category"]
    else:
        # run live calls
    schedule_refresh()  # kicks daemon thread off critical path
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

_log = logging.getLogger(__name__)

_FORMAT_VER = 1
_DEFAULT_TTL = 24 * 60 * 60  # seconds


def _mtime_fingerprint() -> str:
    """Return a short hash representing mtime of skills dirs + SKILL.md files + MCP config.

    BDC-1: the 24h TTL alone won't catch skills installed / MCP configs edited
    between hermes restarts.  We record mtimes at save time and compare at load
    time; a mismatch forces an immediate refresh.

    PRF-2: also walk one level of subdirs in each skills root, collecting per-SKILL.md
    mtimes so that in-place SKILL.md edits (which don't change the dir mtime) are detected.
    """
    import hashlib as _hashlib
    parts: list[str] = []
    try:
        from hermes_constants import get_hermes_home
        hermes_home = get_hermes_home()
        claude_home = Path.home() / ".claude"
        for skills_root in (hermes_home / "skills", claude_home / "skills"):
            if not skills_root.is_dir():
                continue
            parts.append(str(skills_root.stat().st_mtime_ns))
            for subdir in skills_root.iterdir():
                if not subdir.is_dir():
                    continue
                skill_md = subdir / "SKILL.md"
                if skill_md.is_file():
                    parts.append(f"{subdir.name}:{skill_md.stat().st_mtime_ns}")
        mcp_cfg = hermes_home / "config.yaml"
        if mcp_cfg.is_file():
            parts.append(str(mcp_cfg.stat().st_mtime_ns))
    except Exception:
        _log.debug("_mtime_fingerprint: failed to stat paths", exc_info=True)
    if not parts:
        return "0" * 8
    blob = "\x00".join(parts)
    return _hashlib.sha1(blob.encode()).hexdigest()[:8]

_refresh_started = threading.Event()
# THR2-18: stop event lets the daemon thread abort between phases (e.g. on app exit)
_refresh_stop = threading.Event()

from hermes_cli.tui.env import is_truthy_env


def is_cache_disabled() -> bool:
    return is_truthy_env("HERMES_NO_CACHE")


def banner_data_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    d = base / "hermes" / "banner_data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def banner_data_cache_key() -> str:
    install_path = str(Path(__file__).resolve().parent)
    blob = "\x00".join([str(_FORMAT_VER), sys.executable, install_path])
    return hashlib.sha1(blob.encode()).hexdigest()[:12]


def load_banner_data() -> dict | None:
    if is_cache_disabled():
        return None
    try:
        p = banner_data_cache_dir() / f"{banner_data_cache_key()}.json"
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("_v") != _FORMAT_VER:
            return None
        ts = data.get("_ts", 0)
        if time.time() - ts > _DEFAULT_TTL:
            return None
        # BDC-1: invalidate if skills dir / MCP config mtime changed since save.
        if data.get("_mtime_sig") != _mtime_fingerprint():
            _log.debug("banner data cache: mtime fingerprint mismatch — treating as stale")
            return None
        return data
    except Exception:
        _log.debug("banner data cache load failed", exc_info=True)
        return None


def save_banner_data(
    unavailable_toolsets: list,
    mcp_status: list | None,
    skills_by_category: dict,
) -> None:
    if is_cache_disabled():
        return
    try:
        cache_dir = banner_data_cache_dir()
        key = banner_data_cache_key()
        tmp = cache_dir / f"{key}.tmp"
        final = cache_dir / f"{key}.json"
        payload = {
            "_v": _FORMAT_VER,
            "_ts": time.time(),
            "_mtime_sig": _mtime_fingerprint(),  # BDC-1: mtime invalidation
            "unavailable_toolsets": unavailable_toolsets,
            "skills_by_category": skills_by_category,
        }
        if mcp_status is not None:
            payload["mcp_status"] = mcp_status
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(final)
    except Exception:
        _log.debug("banner data cache save failed", exc_info=True)


def gc_banner_data_cache() -> None:
    """Delete .tmp orphans and expired .json entries older than TTL.

    SKN2-21: adds a *.json expiry walk so stale cache entries don't accumulate
    across sessions indefinitely.
    """
    try:
        cutoff = time.time() - _DEFAULT_TTL
        # Existing *.tmp cleanup (orphaned by killed process):
        for p in banner_data_cache_dir().glob("*.tmp"):
            try:
                if p.stat().st_mtime < cutoff:
                    p.unlink(missing_ok=True)
            except Exception:
                _log.debug("gc_banner_data_cache: failed to remove %s", p, exc_info=True)
        # *.json expiry pass: read _ts from JSON payload, delete if past TTL.
        for p in banner_data_cache_dir().glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if time.time() - data.get("_ts", 0) > _DEFAULT_TTL:
                    p.unlink(missing_ok=True)
            except Exception:
                _log.debug("gc_banner_data_cache: failed to process %s", p, exc_info=True)
    except Exception:
        _log.debug("gc_banner_data_cache failed", exc_info=True)


def _do_refresh(skip_mcp_status=False) -> None:
    _completed = False
    try:
        try:
            from model_tools import check_tool_availability
            _, unavailable_toolsets = check_tool_availability(quiet=True)
        except Exception:
            _log.exception("_do_refresh: check_tool_availability failed")
            unavailable_toolsets = []
        # THR2-18: check stop event between phases so app exit aborts early
        if _refresh_stop.is_set():
            return
        try:
            from tools.mcp_tool import get_mcp_status
            mcp_status = None if skip_mcp_status else get_mcp_status()
        except Exception:
            # EH-OK: MCP status is cosmetic; cache write continues with empty list
            _log.debug("_do_refresh: get_mcp_status failed", exc_info=True)
            mcp_status = []
        if _refresh_stop.is_set():
            return
        try:
            from hermes_cli.banner import get_available_skills
            skills_by_category = get_available_skills()
        except Exception:
            _log.exception("_do_refresh: get_available_skills failed")
            skills_by_category = {}
        if _refresh_stop.is_set():
            return
        save_banner_data(unavailable_toolsets, mcp_status, skills_by_category)
        gc_banner_data_cache()
        _completed = True
    except Exception:
        _log.exception("_do_refresh: unexpected crash")
    finally:
        if not _completed:
            _refresh_started.clear()  # allow retry


def schedule_refresh(skip_mcp_status=False) -> None:
    """Start a daemon thread to refresh the banner data cache.

    Idempotent within a process: second call is a no-op.
    """
    if is_cache_disabled() or _refresh_started.is_set():
        return
    _refresh_started.set()
    t = threading.Thread(
        target=_do_refresh,
        args=(True,) if skip_mcp_status else (),
        daemon=True,
        name="hermes-banner-data-refresh",
    )
    t.start()


def reset_refresh_flag() -> None:
    """Allow schedule_refresh to re-fire after a manual cache wipe.

    Clears the _refresh_started Event so the next call to schedule_refresh
    will spawn a new daemon thread.
    """
    _refresh_started.clear()


def stop_refresh() -> None:
    """THR2-18: signal the daemon thread to abort between phases.

    Safe to call multiple times (idempotent). The thread checks _refresh_stop
    between the three slow I/O phases in _do_refresh.
    """
    _refresh_stop.set()
