# Tool Block Visual + Body Renderer Cleanup (SPEC-TBV)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** TB-3..16 (TB-1, TB-2 covered by SPEC-DSR; TB-9 wording covered by SPEC-VOC)
**Test file:** `tests/tui/test_tool_block_visual.py`
**Estimated tests:** ~20
**Concept doc:** `docs/concept.md` v3.6 — bug-fix class. Single-source-of-truth principle (already in concept) applied to redundant signals.

---

## Summary

Tool block subsystem is correctness-converged. Remaining issues are visual: redundant signal stacking (shell exit shown three times), opaque target identifiers (browser action shows `ref=e23` not the element label), tier-mismatched microcopy (`as json` and `~json` look identical), and density-drifted format strings.

This spec applies a single-source-of-truth pass to redundant signals and a glyph-tiering pass to the stall escalation surface.

---

## TBV-1 — Browser action body prefers `element` label over `ref` (TB-3)

### Problem

`body_renderers/browser_navigate.py:133-140` — `target = data.get("element") or data.get("ref") or data.get("key") or data.get("text","")[:40]`. Most MCPs send both; opaque `ref` ID wins over human label.

### Fix

```python
element = data.get("element")
ref = data.get("ref")
if element:
    label = element
    suffix = f" (ref={ref})" if ref else ""
else:
    label = ref or data.get("key") or data.get("text","")[:40] or "?"
    suffix = ""
target_text = Text(label) + Text(suffix, style="dim")
```

Failure path also includes target (even if `ref`-only). Failure rendering: when the action fails, include the resolved target label in the error message body: `f'Failed to click {label}: {error_detail}'`.

### Tests

- `test_browser_action_prefers_element_over_ref`
- `test_browser_action_dims_ref_suffix`
- `test_browser_action_failure_shows_target`

---

## TBV-2 — Stall escalation header glyph tiers with the level (TB-4)

### Problem

Microcopy tiers `⚠ stalled? → ⚠ likely failed → ✕ no response`. Header gutter stays at `◌` for all three.

### Fix

Replace `_stall_glyph_active: bool` with `_stall_level: StallLevel | None`. Map:

| Level | Glyph | Style |
|---|---|---|
| None / OK | (none) | — |
| SOFT | `◌` | dim warning |
| LIKELY | `⚠` | bold warning |
| DEAD | `✗` | bold error |

(Glyphs `◌ ⚠ ✗` are inline literals here; align with `constants.py` once SPEC-DSR lands.)

**Ownership:** `StreamingToolBlock` already tracks `self._stall_level: StallLevel` (at `_streaming.py`). `ToolHeader` currently has `self._stall_glyph_active: bool = False` (at `_header.py:141`). Replace the bool field with `_stall_level: StallLevel | None = None` on `ToolHeader`. `StreamingToolBlock` updates it by calling `self._header.set_stall_level(level)` (a new method) instead of `self._header._stall_glyph_active = ...` (lines 720, 723 of `_streaming.py`).

Mapping:
```python
glyph, style = {
    StallLevel.NONE: (None, ""),
    StallLevel.SOFT: ("◌", "dim warning"),
    StallLevel.LIKELY: ("⚠", "bold warning"),
    StallLevel.DEAD: ("✗", "bold error"),
}.get(_stall_level or StallLevel.NONE, (None, ""))
```

### Tests

- `test_stall_glyph_soft_dim`
- `test_stall_glyph_likely_bold_warn`
- `test_stall_glyph_dead_bold_err`

---

## TBV-3 — Snapshot truncation message anchors ratio (TB-5)

### Problem

`body_renderers/browser_snapshot.py:96, 165`. Text snapshot reports `… N more lines`; tree snapshot `… N more nodes`. Visually identical, semantically different.

### Fix

Use `format_truncation(kept, total, unit)` from `hermes_cli/tui/tool_blocks/_shared.py:766-771` (already implemented by SPEC-VOC). Append shape annotation:

```python
shape = "tree" if is_tree else "text"
return format_truncation(kept, total, f"{shape} nodes" if is_tree else "lines")
```

Result: `200/300 lines (100 truncated)` or `15/40 tree nodes (25 truncated)`.

### Tests

- `test_snapshot_text_uses_lines_unit`
- `test_snapshot_tree_uses_nodes_unit`

---

## TBV-4 — Shell exit single source of truth (TB-6)

### Problem

Header `exit 1` chip + body `── exit 1 ──` rule + body `! ` stderr gutter = three signals. `exit 0` chip suppressed when hero present → silent success indistinguishable from no exit code captured.

### Fix

- Drop the body `── exit N ──` rule (`body_renderers/shell.py:44-51`) when header chip is present.
- Keep stderr `! ` gutter (different channel: stream marker, not status).
- Always emit `ok 0` chip in header when an explicit `exit_code=0` is captured (versus `exit_code=None`). The 'ok 0' chip is rendered in `_header.py` via `_set_exit_chip(code=0, style='dim success')` (same mechanism as error chips). Format: `✓ ok`.

### Tests

- `test_shell_failure_no_duplicate_exit_rule`
- `test_shell_exit_code_zero_emits_ok_chip`
- `test_shell_exit_code_none_no_chip`

---

## TBV-5 — Diff summary canonical format across density (TB-7)

### Problem

`body_renderers/diff.py:545-553` — COMPACT shows `3 files · +12/-4`; DEFAULT shows `3 file(s) · +12 −4`. Different separator, different minus sign, pluralisation marker, different whitespace.

