# CHIP — Hotkey Label Normalisation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-09 MED-5 (mixed-case hotkey labels), MED-6 (`+2 more` ambiguity)
**Test file:** `tests/tui/test_chip_label_normalization.py`
**Estimated tests:** ~10

---

## Summary

The tool footer renders `Enter expand · c copy · * all · t as code · +2 more · F1 help · Y copy input` — chips alternate between lowercase letters (`c`, `t`), uppercase letters (`Y`), word-keys (`Enter`, `F1`), and a non-letter symbol (`*`). The user reads this as inconsistent. Additionally, `+2 more` is ambiguous between "2 more rows" and "2 more hotkeys"; the chip is in the keys row but the natural reading is rows. This spec defines a single canonical rule for chip key formatting (`format_chip(key, label)` resolver), normalises every existing chip, and renames the hint-bar overflow text to `+N keys`.

---

## CHIP-NORM-H1 — Single key-formatting resolver

### Problem

Three sites build chip labels by hand with no consistent casing rule:

- `tool_panel/_footer.py:638`: `label = RichText(f"[{action.hotkey}] {action.label}", no_wrap=True)` — action chip in `_rebuild_action_buttons()` uses bracket notation and preserves raw hotkey case.
- `tool_panel/_actions.py:1061`: `t.append(tip_key, style="bold dim italic")` — power-key tip in `_build_hint_text()` emits `tip_key` (uppercase `"Y"`, `"C"`, etc.) from `POWER_KEY_TIPS` verbatim with no normalisation.
- `tool_panel/_footer.py:90–97`: `_build_collapsed_actions_map()` returns tuples of `(key, label)`, consumed at `_actions.py:984–992` in `_truncate_hints()` as `f"{key} {label}"` — raw key case preserved.

Result: `c copy` (lowercase) next to `Y copy input` (uppercase) next to `F1 help` (hardcoded at `_actions.py:1035`) next to `Enter expand`.

`body_renderers/_grammar.py:327`: `BodyFooter` is still defined but has no instantiation sites (all renderers retired it per TBV-H spec, commit d47b756b4). No migration needed for `BodyFooter`.

### Fix

Add `hermes_cli/tui/services/chip_format.py`:

```python
"""Canonical chip-label formatter.

Rules:
- Single ASCII letters → lowercase  (c, y, r, …)
- F-keys (f1..f12)    → uppercase   (F1, F2, …)
- Named word-keys      → Title-Case  (Enter, Esc, Tab, Space)
- Symbols / modifiers  → verbatim    (*, ?, ^c, shift+d, …)
"""
from __future__ import annotations

WORD_KEYS: frozenset[str] = frozenset({
    "enter", "esc", "tab", "space", "backspace", "delete",
    "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown",
    "insert",
    "f1", "f2", "f3", "f4", "f5", "f6",
    "f7", "f8", "f9", "f10", "f11", "f12",
})

_SINGLE_LETTERS: frozenset[str] = frozenset("abcdefghijklmnopqrstuvwxyz")


def format_chip(key: str, label: str) -> str:
    """Return the canonical chip string for (key, label)."""
    k = key.strip()
    lk = k.lower()
    if lk in WORD_KEYS:
        if lk.startswith("f") and lk[1:].isdigit():
            return f"{lk.upper()} {label}"   # F1, F2, …
        return f"{lk.title()} {label}"       # Enter, Esc, Tab, …
    if len(lk) == 1 and lk in _SINGLE_LETTERS:
        return f"{lk} {label}"               # c, r, y, …
    # Symbols (*, ?, +), modifiers (^c), chords (shift+d) — verbatim.
    return f"{k} {label}"
```

Migrate these sites to call `format_chip(key, label)`:

