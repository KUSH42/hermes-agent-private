# TUI Spec 25 — Architecture hygiene III: invariant gate widening + widget split

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-16)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (HYG3-1..20)
**Severity:** HIGH (HYG3-1..6); MED (HYG3-7..13); LOW (HYG3-14..20)
**Test file:** `tests/tui/test_hygiene_iii.py`
**Estimated tests:** ~30 new stubs in `test_hygiene_iii.py` + 2 gate expansions in `test_invariants.py`

---

## Summary

Three invariant gates landed in Specs 14/15/19 have logic holes that silently
pass survivors of the very issues they were meant to catch:

- **HYG3-1** — `ILANSI-1._CANONICAL_FILE` still points at `_ansi.py`, which
  ARC2-16 renamed to `ansi.py`. The gate now flags the canonical file itself;
  `pytest tests/tui/test_invariants.py::TestILANSI1` fails on `main` today.
- **HYG3-2** — `ARC2-3._imported_subpkg` returns `None` for any module path
  with `len(parts) <= 3`, so `from hermes_cli.tui.widgets import _strip_ansi`
  (parts `[hermes_cli, tui, widgets]`, len=3) slips through.
- **HYG3-3** — `ILCFT-1` is hard-coded to four owner files
  (`bash_service.py`, `sessions.py`, `overlays/_legacy.py`,
  `emoji_registry.py`). All widget-side `@work(thread=True)` workers escape
  the gate.

This spec **widens each of those three gates first**, then lands the deferred
**ARC2-8 widget-package lazy-load** (HYG3-4) and the matching widgets-`__all__`
declaration (HYG3-5) so the existing `test_no_private_names_in_all_exports`
test starts enforcing on the package that needs it most. The widget split is
the gate-relevant work, not just polish — promoting the widgets `__all__` flips
the ARC2-17 invariant from inert to live.

Land this **first** in the v3 spec series so the other v3 specs can rely on
the widened gates to surface additional drift they otherwise might miss.

---

## HYG3-1 [HIGH] ILANSI-1 invariant gate points at the wrong canonical file

### Problem

`tests/tui/test_invariants.py:3982`:

```python
_CANONICAL_FILE = "hermes_cli/tui/_ansi.py"
```

ARC2-16 (Spec 14) renamed `_ansi.py → ansi.py`. The shim re-exporter at the
old name no longer exists in the source tree (only `ansi.py` survives, with
the real `re.compile("\x1b[...")` and `def strip_ansi(...)` bodies). The
gate's `_py_files()` generator skips `_CANONICAL_FILE` but then yields the
real owner (`ansi.py`), so `test_no_strip_ansi_fundef_outside_ansi_py` fails
today:

```
AssertionError: ILANSI-1 violation — strip_ansi FunctionDef outside _ansi.py:
  hermes_cli/tui/ansi.py:34: def strip_ansi()
```

### Why it bites

ILANSI-1 is the only thing preventing rogue `_ANSI_RE` re-definitions across
the TUI. A gate that fails on `main` is functionally a gate that gets
disabled (the next ANSI regex copy-paste passes review unimpeded once
someone xfails the test).

### Fix

1. `tests/tui/test_invariants.py:3982`:
   ```python
   _CANONICAL_FILE = "hermes_cli/tui/ansi.py"
   ```
2. Update the docstring at lines 3971-3979: every reference to `_ansi.py`
   becomes `ansi.py`. Update the tag prose at line 3979: still
   `# il-ansi-1-exempt` (tag name unchanged; only the path moves).
3. The `_PROJECT_ROOT` calc (line 3983) is path-agnostic; no change.
4. Add `test_canonical_file_exists` to `TestILANSI1` (see Tests below).

### New tests (1) + verification (1)

- **New:** `test_canonical_file_exists` — `assert (_PROJECT_ROOT / _CANONICAL_FILE).exists()`.
  Regression-resistance test that would have caught the ARC2-16 rename. Add
  to `TestILANSI1`.
- **Verification:** After the fix, both pre-existing tests
  (`test_no_esc_re_compile_outside_ansi_py`, `test_no_strip_ansi_fundef_outside_ansi_py`)
  must pass without further change. Run them to confirm; do not modify them.

---

## HYG3-2 [HIGH] ARC2-3 cross-package private-import gate has a logic hole

### Problem

`tests/tui/test_invariants.py:4549-4557`:

```python
def _imported_subpkg(self, module: str) -> str | None:
    """Return the sub-package name for an imported module, or None if top-level."""
    # hermes_cli.tui.SUBPKG._private => SUBPKG
    # hermes_cli.tui.module => None (top-level)
    parts = module.split(".")
    if len(parts) <= 3:
        return None
    subpkg = parts[3]
    return subpkg if subpkg in self._SUB_PACKAGES else None
```

Two logic holes:

1. **Package-root imports** (`len(parts) == 3 and parts[2] in _SUB_PACKAGES`):
   `from hermes_cli.tui.widgets import _strip_ansi` has `module="hermes_cli.tui.widgets"`,
   `parts=["hermes_cli","tui","widgets"]`, `len=3`. The guard returns `None`,
   short-circuits the `and` chain in the violation predicate, and the import
   is silently accepted — even though `_strip_ansi` is unambiguously a
   private name being yanked across the `widgets` package boundary.
2. **Top-level importers** (importer in `hermes_cli/tui/<file>.py`, no
   sub-package). `_importer_subpkg` (line 4540) returns `None`. The
   violation predicate uses `importer_subpkg != imported_subpkg` plus
   `imported_subpkg is not None` — with importer `None`, the comparison
   succeeds, but a typical companion guard ANDs the importer check first.
   Result: a top-level module that imports `from hermes_cli.tui.widgets.utils
   import _format_elapsed_compact` (a private name from a sub-package's
   internal module) is not flagged.

### Survivors the current gate does not flag

Verified by grep against the post-ARC2-13 source:

| File:line | Import |
|---|---|
| `tool_blocks/__init__.py:69` | `from hermes_cli.tui.widgets import _strip_ansi` |
| `tool_blocks/_block.py:21` | `from hermes_cli.tui.widgets import CopyableRichLog, _boost_layout_caches` |
| `tool_blocks/_streaming.py:28` | `from hermes_cli.tui.widgets import ..., _strip_ansi` |
| `services/theme.py:78` | `from hermes_cli.tui.widgets import _clear_hint_cache, ...` |
| `sub_agent_panel.py:18` (top-level importer) | `from hermes_cli.tui.widgets.utils import _format_elapsed_compact` |

ARC2-13 renamed the underscore originals to public names (`_strip_ansi → strip_ansi`,
`_format_elapsed_compact → format_elapsed_compact`) inside their owner
modules, but the consumer sites still grab the private re-export.

### Why it bites

ARC2-3 exists to draw a clean "underscore = sub-package private" line.
Today the gate enforces it only when **both** sides are 4+ part paths AND
both subpackages are in `_SUB_PACKAGES`. That is much narrower than the
spec language. New cross-pkg private imports will keep landing because the
gate signals nothing.

### Fix — exact AST patch for `_imported_subpkg`

Before (lines 4549-4557):

