# Convergence — Attachment Skin Tokens Spec (SPEC-X-DESIGN-TOKENS)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IB-DSGN-2, X-4
**Test file:** `tests/tui/test_attachment_skin_tokens.py`
**Estimated tests:** ~8

---

## Summary

Centralise attachment-related colours into named DESIGN.md tokens shared by
`ImageBar`, `InlineImageBar`, the StatusBar `📎N` chip, and `AttachmentChip`.
Today the chip text is hard-coded `style="dim"`; the shimmer reuses
`spinner-shimmer-dim` / `spinner-shimmer-peak`; the InlineThumbnail border
uses `$panel-lighten-1`. Skin authors can't theme attachments
independently of the spinner palette.

---

## X-DT-1 — Define five tokens in all bundled skins

### Problem

No `attachment-chip-*` tokens exist in any bundled DESIGN.md. Current code
hard-codes spinner tokens and literal styles at:

- `hermes_cli/tui/widgets/status_bar.py:1177-1178` — `ImageBar.render()` reads
  `spinner-shimmer-dim` / `spinner-shimmer-peak` directly from
  `get_css_variables()` instead of dedicated attachment tokens.
- `hermes_cli/tui/widgets/status_bar.py:1196` — `ImageBar.update_images()`
  constructs `Text(f"📎 {names}", style="dim")` with a literal style string.
- `hermes_cli/tui/widgets/inline_media.py:254` — `InlineThumbnail` DEFAULT_CSS
  uses `$panel-lighten-1` as the border token.

Skin authors who want to retheme the attachment chrome must override the shared
spinner tokens, changing the spinner appearance as a side-effect.

### Fix

Add five new keys to every bundled skin DESIGN.md under `colors:` (all 11
skins in `hermes_cli/skins/*/DESIGN.md`):

```yaml
colors:
  # ...existing...
  attachment-chip-fg: "$accent"
  attachment-chip-bg: "$panel"
  attachment-chip-shimmer-dim: "$spinner-shimmer-dim"
  attachment-chip-shimmer-peak: "$spinner-shimmer-peak"
  attachment-chip-remove-fg: "$error"
```

These default to existing tokens, so a skin that receives the new keys without
other changes is visually identical to the current state. The `attachment-chip-remove-fg`
token defaults to `$error`; this is intentional (remove affordances use error
colour by convention across the app) and is not covered by the
`$accent`/`$panel` alias rule — skin authors may differ it independently.

### Tests (1)

- `test_design_tokens_present_in_all_bundled_skins` — iterates the 11
  directories under `hermes_cli/skins/`; for each `DESIGN.md`, reads the
  `colors:` block (parse via `yaml.safe_load` or the project's skin-payload
  loader); asserts the following five keys are present as keys in `colors:`:
  `attachment-chip-fg`, `attachment-chip-bg`, `attachment-chip-shimmer-dim`,
  `attachment-chip-shimmer-peak`, `attachment-chip-remove-fg`; reports which
  skin and which keys are missing on failure. (Does not import Python modules;
  runs against YAML only.)

---

## X-DT-2 — Update DEFAULT_CSS and render() to use tokens

### Problem

Three hard-coded references remain after X-DT-1 lands the tokens in skin files:

**1. `hermes_cli/tui/widgets/inline_media.py:250-255`** — `InlineThumbnail`
DEFAULT_CSS uses `$panel-lighten-1` as border colour:

```python
# widgets/inline_media.py:246
class InlineThumbnail(TooltipMixin, Widget):
    DEFAULT_CSS = """
    InlineThumbnail {
        border: solid $panel-lighten-1;   # ← hard-coded, not a chip token
    }
    """
```

**2. `hermes_cli/tui/widgets/status_bar.py:1173-1188`** — `ImageBar.render()`
reads shimmer colours from the spinner namespace:

