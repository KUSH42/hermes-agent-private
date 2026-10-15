# KB — Layout Parity Spec (US QWERTY ⇄ German QWERTZ)

**Status:** IMPLEMENTED (2026-05-09)
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Default keybindings unreachable on QWERTZ
**Test file:** `tests/tui/test_kb_layout_parity.py`
**Estimated tests:** ~14

---

## Summary

Five default bindings in `hermes_cli/tui/app.py` use characters that are
**AltGr-only** on a German QWERTZ keyboard (`[`, `]`, `\`). On QWERTZ, AltGr =
Right-Alt; the terminal delivers `[` rather than `alt+[`, so the bindings
`alt+[` / `alt+]` are never triggered, and `ctrl+[` / `ctrl+]` / `ctrl+\` need a
three-key contortion (Ctrl+AltGr+digit) that most terminals do not pass through
reliably.

This spec keeps existing US-friendly bindings as **compat aliases** and adds
**layout-agnostic primary bindings** that use only ASCII characters reachable
without AltGr on both layouts (letters, digits, `,`, `.`, `/`, `;`, `'`, `-`).
The KeymapOverlay is updated to display the new primaries; old bindings are
demoted to "(legacy)" entries. No keybinding-config YAML is introduced here —
that lives in spec **KB-USER-CONFIG**.

---

## Background — what is reachable on which layout

| Char | US QWERTY            | German QWERTZ                  | Safe in default bindings? |
|------|----------------------|--------------------------------|---------------------------|
| `[`  | direct               | AltGr+8                        | **NO**                    |
| `]`  | direct               | AltGr+9                        | **NO**                    |
| `\`  | direct               | AltGr+ß                        | **NO**                    |
| `{`  | Shift+[              | AltGr+7                        | **NO**                    |
| `}`  | Shift+]              | AltGr+0                        | **NO**                    |
| `|`  | Shift+\              | AltGr+<                        | **NO**                    |
| `@`  | Shift+2              | AltGr+q                        | **NO**                    |
| `~`  | Shift+`              | AltGr++                        | **NO**                    |
| `^`  | Shift+6              | AltGr++ (dead key variant)     | **NO**                    |
| `,` `.` `/` `;` `'` `-` | direct       | direct (different shift)       | **YES**                   |
| Digits 0-9           | direct   | direct (different shift)       | **YES**                   |
| Letters a-z (incl. y/z) | direct| direct (y/z swap, but Ctrl+Z/Y still resolve to ASCII Z/Y) | **YES** |

AltGr handling varies by terminal emulator and OS configuration. In the common
case (most Linux terminal emulators, Windows Terminal, macOS iTerm2), a
user-typed `[` on QWERTZ arrives as the *literal `[` character*, not as
`alt+[`. The binding `alt+[` therefore **never fires** on QWERTZ in practice,
and the binding `[` (if it existed) would fire on every keystroke that produces
`[` on US. Some older terminals do deliver AltGr as an Alt-modified event, but
relying on that behaviour is unsafe for a default binding.

---

## [KB-LP-H1] — Replace the five AltGr-bracket bindings

### Problem

`hermes_cli/tui/app.py:301-305` (verify line numbers during implementation — file has been heavily modified):

```python
Binding("ctrl+[", "collapse_left_pane",  "Collapse left",  show=False),
Binding("ctrl+]", "collapse_right_pane", "Collapse right", show=False),
Binding("alt+[",  "collapse_left_pane",  "Collapse left",  show=False),
Binding("alt+]",  "collapse_right_pane", "Collapse right", show=False),
Binding("ctrl+\\","toggle_center_split", "Split center",   show=False),
```

On QWERTZ:

- `ctrl+[`  requires Ctrl+AltGr+8 — terminals usually drop the AltGr modifier,
  delivering plain `[` or `ctrl+8` depending on terminal. Unreliable.
- `alt+[`   never fires — AltGr+8 is the literal `[`, no Alt event.
- `alt+]`   never fires — AltGr+9 is the literal `]`.
- `ctrl+]`  same as `ctrl+[`.
- `ctrl+\\` requires Ctrl+AltGr+ß — same problem as `ctrl+[`.

### Fix

Add primary bindings on layout-agnostic keys; keep the existing five as
**compat aliases** so US users with muscle memory are not broken. Mnemonic:
`,` and `.` are visual "left" and "right" arrows when seen as `<` `>` shifted;
`m` for "middle" split.

```python
# Pane layout — primary (layout-agnostic)
Binding("alt+comma",  "collapse_left_pane",  "Collapse left",  show=False),
Binding("alt+full_stop", "collapse_right_pane", "Collapse right", show=False),
Binding("alt+m",      "toggle_center_split", "Split center",   show=False),

# Compat aliases (US QWERTY)
Binding("ctrl+left_square_bracket",  "collapse_left_pane",  show=False),
Binding("ctrl+right_square_bracket", "collapse_right_pane", show=False),
Binding("alt+left_square_bracket",   "collapse_left_pane",  show=False),
Binding("alt+right_square_bracket",  "collapse_right_pane", show=False),
Binding("ctrl+backslash",            "toggle_center_split", show=False),
```

(Use Textual's named-key form — `comma`, `full_stop`, `left_square_bracket`,
`right_square_bracket`, `backslash` — not the literal symbol; named form is
unambiguous in `Binding(...)` strings.)

**Implementation note — literal vs. named key equivalence:** Textual normalises
incoming key-event names before matching them against `Binding.key` strings. In
practice `"ctrl+["` declared in BINDINGS fires on the same physical keystroke as
`"ctrl+left_square_bracket"`, because Textual's key processor normalises `[` →
`left_square_bracket` before the lookup. Verify this holds in the running
Textual version by checking that existing literal-form `ctrl+[` bindings fire
correctly before the change, then confirm named-form replacements produce
identical behaviour after. If normalisation is NOT happening (e.g. a Textual
regression), keep compat aliases in their original literal form (`"ctrl+["` etc.)
to avoid silently breaking US users.

**`alt+m` mnemonic choice:** `alt+m` is used here for "middle / center split".
In Emacs/readline-style terminals, `ESC m` is `backward-word`; however, Textual
intercepts all key events before the shell readline layer sees them, so there is
no conflict inside the TUI.

### Behavior table

| Layout      | User presses          | Binding fires             | Action                |
|-------------|-----------------------|---------------------------|-----------------------|
| US QWERTY   | Alt+,                 | `alt+comma`               | collapse left         |
| US QWERTY   | Ctrl+[ (existing)     | `ctrl+left_square_bracket`| collapse left (alias) |
| German QWERTZ | Alt+,               | `alt+comma`               | collapse left         |
| German QWERTZ | AltGr+8 (= `[`)     | none (`[` is character)   | inserts `[` if input focused |
| German QWERTZ | Ctrl+AltGr+8        | terminal-dependent; usually nothing | nothing |

### Tests (5)

- `test_alt_comma_binding_present` — `HermesApp.BINDINGS` contains a Binding
  with key `"alt+comma"` and action `"collapse_left_pane"`.
- `test_alt_fullstop_binding_present` — same for `"alt+full_stop"` →
  `"collapse_right_pane"`.
- `test_alt_m_binding_present` — same for `"alt+m"` → `"toggle_center_split"`.
- `test_legacy_bracket_bindings_still_present` — five legacy bindings retained
  for US compat (collect `(b.key, b.action)` from BINDINGS, assert membership).
- `test_no_alt_gr_only_chars_in_primary_bindings` — Extract the three primary
  bindings by key literal (`"alt+comma"`, `"alt+full_stop"`, `"alt+m"`); assert
  none of their `.key` strings match the forbidden-key pattern
  `r"(left_square_bracket|right_square_bracket|backslash|left_curly_bracket|right_curly_bracket|vertical_line|at_sign|tilde|circumflex_accent)"`.
  The five compat aliases are NOT included in this check — they are expected to
  contain forbidden key names by design.

---

## [KB-LP-H2] — KeymapOverlay shows new primaries; demotes legacy

### Problem

`hermes_cli/tui/widgets/overlays.py:295-326` (verify line numbers during
implementation) lists bindings in `_KM_SECTIONS_WIDE`. Pane Layout block
currently shows:

```python
("Collapse left / right pane",  "Ctrl+[", "Ctrl+]"),
("Toggle center split",         "Ctrl+\\"),
```

QWERTZ users see these and conclude the feature is broken, when in fact the
bindings simply cannot be invoked.

### Fix

Update `_KM_SECTIONS_WIDE` Pane Layout block to (`_KM_SECTIONS_NARROW` has no
Pane Layout section — confirmed — so no change is needed there):

```python
("Collapse left / right pane",  "Alt+,", "Alt+."),
("Toggle center split",         "Alt+M"),
```

Drop the legacy variants from the displayed list — they remain bound for
muscle-memory but are not advertised. (A separate "Legacy aliases"
collapsible section could be added later; out of scope here.)

### Tests (3)

All three tests are static inspections of the module-level list literals —
no app boot, no Pilot required.

- `test_km_sections_wide_pane_row_uses_alt_comma_period` — `_KM_SECTIONS_WIDE`
  is `list[tuple[str, list[row_tuple]]]`; search with
  `next(r for _, rows in _KM_SECTIONS_WIDE for r in rows if r[0] == "Collapse left / right pane")`.
  Assert the result equals `("Collapse left / right pane", "Alt+,", "Alt+.")`.
- `test_km_sections_wide_split_row_uses_alt_m` — same pattern on
  `"Toggle center split"`, assert result equals `("Toggle center split", "Alt+M")`.
- `test_km_sections_no_bracket_strings_in_displayed_keys` — flatten all display
  strings from every row in `_KM_SECTIONS_WIDE`; assert none contain `[`, `]`,
  or `\` (the old displayed Ctrl+[ / Ctrl+\\ labels must be gone).

---

## [KB-LP-M1] — Audit gate: no AltGr-only chars in any BINDINGS

### Problem

The 5 problem bindings sit in `app.py` today, but a future PR could add
another (`ctrl+@`, `alt+|`) without anyone noticing. Need a regression gate.

### Fix

Add an invariant test in `tests/tui/test_invariants.py` (or in the new file —
location decided during implementation):

```python
def _collect_il_kb1_violations(extra_classes=None):
    """Return list of (cls, key, action) triples with no layout-safe companion."""
    forbidden_named = {
        "left_square_bracket", "right_square_bracket", "backslash",
        "left_curly_bracket",  "right_curly_bracket",  "vertical_line",
        "at_sign", "tilde", "circumflex_accent",
    }
    forbidden_literal = set("[]\\{}|@~^")

    # Discovery: import hermes_cli.tui submodules, collect classes with BINDINGS.
    classes = _discover_tui_classes()  # inspect.getmembers over all tui modules
    if extra_classes:
        classes.extend(extra_classes)

    violations = []
    for cls in classes:
        bindings = getattr(cls, "BINDINGS", [])
        action_to_safe_keys = {}
        action_to_forbidden_keys = {}
        for b in bindings:
            key_base = b.key.split("+")[-1]  # strip modifier prefix
            is_forbidden = (key_base in forbidden_named
                            or key_base in forbidden_literal)
            if is_forbidden:
                action_to_forbidden_keys.setdefault(b.action, []).append(b.key)
            else:
                action_to_safe_keys.setdefault(b.action, []).append(b.key)

        for action, fkeys in action_to_forbidden_keys.items():
            if action not in action_to_safe_keys:
                for fk in fkeys:
                    violations.append((cls, fk, action))
    return violations


def test_il_kb1_no_altgr_only_in_bindings():
    """IL-KB-1: every BINDINGS entry across the TUI either avoids AltGr-only
    keys, OR is paired with a layout-agnostic alternative for the same action.
    """
    violations = _collect_il_kb1_violations()
    assert violations == [], (
        f"IL-KB-1: {len(violations)} AltGr-only binding(s) with no layout-safe "
        f"alias: {violations}"
    )
```

Layout-safe base keys = letters (a-z), digits (0-9), F1-F12, and named special
keys: escape, enter, tab, space, up, down, left, right, page_up, page_down,
home, end, comma, full_stop, semicolon, apostrophe, minus, slash.

**Key name note:** Textual's `Keys` enum uses `minus` for `-` (not `hyphen`).
Verify all named keys in the safe-set against `textual.keys` during
implementation — the safe-set whitelist in `_collect_il_kb1_violations` should
be built from the actual Textual key names, not assumed aliases.

Safe modifier prefixes = any combination of `ctrl+`, `alt+`, `shift+` (including
`ctrl+alt+`, `alt+shift+`, `ctrl+shift+`, `ctrl+alt+shift+`). Non-standard
modifiers (`super+`, `windows+`, `meta+`) are excluded from the safe set.

**"Safe" means no AltGr required.** Characters that require Shift (e.g.
`semicolon` = Shift+comma on German QWERTZ) are still acceptable — Shift is a
standard modifier that terminals deliver reliably; `ctrl+semicolon` is a valid
2-key chord on both layouts. Only AltGr-requiring keys are forbidden because
AltGr events are not delivered reliably as modifier-qualified key events.

**Gate class discovery:** The gate dynamically imports all modules in
`hermes_cli/tui/` and uses `inspect.getmembers` to collect all classes that
have a `BINDINGS` attribute. The gate helper accepts an optional
`extra_classes=None` parameter; when provided (tests), it appends those classes
to the discovered list. The `test_il_kb1_fails_when_lonely_bracket_binding_added`
test passes its fake class via `extra_classes=[FakeClass]`.

**Gate scope:** IL-KB-1 applies to **all** classes discovered in
`hermes_cli/tui/`, including overlays and widgets. The "Out of scope" section
below means that overlays/widgets are not the *focus of this spec's audit* —
not that they are exempt from the gate.

### Behavior table

| Class.action with forbidden key | Same action also bound to safe key? | Gate verdict |
|---------------------------------|--------------------------------------|--------------|
| `HermesApp.collapse_left_pane` via `ctrl+[` | yes (`alt+comma`) | PASS |
| Hypothetical `Foo.bar` via only `ctrl+@`    | no                | FAIL         |

### Tests (3)

- `test_il_kb1_passes_after_h1` — gate green after H1's primary bindings
  added.
- `test_il_kb1_fails_when_lonely_bracket_binding_added` — create a fake class
  with `BINDINGS = [Binding("ctrl+left_square_bracket", "some_action", show=False)]`
  and no layout-safe alias for `some_action`; call
  `_collect_il_kb1_violations(extra_classes=[FakeClass])` and assert the result
  is non-empty (contains `(FakeClass, "ctrl+left_square_bracket", "some_action")`).
- `test_il_kb1_layout_safe_set_covers_known_letters_digits` — sanity: the
  layout-safe whitelist contains a-z, 0-9, comma, full_stop, slash, semicolon,
  apostrophe, hyphen, plus all F-keys and named navigation keys.

---

## [KB-LP-M2] — Document policy in `tui-development` skill

### Problem

No written rule today; the next person to add a binding will reach for the
nearest ASCII symbol.

### Fix

Append to `~/.claude/skills/tui-development/SKILL.md` (changelog entry +
short rule paragraph) under a new heading "Keybinding layout safety":

> Default keybindings must be reachable on both US QWERTY and German QWERTZ
> without AltGr. Avoid `[`, `]`, `\`, `{`, `}`, `|`, `@`, `~`. Prefer letters,
> digits, `,`, `.`, `/`, `;`, `'`, `-`, F-keys, and named navigation keys.
> Existing US-only bindings may be retained as compat aliases when paired
> with a layout-safe primary. Gate: `IL-KB-1` in `test_invariants.py`.

This is a docs-only edit; no test required, but the spec implementation
section is the place that triggers it (per CLAUDE.md skill-hygiene rule).

### Tests (0 — docs)

---

## [KB-LP-L1] — Optional: secondary aliases on the digit row

### Problem (low priority)

Some users expect "Alt+1 / Alt+2 / Alt+3" to focus left/center/right pane
(common in tmux/i3/sway). We already use `F5/F6/F7` for that. Adding
`alt+1 / alt+2 / alt+3` as aliases would help muscle-memory users.

### Fix

Add three aliases:

```python
Binding("alt+1", "focus_left_pane",   show=False),
Binding("alt+2", "focus_center_pane", show=False),
Binding("alt+3", "focus_right_pane",  show=False),
```

Document under Pane Layout in the keymap overlay only if the wide column
already has space; otherwise leave undocumented (still functional).

### Tests (3)

- `test_alt_digit_aliases_present` — three new bindings registered: keys
  `"alt+1"`, `"alt+2"`, `"alt+3"` each appear in `HermesApp.BINDINGS`.
- `test_alt_digit_aliases_share_actions_with_function_keys` — assert
  `alt+1`→action equals the `f5` binding's action (`"focus_left_pane"`),
  `alt+2`→action equals `f6`'s action (`"focus_center_pane"`),
  `alt+3`→action equals `f7`'s action (`"focus_right_pane"`).
- `test_alt_digits_have_no_modifier_clash` — for each of `alt+1`, `alt+2`,
  `alt+3`, count occurrences in `HermesApp.BINDINGS` and assert exactly one
  (the alias we added); a count > 1 means a shadow conflict exists.

---

## Implementation order

1. **KB-LP-H1** — register the new bindings; this is the foundation. Action
   handlers (`action_collapse_left_pane` etc.) already exist and need no
   change.
2. **KB-LP-H2** — update keymap overlay text. Trivial; do alongside H1.
3. **KB-LP-M1** — invariant gate. Adds a regression net for future PRs.
4. **KB-LP-M2** — skill-doc note. Closes the hygiene loop.
5. **KB-LP-L1** — optional Alt+digit aliases. Skip if reviewer prefers a
   smaller diff.

---

## Test file layout

```python
# tests/tui/test_kb_layout_parity.py

class TestKbLpH1NewPrimaryBindings: ...   # 5 tests (KB-LP-H1)
class TestKbLpH2KeymapOverlayShowsPrimaries: ...   # 3 tests (KB-LP-H2)
class TestIlKb1NoAltGrOnlyInBindings: ...   # 3 tests (KB-LP-M1)
class TestKbLpL1AltDigitAliases: ...   # 3 tests (KB-LP-L1, optional)
# Total: 14 tests (11 if L1 dropped)
```

All tests inspect `BINDINGS` class attributes and `_KM_SECTIONS_WIDE` /
`_NARROW` literals directly — no app boot, no Pilot.

---

## Out of scope

- User-configurable keymap (config YAML, runtime overrides) — see spec
  **KB-USER-CONFIG**.
- AZERTY, Dvorak, Colemak, or any non-QWERTY/QWERTZ layout. The audit gate
  IL-KB-1's whitelist is the safe-set across QWERTY and QWERTZ; broader layouts
  may need additional restrictions in a future spec.
- Non-default bindings inside overlays / widgets — most use letters or
  navigation keys already and are not the primary audit focus of this spec.
  IL-KB-1 covers them automatically (they are not exempt); the gate will fail
  if any overlay/widget introduces an AltGr-only binding without a safe alias.
