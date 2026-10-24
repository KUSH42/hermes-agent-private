# Startup — Banner Render Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** STT-M5, STT-L2, STT-L4, STT-NIT-WIDTHCACHE, STT-NIT-CSS
**Test file:** `tests/tui/test_startup_banner_polish.py`
**Estimated tests:** 12

---

## Summary

Cleans up smaller render-quality issues around the startup banner: cancels
the 250 ms post-TTE hold when the user has already started typing,
chooses the compact-vs-full layout based on the OutputPanel width when in
TUI mode, restores the hero gradient when the skin contributes only
partial styling, caches the per-skin hero width, and clarifies the
`StartupBannerWidget` CSS. Touches `cli.py`, `hermes_cli/banner.py`,
`hermes_cli/tui/input/widget.py`, `hermes_cli/tui/widgets/__init__.py`.
No public API changes.

---

## STT-M5 — Skip the 250 ms post-TTE hold once the user has typed

### Problem

`cli.py:4688`:

```python
if rendered_any:
    time.sleep(0.25)
    static_banner = self._render_startup_banner_text(print_hero=True)
    _queue_frame(static_banner)
```

Daemon thread sleeps 250 ms before queuing the final static banner.
Intent: hold the last animated frame visible. If the user has already
hit the composer between the last TTE frame and this sleep, the static
banner repaint clobbers any UI feedback the composer may have rendered
(e.g. character preview, completion overlay flash).

### Fix

Cancel the hold when the composer reports the first user keystroke.
Reuse the existing first-input signal — `HermesCLI` already tracks
`_postamble_pending` flipping on first user submission (cli.py:4709).
Add a lighter signal `_first_input_seen: threading.Event` set by the
composer's `_on_key` handler the moment any printable key arrives,
not only on submit.