```python
def _imported_subpkg(self, module: str) -> str | None:
    """Return the sub-package name for an imported module, or None if top-level."""
    parts = module.split(".")
    if len(parts) <= 3:
        return None
    subpkg = parts[3]
    return subpkg if subpkg in self._SUB_PACKAGES else None
```

After:

```python
def _imported_subpkg(self, module: str) -> str | None:
    """Return the sub-package name for an imported module.

    Returns:
        - The sub-package name if `module` is `hermes_cli.tui.<sub>` or
          `hermes_cli.tui.<sub>.<anything>` and `<sub>` is in _SUB_PACKAGES.
        - None if `module` is exactly `hermes_cli.tui` or a top-level
          file path inside it (no sub-package).
    """
    parts = module.split(".")
    # hermes_cli.tui.<sub>[.<...>]: need at least 3 parts AND parts[2] = sub.
    if len(parts) < 3:
        return None
    if parts[:2] != ["hermes_cli", "tui"]:
        return None
    subpkg = parts[2]
    return subpkg if subpkg in self._SUB_PACKAGES else None
```

The violation predicate that calls `_imported_subpkg` is in the walker
method of the same class. Anchor the patch by searching for the unique
string `importer_subpkg is not None` — only one occurrence should exist
in `test_invariants.py`. The exact patch:

```python
if (
    importer_subpkg is not None
    and imported_subpkg is not None
    and importer_subpkg != imported_subpkg
):
```

After:

```python
if (
    imported_subpkg is not None
    and (importer_subpkg is None or importer_subpkg != imported_subpkg)
):
```

This handles both holes: the `len(parts)==3` package-root import (hole 1,
where `imported_subpkg` is now non-None for `hermes_cli.tui.widgets`) and
the top-level importer (hole 2, where `importer_subpkg is None` but the
import still crosses a sub-package boundary).

### Producer-side cleanup (after gate widens)

Five sites listed above will trip the widened gate. For each:

1. `tool_blocks/__init__.py:69` — change to `from hermes_cli.tui.widgets import strip_ansi`.
2. `tool_blocks/_block.py:21` — change `_boost_layout_caches` to its public
   re-export (`boost_layout_caches` — promote in `widgets/utils.py` first).
   Add `"boost_layout_caches"` to both the `_LAZY_MAP` in HYG3-4 and the
   `__all__` skeleton in HYG3-5 under the `# renderers` or `# public utility
   names` grouping.
3. `tool_blocks/_streaming.py:28` — change `_strip_ansi` to `strip_ansi`.
4. `services/theme.py:78` — `_clear_hint_cache` is reasonably private to
   the `status_bar.py` module. Promote (`clear_hint_cache`) or tag the
   import `# il-arc-3-exempt: theme reload must invalidate private status-bar cache`.
   Recommended: promote (it has only one consumer besides the owner).
5. `sub_agent_panel.py:18` — change `_format_elapsed_compact` to
   `format_elapsed_compact`. After HYG3-4's lazy-load refactor the name is
   resolved via `_LAZY_MAP` rather than a static re-export; verify
   `"format_elapsed_compact"` is present in `_LAZY_MAP` during impl.

### New tests (2) + verification (1)

- `test_imported_subpkg_resolves_package_root` — parametrized:
  `("hermes_cli.tui.widgets", "widgets")`,
  `("hermes_cli.tui.tool_blocks._streaming", "tool_blocks")`,
  `("hermes_cli.tui", None)`,
  `("hermes_cli.tui.app", None)`,
  `("hermes_cli.tui.not_a_pkg", None)`.
- `test_top_level_importer_flagged_for_subpkg_private` — synthesise a fake
  file pair: importer `hermes_cli/tui/sub_agent_panel.py`, import target
  `hermes_cli.tui.widgets.utils` name `_format_elapsed_compact` → assert
  violation. (Use the same harness as the existing class; in-memory AST
  rather than real files.)
- **Verification step (not a new test):** After all five producer fixes,
  run the existing `test_no_private_cross_pkg_imports` in
  `tests/tui/test_invariants.py` and confirm zero violations. This is the
  regression-resistance assertion; do not add a duplicate test in
  `test_hygiene_iii.py`. The estimated count of 3 tests for this section
  covers only the two new unit tests above plus this verification note.

---

## HYG3-3 [HIGH] ILCFT-1 gate hard-codes 4 owner paths

### Problem

`tests/tui/test_invariants.py:4426-4431`:

```python
_OWNER_PATHS = [
    "hermes_cli/tui/services/bash_service.py",
    "hermes_cli/tui/services/sessions.py",
    "hermes_cli/tui/overlays/_legacy.py",
    "hermes_cli/tui/emoji_registry.py",
]
```

Spec 15 / EXC-V2 framed `safe_call_from_thread` as the **canonical
boundary** for worker-side UI mutation. The gate only enforces that
boundary inside four hand-picked files. Every widget-side `@work(thread=True)`
body is uncovered.

### Why it bites

The hardcoded list does not auto-grow with the codebase. New widget worker
bodies keep getting written bare — same RuntimeError-on-shutdown bug class
the helper exists to prevent. Process smell: the gate's scope drifts from
the spec's intent every time a new worker lands outside the four files.

### Survivors that will surface after widening (verified)

Scanned `hermes_cli/tui/**/*.py` for `@work(thread=True)` decorators whose
bodies contain `call_from_thread`:

| File:line | Owner method | Currently in try? |
|---|---|---|
| `widgets/tte_widget.py:84` | `_run_animation` (outer try wraps it via line 74) | yes — but see HYG3-6: the try wraps the whole body, so the gate's `in_try` check passes; we still want `safe_call_from_thread` here for the explicit semantics |
| `widgets/tte_widget.py:94` | `_run_animation` finally branch | yes (inner try at L93) |
| `widgets/prose.py:433` | (worker body, name TBD at impl) | no — guarded only by an `is_mounted` check; gate will flag |
| `widgets/inline_media.py:275` | `_load_strips` precursor | re-verify in impl |
| `widgets/inline_media.py:436` | `_load_strips` | yes (outer try) — see HYG3-13 for the deeper fix |
| `widgets/media.py:186` | TBD | re-verify in impl |
| `widgets/code_blocks.py:367` | `_render_mermaid_async` mounted branch | yes |
| `widgets/code_blocks.py:376` | `_render_mermaid_async` unmounted branch | yes (see HYG3-10) |
| `widgets/status_bar.py:1275` | TBD | yes — but `.exception` swallow (see HYG3-13) |

Net new violations after widening: at least one (the bare `prose.py:433` call).
Several are already in a `try` so they pass the `in_try` check — they are
not gate violations, but HYG3-6/HYG3-10/HYG3-13 prescribe the
`safe_call_from_thread` migration as a separate sweep.

### Fix — exact patch

Before (line 4426-4431):

```python
_OWNER_PATHS = [
    "hermes_cli/tui/services/bash_service.py",
    "hermes_cli/tui/services/sessions.py",
    "hermes_cli/tui/overlays/_legacy.py",
    "hermes_cli/tui/emoji_registry.py",
]
```

