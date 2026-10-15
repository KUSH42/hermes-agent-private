# Tool Call System — Microcopy + Confidence Surface Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** M2, M3, M5, M6, L1 (→ MC-7 in this spec) from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_microcopy_and_confidence.py`
**Estimated tests:** 18

---

## Summary

Cross-cutting cleanup pass — the small things that, in aggregate,
"separate a console from a UI" (concept §Microcopy contract, line 879).
Five issues from the audit consolidate here:

- **M2.** Microcopy violations: `_streaming.py:76` "↓ N new lines" not the
  canonical `↓ N more-rows`; `_header.py:925/937/941` lowercase status
  chips; `_header.py:492` flash default sentence-case; `_header.py:853`
  docstring echoes old lowercase chip text and will become stale.
- **M3.** Footer visibility gated on user-override flag instead of tier.
- **M5.** Confidence thresholds scattered across
  `body_renderers/__init__.py:127–208` (0.5 / 0.7 / 0.8 hard-coded).
- **M6.** Low-confidence disclosure caption stamped on `cls_result` but
  no renderer renders it.
- **L1 (→ MC-7).** Streaming KIND hint sniff threshold `_MIN_HINT_PREFIX_BYTES = 8`
  undocumented in `services/tools.py:1272`.

Final-pass spec; lands after specs 01–05. None of these changes alter
contracts; they correct violations of contracts already shipped.

---

## MC-1 — Status chip casing

### Problem

`_header.py:925, 937, 941` render `"…starting"`, `"…finalizing"`,
`"cancelled"` in lowercase. Concept §Microcopy contract rule 5 (line 877):

> Status chips mirror the rule. `DONE`, `ERR`, `CANCEL`, `STREAMING` —
> uppercase short forms, never sentence-case ("Done") or long forms
> ("completed successfully").

### Fix

Replace inline strings with module-level constants:

```python
# tool_blocks/_header.py
_CHIP_STARTING   = "…STARTING"
_CHIP_FINALIZING = "…FINALIZING"
_CHIP_CANCELLED  = "CANCELLED"
_CHIP_DONE       = "DONE"
_CHIP_ERR        = "ERR"
_CHIP_STREAMING  = "STREAMING"
```

Lines 925/937/941 reference the constants. The class docstring at line 853
(`_phase_chip — STARTED "…starting", CANCELLED "cancelled"`) must also be
updated to reflect the uppercase forms. Future status chips added in the
same module pull from this table (no more inline strings).

### Tests (4)

- `test_starting_chip_uppercase` — phase=STARTED, brief render → text contains `"…STARTING"`, not `"…starting"`
- `test_finalizing_chip_uppercase` — phase=COMPLETING with no kind yet → `"…FINALIZING"`
- `test_cancelled_chip_uppercase` — phase=CANCEL → `"CANCELLED"`
- `test_no_lowercase_status_chips_in_module` — meta-test: grep `_header.py` for `"…starting"`, `"…finalizing"`, `"cancelled"`, assert zero matches outside the constant definitions

---

## MC-2 — Live-tail "more rows" chip + hyphenation

### Problem

`tool_blocks/_streaming.py:76`:

```python
self.update(f"  ↓ {n} new lines  ")
```

Concept (line 185) — chip text is `↓ N more rows`. Plus microcopy rule 3:
each rendered hint ≤14 chars including brackets/key; rule "hyphenate
multi-word" — `"more rows"` should be `"more-rows"`.

### Fix

```python
# tool_blocks/_streaming.py
_MORE_ROWS_CHIP = "↓ {n} more-rows"   # 12 chars at n=5, 14 chars at n=99, 15 at n=999
self.update(_MORE_ROWS_CHIP.format(n=n))
```

The 14-char hint limit (concept rule 3) applies only to hint-row entries;
the live-tail badge is body chrome, not a hint row. No truncation needed.

(Padding spaces removed; container provides padding via CSS.)

### Tests (3)

