# response_flow — Emoji Shortcode Unicode Fallback Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Audit screenshot 2026-05-10 — items 4 (`:alien:`) and 6 (`:sick:`) rendering as literal text instead of glyphs
**Test file:** `tests/tui/test_emoji_shortcode_fallback.py`
**Estimated tests:** 13

---

## Summary

Model output mixes raw Unicode emoji glyphs and `:shortcode:` tokens. Today the shortcode path only renders if the name exists in the image-based `EmojiRegistry`; otherwise the literal `:name:` text leaks into the rendered prose. This spec adds a Unicode-glyph fallback table consulted *after* the image registry misses, so any common shortcode resolves to a Unicode codepoint even when no inline image is registered. Unknown shortcodes are left untouched (visible) so missing coverage is detectable, not silently swallowed.

---

## ESF-1 — Unicode fallback table

### Problem

`hermes_cli/tui/response_flow.py:1491` iterates `_EMOJI_RE.finditer(plain)` and skips any match whose name is absent from the image registry (`if entry is None: continue`). When the entire line has zero image-registry hits, `_write_prose_inline_emojis` returns `False` and the caller writes the raw `Text` (with `:alien:` literal) to the prose log.

`hermes_cli/tui/response_flow.py:153` — `_EMOJI_RE = re.compile(r":([a-zA-Z0-9_-]+):")` — matches the token but no module owns the shortcode→Unicode mapping.

Audit screenshot 2026-05-10:
- Item 4: `( :alien: )` rendered literally; expected 👽 (`U+1F47D`)
- Item 6: `( :sick: )` rendered literally; expected 🤢 (`U+1F922`)
- Items 1,2,3,5,7,8 used raw Unicode in the model output and rendered correctly — confirms the renderer's Unicode path is fine; only the shortcode path is broken.

### Fix

Add a curated `SHORTCODE_TO_UNICODE: dict[str, str]` table to `hermes_cli/tui/emoji_registry.py` (top-level, alphabetised). Initial set covers the shortcodes the model most commonly emits — see ESF-2 table.

Expose a single resolver:

```python
# emoji_registry.py
def shortcode_to_unicode(name: str) -> "str | None":
    """Return Unicode glyph for a known shortcode name, or None.

    Lookup is case-insensitive. Name should not include surrounding colons.
    """
    return SHORTCODE_TO_UNICODE.get(name.lower())
```

Add a Rich-text rewrite pass invoked from `_write_prose_inline_emojis` (and any other prose entry point that received a plain string with shortcodes). The pass runs **once, before the image-registry scan**, and rewrites only those tokens whose name is *absent* from the image registry but *present* in `SHORTCODE_TO_UNICODE`. Image-registry shortcodes are untouched so they continue routing through `ImageSpan`.

```python
# response_flow.py — new helper near _EMOJI_RE
from hermes_cli.tui.emoji_registry import shortcode_to_unicode

def _substitute_unicode_shortcodes(
    plain: str,
    rich_text: "Text",
    registry: "EmojiRegistry | None",
) -> "tuple[str, Text]":
    """Replace :shortcode: tokens with Unicode glyphs when:
      - the name is NOT in the image registry (image path wins)
      - the name IS in SHORTCODE_TO_UNICODE
    Returns (new_plain, new_rich_text). Unknown shortcodes are left intact.
    """
    if ":" not in plain:  # cheap reject when no colon present
        return plain, rich_text
    matches = list(_EMOJI_RE.finditer(plain))
    if not matches:
        return plain, rich_text

    # build replacement plan: list[(start, end, glyph)]
    plan: list[tuple[int, int, str]] = []
    for m in matches:
        name = m.group(1).lower()
        if registry is not None and registry.get(name) is not None:
            continue  # image registry owns this token
        glyph = shortcode_to_unicode(name)
        if glyph is None:
            continue  # unknown — leave literal so coverage gap is visible
        plan.append((m.start(), m.end(), glyph))

    if not plan:
        return plain, rich_text

    # Apply right-to-left so earlier offsets stay valid.
    new_plain = plain
    new_rich = rich_text.copy()  # preserve original; mutate the copy
    for start, end, glyph in reversed(plan):
        new_plain = new_plain[:start] + glyph + new_plain[end:]
        # Rebuild spans via slicing + append; Text slice returns a copy with adjusted spans.
        head = new_rich[:start]
        tail = new_rich[end:]
        head.append(glyph)
        head.append(tail)
        new_rich = head
    return new_plain, new_rich
```

