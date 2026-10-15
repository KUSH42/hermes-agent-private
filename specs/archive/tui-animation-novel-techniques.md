# TUI Novel Animation Techniques

**Date:** 2026-04-11  
**Context:** Techniques not covered by TerminalTextEffects (TTE) or any existing library. Candidates for roadmap integration (easter eggs, agent state UX, Phase 4+).

---

## 1. Text Morphing Between Agent States

Compute the Levenshtein edit path between string A and B, then animate the intermediate states character-by-character.

**Example:** `"Thinking..."` → `"Writing code..."` → `"Done."`

**Implementation sketch:**
```python
from Levenshtein import editops

def morph_frames(src: str, dst: str) -> list[str]:
    """Return intermediate strings from src → dst via edit ops."""
    ops = editops(src, dst)
    frames = []
    current = list(src)
    for op, i, j in ops:
        if op == "replace":
            current[i] = dst[j]
        elif op == "insert":
            current.insert(i, dst[j])
        elif op == "delete":
            del current[i]
        frames.append("".join(current))
    return frames
```

Animate in StatusBar or HintBar via `set_interval` stepping through `frames`. No external dep beyond `python-Levenshtein` (C extension, fast).

**Value:** Unique — no library does this. High novelty for agent state transitions. ~50 lines.

---

## 2. Typewriter With Realistic Imperfection

Variable per-character delay with occasional mistakes: wrong char typed → brief pause → backspace → correct char.

**Parameters:**
- Base delay: 18–35 ms (feels natural)
- Punctuation pause: +80 ms after `.`, `,`, `:`
- Word boundary pause: +15 ms
- Mistake probability: ~3% per character
- On mistake: type wrong char → sleep 120 ms → `\b` → correct char

**Integration:** Toggle on top of Phase 1 typewriter (`LiveLineWidget`). Config key: `realistic_typing: true`.

**Value:** Makes LLM streaming feel alive. ~30 lines on top of existing typewriter.

---

## 3. Kaomoji State Machine in StatusBar

Frame-sequence animation of ASCII faces reacting to agent state. Zero deps, ~20 lines, strong personality differentiator.

```
Idle:       (　・ω・)
Thinking:   (　・ω・)？  →  (；・ω・)  →  (　◉ω◉)
Tool call:  ＼(＾▽＾)／
Error:      (╯°□°）╯︵ ┻━┻
Done:       (´▽｀)ノ
```

**Implementation:** `reactive[str]` on `HermesApp` (`kaomoji_frame`). Watcher on `agent_running`, `tool_running`, `last_error` updates the reactive. `StatusBar.render()` reads it. Animate the "Thinking" sequence via `set_interval(0.6, _advance_think_frame)` while agent is running, cancel on turn close.

**Value:** Personality, memeable, zero overhead.

---

## 4. CRT Scanline Overlay Skin

Every even character row dimmed by ~40% via ANSI creates a scanline grid over any text. Add horizontal jitter (shift a random row by 1 char offset every few frames) for CRT distortion.

**Implementation:** CSS-only variant — add to a `crt` skin in Phase 4 alongside glass morphism:
```css
/* Alternate rows dimmed via CSS rule on OutputPanel children */
MessagePanel:nth-child(even) { opacity: 0.85; }
```
For true scanline (sub-row), requires a custom overlay widget that renders `▄` chars at 50% opacity across full width, mounted on the `overlay` layer.

Horizontal jitter: `set_interval(0.15, _jitter_row)` picks a random `MessagePanel`, applies `offset: 1 0` for one frame, resets.

**Value:** Phase 4 aesthetic differentiator. Pairs with glass morphism as an alternative "retro" skin.

---

## 5. Physics-Based Confetti on Success

`N` characters (★ ✦ ✿ ▲ ●) emitted upward with random velocity, decelerated by gravity, bounce once at floor, fade out.

**Integration:** `App.suspend()` → `asciimatics` particle scene → resume. Triggered on agent completing a significant task (passing tests after a fix, etc.). Better as explicit `/confetti` command than auto-trigger (suspend flash is jarring for short bursts).

**asciimatics scene sketch:**
```python
from asciimatics.effects import Rain, Stars
from asciimatics.scene import Scene
from asciimatics.screen import Screen

def _play(screen):
    effects = [Stars(screen, count=200)]
    screen.play([Scene(effects, duration=100)])

with app.suspend():
    Screen.wrapper(_play)
```

**Value:** Easter egg / celebration. Requires `asciimatics` optional dep.

---

## 6. Scroll-Based Character Reveal

As `OutputPanel` scrolls into a new response block, characters in the visible viewport reveal left-to-right in a wave tied to scroll position rather than a timer.

**Implementation:** `OutputPanel.on_scroll_changed()` → compute newly visible `MessagePanel`s → for each, if `_reveal_complete` is False, start a `set_interval(0.008, _reveal_next_char)` that advances a character cursor across `_plain_lines`, rewriting visible lines with progressive reveal. Set `_reveal_complete = True` when cursor reaches end.

**Value:** "Materializing text" feel as you scroll. No external dep. Novel — no library does scroll-triggered reveal.

---

## 7. Sources / Research Context

- TTE (3.8k★) covers: matrix rain, glitch, VHS, beams, fireworks, spray, explosion, laseretch
- chalk-animation (JS, 2.2k★): rainbow, pulse, glitch, radar, neon, karaoke — JS-only, not portable
- asciimatics (4.2k★): sprites, particle systems, physics (gravity/bounce), scene composition — requires `App.suspend()` or subprocess
- drawille (3.2k★): Braille pixel canvas, **no color**, stalled maintenance (AGPLv3) — skip
- textual-canvas (57★): half-block pixel canvas, Textual-native, active — use only if algorithmic viz needed
- textual-plot (55★): native Textual charts, Braille rendering, interactive zoom — use for data plots
- textual-plotext (227★): Textualize wrapper for plotext, pre-built chart types
