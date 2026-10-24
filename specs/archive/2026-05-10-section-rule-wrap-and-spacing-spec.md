# Response Flow — Section Rule Wrap + Spacing Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-10 MED-1 (no blank line between section header and following list item). HIGH-2 (literal `── TOP STORIES ──` wraps to two lines) is **deferred** — initial diagnosis was wrong (see SECT-1 below); needs a real reproduction before fixing.
**Test file:** `tests/tui/test_section_rule_wrap.py` (new)
**Estimated tests:** 13

---

## Summary

The model emits literal section headers as `── TOP STORIES ──` style text. In the audit screenshot (terminal ~190 cols), the first header wrapped at column ~7 (between `TOP` and `STORIES`) despite hundreds of free cells to the right, and the following numbered item rendered with no blank-line separation.

This spec covers:

1. **`_SECTION_RULE_RE` regex (foundation).** A module-level pattern that recognises section-rule lines (`──+ TEXT ──+` or `==+ TEXT ==+`). Required by SECT-2 below.
2. **Spacing (SECT-2).** When a committed prose line matches `_SECTION_RULE_RE`, insert one blank line before the next non-blank prose commit.
3. **Wrap (SECT-1) — DEFERRED.** Initial hypothesis (leaked `_list_cont_indent`) was rejected during review: the existing reset block at `response_flow.py` L1404 (`elif self._list_cont_indent and not block_result[0:1].isspace(): self._list_cont_indent = ""`) already clears the state because `─` is non-whitespace, and `_apply_cont_indent_ansi` at L1411/L2004 is gated by the locally-recomputed `list_ci` (not the persistent state field). The visible wrap symptom needs a real reproduction before a fix can be specified. Candidate causes to investigate: (a) `_get_prose_width()` returning a stale narrow value during early-stream render, (b) `apply_block_line` / `apply_inline_markdown` injecting linebreaks for em-dash sequences, (c) `RichLog` wrap behaviour on `Text.from_ansi` output at the actual panel width. A follow-up spec must include a captured log snippet + width measurement before proposing a fix.

Out of scope: replacing the literal `──` rule with a `PlainRule` widget (concept doc is FROZEN through 2026-05-11).

---

## SECT-1 — Section header wrap on full-width terminal (DEFERRED)

Initial hypothesis (leaked `_list_cont_indent`) was **rejected**. Evidence:

- `_dispatch_prose` at L1399-1403 already has an `elif` branch at L1404: `elif self._list_cont_indent and not block_result[0:1].isspace(): self._list_cont_indent = ""`. For `── TOP STORIES ──`, the first character `─` is non-whitespace → the existing branch already resets the state.
- `_apply_cont_indent_ansi` at L1411 (and L2004 in `_flush_block_buf`) is gated by `if list_ci:` where `list_ci = _detect_list_cont_indent(block_result)` is recomputed fresh from the **current** line. The persistent `self._list_cont_indent` field is never read for width adjustment on a non-list line.

Therefore, even if the persistent state were stale, the section header line would not have indent applied to it. The visible wrap (`── TOP\nSTORIES ──`) has a different upstream cause that this spec cannot pinpoint without instrumentation.

Action: open a follow-up audit/spec with one of:
- Captured ANSI dump of the offending stream segment + measured `_get_prose_width()` value at commit time.
- Repro test that emits the literal header into a width-known prose log and shows the wrap.

Candidate causes for the follow-up author's reference (non-binding — diagnosis must be redone with real evidence):
1. `_get_prose_width()` may return a small/default value during early stream before initial layout.
2. `apply_block_line` / `apply_inline_markdown` may inject ANSI codes that confuse downstream wrap measurement.
3. `RichLog.write_with_source` may itself wrap based on widget size, independent of pre-wrap.

The `_SECTION_RULE_RE` constant defined in the next section is the only SECT-1 artefact that ships with **this** spec; it is needed by SECT-2. No reset-site edits, no SECT-1 tests.

### Module-level constant (used by SECT-2)

Add alongside `_LIST_PREFIX_RE` at ~L92:

```python
_SECTION_RULE_RE = re.compile(
    r"^\s*(?:[─━═]{2,}|==+)\s+\S.*?\s+(?:[─━═]{2,}|==+)\s*$"
)
```

Note: `--+` (ASCII double-hyphen) is intentionally **excluded** — it collides with markdown setext H2 underlines and ordinary `--flag` text. Only Unicode box-drawing rules (`─━═`) and `==` count.

### Regex tests (4)

In `TestSectionRuleRegex`:

- `test_regex_matches_em_dash_rule` — `_SECTION_RULE_RE.match("── TOP STORIES ──")` truthy; `── lone ──` truthy.
- `test_regex_matches_other_variants` — `=== HEADER ===` truthy; `━━ X ━━` truthy.
- `test_regex_rejects_pure_rules_and_lists` — `── ──` falsy (no inner text); `────────` falsy (no inner whitespace-bounded text); `1. foo` falsy; `- bar` falsy; `── unmatched leading without trailing` falsy.
- `test_regex_rejects_ascii_dashes` — `-- some text --` falsy (ASCII `--` excluded by design).