Then in `_write_prose_inline_emojis` (line 1463) and the sibling plain-write path that ends up calling `prose_log.write` (the `else` branch when `_write_prose_inline_emojis` returns `False`), invoke the substitution **before** the existing image scan and pass the returned `(plain, rich_text)` forward.

The substitution must also run when `_emoji_images_enabled is False` or `registry is None` — those paths currently bypass `_write_prose_inline_emojis` entirely. Add a guarded call site in the bare-write path so terminals without image protocol still see Unicode glyphs instead of `:alien:`.

### Behavior table

| Shortcode | Image registry | Unicode table | Result |
|-----------|---------------|---------------|--------|
| `:bug:`   | hit           | hit           | inline image (image wins) |
| `:alien:` | miss          | hit           | Unicode `👽` |
| `:sick:`  | miss          | hit           | Unicode `🤢` |
| `:zorblax:` | miss        | miss          | literal `:zorblax:` (visible coverage gap) |
| `:Alien:` | miss          | hit (case-insensitive) | Unicode `👽` |
| `(empty line)` | n/a      | n/a           | unchanged |
| `text without colons` | n/a | n/a          | unchanged (cheap-reject path) |

### Tests (6)

- `test_known_shortcode_substitutes_unicode` — `:alien:` in plain string → `👽` in returned plain and rich text
- `test_image_registry_wins_over_unicode_table` — registry stub returns entry for `:bug:`; substitution leaves `:bug:` literal so image scan handles it
- `test_unknown_shortcode_left_intact` — `:zorblax:` (not in either map) → literal `:zorblax:` preserved
- `test_case_insensitive_lookup` — `:ALIEN:` → 👽
- `test_no_colon_fast_path` — input with no `:` returns the *exact same* `(plain, rich_text)` objects (identity check `is`; fast-path must not call `rich_text.copy()`)
- `test_multi_shortcode_single_line` — `":alien: and :sick:"` → both tokens substituted; result plain is `"👽 and 🤢"`

---

## ESF-2 — Initial shortcode coverage

### Problem

No source of truth for which shortcodes the model emits. Without an initial seed list the table will need ad-hoc growth on every audit. Curate from observed model outputs and the standard `emoji` package's CLDR aliases.

### Fix

Seed `SHORTCODE_TO_UNICODE` with the following entries (initial cut — extend on discovery, not exhaustive). All glyphs are single Unicode scalar values where possible:

```python
SHORTCODE_TO_UNICODE: dict[str, str] = {
    # People & faces
    "alien":          "\U0001F47D",  # 👽
    "ghost":          "\U0001F47B",  # 👻
    "robot":          "\U0001F916",  # 🤖
    "skull":          "\U0001F480",  # 💀
    "sick":           "\U0001F922",  # 🤢
    "thinking":       "\U0001F914",  # 🤔
    "fire":           "\U0001F525",  # 🔥
    # Status / signals
    "warning":        "⚠️", # ⚠️
    "check":          "✅",       # ✅
    "x":              "❌",       # ❌
    "rocket":         "\U0001F680",   # 🚀
    "bug":            "\U0001F41B",   # 🐛
    "sparkles":       "✨",       # ✨
    # Domain-specific (audit-driven)
    "ufo":            "\U0001F6F8",   # 🛸
    "biohazard":      "☣️", # ☣️
    "radioactive":    "☢️", # ☢️
    "moai":           "\U0001F5FF",   # 🗿
    "ninja":          "\U0001F977",   # 🥷
    "frog":           "\U0001F438",   # 🐸
    "fire_extinguisher":"\U0001F9EF", # 🧯
    "earth_americas": "\U0001F30E",   # 🌎
    "wave":           "\U0001F30A",   # 🌊
    "tornado":        "\U0001F32A️",  # 🌪️  (base + variation selector U+FE0F)
    "newspaper":      "\U0001F4F0",   # 📰
}
```

Alphabetise within sections to keep diffs stable. Do not pull in the full `emoji` package — keep the table inline so the dependency surface stays zero and the CLI bundle stays small.

### Tests (3)

- `test_table_keys_are_lowercase_alnum_underscore` — every key matches `^[a-z0-9_]+$`
- `test_table_values_are_nonempty_str` — every value is a `str` of length ≥1
- `test_audit_targets_present` — both `alien` and `sick` resolve (regression for the screenshot)

---

