# Screenshot Audit — 2026-05-19

**Source screenshots:**
- `/home/xush/Screenshot from 2026-05-19 11-36-27.png` — mid-turn, approval overlay open over a prior `/skill` response, tool streaming
- `/home/xush/Screenshot from 2026-05-19 11-38-41.png` — same turn after window resize (smaller), tool completed, post-prose committed

**Status:** DRAFT
**Author:** audit pass against `feat/textual-migration` @ HEAD `ce90548a3`
**Reviewer:** TBD

---

## 0. Executive summary

Two screenshots from the same session 2 minutes apart capture eight distinct defects in the live tool-block + approval-overlay + streaming-prose surfaces. The single user-flagged issue (prose line duplication after a shrink resize) is real and reproduces a known failure-mode family (FM-7 cumulative-prefix re-emit) that the 2026-05-19 wide-width spec covered for *widening*, not *shrinking*. The rest of the issues fall out of a careful read of the captured frames.

Severity tally: **3 HIGH, 6 MEDIUM, 5 LOW** (14 total).

Each issue cites the exact frame it is visible in, what is wrong, what should happen, and the smallest surface that owns the fix. Spec drafts at the bottom group fixes by owner module so the implementation worktrees do not collide.

---

## 1. Issue catalogue

### H-DUP-1 — Prose duplication after shrink resize (user-reported)

**Where:** SS2, lines `there u go bbg …` and `roses are mid, violets are coping …` appear **twice** in the assistant prose block (lines ~819-820 and again ~859-860 of the rendered transcript).

**What is wrong:**
- The same two-line block is committed to `InlineProseLog` twice with no intervening prose.
- The second copy is missing the trailing 🌌 emoji on the artistry line, so the duplicate is *not* a verbatim re-render of an existing committed line — it is a *truncated* re-emit of the cumulative-prefix tail, exactly the FM-7 family.
- The duplication only became visible after the user shrank the window between SS1 (overlay state) and SS2 (post-stream state).

**Root-cause hypothesis:**
- The 2026-05-19 spec `spec_streaming_dup_wide_width.md` (FM-7) fixed forward-extension at SCP-2 for wide-width windows by returning the full `plain` rather than the tail.
- That fix is gated on width *growing*. A shrink resize triggers a different code path: `InlineProseLog.on_resize` → committed-HR re-derivation (CHR-1) replays the log without inline, but the FileRenderer "rendered as text" caption falls through `_replay_log_no_inline` carrying a stale cumulative prefix.
- The trailing-emoji loss on the duplicate is the tell — the cumulative tracker dropped the final wide-grapheme on the prior commit, then re-flushed `plain` minus the emoji.

**Should happen:** committed prose lines are immutable post-commit; resize re-derives standalone HR positions only. The cumulative tracker must reset to the post-commit state before the replay path runs, or the replay path must bypass the cumulative tracker entirely.

**Owner:** `hermes_cli/tui/response_flow.py` (`_replay_log_no_inline`, `_guard_cumulative_prefix`, `_apply_write_to_log`); `hermes_cli/tui/inline_prose_log.py` (`on_resize`).

**Spec slot:** SPEC A.

---

### H-TB-1 — Completed tool block keeps `stalled?` / `likely failed` caption

**Where:** SS2, header reads `▶ 📄 /home/xush/.hermes/poem.txt  +6  37.7s` then sub-line `▸ 0 lines written ⚠ likely failed — ^C to cancel`.

**What is wrong:**
- `+6` and the inline diff (`Added 6 lines`, six `+` rows) prove the write succeeded.
- "0 lines written" is the streaming-pre-commit caption; it should have been replaced by the result caption ("Added 6 lines" or "6 lines written") when `ToolComplete` landed.
- The stall caption "⚠ likely failed — ^C to cancel" should not appear on a `DONE` block at all — cancellation hint is meaningless once the tool returned.

**Root-cause hypothesis:**
- `FileRenderer.finalize()` writes the result caption to a different sub-row than the streaming caption, and the streaming caption is never cleared.
- The two-tier stall (concept.md v3.6 §H17) keeps `_stall_level` at `LIKELY` even after `set_block_state(DONE)` because the stall ticker reads from `started_at` rather than checking terminal state.

**Should happen:**
- On any terminal transition (`DONE`, `ERROR`, `CANCELLED`), the stall caption row is cleared in the same frame.
- The streaming caption row is replaced by the result caption row in the same frame.

**Owner:** `hermes_cli/tui/tool_blocks/` + `hermes_cli/tui/body_renderers/file_renderer.py`; `services/tools.py` stall reset on terminal.

**Spec slot:** SPEC B.

---

### H-APV-1 — Approval overlay does not mask prior response content