---

## SECT-2 — Trailing blank after section rule

### Problem

In the audit screenshot, `── WILD STUFF ──` is followed immediately by `5. BOAT EXPLOSION ...` with no separator. Same for the top section. Section rules read as headings; readers expect one blank line below.

### Fix — flag set + consume at two commit chokepoints

Verified by code inspection at `hermes_cli/tui/response_flow.py`:

| Path | Commit site reached |
|------|---------------------|
| Normal prose: `_dispatch_prose` → `_commit_prose_line` → `_write_prose` (L1897) | `_commit_to_log` (L971) |
| Numbered-code buffered: `_commit_prose_line` → `_code_fence_buffer` → `_flush_code_fence_buffer` (L1886-1896) | `_commit_to_log` (L1931/1936) |
| Heading+rule combiner: `_emit_rule` with `_pending_heading` | `_commit_to_log` (L1972) |
| Horizontal rule: `_emit_rule` standalone | `_commit_to_log` (L1975) |
| Cite dim: `_render_cite_dim` → `_write_prose` | `_commit_to_log` (L971) |
| **Emoji prose (parallel path):** `_dispatch_prose` → `_write_prose_inline_emojis` (L1415, L1952, L2008) | **Bypasses `_commit_to_log`** — mutates `_log_texts/_log_plains/_logical_index` directly at L1570 (via `_apply_write_to_log`) or L1577-1580 |

So `_commit_to_log` is **not** universal. The emoji path is a second commit chokepoint and must carry its own copy of the set/consume hook. Two sites:

**Site 1 — `_commit_to_log` (L855).** Add re-entry-guarded set/consume:

```python
# in __init__ (alongside other R-B1 state):
self._section_rule_pending_blank: bool = False
self._injecting_section_blank: bool = False  # re-entry guard

# in _reset_log_state (L846), append:
self._section_rule_pending_blank = False
self._injecting_section_blank = False

# at top of _commit_to_log (L855), BEFORE self._prose_log.write_with_source(...):
if (self._section_rule_pending_blank
        and not self._injecting_section_blank
        and plain.strip()
        and self._logical_index > 0):
    self._section_rule_pending_blank = False
    self._injecting_section_blank = True
    try:
        self._commit_to_log(Text(""), "")
    finally:
        self._injecting_section_blank = False
elif self._section_rule_pending_blank and not plain.strip():
    # source-supplied blank already satisfies separator; consume flag without injecting
    self._section_rule_pending_blank = False

# at end of _commit_to_log (after self._assert_log_invariant), BEFORE return:
if _SECTION_RULE_RE.match(plain.rstrip()):
    self._section_rule_pending_blank = True
```

**Site 2 — `_write_prose_inline_emojis` (L1508).** Insert the SAME consume block immediately after the `if not found_image: return False` early return at L1558 and before `self._flush_pending_heading()` at L1563. Use `_commit_to_log` (NOT a recursive call into `_write_prose_inline_emojis`) for the injected blank so the empty-string commit takes the universal path and doesn't try to render zero emoji spans:

```python
# inside _write_prose_inline_emojis, right after `if not found_image: return False` and before `self._flush_pending_heading()`:
if (self._section_rule_pending_blank
        and not self._injecting_section_blank
        and plain.strip()
        and self._logical_index > 0):
    self._section_rule_pending_blank = False
    self._injecting_section_blank = True
    try:
        self._commit_to_log(Text(""), "")
    finally:
        self._injecting_section_blank = False
elif self._section_rule_pending_blank and not plain.strip():
    self._section_rule_pending_blank = False
```

The arming block at end-of-`_commit_to_log` is sufficient on its own to cover the emoji path's possible *arming* — an emoji-bearing section rule like `── 🔥 BREAKING 🔥 ──` flows through `_write_prose_inline_emojis`, which DOES NOT go through `_commit_to_log` and therefore would not arm the flag. To handle this corner case, ALSO add an arming block at the end of `_write_prose_inline_emojis` (after L1581/the manual `_logical_index` increment, before L1583 callback fire):

```python
# at end of _write_prose_inline_emojis, after the L1577-1581 manual append branch (or after the L1570 _apply_write_to_log mutate branch — i.e. after either branch's commit), before `if self._prose_callback ...`:
if _SECTION_RULE_RE.match(plain.rstrip()):
    self._section_rule_pending_blank = True
```

