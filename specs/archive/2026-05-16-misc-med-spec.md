# Misc MED + Leftover LOW Remediation — Parent Index Spec

**Status:** IMPLEMENTED — all 4 sub-specs closed (skin 761fbb428, widgets dcc40e7d0, overlays 05b927818, app-composer 0213591a1)
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Leftover MED + LOW items from the 2026-05-16 audit set, after the HIGH-tier and tool-block specs claim their scope:
  - `audit_2026-05-16_skin.md` — M-1..M-5 + LOWs L-2..L-6 (L-1, L-7 claimed by skin-thread-safety spec)
  - `audit_2026-05-16_widgets.md` — M-1..M-6 + L-3, L-5 (L-1, L-2, L-4 claimed by widgets-high spec; L-3 and L-5 are doc/comment polish)
  - `audit_2026-05-16_overlays.md` — M-1..M-5 + LOWs L-3, L-4 (L-1, L-2 are drawbraille_renderer items claimed by overlays-high spec)
  - `audit_2026-05-16_app_services.md` — M-1 + L-1..L-4
  - `audit_2026-05-16_composer.md` — M-1..M-3 + L-1..L-6
**Test file:** N/A — index spec only; each sub-spec owns its own test file
**Estimated tests:** N/A — see sub-specs

---

## Summary

This spec is a **parent index**, not an implementable spec. The 25+ remaining
MED and LOW items span five unrelated subsystems
(skin/theme, widgets/media/output panel, overlays/animation, app+services,
composer/input). Per the project rule in `~/.claude/CLAUDE.md`:

> Split before writing the body if any of these apply:
> - Touches more than 2 independent subsystems (either could be reverted
>   without the other)
> - Estimated tests exceed ~35
> - Any section has a risky phase that might need independent rollback

This collection violates **all three** triggers. The contents of one subsystem
have no shared types, no shared lock contracts, no shared tests, and no shared
review surface with any other. Bundling them creates:

- a 25-issue spec the reviewer cannot hold in their head at once,
- a single test file mixing five disjoint domains,
- a single commit whose revert necessarily yanks four unrelated subsystems
  alongside the one that broke, and
- a single PR that any single failing test blocks across all five surfaces.

**Split decision:** SPLIT into four per-surface sub-specs (composer + app/services
bundle cleanly because each carries only ~3 actionable issues). See the
sub-spec table below.

---

## Split decision

| Sub-spec | Source surface(s) | Issues covered | Est. tests | Owner files |
|----------|-------------------|----------------|-----------|-------------|
| `2026-05-16-misc-med-skin-spec.md` | Skin / theme | skin M-1, M-2, M-3, M-4, M-5 + L-2, L-3, L-4, L-5, L-6 | ~12 | `theme_manager.py`, `services/theme.py`, `skins/*/DESIGN.md`, `hermes.tcss` |
| `2026-05-16-misc-med-widgets-spec.md` | Widgets / output panel / media | widget M-1, M-2, M-3, M-4, M-5, M-6 + L-3, L-5 | ~10 | `widgets/inline_media.py`, `widgets/media.py`, `widgets/output_panel.py`, `widgets/thinking.py`, `app.py` (`_mount_inline_media_widget`), `docs/spec_thinking_chroma_gradient.md`, `docs/project_output_pane_spec.md` |
| `2026-05-16-misc-med-overlays-spec.md` | Overlays / animation | overlay M-1, M-2, M-3, M-4, M-5 + L-3, L-4 | ~8 | `anim_orchestrator.py`, `anim_engines/registry.py`, `drawbraille_renderer.py` (newline parity only — HIGH-tier fade fix is in overlays-high), `context_menu.py`, `overlays/reference.py`, `overlays/config.py`, `overlays/_legacy.py`, `overlays/skill_picker.py`, `overlays/_modal_mixin.py` |
| `2026-05-16-misc-med-app-composer-spec.md` | App + services + composer / input | app/services M-1 + L-1..L-4 and composer M-1, M-2, M-3 + L-1..L-6 | ~13 | `services/browse.py`, `services/__init__.py`, `services/workspace.py`, `services/theme.py`, `services/feedback.py` (drift note only), `input/_history.py`, `input/widget.py`, `input/_autocomplete.py`, `docs/composer-concept.md` |

**Why composer + app/services bundle cleanly and the other three don't:**
composer's three MEDs are doc/test-shim cleanup (concept v1.4 drift closures
+ one shim deletion) and app/services has only one MED + four cosmetic LOWs.
Neither hits 6 issues alone; together they're ~13 tests with no shared
module surface but a shared theme (doc drift + cosmetic dead-code removal).
The other three (skin / widgets / overlays) each carry 5–8 actionable items
against a single contract-heavy module surface and warrant standalone
spec/review/test files.

**Recommended order** (per audit verdicts):
1. `misc-med-skin` — depends on skin-thread-safety spec landing first (M-1, M-2
   become trivial once the H-tier lock pass has unified the `_source_*` write
   surface).
