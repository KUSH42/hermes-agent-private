# Startup Optimization — Banner Geometry Cache

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** repeat-startup latency from `_build_startup_banner_template` placeholder scan
**Test file:** `tests/tui/test_startup_geo_cache.py`
**Estimated tests:** 18

---

## Summary

`_build_startup_banner_template()` calls `_render_startup_banner_text()` then
scans every rendered line to locate the hero placeholder. The scan position —
`hero_row`, `hero_col` — is entirely determined by:

- Output panel render width (`panel_w`)
- Active skin name (affects hero art width)
- Whether the logo prints (`term_width >= 95`, from `shutil.get_terminal_size()`)
- Whether the full logo or wordmark prints (`term_rows >= 20`)

None of these are session-specific. This spec adds a disk cache
(`~/.cache/hermes/banner_geo/`) storing the 4 position integers keyed by a hash
of those inputs. On repeat startups with the same layout, the scan loop is
skipped — `hero_row`/`hero_col` are loaded from cache and `_render_startup_banner_text`
is called once (as normal) but returns immediately after filling template lines
without needing to iterate over them.

TTE animation plays on every startup regardless of cache state.

The live banner content (session ID, CWD, git state, tool list) is still
rendered fresh every startup — only the 2 integers describing *where the hero
slot is* are cached.

---

## OPT3-H1 — Persist and load banner geometry

### Problem

`cli.py:4714–4737` (`_build_startup_banner_template`) scans every rendered line
for the placeholder on every startup:

```python
for row, line in enumerate(template_lines):
    idx = line.plain.find(placeholder_lines[0])
    if idx != -1:
        start_row = row
        start_col = idx
        break
```

The scan is O(N × W) where N ≈ banner line count and W ≈ terminal width. While
not catastrophic in isolation, it runs unconditionally even when geometry hasn't
changed.

### Fix

**New module `hermes_cli/tui/_banner_geo_cache.py`**:

```python
"""Disk cache for banner hero-slot geometry (hero_row/col/width/height).

Cache key: SHA-1[:12] of (format_ver, panel_width, skin_name,
           wide_layout flag, tall_layout flag).
Stored as a compact 4-integer JSON file; no gzip (tiny payload).
"""
from __future__ import annotations
import hashlib, json, logging, os
from pathlib import Path

_log = logging.getLogger(__name__)
_GEO_CACHE_FORMAT_VER = 1


def is_cache_disabled() -> bool:
    """Return True when HERMES_NO_CACHE env var is set to a truthy value."""
    return os.environ.get("HERMES_NO_CACHE", "") not in ("", "0")


def geo_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    d = base / "hermes" / "banner_geo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def geo_cache_key(
    panel_width: int,
    skin_name: str,
    wide_layout: bool,
    tall_layout: bool,
) -> str:
    """Compute a 12-hex-char cache key from layout inputs.

    wide_layout: term_width >= 95 (logo/wordmark prints)
    tall_layout: term_rows >= 20  (full logo, not wordmark)
    These must mirror the checks in hermes_cli/banner.py:891-892.
    """
    blob = "\x00".join([
        str(_GEO_CACHE_FORMAT_VER),
        str(panel_width),
        skin_name.strip().lower(),
        "1" if wide_layout else "0",
        "1" if tall_layout else "0",
    ])
    return hashlib.sha1(blob.encode()).hexdigest()[:12]


def load_geo(key: str) -> dict[str, int] | None:
    if is_cache_disabled():
        return None
    try:
        p = geo_cache_dir() / f"{key}.json"
        if not p.exists():
            return None
        data = json.loads(p.read_text())
        if data.get("_v") != _GEO_CACHE_FORMAT_VER:
            return None
        return {k: int(data[k]) for k in ("hero_row", "hero_col")}
    except Exception:
        _log.debug("banner geo cache load failed", exc_info=True)
        return None


def save_geo(key: str, geo: dict[str, int]) -> None:
    if is_cache_disabled():
        return
    try:
        p = geo_cache_dir() / f"{key}.json"
        p.write_text(json.dumps({**geo, "_v": _GEO_CACHE_FORMAT_VER}))
    except Exception:
        _log.debug("banner geo cache save failed", exc_info=True)


def gc_geo_cache(cap: int = 20) -> None:
    """Delete oldest geo cache files beyond cap."""
    if cap <= 0:
        return
    try:
        files = sorted(geo_cache_dir().glob("*.json"), key=lambda p: p.stat().st_mtime)
        for old in files[:-cap]:
            old.unlink(missing_ok=True)
    except Exception:
        _log.debug("banner geo gc failed", exc_info=True)
```

**Changes to `_build_startup_banner_template()` in `cli.py`**:

```python
def _build_startup_banner_template(self, plain_hero: str):
    from hermes_cli.tui._banner_geo_cache import geo_cache_key, load_geo, save_geo, gc_geo_cache
    from hermes_cli.skin_engine import get_active_skin_name

    sanitized_hero = _sanitize_startup_hero_text(plain_hero)
    hero_lines = sanitized_hero.splitlines() or [sanitized_hero]
    from rich.cells import cell_len as _cell_len
    hero_width = max((_cell_len(line) for line in hero_lines), default=1)
    hero_height = len(hero_lines) + 1  # +1 padding row

    # Compute cache key inputs.
    # wide_layout / tall_layout must mirror the logo-gate in banner.py:891-892,
    # which reads shutil.get_terminal_size() directly (not panel_w / capture_width).
    term_size = shutil.get_terminal_size()
    term_width = term_size.columns
    term_rows = term_size.lines
    app = _hermes_app
    panel_w = int(getattr(app, "_startup_output_panel_width", 0) or 0) or term_width
    wide_layout = term_width >= 95
    tall_layout = term_rows >= 20
    try:
        skin_name = get_active_skin_name()
    except Exception:
        skin_name = "default"

    _geo_key = geo_cache_key(panel_w, skin_name, wide_layout, tall_layout)
    cached_geo = load_geo(_geo_key)

    # Always render the template (needed for TTE background lines).
    placeholder_lines = [_STARTUP_BANNER_PLACEHOLDER_MARKER * hero_width for _ in range(hero_height)]
    placeholder_text = "\n".join(placeholder_lines)
    template = self._render_startup_banner_text(hero_text=placeholder_text)
    template_lines = list(template.split("\n", allow_blank=True))

    if cached_geo is not None:
        # Cache hit: use stored position, skip the scan loop.
        logger.debug("banner geo cache hit key=%s", _geo_key)
        return {
            "lines": template_lines,
            "hero_row": cached_geo["hero_row"],
            "hero_col": cached_geo["hero_col"],
            "hero_width": hero_width,
            "hero_height": hero_height,
        }

    # Cache miss: scan for placeholder position.
    start_row = start_col = None
    for row, line in enumerate(template_lines):
        idx = line.plain.find(placeholder_lines[0])
        if idx != -1:
            start_row, start_col = row, idx
            break

    if start_row is None or start_col is None:
        return None

    geo = {"hero_row": start_row, "hero_col": start_col}
    save_geo(_geo_key, geo)
    threading.Thread(target=gc_geo_cache, daemon=True).start()

    return {
        "lines": template_lines,
        "hero_row": start_row,
        "hero_col": start_col,
        "hero_width": hero_width,
        "hero_height": hero_height,
    }
```

No changes to `_ensure_startup_banner_artefacts` or `_play_tte_in_output_panel` —
TTE flows identically on cache hit and miss. The only difference is whether
`hero_row`/`hero_col` came from disk or from the scan loop.

### Behavior table

| Condition | Action | Latency vs baseline |
|-----------|--------|---------------------|
| First startup (geo cache miss) | Full render + scan + save geo + TTE | Unchanged |
| Repeat startup, same width+skin | Full render + **skip scan** (cached pos) + TTE | Scan saved (~1ms) |
| Terminal resized between startups | Geo key changes → cache miss → scan | Unchanged |
| Skin changed between startups | Geo key changes → cache miss → scan | Unchanged |
| Cache file corrupted / wrong version | `load_geo` returns None → scan | Unchanged |
| `HERMES_NO_CACHE=1` env var | `is_cache_disabled()` → load_geo/save_geo no-op | Unchanged |

### Tests (18)

**TestGeoCacheModule (9)**
- `test_geo_cache_key_deterministic` — same inputs → same key
- `test_geo_cache_key_differs_on_width` — panel_w 100 vs 120 → different keys
- `test_geo_cache_key_differs_on_skin` — "hermes" vs "matrix" → different keys
- `test_geo_cache_key_differs_on_wide_layout` — wide_layout True vs False → different keys
- `test_geo_cache_key_differs_on_tall_layout` — tall_layout True vs False → different keys (catches wordmark vs full-logo geometry collision)
- `test_save_and_load_roundtrip` — save geo → load → assert equal dict
- `test_load_returns_none_on_missing` — no file → None
- `test_load_returns_none_on_wrong_version` — wrong `_v` field → None
- `test_gc_removes_oldest_beyond_cap` — create 25 files → gc(cap=20) → 20 remain

**TestGeoCacheIntegration (9)**
- `test_cache_miss_runs_full_scan` — fresh cache → scan for-loop executes, `hero_row`/`hero_col` come from scan
- `test_cache_miss_saves_geo` — after miss → geo file exists with correct `hero_row`/`hero_col`
- `test_cache_hit_skips_scan_loop` — pre-populated cache → scan for-loop body never executes
- `test_cache_hit_uses_cached_position` — `hero_row`/`hero_col` in return value match cache file, not scan result
- `test_cache_hit_render_still_called` — `_render_startup_banner_text` IS called on hit (template lines always populated)
- `test_cache_hit_lines_populated` — on cache hit, `result["lines"]` is non-empty
- `test_no_cache_env_disables_geo_cache` — `HERMES_NO_CACHE=1` → `load_geo` returns None + `save_geo` is no-op
- `test_gc_thread_started_after_write` — verify `threading.Thread(target=gc_geo_cache)` started on cache write
- `test_hero_width_height_from_plain_hero` — `hero_width`/`hero_height` always derived from sanitized plain_hero, never from cache file

---

## Implementation order

1. OPT3-H1, part A: `_banner_geo_cache.py` module + `TestGeoCacheModule` tests
2. OPT3-H1, part B: integrate into `_build_startup_banner_template` + `TestGeoCacheIntegration` tests

---

## Dependencies

OPT3 is independent of OPT1 and OPT2. All three can be applied together.