After: remove `_OWNER_PATHS` entirely. Replace `test_no_bare_call_from_thread_in_owner_files`
(lines 4489-4496) with a tree-walking variant:

```python
def test_no_bare_call_from_thread_anywhere(self):
    root = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
    all_violations: list[str] = []
    for path in root.rglob("*.py"):
        rel = path.relative_to(root.parent.parent).as_posix()
        all_violations.extend(self._check_file(rel))
    assert not all_violations, (
        "ILCFT-1: bare call_from_thread in @work(thread=True) bodies:\n"
        + "\n".join(f"  {v}" for v in all_violations)
    )
```

Keep `_check_file` as-is — its AST logic is correct; only the call list grows.
Keep the `# il-cft-exempt:` per-line escape hatch.

### Producer-side cleanup

Re-check every offender surfaced by the widened gate against the table
above; fix or tag. The HYG3-6 fix in `tte_widget.py` is the most important
producer-side change (separate finding because it is bare in a different
sense — racy `self.app` access).

### Tests (3)

- `test_check_file_finds_widget_worker_violations` — synthetic snippet:
  one `@work(thread=True)` def with bare `self.app.call_from_thread(...)`,
  one with `try: ... call_from_thread ...`, one with the
  `# il-cft-exempt:` tag. Run `_check_file` against a temp file; assert
  only the bare one is flagged.
- `test_owner_paths_attribute_removed` — `assert not hasattr(TestILCFT1Gate,
  "_OWNER_PATHS")`. Catches a partial revert.
- `test_widget_workers_clean_or_exempt` — list-snapshot regression: scan
  the tree once, assert returned offender list is empty. Lives in
  `tests/tui/test_hygiene_iii.py` rather than `test_invariants.py` so the
  snapshot churn does not muddy the invariant file.

---

## HYG3-4 [HIGH] `widgets/__init__.py` is still a god-package; ARC2-8 lazy-load test missing

### Problem

Spec 14 §ARC2-8 promised:

1. Move `ImageBar` to `widgets/image_bar.py` — **done** (verified at
   `widgets/__init__.py:193`).
2. Move `_stream_effect_cfg` to `widgets/_stream_effect.py` — **done**
   (verified at `widgets/__init__.py:197`).
3. **Convert `widgets/__init__.py` to a `__getattr__`-driven lazy re-export**
   (PEP 562). Keep `__all__` for autocomplete. — **NOT done.**
4. Add `test_widgets_init_import_time_modules`. — **NOT done** (grep
   `test_widgets_init_import_time` against `tests/tui/` returns zero hits).

The file still eagerly imports every widget sub-module: `.utils`, `.renderers`,
`.code_blocks`, `.inline_media`, `.prose`, `.message_panel`, `.thinking`,
`.status_bar`, `.overlays`, `.media`, `.image_bar`, `._stream_effect`,
`._events`, `.output_panel`, `.fps_counter`, `.tte_widget`, `.startup_banner`,
`.turn_warning_banner`, `.nameplate` (lines 44-242).

### Why it bites

Every `import hermes_cli.tui.widgets` — i.e. essentially every TUI startup
path — pulls in PIL-dependent thumbnail loading, Mermaid code-block
rendering, TTE machinery, etc. That was the original motivation for the
ARC-11/12 lazy-import work. The eager re-imports here erase those wins;
startup latency, pytest collection latency, and circular-import risk all
stay elevated.

### Fix — concrete module names

Convert `widgets/__init__.py` into a thin PEP 562 shim:

1. Replace each `from .<X> import (Name1, Name2, ...)` block with a single
   row in a `_LAZY_MAP: dict[str, str]` table:
   ```python
   _LAZY_MAP = {
       # name -> "submodule"
       "CopyableRichLog": "renderers",
       "CopyableBlock": "renderers",
       "LiveLineWidget": "renderers",
       "TitledRule": "renderers",
       "PlainRule": "renderers",
       "_fade_rule": "renderers",    # private — in _LAZY_MAP for resolution, NOT in __all__
       "_CopyBtn": "renderers",     # private — same; do not add to __all__
       "CodeBlockFooter": "code_blocks",
       "StreamingCodeBlock": "code_blocks",
       "AttachmentBar": "inline_media",
       "InlineImage": "inline_media",
       # ... full list per existing eager imports ...
       "OutputPanel": "output_panel",
       "OutputPanelScrollBadge": "output_panel",
       "ScrollState": "output_panel",
       "_clear_thinking_reserve": "output_panel",
       "FPSCounter": "fps_counter",
       "TTEWidget": "tte_widget",
       "StartupBannerWidget": "startup_banner",
       "TurnWarningBanner": "turn_warning_banner",
       "AssistantNameplate": "nameplate",
       # ...
   }
   ```
2. Define `__getattr__(name) -> Any`:
   ```python
   def __getattr__(name: str) -> Any:
       submod = _LAZY_MAP.get(name)
       if submod is None:
           raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
       import importlib
       mod = importlib.import_module(f"{__name__}.{submod}")
       value = getattr(mod, name)
       globals()[name] = value  # cache for next access
       return value
   ```
3. Keep eager imports for exactly these:
   - `from .utils import *` — cheap; re-exported utility functions used
     at import time by multiple modules.
   - `from ._events import *` — constants only; zero cost; some are used as
     class-level defaults before any widget mounts.
   All other sub-modules (`renderers`, `code_blocks`, `inline_media`,
   `prose`, `message_panel`, `thinking`, `status_bar`, `overlays`,
   `media`, `image_bar`, `_stream_effect`, `output_panel`, `fps_counter`,
   `tte_widget`, `startup_banner`, `turn_warning_banner`, `nameplate`) go
   into `_LAZY_MAP`. If an additional name is found at import time via
   grep during implementation, justify the eager exception in a comment.
4. Add `__all__` (see HYG3-5 — same file, separate finding).

### Carve-outs to verify during impl

- `ImageBar` is used during composition in `app.py` and `message_panel`;
  verify lazy-load latency is acceptable at the first access point.
- `_clear_thinking_reserve` is referenced from `widgets._clear_thinking_reserve`
  in the streaming code; the lazy resolver must preserve object identity
  (the `globals()[name] = value` cache step does so).

### Tests (2)

- `test_widgets_init_import_time_modules` — exactly per Spec 14 §ARC2-8 stub:
  ```python
  def test_widgets_init_import_time_modules():
      import importlib, sys
      for mod in [
          "hermes_cli.tui.widgets.message_panel",
          "hermes_cli.tui.widgets.tte_widget",
          "hermes_cli.tui.widgets.code_blocks",
          "hermes_cli.tui.widgets.inline_media",
          "hermes_cli.tui.widgets.media",
          "hermes_cli.tui.widgets.startup_banner",
      ]:
          sys.modules.pop(mod, None)
      sys.modules.pop("hermes_cli.tui.widgets", None)
      importlib.import_module("hermes_cli.tui.widgets")
      for mod in [
          "hermes_cli.tui.widgets.message_panel",
          "hermes_cli.tui.widgets.tte_widget",
          "hermes_cli.tui.widgets.code_blocks",
      ]:
          assert mod not in sys.modules, f"{mod} loaded eagerly; expected lazy"
  ```