1. **`tool_panel/_footer.py:638`** — replace `RichText(f"[{action.hotkey}] {action.label}", no_wrap=True)` with `RichText(format_chip(action.hotkey, action.label), no_wrap=True)`.
2. **`tool_panel/_actions.py:1060–1062`** — normalise `tip_key` before appending. Replace:
   ```python
   t.append(tip_key, style="bold dim italic")
   t.append(f" {tip_label}", style="dim italic")
   ```
   with:
   ```python
   from hermes_cli.tui.services.chip_format import format_chip as _fc
   _norm_key = _fc(tip_key, "").rstrip()   # e.g. "Y" → "y", "Enter" → "Enter"
   t.append(_norm_key, style="bold dim italic")
   t.append(f" {tip_label}", style="dim italic")
   ```
   This preserves the existing two-append styling split (key bold+italic, label italic-only) while normalising the key. The import is done inline to avoid a module-level circular import risk; if no circular import exists, move it to the top of the file.
3. **`tool_panel/_footer.py:90–97` + `_actions.py:991`** — the collapsed-action tuples `(key, label)` are consumed in `_truncate_hints()`. Normalise the key at the consumption site (`_actions.py:991`): replace `t.append(key, style="bold")` with `t.append(format_chip(key, "").rstrip(), style="bold")` so only the normalised key is bolded, then the existing `t.append(f" {label}", style="dim")` at line 992 is unchanged.

### Behavior table

| Raw key | Label | Output |
|---|---|---|
| `c` | `copy` | `c copy` |
| `Y` | `copy input` | `y copy input` |
| `Enter` | `expand` | `Enter expand` |
| `F1` | `help` | `F1 help` |
| `f1` | `help` | `F1 help` |
| `esc` | `exit` | `Esc exit` |
| `tab` | `complete` | `Tab complete` |
| `*` | `all` | `* all` |
| `^c` | `interrupt` | `^c interrupt` |
| `?` | `keys` | `? keys` |
| `shift+d` | `density-back` | `shift+d density-back` |

### Tests (6)

- `test_lowercase_single_letter` — `format_chip("c", "copy") == "c copy"`.
- `test_uppercase_single_letter_normalised` — `format_chip("Y", "copy input") == "y copy input"`.
- `test_word_key_title_case` — `format_chip("Enter", "expand") == "Enter expand"` and `format_chip("esc", "exit") == "Esc exit"`.
- `test_function_key_uppercase` — `format_chip("F1", "help") == "F1 help"` and `format_chip("f1", "help") == "F1 help"`.
- `test_symbol_passthrough` — `format_chip("*", "all") == "* all"` and `format_chip("?", "keys") == "? keys"`.
- `test_modifier_passthrough` — `format_chip("^c", "interrupt") == "^c interrupt"` and `format_chip("shift+d", "density-back") == "shift+d density-back"`.

---

## CHIP-NORM-H2 — Overflow chip clarity

### Problem

`tool_panel/_actions.py:1031–1032` appends `f"+{n_dropped}"` then `" more"` when contextual hints are truncated (`_render_hints()`). The reader cannot distinguish "+2 more hotkeys" from "+2 more rows" because `more` is used for both body-overflow and hint-overflow surfaces.

Note: the artifact-row overflow at `_footer.py:607` (`Button(f"+{n_hidden} more", ...)`) is a separate surface with class `--artifact-overflow` and its own remediation tooltip — it correctly says "more" for artifacts and must retain that text.

### Fix

In `tool_panel/_actions.py:1031–1032`, change:

```python
# before
t.append(f"+{n_dropped}", style="bold dim")
t.append(" more", style="dim")
```

```python
# after
t.append(f"+{n_dropped}", style="bold dim")
t.append(" keys", style="dim")
```

The artifact-row overflow at `_footer.py:607` is unchanged (retains `+{n_hidden} more`).

### Tests (2)