**Where:** SS1, right half of the screen still shows the residual `/skill` response (`Available Skills`, `…+10 more`, `end-design …+6 more`, etc.) and the top-left shows banner ASCII fragment `/####/    \####\` peeking from under the approval modal.

**What is wrong:**
- The approval modal renders as a left-anchored panel without a dim-scrim backdrop covering the full message area.
- Prior `/skill` panel text bleeds through on the right column and reads as garbled because the modal box edge clips letters mid-word (`ermes-agent` ≠ `hermes-agent`, `nd-documents`, `s, polymarket`).
- The user cannot tell at a glance which content is the active modal and which is stale.

**Should happen:** approval overlay either (a) draws a full-width dim scrim over the message area while open, or (b) is anchored to the bottom edge so prior content scrolls behind it but is visibly dimmed. Either way, no readable but unrelated text shares a row with the modal body.

**Owner:** `hermes_cli/tui/overlays/approval.py` + `hermes_cli/tui/overlays/_base.py` (scrim contract).

**Spec slot:** SPEC C.

---

### M-APV-2 — Approval buttons render as `[ once ←\]` `[ session \]` `[ always \]` `[ deny \]`

**Where:** SS1, button row under the diff preview.

**What is wrong:**
- The bracket close glyph is `\]` (backslash + close bracket) where the symmetric counterpart of `[` would be `]` alone. The `\` is a stray character.
- The focused-button indicator on `once` renders as `←\]` — three characters where one cursor caret would do.
- This is consistent across all four buttons, so it is a template defect, not a focus-only glitch.

**Should happen:** `[ once ]` `[ session ]` `[ always ]` `[ deny ]`, with the focused button distinguished by colour/inverse or a single caret glyph, not by injecting `\` into the bracket.

**Owner:** `hermes_cli/tui/overlays/approval.py` button template.

**Spec slot:** SPEC C.

---

### M-FR-1 — FileRenderer "rendered as text" fallback fires for a successful write

**Where:** SS1, in-progress block shows `— ⤺ rendered as text —` separator above the poem content; SS2 keeps the same separator above the same content even though the write completed and the diff renderer also rendered the same six lines.

**What is wrong:**
- "rendered as text" is the FileRenderer fallback caption used when the structured renderer (DiffRenderer) is unavailable.
- In SS2 the DiffRenderer block is **also** present (the `@@ -0,0 +1,6 @@` block with green-highlighted rows), so the user sees the poem twice: once as plain text under "rendered as text", and once as a diff with line numbers.
- The fallback path should not co-exist with the structured renderer for the same tool call.

**Should happen:** when the structured renderer wins, the fallback caption + text block is removed; when the fallback wins, no diff is shown. Pick one per block, not both.

**Owner:** `hermes_cli/tui/body_renderers/file_renderer.py` + `_swap_renderer` in `tool_blocks/_completion.py`.

**Spec slot:** SPEC D.

---

### M-CMP-1 — Composer footer shows two hint rows at once

**Where:** SS1, bottom two lines above the model line:
```
^C interrupt · Esc dismiss
                                                                          live ▶▶