- `test_lazy_widget_attr_resolves_and_caches` — `import widgets; assert
  "TTEWidget" not in widgets.__dict__` before access; `widgets.TTEWidget`;
  `assert "TTEWidget" in widgets.__dict__` (cache check).

---

## HYG3-5 [HIGH] `widgets/__init__.py` has no `__all__` — ARC2-17 invariant is a no-op for widgets

### Problem

`tests/tui/test_arc2_hygiene.py:375-393`:

```python
if not hasattr(mod, "__all__"):
    # No __all__ is fine — nothing to police
    continue
bad = [n for n in mod.__all__ if n.startswith("_")]
assert not bad, ...
```

`hermes_cli.tui.widgets` has no `__all__` (verified empirically;
`hasattr(widgets_mod, "__all__")` returns `False`). The early `continue`
makes the test pass silently for the widgets module while its top-level
namespace re-exports dozens of underscore-prefixed names: `_strip_ansi`,
`_clear_hint_cache`, `_boost_layout_caches`, `_apply_span_style`,
`_ANSI_RE`, `_ANSI_SEQ_RE`, `_PRENUMBERED_LINE_RE`, `_animate_counters_enabled`,
`_cursor_blink_enabled`, `_format_compact_tokens`, `_format_elapsed_compact`,
`_fps_hud_enabled`, `_prewrap_code_line`, `_pulse_enabled`, `_safe_widget_call`,
`_skin_branding`, `_skin_color`, `_typewriter_*` (×4), `_CopyBtn`,
`_fade_rule`, `_clear_thinking_reserve`, etc. (Full list visible at
`widgets/__init__.py:44-242`.)

### Why it bites

"Underscore = internal" is the only convention separating intentional API
from accident. ARC2-17 normalised that convention but did not enforce it on
the package where the most underscore re-exports live.

### Fix — exact patch (two parts)

**Part A:** Add `__all__` to `widgets/__init__.py` listing only the public
surface. Land at the bottom of the file. Skeleton (full list to confirm
during implementation by grepping consumers):

```python
__all__ = [
    # renderers
    "CopyableRichLog", "CopyableBlock", "LiveLineWidget",
    "TitledRule", "PlainRule",
    # code_blocks
    "CodeBlockFooter", "StreamingCodeBlock",
    # inline_media
    "AttachmentBar", "ChipPlan", "InlineImage", "InlineImageBar",
    "InlineThumbnail", "OverflowChip",
    # prose
    "InlineProseLog", "MathBlockWidget",
    # message_panel
    "MessagePanel", "ReasoningPanel", "UserMessagePanel",
    # thinking
    "ThinkingWidget",
    # status_bar
    "AnimatedCounter", "AttachmentChip", "HintBar",
    "KindOverrideChanged", "KindOverrideChip", "StatusBar",
    "VoiceStatusBar", "SourcesBar",
    # overlays
    "HistorySearchOverlay", "KeymapOverlay",
    "TurnCandidate", "TurnResultItem",
    # media
    "InlineMediaWidget", "SeekBar",
    # image_bar
    "ImageBar",
    # output_panel
    "OutputPanel", "OutputPanelScrollBadge", "ScrollState",
    # fps_counter / tte / banner / nameplate
    "FPSCounter", "TTEWidget", "StartupBannerWidget", "TurnWarningBanner",
    "AssistantNameplate",
    # public utility names from ARC2-13 renames
    "format_elapsed_short", "format_elapsed_compact",
    # _events constants (re-export)
    "OUTPUT_PANEL_WIDTH_READY", "STARTUP_BANNER_READY", "STARTUP_TTE_SKIP",
    # public utility names from ARC2-13 renames + HYG3-2 promotions
    "boost_layout_caches",
]
# NOTE: overlay aliases (ApprovalWidget, ClarifyWidget, MergeConfirmOverlay,
# NewSessionOverlay, SecretWidget, SudoWidget, UndoConfirmOverlay) are NOT
# included here. HYG3-16 removes the underlying re-imports from widgets/__init__.py
# and migrates consumers to import directly from hermes_cli.tui.overlays.
# Adding them to __all__ here and removing in Phase 4 is pointless churn.
```

**No underscore names**. All private-name consumers must be migrated (some
already covered under HYG3-2; the rest tagged per-importer or migrated to
public names).

**Part B:** Strengthen `test_no_private_names_in_all_exports`. Replace
`tests/tui/test_arc2_hygiene.py:386-388`:

Before:
```python
if not hasattr(mod, "__all__"):
    # No __all__ is fine — nothing to police
    continue
```

After:
```python
_REQUIRED_ALL_PACKAGES = {"widgets", "overlays", "tool_panel"}
if not hasattr(mod, "__all__"):
    if mod_name in _REQUIRED_ALL_PACKAGES:
        pytest.fail(
            f"ARC2-17: {mod_name}.__all__ is required but missing. "
            f"Add a top-level __all__ listing only public names."
        )
    continue
```

The `_REQUIRED_ALL_PACKAGES` set targets only the three documented enforcement
packages. All other packages in the loop continue to use the silent-skip path.
The carve-out "no `__all__` is fine" remains correct for non-target modules.

### Tests (2)

- `test_widgets_all_present_and_public` — `hasattr(widgets, "__all__")`;
  `all(not n.startswith("_") for n in widgets.__all__)`; spot-check that
  `TTEWidget in widgets.__all__` and `_strip_ansi not in widgets.__all__`.
- `test_all_arc2_17_targets_have_all` — parametrize over
  `("widgets", "overlays", "tool_panel")`; assert all three define
  `__all__` post-fix.

---

## HYG3-6 [HIGH] `TTEWidget._run_animation` worker bypasses `safe_call_from_thread`

### Problem

`hermes_cli/tui/widgets/tte_widget.py:74-98`:

```python
try:
    from hermes_cli.tui.tte_runner import iter_frames
    from textual import constants as _tc

    _frame_interval = 1.0 / _tc.MAX_FPS
    _next_t = time.monotonic()
    for frame in iter_frames(effect_name, text, params=params):
        if not self.is_mounted:
            return
        rich_text = Text.from_ansi(frame)
        self.app.call_from_thread(self._update_frame, rich_text)   # L84 — bare
        _next_t += _frame_interval
        ...
except Exception:
    _log.warning("TTEWidget animation error", exc_info=True)
finally:
    if self.is_mounted:
        try:
            self.app.call_from_thread(self.remove_class, "active")   # L94 — wrapped
        except Exception:
            _log.debug("tte active-class cleanup failed", exc_info=True)
    ...
```

The `is_mounted` check at L81 is racy against the `self.app` access at L84:
between the two lines, App teardown can clear `self._app`, and `self.app`
raises `NoActiveAppError`. The outer try at L74 catches it as
`_log.warning("TTEWidget animation error", exc_info=True)` — noisy, and the
exception class is hidden behind a generic warning. ILCFT-1 (after HYG3-3
widens) does not flag this because the outer try wraps L84, but it is
exactly the case `safe_call_from_thread` was designed for.

### Why it bites

