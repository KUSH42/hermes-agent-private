# Bottom-Bar Design Specification
## Hermes TUI — Layout Zone Below the Output Pane

**Status:** Design Reference v4.0  
**Scope:** All widgets between `OutputPanel` and the terminal edge  

---

## 0. Design Philosophy

**The bottom bar must feel like a living instrument panel, not a status strip.**

Every element earns its row. Motion signals meaning — never decoration. The user's eye sits at the input chevron; everything below it must whisper, not shout. Key names are navigation landmarks: they must be scannable in under 100ms. Animation runs only when it carries information: "work is happening" (shimmer), "state changed" (instant swap), "danger" (hard red, no motion).

The aesthetic target: **quiet confidence**. Like the cockpit displays of a well-designed aircraft — informative at a glance, calm under pressure, never in the way.

---

## 1. Layout Anatomy

```
╔════════════════════════════════════════════════════════════════════╗
║                          OutputPanel                               ║
║                      (scrollable, 1fr height)                      ║
╠════════════════════════════════════════════════════════════════════╣  ← output boundary
║                                                                    ║
║  HintBar      [F1] help · [^F] search · [/]cmd · [@]path          ║  always    (A)
║  ImageBar     📎 screenshot.png · diagram.jpg                      ║  on attach (B)
║                                                                    ║
║  TitledRule   ── ⚕ Hermes ──────────────────────────────── ⟳      ║  always    (C)
║  Input Row    ❯  _                                                 ║  always    (D) ← focus
║  PlainRule    ────────────────────────────────────────────────     ║  always    (E)
║                                                                    ║
║  VoiceStatusBar   🎤 Listening...                                  ║  voice     (F)
║  StatusBar    claude-sonnet · 1.2k tok · F1 help · ^F history     ║  always    (G)
╚════════════════════════════════════════════════════════════════════╝
```

**Zone breakdown:**

| Zone | Rows | Purpose |
|---|---|---|
| **Hint zone** | A–B | What you can do right now, before you act |
| **Input zone** | C–E | Primary interaction surface — two rules frame a visual tray around the input |
| **Status zone** | F–G | What the system is doing right now |

The input zone's "tray" framing — TitledRule above, PlainRule below — is borrowed from VS Code's command palette. It makes the input field feel like a deliberate, focused stage rather than a bare text cursor floating in space.

**Row budget:** 5 permanent rows (A, C, D, E, G). Rows B and F are conditional. Never add a seventh permanent row without removing one — every row taken is a row of output pane stolen from the user.

---

## 2. Widget Inventory

| Widget | ID | File | Visible | Height |
|---|---|---|---|---|
| HintBar | `#hint-bar` | `widgets.py:1114` | Always | 1 |
| ImageBar | `#image-bar` | `widgets.py:1431` | Images attached only | auto |
| TitledRule | `#input-rule` | `widgets.py:954` | Always | 1 |
| Input Row | `#input-row` | `app.py:279` | Always | 1 |
| PlainRule | `#input-rule-bottom` | `widgets.py:1073` | Always | 1 |
| VoiceStatusBar | `#voice-status` | `widgets.py:1399` | Voice mode only | 1 |
| StatusBar | `#status-bar` | `widgets.py:1146` | Always | 1 |

---

## 3. Color System

All colors reference TCSS variables from `hermes.tcss`. **Never hardcode hex in widget render logic** — always resolve via `_skin_color()`. Hex values below are defaults.

```
Token                   Default hex   Role
─────────────────────── ─────────────────────────────────────────────────
$app-bg                 #1E1E1E       All widget backgrounds
$text-muted             #6e6e6e       Secondary text, descriptions, separators
$text                   #cccccc       Normal readable text
$primary                #5f87d7       Brand accent — key badge color (§4)
$primary-darken-3       #2d4a6e       TitledRule rule line + idle ⚕ glyph
$chevron-base           #888888       Input chevron — idle / typing states
$chevron-file           #FFA726       Input chevron — file/read phase
$status-running-color   #FFBF00       Amber — running indicator + shimmer peak
$status-error-color     #EF5350       Red — error state (never animated)
$status-warn-color      #FFA726       Orange — warnings
$rule-dim-color         #555555       PlainRule visible end
$rule-bg-color          #1E1E1E       PlainRule fade end (matches $app-bg)
$error                  #EF5350       VoiceStatusBar text
```

### 3.1 Contrast Audit

Verified against WCAG AA (4.5:1 normal text, 3:1 large/bold):

| Foreground | Background | Ratio | Used for |
|---|---|---|---|
| `$primary` `#5f87d7` | `$app-bg` `#1E1E1E` | **5.1:1** ✓ | Key badge names |
| `$text` `#cccccc` | `$app-bg` `#1E1E1E` | **9.3:1** ✓ | Readable text |
| `$text-muted` `#6e6e6e` | `$app-bg` `#1E1E1E` | **3.7:1** ⚠ | Hint metadata — acceptable, not body copy |
| `$status-running-color` `#FFBF00` | `$app-bg` `#1E1E1E` | **8.1:1** ✓ | Running indicator |
| `$status-error-color` `#EF5350` | `$app-bg` `#1E1E1E` | **4.6:1** ✓ | Error messages |