### Fix

Single format `f"{files} files · +{plus} −{minus}"` (Unicode `−` U+2212, no `(s)`). COMPACT uses the same format `f'{files} files · +{plus} −{minus}'` (Unicode `−` U+2212) without extra whitespace. The `/` separator and ASCII `-` in COMPACT are removed.

### Tests

- `test_diff_summary_format_compact`
- `test_diff_summary_format_default`
- `test_diff_summary_uses_unicode_minus`

---

## TBV-6 — Override vs prediction visual disambiguation (TB-8)

### Problem

`_header.py:508-522` — `as json` (user override, persistent) and `~json` (classifier prediction, transient) both dim italic, indistinguishable.

### Fix

- Override: `[as json]` — bracketed, accent dim italic.
- Prediction: `~json` — bare, dim only.

Add a `kind: Literal["override","predict"]` parameter to the chip rendering at `_header.py:508-524`. Pass `kind='override'` when rendering override, `kind='predict'` for prediction.

### Tests

- `test_kind_override_chip_bracketed`
- `test_kind_predict_chip_bare`
- `test_chips_distinguishable_by_style`

---

## TBV-7 — TurnWarningBanner with count + jump (TB-9 mechanics; VOC-6 covers wording)

### Problem

`widgets/turn_warning_banner.py:16` is a one-shot static string; no link to abandoned blocks.

### Fix

An abandoned block is any `StreamingToolBlock` whose `_is_complete=False` at the time a new turn begins. `OutputPanel` collects their widget IDs in `_abandoned_block_ids: list[str]` during `new_message()` by iterating mounted `StreamingToolBlock` children and checking `_is_complete`. The `w` binding is a new action `action_jump_to_abandoned` added to `OutputPanel`.

Banner reactive `count: int`. Binding `w` (when banner visible) scrolls to first abandoned panel via `screen.scroll_to_widget`.

Wording delegated to SPEC-VOC VOC-6.

### Tests

- `test_banner_renders_count`
- `test_w_binding_scrolls_to_abandoned`
- `test_banner_no_jump_when_no_abandoned`

---

## TBV-8 — JSON truncation marks structural state (TB-10)

### Problem

`body_renderers/fallback.py:47-49` truncates at line N; cut may be mid-array. Syntax highlighter sees unclosed bracket; user has no indicator.

### Fix

When truncating JSON at line N, detect bracket depth at cut point. Append a Python comment as the last item: `'  # ... truncated mid-{type} ({n} more lines)'`. The Syntax highlighter treats `#` as a comment so the bracket mismatch is suppressed. Use `format_truncation(kept, total, 'lines')` for the `(n more lines)` portion.

### Tests

- `test_json_truncation_clean_close`
- `test_json_truncation_mid_array_marker`
- `test_json_truncation_mid_object_marker`

---

## TBV-9 — Empty result: header glyph only, body owns the sentence (TB-11)

### Problem

`_header.py:434-436` renders `○ filename …  —` for empty results, AND `body_renderers/empty.py:14-22` renders `Empty file / No output / …`. Two adjacent vocabularies.

### Fix

Drop the `—` em-dash hero in `_header.py:438` (the `tail_segments.append(('hero', Text(' —', style='dim')))` line for empty results only, not the error/success hero variants). Header keeps the `○` glyph only; body sentence owns content.

### Tests

- `test_empty_header_no_em_dash`
- `test_empty_body_keeps_sentence`

---

## TBV-10 — Diff hunk affordances removed from inline summary (TB-12)

### Problem

`body_renderers/diff.py:188-191, 319-321` — every collapsed hunk shows `(c to copy · space to expand)`. With 5 hunks, "space to expand" repeats 5 times. Global hint row already owns affordances.

### Fix

Drop affordance text from `_collapsed_hunk_hint`; keep `@@ ctx · +N lines`. Both occurrences — at `diff.py:188-189` (function `_collapsed_hunk_hint`) and `diff.py:320-321` (class `CollapsedHunk.__init__`) — should have the affordance text removed.

### Tests

- `test_diff_hunk_summary_no_affordance_text`
- `test_diff_global_hint_row_unchanged`

---

## TBV-11 — Browser console level column wide enough for "warning" (TB-13)

### Problem

`body_renderers/browser_console.py:76` `f"{level:7} "` — `warning` is 7 chars exact, padding invisible.

### Fix

Use mixed icon+word format: `! warn`, `i info`, `✗ err` with a single space separator. Drop the `f'{level:7} '` padding. This satisfies TBV-14 (accessible mode) by retaining the word label.

### Tests

- `test_console_level_icons`
- `test_console_alignment_consistent`

---

## TBV-12..14 — LOW

- **TBV-12 (TB-14)** — MCP fallback omits "server" segment when `parts < 3` rather than mislabel.
- **TBV-13 (TB-15)** — `trace queued` chip uses `accent_dim` not warning; or prepends `⏳`.
- **TBV-14 (TB-16)** — Accessible mode emits `[OK]/[ERR]/[..]` text labels with no colour reliance.

---

## Out of scope

- Glyph registry consolidation (SPEC-DSR).
- Microcopy verb selection (SPEC-VOC).
- Thinking widget / nameplate (SPEC-STR).

## Rollout

Single PR; ~20 tests. If `_stall_level` plumbing (TBV-2) touches >5 files, split.