```python
# widgets/status_bar.py:1173
def render(self) -> "RenderResult":
    if self._shimmer_base is not None and self._shimmer_timer is not None:
        try:
            _sv = self.app.get_css_variables()
            _sdim  = _sv.get("spinner-shimmer-dim",  "#6e6e6e")   # ← wrong key
            _speak = _sv.get("spinner-shimmer-peak", "#cccccc")   # ← wrong key
        except Exception:
            _sdim, _speak = "#6e6e6e", "#cccccc"
```

**3. `hermes_cli/tui/widgets/status_bar.py:1196`** — `update_images()` uses
`style="dim"` instead of the CSS-var token:

```python
base_text = Text(f"📎 {names}", style="dim")  # ← literal style
```

### Fix

**Step A — Add a module-level helper** in
`hermes_cli/tui/widgets/status_bar.py` (near the top of the `ImageBar`
section, above the class definition):

```python
# widgets/status_bar.py — after the ImageBar section comment
_ATTACHMENT_CSS_DEFAULTS: dict[str, str] = {
    "attachment-chip-fg":           "#a0a0a0",
    "attachment-chip-bg":           "#1e1e2e",
    "attachment-chip-shimmer-dim":  "#6e6e6e",
    "attachment-chip-shimmer-peak": "#cccccc",
    "attachment-chip-remove-fg":    "#ef5350",
}

def _get_attachment_css_vars(skin_vars: dict[str, str]) -> dict[str, str]:
    """Return all five attachment CSS-var values, falling back to hard-coded defaults."""
    return {k: skin_vars.get(k, v) for k, v in _ATTACHMENT_CSS_DEFAULTS.items()}
```

The hard-coded hex fallbacks are neutral mid-greys / a dark panel / a soft red
that approximate the `$accent` / `$panel` / `$error` aliases without requiring
any skin to be loaded. They are only reached when `get_css_variables()` fails
entirely (exception path) or when a custom skin omits the keys.

**Step B — Update `ImageBar.render()`** to use the new helper and correct keys.
Note: X-DT-3 Step C will restructure this try block to capture `_raw`
separately; implement X-DT-2 Step B as shown here, then apply X-DT-3's
restructuring on top:

```python
# widgets/status_bar.py — ImageBar.render()
def render(self) -> "RenderResult":
    if self._shimmer_base is not None and self._shimmer_timer is not None:
        try:
            _av = _get_attachment_css_vars(self.app.get_css_variables())
        except Exception:
            _av = dict(_ATTACHMENT_CSS_DEFAULTS)
        return shimmer_text(
            self._shimmer_base,
            self._shimmer_tick,
            dim=_av["attachment-chip-shimmer-dim"],
            peak=_av["attachment-chip-shimmer-peak"],
            period=15,
            skip_ranges=self._shimmer_skip,
        )
    return self._static_content
```

**Step C — Replace the `style="dim"` literal** in `ImageBar.update_images()`
(`status_bar.py:1196`) with a token-driven Rich style. `ImageBar.render()`
returns a Rich `Text` renderable; CSS variables do not automatically apply to
Rich text styles the way they do to Textual widget CSS. The foreground colour
must therefore be applied explicitly via `get_css_variables()`, using the same
`_get_attachment_css_vars` helper:

```python
# widgets/status_bar.py — ImageBar.update_images()
def update_images(self, images: list) -> None:
    if images:
        self.display = True
        names = ", ".join(getattr(img, "name", str(img)) for img in images)
        try:
            _av = _get_attachment_css_vars(self.app.get_css_variables())
        except Exception:
            _av = dict(_ATTACHMENT_CSS_DEFAULTS)
        fg = _av["attachment-chip-fg"]
        base_text = Text(f"📎 {names}", style=fg)
        self._static_content = base_text
        self._shimmer_once(base_text)
    else:
        self.display = False
        self._shimmer_stop()
        self._static_content = Text()
        self.refresh()
```

