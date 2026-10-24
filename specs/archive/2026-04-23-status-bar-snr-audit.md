# Hermes Status/Hint Bar — Signal-to-Noise Audit

> Produced by Opus 4.7 · 2026-04-23
> Foundation for the status/hint bar redesign spec.

The bottom of a TUI is expensive real estate. Two persistent lines at 120 cols is 240 cells of guaranteed attention tax on every frame. That surface has to pay rent. Right now, a lot of it is squatting.

---

## 1. Current Information Architecture

The key question per state: *if I removed this element, would the user notice or care?*

### State A — Actively reading streamed output

User's eyes are in the **middle of the screen**, following token-by-token prose. Peripheral vision catches motion at bottom.

| Element | Signal | Noise |
|---|---|---|
| HintBar shimmer | — | **Competes with the stream itself.** Two animated surfaces fight for peripheral attention. |
| Phase hint ("Esc interrupt") | Esc-to-interrupt is the only thing that matters here | Everything else is noise |
| Compaction bar | — | User can't act on it mid-stream |
| Token count `12k/128k` | — | Static; glance-able later |
| Model name | — | They know what model they picked |
| Session label | — | Noise |
| `● running` pulse | Confirms liveness — **but the streaming text itself already proves liveness** | Redundant animation |
| Idle tips | Should not be rotating here at all | Active noise if they rotate while streaming |

**Needed RIGHT NOW:** `Esc` to interrupt, and *nothing else*. Possibly a subtle progress/token-rate indicator.

### State B — Idle, cursor in prompt, waiting to type

Eyes are **on the prompt line**, not at the bottom.

| Element | Signal | Noise |
|---|---|---|
| HintBar | High — user is deciding what to do next; affordances matter | Low |
| Compaction bar | Medium — budget awareness for "should I /compact?" | — |
| Token count | Medium (same reason) | Redundant if compaction bar already encodes it |
| Model name | Low — stable across session | Mostly noise after first 10s |
| YOLO badge | High — dangerous mode, must stay visible | — |
| Session label | Low–Medium in multi-session world | Noise in single-session |
| `● running` → idle tip | Tips can be genuinely useful for discovery | Only if *seen*, and 5s rotation means most tips are missed |
| Breadcrumb | — | Should not show at idle (no active tool) |

**Needed RIGHT NOW:** affordances (HintBar) + "am I near the context limit?" + "am I in YOLO?". That's it.

### State C — Browse mode

User is **navigating history**, eyes scanning up/down through turns.

| Element | Signal | Noise |
|---|---|---|
| HintBar (browse variant) | High — `[/] { } Alt+↑↓` are the whole point | — |
| Compaction bar | Low | Noise |
| Model/session/tokens | Low | Noise |
| `● running` | — | Should be suppressed; agent is idle |
| Idle tips | — | **Must not rotate** — tips compete with nav keys in the same visual band |
| Breadcrumb | — | Noise |

**Needed RIGHT NOW:** browse nav keys, current anchor type (code/tool/turn) + position (3/17). Almost everything else in StatusBar is dead weight.

### State D — Error recovery

User just got an exception / failed tool. Attention **snaps to error source**.

| Element | Signal | Noise |
|---|---|---|
| HintBar error variant | High — `[e]` stderr, `[r]` retry | — |
| StatusBar `⚠ error msg` | High — if it actually tells them what broke | Noise if it's a generic string |
| Compaction/tokens/model | Low | **Actively noisy — distracts from error** |
| Flash message (WARN/ERROR) on hint-bar channel | Critical | — |
| Idle tip rotation | — | **Must stop immediately** — rotating tips during error is insulting |

**Needed RIGHT NOW:** what broke, what keys recover. Nothing else should compete.

### State E — Overlay open

Overlay owns the screen. Bars are peripheral.

| Element | Signal | Noise |
|---|---|---|
| HintBar overlay variant | Medium — overlay usually has its own footer | Often redundant with overlay's own hints |
| StatusBar as-is | Low | **Noise; overlay dims/covers most context anyway** |

**Needed RIGHT NOW:** `Esc close`, maybe `⏎ confirm`. StatusBar could dim to 50% brightness without loss.

---

## 2. Signal-to-Noise Violations

```
[V1] Severity: P0
Problem: Context token count "12k/128k", compaction bar "▰▰▰▱... 15%", and the implied remaining budget all encode the same quantity three ways.
When it occurs: Always.
Why it adds noise: Triple-encoding one scalar consumes ~25–30 cells for information a single 5-cell glyph conveys. The percent next to the bar is redundant with the bar itself; the k/k ratio is redundant with the percent.
```

