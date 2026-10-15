# Render — Emoji Shortcode Leak + Numbered-List Indent Drift

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-17 (screenshot 04:13) — `:alien:` / `:sick:` literal leak; item 2 bullet indent drifts by 2 cols when title contains smart quotes
**Test files:** `tests/tui/test_emoji_shortcode_fallback.py` (extend), `tests/tui/test_markdown_typography.py` (extend)
**Estimated tests:** 7

---

## Summary

Two independent rendering defects in the same markdown→Rich pipeline (`hermes_cli/tui/response_flow.py`):

1. **RND-1 — Shortcode leak.** `:alien:` and `:sick:` reach the user as literal `:name:` text even though both are present in `emoji_registry.shortcode_to_unicode`. Root cause: `_substitute_unicode_shortcodes()` early-skips any shortcode the image registry claims, but the downstream image-substitution path is mutually exclusive with the prose path — it never runs at call sites where `_substitute_unicode_shortcodes` is invoked. The skip is therefore incorrect for all 10 call sites.
2. **RND-2 — Continuation indent drift.** Sub-bullets under a numbered list item whose title contains smart quotes (`"…"`, `'…'`) are indented ~2 cols further than sub-bullets under items without quotes. `_detect_list_cont_indent` already derives indent from ASCII prefix groups (`len()` not `cell_len()`), so the divergence is in `_apply_cont_indent_ansi` or upstream ANSI encoding. Investigation step gates fix choice.

Both are user-visible content corruption in assistant output. Grouped because they share the same file and the same renderer-pipeline review surface; separate ISSUE IDs keep rollback independent.

---

## RND-1 — Image-claimed shortcodes leak as literal text

### Problem

`hermes_cli/tui/response_flow.py:181-222`:

```python
def _substitute_unicode_shortcodes(plain, rich_text, registry):
    ...
    for m in matches:
        name = m.group(1).lower()
        if registry is not None and registry.get(name) is not None:
            continue  # image registry owns this token   <-- LEAK SITE
        glyph = shortcode_to_unicode(name)
        ...
```

The skip is intended as "image renderer will paint the glyph later." In practice the image render path (`_write_prose_inline_emojis`) and the prose path that calls `_substitute_unicode_shortcodes` are **mutually exclusive**: every call site of `_substitute_unicode_shortcodes` is either in the prose branch (image path returned False/early-exited) or in a non-image context (heading, code block, footnote). There is no reachable execution path where both `_write_prose_inline_emojis` *succeeds* and `_substitute_unicode_shortcodes` runs. The skip is therefore dead-wrong: it prevents unicode substitution for image-claimed names in contexts where no image will ever be rendered.

Screenshot evidence: item 4 "( :alien: )" and item 6 "( :sick: )" render as literal colon-form while Unicode-only shortcodes in the same digest (🧟, 🥗, 🛸) render fine — confirms the split is image-claimed vs. unicode-only.

### Fix

Drop the `continue` that skips image-claimed shortcodes. Always attempt unicode substitution:

```python
def _substitute_unicode_shortcodes(plain, rich_text, registry):
    ...
    for m in matches:
        name = m.group(1).lower()
        # Do NOT skip image-claimed names: prose call sites are mutually exclusive
        # with _write_prose_inline_emojis, so no image renderer will overwrite.
        glyph = shortcode_to_unicode(name)
        if glyph is None:
            continue  # unknown shortcode; leave literal
        ...
```

The `registry` parameter must remain in the function signature for API compatibility — all 10 call sites pass `self._emoji_registry`. It is not used elsewhere in the function body after this change; only the `continue` branch is removed.

All 10 call sites are prose-path or non-image contexts. No call-site changes are needed; all callers pass `self._emoji_registry` as before:

- Line 1257 (`_flush_pending_heading`)
- Line 1394 (`_render_cite_dim`)
- Line 1555 (prose emit)
- Line 1717 (prose emit, after image-path check returned False)
- Line 2117 (footnote defs)
- Line 2279 (ANSI block fallback)
- Line 2319 (ANSI block fallback multi-line)
- Line 2328 (ANSI block fallback single-line)
- Line 2346 (prose emit)
- Line 2424 (nested prose emit)

