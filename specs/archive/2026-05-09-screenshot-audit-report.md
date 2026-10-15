# Screenshot Audit Report — 2026-05-09

**Date:** 2026-05-09
**Source artifacts:**
- `/home/xush/Screenshot from 2026-05-09 21-50-20.png` — tool block + thinking + drawille animation
- `/home/xush/Screenshot from 2026-05-09 21-51-59.png` — assistant prose + python code block
- `/home/xush/Screenshot from 2026-05-09 21-52-10.png` — markdown bullet list rendering
**Branch:** `feat/textual-migration` @ `5d7fa0225`
**Scope:** Visual + behavioural review of currently rendered TUI surfaces. Concept doc edits OUT OF SCOPE — `docs/concept.md` is frozen at v3.6 through 2026-05-11.

---

## Findings

### F1 — Streaming content duplication (HIGH, regression)

**Screenshot:** S2 (21:51:59).
**Symptom:** Two adjacent prose lines rendered with identical content:

```
ah that cnn scrape cooked frfr, let me pull some actually readable headlines rq
ah that cnn scrape cooked frfr, let me pull some actually readable headlines rq 🐍
```

The second copy carries an extra trailing emoji; the first is bare. R-B1 (`7bc00e7b5`) and R-B1 follow-up instrumentation (`6e653688e`, `b0fa83408`) explicitly added `_commit_to_log` / `_apply_write_to_log` to dedupe streaming writes, and shipped `_dup_trace` (sites I-1/I-2/I-3) to catch missed paths.

**Likely path:** A trailing-emoji append re-emits the full line via `prose_main` instead of routing through `_apply_write_to_log(committed_idx, …)`. The `_dup_trace` log will name the offending site once captured at runtime.

**Owner files:** `hermes_cli/tui/response_flow.py` (write sites listed near `_dup_trace`), `agent/rich_output.py` (emoji decoration that may emit a second flush).

---

### F2 — Bash tool block missing header chips (HIGH)

**Screenshot:** S1 (21:50:20), bottom block.
**Symptom:** Bash invocation rendered as a bare body (`timeout: 15 / cwd: …`) with no PHASE chip, no KIND icon, no tool-name label, and no top frame edge. The block reads as orphan content.

**Concept reference:** `docs/concept.md` PHASE × KIND × DENSITY frame requires every tool block to carry a header that names KIND and PHASE. ILChip-1 (chip presence) and the renderer registry's KIND→header contract are the relevant gates.

**Suspect surface:** `hermes_cli/tui/tool_blocks/_header.py` and the Bash entry in the renderer registry. The `body_renderers/shell.py` body may be rendering before the header mounts, or the header is being hidden when the renderer is `shell` + low-density.

---

### F3 — Duplicate liveness signal in chrome (MED)

**Screenshot:** S1 (21:50:20).
**Symptom:** The composer footer chip shows `(▲) tracing … · 4.5s` while the statusline below shows `● streaming · 8.3s` — two timers, two verbs, two channels, same underlying state (model is producing tokens). Reader has to reconcile which one is truth.

**Owner files:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/widgets/message_panel.py`, composer footer chip widget.

**Decision needed:** which surface owns "model is producing"? Concept doc redundant-signal table picks one; the other becomes a no-op during streaming.

---

### F4 — Thinking widget hang-indent on emoji-prefixed lines (MED)

**Screenshot:** S1 (21:50:20).
**Symptom:**

```
🤓 aight bet let me peek at
   the current state of our collective dumpster fire
```

Wrap point lands after 5 words and continuation line carries a deeper indent than the emoji opener implies. Visual is "broken sentence" rather than "wrapped sentence."

**Suspect surface:** `hermes_cli/tui/widgets/thinking_widget.py` (or wherever the chroma-gradient rewrap landed, see `docs/spec_thinking_chroma_gradient.md`). Likely an off-by-one in available-width calculation when the first token is a wide-cell emoji.

---

### F5 — Drawille progress palette hardcoded (MED)

**Screenshot:** S1 (21:50:20).
**Symptom:** Pink/magenta dotted progress bar over a green skin. Palette is not pulling from the active skin's `tts.progress` (or equivalent) token.

**Owner files:** `hermes_cli/tui/drawbraille_overlay.py`, `hermes_cli/tui/anim_engines/`, skin spec at `docs/project_skin_palette_spec.md`.

---

### F6 — Markdown list typography density (LOW)

**Screenshots:** S2, S3 (21:51:59, 21:52:10).
**Symptoms:**
- Em-dash overload: `• Title — clause — clause` produces 2–3 em-dashes per line; visual texture is mush.
- Sub-bullet indent is 2 spaces; nested bullet glyph collides with parent at narrow widths.
- Composer placeholder `Type a message · @file · /cmd · $skill · !shell` very dim; near contrast fail.
- `↓ scrolled` affordance leaks into the scroll region rather than appearing as chrome.

**Owner files:** `agent/rich_output.py` (markdown list rendering), composer placeholder styling, scroll affordance widget.

---

### F7 — Streaming code-block header glyph ambiguity (LOW)

**Screenshot:** S2 (21:51:59).
**Symptom:** Code block header shows `▶ │ ● python  4.9s`. The `●` glyph + elapsed during a streaming-in code block is the same visual state as a finished code block — no PHASE differentiation. Reader cannot tell whether code is still streaming or final.

**Owner files:** `hermes_cli/tui/body_renderers/code.py`, `hermes_cli/tui/tool_blocks/_header.py`.

---

## Non-issues confirmed

- **Heading-as-bullet (initial flag, withdrawn).** `• GrapheneOS …` in S2 is not a misrendered ATX heading — it is a list item with a bold title. R-A1 (`5d7fa0225`) is functioning correctly within its scope; this is the intentional bullet rendering.
- **Caveman statusline badge missing.** Plugin reminder noted unconfigured statusline — that is a per-user opt-in, not a TUI defect.

---

## Spec mapping

| Finding | Spec |
|---|---|
| F1 streaming dedup miss | `2026-05-09-stream-dedup-emoji-suffix-spec.md` |
| F2 Bash header missing | `2026-05-09-bash-toolblock-header-completeness-spec.md` |
| F3 streaming/tracing dup | `2026-05-09-liveness-signal-single-source-spec.md` |
| F4 thinking hang-indent | `2026-05-09-thinking-widget-emoji-wrap-spec.md` |
| F5 drawille palette | `2026-05-09-drawille-skin-palette-spec.md` |
| F6 + F7 markdown typography & code-block PHASE | `2026-05-09-markdown-typography-and-code-phase-spec.md` |

All specs are DRAFT; iterate-review loop required before any of them moves to APPROVED.

---

## Implementation order (recommended)

1. **F1** — regression in already-merged work, diagnostic must capture before in-flight cache evictions; reproduce + fixture.
2. **F2** — concept-frame violation; user-visible "what tool is this".
3. **F3** — single-source-of-truth before any liveness-channel change downstream.
4. **F4, F5, F7** — parallelisable cosmetic/contract work.
5. **F6** — typography polish; safest to land last.