Tearing down the TUI mid-TTE (e.g. user `:quit` during startup banner or
character pacer running) logs a `NoActiveAppError`-tagged warning every
frame in flight until the worker exits its loop. Surface: a noisy log
trace at shutdown.

### Fix

1. Import `safe_call_from_thread` once at module top (or lazy inside the
   try if the circular-import history justifies it — check
   `services/_thread_utils.py` import history first).
2. Replace L84:
   ```python
   safe_call_from_thread(self.app, self._update_frame, rich_text)
   ```
3. Capture `app = self.app` once at function entry inside the outer try
   (since `self.app` is a property that may itself raise mid-teardown). Use
   `safe_call_from_thread(app, ...)` afterwards. Pattern:
   ```python
   try:
       app = self.app  # may raise NoActiveAppError → caught below
       from hermes_cli.tui.tte_runner import iter_frames
       ...
       for frame in iter_frames(...):
           if not self.is_mounted:
               return
           rich_text = Text.from_ansi(frame)
           safe_call_from_thread(app, self._update_frame, rich_text)
           ...
   except Exception:
       _log.warning("TTEWidget animation error", exc_info=True)
   ```
4. L94 is fine as-is (already wrapped); optionally migrate to
   `safe_call_from_thread(app, ...)` for consistency.

### Tests (2)

- `test_run_animation_no_app_silent` — stub `self.app` property to raise
  `NoActiveAppError`; extract the raw function body via
  `TTEWidget._run_animation.__func__` (Textual's `@work` decorator exposes the
  original via `.__func__` on the bound descriptor) or by extracting the source
  with `inspect.getsource` and executing in a `_FakeThread` fixture (see
  `feedback_bare_thread_closure_testing.md` for the pattern). Drive one iteration;
  assert no exception propagates and `_log.warning` fires at most once
  (the outer except, not per-frame noise).
- `test_run_animation_uses_safe_helper` — AST assertion: `tte_widget.py`
  contains a `from hermes_cli.tui.services._thread_utils import
  safe_call_from_thread` import and zero non-exempt `call_from_thread`
  occurrences in `_run_animation`.

---

## HYG3-7 [MED] `ThinkingWidget._do_hide` / `_clear_reserve_fallback` timers not managed

### Problem

`hermes_cli/tui/widgets/thinking.py:833,867`. `ThinkingWidget` already
inherits `ManagedTimerMixin` and routes the main tick through
`_register_timer(self.set_interval(...))` at L821. Two follow-up timers
escape the registry:

```python
self.set_timer(0.15, self._do_hide)                       # L833 — unregistered
self._reserve_fallback_timer = self.set_timer(2.0, ...)   # L867 — bare assign
```

- `_do_hide` (L836) guards with `is_attached`, which Spec 06 §THR-13
  flagged in favour of `is_mounted`.
- `_clear_reserve_fallback` (L869) has **no guard**; it calls
  `self.has_class(...)` and `self.clear_reserve()` even if the widget
  unmounted within the 2-second window.

### Why it bites

Late-firing `_do_hide` mutates DOM during teardown.
`_clear_reserve_fallback` raises if unmounted.
`ManagedTimerMixin._stop_all_managed()` exists precisely to prevent these.

### Fix

1. L833: wrap with `self._register_timer(self.set_timer(0.15, self._do_hide))`.
2. L867: wrap with
   `self._reserve_fallback_timer = self._register_timer(self.set_timer(2.0, ...))`.
3. `_do_hide` (L836): swap `is_attached` → `is_mounted`.
4. `_clear_reserve_fallback` (L869): prepend
   `if not self.is_mounted: return`.

### Tests (2)

- `test_thinking_widget_timers_registered` — Spec 06-style: AST scan of
  `thinking.py` finds zero `self.set_timer(...)` calls outside a
  `self._register_timer(...)` wrapper. Use the `_guarded_methods.py` style
  fixture per Spec 06.
- `test_clear_reserve_fallback_is_mounted_guard` — AST: first statement of
  `_clear_reserve_fallback` is `if not self.is_mounted: return`.

---

## HYG3-8 [MED] `SubAgentPanel.set_result_summary = set_result_summary_v4` alias is fragile

### Problem

`hermes_cli/tui/sub_agent_panel.py:288`:

```python
set_result_summary = set_result_summary_v4
```

Class-attr binding. Subclass overrides of `set_result_summary_v4` are not
seen by callers going through `set_result_summary`; monkeypatch tests
miss the override unless they target both names. See
`feedback_staticmethod_class_attr.md` in MEMORY.md for the matching
historical bug class.

### Fix

Replace the alias with a one-line dispatcher:

```python
def set_result_summary(self, summary):
    return self.set_result_summary_v4(summary)
```

One extra Python frame; correctness under override.

### Tests (1)

- `test_set_result_summary_dispatches_through_v4` — subclass
  `SubAgentPanel`, override `set_result_summary_v4`, call
  `instance.set_result_summary(...)`, assert the override fires (mock
  captures the call).

---

## HYG3-9 [MED] `SubAgentHeader` bare `except Exception` blocks lack tags

### Problem

`hermes_cli/tui/sub_agent_panel.py:66-67, 78-79`. Two `except Exception:`
blocks log via `_log.debug(..., exc_info=True)` then fall through to a
default. Spec 19 §EXC2-9/EXC2-11 require every `except` to either re-raise,
log with `exc_info=True` **and** carry an `# il-ex-1-route` / `-swallow` /
`-exempt` tag rationale, or have a tag explaining why no logging.

### Why it bites

Review-signal dilution. Every untagged `except Exception` is a probe hit
for the audit.

### Fix

Add inline tags above the `except` line:

```python
# il-ex-1-route: css-var probe falls back to hex literal when token missing
except Exception:
    _log.debug("sub-agent css-var probe failed", exc_info=True)
    return _DEFAULT_HEX
```

And:

```python
# il-ex-1-route: app.size unavailable pre-mount; fall back to 80-col safe default
except Exception:
    _log.debug("sub-agent header size probe pre-mount", exc_info=True)
    return 80
```

### Tests (1)

- Locate the `TestILEX3Gate` class in `tests/tui/test_invariants.py` (the
  AST walker that enforces `# il-ex-1-route:` / `-swallow:` / `-exempt:` tags
  on every `except Exception` block, per Spec 19 §EXC2-11). Add
  `"hermes_cli/tui/sub_agent_panel.py"` to its scanned file list and assert
  zero un-tagged `except Exception` lines in that file.

---

## HYG3-10 [MED] `code_blocks._render_mermaid_async` calls `_on_mermaid_rendered` on unmounted widget

### Problem

`hermes_cli/tui/widgets/code_blocks.py:360-371`:

```python
try:
    mounted = bool(self.is_mounted)
except Exception:
    mounted = False
if not mounted:
    rendered = render_mermaid(code)
    try:
        self.app.call_from_thread(self._on_mermaid_rendered, rendered)
    except Exception:
        ...
        self._on_mermaid_rendered(rendered)   # ← direct call on unmounted widget
    return
```