### Tests to update

`tests/tui/test_emoji_shortcode_fallback.py` — audit all tests whose name or docstring implies "image registry wins":

1. `TestSubstitution.test_image_registry_wins_over_unicode_table` (line ~68) — calls `_substitute_unicode_shortcodes` directly with `_FakeRegistry({"bug"})` and asserts token stays as `:bug:`. **Must update:** assertion inverts; change to `assert new_plain == '🐛'` and update name/docstring.
2. `test_inline_code_label_branch_keeps_image_registry_winner` (line ~268) — calls `_dispatch_normal_state` which routes through the is_inline_code_label branch to `_substitute_unicode_shortcodes` indirectly (not a direct call). **Must update:** assertion inverts; rename to `test_inline_code_label_branch_substitutes_image_claimed_shortcode`; update docstring to `"""image-claimed shortcode is substituted via unicode table when the image path is not reached."""`
3. `test_else_branch_after_buffer_flush_keeps_image_registry_winner` (line ~299) — exercises `_commit_prose_line` + `_write_prose_inline_emojis`, not `_substitute_unicode_shortcodes` directly. `_write_prose_inline_emojis` short-circuits to `True` (image path ran), so `_write_prose` is never called and `_substitute_unicode_shortcodes` is never reached. **Unaffected by this fix** — the registry-wins assertion there tests a different mechanism. No update required; confirm by running it before the code change.

### Tests (4)

In `tests/tui/test_emoji_shortcode_fallback.py`, class `TestImageClaimedFallback`:

- `test_image_claimed_shortcode_substituted_in_prose` — call `_substitute_unicode_shortcodes` with an image registry that claims `"alien"`, assert output contains 👽 not `:alien:`
- `test_image_claimed_shortcode_sick_substituted` — same for `"sick"`, assert 🤢 or equivalent unicode glyph not `:sick:`
- `test_unicode_only_shortcode_substitutes` — `:fire:` (not image-claimed) still substitutes to 🔥
- `test_screenshot_repro_alien_sick_render_unicode` — call `_substitute_unicode_shortcodes(plain, Text(plain), _FakeRegistry({"alien", "sick"}))` with a `plain` string containing `":alien:"` and `":sick:"`; assert the returned `plain` contains neither `:alien:` nor `:sick:` (verifies the fix for the exact shortcodes from the audit screenshot)

Use `_FakeRegistry` stubs from the existing test file.

---

## RND-2 — Numbered-list sub-bullet indent grows when title contains smart quotes

### Problem

Screenshot shows items 1, 3, 4 with sub-bullets at column ~6 and item 2 sub-bullets at column ~8. Item 2 is the only one whose title contains smart-quote chars (`"Trump is 'bored' …"`). All four titles use single-digit numerals, so `_MD_OL_RE` prefix length is identical.

`_detect_list_cont_indent` (`response_flow.py:493`) derives OL indent as `len(m.group(1)) + len(m.group(2)) + 2` — pure `len()` on ASCII prefix groups, no `cell_len()` on the title group. This function is not the bug surface.

The divergence must be in `_apply_cont_indent_ansi` (line 547) or upstream: `apply_inline_markdown` encodes the title as ANSI before `_apply_cont_indent_ansi` splits on spaces. If smart quotes change the ANSI byte sequence at word boundaries, `cell_len(strip_ansi(word))` at the wrap site may see different word widths, silently growing the derived indent for wrapped continuation lines.

**Investigation step (required before fixing):** Write a test that calls `apply_block_line` + `apply_inline_markdown` on a plain title (`"1. plain title\n"`) and a smart-quoted title (`'2. “quoted title”\n'`), feeds both through `_apply_cont_indent_ansi` with a forced narrow width, and compares the visual column of the second line's leading space. If they differ, dump `list(line.split(' '))` after `strip_ansi` for each word to locate where the extra width enters. The fix site is where `strip_ansi` leaves residue or where a quote character causes `cell_len` to over-count.

### Fix

Two candidate fixes, confirmed after investigation:

**Fix A:** Not applicable — `_detect_list_cont_indent` at line 500 already derives OL indent as `" " * (len(m.group(1)) + len(m.group(2)) + 2)` (pure ASCII `len()`, no `cell_len()`). If the investigation test passes (identical indent for plain vs. smart-quoted titles), the bug is downstream.

**Fix B (if `_apply_cont_indent_ansi` diverges — expected outcome):** The function must not silently recompute the indent from rendered word widths. Ensure the `indent` parameter is applied verbatim as the continuation prefix for wrapped lines, without adjustment from first-word measurement. Strip any logic that modifies `indent` based on rendered content.

**Fix C (if Fix B does not resolve the divergence):** The upstream source is `apply_inline_markdown` — inspect its ANSI output for plain vs. smart-quoted titles to determine whether it emits different escape sequences around quote characters that affect word boundaries. The next investigation target is `list(ansi_output.split(' '))` for each line: if the split produces different word counts or trailing ANSI residues for quoted titles, the fix is to `strip_ansi` before splitting, not inside `cell_len`.

In all cases the regression guard is identical output indent for plain vs. smart-quoted titles at the same nesting depth.

### Tests (3)

Import `_detect_list_cont_indent` and `_apply_cont_indent_ansi` from `hermes_cli.tui.response_flow` (module-level functions, not methods). Do not look for these in `agent.rich_output`.

In `tests/tui/test_markdown_typography.py`, class `TestQuotedTitleIndent`:

- `test_continuation_indent_plain_vs_quoted_title_identical` — call `_detect_list_cont_indent` on `”1. plain\n”` and `'2. “quoted”\n'`, assert returned indent strings are byte-identical (investigation step — also retained as a permanent regression guard that `_detect_list_cont_indent` continues to use ASCII len; expected count of 7 tests already includes this as test #5)
- `test_apply_cont_indent_does_not_grow_with_quote_in_title` — render a 2-line wrapped bullet under each title kind, assert second line starts at the same column; measure column as `len(strip_ansi(line)) - len(strip_ansi(line).lstrip())`
- `test_screenshot_repro_item2_bullets_align_with_other_items` — feed the four numbered-list items from the screenshot through the prose render path, assert all sub-bullets in items 1/2/3/4 begin at the same column (measured by `len(strip_ansi(line)) - len(strip_ansi(line).lstrip())` on each continuation line)

---

## Implementation order

1. **RND-2 investigation first** — write `test_continuation_indent_plain_vs_quoted_title_identical` and run it. If it passes (identical indent for plain vs. quoted titles), `_detect_list_cont_indent` is not the bug surface — investigate `_apply_cont_indent_ansi` per Fix B. If it fails unexpectedly, re-examine `_detect_list_cont_indent` before proceeding. No production code change yet.
2. **RND-2 fix** — apply B or C per investigation (Fix A is pre-ruled-out; `_detect_list_cont_indent` already uses ASCII `len()`). Land with the 3 RND-2 tests.
3. **RND-1 fix + test updates in one commit** — update the two existing tests that assert the old (broken) behaviour AND drop the `continue` skip in `_substitute_unicode_shortcodes` AND add the 4 new RND-1 tests in a single commit. Never split test updates from the code fix; they must land together or CI will be red on the intermediate commit.

---

## Test file layout

```python
# tests/tui/test_emoji_shortcode_fallback.py — extend
class TestImageClaimedFallback: ...   # 4 tests (RND-1)
# (update 2 existing tests: test_image_registry_wins_over_unicode_table, test_inline_code_label_branch_keeps_image_registry_winner)

# tests/tui/test_markdown_typography.py — extend
class TestQuotedTitleIndent: ...      # 3 tests (RND-2)
# Total: 7 tests (4 new + 3 new), 2 updated
```

All tests use direct function calls; no mounted app required. Use `_FakeRegistry` / `_FakeProseLog` stubs from `test_emoji_shortcode_fallback.py` for RND-1.

---

## Out of scope

- Rewriting the image-render pass scheduling. RND-1 fix is contract-level only.
- Generalising shortcode handling to all `:name:` patterns including unknown ones (existing behaviour of leaving unknown literals intact is intentional per code comment line 188-189).
- Touching `_substitute_unicode_shortcodes` performance (regex pre-pass already gates the slow path).