Rationale for the guards:
- `_injecting_section_blank` — the recursive `_commit_to_log(Text(""), "")` would otherwise short-circuit on the `not plain.strip()` branch but still consume the flag we are mid-consume of; the explicit re-entry flag is clearer than relying on the empty-plain branch alone.
- `plain.strip()` (the *consume-with-injection* branch) — only inject a separator when the next line is non-blank.
- `not plain.strip()` (the *consume-without-injection* branch) — a source-supplied blank already separates; eat the flag silently to prevent double blanks on `── A ──`, source-blank, `1. foo` sequences.
- `self._logical_index > 0` — never inject a leading blank at the very start of a log/turn.
- Bypass of SCP-2 (`_guard_cumulative_prefix`) — the injected blank is committed directly via `_commit_to_log`, not `_write_prose`, so the SCP-2 tracking state (which can drop blank/prefix-slide lines at L933) never sees it.
- `_emit_rule` paths write plain text like `"---"` or `"<heading>\n---"` — these do NOT match `_SECTION_RULE_RE` (which requires `\s+\S.*?\s+` inner text), so they never arm the flag.
- Cite-dim text (`(unparseable CITE …)`) does not match `_SECTION_RULE_RE` either, so no spurious set.
- `_apply_write_to_log` (L880) rewrites the prose log by clearing it and re-emitting every entry in `_log_texts`/`_log_plains`. The injected blank entries committed by SECT-2 are stored in those lists, so late-arriving idempotent updates replay them faithfully — the blank survives a late rewrite.

#### Extensibility note

The regex character class `[─━═]` covers U+2500 (light), U+2501 (heavy), and U+2550 (double) box-drawing horizontals. If production logs surface other separator glyphs (e.g. `▬`, `▭`, `▰`, `━━`, etc.) used as section rules, extend the class. Re-running the model audit against the corpus is the right way to discover this.

### Behavior table

| Sequence (input) | Output (committed lines) | Final flag |
|------------------|--------------------------|------------|
| `── A ──`, `1. foo`, `2. bar` | `── A ──`, `<blank>`, `1. foo`, `2. bar` | False |
| `── A ──`, `── B ──` | `── A ──`, `<blank>`, `── B ──` | True (next prose will eat blank) |
| `── A ──`, `<blank>`, `1. foo` | `── A ──`, `<blank>`, `1. foo` | False (no double blank — second blank consumes flag without injecting) |
| `1. foo`, `2. bar` | unchanged | False |
| (turn start) `── A ──` as very first line | `── A ──` | True, but no leading blank (guard: `_logical_index > 0`) |

### Tests (9)

- `test_section_rule_inserts_blank_before_next_prose_line` — emit rule then prose via `_write_prose`; assert log entries in order: rule, blank, prose.
- `test_section_rule_inserts_blank_before_emoji_line` — emit rule, then a line containing `:smile:` routed through `_write_prose_inline_emojis`; assert blank precedes the emoji line (covers the parallel commit path).
- `test_section_rule_inserts_blank_before_numbered_buffer_flush` — emit rule, then `1 | def foo()` (matches `_NUMBERED_LINE_RE` → buffered → `_flush_code_fence_buffer` → `_commit_to_log`); assert blank precedes the flushed line.
- `test_section_rule_does_not_double_blank_when_source_already_blank` — emit rule, source blank, prose; assert exactly one blank between rule and prose, that the surviving blank is the **source-supplied** one (not an injected one), and that the flag was consumed by the source blank (no injection fired).
- `test_consecutive_section_rules_get_blanks_between` — emit two rules back-to-back; assert blank between them, flag still True after second, and `_injecting_section_blank` returned to False after each injection.
- `test_section_rule_at_turn_start_no_leading_blank` — defence-in-depth: preset `_logical_index = 0` and `_section_rule_pending_blank = True`; commit a non-blank prose line; assert NO blank injected. The configuration is not reachable by the current code (every arming path also increments `_logical_index` to at least 1 before the next commit), but the guard exists in case a future change exposes a path that arms without committing, so the test locks the guard in place rather than locking an observable production state.
- `test_section_rule_blank_survives_late_rewrite` — emit rule, prose; assert blank present; then call `_apply_write_to_log(prose_idx, replacement_text)` to simulate a late-arriving idempotent update on the prose line; assert blank still present after the clear+rewrite loop in `_apply_write_to_log` (proves injected blanks live in `_log_texts`/`_log_plains` and survive replays).
- `test_section_rule_pending_flag_reset_on_log_state_reset` — set flag True, call `_reset_log_state`, assert flag and re-entry guard both False (prevents cross-turn leak).
- `test_section_rule_blank_bypasses_scp2_tracking` — preset `_guard_tracking = True` and `_guard_last_plain = "── A ──"`; emit rule then prose; assert blank still committed (i.e. SCP-2 backward-prefix-slide rule at L933 did not drop it, because the injected blank goes through `_commit_to_log` directly, bypassing `_guard_cumulative_prefix`).

---

## Implementation order

1. Add `_SECTION_RULE_RE` constant at module level (~L92) + the 4 regex tests.
2. Implement SECT-2 flag set/consume at `_commit_to_log` + reset in `_reset_log_state` + 8 spacing tests.

No `~/.cache/hermes/tte` clear required: section-rule classification does not touch TTE strip caches.

---

## Test file layout

```python
# tests/tui/test_section_rule_wrap.py

class TestSectionRuleRegex:   # 4 tests (regex foundation)
    ...
class TestSectionRuleSpacing: # 9 tests (SECT-2)
    ...
# Total: 13 tests
```

All tests use a directly-instantiated `ResponseFlowEngine` with a `_FakeInput`-style log proxy. No full app run.
