# Tool Block — Body Footer Hygiene Spec (TBV)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings from 2026-05-09 screenshot review (BodyFooter dead-key, microcopy form drift, channel duplication, table/json/log shape drift, age microcopy lock, compact summary indent)
**Concept references:** §128 (HERO body height contract section — read), §161 (empty footer), §219-225 (UX guarantees list — read; "no surprise re-flow" / "most-useful-most-prominent" cited from this list), §357-365 (Tier×Kind table rows — read; per-tier header/body/footer contract), §879 (footer is generated not authored), §885 ([c]opy always present), §893 (microcopy bracket-key form), §997-998 (block-level copy key reconciled to `c`), §1037 (microcopy contract H6). All clauses are read-only references; this spec proposes zero edits.
**Concept freeze status:** All fixes are bug-fix edits aligning code to existing concept clauses. Verified all six referenced clauses present in v3.6 `docs/concept.md`; this spec proposes zero edits to the concept doc. No new clauses, axes, or contract surfaces. Compatible with freeze through 2026-05-11.
**IL gate numbering:** `tests/tui/test_invariants.py` already defines IL-1..IL-11 (IL-9 view-mirror ordering, IL-10 ERR-sticky aggregation, IL-11 pressure gates). New gates introduced here are **IL-12** (no `BodyFooter` import or use in body renderers) and **IL-13** (no `("y",` source tuple or `[y]` rendered literal in owner paths). Project CLAUDE.md "IL-1..IL-8" enumeration is stale relative to the test file; this spec uses the file as ground truth.
**Test file:** `tests/tui/test_tool_body_footer_hygiene.py`
**Estimated tests:** 37 (above the ~35 split heuristic; spec retained as a
single unit because all eight sections target one concern — body
chrome / footer hygiene — sharing the same fixture surface, the same IL
gates, and the same migration commit. Independent rollback per section
would re-introduce the dead-key contradiction.)

---

## Summary

Body renderers (`json`, `code`, `diff`, `log`, `shell`, `search`, `table`,
`browser_navigate`, `browser_console`, `browser_snapshot` — ten renderers
in total) either mount a `BodyFooter` widget inside `BodyFrame` with a
hardcoded `("y", "copy")` entry (or local variants like `("c", "csv")`)
or override `footer_entries` ClassVar to the same dead-key tuple. This duplicates
the FooterPane affordance channel, advertises a dead key (`y` is not bound to
`copy_body`; `c` is — see `tool_panel/_core.py:182`), violates the bracket-key
microcopy form (`[y] copy` has a space; concept §893 mandates `[c]opy`
inner-glyph form), and bypasses the generated-not-authored rule (§879). It
also produces inconsistent presence: `EmptyStateRenderer` and `FallbackRenderer`
have no BodyFrame at all, while JSON/code/etc. always show one — so identical
DENSITY tiers render different chrome depending on KIND.

This spec retires BodyFooter from body renderers, routes all body-level
affordances through the FooterPane resolver, normalises the body header rule
across all kinds, fixes the JSON `word_wrap=False` overflow, and patches the
age microcopy ticks to keep updating past 5 minutes.

No concept doc edits are required. All changes are code-side conformance to
clauses already in v3.6.

---

## TBV-H1 — BodyFooter advertises a dead key (`y`)

### Problem

`hermes_cli/tui/body_renderers/_grammar.py:327-373` defines `BodyFooter`
(class def at 327; `__init__` at 343; `render` at 360 with the tuple
branch at 367-370) whose entries are tuples like `("y", "copy")`. The footer renders `[y] copy` under
every JSON / code / diff / shell / search / table body.

`tool_panel/_core.py:180-209` is the canonical `BINDINGS` block:

```python
Binding("c",     "copy_body",   "Copy output", show=False),
Binding("Y",     "copy_input",  "Copy input",  show=False),
```

There is no `Binding("y", ...)`. Pressing `y` while a tool block is focused
does nothing — the footer claim is false.

Concept §997-998 changelog (2026-05-02) records the block-level copy
key reconciliation: code was rebound to `c`. The `y` references in
renderers were never updated.

### Fix