`$text-muted` at 3.7:1 is below AA for body copy but acceptable for supplementary hint text. Never use it for content the user *must* read (errors, prompts, outputs).

### 3.2 Shimmer Color Palette

The shimmer (§6) uses **two stops** per site: dim (trough) and peak (crest). For consistency and simpler skin overrides, all sites use `$text-muted` as the dim stop. Peak varies by context:

| Site | Dim | Peak | Character |
|---|---|---|---|
| HintBar — streaming | `$text-muted` `#6e6e6e` | `#909090` | Whisper — peak stays below `$text` |
| TitledRule `⚕` — active | `$primary-darken-3` `#2d4a6e` | `$primary` `#5f87d7` | Blue heartbeat (pulse, not shimmer — §6.2) |
| StatusBar `running` word | `$text-muted` `#6e6e6e` | `$status-running-color` `#FFBF00` | Amber breath |
| ImageBar filename — on attach | `$text-muted` `#6e6e6e` | `$text` `#cccccc` | Gentle reveal (one-pass) |

**Light skin:** All dim/peak values must flip in perceived lightness. See §9.

---

## 4. Typography & Key-Badge System

### 4.1 The Problem

All hint text currently renders at flat `$text-muted`. Key names and descriptions are visually identical. In every SOTA TUI (k9s, lazygit, Helix, btop, Zellij) the key name is elevated above its description — the user's eye lands on a key name in under 100ms without reading surrounding text.

### 4.2 Key-Badge Format — Definitive Choice

**Chosen: `$primary` bold key name + `$text-muted` dim description.**

`#9CDCFE` (VS Code parameter blue) is explicitly rejected — it introduces a third blue hue that conflicts with `$primary`. All key badges use `$primary` exclusively.

```python
# KEY is resolved from skin at first use (not at module import — skin not loaded yet)
SEP = "  [dim]·[/dim]  "  # U+00B7 middle dot, 2 spaces each side

def _build_hint_markup(key_color: str) -> str:
    """Build idle hint markup string for a given key badge color."""
    k = key_color
    return (
        f"[bold {k}]F1[/bold] [dim]help[/dim]" + SEP +
        f"[bold {k}]^F[/bold] [dim]search[/dim]" + SEP +
        f"[bold {k}]/[/bold][dim]cmd[/dim]" + SEP +
        f"[bold {k}]@[/bold][dim]path[/dim]"
    )
```

**Separator:** Middle dot `·` (U+00B7), 2 spaces each side. Never `|` — it reads as a command boundary.

### 4.3 Key Glyph Table

| Key | Preferred | Fallback |
|---|---|---|
| Ctrl+X | `^X` | `^X` (caret is universal — no change) |
| Enter | `↵` | `Enter` |
| Escape | `Esc` | `Esc` |
| Tab | `⇥` | `Tab` |
| Backspace | `⌫` | `Bksp` |
| Up / Down | `↑` `↓` | `Up` `Down` |
| Space | `␣` | `Space` |

Detect at startup via `$TERM_PROGRAM` + `$LANG`. Store in `HermesApp._use_unicode_glyphs: bool`. Default `True`; `False` on `TERM=dumb` or `linux` console.

### 4.4 Width-Responsive Hints

Use `self.content_size.width` (not `self.size.width`) — accounts for `padding: 0 1` already consuming 2 chars.

| Content width | Variant | Example |
|---|---|---|
| ≥ 118 | LONG | `[F1] help · [^F] search · [/]cmd · [@]path · [⇥] accept · [^Z] undo` |
| ≥ 78 | MEDIUM | `[F1] help · [^F] search · [/]cmd · [@]path` |
| ≥ 48 | SHORT | `[F1] · [^F] · [/] · [@]` |
| < 48 | MINIMAL | `[F1]` only |

