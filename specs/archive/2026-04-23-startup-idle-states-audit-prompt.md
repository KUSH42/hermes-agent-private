# Opus Prompt — Startup + Idle States Design & UX Audit

**Date:** 2026-04-23  
**Output target:** `/home/xush/.hermes/2026-04-23-startup-idle-states-audit.md`  
**Scope:** First-run impression arc, "nothing is happening" feedback loop, ThinkingWidget substate UX.

---

## Prompt

You are performing a design and UI/UX audit for **Hermes Agent**, a Textual-based terminal AI assistant. Your task is to audit three tightly coupled areas of the startup and idle experience, then write a structured audit report with severity-rated findings and actionable fix specs.

**Write your full output as a Markdown file to `/home/xush/.hermes/2026-04-23-startup-idle-states-audit.md`.** Do not summarise; write the full document.

---

### Context: what you are auditing

#### 1. Startup banner + TTE effect (`cli.py`)

The TUI opens with an animated startup banner. The animation is driven by a TTE (Terminal Text Effects) frame-generator running in a background thread. Frames are spliced into a pre-rendered full-banner template (hero + tools list + skills list) via `_splice_startup_banner_frame`, applied through `call_from_thread → StartupBannerWidget.set_frame()`. The widget is pre-mounted as the first child of `OutputPanel.compose()`.

Key files:
- `hermes_cli/cli.py` — `_play_tte_in_output_panel`, `_build_startup_banner_template`, `_set_tui_startup_banner_static`
- `hermes_cli/tui/widgets/__init__.py` — `StartupBannerWidget`
- `hermes_cli/skin_engine.py` — `SkinEngine`, gradient stop keys (`banner_title`, `banner_accent`, `banner_dim`)

Known behaviors:
- The effect plays during app startup, while the app is loading (before the user can type).
- The effect uses skin gradient stops for color — it is theme-aware.
- After TTE completes, `_set_tui_startup_banner_static()` writes the final static banner into the same widget.
- The "V3 — Welcome line removed" change means no separate welcome text appears; the banner IS the first impression.

Audit questions:
- Does the TTE effect contribute to the first impression or create confusion? Is the user aware something meaningful is happening?
- What happens visually between "app started" and "first frame rendered"? Is there a blank frame? A flash?
- How does the banner transition from animated to static? Is the cut jarring or smooth?
- Does the banner convey that Hermes is ready for input after it settles? Is there a clear "done" signal?
- Does the banner scale gracefully on narrow terminals (< 80 cols)? On very wide ones?
- Skin system: the TTE gradient uses `banner_title/accent/dim` from `skin_engine`, while the static banner uses Textual CSS vars. Do these two rendering systems produce visually coherent output? Can they diverge (e.g. skin with no `banner_*` keys)?

---

#### 2. AssistantNameplate idle/active pulse (`widgets/__init__.py`)

`AssistantNameplate` is a widget that displays the assistant's name. It has two visual states:

- **Idle**: static, dim — shown when agent is not running. CSS class `thinking-active` is absent on the App.
- **Active**: traveling sine-wave shimmer at 12 fps — shown while agent is running. Driven by `_tick_active_idle()`, advancing `_active_phase` by 0.18 rad/frame. Each char's brightness = `sin(_active_phase - i * 0.55)` → `_lerp_hex(dim, accent, wave)`.

The nameplate is **hidden** while `ThinkingWidget` is active (via `HermesApp.thinking-active AssistantNameplate { display: none; }`). It reappears once `ThinkingWidget._do_hide()` fires.

