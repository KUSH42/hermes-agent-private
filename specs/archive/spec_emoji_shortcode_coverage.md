# Spec: Emoji Shortcode Coverage

**Status:** IMPLEMENTED  
**Date:** 2026-05-19  
**Issues:** H-EMO-1, L-EMO-REG-1  
**Source audit:** `tui_audit_report_2026_05_19_screenshot.md`

---

## Scope

Expand `hermes_cli/tui/emoji_registry.py` to cover common shortcodes that Claude outputs but currently pass through as literal text. No rendering-path changes; `_substitute_unicode_shortcodes()` in `response_flow.py` already handles substitution correctly.

---

## H-EMO-1 + L-EMO-REG-1 — Missing globe/earth shortcodes and other common gaps

### Problem

`_substitute_unicode_shortcodes()` (`response_flow.py:181`) documents: "Unknown shortcodes pass through as literals so coverage gaps remain visible." This is the correct policy — but the registry has significant gaps for commonly-used shortcodes.

Currently registered earth glyphs: only `earth_americas` (🌎).

Claude commonly emits:
- `:globe:` — global/world/network (mapped to 🌐 globe-with-meridians, the generic "world" symbol)
- `:earth_africa:` — Africa/Europe (🌍)
- `:earth_asia:` — Asia/Oceania (🌏)
- `:globe_with_meridians:` — network/global (🌐)
- `:newspaper:` — news (📰)
- `:ballot_box:` — voting (🗳️)
- `:judge:` — legal (🧑‍⚖️)
- `:scales:` — justice/balance (⚖️)
- `:speech_balloon:` — quote (💬)
- `:mega:` — announcement (📣)
- `:satellite:` — geopolitics (🛰️)

### Fix

Audit `emoji_registry.py` current entries against a reference list of high-frequency Claude output shortcodes. Add missing entries. Group additions by semantic category.

**Additions to `emoji_registry.py`:**

Note: `newspaper`, `warning`, and `x` already exist in the registry — do not add them again.

```python
# Earth / Globe
"globe":                  "\U0001F310",   # 🌐 (globe with meridians — generic/network globe)
"earth":                  "\U0001F30D",   # 🌍
"earth_africa":           "\U0001F30D",   # 🌍
"earth_asia":             "\U0001F30F",   # 🌏
"globe_with_meridians":   "\U0001F310",   # 🌐

# News / Media (newspaper already registered)
"mega":                   "\U0001F4E3",   # 📣
"loudspeaker":            "\U0001F4E2",   # 📢

# Politics / Legal
"ballot_box":             "\U0001F5F3",   # 🗳️
"scales":                 "⚖️",  # ⚖️
"judge":                  "\U0001F9D1‍⚖️",  # 🧑‍⚖️ (explicit ZWJ + variation selector)
"classical_building":     "\U0001F3DB",   # 🏛️

# Communication
"speech_balloon":         "\U0001F4AC",   # 💬
"thought_balloon":        "\U0001F4AD",   # 💭
"satellite":              "\U0001F6F0",   # 🛰️

# Status / Action (warning and x already registered)
"rotating_light":         "\U0001F6A8",   # 🚨
"no_entry":               "⛔",       # ⛔
"white_check_mark":       "✅",       # ✅
"question":               "❓",       # ❓
"exclamation":            "❗",       # ❗
```

### Caveats

- `judge` uses a ZWJ sequence — verify terminal renders correctly. Fall back to `"⚖️"` if not.
- `scales` uses FE0F variation selector — may render as text in some terminals. Acceptable; it's better than `:scales:` literal.
- `ballot_box` `U+1F5F3` has low terminal coverage — include but low priority.

### Test

**`tests/tui/test_emoji_shortcode_coverage.py`**

Note: Test via `shortcode_to_unicode(name)` from `hermes_cli.tui.emoji_registry` — simpler than using `_substitute_unicode_shortcodes` (which requires constructing Rich `Text` objects as its 2nd arg).

```
test_regression_h_emo_1_globe_renders
  - from hermes_cli.tui.emoji_registry import shortcode_to_unicode
  - Assert shortcode_to_unicode("globe") == "\U0001F310"  # 🌐

test_earth_variants_render
  - Parametrize: globe→🌐, earth→🌍, earth_africa→🌍, earth_asia→🌏, globe_with_meridians→🌐
  - shortcode_to_unicode(name) == expected

test_news_shortcodes_render
  - mega→📣, loudspeaker→📢

test_political_shortcodes_render
  - ballot_box, scales, classical_building all return non-None

test_status_shortcodes_render
  - white_check_mark→✅, question→❓, exclamation→❗, rotating_light→🚨

test_unknown_shortcode_passthrough_unchanged
  - shortcode_to_unicode("totally_made_up_xyz") is None
  - (None → caller keeps literal ":totally_made_up_xyz:" per policy)
```

**Total:** 6 tests (5 positive, 1 regression guard for passthrough policy).

---

## Implementation order

1. Add entries to `emoji_registry.py` — pure dict addition, no logic change.
2. Write tests. Verify passthrough guard still passes (policy must not break).

Run gate: `pytest tests/tui/test_emoji_shortcode_coverage.py`

No invariant impact. No TCSS change. No concept doc change.