```
[V2] Severity: P0
Problem: HintBar shimmer animation runs during streaming, which is the exact moment peripheral motion is most harmful.
When it occurs: Streaming phase.
Why it adds noise: The user's reading attention is captured by token-by-token text. A second animated surface creates a bistable attention trap — eyes flick to the shimmer mid-sentence. Shimmer should express *aliveness when nothing else moves*, not add motion to an already-moving screen.
```

```
[V3] Severity: P0
Problem: `● running` pulse duplicates the signal "agent is working" which the streaming text itself already makes overwhelmingly obvious.
When it occurs: Streaming phase.
Why it adds noise: It's a liveness indicator next to a more-live indicator. It only earns its place when there's no visible output (silent tool execution, long tool-call before any tokens). Show it *only when no other liveness signal is present*.
```

```
[V4] Severity: P0
Problem: Idle tips rotate every ~5s, 8 total, which means any single tip is visible ~5s per 40s window — well below the dwell time needed for a glance reader to (a) notice, (b) read, (c) remember.
When it occurs: Idle phase.
Why it adds noise: Rotating tips are a classic "designer-serving" pattern. They signal effort without serving discovery. Worse, when the user's eyes *do* catch a tip mid-rotation, the visual change itself competes with prompt focus. Either make tips static-until-dismissed, or remove them from the StatusBar entirely.
```

```
[V5] Severity: P1
Problem: Flash messages at WARN/ERROR priority preempt the phase hint on the HintBar during streaming, temporarily destroying the only thing the HintBar is supposed to show there ("Esc interrupt").
When it occurs: Streaming + incoming WARN flash.
Why it adds noise: The one actionable key during streaming disappears for the flash duration. Interrupt should be a *floor guarantee* — it must survive any preemption. Either pin Esc-interrupt and push flashes to StatusBar, or give HintBar a two-zone layout (pinned | flash).
```

```
[V6] Severity: P1
Problem: YOLO badge "⚡YOLO" is inline with the model name, giving a dangerous global mode the same visual weight as a static config string.
When it occurs: YOLO enabled.
Why it adds noise: Dangerous modes deserve spatial and chromatic separation. Inline placement means if the user scans only the right side (status) or only the center (compaction), they may miss it. YOLO should be anchored to a fixed position — right edge, or a colored left-border stripe — and be *the first thing* visible on the bar.
```

```
[V7] Severity: P1
Problem: Active file breadcrumb "editing → src/app.py" appears during file-touching tools, but the ToolPanel itself already shows the file path in the tool header.
When it occurs: File-edit tool running.
Why it adds noise: The information is already on-screen, ~10 lines up, at higher fidelity (full path, diff stats, tool name). The breadcrumb repeats it in a lower-information channel. It earns its place only when the tool block has scrolled out of the viewport.
```

```
[V8] Severity: P1
Problem: Model name is persistent at roughly the same weight as live state.
When it occurs: Always.
Why it adds noise: After the first 10 seconds of a session, model name is a near-constant. Its location should not be parity with volatile state. It belongs in a dim / secondary zone, or should only appear when it changes (e.g., after /model) or on hover/command.
```

```
[V9] Severity: P2
Problem: Session label in StatusBar carries non-trivial weight but is only meaningful when multiple sessions exist.
When it occurs: Always (even single-session).
Why it adds noise: Zero discrimination value in single-session mode. Should hide when session count == 1.
```

```
[V10] Severity: P2
Problem: HintBar and StatusBar are architecturally separate but visually adjacent — two competing transient messages in the same eye target, with no priority relation between them.
When it occurs: Always.
Why it adds noise: Flash on HintBar appears right above a rotating tip on StatusBar — two transient messages with no cross-channel priority coordination.
```

```
[V11] Severity: P2
Problem: Below 60 cols the long StatusBar variant drops content silently; user has no way to know what's hidden.
When it occurs: Narrow terminals.
Why it adds noise: Silent dropping makes features invisible. At minimum, a `…` or `+n` hint should appear when fields are dropped.
```

```
[V12] Severity: P2
Problem: Compaction bar uses 20 block glyphs (▰▰...▱), which at small percentages (<5%) and large percentages (>95%) updates imperceptibly — both ends of the scale are dead.
When it occurs: Always.
Why it adds noise: 20 characters of resolution is visual overkill. A 10-cell bar with a color ramp conveys the actionable signal ("should I /compact?") in half the cells.
```

```
[V13] Severity: P2
Problem: The bar system has no "quiet mode" — during streaming, every element is drawn at full brightness.
When it occurs: Streaming.
Why it adds noise: Calm during output is a design goal; every cell at 100% luminance violates it. The bars should dim to ~60% during streaming and return to full luminance when input focus returns.
```