2. `misc-med-widgets` — independent; can run in parallel with overlays.
3. `misc-med-overlays` — depends on overlays-high spec landing first (drawbraille
   `_render_color` will have been refactored to centralise alpha; M-2 newline
   parity becomes a 2-line edit on the refactored surface).
4. `misc-med-app-composer` — independent; can ship anytime.

---

## Items inventory (for the four sub-specs)

The four sub-specs MUST cover the following issues — copying line numbers
and fix instructions verbatim from the audit files cited at the top.
This index is intentionally non-implementable: each sub-spec author should
re-read the source audit clause for the canonical wording.

### Sub-spec A — `misc-med-skin`

From `audit_2026-05-16_skin.md`:

- **M-1** — `_apply_hot_reload_payload` reads `_source_path` outside `_source_lock` (`theme_manager.py:916`)
- **M-2** — `_watch_loop` reads `_source_path` outside `_source_lock` (`theme_manager.py:880`)
- **M-3** — Bundled DESIGN.md skins miss 14 component vars (`hermes_cli/skins/*/DESIGN.md`); pick (a) populate first-class tokens or (b) mark Python-only; resolve `feedback_skin_design_md_overrides_tcss.md` failure mode
- **M-4** — `_is_changed` docstring claims lock-free safety (`theme_manager.py:828-830`) — false; fix wording or lock the body (paired with M-1/M-2)
- **M-5** — Seven defaults declared but never read (`plan-now-fg`, `plan-pending-fg`, `reasoning-accent`, `running-indicator-hi-color`, `tool-tier-{exec,mcp,query}-accent`) — wire into consumers or delete from both `hermes.tcss` and `COMPONENT_VAR_DEFAULTS`
- **L-2** — VarSpec used for only 5 thinking-* keys (`theme_manager.py:387-416`); convert table or drop hash
- **L-3** — `_apply_override_dict` swallows exception class (`services/theme.py:336-338`); split `SkinValidationError` from generic
- **L-4** — `services/theme.py:90/155` both walk `_skin_consumers` with broad-Exception swallow; deduplicate the two walk sites
- **L-5** — `_NON_HEX_COMPONENT_VARS` + `_NON_HEX_TYPES` parallel structures (`theme_manager.py:173-186`); collapse to one source of truth
- **L-6** — `_apply_overrides` doesn't validate before mutating (`theme_manager.py:966-977`); run `validate_skin_payload` in `_apply_override_dict` or document the contract

Note: skin L-1 and L-7 are claimed by `2026-05-16-skin-thread-safety-spec.md`.

### Sub-spec B — `misc-med-widgets`

From `audit_2026-05-16_widgets.md`:

- **M-1** — `InlineImage.watch_image(None)` does not delete prior TGP image (`widgets/inline_media.py:213-235`); emit delete sequence before reset
- **M-2** — `OutputPanel.action_jump_to_abandoned` doesn't set `ScrollState.JUMPED` (`widgets/output_panel.py:159-168`); the JUMPED badge is dead via this entry point
- **M-3** — `_mount_inline_media_widget` ignores canonical `_live_anchor` helper (`app.py:1624-1639`); replace hardcoded `ThinkingWidget` query with `output._live_anchor()`
- **M-4** — `spec_thinking_chroma_gradient.md` self-contradicts re: `dim` prefix; doc-only fix (line 51)
- **M-5** — `_LabelLine._effect` swap is unlocked (`widgets/thinking.py:979-987, 1006-1017`); document event-loop-only or lock the reassignment
- **M-6** — `_emit_raw` log messages misleading (`widgets/inline_media.py:272-273, 357-362`); rename "video load failed" → stdout write / encode-specific
- **L-3** — `_AnimSurface.render_line` exception swallow has misleading comment (`widgets/thinking.py:301-303`); reword
- **L-5** — `docs/project_output_pane_spec.md` is undated and 20 lines; add changelog or convert to pointer

Note: widget L-1, L-2, L-4 are claimed by `2026-05-16-widgets-high-spec.md`.

### Sub-spec C — `misc-med-overlays`

From `audit_2026-05-16_overlays.md`:

- **M-1** — Redundant `k != "sdf_morph"` guards (`anim_orchestrator.py:243, 248`); delete both clauses
- **M-2** — Trailing-newline asymmetry between gradient and multi-color paths in `drawbraille_renderer` (line 161 vs 190-191, 225-226); guard newline append symmetrically. **Note:** if overlays-high spec lands first and refactors `_render_color`, this becomes a 2-line edit on the centralised surface.
- **M-3** — Premium category is dead from carousel's perspective (`anim_engines/registry.py:48`); replace category indirection with explicit `_NON_CAROUSEL_ENGINES = frozenset({"sdf_morph"})`
- **M-4** — `ContextMenu` (+ `ReferenceModal`, `ConfigOverlay`, `SessionOverlay`, `ToolPanelHelpOverlay`) skip the parent on_mount chain past `ModalOverlayMixin`; add the `getattr(super(), "on_mount", None)` walk to each
- **M-5** — Unused `Label` import in `overlays/skill_picker.py:22`; drop from import
- **L-3** — Three-level `dismiss()` → `action_dismiss()` → `dismiss_overlay()` chain (`_legacy.py:755-761`, `reference.py:126-132`, `config.py:333-340`); add a one-line comment in `ModalOverlayMixin` documenting the public-API tri-name contract
- **L-4** — `MODAL_MIXIN.dismiss_overlay` swallows `self.remove()` `Exception` broadly (`overlays/_modal_mixin.py:175-178`); narrow to `(NoMatches, RuntimeError)` or annotate justification