## ESF-3 — Bare-write path coverage

### Problem

When `_emoji_images_enabled is False`, no image-registry, or terminal lacks image support, `_write_prose_inline_emojis` returns `False` immediately (line 1467–1473). The caller (search `_write_prose_inline_emojis(`) then writes the original `rich_text` straight to the prose log, so shortcodes survive even though Unicode rendering would work in any terminal.

### Fix

There are **three** call sites of `_write_prose_inline_emojis` and all need the fix:

1. `_dispatch_prose` — line 1371: `if not self._write_prose_inline_emojis(rich_text, plain):` → on `False`, passes `(rich_text, plain)` to `_stash_or_commit_prose`.
2. `_emit_prose_line` — line 1907: same pattern; on `False`, passes to `_stash_or_commit_prose`.
3. `_flush_block_buf` — line 1962: same pattern; on `False`, calls `self._stash_or_commit_prose(line, inline_ansi, rich_text, plain)`.

At each `False` branch, call `_substitute_unicode_shortcodes(plain, rich_text, registry)` with `registry` possibly `None`, capture `(new_plain, new_rich)`, then pass `new_rich` / `new_plain` to `_stash_or_commit_prose` instead of the originals. `_stash_or_commit_prose` routes through `_commit_to_log` which updates `_log_texts` / `_log_plains`; no direct mutation needed.

### Behavior table

| Image enabled | Image support | Registry | Behavior |
|---------------|---------------|----------|----------|
| True          | True          | has entry | inline `ImageSpan` |
| True          | True          | miss + table hit | Unicode glyph in prose log |
| True          | False (no proto) | any  | Unicode glyph in prose log |
| False         | any           | any      | Unicode glyph in prose log |
| any           | any           | miss + table miss | literal `:name:` (visible gap) |

### Tests (4)

- `test_bare_write_substitutes_when_image_disabled` — `_emoji_images_enabled=False`, plain has `:sick:` → log entry contains 🤢
- `test_bare_write_substitutes_when_no_image_support` — terminal stub `_has_image_support()=False` → Unicode in log
- `test_log_plains_reflects_substitution` — after substitution, `_log_plains[-1]` contains glyph not `:sick:` (so dedup compares against the rendered form)
- `test_unknown_shortcode_passes_through_bare_write` — `:zorblax:` survives to log as literal

---

## Out of scope

- Animated emoji (covered by `AnimatedEmojiWidget` — orthogonal, image-only).
- Footer affordance truncation at narrow widths (audit MED #3) — separate spec if it's a real problem; current widths fit.
- "↓ scrolled" indicator placement (audit LOW #4) — cosmetic, not user-blocking.
- Model output quality (audit MED #2 — moai for Antarctica) — prompt-side, not renderer.
- Adding a shortcode-coverage telemetry hook — defer until we see whether ESF-2 seed is sufficient.

---

## Implementation order

1. **ESF-2** first — table is a pure data addition with no behavior change; lands trivially and unblocks ESF-1/ESF-3.
2. **ESF-1** second — adds resolver + image-path call site; relies on ESF-2 table.
3. **ESF-3** third — bare-write path; relies on ESF-1 helper.

---

## Test file layout

```python
# tests/tui/test_emoji_shortcode_fallback.py

class TestUnicodeTable:                # ESF-2
    # 3 tests
    ...

class TestSubstitution:                # ESF-1
    # 6 tests (includes multi-shortcode)
    ...

class TestBareWritePath:               # ESF-3
    # 4 tests
    ...

# Total: 13 tests
```

All tests use `_FakeRegistry` (stub with `.get(name) -> EmojiEntry | None`), `_FakeProseLog` (collects `write_inline` and `write` calls), and direct calls to `_substitute_unicode_shortcodes` for the unit-level assertions. No mounted DOM required.

```python
# Shared test helpers (define once at module level)
from unittest.mock import MagicMock

_SENTINEL = MagicMock()  # stand-in for a real EmojiEntry

class _FakeRegistry:
    def __init__(self, known: set[str]):
        self._known = {n.lower() for n in known}
    def get(self, name: str):
        return _SENTINEL if name.lower() in self._known else None
```

---

## Targeted-test command

```bash
pytest tests/tui/test_emoji_shortcode_fallback.py -x
```

Plus regression sweep on adjacent prose tests after ESF-3 lands:

```bash
pytest tests/tui/test_markdown_typography.py tests/tui/test_invariants.py -x
```