- `test_more_rows_chip_canonical` — n=5 → text equals `"↓ 5 more-rows"`
- `test_more_rows_chip_length` — n=5 → len == 12; n=99 → len == 14
- `test_more_rows_no_padding_spaces` — assert no leading/trailing whitespace

---

## MC-3 — Flash labels lowercase imperative

### Problem

`_header.py:492`:

```python
flash_label: str = "✓ Copied"
```

Concept rule 2 (line 873) — verb-first, lowercase, no period.

### Fix

```python
flash_label: str = "✓ copied"
```

Sweep all `flash_label` parameter defaults for sentence-case strings; bring
all to lowercase imperative. Known violations beyond `_header.py:492`:
- `widgets/code_blocks.py:104` — `"✓ Copied"` default

Note: direct `HintBar.hint` assignments (e.g. `anim_config_panel.py:566`)
are status strings, not `flash_label` parameters — out of scope for this rule.

### Tests (2)

- `test_flash_default_label_lowercase` — assert default arg in `_header.py` is `"✓ copied"`
- `test_no_sentence_case_flash_labels` — meta-test: grep `hermes_cli/tui/**/*.py` for `flash_label.*"✓ [A-Z]"` patterns (match only the parameter default form), assert zero

---

## MC-4 — Footer visibility decoupled from user-override flag

### Problem

`tool_panel/_core.py:309–313`:

```python
footer_visible = (
    tier != DensityTier.COMPACT
    and not self._user_collapse_override
    and self._has_footer_content()
)
```

Resolver already decides footer visibility per tier
(`layout_resolver.py:232–236`). Compounding `_user_collapse_override`
into the subscriber re-couples; `_user_collapse_override` is already a
resolver input. Footer flickers/persists on auto-collapse paths.

### Fix

`LayoutDecision.footer_visible: bool` already exists (`layout_resolver.py:189`).
`resolve_full()` already computes it correctly at lines 232–237.

The problem: subscribers in `ToolBlockLayoutResolver` are typed as
`Callable[[DensityTier], None]`. The subscriber `_on_tier_change`
receives only the tier and then re-synthesizes a `LayoutDecision` locally
using `self._user_collapse_override`, bypassing the resolver's output.
Rebuilding `LayoutInputs` in the subscriber to call `resolve_full()` is
impractical — `LayoutInputs` has 8 required positional fields (phase,
is_error, has_focus, user_scrolled_up, user_override, user_override_tier,
body_line_count, threshold) that cannot be reliably reconstructed from
panel state alone.

**Correct fix:** widen the subscriber protocol so listeners receive the
full `LayoutDecision` instead of just the tier:

```python
# layout_resolver.py
# Change listener type:
self._listeners: list[Callable[[LayoutDecision], None]] = []

# In resolve():
def resolve(self, inputs: LayoutInputs) -> DensityTier:
    decision = self.resolve_full(inputs)
    if decision.tier != self._tier:
        self._tier = decision.tier
        for fn in self._listeners:
            fn(decision)      # pass full decision, not just tier
    return decision.tier
```

```python
# tool_panel/_core.py  (_on_tier_change)
def _on_tier_change(self, decision: LayoutDecision) -> None:
    """Resolver subscriber — receives full LayoutDecision; delegate directly."""
    self._apply_layout(decision)
```

`_apply_layout` already reads `decision.footer_visible` at line 378; no
change to `_apply_layout` required. The `subscribe()` call site in
`_core.py` must update the passed callable signature to match.

### Tests (3)

- `test_footer_hidden_at_compact` — `resolve_full(inputs(tier=COMPACT))` → `decision.footer_visible False`
- `test_footer_hidden_when_user_collapsed` — `resolve_full(inputs(user_collapsed=True))` → `decision.footer_visible False`
- `test_footer_visible_default_no_collapse` — `resolve_full(inputs(user_collapsed=False))` with non-COMPACT result → `decision.footer_visible True`

