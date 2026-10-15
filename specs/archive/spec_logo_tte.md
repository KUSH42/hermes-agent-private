# [LOGO-TTE] — Banner Logo TTE Startup Animation

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Hero banner startup TTE animation (default effect: `highlight`)
**Test file:** `tests/tui/test_logo_tte.py`
**Estimated tests:** 28

---

## Summary

The startup banner currently animates only the caduceus hero art (`banner_hero` / `HERMES_CADUCEUS`)
via TTE when `display.startup_text_effect.enabled` is true. The 6-row block-letter logo wordmark
(`banner_logo` / `HERMES_AGENT_LOGO`) is always rendered statically above the panel.

This spec adds a parallel TTE animation for the logo region, gated on a new independent config key
(`display.startup_logo_text_effect.enabled`), with default effect `highlight` and per-skin
override via `x-hermes.logo_startup_tte`. When both logo TTE and hero TTE are active, both regions
animate simultaneously in the same `set_interval` frame pump: each tick splices one logo frame
and one hero frame into the shared banner template. The logo animation settles independently when
its frame list is exhausted, without interrupting the hero animation.

---

## LOGO-TTE-H1 — `_build_startup_banner_template` does not detect logo region

### Problem

`_build_startup_banner_template` (`cli.py:4760`) renders the banner with a placeholder only in
the **hero slot** and returns `{"lines", "hero_row", "hero_col", "hero_width", "hero_height"}`.
There is no equivalent geometry for the logo wordmark rows at the top of the banner.

Without logo region geometry, `_splice_startup_banner_frame` cannot replace the logo rows with
TTE frames.

### Fix

1. Add a second placeholder marker constant at module level (using Unicode Private Use Area to
   avoid false matches against box-drawing or other banner art characters):
```python
_STARTUP_BANNER_LOGO_PLACEHOLDER_MARKER = ""  # PUA, distinct from _STARTUP_BANNER_PLACEHOLDER_MARKER ()
```

2. Add `logo_placeholder: str = ""` parameter to `build_welcome_banner` in `banner.py`
   (named `logo_placeholder`, not `logo_text`, to avoid shadowing the existing local variable
   `logo_text = render_banner_logo_text(markup_logo)` at line 930):
```python
def build_welcome_banner(
    ...,
    logo_placeholder: str = "",  # placeholder string for logo region; "" → render normal logo
    ...
):
    ...
    if print_logo and term_width >= 95:
        if term_rows >= 32:
            if logo_placeholder:
                # Replace normal logo rendering with the placeholder block
                logo_renderable = Text(logo_placeholder)
                logo_renderable.no_wrap = True
            else:
                markup_logo, _ = resolve_banner_logo_assets()
                logo_renderable = render_banner_logo_text(markup_logo)
                ...  # existing path unchanged
```
   When `logo_placeholder` is set, `build_welcome_banner` substitutes `Text(logo_placeholder)`
   for the normal logo render. The row count of `logo_placeholder` must equal
   `len(logo_placeholder.splitlines())` — caller is responsible for sizing.

3. Add `logo_text: str | None = None` parameter to `_render_startup_banner_text` (`cli.py:4672`)
   and forward it to `build_welcome_banner`:
```python
def _render_startup_banner_text(
    self,
    *,
    print_hero: bool = True,
    hero_text: str | None = None,
    logo_text: str | None = None,   # NEW: forwarded to build_welcome_banner as logo_placeholder
):
    ...
    build_welcome_banner(
        ...,
        hero_text=hero_text,
        logo_placeholder=logo_text or "",
    )
```
   All existing call sites that omit `logo_text` pass `logo_placeholder=""` to `build_welcome_banner`,
   which takes the existing rendering path unchanged.

4. In `_build_startup_banner_template`, after building the hero placeholder, also build a logo
   placeholder:
```python
_, plain_logo = resolve_banner_logo_assets()
plain_logo_clean = plain_logo   # no sanitize needed (no braille blanks in logo)
logo_lines = plain_logo_clean.splitlines() or [plain_logo_clean]
from rich.cells import cell_len as _cell_len
logo_width = max((_cell_len(ln) for ln in logo_lines), default=1)
logo_height = len(logo_lines)

logo_placeholder_lines = [_STARTUP_BANNER_LOGO_PLACEHOLDER_MARKER * logo_width
                          for _ in range(logo_height)]
logo_placeholder_text = "\n".join(logo_placeholder_lines)

template = self._render_startup_banner_text(
    hero_text=placeholder_text,
    logo_text=logo_placeholder_text,
)
```

5. Scan for logo placeholder in addition to hero placeholder:
```python
logo_start_row = logo_start_col = None
for row, line in enumerate(template_lines):
    idx = line.plain.find(logo_placeholder_lines[0])
    if idx != -1:
        logo_start_row, logo_start_col = row, idx
        break
```

6. Return dict now includes logo geometry:
```python
return {
    "lines": template_lines,
    "hero_row": start_row,
    "hero_col": start_col,
    "hero_width": hero_width,
    "hero_height": hero_height,
    "logo_row": logo_start_row,     # None when logo not found (compact/narrow layout)
    "logo_col": logo_start_col,
    "logo_width": logo_width,
    "logo_height": logo_height,
}
```

Note: `geo_cache_key` (`hermes_cli/tui/_banner_geo_cache.py`) does **not** need to include
`logo_width`/`logo_height`. The existing `tall_layout` flag (`term_rows >= 32`) already
distinguishes 6-row-logo layout from wordmark layout; no additional cache key dimension is needed.

### Behavior table

| `print_logo` in banner | logo placeholder present | `logo_row` |
|------------------------|--------------------------|------------|
| True (wide layout)     | Yes                      | 0..5       |
| False (compact/narrow) | No — logo absent         | `None`     |

### Tests (6)

- `test_template_has_logo_geometry` — template dict contains `logo_row`, `logo_col`, `logo_width`, `logo_height`
- `test_template_logo_row_is_zero` — `logo_row == 0` when logo is printed at top
- `test_template_logo_absent_when_narrow` — `logo_row is None` when banner built with `print_logo=False`
- `test_logo_placeholder_distinct_from_hero` — `_STARTUP_BANNER_LOGO_PLACEHOLDER_MARKER` not equal to `_STARTUP_BANNER_PLACEHOLDER_MARKER`
- `test_logo_placeholder_marker_is_pua` — `_STARTUP_BANNER_LOGO_PLACEHOLDER_MARKER` is in Unicode Private Use Area (U+E001), not a printable box-drawing char
- `test_build_welcome_banner_logo_placeholder_param` — passing `logo_placeholder=placeholder` emits placeholder chars in logo rows; normal path unchanged when `logo_placeholder=""`

---

## LOGO-TTE-H2 — `_splice_startup_banner_frame` only splices one region

### Problem

`_splice_startup_banner_frame` (`cli.py:4967`) only replaces the hero region. It has no knowledge
of the logo region, so logo TTE frames cannot be composited into the banner output.

### Fix

Extend `_splice_startup_banner_frame` to accept an optional `logo_frame_text`:

```python
def _splice_startup_banner_frame(
    self,
    template: dict[str, object],
    frame_text: str,
    logo_frame_text: str | None = None,   # NEW
) -> Text:
    from rich.text import Text

    base_lines = template["lines"]
    hero_row = int(template["hero_row"])
    hero_col = int(template["hero_col"])
    hero_width = int(template["hero_width"])
    hero_height = int(template["hero_height"])
    logo_row = template.get("logo_row")
    logo_col = int(template.get("logo_col") or 0)
    logo_width = int(template.get("logo_width") or 0)
    logo_height = int(template.get("logo_height") or 0)

    frame_lines = frame_text.splitlines()
    logo_lines = logo_frame_text.splitlines() if logo_frame_text else []

    out = Text()
    total_lines = len(base_lines)
    for row, base_line in enumerate(base_lines):
        if hero_row <= row < hero_row + hero_height:
            rel = row - hero_row
            fl = frame_lines[rel] if rel < len(frame_lines) else ""
            hero_line = Text.from_ansi(fl)
            hero_line.no_wrap = True
            hero_line.overflow = "ignore"
            hero_line = _fit_hero_line(hero_line, hero_width)
            composed = base_line[:hero_col] + hero_line + base_line[hero_col + hero_width:]
        elif (
            logo_row is not None
            and logo_lines
            and logo_row <= row < logo_row + logo_height
        ):
            rel = row - logo_row
            ll = logo_lines[rel] if rel < len(logo_lines) else ""
            logo_line = Text.from_ansi(ll)
            logo_line.no_wrap = True
            logo_line.overflow = "ignore"
            logo_line = _fit_hero_line(logo_line, logo_width)   # reuse same fit helper
            composed = base_line[:logo_col] + logo_line + base_line[logo_col + logo_width:]
        else:
            composed = base_line.copy()
        out.append_text(composed)
        if row != total_lines - 1:
            out.append("\n")
    return out
```

All existing call sites that pass only `frame_text` remain unchanged (logo splice is skipped when
`logo_frame_text=None`).

### Tests (5)

- `test_splice_hero_only` — existing contract unchanged when `logo_frame_text=None`
- `test_splice_logo_only` — passing `frame_text=""` and a logo frame replaces logo rows only
- `test_splice_both_simultaneously` — hero and logo both replaced in same call
- `test_splice_logo_absent_when_logo_row_none` — `logo_row=None` in template → logo rows not replaced
- `test_fit_logo_line_respects_width` — oversized logo frame line is trimmed to `logo_width`

---

## LOGO-TTE-H3 — `_play_tte_in_output_panel` drives only hero TTE; no logo animation

### Problem

`_play_tte_in_output_panel` (`cli.py:5018`) has a single TTE generator for the hero. There is
no path to run a concurrent logo TTE generator and splice its frames into the same banner frame.

### Fix

Add an optional `logo_cfg: _StartupTteConfig | None = None` parameter and a second producer.
The frame pump dequeues one frame from each producer per tick, settling each independently.

```python
def _play_tte_in_output_panel(
    self,
    cfg: _StartupTteConfig,
    plain_hero: str,
    logo_cfg: _StartupTteConfig | None = None,   # NEW
) -> bool:
```

**Logo producer thread** (mirrors hero producer, started only when `logo_cfg` is not None):
```python
if logo_cfg is not None:
    _, plain_logo = resolve_banner_logo_assets()
    plain_logo = Text.from_markup(plain_logo).plain  # strip markup tags
    _logo_raw_frames: list[str] = []
    _logo_done = threading.Event()
    _logo_cell: list = [None]   # settled ANSI text after logo TTE completes

    def _produce_logo():
        try:
            from hermes_cli.tui.tte_runner import iter_frames as _iter_frames
            gen = iter_frames(logo_cfg.effect_name, plain_logo, params=logo_cfg.params)
            t0 = time.monotonic()
            for i, raw in enumerate(gen):
                if STARTUP_TTE_SKIP.is_set():
                    break
                if i >= logo_cfg.max_frames:
                    break
                if time.monotonic() - t0 > logo_cfg.max_wall_s:
                    break
                _logo_raw_frames.append(raw)
        except Exception:
            logger.warning("Logo TTE producer error", exc_info=True)
        finally:
            _logo_done.set()

    threading.Thread(target=_produce_logo, daemon=True, name="hermes-logo-tte").start()
```

**Logo frame cache** (same structure as hero cache in `_tte_cache.py`):
- Cache key: `"logo-" + sha1(effect_name + plain_logo + str(logo_cfg.params) + str(render_w) + skin_colors_str + tte_version)[:14]`
- Hit path: load `_logo_raw_frames` from cache, skip `_produce_logo`
- Write-back after producer completes (daemon thread, same as hero)