---

## 3. Hierarchy Principles for Terminal Status Bars

```
P1. One scalar, one glyph: Never encode the same quantity in two visual forms simultaneously.
    Rationale: Duplication is noise pretending to be helpfulness; it costs cells and cognition.

P2. Motion implies urgency: Animation in a status bar must correspond to something the user should look at.
    Rationale: Perpetual shimmer trains the eye to ignore motion — defeating its purpose when something real flashes.

P3. Liveness is context-sensitive: Only show "working" indicators when no other liveness signal is visible.
    Rationale: Two indicators of the same thing halve the signal of each.

P4. Pin the floor: The single most important action in each phase must be un-preemptable.
    Rationale: Esc-to-interrupt vanishing during a warning flash is a safety regression, not a UX quirk.

P5. Dangerous modes deserve dedicated pixels: Global modes that change agent behavior (YOLO, read-only, offline) get a fixed, high-contrast position.
    Rationale: Variable position + inline placement means users miss them; "where is it?" beats "what does it say?".

P6. Responsive collapse must leave a trail: If content is hidden due to width, leave an affordance to reveal it.
    Rationale: Silent dropping makes users doubt what the software can do.

P7. Discovery ≠ status: Rotating tips are a help surface, not a status surface; they belong in a help overlay, a first-run reveal, or a press-? shelf — not a persistent bar.
    Rationale: Tips compete with actual state for the same eye target, and most tips are never seen anyway.

P8. Dim during output, bright during input: The bar's overall luminance should invert with where the user's attention is.
    Rationale: Calm during streaming, informative at idle — silence is a feature.
```

---

## 4. Redesign Recommendations

### Proposed architecture: 1+1 adaptive

**Unified into a single always-on line (Line A) + conditional Line B.**

**Line A zones, left → right:**
```
[YOLO]  ▰▰▰▰▰▱▱▱▱▱  sonnet-4  ·  Esc interrupt                    [running]
```

| Zone | Width | Content |
|---|---|---|
| **Mode stripe** | 0–6 cells | YOLO / OFFLINE / READONLY / empty. Fixed position. Color-coded left-edge stripe, not inline text. |
| **Compaction bar** | 7–17 cells | 10 glyphs, 3-color ramp (green→yellow→red). No duplicate %. Hover/`^T` reveals `15% · 12k/128k`. |
| **Model name** | 18–35 cells | Dim unless recently changed (2s bright after /model). |
| **Phase hint** | 36–(cols−18) | Phase hint content (absorbs HintBar role). Leftover width. |
| **State token** | last 18 cells | `running` / `idle` / `⚠ error` / `browse 3/17` |

**Line B appears only when:**
1. Flash message with priority ≥ WARN is active (auto-dismisses on next keypress).
2. Active tool is file-touching *and* its block has scrolled off-screen (sticky breadcrumb).
3. User presses `?` for one-shot hint reveal.
4. Browse mode is active (nav density earns a second line).
5. Overlay requests a footer hint.

Otherwise Line B is not rendered — output pane gets +1 line.

### Phase behavior

| Phase | Line A | Line B |
|---|---|---|
| Streaming | dim 60%; hint = `Esc interrupt` pinned; dot static (no pulse) | hidden unless ≥WARN flash |
| Idle | full luminance; hint = most relevant affordance (not rotating) | hidden |
| Browse | hint = `[ ] { } Alt+↑↓  anchor: code 3/17`; state = `browse` | extended nav keys |
| Error | hint = recovery keys highlighted; state = `⚠ tool_failed` | full error msg, auto-hides on next input |
| Overlay | dim 40%; hint = overlay-specific keys only if requested | hidden |

### What gets removed

- **Idle tip rotation** — gone from StatusBar. Move to: first-run reveal on empty prompt; `?` one-shot shelf on Line B; help overlay.
- **Token count k/k** — folded into compaction bar tooltip / `^T` toggle.
- **% number next to compaction bar** — bar + color encode it.
- **Session label** when session count == 1.
- **`● running` pulse during streaming** — replaced by static dot; pulse returns only during silent tool execution.
- **HintBar shimmer during streaming** — shimmer only when content is static and no other animation is on-screen.

### What moves

- **Active file breadcrumb** → Line B, only when originating tool block is out of viewport.
- **YOLO badge** → left-edge dedicated zone, color stripe background (not inline text).
- **Flash messages** → priority-routed: LOW/NORMAL to right state token (1.5s); WARN/ERROR/CRITICAL to Line B reveal; never preempt pinned `Esc interrupt`.