Note: tests target `resolve_full()` directly on the resolver (no widget required).

---

## MC-5 — `KIND_MIN_CONFIDENCE` named constant

### Problem

`body_renderers/__init__.py:127–208` — confidence thresholds 0.5, 0.7,
0.8 sprinkled inline. Concept §KIND impl map (line 522) names
`KIND_MIN_CONFIDENCE` as a single named constant in
`content_classifier.THRESHOLDS`.

### Fix

`content_classifier.py` exists at `hermes_cli/tui/content_classifier.py`.
Add `THRESHOLDS` there:

```python
# hermes_cli/tui/content_classifier.py
THRESHOLDS = {
    "KIND_MIN_CONFIDENCE":       0.5,  # ≤ this → fall to RawTextRenderer (existing: strict >)
    "KIND_DISCLOSURE_BAND_LOW":  0.5,  # band is conf > 0.5 and conf < 0.7 (strict bounds, matching __init__.py:198)
    "KIND_DISCLOSURE_BAND_HIGH": 0.7,
    "KIND_HIGH_CONFIDENCE":      0.8,  # above this → strict-rule overrides relaxed (__init__.py:189)
}
```

Important: `body_renderers/__init__.py:198` uses `confidence > 0.5`
(strictly greater-than). `KIND_DISCLOSURE_BAND_LOW` therefore encodes the
lower *exclusive* bound. **Do not change the boundary from `>` to `>=`
when replacing the literal** — that would silently widen the disclosure
band and change behavior. Use `_CONF["KIND_DISCLOSURE_BAND_LOW"]` in the
existing `> 0.5` expression unchanged.

```python
# body_renderers/__init__.py
from hermes_cli.tui.content_classifier import THRESHOLDS as _CONF
# Replace literal 0.5 / 0.7 / 0.8 with _CONF["KIND_MIN_CONFIDENCE"] etc.
```

### Tests (3)

- `test_thresholds_defined` — `THRESHOLDS` dict contains all four keys
- `test_no_inline_confidence_literals` — meta-test: grep `body_renderers/__init__.py` for `0\.[578]` confidence literals → zero
- `test_below_min_falls_to_raw` — `pick_renderer(cls_result(conf=0.4))` → `PlainBodyRenderer` (the codebase fallback; there is no `RawTextRenderer`) regardless of declared kind

---

## MC-6 — Low-confidence disclosure caption rendered

### Problem

`__init__.py:199–201` stamps `_low_confidence_disclosed` flag via
`object.__setattr__`, but no renderer reads it. Concept M6 (line 521 +
hint pipeline) — when classifier confidence is in the disclosure band
(0.5–0.7), the renderer should surface a caption like
`"⚠ low-confidence: <KIND>"` so the user knows the chosen renderer is a
guess.

### Fix

`BodyRenderer.build()` is `@abstractmethod` — concrete logic cannot be
added there. The correct injection point is `build_widget()`, which is
already concrete and already handles `_user_forced_caption_renderable()`
via the same `rl.write()` pattern (`base.py:94–102`).

```python
# body_renderers/base.py  (build_widget, after _user_forced_caption_renderable)
from rich.console import Group
from rich.text import Text

def build_widget(self, density: "DensityTier | None" = None) -> "Widget":
    from hermes_cli.tui.widgets import CopyableRichLog
    rl = CopyableRichLog(highlight=False, markup=False)
    forced_cap = self._user_forced_caption_renderable()
    if forced_cap is not None:
        rl.write(forced_cap)                  # user-forced caption first
    if getattr(self.cls_result, "_low_confidence_disclosed", False):
        rl.write(self._low_confidence_caption())  # low-conf caption second
    rl.write(self.build())
    return rl

def _low_confidence_caption(self) -> "Text":
    return Text(
        f"⚠ low-confidence: {self.cls_result.kind.value}",
        style=self.colors.muted,   # `colors` is a @property, not _colors()
    )
```

