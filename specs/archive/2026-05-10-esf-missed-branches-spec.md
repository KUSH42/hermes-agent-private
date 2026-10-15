# Response Flow — ESF Missed Branches Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-10 HIGH-1 — `:alien:` and `:sick:` shortcodes rendered as literal in numbered-list news digest output (Matrix skin screenshot).
**Test file:** `tests/tui/test_emoji_shortcode_fallback.py` (extend) + new `TestMissedBranches` class
**Estimated tests:** 6

---

## Summary

`SHORTCODE_TO_UNICODE` already contains both `alien` and `sick` (registry.py:48,51). Substitution is wired into 3 sites in `response_flow.py` (1416, 1953, 2009) per project_esf memory. Audit caught two **additional** `_write_prose` call sites that bypass substitution:

- L1281 — `_clf.is_inline_code_label` branch (inline code-label flush)
- L1897 — `_emit_prose_line`-adjacent branch (else-branch when `_NUMBERED_LINE_RE` doesn't match)

When the model emits prose lines that route through either of these paths and contain `:shortcode:` tokens whose `name` is *not* in the image registry, the token survives as literal text. Fix: route both sites through the same substitution helper used by the other 3 wired sites.

Out of scope: changing `_substitute_unicode_shortcodes` semantics, adding new shortcodes, or revisiting registry vs. Unicode precedence (image still wins per existing contract).

---

## ESF-4 — Wire substitution into the two remaining `_write_prose` sites

### Problem

`hermes_cli/tui/response_flow.py:1277-1281`:

```python
block_ansi = apply_block_line(label)
inline_ansi = apply_inline_markdown(block_ansi)
plain = _strip_ansi(inline_ansi)
self._flush_pending_heading()
self._write_prose(Text.from_ansi(_normalize_ansi_for_render(inline_ansi)), plain)
```

`hermes_cli/tui/response_flow.py:1895-1897`:

```python
else:
    self._flush_code_fence_buffer()
    self._write_prose(Text.from_ansi(_normalize_ansi_for_render(inline_ansi)), plain)
```

Both call `_write_prose` with the raw `(rich_text, plain)` pair without first running `_substitute_unicode_shortcodes` and without the `_write_prose_inline_emojis(...) → False` fallback used elsewhere. Result: any `:name:` token whose `name` is absent from `self._emoji_registry` but present in `SHORTCODE_TO_UNICODE` survives as literal text.

The audit screenshot shows this in numbered list items 4 and 6 (`:alien:`, `:sick:`).

### Fix

Apply the same emoji probe + substitution steps used at L1415-1417 / L1952-1953 / L2008-2009. The final write step uses `_write_prose` instead of `_stash_or_commit_prose` because `block_result` is not in scope at either call site.

**L1281 site:** No inline-emoji probe. The line is a code label, not arbitrary prose; inserting `_write_prose_inline_emojis` here would risk silent line-drop via the NEP-3 trailing-emoji boundary path (which returns `True` and discards the line without writing). Instead, run `_substitute_unicode_shortcodes` unconditionally and call `_write_prose` directly:

L1277-1281 replacement:

```python
block_ansi = apply_block_line(label)
inline_ansi = apply_inline_markdown(block_ansi)
plain = _strip_ansi(inline_ansi)
rich_text = Text.from_ansi(_normalize_ansi_for_render(inline_ansi))
self._flush_pending_heading()
plain, rich_text = _substitute_unicode_shortcodes(plain, rich_text, self._emoji_registry)
self._write_prose(rich_text, plain)
```

**L1897 site:** Code-fence-buffer context; arbitrary prose routes here, so the full probe + substitution chain is appropriate. If `_write_prose_inline_emojis` returns `True`, it either wrote an image-span line or fired NEP-3 dedup — both outcomes are correct at this call site (matching the contract at the other 3 wired sites).

L1895-1897 replacement:

```python
else:
    self._flush_code_fence_buffer()
    rich_text = Text.from_ansi(_normalize_ansi_for_render(inline_ansi))
    if not self._write_prose_inline_emojis(rich_text, plain):
        plain, rich_text = _substitute_unicode_shortcodes(
            plain, rich_text, self._emoji_registry
        )
        self._write_prose(rich_text, plain)
```

### Behavior table

| Source line | Registry has name? | Unicode dict has name? | Before fix | After fix |
|-------------|--------------------|------------------------|------------|-----------|
| `( :alien: )` via L1281 | no | yes | literal `:alien:` | `👽` (substituted unconditionally) |
| `( :sick: )` via L1897 | no | yes | literal `:sick:` | `🤢` (substituted via probe False branch) |
| `:AlienPls:` via L1281 | yes | n/a | image | plain unchanged (registry guards in helper; no probe at this site) |
| `:zzznotreal:` via L1897 | no | no | literal `:zzznotreal:` | literal (unchanged — visibility) |
| `( 👽 )` via either site | n/a | n/a | `👽` | `👽` (unchanged) |

### Tests (6)

Add to `tests/tui/test_emoji_shortcode_fallback.py` in a new class `TestMissedBranches`:

- `test_inline_code_label_branch_substitutes_unicode_shortcode` — patch `self._clf.is_inline_code_label` to return an inline-label tuple `("Type", ":alien:")` (no trailing colon on value); call `process_line` and assert the captured `_write_prose` call receives plain containing `👽`, not `:alien:`.
- `test_inline_code_label_branch_keeps_image_registry_winner` — patch `self._clf.is_inline_code_label` to return `("Type", ":alien:")` with `alien` also in the emoji registry; assert `_write_prose` is called with plain still containing `:alien:` (substitution helper guards on registry ownership, so the token is left for the image renderer).
- `test_inline_code_label_branch_keeps_unknown_shortcode_literal` — patch `self._clf.is_inline_code_label` to return a tuple whose value contains `:zzznotreal:`; assert `_write_prose` called with original plain unchanged.
- `test_else_branch_after_buffer_flush_substitutes_unicode_shortcode` — call `_commit_prose_line` directly with `inline_ansi` whose plain contains `:sick:` and a non-numbered prefix; assert the captured `_write_prose` call receives plain containing `🤢`.
- `test_else_branch_after_buffer_flush_keeps_image_registry_winner` — registry has `sick` entry; `_write_prose_inline_emojis` is called and returns `True` (image-span write); assert `_write_prose` is NOT called (image path handles the write via `prose_log.write_inline`).
- `test_else_branch_after_buffer_flush_no_shortcodes_unchanged` — plain text with no `:` short-circuits cleanly (covers fast-path return at substitution helper L172); `_write_prose` called with original plain unchanged.

Tests use the existing `_FakeInput` / engine harness pattern from sibling tests in this file. No full app run.

---

## Implementation order

1. ESF-4 L1281 site — narrower scope, easier to assert with a unit-level engine harness.
2. ESF-4 L1897 site — depends on `_flush_code_fence_buffer` interaction; verify buffer state isn't corrupted by the new `_write_prose_inline_emojis` probe (probe must not mutate `_code_fence_buffer`).

Then update `~/.claude/skills/tui-development/SKILL.md` changelog: "ESF-4 — substitution call sites now 5 (was 3): L1281, L1416, L1897, L1953, L2009; future `_write_prose` additions must pre-substitute (L1281 pattern) or add probe+substitute chain (L1897 pattern), or be added to invariant audit."

---

## Test file layout

```python
# tests/tui/test_emoji_shortcode_fallback.py — APPEND

class TestMissedBranches:  # 6 tests
    # L1281 — inline code label branch
    def test_inline_code_label_branch_substitutes_unicode_shortcode(self): ...
    def test_inline_code_label_branch_keeps_image_registry_winner(self): ...
    def test_inline_code_label_branch_keeps_unknown_shortcode_literal(self): ...
    # L1897 — else-branch after _flush_code_fence_buffer
    def test_else_branch_after_buffer_flush_substitutes_unicode_shortcode(self): ...
    def test_else_branch_after_buffer_flush_keeps_image_registry_winner(self): ...
    def test_else_branch_after_buffer_flush_no_shortcodes_unchanged(self): ...
# Total appended: 6
```