### Compaction / token / model spatial relation

Read left-to-right as a sentence: *"I have this much room left, running this brain."* Keep them contiguous in that order. Do not separate with session or other fields.

### Minimum viable at 40 cols

```
[Y] ▰▰▰▰▰▱▱▱▱▱  Esc int.   run
```
- 3-cell mode badge (or blank)
- 10-cell compaction bar
- ~15 cells hint (truncated with `…`)
- 3-cell state token
- Everything else accessible via `^T` or `/status`

### Precedents

- **tmux status-right**: fixed positions, dim for stable fields, bright only for transitions. *Model name should behave like tmux's hostname — always there, always dim.*
- **vim `laststatus=1`**: hides when only one buffer. *Line B should follow the same "hide when nothing to say" principle.*
- **lazygit**: bottom bar shows exactly the keys for the focused panel, nothing else. *Phase-specific hints, not omnibus.*
- **aerc**: single line with `{left} {center} {right}` zones; yields second line to message previews only when relevant. *Exactly the 1+1 model proposed.*
- **helix statusline**: mode indicator is a colored block, not text. *YOLO should be a color stripe, not bold text.*
- **fish right-prompt**: only appears on empty command line. *Idle tips, if kept at all, should only be visible with empty prompt and no streaming.*

### Unify or keep separate?

**Unify conceptually, render conditionally.** One bar is the truth; a second line appears only when content demands it. Calm-during-streaming comes for free (streaming never warrants Line B unless there's a flash). Informative-at-idle comes via the hint zone on Line A.

---

## 5. Priority-Ordered Fix List

```
1. [P0] Pin Esc-interrupt during streaming
   What: Reserve the left 14 cells of the hint zone for the pinned phase hint; route all flashes < CRITICAL to StatusBar/Line B during streaming.
   Expected gain: The one safety action never disappears; flashes stop stealing the interrupt affordance.

2. [P0] Kill idle tip rotation in StatusBar
   What: Remove rotating tips from the persistent bar; move them to a ?-triggered shelf and an empty-prompt first-run reveal.
   Expected gain: Right side of bar stops flickering every 5s; tips are actually readable when users want them.

3. [P0] Collapse ctx-bar + % + token-count into one 10-cell colored bar
   What: Replace `▰▰▰▱... 15% · 12k/128k` with a 10-glyph bar using green→yellow→red ramp; exact numbers behind ^T or tooltip.
   Expected gain: ~20 cells recovered; ambiguity between three encodings eliminated; urgency encoded in color rather than digits.

4. [P0] Suppress `● running` pulse during streaming
   What: Replace pulse with a static dot while tokens are flowing; restore pulse only during silent (pre-token) tool execution.
   Expected gain: Eliminates competing animation at the exact moment the user is reading.

5. [P0] Disable HintBar shimmer during streaming
   What: Shimmer allowed only when HintBar content is stable AND no other motion is on-screen.
   Expected gain: Calm-during-output property; peripheral vision stops being hijacked mid-read.

6. [P1] Relocate YOLO badge to fixed-position color-stripe zone
   What: Move from inline-with-model to a 3–6-cell left-anchored badge with background color, not bold text.
   Expected gain: Dangerous mode is unmissable at any scan pattern; stops competing with model name.

7. [P1] Make StatusBar dim during streaming, full during idle
   What: Apply 60% luminance class to bars when streaming; remove on first idle frame.
   Expected gain: Reinforces the attention model — middle bright when output matters, bottom bright when input matters.

8. [P1] Make active-file breadcrumb sticky-only
   What: Show breadcrumb only when the originating tool block has scrolled out of viewport.
   Expected gain: Removes duplicate information channel during normal tool execution; retains genuine above-the-fold use case.

9. [P1] Hide session label when session count == 1
   What: Conditionally render session field; show only in multi-session state.
   Expected gain: Reclaims cells for single-session users with zero information loss.

10. [P2] Add responsive-collapse indicator
    What: When width forces field drops, render `…` or `+n` in place of dropped fields.
    Expected gain: Users learn the bar has more to show at wider widths; prevents silent feature amputation.
```

---

## Closing Note

The dominant failure mode of this bar system is **everything treating itself as equally important**. Seven elements at roughly uniform visual weight produces an information wash — the eye learns to ignore the whole band.

The redesign thesis: **let things fade, let things hide, and reserve brightness and motion for moments that actually require a human decision.** Every element that can't answer *"what decision does this enable right now?"* should be dimmed, folded into a tooltip, or removed.

The bars should feel less like a dashboard and more like a well-trained assistant — quiet until useful.