Ordering: `_user_forced` caption first (user intent), low-confidence
caption second (classifier confidence notice), then body. When only one
flag is set the other caption is omitted entirely.

Caption microcopy: `"⚠ low-confidence: <kind>"` — lowercase, hyphenated,
no period. Length cap: depends on kind name, but all current kinds are
≤6 chars so total ≤ 21 chars. (Caption is body content, not a hint;
14-char rule applies only to hints.)

### Tests (3)

- `test_low_conf_caption_present` — cls_result.confidence=0.6, kind=DIFF → rendered body contains `"⚠ low-confidence: diff"`
- `test_high_conf_no_caption` — confidence=0.85 → no caption row
- `test_low_conf_caption_styled_muted` — assert caption uses `colors.muted` style

---

## MC-7 — Document streaming KIND hint sniff threshold

### Problem

`services/tools.py:1272`:

```python
_MIN_HINT_PREFIX_BYTES = 8
```

No comment explaining why 8, no relation to concept's 256-byte
classification window. Per spec convention, magic numbers in services/
need a docstring or constant comment.

### Fix

```python
# services/tools.py
# SLR-3: streaming_kind_hint sniff window. 8 bytes is the smallest prefix
# at which the strongest format markers can be detected unambiguously
# (e.g. `diff --` for diff, `{` plus 1+ whitespace+key char for json,
# `def `/`class `/`function ` for code). Smaller windows produce
# false-positive hints on leading whitespace or shebang lines; larger
# windows delay the hint past the 100ms perceived-hang threshold on slow
# tools. The full classification window is 256 bytes (concept §KIND
# implementation map); the *hint* window is deliberately smaller to
# surface the icon swap before the classifier runs at COMPLETING.
_MIN_HINT_PREFIX_BYTES = 8
```

No code change — comment-only. Counts as a spec deliverable because it
prevents future "why is this 8?" review churn.

### Tests (0)

Comment-only; no test (concept §Other Common Operations: comments
explaining *why* are documentation, not behaviour). The meta-test in
MC-5 already enforces "no inline magic"; this satisfies that for the
remaining hint-threshold constant.

---

## Implementation order

1. **MC-1** — status chip constants; smallest, zero-risk
2. **MC-2** — live-tail chip rename; one-line text change
3. **MC-3** — flash label sweep; trivial
4. **MC-4** — footer visibility refactor; `LayoutDecision.footer_visible`
   already exists; only `_on_tier_change` changes (pass `LayoutInputs` to
   `resolve_full()` instead of synthesizing inline)
5. **MC-5** — confidence thresholds constants; pure refactor
6. **MC-6** — low-conf caption render; depends on MC-5 thresholds
7. **MC-7** — comment-only; can land any time

---

## Test file layout

```python
# tests/tui/test_microcopy_and_confidence.py

class TestStatusChipCasing: ...           # 4 tests (MC-1)
class TestLiveTailChip: ...               # 3 tests (MC-2)
class TestFlashLabels: ...                # 2 tests (MC-3)
class TestFooterVisibility: ...           # 3 tests (MC-4)
class TestConfidenceThresholds: ...       # 3 tests (MC-5)
class TestLowConfidenceCaption: ...       # 3 tests (MC-6)
# MC-7 has no tests (comment-only)
# Total: 18 tests
```

All fixture-only; no app run required. Meta-tests use `pathlib.Path`
+ regex grep on the source file.

---

## Concept.md updates

§Microcopy contract — append "enforced via meta-tests in
`test_microcopy_and_confidence.py::TestStatusChipCasing` and
`TestLiveTailChip`."

§KIND implementation map — append "thresholds live in
`content_classifier.THRESHOLDS`; `KIND_MIN_CONFIDENCE = 0.5`,
disclosure band 0.5–0.7."

§Note on streaming KIND hint (SLR-3) — append "`_MIN_HINT_PREFIX_BYTES = 8`
is documented inline; full classifier window remains 256 bytes."
