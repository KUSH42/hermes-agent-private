# TUI Spec 14 — Architecture hygiene II

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (ARC2-1..20)
**Severity:** HIGH (ARC2-1..3); MED (ARC2-4..13); LOW (ARC2-14..20)
**Test file:** `tests/tui/test_arc2_hygiene.py`
**Estimated tests:** ~25

---

## Summary

Survivor architecture issues after specs 01-13: a broken stub import silently swallowed by a try/except, a duplicate `_clear_thinking_reserve` (locally defined and then re-imported, the re-import shadows), and ARC-16's private-cross-package-imports rule did not hold — 12+ sites still reach into `_grammar`/`_shared`/`_streaming`/`_frame` modules. Plus dead `__all__` exports, an orphaned `headless_session.py`, two "hooks" services with overlapping intent, the `child_panel.py` shim that survived ARC-13's retirement template, and 50+ lazy imports of `ResultKind`/`ToolPayload` from a leaf module (one uses `__import__()`).

---

## ARC2-1 [HIGH] Broken `plan_panel_stub` import (silent v2-layout breakage)

### Problem
`app.py:981`:
```python
from hermes_cli.tui.widgets.plan_panel_stub import PlanPanelStub
```
File `widgets/plan_panel_stub.py` does not exist. The enclosing block is wrapped in `try/except: pass` (tagged `il-ex-1-exempt`), so v2 layout silently runs without a left-pane plan widget. `widgets/context_panel_stub.py` exists alongside — only `plan_panel_stub` is missing.

### Fix
Restore `widgets/plan_panel_stub.py` as a 1-line shim re-exporting `PlanPanel`, OR change the import to `from hermes_cli.tui.widgets.plan_panel import PlanPanel as PlanPanelStub`. After confirming the v2 layout actually wants `PlanPanel`, remove the bare `except: pass` (replace with a specific exception if any).

### Tests (2)
- `test_plan_panel_stub_importable` — `from hermes_cli.tui.widgets import plan_panel_stub` succeeds; `plan_panel_stub.PlanPanelStub` is a subclass of `Widget`.
- `test_v2_layout_compose_includes_plan_pane` — assert `app.py:_compose_v2` (or the call site at L970-985) does not silently swallow ImportError for `plan_panel_stub`.

---

## ARC2-2 [HIGH] Duplicate `_clear_thinking_reserve` (silent shadow)

### Problem
`widgets/__init__.py:111` defines `_clear_thinking_reserve` locally. `widgets/__init__.py:385` re-imports it from `output_panel` — the re-import wins (silent shadow). `output_panel.py:644` is the canonical definition.

### Fix
Delete the local def at `widgets/__init__.py:111`. Keep only the re-import for compatibility. Add a one-time test asserting `widgets._clear_thinking_reserve is output_panel._clear_thinking_reserve` (object identity).

### Tests (1)
- `test_clear_thinking_reserve_single_definition` — assert the symbol resolves to a single object across both modules (`widgets._clear_thinking_reserve is output_panel._clear_thinking_reserve`); AST scan of `widgets/__init__.py`: no `FunctionDef` or module-level `Assign` target named `_clear_thinking_reserve` (other than the re-import statement itself).

---

## ARC2-3 [HIGH] Private-module cross-package imports proliferated

### Problem
12+ sites reach into `_grammar`, `_shared`, `_streaming`, `_frame` modules across package boundaries:

| Importer | Imported |
|---|---|
| `streaming_microcopy.py:13,19` | `body_renderers._grammar` (GLYPH_*, runtime), `tool_blocks._shared` (_format_duration_v4) |
| `streaming_microcopy.py:30` | `body_renderers._grammar` (SkinColors — TYPE_CHECKING only; exempt from gate) |
| `body_renderers/streaming.py:40` | `tool_blocks._shared` (_DIFF_ARROW_RE, _DIFF_HEADER_RE) |
| `tool_blocks/_block.py:260`, `tool_blocks/_streaming.py:701` | `body_renderers._grammar` (SkinColors) |
| `tool_panel/_footer.py:248` | `body_renderers._frame` (BodyFrame) |
| `services/tool_microcopy.py:24,43` | `tool_blocks._streaming` (StreamingToolBlock) |
| `widgets/utils.py:366` | `tool_blocks._shared` (_format_duration_v4) |
| `widgets/renderers.py:949` | `body_renderers._grammar` (GLYPH_NO_DATA) |

Prior ARC-16 fix sweep did not hold.