`HermesInput._on_key` is defined at
`hermes_cli/tui/input/widget.py:416` and is the correct hook point (it is
Textual's internal key-event override, not a public `on_key` method).

```python
# cli.py:HermesCLI.__init__
self._first_input_seen = threading.Event()

# hermes_cli/tui/input/widget.py — inside HermesInput._on_key,
# after existing early-return guards, add one block:
if event.character and len(event.character) == 1:
    cli = getattr(self.app, "cli", None)
    if cli is not None:
        cli._first_input_seen.set()

# cli.py:_play_tte_in_output_panel post-loop hold
# Replace the existing `time.sleep(0.25)` block:
if rendered_any:
    self._first_input_seen.wait(timeout=0.25)
    # Event fires immediately if user typed; otherwise holds 250 ms.
    static_banner = self._render_startup_banner_text(print_hero=True)
    # Note: once STT-H1 (_splice_startup_banner_frame) lands, replace the
    # line above with: self._splice_startup_banner_frame(template, plain_hero)
    _queue_frame(static_banner)
```

`Event.wait(timeout)` returns True immediately when the event fires, so
the hold collapses to ~0 ms when the user has typed.

### Behavior table

| User typed within hold window | Hold duration |
|-------------------------------|---------------|
| No                            | 250 ms        |
| Yes                           | 0 ms (Event returns True) |

### Tests (3)

- `test_hold_full_quarter_second_when_no_input` — patch `Event.wait`;
  with timeout=0.25 returning False, monotonic delta ≥ 0.25.
- `test_hold_collapses_when_first_input_seen` — set
  `_first_input_seen` before reaching the hold; total post-loop time
  < 50 ms.
- `test_first_input_event_set_by_printable_key_handler` — fire a
  composer key event with `event.character="a"` (single character);
  `_first_input_seen.is_set()` is True.

---

## STT-L2 — Compact-banner decision uses panel width in TUI

### Problem

`HermesCLI._use_compact_banner` (cli.py:4357):

```python
def _use_compact_banner(self) -> bool:
    term_width = shutil.get_terminal_size().columns
    return self.compact or term_width < 80
```

In TUI mode, the banner is rendered inside `OutputPanel`, which can be
narrower than the terminal (split-pane layouts, future docked sidebars).
A 100-cell terminal with a 70-cell OutputPanel will pick the full banner
+ caduceus and clip it.

### Fix

When the TUI is mounted, prefer the OutputPanel width recorded on
`_hermes_app._startup_output_panel_width`. Fall back to terminal width
otherwise.

```python
def _use_compact_banner(self) -> bool:
    if self.compact:
        return True
    width = 0
    app = _hermes_app
    if app is not None:
        width = int(getattr(app, "_startup_output_panel_width", 0) or 0)
    if width <= 0:
        width = shutil.get_terminal_size().columns
    return width < 80
```

`_use_compact_banner` is called from `show_banner_with_startup_effect`
after `_ensure_tui_startup_message`, which runs after panel mount, so
`_startup_output_panel_width` is already set by the time this executes.
The `int(... or 0)` guard handles the unset case (non-TUI or very early
calls) correctly without requiring any event synchronisation.

### Behavior table

| State                      | Width source                   | Compact threshold |
|----------------------------|--------------------------------|-------------------|
| `self.compact == True`     | n/a                            | always compact    |
| TUI, panel width > 0       | `_startup_output_panel_width`  | < 80              |
| TUI, panel width == 0      | terminal columns               | < 80              |
| Non-TUI                    | terminal columns               | < 80              |

### Tests (3)

- `test_compact_when_panel_width_below_80` — set panel width to 70;
  `_use_compact_banner()` returns True even with a 200-col terminal.
- `test_full_banner_when_panel_wide_terminal_narrow` — set panel width
  to 100, mock terminal to 60 cols; returns False.
- `test_falls_back_to_terminal_when_panel_width_zero` — panel width
  unset; terminal width 70; returns True.

---

## STT-L4 — Hero gradient must apply even when skin uses partial markup

### Problem

`render_banner_hero_text` (banner.py:160-184):

```python
hero_text = Text.from_markup(markup_hero)
if hero_text.style or hero_text.spans:
    return hero_text
# else apply 3-tone gradient
```

`Text.from_markup` produces non-empty `spans` for any `[...]` markup. A
user-skin hero that contains a single `[dim]…[/]` or `[bold]…[/]` line
silently disables the entire 3-tone gradient on every other line.
Behaviour is "all-or-nothing" and surprising.

### Fix

Apply the gradient on a **per-line** basis: lines with no spans
contributing to them get gradient styling; lines with spans are left
untouched. This preserves user intent on styled lines while still
delivering the brand gradient on the unstyled remainder.

```python
def render_banner_hero_text(markup_hero: str) -> Text:
    try:
        hero_text = Text.from_markup(markup_hero)
    except Exception:
        hero_text = Text(markup_hero)

    accent = _skin_color("banner_accent", "#FFBF00")
    text   = _skin_color("banner_text",   "#FFF8DC")
    dim    = _skin_color("banner_dim",    "#B8860B")

    lines = hero_text.split("\n", allow_blank=True)
    n = len(lines)
    out = Text()
    for i, line in enumerate(lines):
        if line.spans or line.style:
            styled_line = line
        else:
            if n < 3:
                color = accent
            elif i < n // 3:
                color = accent
            elif i < 2 * (n // 3):
                color = text
            else:
                color = dim
            styled_line = Text(line.plain, style=color)
        out.append_text(styled_line)
        if i < n - 1:
            out.append("\n")
    return out
```

### Behavior table

| Hero markup                        | Pre-fix             | Post-fix                          |
|------------------------------------|---------------------|-----------------------------------|
| Plain ASCII (no markup)            | gradient applied    | gradient applied                  |
| Fully styled (every line has tags) | preserved           | preserved                         |
| Mixed (one line has `[dim]`, rest plain) | preserved as-is | gradient on plain lines only      |

### Tests (3)

- `test_gradient_applied_when_no_spans` — plain hero; output has accent
  on top third, text on middle, dim on bottom.
- `test_styled_lines_preserved` — full markup hero; output's spans match
  source unchanged.
- `test_mixed_hero_gets_partial_gradient` — synthetic hero with 6 lines
  where line 2 is `[dim red]xxxxx[/]` and the rest are plain; with n=6
  and `n//3=2` the buckets are: lines 0-1 accent, line 2 preserved
  (styled), line 3 text (`2 ≤ i < 4`), lines 4-5 dim (`i ≥ 4`); assert
  each line's color/span accordingly.

---

## STT-NIT-WIDTHCACHE — Cache `_hero_width` per skin

### Problem

`build_welcome_banner` (banner.py:644-648) recomputes the plain hero and
its width on every call:

```python
_, _plain_hero = resolve_banner_hero_assets()
_hero_width = max((len(line) for line in _plain_hero.splitlines()), default=30)
```

`resolve_banner_hero_assets` re-runs YAML recovery
(`_recover_multiline_user_skin_art`) and `Text.from_markup` every call.
After STT-H3 caches the rendered banner, this is a single call — but
`/anim` and skin reloads will exercise the function repeatedly.

### Fix

Cache `(plain_hero, hero_width)` keyed by active skin name; invalidate via
`skin_engine.register_skin_callback` (the existing callback-based
invalidation mechanism — `set_active_skin` already iterates registered
callbacks on every skin switch).

```python
# banner.py — module scope
_HERO_CACHE: dict[str, tuple[str, int]] = {}  # key = skin name

def _invalidate_hero_cache() -> None:
    _HERO_CACHE.clear()

# Register once at import time so skin switches always clear the cache.
from hermes_cli.skin_engine import register_skin_callback as _reg_sc
_reg_sc(_invalidate_hero_cache)

def get_cached_hero_width() -> tuple[str, int]:
    from hermes_cli.skin_engine import get_active_skin_name
    key = get_active_skin_name() or ""
    cached = _HERO_CACHE.get(key)
    if cached is not None:
        return cached
    _, plain = resolve_banner_hero_assets()
    width = max((len(line) for line in plain.splitlines()), default=30)
    _HERO_CACHE[key] = (plain, width)
    return _HERO_CACHE[key]
```

No changes to `skin_engine.py` required — `register_skin_callback` and
`get_active_skin_name` already exist there (lines 530 and 1345
respectively).

### Tests (2)

- `test_hero_width_cached_per_skin` — call twice without changing skin;
  underlying `resolve_banner_hero_assets` invoked once.
- `test_hero_cache_invalidated_on_skin_reload` — call, then invoke the
  registered invalidation callback (simulating `set_active_skin`), then
  call again; underlying resolver invoked twice; widths match the new
  skin's hero.

---

## STT-NIT-CSS — Clarify `StartupBannerWidget` CSS

### Problem

`widgets/__init__.py:805`:

```python
DEFAULT_CSS = """
StartupBannerWidget {
    height: auto;
    width: auto;
    min-width: 100%;
    overflow-x: hidden;
    margin: 1 0 0 0;
}
"""
```

`width: auto; min-width: 100%; overflow-x: hidden` reads as "size to
content but never less than parent, and clip horizontally". Intent is
"fill the parent horizontally, scroll vertically". Combination causes
Textual to allocate up to terminal width then clip — which is what we
want, but the CSS is muddled.

### Fix

```python
DEFAULT_CSS = """
StartupBannerWidget {
    height: auto;
    width: 100%;
    overflow-x: hidden;
    margin: 1 0 0 0;
}
"""
```

`width: 100%` matches the parent OutputPanel exactly; the splice machinery
already sizes content to that width via `_render_startup_banner_text`'s
`capture_width` clamp.

### Tests (1)

- `test_widget_css_uses_full_width` — instantiate the widget; assert
  `DEFAULT_CSS` contains `width: 100%` and does not contain
  `min-width: 100%`.

---

## Files Changed

| File | Change |
|------|--------|
| `cli.py` | `HermesCLI.__init__`: add `_first_input_seen = threading.Event()` (STT-M5); `_use_compact_banner`: prefer panel width from `_hermes_app` (STT-L2); `_play_tte_in_output_panel`: replace `time.sleep(0.25)` with `Event.wait` (STT-M5) |
| `hermes_cli/banner.py` | `render_banner_hero_text`: per-line gradient logic (STT-L4); add `_HERO_CACHE`, `_invalidate_hero_cache`, `get_cached_hero_width` at module scope (STT-NIT-WIDTHCACHE); register invalidation callback on import (STT-NIT-WIDTHCACHE) |
| `hermes_cli/tui/input/widget.py` | `HermesInput._on_key`: set `cli._first_input_seen` on first printable character (STT-M5) |
| `hermes_cli/tui/widgets/__init__.py` | `StartupBannerWidget.DEFAULT_CSS`: `width: auto; min-width: 100%` → `width: 100%` (STT-NIT-CSS) |

---

## Implementation order

1. **STT-NIT-CSS** first — trivial, lands as a one-line PR.
2. **STT-L4** — independent; small.
3. **STT-L2** — no event-synchronisation dependency; land after Spec 1
   (Pipeline Correctness) for ordering hygiene only.
4. **STT-NIT-WIDTHCACHE** — depends on STT-H3's cache discipline; land
   after Spec 1.
5. **STT-M5** — depends on STT-H1 (splice template available) and on
   `_first_input_seen` plumbing into the composer.

---

## Test file layout

```python
# tests/tui/test_startup_banner_polish.py

class TestPostTteHoldSkip:    # 3 tests (STT-M5)
class TestCompactBannerWidth: # 3 tests (STT-L2)
class TestHeroGradientPartial:# 3 tests (STT-L4)
class TestHeroWidthCache:     # 2 tests (STT-NIT-WIDTHCACHE)
class TestWidgetCss:          # 1 test  (STT-NIT-CSS)
# Total: 12 tests
```

All tests use targeted mocks against `HermesCLI`, `banner.py` module
helpers, or import the widget class directly. No mounted DOM required.
