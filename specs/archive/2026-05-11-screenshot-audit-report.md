# TUI Screenshot Audit — 2026-05-11

**Sources:**
- `~/Pictures/Screenshot from 2026-05-11 17-53-30.png`
- `~/Pictures/Screenshot from 2026-05-11 17-53-52.png`

**Branch:** `feat/textual-migration`
**Auditor:** post-implementation review of news-browsing session (browser_snapshot, browser_scroll tool calls)

---

## Severity legend

- **HIGH** — broken contract, visible UX failure, layout corruption
- **MED** — degraded UX or duplicated info; user can still parse
- **LOW** — polish; not blocking

---

## A1 — `browser_snapshot` body renders raw single-line JSON dump (HIGH)

**Where:** both screenshots, `snap ✓ 8.1kb` and `snap ✓ 8.3kb` tool blocks.

**Symptom:** body shows
```
full: True
{"success": true, "snapshot": "- document:\n  - link \"Enable accessibility\" [ref=e1]:\n   - /url: \"#\"\n  - iframe\n  - link \"home page\" [ref=e2]:\n   - /url: /\n   - img \"AP L
```
— a single un-wrapped line of the raw JSON output that runs off the right edge with no soft-wrap, no truncation, no structured tree rendering.

**Likely cause:** `BrowserSnapshotRenderer.can_render` matches tool name in the frozenset `{"browser_snapshot"}` (`body_renderers/browser_snapshot.py:19,80`). The actual tool name in this trace is probably the MCP-namespaced variant (e.g. `mcp__playwright__browser_snapshot` or similar) so the structured renderer never fires, and a generic JSON/raw fallback dumps the payload verbatim. The fallback also doesn't soft-wrap.

Additionally: when the JSON's `snapshot` field is a **string** (a pre-formatted a11y text tree, as in this trace) rather than a dict, `_walk_tree` would crash on `node.get(...)` even if the renderer did match — so the renderer has a second bug (only handles dict-shaped snapshot trees, not string ones).

**Impact:** primary view of `browser_snapshot` results is unreadable garbage that wrecks the visual frame and obscures any prose around it.

---

## A2 — `browser_scroll` body shows both parsed kv and raw JSON (MED)

**Where:** screenshot 17-53-30 and 17-53-52, both `scroll ✓ 37b` blocks.

**Symptom:**
```
direction: down
{"success": true, "scrolled": "down"}
```
The body renderer (or the fallback) emits **both** a parsed kv summary line *and* the raw JSON object — same info twice. The result is small enough that nothing overflows, but the duplication is sloppy.

**Likely cause:** body renderer for browser_scroll (or its fallback) renders summary + raw side-by-side instead of either-or. Possibly an args-vs-output collision: `direction: down` is the **argument** and `{...}` is the **output** result, both surfaced in the same body without a separator/label.

---

## A3 — Cross-section heading duplicated back-to-back (HIGH)

**Where:** screenshot 17-53-52, after `Reasoning` chip:
```
🚨 THE HOT GOSS — MONDAY MAY 11, 2026 🚨
🚨 THE HOT GOSS — MONDAY MAY 11, 2026
```

**Symptom:** identical heading line rendered twice consecutively (one with both leading and trailing 🚨, one with only leading 🚨). CSDP cross-section dedup ring (`_dup_body_ring`, maxlen=8, min=40) should have caught this but apparently the trailing-emoji variant slipped past the normalised-form match.

**Likely cause:** CSDP normaliser does not strip **trailing** emoji shortcodes / emoji glyphs before computing the dedup key, so `🚨 THE HOT GOSS — MONDAY MAY 11, 2026 🚨` and `🚨 THE HOT GOSS — MONDAY MAY 11, 2026` hash to different keys. See memory `project_csdp_cross_section_dedup.md` and `project_ispd1_trailing_emoji_dedup.md` — ISPD-1 normalises trailing emoji at commit time but the dedup ring may run on a different key (raw vs normalised).

**Impact:** doubled headings on streaming output is the exact failure mode ISPD-1/CSDP/SCLB were chained to prevent — visible regression.

---

## A4 — Orphan horizontal rule `____` after duplicated heading (LOW)

**Where:** screenshot 17-53-52, just below the duped heading.

**Symptom:** a short `____` underscore run rendered on its own line, looks like a partial / dropped horizontal rule. Probably a markdown `---` or `___` rule that got partially eaten by the dedup pass — or the heading-rule grouping (R-A1 `_pending_heading` stash) misfired when the second heading was committed.

---

## A5 — Orphan `↓ scrolled` microcopy fragment (MED)

**Where:** screenshot 17-53-30, line above the composer / status bar:
```
↓ scrolled
F1 help · ^F search · / cmd · ^J session
```