The fallback `self._on_mermaid_rendered(rendered)` is taken when `self.app`
access raises (NoActiveAppError) — but the branch was entered specifically
because `mounted=False`. `_on_mermaid_rendered` mounts/updates a sibling
`InlineImage`; doing that on an unmounted host crashes.

### Why it bites

Mermaid hot-path during shutdown produces a noisy stack trace per render.

### Fix

In the `not mounted` branch, drop the direct call entirely. The host is
gone — there is no widget to render into:

```python
if not mounted:
    return  # host already unmounted; nothing to render
```

The `render_mermaid(code)` work was speculative; abandoning it is
correct. Same treatment for the matching block at L376-379.

### Tests (1)

- `test_mermaid_unmounted_no_call` — stub widget with `is_mounted=False`.
  `_render_mermaid_async` is `@work(thread=True)`-decorated; call the
  underlying function directly via
  `StreamingCodeBlock._render_mermaid_async.__func__(widget, ...)` or
  extract the raw body the same way as other `@work` worker tests in the
  suite. Assert `_on_mermaid_rendered` was not invoked (mock on the method).
  Apply the same assertion for the L376-379 block (same mechanism, same
  expected outcome).

---

## HYG3-11 [MED] `TooltipMixin` class-attribute mutable defaults shared across instances (latent)

### Problem

`hermes_cli/tui/tooltip.py:49-52`:

```python
class TooltipMixin:
    _tooltip_text: str = ""
    _tooltip_timer: Any = None
    _tooltip_widget: "Tooltip | None" = None
```

These are class-scoped. Until an instance assigns `self._tooltip_timer = ...`
they share the class attribute. Mostly latent today (all defaults are
immutable), but if anyone subclasses `class MyWidget(...): _tooltip_text = "..."`
(which the docstring encourages), the runtime-state fields
(`_tooltip_timer`, `_tooltip_widget`) read like configuration knobs too.
First-hover `_show_tooltip` check `if self._tooltip_widget is not None`
reads the class attribute, not an instance attribute, encouraging confusion.

### Fix

Distinguish configuration knobs from runtime state. Add `__init_subclass__`
or per-instance init:

```python
class TooltipMixin:
    # Configuration (intentional class-level knob; subclasses set this)
    _tooltip_text: str = ""

    def _ensure_tooltip_state(self) -> None:
        # Idempotent runtime-state init; called by _show_tooltip / _hide_tooltip.
        if "_tooltip_timer" not in self.__dict__:
            self._tooltip_timer = None
        if "_tooltip_widget" not in self.__dict__:
            self._tooltip_widget = None
```

**Prescribed approach:** use `_ensure_tooltip_state()` (the lazy per-instance
init pattern already present elsewhere in the TUI mixins — verify by
`grep _ensure_ hermes_cli/tui/widgets/`). Do not use `__init_subclass__`;
it runs at class-definition time and cannot distinguish "widget not yet
mounted" from "widget will never be mounted", which complicates testing.

### Tests (1)

- `test_tooltip_mixin_state_per_instance` — two `TooltipMixin` instances;
  mount one, set its `_tooltip_widget` via the show path; verify the
  other's `_tooltip_widget` is still `None`.

---

## HYG3-12 [MED] `_browse_types.py` keeps `_` prefix while siblings were renamed (ARC2-16 survivor)

### Problem

ARC2-16 picked "drop `_`-prefix on package-level module filenames" and
renamed `_app_constants.py → app_constants.py`, `_app_utils.py → app_utils.py`,
`_ansi.py → ansi.py`. Same-role modules kept the underscore:
`_browse_types.py`, `_color_utils.py`, `_env.py`, `_banner_data_cache.py`,
`_banner_geo_cache.py`, `_tte_cache.py`. Convention now half-applied.

### Fix

Choose one and document. Recommendation: rename the cross-module shared
ones (`_browse_types`, `_color_utils`, `_env`) to drop the prefix; keep the
single-consumer caches (`_banner_data_cache`, `_banner_geo_cache`, `_tte_cache`)
prefixed with a one-line module docstring stating "internal cache;
single-consumer".

Renames in scope:
- `_browse_types.py → browse_types.py` (imported by `browse_minimap.py:17`,
  `app.py`).
- `_color_utils.py → color_utils.py` (run
  `grep -r "_color_utils"` to enumerate consumers before renaming).
- `_env.py → env.py` (run `grep -r "_env"` — note: `_env.is_truthy_env` is
  used in Spec 19 §PRF2-1; confirm import sites in `services/` and
  `anim_engines/` are all updated).

Each rename adds a 1-line shim at the old name for one release cycle:

```python
# _browse_types.py — shim. Retire when: 2026-06-01.
from hermes_cli.tui.browse_types import *  # noqa: F401,F403
```

Verify the `# Retire when: YYYY-MM-DD` comment format matches an existing
ARC2-18 shim in the codebase (e.g. check `_app_constants.py` if it survived
post-ARC2-16) before finalising the exact phrasing.

Update the 2 consumer call sites (`browse_minimap.py:17`, `app.py`) in the
same commit. Verify there are no additional importers via
`grep -r "_browse_types"` before committing.

### Tests (2)

- Expand `test_underscore_module_filenames_renamed` in
  `tests/tui/test_arc2_hygiene.py` to cover the three new renames.
- `test_old_underscore_shims_retire_dated` — every shim file at an
  underscore name carries a `# Retire when: <YYYY-MM-DD>` comment within
  the first 3 lines (matches the ARC2-18 convention).

---

## HYG3-13 [MED] `inline_media._load_strips` worker uses bare try/except not `safe_call_from_thread`

### Problem

`hermes_cli/tui/widgets/inline_media.py:436-438`:

```python
@work(thread=True)
def _load_strips(self) -> None:
    try:
        ...
        self.app.call_from_thread(self._apply_strips, strips)
    except Exception:
        _log.exception("inline_media._load_strips: image load failed")
```

The try wraps both PIL/render exceptions and the marshalling. Shutdown
race produces a noisy `.exception` log with a misleading "image load
failed" message even when the real cause is `NoActiveAppError`. Same
pattern at `widgets/status_bar.py:1272-1277` and `widgets/code_blocks.py:367-369`.

### Fix

Split exception handling:

```python
@work(thread=True)
def _load_strips(self) -> None:
    try:
        strips = self._render_strips(...)  # PIL / decode work; extract
                                           # this helper if not present
    except Exception:
        _log.exception("inline_media._load_strips: image load failed")
        return
    safe_call_from_thread(self.app, self._apply_strips, strips)
```

**Note on extraction:** if `_load_strips` does not already have a
`_render_strips()` (or equivalent) helper separating PIL work from the
`call_from_thread`, extract one inline. Do not rename the public-facing
worker — only the internal PIL/decode segment moves.

`safe_call_from_thread` swallows the shutdown race silently (per its
contract). Render failures still log `.exception`.

Apply the same split at `widgets/status_bar.py:1272-1277`.

**`widgets/code_blocks.py` scope:** HYG3-10 separately handles
`_render_mermaid_async` (lines 360-379). HYG3-13 does NOT touch
`code_blocks.py` — the mermaid worker is entirely owned by HYG3-10 which
drops the direct call on the unmounted branch. Remove the `code_blocks.py`
reference from this section to avoid dual ownership.