### Fix
Two-step (land all step-1 re-exports in a single commit before touching any importer in step 2):
1. Promote each cross-pkg-imported underscore name to a non-underscore name re-exported from the owning package's `__init__.py`. Map:
   - `_format_duration_v4` (from `tool_blocks._shared`) → `format_duration_v4` re-exported from `tool_blocks`
   - `_DIFF_ARROW_RE`, `_DIFF_HEADER_RE` (from `tool_blocks._shared`) → promote to public names `DIFF_ARROW_RE`, `DIFF_HEADER_RE` re-exported from `tool_blocks.__init__`; update `body_renderers/streaming.py:40` to import from `tool_blocks`
   - `StreamingToolBlock` (from `tool_blocks._streaming`) → `tool_blocks.StreamingToolBlock`
   - `BodyFrame` (from `body_renderers._frame`) → `body_renderers.BodyFrame`
   - `SkinColors` (from `body_renderers._grammar`) → `body_renderers.SkinColors`
   - `GLYPH_NO_DATA`, `GLYPH_ERROR`, `GLYPH_META_SEP`, `GLYPH_WARNING`, `glyph` (from `body_renderers._grammar`) → re-exported as public names from `body_renderers`
2. Update all importers to consume the public name.

### Invariant gate
Add `tests/tui/test_invariants.py::test_no_private_cross_pkg_imports` (AST scan): for every `from X import _Y` inside `hermes_cli/tui/`, assert `X` is a sibling module within the same package as the importer. Exempt: (a) `TYPE_CHECKING`-guarded blocks, (b) `overlays._aliases` (cross-pkg re-export hub), (c) `overlays._modal_mixin` (structural mixin imported by multiple top-level files intentionally). No other exemptions.

### Tests (2)
- `test_all_public_names_resolved` — for each renamed symbol in the Fix map, assert it's importable from the public path (e.g., `from hermes_cli.tui.tool_blocks import format_duration_v4`).
- `test_invariant_no_private_cross_pkg_imports` — AST sweep (lives in `test_invariants.py`; run after step 2 completes). This is the canonical invariant gate: assert zero cross-pkg private imports in `hermes_cli/tui/` (respecting the TYPE_CHECKING and `overlays._aliases`/`_modal_mixin` exemptions).

---

## ARC2-4 [MED] Dead re-exports in `overlays/__init__.py`

### Problem
`overlays/__init__.py:16-26, 71-102`. `__all__` lists `FIXTURE_CODE`, `_cfg_set_nested`, `_cfg_get_hermes_home`, `_cfg_read_raw_config`, `_cfg_save_config`, `_SessionRow` — no cross-pkg consumer. Only `_SessionResumedBanner` is consumed externally (`app.py:2188`).