**Frame pump changes** — in the `set_interval` callback:
```python
# pop hero frame (existing)
hero_raw = _raw_frames.pop(0) if _raw_frames else None

# pop logo frame (new)
logo_raw = None
if logo_cfg is not None:
    if _logo_raw_frames:
        logo_raw = _logo_raw_frames.pop(0)
    elif _logo_done.is_set() and _logo_cell[0] is None:
        # Logo TTE exhausted — compute settle frame once
        _logo_cell[0] = _logo_ansi_settle(plain_logo)

# build composite frame
logo_frame_text = logo_raw if logo_raw is not None else _logo_cell[0]
composite = self._splice_startup_banner_frame(
    template_cell[0], hero_raw or _hero_ansi_colored(plain_hero),
    logo_frame_text=logo_frame_text,
)
```

**Logo settle helper** (new private function, near `_hero_ansi_with_stops`):
```python
def _logo_ansi_settle(plain_logo: str) -> str:
    """Render settled (static) logo ANSI after logo TTE completes.

    `plain_logo` is unused in the render (we re-resolve the markup form for
    correct color styling), but is kept for symmetry with the producer call sites
    that already have it in scope.
    """
    from io import StringIO
    from rich.console import Console as _RichConsole
    from hermes_cli.banner import render_banner_logo_text, resolve_banner_logo_assets
    markup_logo, _ = resolve_banner_logo_assets()
    logo_rich = render_banner_logo_text(markup_logo)
    buf = StringIO()
    _c = _RichConsole(file=buf, force_terminal=True, color_system="truecolor", width=200)
    _c.print(logo_rich, end="")
    return buf.getvalue()
```

### Behavior table

| hero TTE | logo TTE | logo_raw | logo_cell | spliced logo region |
|----------|----------|----------|-----------|---------------------|
| active   | active   | frame    | None      | logo TTE frame      |
| active   | settled  | None     | ANSI str  | static logo         |
| active   | disabled | N/A      | N/A       | template (static)   |
| done     | active   | frame    | None      | logo TTE frame      |

### Tests (7)

- `test_logo_producer_starts_when_logo_cfg_set` — producer thread started; `_logo_raw_frames` populated
- `test_logo_not_started_when_logo_cfg_none` — no logo thread, no logo frames
- `test_pump_pops_logo_frame_each_tick` — each timer tick dequeues one logo frame
- `test_logo_settles_after_exhaustion` — when `_logo_raw_frames` empty + `_logo_done` set, `_logo_cell[0]` populated
- `test_logo_static_after_settle` — ticks after logo settle emit static logo region, not frames
- `test_skip_event_stops_logo_producer` — STARTUP_TTE_SKIP stops logo producer loop
- `test_logo_cache_key_prefixed_logo` — logo cache key starts with `"logo-"`

---

## LOGO-TTE-M1 — No config key for logo TTE enablement

### Problem

There is no `display.startup_logo_text_effect` key in `config.py`. Logo TTE cannot be enabled
independently of hero TTE.

### Fix

Add to `DEFAULT_DISPLAY_CONFIG` in `hermes_cli/config.py` after the `startup_text_effect` block:

```python
"startup_logo_text_effect": {
    "enabled": False,
    "effect": "highlight",
    "max_wall_s": 5.0,
    "max_frames": 300,
    "fps": 60,
    "params": {},
},
```

Add resolver `_get_startup_logo_tte_config` in `cli.py` mirroring `_get_startup_text_effect_config`:
- Reads `display.startup_logo_text_effect`
- Honors `reduced_motion` and `HERMES_REDUCED_MOTION` (same guards)
- Per-skin override: reads `skin.get_logo_startup_tte()` (see LOGO-TTE-M2)
- Returns `_StartupTteConfig | None` (reuse existing dataclass)

Call site in `show_banner_with_startup_effect` (after `_get_startup_text_effect_config`):
```python
logo_tte_cfg = self._get_startup_logo_tte_config()
played = self._play_tte_in_output_panel(effect_cfg, plain_hero, logo_cfg=logo_tte_cfg)
```

### Tests (4)