⚠ Matrix
> Type a message · @file · /cmd · $skill · !shell
```

**What is wrong:**
- `^C interrupt · Esc dismiss` is the *streaming-active* hint row.
- `Type a message · @file · /cmd · $skill · !shell` is the *idle composer* hint row.
- Both are visible simultaneously while a tool block is mid-stream. Composer-concept frame §MODE × KIND × ASSIST allows only one ASSIST row at a time.

**Should happen:** while streaming, only the `^C interrupt · Esc dismiss` row renders; the typed-message row is suppressed (or vice versa, depending on focus). In SS2 (post-stream), `Enter send · Esc clear · @ path` is shown alone — that is correct; the SS1 state is the bug.

**Owner:** `hermes_cli/tui/composer/` ASSIST single-write-site.

**Spec slot:** SPEC E.

---

### M-CTX-1 — Context counter flips between `0 ctx` and `24.8K/1M ctx` formats

**Where:** SS1 status line: `deepseek-v4-pro · 0 ctx`. SS2 status line: `deepseek-v4-pro · ▰▰▰▰▰▰▰▰▱▱ · 3% · 24.8K/1M ctx`.

**What is wrong:**
- During streaming the counter shows `0 ctx` with no bar and no percentage.
- After the turn commits, the counter shows the full readout.
- This is not a "more info post-stream" feature — it is the bar widget not being mounted/updated during streaming. The token count is non-zero during streaming (the model is consuming context); showing `0 ctx` is misleading.

**Should happen:** the bar+percentage+count format is the only format. Pre-turn the count is the *prior* committed count; during the turn it updates live; the format never changes.

**Owner:** `hermes_cli/tui/widgets/footer_status.py` or wherever the model-line ctx readout lives.

**Spec slot:** SPEC F.

---

### M-TB-2 — Tool block right border / scrollbar rail is detached from block bottom

**Where:** SS1 and SS2 both, the right edge of the tool block shows a vertical green rail that ends short of the block bottom (SS1) or starts mid-block (SS2). This is the inner-scrollbar of the streaming tool body but it visually reads as a stray border ornament.

**What is wrong:**
- A scrollbar inside a tool block is unusual; the block normally fits its content. When it appears it should be styled distinctly from skin accent rails, or hidden when the inner content does not exceed the visible cap.
- In SS2 the block is fully rendered and there is nothing to scroll — the rail should not be present.

**Should happen:** internal scrollbar visible only when inner content height > visible cap; styled to read as a scrollbar (track + thumb) not as a skin accent.

**Owner:** `hermes_cli/tui/tool_blocks/_streaming_tool_block.py` + tcss.

**Spec slot:** SPEC G.

---

### L-SKL-1 — `/skill` response shows truncated category names on overlay reflow

**Where:** SS1, the residual `/skill` panel reads `ermes-agent, opencode`, `…+1 more`, `end-design …+6 more`, `4 more`, `…+28 more`, `nd-documents …+1 more`, `s, polymarket …+1 more`.

**What is wrong:**
- Category labels are clipped from the left (`ermes-agent` → `hermes-agent`, `nd-documents` → `end-documents`, `s, polymarket` → `e.g.s, polymarket`).
- This is overlay-mask interaction (H-APV-1) plus the skill envelope not handling its own clip — it draws into the parent region and lets the parent clip it letter-by-letter.

**Should happen:** with H-APV-1 fixed, this disappears for the masked case. Independently, the skill envelope should clip on word boundaries with an ellipsis, not mid-letter.

**Owner:** `hermes_cli/tui/body_renderers/skill_renderer.py` (envelope clipping); fix is dependent on SPEC C.

**Spec slot:** SPEC C (cross-references).

---

### L-TITLE-1 — Window title leading glyph appears only mid-stream

**Where:** SS1 titlebar: `⁕ Hermes`. SS2 titlebar: `Hermes`.

**What is wrong:**
- The `⁕` (six-pointed asterisk) signals "streaming/active". Fine as a signal, but the glyph is a generic asterisk variant that does not read as activity. A spinner-frame rotation or a `●` would be clearer.
- The signal is also missing from the in-app header (top of message area), so the user has to look at the OS titlebar to see streaming state when the streaming pip is below the fold.

**Should happen:** keep the OS titlebar streaming indicator but choose a glyph that reads as activity (e.g. one of the spinner frames already used in tool blocks).

**Owner:** `hermes_cli/tui/app.py` title set/clear.

**Spec slot:** SPEC F (cross-reference).

---

### L-BANNER-1 — `455 commits behind` info banner persists across turns

**Where:** SS1 (top of overlay-residual view) and SS2 (top of completed view) both show `⚠ 455 commits behind · run hermes update to install · /dismiss to hide`.

**What is wrong:**
- The banner is sticky-pinned to the top of the message area. Across two minutes of a single session it never moved.
- "/dismiss to hide" is the user-action hint, so the persistence is by design, but the banner takes ~3 rows of valuable real estate during streaming when no action is being taken.

**Should happen:** banner is collapsible to a single-row pip after first view; full text returns on hover/focus. Two minutes of streaming a tool call should not keep the banner at full height.

**Owner:** `hermes_cli/tui/widgets/info_banner.py`.

**Spec slot:** SPEC F (cross-reference).

---

### L-FOOTNOTE-1 — `— ⤺ rendered as text —` separator is unbalanced

**Where:** SS2, separator above the poem text.

**What is wrong:**
- The em-dash pair around `⤺ rendered as text` is asymmetric: short em-dash on the left (`— `), long em-dash on the right (`—`). The `⤺` glyph is the user-cycle-back arrow, which has no semantic relation to "rendered as text" (a *result*, not a navigation).
- The user reads this as "press ⤺ to render as text" rather than "this was rendered as text".

**Should happen:** drop the `⤺` (it is a control affordance, not a label). Caption reads `rendered as text` with a horizontal rule above and below, no arrow.

**Owner:** `hermes_cli/tui/body_renderers/file_renderer.py` caption builder.

**Spec slot:** SPEC D (cross-reference).

---

### L-TOK-1 — Token rate readout flips `13 tok/s` ↔ `— tok/s` between frames

**Where:** SS1 (mid-stream): `— tok/s · 25.4s · 11:35`. SS2 (post-stream): `13 tok/s · 45.3s · 11:35`.

**What is wrong:**
- During streaming the rate is `—` (no value) even though tokens are arriving (the prose is rendering).
- After the turn, the average rate is shown.
- Mid-stream the value should be a live rate, not blank.

**Should happen:** mid-stream shows live EMA; post-stream shows turn average; never `—` while tokens are flowing.

**Owner:** `hermes_cli/tui/widgets/nameplate.py` tok/s field.

**Spec slot:** SPEC F.

---

### L-RAIL-1 — Plan-panel left rail visible on a turn with no plan

**Where:** Both screenshots show a thin vertical green line at the left edge of the prose area aligned with `● create a file with a short poem in ..` heading and continuing through the response.

**What is wrong:**
- This is the plan-rail accent. The turn has no plan (no plan steps shown). The accent should not be drawn for plan-less turns.

**Should happen:** plan-rail is drawn only when `PlanSyncBroker.has_steps_for(turn_id)` returns true.

**Owner:** `hermes_cli/tui/widgets/plan_panel.py` or whatever owns the per-turn rail.

**Spec slot:** SPEC G.

---

## 2. Severity / owner cross-reference

| ID | Sev | Owner module | Spec |
|----|-----|--------------|------|
| H-DUP-1 | HIGH | response_flow.py, inline_prose_log.py | A |
| H-TB-1 | HIGH | tool_blocks/, file_renderer.py, services/tools.py | B |
| H-APV-1 | HIGH | overlays/approval.py, overlays/_base.py | C |
| M-APV-2 | MED | overlays/approval.py | C |
| M-FR-1 | MED | file_renderer.py, tool_blocks/_completion.py | D |
| M-CMP-1 | MED | composer/ | E |
| M-CTX-1 | MED | widgets/footer_status.py | F |
| M-TB-2 | MED | tool_blocks/, tcss | G |
| L-SKL-1 | LOW | skill_renderer.py | C |
| L-TITLE-1 | LOW | app.py | F |
| L-BANNER-1 | LOW | widgets/info_banner.py | F |
| L-FOOTNOTE-1 | LOW | file_renderer.py | D |
| L-TOK-1 | LOW | widgets/nameplate.py | F |
| L-RAIL-1 | LOW | widgets/plan_panel.py | G |

## 3. Spec slot definitions

- **SPEC A — `spec_streaming_dup_shrink_resize.md`** — H-DUP-1. Mirror-image of the wide-width FM-7 fix for the *shrinking* path. Adds a regression test for the truncated-emoji tail.
- **SPEC B — `spec_tool_block_terminal_caption.md`** — H-TB-1. Stall caption + streaming caption clear on every terminal transition; covers FileRenderer, DiffRenderer, and the generic ToolBlock path.
- **SPEC C — `spec_approval_overlay_mask.md`** — H-APV-1 + M-APV-2 + L-SKL-1. Full-area dim scrim, button glyph template fix, skill envelope word-boundary clipping.
- **SPEC D — `spec_file_renderer_no_double_render.md`** — M-FR-1 + L-FOOTNOTE-1. Pick one renderer per block; drop the misleading `⤺` glyph.
- **SPEC E — `spec_composer_single_hint_row.md`** — M-CMP-1. ASSIST single-write-site enforcement; gate streaming-hint vs idle-hint at one source.
- **SPEC F — `spec_status_line_uniformity.md`** — M-CTX-1 + L-TITLE-1 + L-BANNER-1 + L-TOK-1. Status line readouts have one format that updates live; banner collapses; titlebar glyph swap.
- **SPEC G — `spec_tool_block_chrome.md`** — M-TB-2 + L-RAIL-1. Tool block internal scrollbar visibility + style; plan-rail gated on plan presence.

Specs A, B, C are HIGH-priority and should land before B/C/D specs (medium) and the F/G housekeeping batch.

## 4. Out of scope

- Concept doc edits (frozen through 2026-05-11; tomorrow's lift date is 2026-05-12 — wait for explicit user OK before any clause additions).
- The 24-row diff highlight colour (green on green) — readable, not a defect, just dense.
- The trailing `🌌` emoji's presence on the *first* "artistry" line — content is the model's output, not a TUI defect.

## 5. Reproduction notes

- SS1 was captured at ~11:36:27 local with the approval overlay open.
- SS2 was captured at ~11:38:41 local, ~2 minutes later, after a window-shrink resize and turn completion.
- The duplication in H-DUP-1 requires:
  1. A FileRenderer tool call that writes ≥6 lines.
  2. The model emits a post-tool prose paragraph that quotes the file content.
  3. The user shrinks the window before the turn commits.
- The two-row composer hint in M-CMP-1 requires the approval overlay to be open while a tool block is mid-stream.

Both states are reproducible with `hermes_cli/tui/_demo/replay_approval_during_stream.py` (does not exist yet — create as part of SPEC A regression harness).