**Step D — Forward-looking DEFAULT_CSS stub** for `AttachmentChip` in
`inline_media.py`. `InlineThumbnail.DEFAULT_CSS` is unchanged (keeps
`$panel-lighten-1` for the border — the scope of this spec is the five chip
tokens, not the thumbnail border). The `AttachmentChip` widget and
`._x-affordance` CSS class do not yet exist; they are introduced by
**SPEC-IB-INTERACTIVE**. However, this spec establishes the correct token
names so that when SPEC-IB-INTERACTIVE commits `AttachmentChip`, its
`DEFAULT_CSS` should reference:

```python
# widgets/inline_media.py — AttachmentChip.DEFAULT_CSS
# Committed as part of SPEC-IB-INTERACTIVE, not this spec.
# Shown here for reference to confirm token names are correct.
DEFAULT_CSS = """
AttachmentChip {
    color: $attachment-chip-fg;
    background: $attachment-chip-bg;
}
AttachmentChip ._x-affordance {
    color: $attachment-chip-remove-fg;
}
"""
```

Note: the Textual CSS vars (`$attachment-chip-fg` etc.) work for Textual widget
CSS but NOT for Rich `Text` renderables returned from `render()`. The
`ImageBar.render()` and `update_images()` paths use the Python helper
`_get_attachment_css_vars()` to apply colours explicitly (Steps B and C above).

### Behavior table

| Skin var present? | `render()` shimmer source | `update_images()` text style |
|------------------|--------------------------|------------------------------|
| Yes (new tokens)  | `attachment-chip-shimmer-*` from `_get_attachment_css_vars()` | `attachment-chip-fg` hex applied as Rich style |
| No (legacy skin)  | `_ATTACHMENT_CSS_DEFAULTS` hard-coded hex | `_ATTACHMENT_CSS_DEFAULTS["attachment-chip-fg"]` hex |
| `get_css_variables()` raises | `_ATTACHMENT_CSS_DEFAULTS` hex | `_ATTACHMENT_CSS_DEFAULTS` hex |

### Tests (5)

- `test_attachment_chip_falls_back_to_defaults_when_token_missing` — imports
  `_get_attachment_css_vars` and `_ATTACHMENT_CSS_DEFAULTS` from
  `hermes_cli.tui.widgets.status_bar`; calls `_get_attachment_css_vars({})`;
  asserts the returned dict equals `_ATTACHMENT_CSS_DEFAULTS` (all five keys
  present, all values are the hard-coded hex fallbacks, not `"$accent"` literal
  strings — the YAML aliases are resolved by the skin parser before reaching
  this helper).
- `test_image_bar_render_uses_attachment_shimmer_tokens` — constructs an
  `ImageBar`, injects a mock `app.get_css_variables()` returning
  `{"attachment-chip-shimmer-dim": "#111111", "attachment-chip-shimmer-peak": "#eeeeee"}`;
  calls `_shimmer_once(some_text)` then `render()`; asserts the `shimmer_text`
  call received `dim="#111111"` and `peak="#eeeeee"` (patch `shimmer_text` to
  capture args).
- `test_image_bar_render_falls_back_when_no_attachment_tokens` — same as above
  but `get_css_variables()` returns `{}`; asserts fallback hex values from
  `_ATTACHMENT_CSS_DEFAULTS` are used.
- `test_image_bar_update_images_uses_attachment_chip_fg` — calls
  `update_images([img])` on an `ImageBar` with a mock `app.get_css_variables()`
  returning `{"attachment-chip-fg": "#ccaaff"}`; asserts that
  `_static_content._style` (the Rich `Text` base style) equals `"#ccaaff"` and
  does NOT contain the literal string `"dim"`.
- `test_attachment_chip_css_token_names_documented` — static assertion (no
  widget instantiation) that imports `_ATTACHMENT_CSS_DEFAULTS` from
  `hermes_cli.tui.widgets.status_bar` and asserts the five expected keys are
  present: `"attachment-chip-fg"`, `"attachment-chip-bg"`,
  `"attachment-chip-shimmer-dim"`, `"attachment-chip-shimmer-peak"`,
  `"attachment-chip-remove-fg"`. Acts as a change-detector: if a token is
  renamed, this test fails alerting the implementer to update the
  SPEC-IB-INTERACTIVE DEFAULT_CSS reference as well. Does NOT import
  `AttachmentChip` (which does not exist until SPEC-IB-INTERACTIVE lands).