### Tests (4)

**`inline_media._load_strips` (2):**
- `test_load_strips_render_failure_logs_exception` — patch the PIL/decode
  helper (whatever name is used after extraction) to raise; assert
  `_log.exception` fires once; assert `_apply_strips` not called.
- `test_load_strips_shutdown_silent` — patch the PIL/decode helper to
  return strip data; patch `safe_call_from_thread` to no-op; assert
  `_log.exception` is not called (no "image load failed" on shutdown).

**`status_bar.py:1272-1277` (2):**
- `test_status_bar_worker_render_failure_logs` — same pattern as
  `test_load_strips_render_failure_logs_exception` applied to the
  equivalent status-bar worker: patch the computation step to raise; assert
  `_log.exception` fires once; assert `safe_call_from_thread` not called.
- `test_status_bar_worker_shutdown_silent` — patch computation to return
  data; patch `safe_call_from_thread` to no-op; assert no `.exception`
  log fires.

---

## HYG3-14 [LOW] `_mixin_check.assert_mixin_order` silently passes single-mixin cases

### Problem

`hermes_cli/tui/_mixin_check.py:36-45`. The docstring says "At least two
present names are required for a meaningful ordering check" but the body
does not enforce the minimum:

```python
positions = {name: mro_names.index(name) for name in expected_names if name in mro_names}
ordered_found = sorted(positions, key=lambda n: positions[n])
expected_found = [n for n in expected_names if n in positions]
if ordered_found != expected_found:
    raise TypeError(...)
```

If only one expected name is in the MRO, both lists are single-element and
equal — silently passes.

### Fix

After computing `expected_found`, before the comparison:

```python
if len(expected_found) < 2:
    raise TypeError(
        f"assert_mixin_order: only {expected_found} present in "
        f"{cls.__name__}.__mro__ — need >=2 of {list(expected_names)!r}"
    )
```

Audit callers (grep `assert_mixin_order(`) for any that legitimately call
with a single existing mixin. If found, refactor (they were already
no-ops).

### Tests (1)

- `test_assert_mixin_order_requires_two` — call
  `assert_mixin_order(Cls, "RealMixin", "TypoedMixin")` where only
  `RealMixin` is in the MRO; assert TypeError is raised.

---

## HYG3-15 [LOW] `EmojiRegistry.load()` cache-key key mismatch on read

### Problem

`hermes_cli/tui/emoji_registry.py:213-217` vs `230-233`. First read uses
default `cell_w=2, cell_h=1` to construct the cache filename; cache write
uses the post-normalisation dims (`_cw2, _ch2`). Result: any emoji whose
actual dims are not (2, 1) caches under `key_<actual>x<actual>_*.png` and
reads from `key_2x1_*.png` on next startup — permanent miss.

### Fix

Prefer pre-probe over post-normalisation key. Read the cache via a glob:

```python
candidates = list(cache_dir.glob(f"{key}_*x*_{cpw}x{cph}.png"))
if candidates:
    img = Image.open(candidates[0])
    # infer dims from pixel size (existing logic at L222-224)
    ...
```

Or: always run the normalisation step before the cache lookup, then key on
the post-normalisation dims. Pick whichever requires less restructuring.

### Tests (1)

- `test_emoji_cache_hits_after_normalize` — create an `EmojiRegistry`
  instance pointed at a `tmp_path`-backed `emojis_dir`; stage a test PNG
  there that normalises to non-(2,1) dims (e.g. 3×1). Call
  `EmojiRegistry.load()` once (populates cache). Call again; mock-spy on
  `normalize_emoji` and assert the call count is 0 on the second invocation
  (cache hit). Do not use `~/.hermes/emojis/` — use `tmp_path` for
  isolation.

---

## HYG3-16 [LOW] `widgets/__init__.py:170-178` re-exports overlay aliases (ARC2-15 reverse)

### Problem

ARC2-15 moved `from hermes_cli.tui.overlays._aliases import ...` out of
`widgets/__init__.py`. But lines 170-178 re-import the same names from
`hermes_cli.tui.overlays` and re-export them through `widgets`, so
`from hermes_cli.tui.widgets import ApprovalWidget` still works. The
"widgets knows about overlays" coupling is preserved, one level deeper.

### Fix

After confirming `app.py` is the only consumer:
1. Remove the re-import block at `widgets/__init__.py:170-178`.
2. Add `from hermes_cli.tui.overlays import (ApprovalWidget, ClarifyWidget,
   MergeConfirmOverlay, NewSessionOverlay, SecretWidget, SudoWidget,
   UndoConfirmOverlay)` in `app.py` if not already present (ARC2-15 moved
   the `_aliases` import; verify the public-name imports are at the same
   place).
3. No `__all__` removal needed — HYG3-5 deliberately excluded overlay aliases
   from `widgets.__all__` (see the NOTE block after HYG3-5's `__all__`
   skeleton). Skip this step.

### Tests (1)

- `test_widgets_no_overlay_import` — AST: `widgets/__init__.py` has no
  module-level `from hermes_cli.tui.overlays` statement.

---

## HYG3-17 [LOW] `widgets/_grapheme.py` ZWJ joiner over-consumes

### Problem

`hermes_cli/tui/widgets/_grapheme.py:53-57`. The inner loop unconditionally
consumes the codepoint after a ZWJ:

```python
if (zwj or vs or skin-tone or Mn):
    i += 1
    if ncp == 0x200D and i < n:
        i += 1     # ← consumes next codepoint with no category check
```

For `"a" + ZWJ + "b"`, the ASCII `b` is folded into the same grapheme
cluster, yielding 1 cluster — UAX-29 says 2 (ZWJ joins only valid
emoji/Mn/symbol categories).

### Fix

After consuming ZWJ, check `unicodedata.category(chr(cps[i]))`. Continue
only if the category is in `{"Lo", "So", "Sm", "Mn", "Me"}` (letter-other,
symbol-other, symbol-math, mark non-spacing, mark enclosing):

```python
if ncp == 0x200D and i < n:
    nxt = chr(cps[i])
    if unicodedata.category(nxt) in {"Lo", "So", "Sm", "Mn", "Me"}:
        i += 1
    else:
        break
```

### Tests (1)

- `test_suffix_grapheme_count_ascii_zwj` — `suffix_grapheme_count("a‍b") == 2`
  (current behaviour: 1).

---

## HYG3-18 [LOW] `_BROWSE_TYPE_GLYPH["code_block"] = "‹›"` is 2 cells

### Problem

`hermes_cli/tui/_browse_types.py:30`. Comment at L28 says
"single-width Unicode" but `"‹›"` is two codepoints (U+2039 + U+203A) =
2 cells wide. The narrow companion table at L41 uses `"‹"` (1 cell).
Latent today (minimap uses `_BROWSE_TYPE_GLYPH_NARROW`); a future caller
importing the wide table for a 1-column minimap row mis-renders.

### Fix

Rename `_BROWSE_TYPE_GLYPH → _BROWSE_TYPE_GLYPH_WIDE` and update the
comment to "Status-bar glyph per anchor type (mixed 1-2 cell width)".
Update the 2 importers (`browse_minimap.py`, `app.py` — verify exact line
during impl).