**Symptom:** `↓ scrolled` appears as a standalone line in the response stream, immediately before the composer footer. This looks like a tool microcopy / status echo (probably a stall-coalesce or browser_scroll affordance string) that leaked into the prose stream instead of being attached to its tool block footer.

**Likely cause:** a microcopy producer (stall escalation, scroll-progress chip, or similar) writes into the response RichLog instead of into the tool block's footer slot when the tool block has already been committed/closed.

---

## A6 — Tool affordance row attached to wrong / unintended block (MED)

**Where:** screenshot 17-53-30, between the `scroll` block and the next user message:
```
  o open url     c copy body

 Enter toggle  c copy  * all  F1
```

**Symptom:** the per-block action row (`o open url   c copy body`) plus the global bindings row (`Enter toggle  c copy  * all  F1`) renders below the `scroll` block. Two issues:
1. `o open url` is irrelevant for a `browser_scroll` body (there's no URL in the body).
2. The affordance row sits *between* one tool block and the next user message, which makes it ambiguous which block it belongs to — depending on selection state it can look like it's attached to the wrong block.

**Likely cause:** affordance resolver builds the row from a static per-kind list rather than from the actual body content; `o open url` should be gated on the body containing a URL token.

---

## A7 — Tool loop warning overflows right edge (MED)

**Where:** both screenshots, the dashed-underline `[Tool loop warning: idempotent_no_progress_warning; count=2; browser_snapshot returned the same result 2 times. Use the result already provided or change the query instead of repeating` — text runs off the right edge with no wrap.

**Likely cause:** warning line is rendered with `no_wrap=True` (probably to keep the dashed underline visually contiguous). Should soft-wrap with continuation indent.

---

## A8 — Tool body content not soft-wrapped to viewport (HIGH, root cause of A1/A7)

**Where:** every long body line in both screenshots.

**Symptom:** `snap` body, `scroll` body's raw JSON dump, and the tool-loop-warning all extend past the right edge with no wrap and no horizontal scroll affordance.

**Likely cause:** the streaming body printer for these renderer paths uses `no_wrap=True` `Text` objects or appends to a `RichLog` segment that's been measured against a wider width than the viewport. The structured renderers wrap correctly; the **raw-fallback path** (when a renderer doesn't match or its build raises) does not.

---

## Cross-cutting observations

1. **The root cause behind A1, A2, A7, A8 is likely the same fallback path**: when a body renderer doesn't match or raises, the system dumps the raw JSON payload as a single `Text(no_wrap=True)` line. Fixing the fallback to (a) soft-wrap and (b) pretty-print JSON would close all four. The structured browser_snapshot renderer is a separate fix (A1's matching bug + string-vs-dict handling).
2. **A3 indicates the CSDP / ISPD-1 / SCLB chain still has a gap.** The dedup key normaliser needs to strip both leading and trailing emoji glyphs (not just shortcodes) before comparing.
3. **A5 and A6 share a root cause**: microcopy and per-block affordances need a single chokepoint that knows which tool block is the current write target, otherwise they leak into prose or attach to the wrong block.

---

## Proposed spec set

| Spec | Title | Severity | Issues addressed |
|------|-------|----------|------------------|
| **BRF-1** | Browser snapshot renderer hardening | HIGH | A1 |
| **TFB-1** | Tool body raw-fallback wrapping + pretty-print | HIGH | A1 (partial), A2, A7, A8 |
| **CSDP-2** | CSDP dedup key strips trailing emoji glyphs | HIGH | A3, A4 |
| **MCL-1** | Microcopy leak into prose stream | MED | A5 |
| **AFF-1** | Per-block affordance row gated on body content | MED | A6 |

Specs are drafted as separate files in `/home/xush/.hermes/` (see filenames at bottom of each section below). All are DRAFT; all target `feat/textual-migration`.

---

## Implementation order

1. **TFB-1 first** — closes the most-visible HIGH (A1/A8) and unblocks reading the screenshots in any future audit. Surgical: one fallback path.
2. **CSDP-2** — small change, closes a clear regression of an already-shipped fix.
3. **BRF-1** — structured renderer fix; depends on TFB-1 being in so the regression test doesn't have to assert against the broken fallback.
4. **MCL-1**, **AFF-1** — polish; can land independently.

---

## Files written

- `/home/xush/.hermes/2026-05-11-screenshot-audit-report.md` (this file)
- `/home/xush/.hermes/2026-05-11-brf1-browser-snapshot-renderer-spec.md`
- `/home/xush/.hermes/2026-05-11-tfb1-tool-fallback-body-spec.md`
- `/home/xush/.hermes/2026-05-11-csdp2-trailing-emoji-dedup-spec.md`
- `/home/xush/.hermes/2026-05-11-mcl1-microcopy-leak-spec.md`
- `/home/xush/.hermes/2026-05-11-aff1-affordance-gating-spec.md`