- `test_logo_tte_disabled_by_default` — `_get_startup_logo_tte_config` returns None when `enabled=False`
- `test_logo_tte_returns_config_when_enabled` — returns `_StartupTteConfig(effect_name="highlight", ...)`
- `test_logo_tte_respects_reduced_motion` — returns None when `reduced_motion=True`
- `test_logo_tte_independent_of_hero_tte` — `startup_logo_text_effect.enabled=True` + `startup_text_effect.enabled=False` → logo_cfg set, hero_cfg None

---

## LOGO-TTE-M2 — Skins cannot override logo TTE effect or params

### Problem

`skin_engine.py` validates `x-hermes.startup_tte` but has no equivalent for `logo_startup_tte`.
`SkinPayload` has no `get_logo_startup_tte()` method.

### Fix

1. In `skin_engine.py`:
   a. Add `"logo_startup_tte"` to `_X_HERMES_ALLOWED_KEYS` (`skin_engine.py:1128`). Without
      this, any skin DESIGN.md with `x-hermes.logo_startup_tte` will fail with
      `SkinError: unknown extension key` before validation even runs.
   b. Add validation for `x-hermes.logo_startup_tte` alongside the existing `startup_tte` block
      validation (call the same `_validate_startup_tte_block` helper, or a new
      `_validate_logo_startup_tte_block` if range checks differ). Allowed keys: `effect`,
      `max_wall_s`, `max_frames`, `fps`, `params`. Same range checks as `startup_tte`.

2. Add `get_logo_startup_tte(self) -> dict` to `SkinPayload` — reads `x-hermes.logo_startup_tte`
   and returns it as a dict (or `{}` when absent).

3. Add `logo_startup_tte` to all 11 bundled skin DESIGN.md files under `x-hermes:`:
```yaml
x-hermes:
  logo_startup_tte:
    effect: highlight
```
   Skins that already have a distinct branded TTE feel (e.g. ares → laseretch, matrix → rain)
   may set a more appropriate logo effect; the default `highlight` is acceptable for all 11.

4. Update `_get_startup_logo_tte_config` to read `skin.get_logo_startup_tte()` and apply the
   skin effect/params override (same precedence rules as hero TTE: skin wins over config for
   `effect` and `params`, but config `enabled` is always the gate).

### Tests (3)

- `test_skin_logo_tte_overrides_config_effect` — skin `logo_startup_tte.effect=beams` overrides config `effect=highlight`
- `test_skin_logo_tte_unknown_effect_falls_back` — unknown skin effect logs WARNING + falls back to config
- `test_skin_payload_get_logo_startup_tte_absent` — `get_logo_startup_tte()` returns `{}` when key missing

---

## LOGO-TTE-L1 — Prelaunch worker pre-produces only hero frames

### Problem

`_prelaunch_pre_produce_tte_frames` (`cli.py:5630`) pre-renders hero TTE frames during the
prelaunch window but has no path to also pre-render logo TTE frames.

### Fix

In `_prelaunch_pre_produce_tte_frames`, after the hero pre-produce block, add a logo pre-produce
block if `_get_startup_logo_tte_config()` returns a config:

```python
logo_cfg = self._get_startup_logo_tte_config()
if logo_cfg is not None:
    _, plain_logo = resolve_banner_logo_assets()
    plain_logo = Text.from_markup(plain_logo).plain
    logo_gen = iter_frames(logo_cfg.effect_name, plain_logo, params=logo_cfg.params)
    _logo_prefetch: list[str] = []
    t0 = time.monotonic()
    for i, raw in enumerate(logo_gen):
        if i >= PRELAUNCH_FRAMES:   # same local constant used in existing _prelaunch_pre_produce_tte_frames
            break
        if time.monotonic() - t0 > 2.0:
            break
        _logo_prefetch.append(raw)
    # Store so _produce_logo can resume from frame len(_logo_prefetch)
    self._prelaunch_logo_frames = (logo_cfg.effect_name, plain_logo, dict(logo_cfg.params), _logo_prefetch, logo_gen)
```

