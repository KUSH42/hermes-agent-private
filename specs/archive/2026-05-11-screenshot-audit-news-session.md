# Screenshot Audit — News Session Render (2026-05-11)

**Source:** `~/Pictures/Screenshot from 2026-05-11 09-22-39.png`
**Session type:** assistant streaming a news roundup (multiple TitledRule-separated sections)
**Model badge:** `deepseek-v4-pro`
**Branch:** `feat/textual-migration`

---

## Visual summary

Eight section headers visible in viewport. Five distinct sections in actual content; **three are duplicated mid-stream** with subtle differences (random emoji glyph prepended to the second copy of the title). Inline emoji shortcodes (`:skull:`, `:thermometer:`) not substituted. One paragraph internally repeated inside the IRAN section. Section-rule cadence breaks at the duplicate boundaries.

---

## Issues (HIGH → LOW)

### A1 — Section content duplicated mid-stream  *(HIGH)*

`HANTASUS ON A CRUISE SHIP (WTF)` appears twice — first as clean section ~line 270, second ~line 715 prefixed by stray 🐸 glyph. Body bytes identical (`French woman evacuated… :skull:`).
`GEN Z VS BOOMERS — JOB MARKET EDITION` same pattern — clean copy ~line 395, duplicate ~line 835 prefixed by 🎨 glyph. Body identical (`Gallup poll dropped… got ghosted by all of them`).

Cumulative-dedup collapser (`_CumulativeCollapser`, SCP project, IMPLEMENTED 2026-05-10) should catch this. Fingerprint key for the second occurrence is offset by the prepended avatar glyph, so the collapser misses.

**Root cause hypothesis:** dedup fingerprint is line-prefix-sensitive and the avatar glyph leaks into the prefix when section role transitions.

---

### A2 — Stray author-avatar emoji prepended to repeated section header  *(HIGH)*

`🐸 HANTASUS ON A CRUISE SHIP (WTF)` and `🎨 GEN Z VS BOOMERS — JOB MARKET EDITION`. The emoji glyph is NOT part of the section title in the upstream content. Appears only on the duplicate copy. Likely an author-avatar / role-icon escape leaking from a chat-role nameplate (NEP project, IMPLEMENTED 2026-05-10) into the body stream during a re-emission of the same content.

If A1 is fixed (duplicates suppressed) this artifact disappears with it. If duplicates are intentional, the glyph still must not lead the title.

---

### A3 — Prose paragraph repeated inside single section  *(HIGH)*

IRAN-US WAR section. The trailing paragraph `the Strait of Hormuz. Gas prices boutta go full 🌊 on us fr. Also Trump's upcoming China trip looking hella awkward… everyone's mad online as usual` appears twice in succession. First copy ends with milk-glass 🥛 emoji; second copy has no trailing emoji. This is intra-section duplication — distinct from A1 cross-section dup.

R-B1 stream-content dedup (`_commit_to_log` + `_apply_write_to_log`, IMPLEMENTED 2026-05-09) should have collapsed this. The trailing-emoji difference between the two copies likely defeats the equality check.

---

### A4 — Emoji shortcodes not substituted  *(HIGH)*

Literal `:skull:` appears at end of HANTASUS body (both copies). Literal `:thermometer:` appears at start of "SUPER EL NIÑO" line. ESF project (IMPLEMENTED 2026-05-10/11) wired `_substitute_unicode_shortcodes` into five `_write_prose` call sites. These two cases bypass all five.

Likely site of escape: the shortcode is the **first token of a prose line** (`:thermometer:`) or the **last token before EOL** (`:skull:`). The substitution regex may require word-boundary on both sides.

---

### A5 — Section-rule cadence breaks at duplicate boundaries  *(MED)*

Sections 1–5 each separated by a horizontal rule (`___`). Sections 5→6 (AI AGENT → 🐸 HANTASUS-dup) has no rule. Sections 6→7 (HANTASUS-dup → WORLD HAT WALK) has no rule. Sections 7→8 (WORLD HAT WALK → 🎨 GEN Z-dup) has no rule.

If A1 fixes the dup, the missing-rule artifact disappears. If a re-emission path is legitimate (it isn't, but defensively), the TitledRule emission must run on every section regardless of dedup state.

---

### A6 — 🌊 wave glyph renders as empty box (tofu)  *(LOW)*

`boutta go full 🌊 on us` — wave glyph absent from terminal font fallback chain. Compare 🥛 (renders fine), 🐸/🎨 (render fine). Not a hermes bug per se — terminal font issue. Worth logging as a known cosmetic gotcha; no spec fix required.

---

## Out of scope

- Status bar / footer rendering — appears correct (`Matrix` skin label, `deepseek-v4-pro`, ctx bar, footer phase glyph).
- TitledRule glyph (●▶◆⚠) — appears correct for assistant phase.
- Skill-source `Pictures/Screenshot from 2026-05-11 09-22-39.png` is a Wayland capture; geometry is correct.

---

## Spec mapping

| Issue | Spec slug | Priority |
|---|---|---|
| A1 (cross-section dup) | `2026-05-11-cross-section-dup-prefix-tolerance-spec.md` | HIGH |
| A2 (avatar leak into title) | folded into A1 spec (same root cause) | HIGH |
| A3 (intra-section paragraph dup) | `2026-05-11-intra-section-prose-dup-spec.md` | HIGH |
| A4 (shortcode boundary miss) | `2026-05-11-shortcode-line-boundary-spec.md` | HIGH |
| A5 (missing section rule) | covered by A1 fix; verify in tests | MED |
| A6 (wave tofu) | no spec — terminal font; documented only | LOW |

---

## Verification artefacts

Reproducer:
1. Replay this session log against the streaming renderer.
2. Assert: HANTASUS section appears exactly once. GEN Z section appears exactly once. IRAN trailing paragraph appears exactly once. No `:skull:` or `:thermometer:` literal substrings in rendered output. No leading 🐸/🎨 on titles.

Targeted test files to touch:
- `tests/tui/test_stream_cumulative_dedup.py` (SCP) — add A1/A2 regression
- `tests/tui/test_stream_content_dedup.py` (R-B1) — add A3 regression
- `tests/tui/test_esf_emoji_shortcode.py` (ESF) — add A4 boundary cases