---

## X-DT-3 — Lint gate: warn on missing attachment tokens

### Problem

There is no automated check that catches a future skin author forgetting these
tokens. The existing **IL-S1** gate
(`tests/tui/test_invariants.py:1760`, verified by
`tests/tui/test_skin_var_diagnostics.py`) tests that `get_css_variables()`
*call sites* log on *exception*. It does not test that specific keys are
present in the returned dict.

A separate per-key presence check is needed: when `ImageBar.render()` (or
any future attachment widget) calls `get_css_variables()` and the result is
missing one of the five attachment tokens, the application should emit one
`_log.warning` per missing key per widget per first-paint, not per frame.

### Fix

**Step A — Add a module-level required-keys set** in
`hermes_cli/tui/widgets/status_bar.py` alongside `_ATTACHMENT_CSS_DEFAULTS`:

```python
# widgets/status_bar.py — after _ATTACHMENT_CSS_DEFAULTS
_ATTACHMENT_REQUIRED_KEYS: frozenset[str] = frozenset(_ATTACHMENT_CSS_DEFAULTS)
```

**Step B — Add a `_check_attachment_tokens(skin_vars, widget_name)` helper**
in the same file. `_log` must already exist in `status_bar.py`
(`_log = logging.getLogger(__name__)` at module level); do not re-import
`logging`:

```python
# widgets/status_bar.py — module level (no new import needed)

def _check_attachment_tokens(skin_vars: dict[str, str], widget_name: str) -> None:
    """Warn once if any required attachment token is absent from the skin."""
    missing = _ATTACHMENT_REQUIRED_KEYS - skin_vars.keys()
    for key in sorted(missing):
        _log.warning(
            "%s: skin is missing attachment token %r — using fallback",
            widget_name,
            key,
        )
```

**Step C — Call the checker in `ImageBar.render()`** using the `skin_vars` dict
already retrieved for `_av` (avoid a second `get_css_variables()` call),
guarded by a `_tokens_checked` flag so it fires at most once per widget
instance (not per frame):

```python
# widgets/status_bar.py — ImageBar.__init__
self._tokens_checked: bool = False

# widgets/status_bar.py — ImageBar.render(), inside the try block after _av is set
# _av was set by: _av = _get_attachment_css_vars(self.app.get_css_variables())
# Pass the raw skin_vars — but since _av has already resolved fallbacks,
# we must pass the original skin_vars before fallback application.
# Restructure the try block to capture raw skin_vars separately:

try:
    _raw = self.app.get_css_variables()
    _av = _get_attachment_css_vars(_raw)
    if not self._tokens_checked:
        _check_attachment_tokens(_raw, self.__class__.__name__)
        self._tokens_checked = True
except Exception:
    _av = dict(_ATTACHMENT_CSS_DEFAULTS)
```

This restructuring captures `_raw` once and reuses it for both the fallback
resolution and the presence check, with no redundant `get_css_variables()` call.

**Step D — Extend the invariant test file** at
`tests/tui/test_attachment_skin_tokens.py` with an `TestLintGate` class (see
Test file layout below).

### Behavior table

| Token missing? | `_tokens_checked` | Action |
|---------------|-------------------|--------|
| Yes, first paint | False | Emit `_log.warning` for each missing key; set `_tokens_checked = True` |
| Yes, subsequent paints | True | Silent (no repeat spam) |
| No (all present) | any | No warning emitted |

### Tests (2)