Audit questions:
- What is the user's visual anchor while waiting for a response? If the nameplate is hidden and the ThinkingWidget is active, what is the user looking at?
- Is there a visual gap when the nameplate transitions from hidden → visible at stream start? Does it appear abruptly mid-stream?
- The nameplate lives outside the output scroll area (it's a fixed widget). Does its pulse create visual noise that competes with reading streamed output?
- Does `_lerp_hex` produce perceptually smooth shimmer, or does it cluster brightness changes at certain characters due to the 0.55 rad phase offset?
- At 12 fps, is the shimmer smooth enough on all terminal emulators (esp. tmux, which may drop frames)?
- Is the nameplate's idle dim state communicating "ready" clearly, or does it look broken/off?

---

#### 3. ThinkingWidget substates + the STARTED → WORKING → LONG_WAIT → ABOUT_TO_STREAM arc (`widgets/thinking.py`)

`ThinkingWidget` is the primary "in-progress" signal while the agent is computing. It has four substates managed by `_tick`:

| Substate | Trigger | Behavior |
|---|---|---|
| `STARTED` | First 500ms of `activate()` | `flash` effect overrides label |
| `WORKING` | After 500ms | Configured engine + effect |
| `LONG_WAIT` | After `long_wait_after_s` (default 8s) | Label becomes `Thinking… (Ns)` elapsed counter |
| `ABOUT_TO_STREAM` | `deactivate()` called | 150ms fade, then `_do_hide()` |

Widget supports 4 height modes (LINE=1, COMPACT=2, DEFAULT=3, DEEP=5) selected by `activate()`. Anim engine and text effect are both user-configurable. Label uses `breathe` effect (time.monotonic-based pulse) by default.

The widget drives both `_AnimSurface` (drawille braille animation) and `_LabelLine` (Rich text label with effect). `_AnimSurface` is absent in LINE mode.

Under `HERMES_DETERMINISTIC=1`, `activate()` returns immediately and the widget stays hidden — so all substate behavior is invisible in CI.

Audit questions:
- **STARTED (0–500ms):** Does the `flash` label effect communicate "I heard you and I'm starting" clearly? Or does it feel like a glitch before the real animation begins? Is 500ms the right window?
- **WORKING:** Is the braille animation visually distinguishable from "the app is hung"? Do users know it means "computing" vs "idle animated decoration"?
- **LONG_WAIT (>8s):** The elapsed counter `Thinking… (Ns)` is the only signal that time is passing. Is this sufficient for UX? What are the emotional stakes of a 30s, 60s, 120s wait? Is there a point where the user should be shown something actionable (cancel button, context about what's happening)?
- **ABOUT_TO_STREAM (150ms fade):** Is 150ms long enough to be perceptible? Does the fade-out actually feel like a transition, or does it just look like a flicker?
- **Substate transitions:** Are the transitions between STARTED→WORKING→LONG_WAIT smooth and intentional-feeling? Or do they feel like abrupt glitches?
- **Interaction with OutputPanel:** When `ABOUT_TO_STREAM` fires and the widget disappears, the first streamed tokens appear. Is there a visual gap between widget disappearance and first token? Does the layout shift?
- **HEIGHT MODES:** DEFAULT=3 uses 2 anim rows + 1 label. COMPACT=2 uses 1 anim row + 1 label. Does the label stay readable at COMPACT when the anim is aggressive? Does DEEP=5 justify its height for long waits?
- **Engine variety:** The user can configure which anim engine runs. Some engines (e.g. `matrix_rain`, `wireframe_cube`) are visually complex and might distract more than they communicate. Should there be a recommended engine set for the "waiting" context vs "ambient" context?

---

### What a good audit looks like

Structure your report as follows:

```
## Executive Summary
2-3 sentences on overall quality and the most critical gap.

## Theme A — [Theme name]
### Finding A-1 — [Title]
**Severity:** Critical / High / Medium / Low
**Area:** [which widget/file]
**Problem:** ...
**User impact:** ...
**Recommended fix:** (specific, implementable — reference CSS vars, method names, timing values)

... (more findings per theme)

## Theme B — ...
...

## Appendix: Proposed timing constants
Table of any timing/threshold changes recommended, with before/after values and rationale.
```

Rate severity as:
- **Critical** — broken UX, users will be confused or think the app crashed
- **High** — significantly degrades first impression or feedback loop
- **Medium** — noticeable polish gap, fixable without architectural change
- **Low** — nice to have, minor

Aim for 15–30 findings across 5–8 themes. Prefer specific, actionable findings over vague "could be better" observations. Where you recommend a timing change, cite the exact constant name and file. Where you recommend a CSS or animation change, cite the CSS var or engine key.

---

### Files to read before writing the audit

Read these files in full before writing findings:

1. `hermes_cli/cli.py` — search for `_play_tte_in_output_panel`, `_build_startup_banner_template`, `_splice_startup_banner_frame`, `_set_tui_startup_banner_static`, `StartupBannerWidget`
2. `hermes_cli/tui/widgets/__init__.py` — `AssistantNameplate`, `StartupBannerWidget`, `_lerp_hex`, `_tick_active_idle`, `_NPState`
3. `hermes_cli/tui/widgets/thinking.py` — full file (`ThinkingWidget`, `_AnimSurface`, `_LabelLine`, `ThinkingMode`, substates)
4. `hermes_cli/tui/anim_engines.py` — engine list, `TrailCanvas`, engine `on_mount` hooks (skim; focus on engine names and parameter shapes)
5. `hermes_cli/tui/stream_effects.py` — `make_stream_effect`, `breathe` and `flash` effect behavior
6. `hermes_cli/skin_engine.py` — `SkinEngine`, gradient stop keys used by TTE
7. `hermes_cli/tui/hermes.tcss` — `ThinkingWidget`, `AssistantNameplate`, `StartupBannerWidget`, `HermesApp.thinking-active` rules

Cross-reference with the ThinkingWidget v2 spec context and the Visual Redesign V2 change (nameplate hide during thinking).

---

### Additional constraints for the audit

- Do not propose changes that require new reactive state axes on `HermesApp` unless the finding is Critical severity.
- Do not propose architectural changes to the TTE splicing mechanism — that path is stable after the `_ensure_tui_startup_banner_widget` bug was fixed.
- Do not propose changes that break `HERMES_DETERMINISTIC=1` behavior (CI must stay fast).
- Skinning: any proposed new CSS var must be noted as needing addition to `COMPONENT_VAR_DEFAULTS` + `hermes.tcss` declaration + all 4 bundled skins.
- If you find a timing constant to change, confirm it's not tested with a hardcoded value in `tests/tui/test_thinking_widget_v2.py` before recommending the change.