`PRELAUNCH_FRAMES = 4` is a local constant already defined at the top of
`_prelaunch_pre_produce_tte_frames` (mirrors hero pre-produce; do **not** reference
`_PREFETCH_FRAMES` which is a local inside the unrelated `_play_tte_in_output_panel` method).

`_play_tte_in_output_panel` checks `self._prelaunch_logo_frames` and resumes the generator
from the prelaunch checkpoint (same pattern as existing `self._prelaunch_tte_state` for hero).

### Tests (3)

- `test_prelaunch_produces_logo_frames` — `_prelaunch_logo_frames` populated after `_prelaunch_pre_produce_tte_frames`
- `test_prelaunch_logo_skipped_when_disabled` — `_prelaunch_logo_frames` is None when logo TTE disabled
- `test_play_tte_resumes_from_prelaunch_logo_checkpoint` — producer starts from `len(prelaunch_frames)` not 0

---

## Files Changed

**Modified — production code:**
- `cli.py` — H1 (`_build_startup_banner_template`, `_render_startup_banner_text`), H2 (`_splice_startup_banner_frame`), H3 (`_play_tte_in_output_panel`, `_logo_ansi_settle`), M1 (`_get_startup_logo_tte_config`, `show_banner_with_startup_effect`), L1 (`_prelaunch_pre_produce_tte_frames`)
- `hermes_cli/banner.py` — H1 (`build_welcome_banner` new `logo_placeholder` param)
- `hermes_cli/config.py` — M1 (`DEFAULT_DISPLAY_CONFIG`: add `startup_logo_text_effect` block)
- `hermes_cli/skin_engine.py` — M2 (`_X_HERMES_ALLOWED_KEYS`, `_validate_logo_startup_tte_block`, `load_design_md_payload`), M2 (`SkinPayload`: new `logo_startup_tte` field + `get_logo_startup_tte()`)

**Modified — skin DESIGN.md files (11):**
- `hermes_cli/skins/hermes/DESIGN.md`
- `hermes_cli/skins/ares/DESIGN.md`
- `hermes_cli/skins/poseidon/DESIGN.md`
- `hermes_cli/skins/sisyphus/DESIGN.md`
- `hermes_cli/skins/matrix/DESIGN.md`
- `hermes_cli/skins/aurora/DESIGN.md`
- `hermes_cli/skins/dawnhorizon/DESIGN.md`
- `hermes_cli/skins/glacial/DESIGN.md`
- `hermes_cli/skins/obsidian/DESIGN.md`
- `hermes_cli/skins/sakura/DESIGN.md`
- `hermes_cli/skins/tritium/DESIGN.md`

**New — test file:**
- `tests/tui/test_logo_tte.py`

---

## Implementation order

1. **LOGO-TTE-H1** first — template geometry is the foundation for all splice logic
2. **LOGO-TTE-H2** second — extend splice to accept logo frames; all existing tests still pass
3. **LOGO-TTE-M1** third — wire config + `_get_startup_logo_tte_config`; can be tested without real TTE
4. **LOGO-TTE-M2** fourth — skin validation + DESIGN.md entries; low risk, no production code changes
5. **LOGO-TTE-H3** last — full producer + pump changes depend on H1, H2, M1 being in place
6. **LOGO-TTE-L1** last — prelaunch optimization; depends on H3 pump accepting `logo_cfg`

---

## Test file layout

```python
# tests/tui/test_logo_tte.py

class TestTemplateLogo:      # 6 tests  — LOGO-TTE-H1
class TestSpliceLogo:        # 5 tests  — LOGO-TTE-H2
class TestLogoPump:          # 7 tests  — LOGO-TTE-H3
class TestLogoTteConfig:     # 4 tests  — LOGO-TTE-M1
class TestLogoSkinOverride:  # 3 tests  — LOGO-TTE-M2
class TestPrelaunchLogo:     # 3 tests  — LOGO-TTE-L1
# Total: 28 tests
```

All tests use targeted mocks: `_FakeHermesApp`, stubbed `iter_frames`, patched
`resolve_banner_logo_assets` / `resolve_banner_hero_assets`. No full app runs or real TTE
execution in the test suite.