- `test_il_s1_required_keys_constant_matches_defaults` — imports
  `_ATTACHMENT_REQUIRED_KEYS` and `_ATTACHMENT_CSS_DEFAULTS` from
  `hermes_cli.tui.widgets.status_bar`; asserts
  `_ATTACHMENT_REQUIRED_KEYS == frozenset(_ATTACHMENT_CSS_DEFAULTS)`.
  This is a change-detector: if a key is added to `_ATTACHMENT_CSS_DEFAULTS`
  but `_ATTACHMENT_REQUIRED_KEYS` is not updated (or vice versa), this test
  fails. Skin coverage is verified by `test_design_tokens_present_in_all_bundled_skins`
  (X-DT-1); this test validates the Python side only.
- `test_il_s1_warning_logged_when_token_missing_from_custom_skin` — creates an
  `ImageBar` instance (no app mount); injects `app.get_css_variables()` returning
  `{"attachment-chip-fg": "#aaa"}` (four keys absent); calls
  `_check_attachment_tokens({"attachment-chip-fg": "#aaa"}, "ImageBar")`
  directly; captures `logging.WARNING`-level records from logger
  `hermes_cli.tui.widgets.status_bar`; asserts exactly four warning records
  are emitted, each containing the name of one missing key.

---

## Implementation order

1. **X-DT-1** — author five tokens in all 11 bundled skin DESIGN.md files.
   No code changes. Prerequisite for X-DT-2 and X-DT-3 tests to pass.
2. **X-DT-2** — add `_ATTACHMENT_CSS_DEFAULTS` helper, update `ImageBar.render()`
   and `update_images()` in `status_bar.py`. Do NOT commit the `AttachmentChip`
   DEFAULT_CSS block — that is SPEC-IB-INTERACTIVE's responsibility. Only the
   token names (established in X-DT-1) need to pre-exist for SPEC-IB-INTERACTIVE
   to reference them correctly.
3. **X-DT-3** — add `_ATTACHMENT_REQUIRED_KEYS`, `_check_attachment_tokens`,
   `_tokens_checked` flag; extend tests.

Dependencies: X-DT-1 → X-DT-2 (tests read real skin files). X-DT-2 → X-DT-3
(lint checker references the same keys constant).

---

## Test file layout

```python
# tests/tui/test_attachment_skin_tokens.py

class TestSkinTokenCoverage:        # 1 test (X-DT-1 — YAML only, no Python imports)
    test_design_tokens_present_in_all_bundled_skins

class TestDefaultCssTokenUsage:     # 5 tests (X-DT-2)
    test_attachment_chip_falls_back_to_defaults_when_token_missing
    test_image_bar_render_uses_attachment_shimmer_tokens
    test_image_bar_render_falls_back_when_no_attachment_tokens
    test_image_bar_update_images_uses_attachment_chip_fg
    test_attachment_chip_css_token_names_documented

class TestLintGate:                 # 2 tests (X-DT-3)
    test_il_s1_required_keys_constant_matches_defaults
    test_il_s1_warning_logged_when_token_missing_from_custom_skin

# Total: 8 tests
```

All tests use targeted mocks (`_make_mock_app`, `_inject_app` patterns from
`test_skin_var_diagnostics.py`) or direct function calls. No full app
runs required.

---

## Risks

- Skin churn — must touch all 11 bundled DESIGN.md files. Mitigate by
  authoring tokens as `$accent` / `$panel` aliases so visual no-op.
  Exception: `attachment-chip-remove-fg` defaults to `$error` (intentional;
  see X-DT-1 Fix note).
- DESIGN.md schema change must round-trip through the design-md skill;
  verify export+re-import with the existing test.
- The `AttachmentChip` DEFAULT_CSS reference in X-DT-2 Step D is documentation
  only; the actual CSS block is committed by SPEC-IB-INTERACTIVE. No code
  from this spec adds a CSS rule that references a non-existent widget class.
- Order dependency across specs: this spec must land before SPEC-IB-VISUAL and
  SPEC-X-CONSOLIDATE (both reference the five token names in CSS). SPEC-IB-INTERACTIVE
  must land after or alongside this spec so the `AttachmentChip` DEFAULT_CSS
  references already-defined tokens.