Note: overlay L-1 and L-2 are claimed by `2026-05-16-overlays-high-spec.md` (drawbraille_renderer fade-state refactor).

### Sub-spec D — `misc-med-app-composer`

From `audit_2026-05-16_app_services.md`:

- **MED-1** — Redundant `__getattr__` + instance alias for `mount_minimap_default` (`services/browse.py:28-31, 40`); delete dead `__getattr__`
- **LOW-1** — `AppHooksService = LifecycleService` shim still exported (`services/__init__.py:3-5, 20`); delete or wrap with `warnings.warn`
- **LOW-2** — `WorkspaceService` is a forwarder, not an owner; either schedule the follow-up migration spec or demote to typed namespace
- **LOW-3** — `theme.py:481-483, 524-525` "copy failed — see log" paired with `_log.debug` only; promote to `_log.warning(..., exc_info=True)` per CLAUDE.md "see log" contract
- **LOW-4** — `FeedbackService.__init__` signature inconsistent with `AppService` (`services/feedback.py:302`); document the deviation in `base.py` (no behaviour change — out-of-scope rename)

From `audit_2026-05-16_composer.md`:

- **MED-1** — `_apply_assist` test shim writes `widget.suggestion` outside `_resolve_assist` (`input/_history.py:61-75`); delete shim and require tests to mock `_resolve_assist` directly
- **MED-2** — Drift §12 closed in code but listed open in `docs/composer-concept.md:320`; close §12 with dated note + v1.4 changelog entry
- **MED-3** — Drift §15 partially closed; doc and code disagree on cause (`docs/composer-concept.md:326` vs `input/widget.py:803-806, 867`); rewrite §15 to name `on_text_area_changed` as the third clear site
- **LOW-1** — Drift §9 (BASH `!\w` trigger) — update doc text (`docs/composer-concept.md:314`)
- **LOW-2** — Drift §14 (paste focus) — drop the `len > 80` conditional or close §14 with note (`input/widget.py:776-781`)
- **LOW-3** — `action_rev_search` `move_cursor((0, ...))` vs CMPDRIFT-6 flat-offset pattern (`input/_history.py:257`); add to audit list or comment intent
- **LOW-4** — `_idle_placeholder` default mismatch with concept doc mock (`input/widget.py:153-176, 335-340`); update mock to byte-exact match
- **LOW-5** — `_dym_timer` typed as `object | None`; tighten to `Timer | None` (`input/widget.py:189`, `_autocomplete.py:147, 198`)
- **LOW-6** — Drift §16 (no custom ARIA) — explicitly close-with-note that this remains intentionally open

---

## Instructions for sub-spec authors

1. Each sub-spec uses the standard template at `/home/xush/.hermes/spec-template.md` and lives at `/home/xush/.hermes/<sub-spec-filename>.md`.
2. Each sub-spec starts at `Status: DRAFT`. Per CLAUDE.md, no implementation begins until a fresh reviewer pass returns 0 issues and the header is flipped to `APPROVED`.
3. Each sub-spec MUST cite the originating audit clause verbatim in its "Problem" sections (file + line numbers, do not paraphrase).
4. Each sub-spec is responsible for **its own dependency note**:
   - `misc-med-skin` blocks on the skin-thread-safety spec merging first (M-1, M-2 collapse onto the new `_swap_source` surface).
   - `misc-med-overlays` blocks on the overlays-high spec merging first (M-2 lives on the refactored `_render_color`).
   - `misc-med-widgets` and `misc-med-app-composer` are independent.
5. Each sub-spec's test file is named per its module surface (see template's `Test file:` header field); do not co-locate tests for unrelated subsystems.
6. After implementation, each sub-spec MUST be flipped to `IMPLEMENTED` and a one-line pointer added to MEMORY.md per CLAUDE.md skill-and-memory hygiene rules.

---

## What this spec is NOT

- Not a coverage spec — every issue here has a written audit clause that is the authoritative source.
- Not a freeze-touching spec — `docs/concept.md` v3.6 is untouched. Composer doc edits target `docs/composer-concept.md` (not under freeze). Widget doc edit targets `docs/spec_thinking_chroma_gradient.md` (not under freeze).
- Not a refactor — every item is a localised fix; no architectural surface is introduced.
- Not implementable as one PR — see split decision above.

---

## Implementation order

Do not implement this spec. Implement the four sub-specs in the order
recommended above. Close this index file once all four sub-specs reach
`IMPLEMENTED`, or delete it once the four sub-specs exist in DRAFT and
take ownership of their issues.