- `test_hint_overflow_says_keys` — subclass `_ToolPanelActionsMixin` (from `tool_panel/_actions.py:101`) with a no-op `__init__`, call `obj._render_hints(primary=[("Enter", "expand")], contextual=[("c", "copy"), ("r", "retry"), ("e", "stderr")], width=80)` (width ≥ 50 so narrow=False; 3 contextual items, 2 shown, 1 dropped), and assert the returned `Text.plain` contains `"+1 keys"` and does not contain `" more"`.
- `test_artifact_overflow_unchanged` — call `_rebuild_chips()` on a `FooterPane` stub (patch `_show_all_artifacts = False`) with `summary.artifacts` having 7 entries (2 over the module-level `_ARTIFACT_DISPLAY_CAP = 5` from `tool_result_parse.py:38`); assert the overflow `Button` label is `"+2 more"` (not `"+2 keys"`).

---

## CHIP-NORM-M1 — Lint gate IL-CHIP-1

### Problem

After migration, future PRs can re-introduce hand-built chip strings and bypass `format_chip`.

### Freeze note

IL-CHIP-1 is a code-style invariant gate enforcing the migration introduced by this bug-fix spec. It does **not** add a new contract surface to `docs/concept.md` (no new clause, no new axis value). It enforces that `chip_format.py` is the single write site for chip key normalisation — analogous to IL-W1 (worker discipline) and IL-S1 (skin-var diagnostics), both of which are lint gates added alongside their respective bug-fix specs without concept.md changes.

### Fix

Add `tests/tui/test_invariants.py::IL-CHIP-1`:

```python
def test_il_chip_1_no_bracket_hotkey_format():
    """IL-CHIP-1: No chip-build site outside chip_format.py may use bracket notation
    f"[{var}] {label}" for key labelling."""
    import re, pathlib
    root = pathlib.Path("hermes_cli/tui")
    # Matches the literal pattern  [{identifier}]  followed by a space
    # — the exact anti-pattern from _footer.py:638 before migration.
    pattern = re.compile(r'\[\{[A-Za-z_][A-Za-z0-9_]*\}\]\s')
    exempt = {"chip_format.py"}
    violations = []
    for p in root.rglob("*.py"):
        if p.name in exempt:
            continue
        text = p.read_text(encoding="utf-8")
        for m in pattern.finditer(text):
            violations.append(f"{p}:{text[:m.start()].count(chr(10)) + 1}")
    assert violations == [], f"IL-CHIP-1: bracket-notation chip build outside chip_format.py: {violations}"
```

The second regex in the original draft (`f"\{[A-Z][a-z_]+}`) is dropped — it was malformed and would not match any real anti-pattern in the codebase.

### Tests (2)

- `test_il_chip_1_no_bracket_hotkey_format` — regex finds zero `[{identifier}] ` matches in `hermes_cli/tui/**/*.py` outside `chip_format.py`; asserts `violations == []`.
- `test_il_chip_1_self_test` — asserts that `re.compile(r'\[\{[A-Za-z_][A-Za-z0-9_]*\}\]\s').search('[{action.hotkey}] foo') is not None` (false-negative guard: the regex must match the known anti-pattern string).

---

## Implementation order

1. **CHIP-NORM-H1** — add `chip_format.py` with `format_chip`; migrate sites at `_footer.py:638`, `_actions.py:991`, and `_actions.py:1061`. No other files touched.
2. **CHIP-NORM-H2** — change `_actions.py:1031–1032` from `" more"` to `" keys"`. Depends on H1 being landed so that the hint-row chip key style is already normalised when the suffix changes.
3. **CHIP-NORM-M1** — add IL-CHIP-1 to `test_invariants.py` after migration is complete so the gate passes green on first run.

---

## Test file layout

```python
# tests/tui/test_chip_label_normalization.py

class TestFormatChip: ...          # 6 tests (H1)
class TestOverflowChipLabel: ...   # 2 tests (H2)
class TestInvariantILChip1: ...    # 2 tests (M1)
# Total: 10 tests
```

All tests import from `hermes_cli.tui.services.chip_format` or use `types.SimpleNamespace` stubs for widget calls. No full app runs.