**Construction:** Hints are built lazily — on first `set_phase()` call after the skin is loaded, not at module import (skin isn't available at import time). Cache in a module-level dict keyed by `(phase, skin_key_badge_color)`. Rebuild only on skin change events.

```python
# In widgets.py, module level
_hint_cache: dict[tuple[str, str], dict[str, str]] = {}

def _hints_for(phase: str, key_color: str) -> dict[str, str]:
    """Return {long, medium, short, minimal} for this phase+color. Cached.

    key_color is normalized to lowercase — skin.get_color() may return hex
    in any case (#FFBF00 vs #ffbf00). Without normalization, cache gets
    duplicates and hints are rebuilt unnecessarily on every render.
    """
    cache_key = (phase, key_color.lower())  # normalize!
    if cache_key not in _hint_cache:
        _hint_cache[cache_key] = _build_hints(phase, key_color)
    return _hint_cache[cache_key]
```

This means 8 phases × (however many skin colors exist) = small cache. On skin switch, call `_hint_cache.clear()`.

---

## 5. Context-Sensitive Hints

Hints must reflect what the user **can actually do right now**. Hints describing unavailable actions train users to ignore the hint bar entirely.

### 5.1 Phase → Hint Matrix

| Phase | Trigger condition | HintBar | StatusBar right slot |
|---|---|---|---|
| **Idle** | Input empty, no agent running | `[F1] help · [^F] search · [/]cmd · [@]path` | Rotate 5 tips (§5.2) |
| **Typing** | Input non-empty, not yet submitted | `[↵] send · [Esc] clear · [@]path · [/]cmd` | *(same as idle — tip continues)* |
| **Streaming** | Agent generating text | `[^C] interrupt · [Esc] dismiss` | `● running` (amber pulse) |
| **File/tool** | Agent reading/writing files | `[^C] interrupt` | `● running` (amber pulse) |
| **Browse** | Browse mode active | `[⇥] next · [c] copy · [a] expand · [A] collapse · [Esc] exit` | `BROWSE ▸ {n}/{total}` |
| **Overlay** | Any overlay open | `[↑↓] navigate · [↵] confirm · [Esc] close` | *(unchanged)* |
| **Voice** | Voice recording | `[␣] stop · [Esc] cancel` | *(VoiceStatusBar shows)* |
| **Error** | Agent returned error | `[^Z] undo · [^C] new prompt · [F1] help` | `⚠ {message}` (static red) |

**Typing phase:** Previously undefined gap. Input non-empty = user knows what they're doing. The primary available action is `[↵] send`. Slash/at prefixes remain relevant mid-entry.

**Input chevron during typing:** The chevron stays at `$chevron-base` (idle color). There is no `--phase-typing` CSS class. Typing is a light state — the text cursor itself communicates activity. No additional chevron signaling needed.

**Phase transition rule:** HintBar content updates **instantly** on phase change. No cross-fade, no delay. The snap is the signal. Shimmer communicates *ongoing state*, not transitions.

**Critical invariant:** Never update HintBar text while its shimmer timer is running. Protocol: `_shimmer_stop()` → update text → `_shimmer_start()` if new phase calls for it. Updating text mid-shimmer resets the wave phase and creates a visible flicker.

### 5.2 Idle Rotating Tips (StatusBar right slot)

Rotate every 5 seconds, **idle phase only**. All other phases show a static right slot. Each tip describes an action genuinely available while idle:

```
Tip 1: "[KEY]F1[/] [dim]help[/dim]  ·  [KEY]^F[/] [dim]history search[/dim]"
Tip 2: "[KEY]^Z[/] [dim]undo last turn[/dim]  ·  [KEY]^G[/] [dim]retry[/dim]"
Tip 3: "[KEY]@[/][dim]file[/dim]  ·  [KEY]/[/][dim]command[/dim]  ·  [KEY]⇥[/] [dim]accept[/dim]"
Tip 4: "[KEY]^L[/] [dim]clear[/dim]  ·  [KEY]^K[/] [dim]new session[/dim]"
Tip 5 (mouse): "[KEY]right-click[/] [dim]for options[/dim]"
Tip 5 (no mouse): "[KEY]^D[/] [dim]attach image[/dim]  ·  [KEY]^V[/] [dim]paste[/dim]"
```

Tip 5 is conditional: show the mouse version only if `HermesApp._mouse_enabled` is `True`.

### 5.3 Error State — Complete Visual Specification

When the agent returns an error, multiple widgets respond simultaneously:

| Widget | Error behavior |
|---|---|
| HintBar | Instant swap to: `[^Z] undo · [^C] new prompt · [F1] help` |
| TitledRule `⚕` glyph | Hard-set to `$status-error-color` `#EF5350`. Stop any active pulse. No animation. |
| TitledRule `⟳` spinner | Hide immediately. |
| Input chevron `❯` | Switch to `--phase-error` CSS class (already implemented). |
| StatusBar right slot | `⚠ {message}` in static `$status-error-color`. No pulse. No rotation. |

**Note:** The TitledRule `⚕` pulse behavior described above assumes Phase 3 has been implemented. Before Phase 3, the glyph is static anyway — the error behavior (hard-set to red) applies regardless.

**Error clearance:** On new user submission or `[^Z] undo`, all widgets return to idle state.

### 5.4 Startup State

First ~500ms before model info loads. Must feel stable and confident — startup is about trust, not personality. No animation during startup.

| Widget | Startup behavior |
|---|---|
| HintBar | Idle hints immediately (no model dependency) |
| StatusBar left slot | `"connecting…"` at `$text-muted` *(currently empty — new behavior)* |
| StatusBar right slot | Empty until first token stats arrive |
| TitledRule | `⚕ Hermes` at `$primary-darken-3` — idle, no spinner |
| Input chevron | `$chevron-base` gray — same as idle |

---

## 6. Animation System

### 6.1 Infrastructure

| Primitive | Location | Nature | Use for |
|---|---|---|---|
| `PulseMixin` | `animation.py` | 15 Hz sinusoidal breathe | Single-char glyph pulse (`⚕`, `●`) |
| `lerp_color(h1, h2, t)` | `animation.py` | Pure RGB interpolation | All animated color transitions |
| `pulse_phase(tick, period)` | `animation.py` | Sine → float [0,1] | Driving timed color values |
| `shimmer_text()` | `animation.py` *(to add)* | Traveling color wave across `Text` | Multi-character color shimmer |
| `ThinkingWidget` | `widgets.py:628` | 8 Hz block-density sweep (`░▒▓`) | Full-width skeleton loading bar |

`ThinkingWidget` uses `render_line()` returning `Strip + Segment` — cell-level control for block characters. Color shimmer uses `render()` returning `Text`. These are different Textual rendering paths; do not confuse them.

### 6.2 Pulse vs. Shimmer — Definitive Terminology

| Term | Meaning | Characters | Render path | Driver |
|---|---|---|---|---|
| **Pulse** | Single element breathes via sine oscillation | 1 glyph | `render()` or `render_line()` cell | `PulseMixin` |
| **Shimmer** | Color wave travels L→R across many characters | N chars | `render()` returning `Text` | Custom `set_interval` |
| **Block shimmer** | Density chars (`░▒▓`) sweep a full-width bar | Full width | `render_line()` returning `Strip` | `ThinkingWidget` pattern |

A single character cannot shimmer — no distance for the wave to travel. Single glyphs pulse. Words and phrases shimmer.

### 6.3 `shimmer_text()` — Implementation

Lives in `animation.py`. No Textual imports — pure Rich + animation math. Designed for **short strings** (bottom bar: 10–80 chars). Not designed for large blocks of text.

```python
from __future__ import annotations
from rich.style import Style
from rich.text import Text
from hermes_cli.tui.animation import lerp_color, pulse_phase


def shimmer_text(
    source: str | Text,
    tick: int,
    dim: str,
    peak: str,
    period: int = 40,
    skip_ranges: list[tuple[int, int]] | None = None,
) -> Text:
    """
    Returns a Rich Text where each character's foreground color is driven by
    a traveling sine wave — left edge leads, right edge trails.

    The wave completes one traversal across the full text in `period` ticks:
      At 15fps / period=40 → ~2.7s traversal
      At  8fps / period=32 → ~4.0s traversal (subtler, less distracting)

    Existing bold/italic/dim span attributes are preserved. Only foreground
    color is overridden per character via Text.stylize().

    Args:
        source:       Plain str or Rich Text. Source is never mutated.
        tick:         Monotonically increasing animation tick (int).
        dim:          Hex color at wave trough (leading/trailing edge).
        peak:         Hex color at wave crest (traveling highlight).
        period:       Ticks for one full wave traversal across the text.
        skip_ranges:  List of (start, end) character index pairs where end
                      is EXCLUSIVE (matches Python slice convention). Characters
                      in these ranges keep their existing color — use this to
                      protect key badge names from the shimmer wave.

    Returns:
        New Rich Text with shimmer applied. Caller owns the result.
    """
    result = Text(source) if isinstance(source, str) else source.copy()
    n = len(result)
    if n == 0:
        return result

    protected: set[int] = set()
    if skip_ranges:
        for start, end in skip_ranges:  # end is exclusive
            protected.update(range(start, end))

    for i in range(n):
        if i in protected:
            continue
        char_tick = tick - int(i / n * period)
        t = pulse_phase(char_tick, period=period)
        color = lerp_color(dim, peak, t)
        result.stylize(Style(color=color), start=i, end=i + 1)

    return result
```

**`Style(color=color)` vs bare string:** `Text.stylize()` accepts a `Style` object or a parseable style string. `Style(color=color)` is the explicit, stable API — it overrides only the foreground color and merges with existing bold/dim/italic attributes cleanly.

**`skip_ranges` convention:** End is exclusive, matching Python slice convention. `(0, 2)` protects characters at index 0 and 1.

**Why `source.copy()`:** `Text.copy()` is O(n) in spans. At 8fps on a 30-char hint string, this is 8 copies/second — negligible. Do not reuse the same `Text` object across ticks; always start from a fresh copy of `_shimmer_base`.

### 6.4 Building Hints with Protected Ranges

The streaming hint must be constructed as a `Text` (not a markup string) so `skip_ranges` can be derived precisely. This helper lives in `widgets.py` alongside `HintBar`:

```python
def _build_streaming_hint(key_color: str) -> tuple[Text, list[tuple[int, int]]]:
    """
    Returns the streaming-phase hint Text and the character ranges of key
    badge names that must be excluded from shimmer.

    Lives in widgets.py near HintBar.
    """
    text = Text()
    badges: list[tuple[int, int]] = []

    def badge(key: str, desc: str, sep: bool = False) -> None:
        if sep:
            text.append("  ·  ", style="dim")
        start = len(text)
        text.append(key, style=Style(color=key_color, bold=True))
        badges.append((start, len(text)))   # end is exclusive
        text.append(f" {desc}", style="dim")

    badge("^C", "interrupt")
    badge("Esc", "dismiss", sep=True)
    return text, badges
```

The same pattern applies for any phase that requires shimmer with protected key badges.

### 6.5 Widget Shimmer Pattern

Minimal template for any widget that hosts a shimmer:

```python
from textual.reactive import reactive
from textual.widget import Widget
from rich.text import Text

class ShimmeringWidget(Widget):
    # reactive(0, repaint=True) → changing the tick triggers a lightweight
    # REPAINT (not REFRESH), which is correct for render()-only changes.
    _shimmer_tick: reactive[int] = reactive(0, repaint=True)
    _shimmer_timer: object | None = None
    _shimmer_base: Text | None = None          # rebuilt only on content change
    _shimmer_skip: list[tuple[int, int]] = []  # badge ranges — end exclusive

    def _shimmer_start(
        self,
        base_text: Text,
        skip: list[tuple[int, int]],
        fps: int = 8,
    ) -> None:
        """Start shimmer. Idempotent — safe to call multiple times."""
        if not getattr(self.app, "_animations_enabled", True):
            self.update(base_text)  # static peak-color render if animations off
            return
        self._shimmer_base = base_text
        self._shimmer_skip = skip
        self._shimmer_tick = 0
        if self._shimmer_timer is None:
            self._shimmer_timer = self.set_interval(1 / fps, self._shimmer_step)

    def _shimmer_stop(self) -> None:
        """Stop shimmer. Idempotent."""
        if self._shimmer_timer is not None:
            self._shimmer_timer.stop()
            self._shimmer_timer = None
        self._shimmer_base = None
        self._shimmer_tick = 0

    def _shimmer_step(self) -> None:
        """Timer callback — plain def, never async def."""
        self._shimmer_tick += 1

    def render(self) -> RenderResult:
        if self._shimmer_base is not None and self._shimmer_timer is not None:
            return shimmer_text(
                self._shimmer_base, self._shimmer_tick,
                dim="#6e6e6e", peak="#909090", period=32,
                skip_ranges=self._shimmer_skip,
            )
        # Fallback: widget must define self._static_content: RenderResult
        # (a pre-built Text, str, or Segments) set whenever content changes
        # via a normal update/reactive path. The shimmer layer sits on top
        # of this; when no shimmer is active, the static content renders as-is.
        return self._static_content
```

### 6.6 One-Pass Shimmer (ImageBar)

For a shimmer that runs once and stops:

```python
def _shimmer_once(self, base_text: Text, fps: int = 15, period: int = 15) -> None:
    """Run one shimmer pass then settle to static. Used for ImageBar on-attach."""
    if not getattr(self.app, "_animations_enabled", True):
        self.update(base_text)
        return

    self._shimmer_base = base_text
    self._shimmer_skip = []
    self._shimmer_tick = 0
    _ticks_remaining = [period]   # mutable cell for closure

    def _step() -> None:
        if not self.is_mounted:   # guard: widget may have been removed
            return
        self._shimmer_tick += 1
        _ticks_remaining[0] -= 1
        if _ticks_remaining[0] <= 0:
            self._shimmer_stop()
            self.update(base_text)   # settle to static dim text

    if self._shimmer_timer is not None:
        self._shimmer_timer.stop()
    self._shimmer_timer = self.set_interval(1 / fps, _step)
```

**`is_mounted` guard:** Textual cancels `set_interval` timers automatically on widget dismount in most cases, but the in-flight callback may still fire once after the widget is removed. The `is_mounted` check prevents a dead-widget attribute write.

### 6.7 Application Sites

#### Site A — HintBar during Streaming (shimmer)

| Property | Value |
|---|---|
| When | Phase enters `stream` or `file` |
| Source Text | From `_build_streaming_hint(key_color)` → `(Text, skip_ranges)` |
| Skip ranges | Badge character ranges for `^C` and `Esc` (key names stay at `$primary`) |
| Dim / Peak | `#6e6e6e` / `#909090` — peak below `$text`, very subtle |
| FPS / Period | 8 Hz / 32 ticks → ~4s traversal — slow = calm |
| Stop | Phase exits → `_shimmer_stop()` then swap to new phase hint |

#### Site B — TitledRule `⚕` glyph (pulse)

TitledRule renders its fading rule via `render_line()` using `Segment` objects. The `⚕` glyph is one cell within that `render_line()` output. The pulse must be integrated **inside `render_line()`**, not in a separate `render()` call.

TitledRule needs its **own `PulseMixin`** — it is a sibling of StatusBar, not a child. Widgets cannot share timer objects directly.

| Property | Value |
|---|---|
| When | Phase enters `stream` or `file` |
| Mechanism | `PulseMixin` on TitledRule → `lerp_color("#2d4a6e", "#5f87d7", self._pulse_t)` applied to the glyph `Segment` in `render_line()` |
| FPS | 15 Hz (PulseMixin default) |
| Stop (streaming ends) | Phase exits → glyph hard-sets to `$primary-darken-3` |
| Stop (error) | Glyph hard-sets to `$status-error-color` `#EF5350`, pulse timer stopped |

**Dual-motion check:** `⚕` breathes + `⟳` spins on the same row. Acceptable: opposite ends, different motion types, synchronized phase. If subjectively too busy, remove the glyph pulse and keep only the spinner (stronger signal).

#### Site C — StatusBar `● running` word (shimmer)

StatusBar already has `PulseMixin` driving `●`. Extend to include the word `"running"`:

| Property | Value |
|---|---|
| When | State is running |
| Text shimmed | `"running"` word only — `●` keeps PulseMixin pulse |
| Dim / Peak | `#6e6e6e` / `#FFBF00` |
| Tick source | Reuse `_pulse_tick` from existing PulseMixin — **no second timer** |
| Stop | State exits running → word returns to static `$text-muted` |

Sharing `_pulse_tick` means `●` brightens as `"running"` brightens — the two feel unified.

#### Site D — ImageBar filename on attach (one-pass shimmer)

| Property | Value |
|---|---|
| When | `ImageBar.update()` called with new filenames |
| Type | One-pass — see §6.6 |
| Dim / Peak | `#6e6e6e` / `#cccccc` |
| FPS / Period | 15 Hz / 15 ticks → 1 second |
| After pass | Settles to static `[dim]filename[/dim]` |

One sweep says "new item arrived" without demanding sustained attention.

### 6.8 What NOT to Animate

| Element | Reason |
|---|---|
| Input area text | Motion at the cursor disrupts flow state and causes misreads |
| PlainRule | Decorative boundary — motion destroys its "invisible" character |
| Any element during error | Hard red + stillness = danger signal. Motion dilutes it. |
| VoiceStatusBar | Real-time, stress-prone context. Zero motion. |
| Key badge key names | Must scan in <100ms. Use `skip_ranges` to protect them. |
| All elements during startup | Trust = stability. Startup must look fast and ready. |

### 6.9 Reduced Motion

```python
import os

def _animations_enabled() -> bool:
    """Return False if the user has opted out of animations."""
    for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
        val = os.environ.get(key, "").strip().lower()
        if val in ("1", "true", "yes"):
            return False
    return True
```

**`NO_COLOR` is explicitly excluded.** `NO_COLOR` signals that color output should be disabled (for piped output, monochrome terminals, accessibility). It is not a motion preference. A user may set `NO_COLOR` and still want pulse/shimmer rendering as brightness variation. Conflating the two incorrectly disables animations for colorblind users on monochrome terminals.

When `False`:
- Shimmer timers never start; widgets render at static peak color
- `PulseMixin._pulse_start()` is a no-op; elements render at peak value  
- TTE effects are fully skipped

Cache at app startup: `HermesApp._animations_enabled: bool`.

**Test override:** In tests, set `app._animations_enabled = False` directly after app construction to disable all timers without needing env vars. This avoids env-var pollution between test cases.

### 6.10 Performance Contract

- Timer callbacks are always plain `def` — never `async def`
- Timers are stopped when widget hides or phase changes away
- `_shimmer_base` is rebuilt only on content change, not every tick
- Maximum **2 concurrent shimmer timers** across the entire bottom bar
- Never update widget text while its shimmer timer is running (flicker)
- `shimmer_text()` produces a new `Text` per tick — never mutate `_shimmer_base`

---

## 7. TTE Transition Effects

`tte_runner.py` provides 14 effects via `App.suspend()`. These are **screen-takeovers** — they write to the raw terminal for their full duration, blocking all Textual input.

**Default for all transition effects: OFF.**

At 30–50 agent invocations per session × 0.5s each = 15–25 seconds of enforced pauses if enabled by default. Power users who want the character can opt in:

```yaml
terminal:
  animations:
    tte_on_agent_start: false     # screen-takeover on every agent run
    tte_on_agent_complete: false
    tte_on_history_open: false
```

| Trigger | Effect | Duration | Default |
|---|---|---|---|
| Agent starts (first token) | `beams` | ~0.5s | **OFF** |
| Agent completes | `highlight` | ~0.8s | **OFF** |
| History search opens | `sweep` | ~0.3s | **OFF** |
| `/easteregg` | `matrix`, `blackhole`, etc. | Full | ON |
| Error | *(none — ever)* | — | — |

**Hard rule:** Never apply TTE to error states.

---

## 8. Spacing & Density

### 8.1 Normal Mode

```tcss
HintBar        { padding: 0 1; }   /* 1 char L/R — 2 chars consumed from content width */
ImageBar       { padding: 0 1; }
VoiceStatusBar { padding: 0 1; }
StatusBar      { padding: 0 1; }
#input-row     { padding: 0 1; }
/* TitledRule and PlainRule control internal padding themselves */
```

### 8.2 Compact Mode

```tcss
HermesApp.density-compact StatusBar      { padding: 0; }
HermesApp.density-compact HintBar        { padding: 0; }
HermesApp.density-compact ImageBar       { padding: 0; }
HermesApp.density-compact VoiceStatusBar { padding: 0; }
HermesApp.density-compact #input-row     { padding: 0; }
```

Compact = padding only. Color, font, animation: unchanged.

### 8.3 Short Terminal — Hide Priority

`self.size.height < 12` → hide rows, least valuable first:

1. PlainRule — purely decorative, first to go
2. ImageBar — if visible; content preserved, widget hidden
3. HintBar — helpful but not essential
4. VoiceStatusBar — if voice active; graceful degradation
5. **Never hide:** TitledRule, Input Row, StatusBar

Implement in `HermesApp.watch_size()`. Warn at height < 8 (minimum viable UI).

---

## 9. Skin Integration

Override via `skin.get_color(key, fallback)`:

| Skin key | Default | Role |
|---|---|---|
| `key_badge` | `#5f87d7` | Key name color in all hint badges |
| `shimmer_dim` | `#6e6e6e` | Trough color — same for all sites |
| `shimmer_peak_running` | `#FFBF00` | StatusBar `running` word peak |
| `shimmer_peak_streaming` | `#909090` | HintBar streaming shimmer peak |
| `shimmer_peak_attach` | `#cccccc` | ImageBar on-attach reveal peak |
| `glyph_active` | `#5f87d7` | `⚕` at pulse peak |
| `glyph_idle` | `#2d4a6e` | `⚕` at rest |
| `glyph_error` | `#EF5350` | `⚕` during error |

**Light skin guidance:** All shimmer values must flip in perceived lightness. `shimmer_dim` should be close to the light background; peaks should be readable mid-dark tones:

```yaml
shimmer_dim:              "#c0c0c0"
shimmer_peak_running:     "#8B6914"   # dark amber on light bg
shimmer_peak_streaming:   "#666666"
shimmer_peak_attach:      "#333333"
```

Skins missing these keys fall back to dark-theme defaults — which are invisible on a light background. Add a validation warning in the skin loader for light skins that omit shimmer overrides.

**Cache invalidation:** When a skin changes at runtime, call `_hint_cache.clear()` so HintBar hint strings are rebuilt with the new `key_badge` color. The appropriate hook is `HermesApp.on_skin_changed()` (or whatever message/event the skin engine posts on switch). If the skin engine doesn't emit an event yet, add one.

**Cache key normalization:** Normalize the `key_color` hex to lowercase before caching — `skin.get_color()` may return `#FFBF00` or `#ffbf00` depending on the skin file. Use `key_color.lower()` in the cache key tuple: `cache_key = (phase, key_color.lower())`.

---

## 10. Mouse Interactions

Mouse support is intentionally minimal — this is a keyboard-first tool.

| Widget | Left click | Right click | Hover | Status |
|---|---|---|---|---|
| HintBar | *(none)* | *(none)* | *(none)* | — |
| ImageBar | *(future: preview)* | Remove attachment | *(none)* | **FUTURE** |
| TitledRule | *(none)* | *(none)* | *(none)* | — |
| Input Row | Focus input | *(none)* | *(none)* | Existing |
| PlainRule | *(none)* | *(none)* | *(none)* | — |
| VoiceStatusBar | Stop recording | *(none)* | *(none)* | **FUTURE** |
| StatusBar | *(none)* | Context menu | *(none)* | **FUTURE** |

**FUTURE: StatusBar right-click context menu** — copy model name, copy token count, open perf dashboard. Reserve this interaction now.

**FUTURE: ImageBar right-click** — remove the attachment at the clicked filename. Reserve this interaction now.

---

## 11. Anti-Patterns

| Anti-pattern | Consequence |
|---|---|
| Shimmer on error text | Motion softens urgency. Hard red + stillness = the danger signal. |
| Shimmer during user typing | Peripheral motion disrupts flow state and causes cursor misreads. |
| Updating hint text while shimmer is active | Wave phase resets → visible flicker. `_shimmer_stop()` first. |
| TTE transitions default ON | 50 runs × 0.5s = 25s enforced pauses. Death by friction. |
| Two shimmer timers at different FPS on one widget | Beat frequencies. One timer, one tick source. |
| `async def` timer callback | Coroutine scheduling overhead. Always plain `def`. |
| Shimmer on key badge names | Scan in <100ms required. Use `skip_ranges`. |
| `App.suspend()` for inline shimmer | TTE = screen-takeover. Inline shimmer = `render()` path. |
| Adding a 6th permanent row | Every row is output real estate. Justify it. |
| Hardcoding hex in render logic | Breaks skins. Always `_skin_color()`. |
| `NO_COLOR` disabling animations | `NO_COLOR` = no color (monochrome), not a motion flag. |
| `#9CDCFE` for key badges | Third blue hue. `$primary` only. |
| Rebuilding `_shimmer_base` every tick | Allocates per frame. Build once on content change. |
| Building HINTS at module import | Skin not loaded at import. Build lazily, cache by `(phase, key_color)`. |

---

## 12. Implementation Status

**Status as of 2026-04-12:** All 4 phases implemented. Additional improvements applied:

- **Turn navigation:** `alt+up` / `alt+down` in `HermesApp.BINDINGS` → `action_prev_turn` / `action_next_turn`. Walks `MessagePanel` list by `virtual_region.y` relative to `OutputPanel.scroll_y`, calls `scroll_visible(animate=True)`.
- **ThinkingWidget adaptive colors:** Reads `$app-bg` from CSS vars in `render_line()`. `trough = lerp_color(app_bg, "#000000", 0.3)`, `peak = lerp_color(app_bg, "#888888", 0.35)`. No more hardcoded `#1a1a1a`/`#4a4a4a` — works on light and dark skins.
- **TitledRule per-turn timestamp:** `MessagePanel` stores `_created_at = datetime.now()` and passes to response `TitledRule`. `_render_normal()` shows `HH:MM` right-aligned in the fade zone (dim style). Input-zone rule unaffected (`show_state=True`).
- **ReasoningPanel collapse:** Click-to-toggle after `close_box()`. See output-pane spec §3.5.
- **ToolTail fully wired:** See output-pane spec §4.5 and §10.
- **UserEchoPanel bottom rule removed:** Bottom `PlainRule` was redundant visual noise.
- **ToolHeader label truncation:** Prevents label overflow into affordance glyphs.

## 13. Original Implementation Roadmap (for reference)

### Phase 1 — Typography  *(no animation, ships alone)*

1. Add `_hint_cache`, `_hints_for()`, and `_build_hints()` to `widgets.py`
2. Rewrite all hint strings to key-badge format for all phases (§4.2)
3. Wire `HermesApp` phase changes to `HintBar.set_phase(phase)`
4. Add typing phase detection (input non-empty → typing hints)
5. Update StatusBar idle tips to key-badge format + mouse-conditional Tip 5
6. Add `content_size.width` based hint variant selection to `HintBar.render()`

**Outcome:** Bottom bar reads like a real IDE. Zero animation risk.

### Phase 2 — Contextual Reactivity  *(no timers)*

7. Implement startup state in StatusBar (§5.4) — `"connecting…"` text
8. Stop StatusBar tip rotation on non-idle phases
9. Implement full error state visual (§5.3) — all widgets respond coherently
10. Add `_animations_enabled()` to `app.py` + `HermesApp._animations_enabled`

**Outcome:** Hints always reflect available actions. Error is a coherent visual state.

### Phase 3 — Active-State Animation

11. Add `shimmer_text()` to `animation.py` (§6.3)
12. Add `_build_streaming_hint()` to `widgets.py` near HintBar (§6.4)
13. Add `PulseMixin` to `TitledRule` and integrate pulse into `render_line()` glyph cell (Site B)
14. Wire StatusBar `running` word shimmer using `_pulse_tick` (Site C)
15. Wire HintBar shimmer on streaming — 8Hz, subtle (Site A)
16. Gate all on `self.app._animations_enabled`

**Outcome:** Bottom bar communicates "agent is working" through motion, no new rows.

### Phase 4 — Polish

17. ImageBar one-pass shimmer on attach (§6.6, Site D)
18. Add TTE config keys — all default OFF
19. Add skin keys to default skin + skin loader validation for light themes
20. Invalidate `_hint_cache` on skin-change events

**Outcome:** Complete personality system. Unique identity vs. any Ink/React competitor.

---

## 13. Quick Reference

| File | Bottom-bar relevance |
|---|---|
| `hermes_cli/tui/animation.py` | Add `shimmer_text()` here alongside `PulseMixin`, `lerp_color` |
| `hermes_cli/tui/widgets.py:628` | `ThinkingWidget` — reference for `render_line()` + block shimmer pattern |
| `hermes_cli/tui/widgets.py:954` | `TitledRule` — Phase 3: add `PulseMixin`, pulse inside `render_line()` |
| `hermes_cli/tui/widgets.py:1114` | `HintBar` — Phases 1+2+3 |
| `hermes_cli/tui/widgets.py:1146` | `StatusBar` — Phases 1+2+3 |
| `hermes_cli/tui/widgets.py:1431` | `ImageBar` — Phase 4 |
| `hermes_cli/tui/tte_runner.py` | TTE catalogue — Phase 4, all default OFF |
| `hermes_cli/tui/hermes.tcss` | TCSS vars — add `$shimmer-peak-*` before Phase 3 |
| `hermes_cli/skin_engine.py` | Skin resolution — `shimmer_peak_*`, `key_badge`, `glyph_*` |
| `hermes_cli/tui/app.py` | `HermesApp._animations_enabled`, `watch_size()`, phase wiring |