Remove every hardcoded `BodyFooter(("y", "copy"))` from body renderers, plus
the upstream default that produces them. The FooterPane already advertises
`[c]opy` via the resolver (§885: *"`[c]opy` always present once payload
exists"*). No replacement needed in the body frame.

**Source-of-truth deletion (must be done first):**

- `hermes_cli/tui/body_renderers/base.py:21` — delete the
  `footer_entries: ClassVar[tuple] = (("y", "copy"),)` ClassVar entirely.
  This is the canonical default that subclasses inherit; missing this line
  was a fresh-reviewer find. With it gone, any consumer of
  `cls.footer_entries` becomes a `NameError` at import — caught by step 1
  of implementation order before any runtime path runs.

**Per-renderer edits (drop both the `footer=` argument and the `BodyFooter`
import line from each file):**

- `hermes_cli/tui/body_renderers/json.py:160, 171, 196` — drop `footer=`
  argument at both sites; remove `BodyFooter` from the line-160
  `_grammar` import.
- `hermes_cli/tui/body_renderers/code.py:124, 147` — same shape.
- `hermes_cli/tui/body_renderers/diff.py:561, 577` — same.
- `hermes_cli/tui/body_renderers/shell.py:89, 103` — same.
- `hermes_cli/tui/body_renderers/search.py:591, 610` — same.
- `hermes_cli/tui/body_renderers/table.py:191, 200` — drop both the
  `("y", "copy")` and `("c", "csv")` tuple entries and the whole `footer=`
  arg; remove `BodyFooter` from imports. (`csv` has no binding — see
  TBV-H4.)
- `hermes_cli/tui/body_renderers/log.py:195, 204-208` — drop the BodyFooter
  stat strip; remove `BodyFooter` from imports. Stats move to the header
  rule (see TBV-H4).

**Browser-renderer `footer_entries` overrides (no `BodyFooter` import to
drop, just the inherited ClassVar override):**

- `hermes_cli/tui/body_renderers/browser_navigate.py:39` — delete the
  `footer_entries: ClassVar[tuple] = (("y", "copy"),)` line.
- `hermes_cli/tui/body_renderers/browser_console.py:33` — same.
- `hermes_cli/tui/body_renderers/browser_snapshot.py:76` — same.

These three renderers do not import `BodyFooter` and do not pass
`footer=` to `BodyFrame`; only the ClassVar override exists. After
deletion they fall through to the base class — and the base ClassVar
itself is being removed in step 1a — so no replacement is needed. Each
override is a dead line; IL-13 would otherwise flag the source-tuple
literal regardless of whether the value is consumed.

**`_frame.py` cleanup (BodyFrame stops referencing BodyFooter):**

After H1 the only places that still mention `BodyFooter` outside
`_grammar.py` are `_frame.py:12` (TYPE_CHECKING import), `_frame.py:40`
(compact-tier `display: none` rule), and `_frame.py:48` (the
`footer: "BodyFooter | None"` annotation).

- `_frame.py:12` — keep the `TYPE_CHECKING`-guarded `BodyFooter`
  import. The parameter annotation at L48 is a string forward-reference
  that resolves to this name; tools like `mypy --strict` and
  `inspect.get_annotations(eval_str=True)` need the symbol resolvable.
  The import has zero runtime cost, and the IL-12 gate exempts
  `_frame.py` because removing the import while keeping the annotation
  silently breaks annotation introspection.
- `_frame.py:40` — delete the `BodyFrame.body-frame--compact > BodyFooter
  { display: none; }` rule (no live BodyFooter under any frame after H1
  + H4).
- `_frame.py:48` — keep the `"BodyFooter | None"` annotation as a
  forward reference; the future re-introduction case described in
  TBV-H2 still permits this signature.

**`hermes.tcss` cleanup:**

Three rules in `hermes_cli/tui/hermes.tcss` reference `BodyFooter`:

- L1246-1252 `/* BodyFooter — sticky per-panel affordance footer */ BodyFooter { ... }`
- L1253 `HermesApp.density-compact BodyFooter { display: none; }`
- L1254 `ToolPanel.--streaming BodyFooter { display: none; }`

After H1 + H4 these target a class that has no live mounts. Delete all
three rules (block + two `display: none` selectors). The base
`BodyFooter` styling block at L1247-1252 is not exempt — TBV-H2 keeps
the *class definition* for future use, but production CSS for a class
with zero live mounts is dead code that diverges from the implementation
contract.

**Tool-block swap-renderer site (non-renderer owner path):**

- `hermes_cli/tui/tool_blocks/_block.py:349 def replace_body_widget(...)`
  body at lines 355, 361-362, 365-366 — currently imports `BodyFooter`
  (L355), removes any existing `BodyFooter` children of `self._body` via
  `query(BodyFooter)` (L361-362), and runs
  `if plain_text: self._body.mount(BodyFooter())` (guard at L365, mount
  at L366) after a body-widget swap. Delete the import (L355), the
  `for old_footer in list(self._body.query(BodyFooter)): old_footer.remove()`
  loop (L361-362), and the entire `if plain_text:` /
  `self._body.mount(BodyFooter())` block (L365-366) — not just the inner
  `mount` line; the surrounding `if plain_text:` guard is removed too. The `plain_text` parameter
  itself is preserved because it is still consumed by the
  `self._rendered_plain_text = plain_text` assignment on the next line
  and by the `_line_count` derivation. After the renderer-side
  edits there is no BodyFooter to query and nothing to re-mount. Delete
  all three references (the import on 355, the query/remove block on 361,
  the `mount(BodyFooter())` on 366). This site is in scope for TBV-H1
  even though `tool_blocks/` is outside the body-renderer package: it
  produces the same chrome and would otherwise survive IL-13 (see
  scoping below) while continuing to mount empty footers under every
  swap.

**Test fixture / consumer updates (every site that constructs `BodyFooter`
with tuple entries or asserts its mount, must be revised in the same
commit as the renderer-side TBV-H1 edits — see Implementation order step
1d — to avoid CI red on the wrong commit):**

- `tests/tui/test_renderer_framing.py` — every site that touches
  `BodyFooter` or `footer_entries`. Two distinct rewrite categories:

  **Compose-shape tests (rewrite to use a str entry — frame mechanics
  are still tested with footer present):**
  - L60-70 `test_frame_renders_all_three_slots` — change
    `BodyFooter(("y", "copy"))` → `BodyFooter("x")`; assertion stays
    "yields 3 children".
  - L72-82 `test_frame_omits_header_when_none` — change
    `BodyFooter(("y", "copy"))` → `BodyFooter("x")`; assertion stays
    "header omitted, body+footer present".
  - L84-91 `test_frame_omits_footer_when_none` — already correct, no
    change.

  **Renderer-output tests (rewrite to assert `_footer is None` because
  TBV-H1 strips the footer arg from every renderer):**
  - L133-138 `TestRF2CodeDiffSearch::test_code_frame_has_copy_footer`
    — currently asserts `isinstance(frame._footer, BodyFooter)` and
    `"[y]" in plain`. Replace with `assert frame._footer is None` (or
    delete; the surface is dead).
  - L245-256 `test_log_renderer_frame_with_level_counts` — currently
    inspects `frame._footer.render()` for `"INFO 2"` / `"WARN 1"` /
    `"ERROR 0"`. Rewrite to inspect the **header** Static's renderable
    instead (TBV-H4 moves the stats to the header rule). Specifically
    `frame._header` is now a `Text` produced by `build_rule(...)`; the
    test asserts the substrings `"INFO 2"`, `"WARN 1"`, `"ERROR 0"`
    appear in `str(frame._header)`.
  - L355-410 `TestRF5BodyFooter` — class contains 4 tests including
    tuple-entry constructions (`BodyFooter(("y", "copy"))`,
    `BodyFooter(("y", "copy"), ("c", "csv"))`), the str-entry test
    (`BodyFooter("INFO 2", "WARN 1")`), and the synthetic-renderer
    `_NullRenderer.footer_entries = ()` test (L380-410).
    Drop the tuple-entry tests (H3 makes them invalid); keep the
    str-entry test as the surviving public surface; delete the
    `footer_entries` ClassVar reference in the synthetic renderer
    (L381-397) — replace with `footer=None` directly. The test class's
    final boundary is L410, not L397.
  - L422, L431, L440 — three `BodyFooter(("y", "copy"))` constructions
    in renderer-output asserts; rewrite each to `_footer is None`
    matching the post-fix shape.

  **Import line:** L10 `from ... import BodyFooter, ...`. After the
  rewrites, `BodyFooter` is still imported (str-entry compose tests use
  it); keep the import.
- `tests/tui/test_render_visual_grammar.py` — class `TestBodyFooter`
  spans lines 271-392 with 6 tests. Tuple-entry constructions are at
  L277 and L293 only; L314, L335, L352 use no-arg `BodyFooter()`; the
  final test at L360-392 verifies `_swap_renderer` does not mount a
  BodyFooter for empty kinds. Two options:
  1. Delete `TestBodyFooter` outright (recommended — covers behaviour
     that no longer exists in production after H1+H4).
  2. Rewrite each test to use str entries (`BodyFooter("INFO 2")`) and
     drop the CSS/streaming variants whose only purpose was to gate the
     dead-key footer.
  Pick (1). Document the deletion in the commit message.
- `tests/tui/test_tool_pipeline_quick_wins.py:311-318` —
  `TestQW06BodyFooterText` constructs `BodyFooter(("y", "copy"))`.
  Delete the class.
- `tests/tui/test_mount_axis_race.py:410, 428` — both sites import
  `BodyFooter` for assertions. Update to assert no BodyFooter mounts
  after axis-race resolution.
- `tests/tui/test_tool_body_renderer_regression.py:442-479`
  (`TBR-LOW-01`) asserts BodyFooter is mounted as descendant of block
  body after a JSON swap. After H1 there is no descendant. Delete the
  test (the inverse — that no BodyFooter mounts — is covered by
  `test_no_body_renderer_passes_footer` in TBV-H1).

**Frame compose contract — unchanged for footer:**

`BodyFrame.compose()` already handles `footer is None` (`_frame.py:70-71`:
*"if self._footer is not None: yield self._footer"*). For TBV-H4 EMPTY/
FALLBACK paths the `body=None` capability is added separately (see
TBV-H4 fix block, where `BodyFrame.__init__` body type widens to
`RenderableType | Widget | None` and `compose` skips the body slot when
None).

### Tests (5)

- `test_no_body_renderer_passes_footer` — walks each of the seven
  BodyFrame-producing renderers (json, code, diff, shell, search,
  table, log) — i.e. the renderers that pass `footer=` today — calls
  `build_widget()` on a synthetic payload, asserts the resulting
  `BodyFrame._footer` is `None`. EmptyStateRenderer and FallbackRenderer
  are deliberately excluded at step 1 because they do not yet return a
  `BodyFrame`; TBV-H4 (later commit) migrates them and adds equivalent
  coverage in `test_empty_renderer_uses_body_frame` /
  `test_fallback_renderer_uses_body_frame`. Browser renderers are also
  excluded because they only override the (now-deleted) `footer_entries`
  ClassVar; they do not pass a `footer=` kwarg.
- `test_no_tuple_entries_in_body_renderers` — greps the renderers package
  for `BodyFooter\(\(` and the literal `("y",` (covers both rendered and
  source-tuple forms; catches both `("y", "copy")` and `("c", "csv")`);
  asserts zero hits across `hermes_cli/tui/body_renderers/*.py` excluding
  `_grammar.py` (which still defines the class).
- `test_footer_entries_classvar_removed` — `from
  hermes_cli.tui.body_renderers.base import BodyRenderer; assert not
  hasattr(BodyRenderer, "footer_entries")` — guards regression of the
  base.py:21 ClassVar.
- `test_body_frame_compose_handles_none_footer` — instantiates `BodyFrame(header=None, body=Static(""), footer=None)`,
  composes, asserts no exception and no `BodyFooter` in `query()`.
- `test_pressing_y_on_focused_panel_is_no_op` — mounted ToolPanel with a JSON body,
  press `y`, assert clipboard untouched and no action invoked (use `app.clipboard` mock).

---

## TBV-H2 — Body footer is authored, not generated (concept §879 violation)

### Problem

Concept §879 (verbatim): *"The footer's affordance list is **generated**, not
authored. `tool_panel/_actions.py::_collect_hints` reads (phase, kind, density,
focus) and yields candidate hints; `_render_hints` formats them; `_truncate_hints`
drops by priority when width is tight. Hints are derived from the axes — no
static tables, no per-widget hint authoring."*

`BodyFooter(("y", "copy"))` calls in renderers are exactly *static tables /
per-widget hint authoring*. They also bypass the IL-3 microcopy gate
(`tests/tui/test_invariants.py::TestIL3MicrocopyForm`), which only walks
`_collect_hints` outputs.

### Fix

Removing BodyFooter (TBV-H1) closes this. Add a new IL gate to keep it closed:

- New invariant **IL-12 (TBV)**: no module under `body_renderers/`
  imports `BodyFooter` *except* `_grammar.py` (defines it) and
  `_frame.py` (TYPE_CHECKING forward-reference for the `footer:
  "BodyFooter | None"` annotation).
  Walk `body_renderers/*.py`, parse imports, reject any `BodyFooter`
  symbol on the import line in any module other than the two-file
  exemption list. (Numbered IL-12 because
  IL-9..IL-11 are already taken in `tests/tui/test_invariants.py` for
  view-mirror ordering, ERR-sticky aggregation, and pressure gates —
  verified by `grep -n "class TestIL" tests/tui/test_invariants.py`.)

The IL gate replaces the missing IL-3 coverage of static body footer text.

`BodyFooter` itself **stays defined in `_grammar.py`** — the class survives
as a piece of grammar primitives even though it has zero live callers
after H1+H4. Rationale: deleting it would mean re-introducing it later
under a different name when the next non-renderer chrome surface needs
a footer-strip primitive, which is wasted churn. The gate (IL-12) is on
**import scoped to the body renderers package**, which permits the
class definition while preventing renderer regression. TBV-H3's strict
`__init__` (str-only) keeps the surviving class self-consistent with the
microcopy contract; if a future caller appears, it must pass strings —
not tuples — making §893 conformance the only callable path.

### Tests (3)

- `test_il12_no_body_footer_imports_in_renderers` — ast-walks every module under
  `body_renderers/`, asserts none imports `BodyFooter`.
- `test_il12_known_violation_caught` — meta-test: temp file with `from
  hermes_cli.tui.body_renderers._grammar import BodyFooter` is detected.
- `test_il12_exempt_modules_not_flagged` — `_grammar.py` (defines
  `BodyFooter`) and `_frame.py` (TYPE_CHECKING forward-reference)
  both contain `BodyFooter` references; gate must not flag either.

---

## TBV-H3 — Microcopy form `[y] copy` violates concept §893

### Problem

Concept §893 (verbatim): *"Bracket-key form. Bound key wraps the inner glyph:
`[c]opy`, `[r]etry`, `[Esc]exit-scroll`, `[↵]expand`. Single letters lowercase;
named keys (Esc / ↵ / F1 / Shift+D) keep their canonical casing inside the
brackets. **Never `[C]opy` or `[c] copy`** — no space, no shifted letter."*

`_grammar.py:367-370` renders `BodyFooter` entries as:

```python
if isinstance(entry, tuple):
    key, label = entry
    t.append(f"[{key}]", style=...)
    t.append(f" {label}", style=...)   # ← leading space, label rendered separately
```

This always produces `[c] copy` (or `[y] copy`), never `[c]opy`. Direct
concept violation. The form is also wrong even when the key is correct.

The IL-3 microcopy gate (`test_invariants.py:531-568`) only walks
`_collect_hints` output, so it doesn't catch BodyFooter-rendered strings.

### Fix

TBV-H1 removes all `tuple` entries from BodyFooter callers, so the buggy
`[{key}] {label}` branch becomes dead. Two options:

1. **Preferred:** delete the tuple-entry branch from `BodyFooter.render()` —
   tuples are no longer a supported entry type after TBV-H1.
2. **Alternative:** keep the branch but rewrite to emit inner-glyph form
   (`[c]opy` from `("c", "copy")` by splicing key into label) — useful only if
   BodyFooter is later reused outside renderers.

Pick (1): less code, no live callers, easier to gate.

```python
# _grammar.py — BodyFooter.render() after fix
def render(self) -> "object":
    colors = self._colors if self._colors is not None else SkinColors.default()
    sep = f" {glyph('·')} "
    t = Text()
    for i, entry in enumerate(self._entries):
        if i:
            t.append(sep, style=Style(color=colors.separator_dim))
        if not isinstance(entry, str):
            raise TypeError(
                f"BodyFooter accepts only str entries; got {type(entry).__name__}. "
                "Per concept §879, key affordances belong on FooterPane (resolver-driven), "
                "not BodyFooter."
            )
        t.append(entry, style=Style(color=colors.muted))
    return t
```

Update `BodyFooter.__init__` type hint:

```python
def __init__(self, *entries: str, **kwargs) -> None: ...
```

### Tests (4)

- `test_body_footer_rejects_tuple_entries` — `BodyFooter(("c", "copy"))` raises `TypeError`.
- `test_body_footer_accepts_str_entries` — `BodyFooter("INFO 3", "WARN 1")` renders as `INFO 3 · WARN 1`.
- `test_body_footer_separator_uses_glyph_dot` — verify `·` separator and dim style.
- `test_il3_no_bracket_space_label_form_anywhere` — extend IL-3: scan owner paths for the regex `r"\[[a-z]\]\s+\w"` (e.g. `[c] copy`); assert zero matches outside test files.

---

## TBV-H4 — Inconsistent body chrome across KIND (concept §161 violation)

### Problem

Concept §161: *"**Empty (kind=empty) — tool produced no stdout.** Header
retains category + outcome; body is suppressed entirely (no row); footer keeps
`[c]opy` only when something *was* captured (e.g. exit code)."*

Rendered chrome today by KIND:

| Kind     | Header rule       | Body          | Body footer (BodyFooter) |
|----------|-------------------|---------------|--------------------------|
| JSON     | `— json —`        | Syntax        | `[y] copy` (TBV-H1)      |
| CODE     | `path · NN lines` | Syntax        | `[y] copy`               |
| DIFF     | `N file(s) ...`   | Diff body     | `[y] copy`               |
| SHELL    | `path · header`   | log body      | `[y] copy`               |
| SEARCH   | `…`               | hit list      | `[y] copy`               |
| TABLE    | `R rows · C cols` | Table         | `[y] copy · [c] csv`     |
| LOG      | `— log —`         | log body      | `INFO N · WARN N · ERROR N` (3 plain strings) |
| EMPTY    | *(no BodyFrame)*  | Static msg    | *(no footer)*            |
| FALLBACK | *(no BodyFrame)*  | Text          | *(no footer)*            |

Three drift modes:

1. EMPTY/FALLBACK skip BodyFrame entirely → no header rule, no margin-bottom from
   `BodyFrame.body-frame--default`. Concept §357 (Tier×Kind table) implies all
   non-suppressed bodies share the same frame chrome.
2. LOG uses BodyFooter as a stat strip (`INFO N · WARN N · ERROR N`), not as
   key affordances. After TBV-H1 the footer slot is empty — stats need a
   different home.
3. TABLE uses BodyFooter for two affordances (`[y] copy · [c] csv`) where
   `csv` is **a label without a binding** — there is no `Binding(..., "export_csv", ...)`
   anywhere in the codebase. Verified by `grep -rn '"export_csv"\|action_export_csv'`.

### Fix

**Frame normalisation:**

First widen `BodyFrame` to permit a header-only frame (concept §161
mandates "body is **suppressed entirely (no row)**"):

- `_frame.py:44-48` — change the `body` parameter type from
  `RenderableType | Widget` to `RenderableType | Widget | None`.
- `_frame.py:65-69` — gate the body slot on `if self._body is not None:`
  (the body-slot block inside `compose()`; the header at L63-64 and
  footer at L70-71 are unchanged). Header-only frames yield only the
  header Static.
- `_frame.py:24-30` — update the BodyFrame class docstring to note
  that `body` may also be `None` (header-only frame, used by
  EmptyStateRenderer per concept §161).

With that capability in place:

- `EmptyStateRenderer.build_widget` (`empty.py:64-68`): wrap in a
  `BodyFrame(header=build_rule(category_label, colors=...), body=None,
  footer=None)`. Per concept §161 the body row is suppressed; only the
  category + outcome rule remains. Today's code mounts a bare Static and
  skips the rule (concept drift). Restore the rule; drop the body row.

  **`category_label` content** — `EmptyStateRenderer._build_message()`
  (`empty.py:36-56`) already produces the exact label string we want as
  the rule. Format today: `<category-msg> [· {elapsed}s] [· exit {N}]`
  where `<category-msg>` is one of `"No output"`, `"No matches"`,
  `"Empty file"`, `"No content"`, `"No result"` (per `_get_empty_message`,
  `empty.py:12-22`). The elapsed/exit suffix is appended only when those
  payload fields are populated.

  Cases (verbatim outputs from `_build_message`):

  | Empty payload state                              | rule label (as-is)                   |
  |--------------------------------------------------|--------------------------------------|
  | Shell, no exit_code, no finished_at              | `No output`                          |
  | Shell, exit_code=2, elapsed=0.34s                | `No output · 0.34s · exit 2`         |
  | Search, no exit_code, finished_at present (1.0s) | `No matches · 1.00s`                 |
  | File, no exit_code, no elapsed                   | `Empty file`                         |

  No new formatter is introduced. `EmptyStateRenderer.build_widget`
  passes the existing `_build_message()` return value as the
  `build_rule(...)` label argument — same string, different sink (rule
  label vs body Static). No ENOENT branch, no stderr branch are
  introduced; if those become desired in future, that is a separate
  spec.
- `FallbackRenderer.build_widget` — currently inherited from base. Override
  to wrap in `BodyFrame(header=build_rule("unclassified · plain text",
  colors=...), body=text, footer=None)`. Fallback retains the body (plain
  text is meaningful payload, distinct from EMPTY); only the rule moves
  out of the body Text into the header slot. Today the unclassified-rule
  is appended *inside* `build()` text (`fallback.py:40-43`), which means
  it scrolls with content instead of sitting at the top.

**LOG stats:** move the `INFO N · WARN N · ERROR N` stat strip into the
**header rule** label, replacing the bare `— log —` rule. `build_rule`
adds the `─── <label> ────` framing dashes automatically; the `label`
argument is just the inner text. Header text below is the `label` only:

```python
# log.py:202 — was: header=build_rule("log", colors=...)
header = build_rule(
    f"log · INFO {n_info} · WARN {n_warn} · ERROR {n_err}",
    colors=self.colors,
)
# Renders as: ─── log · INFO N · WARN N · ERROR N ────
```

**Streaming note.** LOG is a non-streaming kind today (`shell` is the only
streamer; `LogRenderer.supports_streaming` defaults to `False` via
`base.py:20`). Counts are computed once at `build_widget()` from the
finalised raw output, so a static header label is sufficient. If LOG is
ever promoted to streaming, the counts would need to migrate back to a
live element — out of scope here; flagged so a future streaming spec
revisits.

**TABLE:** drop the `("c", "csv")` entry. The `[c]opy` affordance comes from
FooterPane already (concept §885). No CSV export action exists; do not
advertise it.

### Behavior table

| Kind     | After fix: header rule              | Body                  | BodyFooter |
|----------|-------------------------------------|-----------------------|------------|
| JSON     | `— json —`                          | Syntax                | None       |
| CODE     | `path · NN lines`                   | Syntax                | None       |
| DIFF     | `N file(s) changed`                 | Diff body             | None       |
| SHELL    | `path · header`                     | log body              | None       |
| SEARCH   | (existing)                          | hit list              | None       |
| TABLE    | `R rows · C cols`                   | Table                 | None       |
| LOG      | `log · INFO N · WARN N · ERROR N`   | log body              | None       |
| EMPTY    | `<category> · <outcome>` rule       | (suppressed, no row)  | None       |
| FALLBACK | `unclassified · plain text` rule    | Text                  | None       |

### Tests (9)

- `test_empty_renderer_uses_body_frame` — `EmptyStateRenderer(...).build_widget()`
  returns a `BodyFrame` with non-None header.
- `test_fallback_renderer_uses_body_frame` — same for `FallbackRenderer`.
- `test_fallback_rule_in_header_not_body` — assert the "unclassified" rule
  appears once and is not embedded inside the body Text.
- `test_log_header_includes_stats` — `LogRenderer.build_widget()` header label
  contains `INFO`, `WARN`, `ERROR`.
- `test_log_zero_counts_render_as_zero` — header for an info-only log shows
  `WARN 0 · ERROR 0` (no suppression).
- `test_table_no_csv_entry` — `TableRenderer.build_widget()._footer` is `None`;
  rendered output never contains the substring `csv`.
- `test_all_renderers_yield_body_frame_when_payload_present` — parametrised
  over each renderer with non-empty payload; assert each returns a `BodyFrame`.
- `test_empty_renderer_has_no_body_row` — concept §161 ("body is suppressed
  entirely (no row)"): asserts `EmptyStateRenderer.build_widget()._body is
  None` and that the composed widget tree contains a header Static and no
  body slot. Documents that `_get_empty_message()` is no longer rendered
  in the body chrome (the empty-state message used to appear in the body;
  with §161 honoured it disappears — the category + outcome on the rule
  carries the signal).
- `test_body_frame_accepts_none_body` — `BodyFrame(header=Text("x"),
  body=None, footer=None)` composes successfully; `query()` yields exactly
  one Static (the header) and no body Static.

---

## TBV-M1 — JSON `word_wrap=False` causes silent horizontal overflow

### Problem

`json.py:142, 182, 190` all set `word_wrap=False` on the `Syntax(...)` body.
A JSON line longer than the viewport (e.g. a serialised page snapshot
containing escaped HTML) runs off the right edge with no scroll affordance,
no ellipsis, and no truncation marker. Visible in the audit screenshot:
the `"snapshot": "..."` line vanishes past the terminal's right border.

The UX guarantees list (concept §219-225) is partially in tension here:
"no surprise re-flow" is not directly violated (no reflow occurs), but
"most useful block is most prominent" is — the user can see only the
first ~viewport-cols characters of the most important line. (The header
"Concept references" entry for this clause is "§220 (UX guarantees —
read)" referring to the section, not a single line.)

### Fix

Set `word_wrap=True` for JSON bodies. Long string values (snapshots, base64,
URLs) wrap at viewport boundary and remain readable. Compatible with
the HERO body height contract section (§128): wrapped lines participate
in height clamps + `…+N more` chips normally — they are counted as
additional rows just like un-wrapped lines, so the clamp behaviour is
unchanged.

Three call sites in `json.py`: lines 142, 182, 190.

For consistency, `code.py` keeps `word_wrap=False` (source code is
column-significant; wrapping would distort indentation). JSON is value-
oriented; wrapping is safe.

### Tests (3)

- `test_json_renderer_word_wrap_enabled` — inspect the `Syntax` instance's
  attributes after `build_widget()`; assert `word_wrap is True`.
- `test_json_long_string_wraps_in_render` — render a payload with a 500-char
  string value; capture rendered output; assert no line exceeds an arbitrary
  120-col cap.
- `test_code_renderer_keeps_word_wrap_disabled` — regression: render a
  code block with a 200-column line through `CodeRenderer.build_widget()`
  and a fixed-width Console; capture rendered output and assert the long
  line is **not** wrapped (its width on screen equals its source width up
  to the renderer's clamp). Behavioural test rather than `Syntax`
  attribute introspection — `Syntax.word_wrap` is not part of rich's
  public API and may rename across versions.

---

## TBV-M2 — Age microcopy locks at "5m" forever (no tick past 300s)

### Problem

`tool_panel/_completion.py:133-135`:

```python
def _schedule_age_ticks(self) -> None:
    for delay in (10.0, 60.0, 300.0):
        self.set_timer(delay, self._tick_age)
```

Three timers fire at +10s, +60s, +300s. After 5 minutes, no further timer
runs; the microcopy is frozen at whatever `_format_age(300)` produced
(`"completed 5m ago"`). A panel left open for an hour will still claim
"5m ago".

`_format_age` itself supports hours (`elapsed_s // 3600`) — the hour branch
is dead code under the current schedule.

### Fix

Replace the one-shot list with a self-rescheduling tick that picks the next
delay based on current age:

```python
def _schedule_age_ticks(self) -> None:
    # Cancel any prior chain so re-completion / re-mount doesn't spawn
    # parallel timer chains that all fire forever.
    prior = getattr(self, "_age_timer", None)
    if prior is not None:
        try:
            prior.stop()
        except Exception:
            _log.debug("age tick prior-timer stop failed", exc_info=True)
    self._age_timer = self.set_timer(10.0, self._tick_age)

def _tick_age(self) -> None:
    if not self.is_mounted:
        return
    completed_at = getattr(self, "_completed_at", None)
    if completed_at is None:
        return
    elapsed = int(time.monotonic() - completed_at)
    block = getattr(self, "_block", None)
    if block is None or not getattr(block, "is_mounted", False):
        return
    if hasattr(block, "set_age_microcopy"):
        from ._footer import _format_age
        block.set_age_microcopy(_format_age(elapsed))

    # Reschedule with cadence matching display granularity:
    #   < 60s  → tick every 10s   (matches "Ns ago")
    #   < 1h   → tick every 30s   (matches "Nm ago"; over-tick is cheap)
    #   ≥ 1h   → tick every 600s  (matches "Nh ago")
    if elapsed < 60:
        next_delay = 10.0
    elif elapsed < 3600:
        next_delay = 30.0
    else:
        next_delay = 600.0
    self._age_timer = self.set_timer(next_delay, self._tick_age)
```

Single-chain invariant — `_age_timer` always holds the *next* pending tick
handle. Re-entry to `_schedule_age_ticks` cancels the prior chain before
starting a new one, so multi-completion paths can never spawn parallel
chains.

### Tests (5)

- `test_age_tick_reschedules_under_one_minute` — call `_tick_age()` with
  elapsed=20s; assert a 10s timer is scheduled and stored in
  `self._age_timer`.
- `test_age_tick_reschedules_under_one_hour` — elapsed=600s; assert 30s timer.
- `test_age_tick_reschedules_over_one_hour` — elapsed=4000s; assert 600s timer.
- `test_age_tick_stops_on_unmount` — set `is_mounted=False`; assert no new timer
  scheduled.
- `test_age_tick_replaces_existing_timer_on_reschedule` — call
  `_schedule_age_ticks()` twice; assert the first timer's `.stop()` was
  invoked and `self._age_timer` references the second handle (no parallel
  chains).

---

## TBV-M3 — Compact summary has no canonical body chrome

### Problem

`tool_panel/_footer.py:245-260` `_render_compact_body`:

```python
self.mount(Static(summary, classes="compact-summary"))
```

In `hermes.tcss` there is no `compact-summary` rule defining indent /
margin / colour. The Static inherits whatever ambient styles the BodyPane
provides. Under default skin this happens to land at `padding-left:1` (BodyPane),
so the rendered text is at column +2 — but no contract enforces it.

After TBV-H4 every other kind renders inside a `BodyFrame`. Compact summary
remains the lone outlier. Visual stability across density tiers (concept
§357-365 Tier×Kind table — the per-tier header/body/footer contract that
holds across DEFAULT/COMPACT/TRACE) wants the same chrome rules applied.

### Fix

Wrap the compact summary in a `BodyFrame` matching the other kinds:

```python
def _render_compact_body(self) -> None:
    # Existing function-local import in _footer.py:246 already imports
    # DensityTier; preserve it. Add the BodyFrame deferred import
    # alongside.
    from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
    from hermes_cli.tui.body_renderers._frame import BodyFrame
    from textual.widgets import Static
    self.query("*").remove()
    summary = self._renderer.summary_line(
        density=DensityTier.COMPACT,
        cls_result=getattr(self._renderer, "cls_result", None),
    )
    if summary == "(no output)" and self._block is not None:
        for attr in ("_all_plain", "_content_lines", "_plain_lines"):
            lines = getattr(self._block, attr, None)
            if isinstance(lines, list) and lines:
                summary = f"({len(lines)} rows)"
                break
    self.mount(
        BodyFrame(
            header=None,
            body=Static(summary, classes="compact-summary"),
            footer=None,
            density=DensityTier.COMPACT,
        )
    )
```

`BodyFrame` with `header=None, footer=None` composes just the body Static.
The `body-frame--compact` tier class gives compact summaries the same
margin/spacing as non-compact bodies. (TBV-H1 deletes the
`BodyFrame.body-frame--compact > BodyFooter { display: none; }` rule at
`_frame.py:40` and the three `BodyFooter` rules at `hermes.tcss:1247-1254`;
this M3 fix does not depend on any of them.)

### Tests (3)

- `test_compact_body_wrapped_in_body_frame` — call `_render_compact_body()` on
  a BodyPane stub; assert child is `BodyFrame` with `density==COMPACT`.
- `test_compact_summary_text_preserved` — output text inside BodyFrame body
  matches `summary_line(density=COMPACT)`.
- `test_compact_no_output_fallback_path` — empty renderer + non-empty block
  lines: summary becomes `"(N rows)"` form, still wrapped in BodyFrame.

---

## TBV-M4 — IL gate hole: hardcoded `("y", ...)` was undetectable

### Problem

Several invariants exist (IL-1..IL-8). None caught the dead-key footer
because:

- IL-3 walks `_collect_hints` outputs → BodyFooter is authored upstream of
  that.
- IL-5 walks status chips → BodyFooter is not a status chip.
- IL-12 (proposed in TBV-H2) covers the import; doesn't cover string content
  or source tuple literals like `("y", "copy")` that survive in defaults.

### Fix

Add **IL-13 (TBV)**: scan a **narrow set of TUI chrome paths** for two
patterns in non-test files:

1. The rendered literal `[y]` (regex `r"\[y\]"`) — catches strings emitted
   by any future renderer chrome.
2. The source tuple form `("y", "copy")` (regex
   `r'\(\s*"y"\s*,\s*"copy"\s*\)'`) — catches dead-key defaults like the
   deleted `footer_entries` ClassVar. Specifically pinned to the label
   `"copy"` so it does **not** false-positive on legitimate input prompts
   such as `("y", "yes")` or `("y", "enter")` that exist in
   `hermes_cli/main.py`, `cli/config.py`, `cli/auth.py`, `cli/setup.py`,
   `cli/mcp_config.py`, `cli/plugins_cmd.py`, `cli/uninstall.py`,
   `cli/skills_hub.py`, `cli/backup.py`, `cli/fallback_cmd.py`,
   `tui/services/keys.py:120`, etc.

**Scan roots (explicit, not "all owner paths"):**

- `hermes_cli/tui/body_renderers/`
- `hermes_cli/tui/tool_blocks/`
- `hermes_cli/tui/tool_panel/`

Excluded: `hermes_cli/tui/services/` (contains key-binding tuples like
`("y", "enter")`), `hermes_cli/cli/` (contains yes/no prompts), all
`tests/` paths.

Both checks skip files under `tests/`. Implementation in
`tests/tui/test_invariants.py` mirroring IL-3 structure. Numbered IL-13
because IL-9..IL-11 are already taken (see TBV-H2) and IL-12 is reserved
for the BodyFooter-import gate.

### Tests (5)

- `test_il13_no_y_bracket_in_owner_paths` — walk owner paths; regex
  `r"\[y\]"`; assert zero hits.
- `test_il13_no_y_copy_tuple_in_chrome_paths` — walk the three chrome
  scan roots; regex `r'\(\s*"y"\s*,\s*"copy"\s*\)'`; assert zero hits.
- `test_il13_yes_no_prompts_not_flagged` — meta-test: temp file with
  `("y", "yes")` and `("y", "enter")` placed under a chrome scan root
  is **not** flagged (regex requires the label `"copy"`).
- `test_il13_known_violations_caught` — meta-test: temp file with
  `"[y] copy"` and a temp file with `("y", "copy")`; both detected.
- `test_il13_test_files_and_non_chrome_paths_exempt` — gate skips files
  under `tests/`, `hermes_cli/cli/`, and `hermes_cli/tui/services/`.

---

## Implementation order

1. **TBV-H1 (single commit, all pieces)** — in one commit:
   (a) delete `footer_entries` ClassVar at `body_renderers/base.py:21`;
   (b) drop every `footer=BodyFooter(...)` kwarg and the `BodyFooter`
   symbol from each renderer's `_grammar` import (json/code/diff/shell/
   search/table/log);
   (c) delete the three `_block.py:355, 361, 366` references in
   `replace_body_widget`;
   (d) update or delete every test consumer enumerated above
   (`test_renderer_framing.py`, `test_render_visual_grammar.py`,
   `test_tool_pipeline_quick_wins.py`, `test_mount_axis_race.py`,
   `test_tool_body_renderer_regression.py`).

   These steps must land together because partial application produces
   transient runtime breakage: deleting only the ClassVar (a) would
   leave production renderers raising `AttributeError` on first
   `cls.footer_entries` consult; tightening BodyFooter (H3) before
   removing the renderer callers would surface `TypeError` on every
   tool render. Atomic landing avoids a window of broken main.

2. **TBV-H3** — apply BodyFooter str-only `__init__` strictness in a
   second commit, immediately after step 1. By this point no production
   caller passes tuples; this commit is purely defensive (catches
   future regressions before runtime).
3. **TBV-H4** — widen `BodyFrame.body` to accept `None`; frame
   normalisation (Empty, Fallback, Log, Table). Depends on the
   `BodyFrame` body-None capability landing in the same commit as the
   EmptyStateRenderer change.
4. **TBV-M3** — wrap compact summary in BodyFrame. Depends on H4 visual
   parity.
5. **TBV-M1** — JSON `word_wrap=True`. Independent.
6. **TBV-M2** — age microcopy reschedule. Independent.
7. **TBV-H2 (IL-12)** + **TBV-M4 (IL-13)** last — gates only meaningful
   after the upstream fixes pass; otherwise CI is red on the wrong
   commit.

---

## Test file layout

```python
# tests/tui/test_tool_body_footer_hygiene.py

class TestTBVH1NoFooterInBodyRenderers:        # 5 tests
class TestTBVH2IL12NoBodyFooterImport:         # 3 tests
class TestTBVH3MicrocopyForm:                  # 4 tests
class TestTBVH4BodyChromeNormalisation:        # 9 tests
class TestTBVM1JsonWordWrap:                   # 3 tests
class TestTBVM2AgeMicrocopyTicks:              # 5 tests
class TestTBVM3CompactBodyFrame:               # 3 tests
class TestTBVM4IL13NoDeadYKey:                 # 5 tests
# Total: 37 tests
```

All tests use renderer-class instantiation against synthetic `ToolPayload`
fixtures + `_FakeApp` for `app.config`, reusing the existing
`tests/tui/conftest.py` fixtures already consumed by
`test_renderer_framing.py` (notably `_make_payload`, `_FakeApp`,
`SkinColors.default()`). No full app runs. The microcopy tick
test uses a `_FakeBlock(is_mounted=True)` plus `monkeypatch.setattr(time,
"monotonic", ...)`. The IL-12 / IL-13 gates use AST walks (IL-12) and
regex line scans (IL-13) consistent with existing IL-1 / IL-3 patterns.

---

## Out of scope

- New concept clauses, axes, or contract surfaces (rejected under freeze).
- FooterPane resolver internals — already concept-compliant.
- Per-skin footer colour audits — not raised by this audit.
- StreamingRenderer (no BodyFrame; out of scope until streaming axis spec).
- Hint-pipeline `_collect_hints` candidates that still emit
  `("y", "copy")` tuples (e.g.
  `tests/tui/test_tool_panel_hint_pipeline.py`,
  `tests/tui/test_quick_wins_b_footer_header.py`). Concept §997 binds
  the copy key to `c`; the resolver-side reconciliation is a separate
  spec. TBV scope is BodyFooter chrome only.

---

## Concept doc impact

None. This spec is entirely **code-side** conformance to v3.6 clauses §161,
§879, §885, §893, §997, and §1037. No edits to `docs/concept.md` are required
or proposed; freeze through 2026-05-11 is respected.