### Tests (2)

- `test_browse_narrow_glyphs_single_cell` — `all(len(g) == 1 for g in
  _BROWSE_TYPE_GLYPH_NARROW.values())`.
- `test_browse_wide_glyph_table_renamed` — assert `hasattr(browse_types_mod,
  "_BROWSE_TYPE_GLYPH_WIDE")` and `not hasattr(browse_types_mod,
  "_BROWSE_TYPE_GLYPH")`. Also assert `all(len(g) in {1, 2} for g in
  _BROWSE_TYPE_GLYPH_WIDE.values())` — each glyph is 1-2 cells, no surprise
  3-cell entries.

---

## HYG3-19 [LOW] `StatusBar.watch(app, ...)` × 14 — WID2-12 documentation never landed

### Problem

`hermes_cli/tui/widgets/status_bar.py:677-698` clusters 14 `self.watch(...)`
calls. Spec 17 §WID2-12 said "verify Textual auto-unwatches on unmount;
document". The comment is missing; `on_unmount` (L712-714) stops timers
but not watchers. A future Textual major bump that drops auto-unwatch
would leak all 14.

### Fix

Add a comment block above the cluster:

```python
# Textual 8.x auto-unwatches reactive watchers when the watcher widget
# unmounts. If a future Textual major version changes this, register
# each watcher via a helper that records it in self._tracked_watches
# and call .stop() on each in on_unmount.
```

Optional defence-in-depth: helper `_track_watch(target, attr, cb)` that
appends to a list, stops on unmount. ~10 LOC. Recommended in this spec
because the helper makes a future Textual bump a one-line fix.

### Tests (1)

- Read `status_bar.py` once and assert the literal comment string
  `"Textual 8.x auto-unwatches reactive watchers"` is present. Do not use
  `inspect.getsource(StatusBar.compose)` — the `watch` cluster at L677-698
  is likely in `on_mount` or a dedicated setup method, not `compose`. Read
  the raw file to verify location before writing the test.

---

## HYG3-20 [LOW] `test_arc2_hygiene.test_v2_layout_no_bare_except` window-based false positives

### Problem

`tests/tui/test_arc2_hygiene.py:29-37`. The test searches an 800-char
window after the `plan_panel_stub` import for the substring `"_log."`.
The window contains many unrelated `_log.` calls. A bare `except: pass`
in the actual except handler can still pass the test as long as a `_log.`
call appears elsewhere in the window.

### Fix

Use AST. Locate the `Try` node whose body contains the `plan_panel_stub`
`ImportFrom`; for each `ExceptHandler` in `node.handlers`, assert the
handler body either re-raises or contains a `_log.<level>(...)` call:

```python
def test_v2_layout_no_bare_except():
    src = Path("hermes_cli/tui/app.py").read_text()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        if not any(
            isinstance(s, ast.ImportFrom)
            and s.module
            and "plan_panel_stub" in s.module
            for s in ast.walk(node)
        ):
            continue
        for h in node.handlers:
            assert h.body, "bare except"
            has_log = any(
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "_log"
                for call in ast.walk(ast.Module(body=h.body, type_ignores=[]))
            )
            has_raise = any(isinstance(s, ast.Raise) for s in ast.walk(ast.Module(body=h.body, type_ignores=[])))
            assert has_log or has_raise, f"v2 except at line {h.lineno} has no _log or raise"
```

### Tests (1)

- The replacement test is itself the regression assertion. Add an
  adversarial inline doc comment: "Verified by locally inserting
  `except: pass` and confirming this test fails."

---

## Implementation order

**Phase 1 — gates first (so producer fixes can rely on gate signal):**
1. HYG3-1 (ILANSI-1 canonical path).
2. HYG3-2 (ARC2-3 logic patch + parametrized test).
3. HYG3-3 (ILCFT-1 owner-paths drop + tree walk).
4. HYG3-5 (widgets `__all__` declared; ARC2-17 test fail-closed).

**Phase 2 — widget split (gate dependency):**
5. HYG3-4 (`widgets/__init__.py` PEP 562 lazy + import-time test).

**Phase 3 — producer fixes (gates now signal these correctly):**
6. HYG3-6 (`TTEWidget._run_animation` → `safe_call_from_thread`).
7. HYG3-13 (`_load_strips` split try; same pattern at `status_bar`).
8. HYG3-10 (mermaid unmounted branch — drop direct call).
9. HYG3-7 (`ThinkingWidget` timers → `_register_timer`; `is_mounted` guards).

**Phase 4 — consumers:**
10. HYG3-9 (`SubAgentHeader` tag-only).
11. HYG3-8 (`set_result_summary` → dispatcher).
12. HYG3-11 (`TooltipMixin` per-instance state).
13. HYG3-16 (drop overlay re-exports from `widgets`).

**Phase 5 — LOWs:**
14. HYG3-12 (`_browse_types` rename + shim).
15. HYG3-14 (`assert_mixin_order` minimum-two enforcement).
16. HYG3-15 (emoji cache key fix).
17. HYG3-17 (ZWJ joiner category check).
18. HYG3-18 (`_BROWSE_TYPE_GLYPH` rename).
19. HYG3-19 (`StatusBar.watch` doc comment + optional helper).
20. HYG3-20 (`test_v2_layout_no_bare_except` AST rewrite).

Rationale for order: every gate widening in Phase 1 changes the offender
surface. Doing Phase 2 before Phase 3 avoids re-running producer fixes
under the wrong package shape (the lazy split may surface a circular-import
that informs how Phase 3 captures `app` references). The LOWs are
order-independent.

---

## Invariant gates (new + widened)

| Gate | State | Change in this spec |
|---|---|---|
| ILANSI-1 (`test_invariants.py::TestILANSI1`) | Widened | `_CANONICAL_FILE = "hermes_cli/tui/ansi.py"` + `test_canonical_file_exists` regression test |
| ARC2-3 (`test_invariants.py::TestNoCrossPackagePrivateImports`) | Widened | `_imported_subpkg` handles `len(parts)==3` and top-level importers |
| ILCFT-1 (`test_invariants.py::TestILCFT1Gate`) | Widened | `_OWNER_PATHS` removed; scans entire `hermes_cli/tui/` |
| ARC2-17 (`test_arc2_hygiene.py::test_no_private_names_in_all_exports`) | Hardened | Missing `__all__` is `pytest.fail` for `_REQUIRED_ALL_PACKAGES = {"widgets","overlays","tool_panel"}`; other modules still skip |
| ARC2-8 lazy-load (`test_hygiene_iii.py::test_widgets_init_import_time_modules`) | New | Asserts heavy widget submodules not in `sys.modules` after `import widgets` |
| ILEX-3 source-file rotation | Widened | `sub_agent_panel.py` added to scan list |
| `test_underscore_module_filenames_renamed` | Widened | Now covers `_browse_types`, `_color_utils`, `_env` |

These gates are the contract surface for the next audit pass — if a future
v4 audit re-discovers any of HYG3-1..6, that means a gate regressed and
this spec's tests need to be tightened first.