### Fix
Trim `__all__` to actually-consumed names. Rename `_SessionResumedBanner` → `SessionResumedBanner` (it's a public widget). Update `app.py:2188`.

### Tests (1)
- `test_overlays_all_names_have_consumers` — AST scan: each name in `overlays.__all__` has at least one cross-pkg importer OR the entry in `__all__` has an inline `# test-only` comment. Format: `"SomeName",  # test-only`.

---

## ARC2-5 [MED] `tool_panel/__init__` exports 10 unused private mixin names

### Problem
`tool_panel/__init__.py:7-46` advertises `_format_age`, `_TONE_STYLES`, `_ToolPanelCompletionMixin`, `_DISCOVERY_SHOWN_CATEGORIES`, etc. in `__all__`. Cross-pkg grep finds zero importers; only `_mixin_check.py` references the names in comment-strings.

### Fix
Reduce `__all__` to the consumed surface: `ToolPanel`, `FooterPane`, `BodyPane`, `ChildPanel`, `DiffAffordance`, `DensityTier`. Keep the symbols importable for tests (regular `from tool_panel._actions import _X` keeps working) but stop advertising them.

### Tests (1)
- Assert `set(tool_panel.__all__) == {"ToolPanel", "FooterPane", "BodyPane", "ChildPanel", "DiffAffordance", "DensityTier"}`.

---

## ARC2-6 [MED] Two parallel "hooks" services

### Problem
`services/app_hooks.py::AppHooksService` (in `services/__init__`) vs `services/lifecycle_hooks.py::AgentLifecycleHooks` (lazy-imported in `app.py:618`). Both carry "lifecycle" semantics. Split rationale undocumented.

### Fix
Merge: keep `LifecycleService` as the registered service (renamed); have it hold an `AgentLifecycleHooks` registry. Delete `app_hooks.py`. Update `app.py:627` (import list) and `app.py:639` (`self._svc_app_hooks = AppHooksService(self)` → use renamed service). Update any test references.

### Tests (2)
- `test_lifecycle_service_registered` — `from hermes_cli.tui.services import LifecycleService` succeeds; `LifecycleService.__name__ == "LifecycleService"` (not an alias); `assert isinstance(LifecycleService(mock_app).hooks, AgentLifecycleHooks)`.
- `test_app_hooks_module_removed` — `services.app_hooks` raises ImportError.

---

## ARC2-7 [MED] `child_panel.py` shim survives

### Problem
`child_panel.py:1-6` is a 1-line re-export of `tool_panel.ChildPanel`. 4 importers: `sub_agent_panel.py` ×3, `widgets/message_panel.py:623`.

### Fix
Update the 4 importers to `from hermes_cli.tui.tool_panel import ChildPanel`. Delete `child_panel.py`.

### Tests (1)
- `test_child_panel_shim_removed` — `import hermes_cli.tui.child_panel` raises `ModuleNotFoundError`.

---

## ARC2-8 [MED] `widgets/__init__.py` is a god-package

### Problem
19 top-level `from .X import ...` lines + 2 non-trivial class/helper bodies inline (`ImageBar` ~100 LOC, `_stream_effect_cfg`). Importing `widgets` instantiates every widget module, defeating ARC-11/12 lazy-import work.

### Fix
1. Move `ImageBar` to `widgets/image_bar.py`.
2. Move `_stream_effect_cfg` to `widgets/_stream_effect.py`.
3. Convert `widgets/__init__.py` to `__getattr__`-driven lazy re-export (PEP 562). Keep `__all__` for autocomplete.

### Tests (2)
- `test_widgets_init_import_time_modules` — `import hermes_cli.tui.widgets` does NOT load `widgets.thumbnail`, `widgets.message_panel`, etc. (check `sys.modules` keys).
- `test_image_bar_in_own_module` — `from hermes_cli.tui.widgets.image_bar import ImageBar` succeeds; `assert inspect.isclass(ImageBar)`.

---

## ARC2-9 [MED] Stale `tool_payload.py` docstring + dead `ResultKind.BINARY`

### Problem
`tool_payload.py:1-3,21`. Docstring says "Phase B stub; Full pipeline lands in Phase C." Today 38 modules import from here. `BINARY = "binary"` has no consumer — `content_classifier.py:79` produces it but no renderer in `body_renderers/__init__.pick_renderer` matches it.

### Fix
1. Update docstring to current reality (core types module).
2. Either remove `BINARY` and update classifier to produce `TEXT`/`EMPTY`, OR add a `BinaryPreviewRenderer` and wire it in `body_renderers/__init__.pick_renderer`. Recommended: remove (no current use case).

### Tests (1)
- `test_result_kind_binary_removed` — `ResultKind.BINARY` raises AttributeError; AST scan of `content_classifier.py` finds no `ResultKind.BINARY` in any return statement or result construction (FunctionDef body nodes only).

---

## ARC2-10 — ARC2-13 [MED]

Bundled fixes:
- **ARC2-10:** `types/skill_candidate.py` has three consumers: `overlays/skill_picker.py`, `services/theme.py:306` (lazy import), and `types/__init__.py:4` (re-export). Promote `SkillCandidate` as a public name re-exported from `types.__init__`; update `types/__init__.py` to `from .skill_candidate import SkillCandidate` (already done); delete the bare `skill_candidate.py` and move its contents into `types/_types.py` or inline in `types/__init__.py`. Update all direct `types.skill_candidate` importers to `types.SkillCandidate`.
- **ARC2-11:** Promote `ResultKind`/`ToolPayload` lazy imports to module-level in all 67+ sites. Delete `tool_panel/_actions.py:882` `__import__("hermes_cli.tui.tool_payload", fromlist=["ResultKind"])` hack.
- **ARC2-12:** Already covered in ARC2-6 (merge hooks services).
- **ARC2-13:** Public-rename `_strip_ansi → strip_ansi` (in `_ansi.py`), `_get_renderer → get_renderer` (in `kitty_graphics.py`), `_format_elapsed_compact → format_elapsed_compact` (in `perf.py` or its module). These three renames are independent of each other; order doesn't matter. Update all importers. (`_SessionResumedBanner` rename is handled in ARC2-4.)

### Tests (6)
- `test_no_lazy_resultkind_imports` — AST scan: zero `from hermes_cli.tui.tool_payload import` statements inside function bodies.
- `test_no_dunder_import_hack` — AST scan: no `__import__("hermes_cli.tui.tool_payload"…)`.
- `test_skill_candidate_module_deleted` — `import hermes_cli.tui.types.skill_candidate` raises `ModuleNotFoundError`; `SkillCandidate` still importable via `hermes_cli.tui.types`.
- `test_public_strip_ansi_only` — `strip_ansi` importable from its module; `_strip_ansi` raises `AttributeError` or `ImportError` from outside `_ansi.py`.
- `test_public_get_renderer` — `get_renderer` importable from `kitty_graphics`; no external `_get_renderer` reference in AST scan.
- `test_public_format_elapsed_compact` — `format_elapsed_compact` importable from its module; no external `_format_elapsed_compact` reference in AST scan.

---

## ARC2-14 — ARC2-20 [LOW]

Bundled hygiene fixes:
- **ARC2-14:** Audit 59 inline `from hermes_cli.X` imports in `app.py`. Keep lazy where a documented cycle exists; promote rest to top-level.
- **ARC2-15:** `widgets/__init__.py:179` currently has a top-level `from hermes_cli.tui.overlays._aliases import (...)` statement. Move it into `app.py` after the existing `from hermes_cli.tui.overlays import (...)` block at `app.py:129`. This prevents importing `widgets` from pulling in all overlay aliases eagerly.
- **ARC2-16:** Rename `_app_constants.py → app_constants.py`, `_app_utils.py → app_utils.py`, `_ansi.py → ansi.py`. Update all 9 importers: `app.py:26,178`, `animation.py:46`, `response_flow.py:43`, `services/spinner.py:16`, `services/io.py:12`, `services/theme.py:307`, `services/keys.py:12`, `widgets/utils.py:18`. (Underscore-prefix should mean intra-package-only.)
- **ARC2-17:** Drop `_`-prefixed names from `widgets.__all__`, `overlays.__all__`, `tool_panel.__all__`.
- **ARC2-18:** Per-shim: either remove or add a 1-line retirement criterion.
- **ARC2-19:** `headless_session.py` is already lazily imported in the root-level `cli.py:16112` (not in `hermes_cli/tui/`). Verify it is actively exercised (not just imported but never instantiated), add a brief module docstring clarifying its role, and remove this item from any "orphaned" tracking.
- **ARC2-20:** Pick a per-codebase convention. Recommendation: drop `_`-prefix from module *filenames* (it conflates "internal-only" with "small/utility"); use module-level `__all__` instead.

### Tests (6)
(ARC2-20 is a convention decision; no code change, no test.)
- `test_app_py_inline_imports_audited` — AST scan: count of `from hermes_cli` inside function bodies in `app.py` is less than 59 (the measured baseline at time of spec; any promotion reduces this count; assert `count < 59`).
- `test_overlays_aliases_not_in_widgets_init` — AST: `widgets/__init__.py` has no top-level `from hermes_cli.tui.overlays._aliases import` statement.
- `test_underscore_module_filenames_renamed` — `import hermes_cli.tui._app_constants` raises ImportError; `import hermes_cli.tui.app_constants` succeeds; same for `_app_utils`/`app_utils` and `_ansi`/`ansi`; AST scan of the 9 importer sites (`app.py:26,178`, `animation.py:46`, `response_flow.py:43`, `services/spinner.py:16`, `services/io.py:12`, `services/theme.py:307`, `services/keys.py:12`, `widgets/utils.py:18`) finds zero remaining `from hermes_cli.tui._app_constants`, `_app_utils`, or `_ansi` import statements.
- `test_no_private_names_in_all_exports` — `widgets.__all__`, `overlays.__all__`, `tool_panel.__all__` contain no `_`-prefixed names.
- `test_shims_have_retirement_comment` — AST: every single-purpose re-export shim file (≤6 lines, `from X import Y`) has a `# Retire when:` comment on the first 3 lines.
- `test_headless_session_active` — `from hermes_cli.tui.headless_session import HeadlessSession` succeeds and `HeadlessSession` is a class (not just imported).

---

## Invariant gates

- `test_no_private_cross_pkg_imports` (ARC2-3) — AST sweep over `hermes_cli/tui/`.
- `test_widgets_init_import_time_modules` (ARC2-8) — `sys.modules` snapshot: `import hermes_cli.tui.widgets` does not load `widgets.thumbnail`, `widgets.message_panel`, etc.

---

## Implementation order

Phase 1 (HIGH): ARC2-1, ARC2-2, ARC2-3.
Phase 2 (MED structural): ARC2-6, ARC2-7, ARC2-8, ARC2-11.
Phase 3 (MED cleanup): ARC2-4, ARC2-5, ARC2-9, ARC2-10, ARC2-12, ARC2-13.
Phase 4 (LOW hygiene): ARC2-14..20.
