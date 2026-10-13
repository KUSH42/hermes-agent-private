# Local spec catalog

Use this catalog to find historical specs. Start with the
[development reference](README.md) or [tool-rendering guide](tool-rendering.md)
when choosing current work.

Snapshot date: 2026-10-08. Scope: top-level `~/.hermes/*.md` filenames
containing `spec`, plus `tool_block_convergence_plan.md`. This scope contains
659 candidates; 47 have no matching status header.

Statuses below copy the first `**Status:**` or `Status:` header. They are
unverified source claims. Topic groups use filename terms only; they do not
assign contract ownership. No source spec was approved or reclassified.

Links assume this checkout is under `~/.hermes/hermes-agent`. Filenames
remain searchable even when local source files are unavailable in another clone.

This snapshot excludes other notes and nested folders. Refresh the catalog
after changes to source filenames or headers; see [the workflow](spec-workflow.md).

## Web renderer drafts added on 2026-10-13

This supplement records five additions after the historical snapshot above.
The [draft index](web-renderers-plan.md) links the complete set. Statuses copy
the draft headers; no implementation or acceptance is inferred.

| Source file | Source status header |
| --- | --- |
| [2026-10-13-web-renderers-plan.md](../../2026-10-13-web-renderers-plan.md) | DRAFT |
| [2026-10-13-web-renderers-interpretation-spec.md](../../2026-10-13-web-renderers-interpretation-spec.md) | DRAFT |
| [2026-10-13-web-renderers-search-spec.md](../../2026-10-13-web-renderers-search-spec.md) | DRAFT |
| [2026-10-13-web-renderers-extraction-spec.md](../../2026-10-13-web-renderers-extraction-spec.md) | DRAFT |
| [2026-10-13-web-renderers-integration-spec.md](../../2026-10-13-web-renderers-integration-spec.md) | DRAFT |

## Tool rendering and layout

This filename group contains 93 candidates.

| Source file | Source status header |
| --- | --- |
| [2026-04-24-audit4-chrome-density-spec.md](../../2026-04-24-audit4-chrome-density-spec.md) | IMPLEMENTED |
| [2026-04-24-audit4-interrupt-renderer-spec.md](../../2026-04-24-audit4-interrupt-renderer-spec.md) | IMPLEMENTED |
| [2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md](../../2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md) | IMPLEMENTED |
| [2026-04-24-render-code-json-table-log-spec.md](../../2026-04-24-render-code-json-table-log-spec.md) | IMPLEMENTED |
| [2026-04-24-render-diff-overhaul-spec.md](../../2026-04-24-render-diff-overhaul-spec.md) | IMPLEMENTED |
| [2026-04-24-render-search-overhaul-spec.md](../../2026-04-24-render-search-overhaul-spec.md) | IMPLEMENTED |
| [2026-04-24-render-shell-selection-streaming-spec.md](../../2026-04-24-render-shell-selection-streaming-spec.md) | IMPLEMENTED |
| [2026-04-24-render-table-log-spec.md](../../2026-04-24-render-table-log-spec.md) | IMPLEMENTED |
| [2026-04-24-render-visual-grammar-spec.md](../../2026-04-24-render-visual-grammar-spec.md) | IMPLEMENTED |
| [2026-04-24-tool-render-high-spec.md](../../2026-04-24-tool-render-high-spec.md) | IMPLEMENTED |
| [2026-04-24-tool-render-medium-spec.md](../../2026-04-24-tool-render-medium-spec.md) | IMPLEMENTED |
| [2026-04-24-tui-design-01-tool-panel-affordances-spec.md](../../2026-04-24-tui-design-01-tool-panel-affordances-spec.md) | IMPLEMENTED |
| [2026-04-25-density-resolver-spec.md](../../2026-04-25-density-resolver-spec.md) | IMPLEMENTED |
| [2026-04-25-renderer-registry-2a-spec.md](../../2026-04-25-renderer-registry-2a-spec.md) | IMPLEMENTED |
| [2026-04-25-renderer-registry-2b-spec.md](../../2026-04-25-renderer-registry-2b-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-block-chrome-reduction-spec.md](../../2026-04-25-tool-block-chrome-reduction-spec.md) | DRAFT |
| [2026-04-25-tool-block-visual-noise-spec.md](../../2026-04-25-tool-block-visual-noise-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-body-renderer-regression-spec.md](../../2026-04-25-tool-body-renderer-regression-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-panel-accent-cleanup-spec.md](../../2026-04-25-tool-panel-accent-cleanup-spec.md) | IMPLEMENTED |
| [2026-04-26-r3-nested-density-spec.md](../../2026-04-26-r3-nested-density-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-canonical-liveness-spec.md](../../2026-04-26-tcs-canonical-liveness-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-density-footer-budget-spec.md](../../2026-04-26-tcs-density-footer-budget-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-error-recovery-contract-spec.md](../../2026-04-26-tcs-error-recovery-contract-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-glyph-vocab-spec.md](../../2026-04-26-tcs-glyph-vocab-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-hint-pipeline-spec.md](../../2026-04-26-tcs-hint-pipeline-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-mode-legibility-spec.md](../../2026-04-26-tcs-mode-legibility-spec.md) | IMPLEMENTED |
| [2026-04-26-tcs-polish-pass-spec.md](../../2026-04-26-tcs-polish-pass-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-01-err-cell-rule-spec.md](../../2026-04-27-tcs-audit-01-err-cell-rule-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-02-truncation-bias-slow-renderer-spec.md](../../2026-04-27-tcs-audit-02-truncation-bias-slow-renderer-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-03-density-cycle-completion-spec.md](../../2026-04-27-tcs-audit-03-density-cycle-completion-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-04-focus-and-settled-spec.md](../../2026-04-27-tcs-audit-04-focus-and-settled-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-05-streaming-skeleton-spec.md](../../2026-04-27-tcs-audit-05-streaming-skeleton-spec.md) | IMPLEMENTED |
| [2026-04-27-tcs-audit-06-microcopy-and-confidence-spec.md](../../2026-04-27-tcs-audit-06-microcopy-and-confidence-spec.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-B-density-truncation-spec.md](../../2026-04-28-ux-audit-B-density-truncation-spec.md) | IMPLEMENTED |
| [2026-05-11-brf1-browser-snapshot-renderer-spec.md](../../2026-05-11-brf1-browser-snapshot-renderer-spec.md) | IMPLEMENTED |
| [2026-05-12-prose-renderline-perf-spec.md](../../2026-05-12-prose-renderline-perf-spec.md) | IMPLEMENTED |
| [2026-05-12-tool-block-er-body-spec.md](../../2026-05-12-tool-block-er-body-spec.md) | IMPLEMENTED |
| [2026-05-12-tool-block-microcopy-skin-spec.md](../../2026-05-12-tool-block-microcopy-skin-spec.md) | IMPLEMENTED |
| [2026-05-12-tool-block-overrides-spec.md](../../2026-05-12-tool-block-overrides-spec.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md](../../2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md) | IMPLEMENTED |
| [2026-05-14-tui-spec-21-tool-blocks-iii.md](../../2026-05-14-tui-spec-21-tool-blocks-iii.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-27-tool-blocks-iv.md](../../2026-05-14-tui-spec-27-tool-blocks-iv.md) | IMPLEMENTED |
| [2026-05-15-tui-spec-33-tool-blocks-v.md](../../2026-05-15-tui-spec-33-tool-blocks-v.md) | IMPLEMENTED |
| [2026-05-16-tool-block-high-spec.md](../../2026-05-16-tool-block-high-spec.md) | IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382. |
| [2026-05-16-tool-block-med-spec.md](../../2026-05-16-tool-block-med-spec.md) | IMPLEMENTED — Part A (e30b0c26a..e4a3fd807) + Part B (concept v3.7 doc, 48b427abc); 38+9+14 tests pass |
| [2026-05-16-tool-block-v37-drift-fixups-spec.md](../../2026-05-16-tool-block-v37-drift-fixups-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-tool-block-reconciliation-spec.md](../../2026-05-16-tui-audit-tool-block-reconciliation-spec.md) | IMPLEMENTED |
| [2026-05-17-skill-tool-renderer-spec.md](../../2026-05-17-skill-tool-renderer-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-c-body-renderers-spec.md](../../2026-05-18-aud2-c-body-renderers-spec.md) | IMPLEMENTED |
| [2026-05-18-aud7-json-tool-block-streaming-leak-spec.md](../../2026-05-18-aud7-json-tool-block-streaming-leak-spec.md) | IMPLEMENTED |
| [2026-10-06-tool-envelope-rendering-spec.md](../../2026-10-06-tool-envelope-rendering-spec.md) | DRAFT |
| [aud5-scrollbar-browser-renderer-spec.md](../../aud5-scrollbar-browser-renderer-spec.md) | IMPLEMENTED |
| [aud5-tool-body-rendering-spec.md](../../aud5-tool-body-rendering-spec.md) | IMPLEMENTED |
| [aud6-renderer-swap-early-return-spec.md](../../aud6-renderer-swap-early-return-spec.md) | IMPLEMENTED |
| [aud7-custom-renderer-hardening-spec.md](../../aud7-custom-renderer-hardening-spec.md) | IMPLEMENTED |
| [spec-mmp-render.md](../../spec-mmp-render.md) | IMPLEMENTED |
| [spec-ov-h4-tool-panel-help-overlay.md](../../spec-ov-h4-tool-panel-help-overlay.md) | IMPLEMENTED |
| [spec-tb-convergence-sweep.md](../../spec-tb-convergence-sweep.md) | IMPLEMENTED |
| [spec_apv_a_approval_overlay_render.md](../../spec_apv_a_approval_overlay_render.md) | IMPLEMENTED |
| [spec_apv_c_tool_block_approval_state.md](../../spec_apv_c_tool_block_approval_state.md) | IMPLEMENTED |
| [spec_apv_e_file_renderer_awaiting.md](../../spec_apv_e_file_renderer_awaiting.md) | IMPLEMENTED |
| [spec_aud3_tb_tool_blocks.md](../../spec_aud3_tb_tool_blocks.md) | IMPLEMENTED |
| [spec_aud4_tb_tool_blocks.md](../../spec_aud4_tb_tool_blocks.md) | IMPLEMENTED |
| [spec_aud_d_tool_block_wiring.md](../../spec_aud_d_tool_block_wiring.md) | IMPLEMENTED |
| [spec_br_console_renderer.md](../../spec_br_console_renderer.md) | IMPLEMENTED |
| [spec_br_navigate_renderer.md](../../spec_br_navigate_renderer.md) | IMPLEMENTED |
| [spec_br_snapshot_renderer.md](../../spec_br_snapshot_renderer.md) | IMPLEMENTED |
| [spec_da_c_tool_block_state_coverage.md](../../spec_da_c_tool_block_state_coverage.md) | IMPLEMENTED |
| [spec_eh_b_tool_blocks.md](../../spec_eh_b_tool_blocks.md) | IMPLEMENTED |
| [spec_execute_code_output_render.md](../../spec_execute_code_output_render.md) | IMPLEMENTED |
| [spec_file_renderer_no_double_render.md](../../spec_file_renderer_no_double_render.md) | IMPLEMENTED |
| [spec_hb2_hintbar_render.md](../../spec_hb2_hintbar_render.md) | IMPLEMENTED |
| [spec_render_emoji_indent.md](../../spec_render_emoji_indent.md) | IMPLEMENTED |
| [spec_renderer_swap_hardening.md](../../spec_renderer_swap_hardening.md) | IMPLEMENTED |
| [spec_renderers_concept_audit_fixes.md](../../spec_renderers_concept_audit_fixes.md) | IMPLEMENTED |
| [spec_tbm_tool_block_med_cleanup.md](../../spec_tbm_tool_block_med_cleanup.md) | IMPLEMENTED |
| [spec_tbv_body_footer_hygiene.md](../../spec_tbv_body_footer_hygiene.md) | IMPLEMENTED |
| [spec_tbv_footer_focus_gate.md](../../spec_tbv_footer_focus_gate.md) | IMPLEMENTED |
| [spec_tcs_hint_row_polish.md](../../spec_tcs_hint_row_polish.md) | IMPLEMENTED 2026-04-27 (worktree-tcs-hint-row-polish @ 205787f2f, unmerged into feat/textual-migration — base checked out elsewhere) |
| [spec_tcs_microcopy_consistency.md](../../spec_tcs_microcopy_consistency.md) | IMPLEMENTED |
| [spec_tcs_skin_contract_tightening.md](../../spec_tcs_skin_contract_tightening.md) | IMPLEMENTED |
| [spec_tool_block_chrome.md](../../spec_tool_block_chrome.md) | IMPLEMENTED |
| [spec_tool_block_terminal_caption.md](../../spec_tool_block_terminal_caption.md) | IMPLEMENTED |
| [spec_tool_density_unification.md](../../spec_tool_density_unification.md) | IMPLEMENTED |
| [spec_tool_renderer_framing.md](../../spec_tool_renderer_framing.md) | IMPLEMENTED |
| [tool_block_convergence_plan.md](../../tool_block_convergence_plan.md) | MISSING HEADER |
| [tui-body-renderers-migration-spec.md](../../tui-body-renderers-migration-spec.md) | MISSING HEADER |
| [tui-tool-block-click-links-spec.md](../../tui-tool-block-click-links-spec.md) | Reviewed — issues addressed |
| [tui-tool-block-path-ux-spec.md](../../tui-tool-block-path-ux-spec.md) | Design |
| [tui-tool-panel-spec-binary-collapse.md](../../tui-tool-panel-spec-binary-collapse.md) | Draft 5 — 2026-04-19 |
| [tui-tool-panel-v2-spec.md](../../tui-tool-panel-v2-spec.md) | Implemented (All 3 phases complete) |
| [tui-tool-panel-v3-spec.md](../../tui-tool-panel-v3-spec.md) | Draft 3 — 2026-04-18 |
| [tui-tool-panel-v4-spec.md](../../tui-tool-panel-v4-spec.md) | Draft 1 — 2026-04-19 |

## Visual style and motion

This filename group contains 86 candidates.

| Source file | Source status header |
| --- | --- |
| [2026-04-22-anim-engines-new-spec.md](../../2026-04-22-anim-engines-new-spec.md) | IMPLEMENTED |
| [2026-04-22-thinking-widget-redesign-spec.md](../../2026-04-22-thinking-widget-redesign-spec.md) | IMPLEMENTED |
| [2026-04-23-nameplate-thinking-spec.md](../../2026-04-23-nameplate-thinking-spec.md) | IMPLEMENTED |
| [2026-04-23-startup-banner-polish-spec.md](../../2026-04-23-startup-banner-polish-spec.md) | IMPLEMENTED |
| [2026-04-24-design-md-skin-rework-dm-j-export-spec.md](../../2026-04-24-design-md-skin-rework-dm-j-export-spec.md) | IMPLEMENTED |
| [2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md](../../2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md) | IMPLEMENTED |
| [2026-04-24-design-md-skin-rework-spec.md](../../2026-04-24-design-md-skin-rework-spec.md) | IMPLEMENTED |
| [2026-04-24-skin-palette-spec.md](../../2026-04-24-skin-palette-spec.md) | SUPERSEDED |
| [2026-04-24-tui-design-02-overlay-interaction-fixes-spec.md](../../2026-04-24-tui-design-02-overlay-interaction-fixes-spec.md) | IMPLEMENTED |
| [2026-04-24-tui-design-03-input-status-plan-ux-spec.md](../../2026-04-24-tui-design-03-input-status-plan-ux-spec.md) | IMPLEMENTED |
| [2026-04-24-tui-design-04-motion-reduced-motion-spec.md](../../2026-04-24-tui-design-04-motion-reduced-motion-spec.md) | DRAFT |
| [2026-04-24-tui-design-05-css-responsive-polish-spec.md](../../2026-04-24-tui-design-05-css-responsive-polish-spec.md) | DRAFT |
| [2026-04-25-mech-sweep-D-css-skin-spec.md](../../2026-04-25-mech-sweep-D-css-skin-spec.md) | IMPLEMENTED 2026-04-25 |
| [2026-04-28-r4-th1-tte-banner-race-spec.md](../../2026-04-28-r4-th1-tte-banner-race-spec.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-A-skin-hierarchy-consistency-spec.md](../../2026-04-28-ux-audit-A-skin-hierarchy-consistency-spec.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-D-motion-feedback-spec.md](../../2026-04-28-ux-audit-D-motion-feedback-spec.md) | IMPLEMENTED |
| [2026-05-01-anim-api-guards-spec.md](../../2026-05-01-anim-api-guards-spec.md) | IMPLEMENTED |
| [2026-05-01-anim-eh-sweep-spec.md](../../2026-05-01-anim-eh-sweep-spec.md) | IMPLEMENTED |
| [2026-05-01-anim-timer-lifecycle-spec.md](../../2026-05-01-anim-timer-lifecycle-spec.md) | IMPLEMENTED |
| [2026-05-01-thinking-widget-anim-improvements-spec.md](../../2026-05-01-thinking-widget-anim-improvements-spec.md) | IMPLEMENTED |
| [2026-05-02-thinking-widget-gradient-randomization-spec.md](../../2026-05-02-thinking-widget-gradient-randomization-spec.md) | IMPLEMENTED |
| [2026-05-04-bundled-hero-gradient-parity-spec.md](../../2026-05-04-bundled-hero-gradient-parity-spec.md) | IMPLEMENTED |
| [2026-05-04-bundled-tte-gradient-stops-spec.md](../../2026-05-04-bundled-tte-gradient-stops-spec.md) | IMPLEMENTED |
| [2026-05-09-code-block-phase-glyph-spec.md](../../2026-05-09-code-block-phase-glyph-spec.md) | BLOCKED-BY-FREEZE |
| [2026-05-09-drawille-skin-palette-spec.md](../../2026-05-09-drawille-skin-palette-spec.md) | IMPLEMENTED |
| [2026-05-10-footer-phase-glyph-spec.md](../../2026-05-10-footer-phase-glyph-spec.md) | IMPLEMENTED |
| [2026-05-10-nameplate-and-emoji-dedup-polish-spec.md](../../2026-05-10-nameplate-and-emoji-dedup-polish-spec.md) | IMPLEMENTED |
| [2026-05-10-startup-banner-and-skills-panel-spec.md](../../2026-05-10-startup-banner-and-skills-panel-spec.md) | IMPLEMENTED |
| [2026-05-12-animation-crossfade-spec.md](../../2026-05-12-animation-crossfade-spec.md) | IMPLEMENTED |
| [2026-05-12-animation-eh-promotion-spec.md](../../2026-05-12-animation-eh-promotion-spec.md) | IMPLEMENTED |
| [2026-05-12-skin-generator-reconcile-spec.md](../../2026-05-12-skin-generator-reconcile-spec.md) | IMPLEMENTED |
| [2026-05-12-tlw-1-tool-loop-warning-banner-spec.md](../../2026-05-12-tlw-1-tool-loop-warning-banner-spec.md) | IMPLEMENTED (2026-05-12) |
| [2026-05-13-tui-spec-03-anim-engine-registry.md](../../2026-05-13-tui-spec-03-anim-engine-registry.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-12-skin-correctness-and-drift-gates.md](../../2026-05-13-tui-spec-12-skin-correctness-and-drift-gates.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-18-skin-animation-ii.md](../../2026-05-13-tui-spec-18-skin-animation-ii.md) | IMPLEMENTED |
| [2026-05-14-tui-spec-22-skin-animation-iii.md](../../2026-05-14-tui-spec-22-skin-animation-iii.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-28-skin-animation-iv.md](../../2026-05-14-tui-spec-28-skin-animation-iv.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-15-tui-spec-34-skin-animation-v.md](../../2026-05-15-tui-spec-34-skin-animation-v.md) | IMPLEMENTED |
| [2026-05-16-misc-med-skin-spec.md](../../2026-05-16-misc-med-skin-spec.md) | IMPLEMENTED |
| [2026-05-16-skin-thread-safety-spec.md](../../2026-05-16-skin-thread-safety-spec.md) | IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382. |
| [2026-05-16-skin-token-bypass-elimination-spec.md](../../2026-05-16-skin-token-bypass-elimination-spec.md) | APPROVED |
| [2026-05-16-skin-validator-revival-spec.md](../../2026-05-16-skin-validator-revival-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-skin-thread-safety-spec.md](../../2026-05-16-tui-audit-skin-thread-safety-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-E-overlay-anim-spec.md](../../2026-05-17-tui-deep-fix-E-overlay-anim-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-F-skin-theme-spec.md](../../2026-05-17-tui-deep-fix-F-skin-theme-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-f-animation-spec.md](../../2026-05-18-aud2-f-animation-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-g-theme-skin-spec.md](../../2026-05-18-aud2-g-theme-skin-spec.md) | IMPLEMENTED |
| [2026-05-19-skin-banner-figlet-art-spec.md](../../2026-05-19-skin-banner-figlet-art-spec.md) | IMPLEMENTED |
| [SPEC-STARTUP-OPT-3-BANNER-GEO-CACHE.md](../../SPEC-STARTUP-OPT-3-BANNER-GEO-CACHE.md) | IMPLEMENTED |
| [SPEC-STARTUP-OPT-4-DEFERRED-BANNER-DATA.md](../../SPEC-STARTUP-OPT-4-DEFERRED-BANNER-DATA.md) | IMPLEMENTED |
| [SPEC-TTE-per-skin-startup.md](../../SPEC-TTE-per-skin-startup.md) | IMPLEMENTED |
| [bottom-bar-design-spec.md](../../bottom-bar-design-spec.md) | Design Reference v4.0 |
| [completion-ui-design-spec.md](../../completion-ui-design-spec.md) | Design Reference v2.0 |
| [drawille-anim-perf-spec.md](../../drawille-anim-perf-spec.md) | MISSING HEADER |
| [drawille-animations-v2-spec.md](../../drawille-animations-v2-spec.md) | Draft 1 — 2026-04-18 |
| [nameplate_idle_animation_spec.md](../../nameplate_idle_animation_spec.md) | IMPLEMENTED |
| [output-pane-design-spec.md](../../output-pane-design-spec.md) | Design Reference v1.0 |
| [overlay-design-spec.md](../../overlay-design-spec.md) | Design Reference v2.0 |
| [project_skin_palette_spec.md](../../project_skin_palette_spec.md) | MISSING HEADER |
| [skin-tabbed-picker-spec.md](../../skin-tabbed-picker-spec.md) | READY |
| [spec-anim-panel-wiring.md](../../spec-anim-panel-wiring.md) | IMPLEMENTED |
| [spec-ansk-h2-h3-h4-anim-tte-fixes.md](../../spec-ansk-h2-h3-h4-anim-tte-fixes.md) | IMPLEMENTED |
| [spec-banner-hierarchy-2026-05-01.md](../../spec-banner-hierarchy-2026-05-01.md) | IMPLEMENTED |
| [spec-banner-layout-2026-05-01.md](../../spec-banner-layout-2026-05-01.md) | IMPLEMENTED |
| [spec-banner-truncation-2026-05-01.md](../../spec-banner-truncation-2026-05-01.md) | IMPLEMENTED |
| [spec-bottom-chrome-consolidation.md](../../spec-bottom-chrome-consolidation.md) | IMPLEMENTED |
| [spec-builtin-skins-migration.md](../../spec-builtin-skins-migration.md) | IMPLEMENTED |
| [spec-ib-visual.md](../../spec-ib-visual.md) | IMPLEMENTED |
| [spec-x-design-tokens.md](../../spec-x-design-tokens.md) | IMPLEMENTED |
| [spec_anim_persist_defaults.md](../../spec_anim_persist_defaults.md) | IMPLEMENTED |
| [spec_anm_animation_safety.md](../../spec_anm_animation_safety.md) | IMPLEMENTED |
| [spec_aud3_sk_services_skin.md](../../spec_aud3_sk_services_skin.md) | IMPLEMENTED |
| [spec_aud4_an_animation.md](../../spec_aud4_an_animation.md) | IMPLEMENTED |
| [spec_aud4_sk_skin.md](../../spec_aud4_sk_skin.md) | IMPLEMENTED |
| [spec_aud_j_anim_hygiene.md](../../spec_aud_j_anim_hygiene.md) | IMPLEMENTED |
| [spec_chrome_dedup.md](../../spec_chrome_dedup.md) | IMPLEMENTED |
| [spec_css_skin_var_diagnostics.md](../../spec_css_skin_var_diagnostics.md) | IMPLEMENTED |
| [spec_da_d_skin_token_discipline.md](../../spec_da_d_skin_token_discipline.md) | IMPLEMENTED |
| [spec_r4_skin_contract_round2.md](../../spec_r4_skin_contract_round2.md) | DRAFT |
| [spec_tool_skin_contract_audit.md](../../spec_tool_skin_contract_audit.md) | IMPLEMENTED |
| [startup-banner-texteffect-spec.md](../../startup-banner-texteffect-spec.md) | MISSING HEADER |
| [tool-nerdfont-glyph-spec.md](../../tool-nerdfont-glyph-spec.md) | MISSING HEADER |
| [tui-anim-overlay-spec.md](../../tui-anim-overlay-spec.md) | Draft 5 — 2026-04-20 |
| [tui-nameplate-effects-spec.md](../../tui-nameplate-effects-spec.md) | Draft 3 — 2026-04-20 |
| [tui-visual-redesign-spec.md](../../tui-visual-redesign-spec.md) | IMPLEMENTED |
| [ump-glyph-sep-spec.md](../../ump-glyph-sep-spec.md) | IMPLEMENTED (2026-05-10) |

## Streaming and response

This filename group contains 55 candidates.

| Source file | Source status header |
| --- | --- |
| [2026-04-22-response-flow-parser-hardening-spec.md](../../2026-04-22-response-flow-parser-hardening-spec.md) | IMPLEMENTED |
| [2026-04-23-response-flow-refactor-spec.md](../../2026-04-23-response-flow-refactor-spec.md) | IMPLEMENTED |
| [2026-04-24-response-flow-fixes-a-spec.md](../../2026-04-24-response-flow-fixes-a-spec.md) | IMPLEMENTED |
| [2026-04-24-response-flow-fixes-b-spec.md](../../2026-04-24-response-flow-fixes-b-spec.md) | IMPLEMENTED |
| [2026-04-24-response-flow-fixes-c-spec.md](../../2026-04-24-response-flow-fixes-c-spec.md) | DRAFT |
| [2026-04-24-response-flow-fixes-spec.md](../../2026-04-24-response-flow-fixes-spec.md) | SPLIT |
| [2026-04-25-reasoning-tool-collapsed-unification-spec.md](../../2026-04-25-reasoning-tool-collapsed-unification-spec.md) | DRAFT |
| [2026-04-25-streaming-buffer-safety-spec.md](../../2026-04-25-streaming-buffer-safety-spec.md) | IMPLEMENTED |
| [2026-04-25-streaming-engine-safety-spec.md](../../2026-04-25-streaming-engine-safety-spec.md) | IMPLEMENTED |
| [2026-04-25-streaming-io-hardening-spec.md](../../2026-04-25-streaming-io-hardening-spec.md) | IMPLEMENTED |
| [2026-04-25-tui-stream-reveal-unification-spec.md](../../2026-04-25-tui-stream-reveal-unification-spec.md) | IMPLEMENTED |
| [2026-05-09-stream-code-rightedge-clip-spec.md](../../2026-05-09-stream-code-rightedge-clip-spec.md) | IMPLEMENTED |
| [2026-05-09-stream-content-duplication-spec.md](../../2026-05-09-stream-content-duplication-spec.md) | IMPLEMENTED (2026-05-09) |
| [2026-05-09-stream-dedup-emoji-suffix-spec.md](../../2026-05-09-stream-dedup-emoji-suffix-spec.md) | IMPLEMENTED |
| [2026-05-09-stream-dedup-followup-spec.md](../../2026-05-09-stream-dedup-followup-spec.md) | IMPLEMENTED |
| [2026-05-09-stream-heading-rule-split-spec.md](../../2026-05-09-stream-heading-rule-split-spec.md) | IMPLEMENTED |
| [2026-05-10-prose-fence-routing-hardening-spec.md](../../2026-05-10-prose-fence-routing-hardening-spec.md) | IMPLEMENTED (2026-05-10) |
| [2026-05-10-stream-cumulative-prefix-dedup-spec.md](../../2026-05-10-stream-cumulative-prefix-dedup-spec.md) | IMPLEMENTED |
| [2026-05-11-intra-section-prose-dup-spec.md](../../2026-05-11-intra-section-prose-dup-spec.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-16-streaming-gaps-ii.md](../../2026-05-13-tui-spec-16-streaming-gaps-ii.md) | IMPLEMENTED |
| [2026-05-14-tui-spec-20-streaming-gaps-iii.md](../../2026-05-14-tui-spec-20-streaming-gaps-iii.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-26-streaming-iv.md](../../2026-05-14-tui-spec-26-streaming-iv.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-15-tui-spec-32-streaming-v.md](../../2026-05-15-tui-spec-32-streaming-v.md) | IMPLEMENTED (2026-05-15) |
| [2026-05-16-output-stream-gate-flush-spec.md](../../2026-05-16-output-stream-gate-flush-spec.md) | DRAFT |
| [2026-05-18-aud2-b-streaming-tools-spec.md](../../2026-05-18-aud2-b-streaming-tools-spec.md) | IMPLEMENTED |
| [project_spec_f_streaming_polish.md](../../project_spec_f_streaming_polish.md) | IMPLEMENTED |
| [reasoning-flow-spec.md](../../reasoning-flow-spec.md) | Draft 2026-04-17 (rev 2 — 8 issues fixed) |
| [reasoning-truncation-spec.md](../../reasoning-truncation-spec.md) | MISSING HEADER |
| [response-flow-chunk-spec.md](../../response-flow-chunk-spec.md) | Implemented |
| [spec_apv_d_reasoning_and_separators.md](../../spec_apv_d_reasoning_and_separators.md) | IMPLEMENTED |
| [spec_apv_f_reasoning_routing.md](../../spec_apv_f_reasoning_routing.md) | IMPLEMENTED |
| [spec_aud3_st_streaming.md](../../spec_aud3_st_streaming.md) | IMPLEMENTED |
| [spec_aud4_st_streaming.md](../../spec_aud4_st_streaming.md) | IMPLEMENTED |
| [spec_aud_a_streaming_inline.md](../../spec_aud_a_streaming_inline.md) | IMPLEMENTED |
| [spec_aud_g_streaming_toolblock.md](../../spec_aud_g_streaming_toolblock.md) | IMPLEMENTED |
| [spec_execute_code_live_stream.md](../../spec_execute_code_live_stream.md) | IMPLEMENTED |
| [spec_inline_media_prose_split.md](../../spec_inline_media_prose_split.md) | IMPLEMENTED |
| [spec_msg_dedup_streaming.md](../../spec_msg_dedup_streaming.md) | IMPLEMENTED |
| [spec_prose_output_polish.md](../../spec_prose_output_polish.md) | IMPLEMENTED |
| [spec_reasoning_hr_resize.md](../../spec_reasoning_hr_resize.md) | IMPLEMENTED |
| [spec_response_flow_exception_hardening.md](../../spec_response_flow_exception_hardening.md) | IMPLEMENTED |
| [spec_rz_media_prose.md](../../spec_rz_media_prose.md) | IMPLEMENTED |
| [spec_se_stream_effects_wire.md](../../spec_se_stream_effects_wire.md) | IMPLEMENTED |
| [spec_str_streaming_hardening.md](../../spec_str_streaming_hardening.md) | IMPLEMENTED |
| [spec_stream_dup_inline_rewrite.md](../../spec_stream_dup_inline_rewrite.md) | IMPLEMENTED |
| [spec_streaming_dup_shrink_resize.md](../../spec_streaming_dup_shrink_resize.md) | IMPLEMENTED |
| [spec_streaming_dup_wide_width.md](../../spec_streaming_dup_wide_width.md) | IMPLEMENTED |
| [spec_streaming_legibility_rhythm.md](../../spec_streaming_legibility_rhythm.md) | IMPLEMENTED |
| [spec_streaming_status_phrasing.md](../../spec_streaming_status_phrasing.md) | IMPLEMENTED |
| [spec_term_8_streaming_callback_registry.md](../../spec_term_8_streaming_callback_registry.md) | IMPLEMENTED |
| [spec_term_stream_safe_redact.md](../../spec_term_stream_safe_redact.md) | IMPLEMENTED |
| [stream-effects-spec.md](../../stream-effects-spec.md) | Implemented |
| [tui-inline-prose-log-spec.md](../../tui-inline-prose-log-spec.md) | Draft (rev 3 — review complete, 0 issues) |
| [tui-response-flow-spec.md](../../tui-response-flow-spec.md) | Draft 2026-04-12 (rev 5) |
| [tui-stream-effects-v2-spec.md](../../tui-stream-effects-v2-spec.md) | Draft v1 |

## Other Textual surfaces and audits

This filename group contains 187 candidates.

| Source file | Source status header |
| --- | --- |
| [2026-04-22-tui-v2-R1-plan-panel-spec.md](../../2026-04-22-tui-v2-R1-plan-panel-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-R2-panes-spec.md](../../2026-04-22-tui-v2-R2-panes-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-R3-overlay-consolidation-spec.md](../../2026-04-22-tui-v2-R3-overlay-consolidation-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-R4-services-refactor-spec.md](../../2026-04-22-tui-v2-R4-services-refactor-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-RX1-feedback-service-spec.md](../../2026-04-22-tui-v2-RX1-feedback-service-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-RX2-io-boundary-spec.md](../../2026-04-22-tui-v2-RX2-io-boundary-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-RX3-css-var-single-source-spec.md](../../2026-04-22-tui-v2-RX3-css-var-single-source-spec.md) | IMPLEMENTED |
| [2026-04-22-tui-v2-RX4-lifecycle-hooks-spec.md](../../2026-04-22-tui-v2-RX4-lifecycle-hooks-spec.md) | IMPLEMENTED |
| [2026-04-23-drawbraille-overlay-split-spec.md](../../2026-04-23-drawbraille-overlay-split-spec.md) | IMPLEMENTED |
| [2026-04-23-input-feedback-completion-spec.md](../../2026-04-23-input-feedback-completion-spec.md) | IMPLEMENTED |
| [2026-04-23-input-mode-safety-spec.md](../../2026-04-23-input-mode-safety-spec.md) | IMPLEMENTED |
| [2026-04-23-interrupt-overlay-hardening-spec.md](../../2026-04-23-interrupt-overlay-hardening-spec.md) | IMPLEMENTED |
| [2026-04-23-tui-v2-R10-header-only-collapse-spec.md](../../2026-04-23-tui-v2-R10-header-only-collapse-spec.md) | IMPLEMENTED |
| [2026-04-24-audit3-completion-accept-spec.md](../../2026-04-24-audit3-completion-accept-spec.md) | IMPLEMENTED |
| [2026-04-24-audit3-input-mode-enum-spec.md](../../2026-04-24-audit3-input-mode-enum-spec.md) | IMPLEMENTED |
| [2026-04-24-audit3-input-quick-wins-spec.md](../../2026-04-24-audit3-input-quick-wins-spec.md) | IMPLEMENTED |
| [2026-04-24-audit4-overlay-hardening-spec.md](../../2026-04-24-audit4-overlay-hardening-spec.md) | IMPLEMENTED |
| [2026-04-24-tui-audit5-screenshot-fixes-spec.md](../../2026-04-24-tui-audit5-screenshot-fixes-spec.md) | DRAFT |
| [2026-04-24-tui-dead-code-cleanup-spec.md](../../2026-04-24-tui-dead-code-cleanup-spec.md) | IMPLEMENTED |
| [2026-04-24-tui-v2-pane-wiring-spec.md](../../2026-04-24-tui-v2-pane-wiring-spec.md) | IMPLEMENTED |
| [2026-04-25-plan-tool-bidirectional-focus-spec.md](../../2026-04-25-plan-tool-bidirectional-focus-spec.md) | DRAFT |
| [2026-04-26-tool-call-narrow-hint-hardening-spec.md](../../2026-04-26-tool-call-narrow-hint-hardening-spec.md) | SUPERSEDED 2026-05-16 — predates concept doc v3.6→v3.7 bump and HERO rule 4 hint changes; references stale audit (`docs/audit_tool_call_system_2026-04-26_round2.md`). Re-spec post-2026-05-30 convergence if `+N more` opacity is still worth fixing. |
| [2026-04-28-focus-nav-spec-h.md](../../2026-04-28-focus-nav-spec-h.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-F-overlays-polish-spec.md](../../2026-04-28-ux-audit-F-overlays-polish-spec.md) | IMPLEMENTED |
| [2026-05-10-browser-tool-header-completeness-spec.md](../../2026-05-10-browser-tool-header-completeness-spec.md) | IMPLEMENTED |
| [2026-05-12-composer-residue-spec.md](../../2026-05-12-composer-residue-spec.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-01-ansi-unify.md](../../2026-05-13-tui-spec-01-ansi-unify.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-02-mcp-name-parser.md](../../2026-05-13-tui-spec-02-mcp-name-parser.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-04-app-shrink.md](../../2026-05-13-tui-spec-04-app-shrink.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-05-thread-state-discipline.md](../../2026-05-13-tui-spec-05-thread-state-discipline.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-06-is-mounted-sweep.md](../../2026-05-13-tui-spec-06-is-mounted-sweep.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-08-flush-state-reset.md](../../2026-05-13-tui-spec-08-flush-state-reset.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-09-microcopy-and-dead-branches.md](../../2026-05-13-tui-spec-09-microcopy-and-dead-branches.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-10-tool-header-mixin-mro.md](../../2026-05-13-tui-spec-10-tool-header-mixin-mro.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-11-modal-arbiter-consistency.md](../../2026-05-13-tui-spec-11-modal-arbiter-consistency.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-13-perf-and-io.md](../../2026-05-13-tui-spec-13-perf-and-io.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-14-architecture-hygiene.md](../../2026-05-13-tui-spec-14-architecture-hygiene.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-15-lifecycle-ii.md](../../2026-05-13-tui-spec-15-lifecycle-ii.md) | IMPLEMENTED |
| [2026-05-13-tui-spec-17-modal-arbiter-assist-ii.md](../../2026-05-13-tui-spec-17-modal-arbiter-assist-ii.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-13-tui-spec-19-io-exc-test-discipline.md](../../2026-05-13-tui-spec-19-io-exc-test-discipline.md) | IMPLEMENTED |
| [2026-05-14-tui-spec-23-composer-overlays-iii.md](../../2026-05-14-tui-spec-23-composer-overlays-iii.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-24-app-services-iii.md](../../2026-05-14-tui-spec-24-app-services-iii.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-25-hygiene-iii.md](../../2026-05-14-tui-spec-25-hygiene-iii.md) | IMPLEMENTED (2026-05-16) |
| [2026-05-14-tui-spec-29-composer-overlays-iv.md](../../2026-05-14-tui-spec-29-composer-overlays-iv.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-30-app-services-iv.md](../../2026-05-14-tui-spec-30-app-services-iv.md) | IMPLEMENTED (2026-05-14) |
| [2026-05-14-tui-spec-31-hygiene-iv.md](../../2026-05-14-tui-spec-31-hygiene-iv.md) | IMPLEMENTED |
| [2026-05-15-tui-spec-35-composer-overlays-v.md](../../2026-05-15-tui-spec-35-composer-overlays-v.md) | IMPLEMENTED |
| [2026-05-15-tui-spec-36-app-services-v.md](../../2026-05-15-tui-spec-36-app-services-v.md) | IMPLEMENTED (2026-05-15) |
| [2026-05-15-tui-spec-37-hygiene-v.md](../../2026-05-15-tui-spec-37-hygiene-v.md) | IMPLEMENTED |
| [2026-05-15-tui-spec-38-v6-cleanup.md](../../2026-05-15-tui-spec-38-v6-cleanup.md) | APPROVED (rev. 6 — closes pass-6 R6.1–R6.2; six review passes converged, 0 HIGH/0 MED remaining) |
| [2026-05-15-tui-spec-39-deferred-gate-widenings.md](../../2026-05-15-tui-spec-39-deferred-gate-widenings.md) | IMPLEMENTED (commits `7227f4793` + `13f5c51a3` + `92a0b6b89`; merged to feat/textual-migration 2026-05-16) |
| [2026-05-16-app-workspace-service-migration-spec.md](../../2026-05-16-app-workspace-service-migration-spec.md) | APPROVED |
| [2026-05-16-composer-rollback-races-spec.md](../../2026-05-16-composer-rollback-races-spec.md) | IMPLEMENTED |
| [2026-05-16-composer-smell-refactors-spec.md](../../2026-05-16-composer-smell-refactors-spec.md) | DRAFT |
| [2026-05-16-misc-med-app-composer-spec.md](../../2026-05-16-misc-med-app-composer-spec.md) | IMPLEMENTED |
| [2026-05-16-misc-med-overlays-spec.md](../../2026-05-16-misc-med-overlays-spec.md) | IMPLEMENTED |
| [2026-05-16-overlays-high-spec.md](../../2026-05-16-overlays-high-spec.md) | IMPLEMENTED |
| [2026-05-16-subagent-display-B-tui-routing-spec.md](../../2026-05-16-subagent-display-B-tui-routing-spec.md) | IMPLEMENTED |
| [2026-05-16-subagent-display-C-tui-nesting-spec.md](../../2026-05-16-subagent-display-C-tui-nesting-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-app-services-cleanup-spec.md](../../2026-05-16-tui-audit-app-services-cleanup-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-composer-polish-spec.md](../../2026-05-16-tui-audit-composer-polish-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-overlay-bindings-spec.md](../../2026-05-16-tui-audit-overlay-bindings-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-audit-spec-set.md](../../2026-05-16-tui-audit-spec-set.md) | MISSING HEADER |
| [2026-05-16-tui-audit-widget-leaks-spec.md](../../2026-05-16-tui-audit-widget-leaks-spec.md) | IMPLEMENTED |
| [2026-05-16-tui-lifecycle-timer-hygiene-spec.md](../../2026-05-16-tui-lifecycle-timer-hygiene-spec.md) | DRAFT |
| [2026-05-17-tui-deep-fix-A-invariant-restore-spec.md](../../2026-05-17-tui-deep-fix-A-invariant-restore-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-B-composer-defects-spec.md](../../2026-05-17-tui-deep-fix-B-composer-defects-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-C-output-mount-spec.md](../../2026-05-17-tui-deep-fix-C-output-mount-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-D-core-lifecycle-spec.md](../../2026-05-17-tui-deep-fix-D-core-lifecycle-spec.md) | IMPLEMENTED |
| [2026-05-17-tui-deep-fix-G-exception-hygiene-spec.md](../../2026-05-17-tui-deep-fix-G-exception-hygiene-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-d-input-composer-spec.md](../../2026-05-18-aud2-d-input-composer-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-e-overlays-spec.md](../../2026-05-18-aud2-e-overlays-spec.md) | IMPLEMENTED |
| [commands-overlay-filter-spec.md](../../commands-overlay-filter-spec.md) | MISSING HEADER |
| [drawille-overlay-spec.md](../../drawille-overlay-spec.md) | Draft |
| [drawille-overlay-v2-spec.md](../../drawille-overlay-v2-spec.md) | Draft 4 |
| [multiline-input-spec.md](../../multiline-input-spec.md) | Ready for implementation |
| [picker-overlay-base-spec.md](../../picker-overlay-base-spec.md) | MISSING HEADER |
| [project_tui_polish_spec.md](../../project_tui_polish_spec.md) | MISSING HEADER |
| [spec-ac-skill-inline-completion.md](../../spec-ac-skill-inline-completion.md) | IMPLEMENTED |
| [spec-cd-h1-h4-composer-dispatch-picker.md](../../spec-cd-h1-h4-composer-dispatch-picker.md) | IMPLEMENTED |
| [spec-cd-h2-h3-composer-assist-mode-sync.md](../../spec-cd-h2-h3-composer-assist-mode-sync.md) | IMPLEMENTED |
| [spec-composer-status-polish-2026-05-01.md](../../spec-composer-status-polish-2026-05-01.md) | IMPLEMENTED |
| [spec-hint-bar-startup-hs1-hs2.md](../../spec-hint-bar-startup-hs1-hs2.md) | IMPLEMENTED |
| [spec-mmp-viewport.md](../../spec-mmp-viewport.md) | IMPLEMENTED |
| [spec-os-h4-scroll-state-jumped.md](../../spec-os-h4-scroll-state-jumped.md) | IMPLEMENTED |
| [spec-workspace-autopop.md](../../spec-workspace-autopop.md) | IMPLEMENTED |
| [spec-workspace-stat-autopop.md](../../spec-workspace-stat-autopop.md) | DRAFT |
| [spec-workspace-stat.md](../../spec-workspace-stat.md) | IMPLEMENTED |
| [spec_ac_desc_completion_preview.md](../../spec_ac_desc_completion_preview.md) | IMPLEMENTED |
| [spec_approval_overlay_mask.md](../../spec_approval_overlay_mask.md) | IMPLEMENTED |
| [spec_apv_open_proposed_hint.md](../../spec_apv_open_proposed_hint.md) | IMPLEMENTED |
| [spec_ass_composer_assist_consolidation.md](../../spec_ass_composer_assist_consolidation.md) | IMPLEMENTED |
| [spec_aud3_ic_composer.md](../../spec_aud3_ic_composer.md) | IMPLEMENTED |
| [spec_aud3_ow_overlays.md](../../spec_aud3_ow_overlays.md) | IMPLEMENTED |
| [spec_aud4_ic1_composer_high_med.md](../../spec_aud4_ic1_composer_high_med.md) | IMPLEMENTED |
| [spec_aud4_ic2_composer_low.md](../../spec_aud4_ic2_composer_low.md) | IMPLEMENTED |
| [spec_aud4_ow_overlays.md](../../spec_aud4_ow_overlays.md) | IMPLEMENTED |
| [spec_aud_b_input_composer.md](../../spec_aud_b_input_composer.md) | IMPLEMENTED |
| [spec_aud_i_input_overlay.md](../../spec_aud_i_input_overlay.md) | IMPLEMENTED |
| [spec_clipboard_copy_paste.md](../../spec_clipboard_copy_paste.md) | IMPLEMENTED |
| [spec_composer_single_hint_row.md](../../spec_composer_single_hint_row.md) | IMPLEMENTED |
| [spec_da_e_overlay_lifecycle.md](../../spec_da_e_overlay_lifecycle.md) | IMPLEMENTED |
| [spec_da_f_composer_input.md](../../spec_da_f_composer_input.md) | IMPLEMENTED |
| [spec_eh_c_overlays.md](../../spec_eh_c_overlays.md) | IMPLEMENTED |
| [spec_fg_input_focus_guard.md](../../spec_fg_input_focus_guard.md) | IMPLEMENTED |
| [spec_gut_a_focus_redundant_signal.md](../../spec_gut_a_focus_redundant_signal.md) | IMPLEMENTED |
| [spec_gut_d_browse_pip_rail.md](../../spec_gut_d_browse_pip_rail.md) | IMPLEMENTED |
| [spec_hb1_hint_channel_discipline.md](../../spec_hb1_hint_channel_discipline.md) | IMPLEMENTED |
| [spec_mod_legacy_overlay_migration.md](../../spec_mod_legacy_overlay_migration.md) | IMPLEMENTED |
| [spec_rz_overlays.md](../../spec_rz_overlays.md) | IMPLEMENTED |
| [spec_scroll_chip.md](../../spec_scroll_chip.md) | IMPLEMENTED |
| [spec_session_overlay_polish.md](../../spec_session_overlay_polish.md) | IMPLEMENTED |
| [spec_subc_desc_completion_preview.md](../../spec_subc_desc_completion_preview.md) | IMPLEMENTED |
| [spec_term_live_completion_fallback.md](../../spec_term_live_completion_fallback.md) | IMPLEMENTED |
| [spec_tui_async_delegate_helper.md](../../spec_tui_async_delegate_helper.md) | APPROVED |
| [spec_tui_wire_13b_gquota.md](../../spec_tui_wire_13b_gquota.md) | IMPLEMENTED |
| [spec_tui_wire_1a_status_info_slashes.md](../../spec_tui_wire_1a_status_info_slashes.md) | IMPLEMENTED |
| [spec_tui_wire_1b_action_slashes.md](../../spec_tui_wire_1b_action_slashes.md) | IMPLEMENTED |
| [spec_tui_wire_1c_agentic_slashes.md](../../spec_tui_wire_1c_agentic_slashes.md) | IMPLEMENTED |
| [spec_tui_wire_5_kanban_overlay.md](../../spec_tui_wire_5_kanban_overlay.md) | IMPLEMENTED |
| [spec_tui_wire_6_curator_overlay.md](../../spec_tui_wire_6_curator_overlay.md) | IMPLEMENTED |
| [spec_tui_wire_cron_overlay.md](../../spec_tui_wire_cron_overlay.md) | IMPLEMENTED |
| [spec_tui_wire_help_keymap_reconcile.md](../../spec_tui_wire_help_keymap_reconcile.md) | IMPLEMENTED |
| [spec_tui_wire_mcp_picker_overlay.md](../../spec_tui_wire_mcp_picker_overlay.md) | IMPLEMENTED |
| [spec_tui_wire_paste_preview_and_error_detail.md](../../spec_tui_wire_paste_preview_and_error_detail.md) | IMPLEMENTED |
| [spec_tui_wire_plan_panel_mutations.md](../../spec_tui_wire_plan_panel_mutations.md) | IMPLEMENTED |
| [spec_tui_wire_settings_plugins_effects.md](../../spec_tui_wire_settings_plugins_effects.md) | IMPLEMENTED |
| [spec_tui_wire_skills_slash_entry.md](../../spec_tui_wire_skills_slash_entry.md) | IMPLEMENTED |
| [spec_tui_wire_unknown_slash_ux.md](../../spec_tui_wire_unknown_slash_ux.md) | IMPLEMENTED |
| [spec_viewport_fill_diag.md](../../spec_viewport_fill_diag.md) | IMPLEMENTED |
| [tui-audit-perf-fixes-spec.md](../../tui-audit-perf-fixes-spec.md) | IMPLEMENTED |
| [tui-audit-ux-polish-spec.md](../../tui-audit-ux-polish-spec.md) | IMPLEMENTED |
| [tui-autocomplete-engine-spec.md](../../tui-autocomplete-engine-spec.md) | Implemented 2026-04-11 — 280 tests passing, all 6 phases complete |
| [tui-browse-mode-markers-spec.md](../../tui-browse-mode-markers-spec.md) | APPROVED v3 |
| [tui-browse-mode-nav-markers-spec.md](../../tui-browse-mode-nav-markers-spec.md) | Implemented |
| [tui-citations-sourcesbar-spec.md](../../tui-citations-sourcesbar-spec.md) | Draft v2 (reviewed, 8 issues fixed) |
| [tui-clipboard-selection-spec.md](../../tui-clipboard-selection-spec.md) | MISSING HEADER |
| [tui-config-picker-overlays-spec.md](../../tui-config-picker-overlays-spec.md) | MISSING HEADER |
| [tui-crush-easy-wins-spec.md](../../tui-crush-easy-wins-spec.md) | MISSING HEADER |
| [tui-custom-emoji-spec.md](../../tui-custom-emoji-spec.md) | Draft v2 (reviewed) |
| [tui-drag-drop-file-link-upload-spec.md](../../tui-drag-drop-file-link-upload-spec.md) | MISSING HEADER |
| [tui-footnotes-citations-spec.md](../../tui-footnotes-citations-spec.md) | Spec v2 |
| [tui-history-search-spec.md](../../tui-history-search-spec.md) | IMPLEMENTED 2026-04-11 |
| [tui-history-session-ux-spec.md](../../tui-history-session-ux-spec.md) | Draft 2 — 2026-04-20 |
| [tui-inline-media-spec.md](../../tui-inline-media-spec.md) | Draft 7 — 2026-04-19 |
| [tui-input-completion-ux-spec.md](../../tui-input-completion-ux-spec.md) | MISSING HEADER |
| [tui-integration-tests-spec.md](../../tui-integration-tests-spec.md) | Implemented 2026-04-12 |
| [tui-interrupt-abort-cancel-spec.md](../../tui-interrupt-abort-cancel-spec.md) | MISSING HEADER |
| [tui-math-charts-spec.md](../../tui-math-charts-spec.md) | Approved |
| [tui-media-extensions-spec.md](../../tui-media-extensions-spec.md) | Spec v3 |
| [tui-mixin-cleanup-spec.md](../../tui-mixin-cleanup-spec.md) | MISSING HEADER |
| [tui-mouse-ux-f1-spec.md](../../tui-mouse-ux-f1-spec.md) | MISSING HEADER |
| [tui-mouse-ux-spec.md](../../tui-mouse-ux-spec.md) | MISSING HEADER |
| [tui-multi-thinking-blocks-spec.md](../../tui-multi-thinking-blocks-spec.md) | MISSING HEADER |
| [tui-omission-controls-spec.md](../../tui-omission-controls-spec.md) | Draft v2 |
| [tui-osc52-capability-detection-spec.md](../../tui-osc52-capability-detection-spec.md) | IMPLEMENTED 2026-04-11 |
| [tui-p1-gap-closure-spec.md](../../tui-p1-gap-closure-spec.md) | Draft 2026-04-12 |
| [tui-p2-tests-spec.md](../../tui-p2-tests-spec.md) | Draft |
| [tui-parallel-sessions-spec.md](../../tui-parallel-sessions-spec.md) | Draft 3 (reviewed) |
| [tui-perf-theme-spec.md](../../tui-perf-theme-spec.md) | Implemented 2026-04-11 |
| [tui-polish-spec.md](../../tui-polish-spec.md) | IMPLEMENTED |
| [tui-queue-btw-fix-spec.md](../../tui-queue-btw-fix-spec.md) | MISSING HEADER |
| [tui-resize-spec.md](../../tui-resize-spec.md) | Draft 3 — 2026-04-20 |
| [tui-sdf-crossfade-spec.md](../../tui-sdf-crossfade-spec.md) | Draft 1 — 2026-04-19 |
| [tui-slash-command-overhaul-spec.md](../../tui-slash-command-overhaul-spec.md) | MISSING HEADER |
| [tui-syntax-hot-reload-spec.md](../../tui-syntax-hot-reload-spec.md) | MISSING HEADER |
| [tui-tool-call-ux-audit-spec.md](../../tui-tool-call-ux-audit-spec.md) | MISSING HEADER |
| [tui-tool-ux-audit-pass5-spec.md](../../tui-tool-ux-audit-pass5-spec.md) | MISSING HEADER |
| [tui-tool-ux-audit-pass7-spec.md](../../tui-tool-ux-audit-pass7-spec.md) | MISSING HEADER |
| [tui-tool-ux-audit-pass8-spec.md](../../tui-tool-ux-audit-pass8-spec.md) | MISSING HEADER |
| [tui-tool-ux-pass2-spec.md](../../tui-tool-ux-pass2-spec.md) | MISSING HEADER |
| [tui-tool-ux-pass3-impl-spec.md](../../tui-tool-ux-pass3-impl-spec.md) | Draft v1 — spec verified correct, ready to implement |
| [tui-tool-ux-pass3-spec.md](../../tui-tool-ux-pass3-spec.md) | Draft v1 |
| [tui-toolblock-click-toggle-spec.md](../../tui-toolblock-click-toggle-spec.md) | IMPLEMENTED 2026-04-11 |
| [tui-turn-undo-retry-spec.md](../../tui-turn-undo-retry-spec.md) | IMPLEMENTED 2026-04-11 |
| [tui-unified-tool-display-spec.md](../../tui-unified-tool-display-spec.md) | Draft |
| [tui-ux-audit-full-spec.md](../../tui-ux-audit-full-spec.md) | MISSING HEADER |
| [tui-ux-audit-full2-spec.md](../../tui-ux-audit-full2-spec.md) | MISSING HEADER |
| [tui-ux-audit-pass5-spec.md](../../tui-ux-audit-pass5-spec.md) | MISSING HEADER |
| [tui-ux-audit-pass6-spec.md](../../tui-ux-audit-pass6-spec.md) | MISSING HEADER |
| [tui-ux-audit-pass9-spec.md](../../tui-ux-audit-pass9-spec.md) | MISSING HEADER |
| [tui-ux-audit-spec.md](../../tui-ux-audit-spec.md) | Pending implementation. |
| [tui-ux-deficiency-fix-spec.md](../../tui-ux-deficiency-fix-spec.md) | Draft v3 — pending review |
| [tui-ux-gap-spec.md](../../tui-ux-gap-spec.md) | Draft — 2026-04-11 |
| [tui_audit_2026-05-02_spec_index.md](../../tui_audit_2026-05-02_spec_index.md) | MISSING HEADER |
| [usage-overlay-chart-spec.md](../../usage-overlay-chart-spec.md) | Reviewed ✓ |
| [workspace-overlay-spec.md](../../workspace-overlay-spec.md) | Draft 3 — 2026-04-18 |

## Other specs and unclassified candidates

This filename group contains 238 candidates.

| Source file | Source status header |
| --- | --- |
| [2026-04-05-terminal-output-interceptor-eval-expansion-spec.md](../../2026-04-05-terminal-output-interceptor-eval-expansion-spec.md) | Draft |
| [2026-04-22-bash-passthrough-spec.md](../../2026-04-22-bash-passthrough-spec.md) | MISSING HEADER |
| [2026-04-22-r7-session-strip-spec.md](../../2026-04-22-r7-session-strip-spec.md) | Approved |
| [2026-04-22-tool-ux-audit-pass10-spec.md](../../2026-04-22-tool-ux-audit-pass10-spec.md) | IMPLEMENTED |
| [2026-04-22-tool-ux-audit-pass6-spec.md](../../2026-04-22-tool-ux-audit-pass6-spec.md) | Approved |
| [2026-04-23-bar-snr-p0-spec.md](../../2026-04-23-bar-snr-p0-spec.md) | IMPLEMENTED |
| [2026-04-23-bar-snr-p1p2-spec.md](../../2026-04-23-bar-snr-p1p2-spec.md) | IMPLEMENTED |
| [2026-04-23-error-recoverability-spec.md](../../2026-04-23-error-recoverability-spec.md) | IMPLEMENTED |
| [2026-04-23-header-signal-hardening-spec.md](../../2026-04-23-header-signal-hardening-spec.md) | IMPLEMENTED |
| [2026-04-23-omissionbar-childpanel-spec.md](../../2026-04-23-omissionbar-childpanel-spec.md) | IMPLEMENTED |
| [2026-04-23-plan-panel-p0-fixes-spec.md](../../2026-04-23-plan-panel-p0-fixes-spec.md) | IMPLEMENTED |
| [2026-04-23-plan-panel-p1-polish-spec.md](../../2026-04-23-plan-panel-p1-polish-spec.md) | IMPLEMENTED |
| [2026-04-24-app-forwarder-removal-spec.md](../../2026-04-24-app-forwarder-removal-spec.md) | IMPLEMENTED |
| [2026-04-24-audit1-error-prominence-spec.md](../../2026-04-24-audit1-error-prominence-spec.md) | IMPLEMENTED |
| [2026-04-24-audit1-phase-legibility-spec.md](../../2026-04-24-audit1-phase-legibility-spec.md) | IMPLEMENTED |
| [2026-04-24-audit1-quick-wins-spec.md](../../2026-04-24-audit1-quick-wins-spec.md) | IMPLEMENTED |
| [2026-04-24-audit2-b2-spec.md](../../2026-04-24-audit2-b2-spec.md) | IMPLEMENTED |
| [2026-04-24-audit2-discovery-affordances-spec.md](../../2026-04-24-audit2-discovery-affordances-spec.md) | IMPLEMENTED |
| [2026-04-24-audit2-quick-wins-spec.md](../../2026-04-24-audit2-quick-wins-spec.md) | IMPLEMENTED |
| [2026-04-24-audit2-structural-spec.md](../../2026-04-24-audit2-structural-spec.md) | IMPLEMENTED |
| [2026-04-24-audit3-draft-unification-spec.md](../../2026-04-24-audit3-draft-unification-spec.md) | IMPLEMENTED |
| [2026-04-24-audit4-quick-wins-spec.md](../../2026-04-24-audit4-quick-wins-spec.md) | IMPLEMENTED |
| [2026-04-24-error-logging-sweep-spec.md](../../2026-04-24-error-logging-sweep-spec.md) | IMPLEMENTED |
| [2026-04-24-legacy-cleanup-spec.md](../../2026-04-24-legacy-cleanup-spec.md) | PARTIALLY IMPLEMENTED - BLOCKERS PRESENT |
| [2026-04-24-session-manager-hardening-spec.md](../../2026-04-24-session-manager-hardening-spec.md) | IMPLEMENTED |
| [2026-04-24-spec-a-header-tail-consolidation.md](../../2026-04-24-spec-a-header-tail-consolidation.md) | IMPLEMENTED |
| [2026-04-24-tool-body-compose-spec.md](../../2026-04-24-tool-body-compose-spec.md) | IMPLEMENTED |
| [2026-04-24-tool-call-state-machine-spec.md](../../2026-04-24-tool-call-state-machine-spec.md) | IMPLEMENTED |
| [2026-04-24-tool-pipeline-quick-wins-spec.md](../../2026-04-24-tool-pipeline-quick-wins-spec.md) | IMPLEMENTED |
| [2026-04-25-axis-bus-view-state-spec.md](../../2026-04-25-axis-bus-view-state-spec.md) | IMPLEMENTED |
| [2026-04-25-color-role-reassignment-spec.md](../../2026-04-25-color-role-reassignment-spec.md) | DRAFT |
| [2026-04-25-header-tail-separator-polish-spec.md](../../2026-04-25-header-tail-separator-polish-spec.md) | DRAFT |
| [2026-04-25-logging-sweep-services-spec.md](../../2026-04-25-logging-sweep-services-spec.md) | IMPLEMENTED |
| [2026-04-25-mech-sweep-A-exceptions-spec.md](../../2026-04-25-mech-sweep-A-exceptions-spec.md) | IMPLEMENTED 2026-04-25 |
| [2026-04-25-mech-sweep-B-dead-code-spec.md](../../2026-04-25-mech-sweep-B-dead-code-spec.md) | IMPLEMENTED 2026-04-25 |
| [2026-04-25-mech-sweep-C-perf-spec.md](../../2026-04-25-mech-sweep-C-perf-spec.md) | IMPLEMENTED 2026-04-25 |
| [2026-04-25-mech-sweep-E-threading-spec.md](../../2026-04-25-mech-sweep-E-threading-spec.md) | IMPLEMENTED 2026-04-25 |
| [2026-04-25-perf-instrumentation-gaps-spec.md](../../2026-04-25-perf-instrumentation-gaps-spec.md) | IMPLEMENTED 2026-04-25; commit c3aa848e9; branch feat/perf-instrumentation-gaps |
| [2026-04-25-r3-vocab-spec.md](../../2026-04-25-r3-vocab-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-call-lifecycle-regression-spec.md](../../2026-04-25-tool-call-lifecycle-regression-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-call-state-machine-hardening-spec.md](../../2026-04-25-tool-call-state-machine-hardening-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-call-system-audit-followup-spec.md](../../2026-04-25-tool-call-system-audit-followup-spec.md) | IMPLEMENTED |
| [2026-04-25-tool-call-system-audit-round3-axis-spec.md](../../2026-04-25-tool-call-system-audit-round3-axis-spec.md) | IMPLEMENTED |
| [2026-04-26-r3-low-deferred-spec.md](../../2026-04-26-r3-low-deferred-spec.md) | IMPLEMENTED |
| [2026-04-26-tool-call-cleanup-spec.md](../../2026-04-26-tool-call-cleanup-spec.md) | IMPLEMENTED |
| [2026-04-28-audit-followup-spec.md](../../2026-04-28-audit-followup-spec.md) | IMPLEMENTED |
| [2026-04-28-feedback-service-audit-spec.md](../../2026-04-28-feedback-service-audit-spec.md) | IMPLEMENTED |
| [2026-04-28-flash-callsite-audit-FH-spec.md](../../2026-04-28-flash-callsite-audit-FH-spec.md) | DRAFT |
| [2026-04-28-h1-h2-fix-spec.md](../../2026-04-28-h1-h2-fix-spec.md) | IMPLEMENTED |
| [2026-04-28-r2h1-thinking-color-fix-spec.md](../../2026-04-28-r2h1-thinking-color-fix-spec.md) | IMPLEMENTED |
| [2026-04-28-r3-fix-spec.md](../../2026-04-28-r3-fix-spec.md) | IMPLEMENTED |
| [2026-04-28-r5-tm1-thinking-repr-leak-spec.md](../../2026-04-28-r5-tm1-thinking-repr-leak-spec.md) | IMPLEMENTED |
| [2026-04-28-r7-tl1-tte-loop-closed-spec.md](../../2026-04-28-r7-tl1-tte-loop-closed-spec.md) | IMPLEMENTED |
| [2026-04-28-tmux-audit-driver-spec.md](../../2026-04-28-tmux-audit-driver-spec.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-C-affordance-discoverability-spec.md](../../2026-04-28-ux-audit-C-affordance-discoverability-spec.md) | IMPLEMENTED |
| [2026-04-28-ux-audit-E-error-edge-states-spec.md](../../2026-04-28-ux-audit-E-error-edge-states-spec.md) | IMPLEMENTED |
| [2026-05-09-bash-toolblock-header-completeness-spec.md](../../2026-05-09-bash-toolblock-header-completeness-spec.md) | IMPLEMENTED |
| [2026-05-09-liveness-signal-single-source-spec.md](../../2026-05-09-liveness-signal-single-source-spec.md) | IMPLEMENTED |
| [2026-05-09-markdown-typography-and-code-phase-spec.md](../../2026-05-09-markdown-typography-and-code-phase-spec.md) | IMPLEMENTED |
| [2026-05-09-thinking-widget-emoji-wrap-spec.md](../../2026-05-09-thinking-widget-emoji-wrap-spec.md) | IMPLEMENTED |
| [2026-05-10-esf-missed-branches-spec.md](../../2026-05-10-esf-missed-branches-spec.md) | IMPLEMENTED |
| [2026-05-10-section-rule-wrap-and-spacing-spec.md](../../2026-05-10-section-rule-wrap-and-spacing-spec.md) | IMPLEMENTED |
| [2026-05-11-aff1-affordance-gating-spec.md](../../2026-05-11-aff1-affordance-gating-spec.md) | IMPLEMENTED |
| [2026-05-11-cross-section-dup-prefix-tolerance-spec.md](../../2026-05-11-cross-section-dup-prefix-tolerance-spec.md) | IMPLEMENTED |
| [2026-05-11-csdp2-trailing-emoji-dedup-spec.md](../../2026-05-11-csdp2-trailing-emoji-dedup-spec.md) | IMPLEMENTED |
| [2026-05-11-mcl1-microcopy-leak-spec.md](../../2026-05-11-mcl1-microcopy-leak-spec.md) | IMPLEMENTED |
| [2026-05-11-shortcode-line-boundary-spec.md](../../2026-05-11-shortcode-line-boundary-spec.md) | IMPLEMENTED |
| [2026-05-11-stall-coalesce-spec.md](../../2026-05-11-stall-coalesce-spec.md) | IMPLEMENTED |
| [2026-05-11-stall-escalation-spec.md](../../2026-05-11-stall-escalation-spec.md) | IMPLEMENTED |
| [2026-05-11-tfb1-tool-fallback-body-spec.md](../../2026-05-11-tfb1-tool-fallback-body-spec.md) | IMPLEMENTED |
| [2026-05-11-tool-hallucination-affordance-spec.md](../../2026-05-11-tool-hallucination-affordance-spec.md) | IMPLEMENTED |
| [2026-05-12-app-startup-thread-spec.md](../../2026-05-12-app-startup-thread-spec.md) | IMPLEMENTED |
| [2026-05-12-exception-coverage-spec.md](../../2026-05-12-exception-coverage-spec.md) | IMPLEMENTED (2026-05-13) |
| [2026-05-12-jeu-1-json-escape-unwrap-spec.md](../../2026-05-12-jeu-1-json-escape-unwrap-spec.md) | IMPLEMENTED |
| [2026-05-12-lifecycle-timers-spec.md](../../2026-05-12-lifecycle-timers-spec.md) | IMPLEMENTED |
| [2026-05-12-mnav-1-mcp-navigate-suffix-match-spec.md](../../2026-05-12-mnav-1-mcp-navigate-suffix-match-spec.md) | IMPLEMENTED (2026-05-12) |
| [2026-05-12-output-panel-spec-reconcile-spec.md](../../2026-05-12-output-panel-spec-reconcile-spec.md) | IMPLEMENTED |
| [2026-05-12-preview-worker-eh-spec.md](../../2026-05-12-preview-worker-eh-spec.md) | IMPLEMENTED |
| [2026-05-12-stall-perception-budget-spec.md](../../2026-05-12-stall-perception-budget-spec.md) | IMPLEMENTED |
| [2026-05-12-swf-1-result-key-suppression-spec.md](../../2026-05-12-swf-1-result-key-suppression-spec.md) | IMPLEMENTED |
| [2026-05-12-urlr-1-snapshot-url-highlight-scope-spec.md](../../2026-05-12-urlr-1-snapshot-url-highlight-scope-spec.md) | IMPLEMENTED |
| [2026-05-16-exception-discipline-pass-spec.md](../../2026-05-16-exception-discipline-pass-spec.md) | IMPLEMENTED |
| [2026-05-16-misc-med-spec.md](../../2026-05-16-misc-med-spec.md) | IMPLEMENTED — all 4 sub-specs closed (skin 761fbb428, widgets dcc40e7d0, overlays 05b927818, app-composer 0213591a1) |
| [2026-05-16-misc-med-widgets-spec.md](../../2026-05-16-misc-med-widgets-spec.md) | IMPLEMENTED |
| [2026-05-16-osc-writer-svc3-8-enforcement-spec.md](../../2026-05-16-osc-writer-svc3-8-enforcement-spec.md) | IMPLEMENTED |
| [2026-05-16-plan-panel-chokepoint-spec.md](../../2026-05-16-plan-panel-chokepoint-spec.md) | IMPLEMENTED |
| [2026-05-16-services-logging-bash-worker-spec.md](../../2026-05-16-services-logging-bash-worker-spec.md) | DRAFT |
| [2026-05-16-subagent-display-A-event-vocabulary-spec.md](../../2026-05-16-subagent-display-A-event-vocabulary-spec.md) | IMPLEMENTED |
| [2026-05-16-widgets-high-spec.md](../../2026-05-16-widgets-high-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-a-app-lifecycle-spec.md](../../2026-05-18-aud2-a-app-lifecycle-spec.md) | IMPLEMENTED |
| [2026-05-18-aud2-h-services-misc-spec.md](../../2026-05-18-aud2-h-services-misc-spec.md) | IMPLEMENTED |
| [2026-05-18-aud7-arg-args-row-restate-spec.md](../../2026-05-18-aud7-arg-args-row-restate-spec.md) | IMPLEMENTED |
| [2026-05-18-aud7-md-markdown-typography-spec.md](../../2026-05-18-aud7-md-markdown-typography-spec.md) | IMPLEMENTED |
| [2026-10-06-custom-provider-request-params-spec.md](../../2026-10-06-custom-provider-request-params-spec.md) | IMPLEMENTED |
| [2026-10-06-custom-provider-thinking-controls-spec.md](../../2026-10-06-custom-provider-thinking-controls-spec.md) | DRAFT |
| [SPEC-KM-REFRESH.md](../../SPEC-KM-REFRESH.md) | IMPLEMENTED |
| [SPEC-STARTUP-OPT-1-PARALLEL-TTE.md](../../SPEC-STARTUP-OPT-1-PARALLEL-TTE.md) | IMPLEMENTED |
| [SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER.md](../../SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER.md) | IMPLEMENTED |
| [SPEC-TTE-POST-FADE.md](../../SPEC-TTE-POST-FADE.md) | IMPLEMENTED |
| [SPEC-TTE-SETTLE-DIRECTION.md](../../SPEC-TTE-SETTLE-DIRECTION.md) | IMPLEMENTED |
| [aud6-arg-preview-redundancy-spec.md](../../aud6-arg-preview-redundancy-spec.md) | IMPLEMENTED |
| [aud8-md-spec.md](../../aud8-md-spec.md) | IMPLEMENTED |
| [aud8-skl-spec.md](../../aud8-skl-spec.md) | IMPLEMENTED |
| [aud8-snp-spec.md](../../aud8-snp-spec.md) | IMPLEMENTED |
| [boid-spatial-grid-spec.md](../../boid-spatial-grid-spec.md) | MISSING HEADER |
| [config-panel-fix-spec.md](../../config-panel-fix-spec.md) | IMPLEMENTED |
| [deferred-items-from-specs.md](../../deferred-items-from-specs.md) | MISSING HEADER |
| [execute-code-block-spec.md](../../execute-code-block-spec.md) | Implemented |
| [feedback_hermesapp_css_varspec_crash.md](../../feedback_hermesapp_css_varspec_crash.md) | MISSING HEADER |
| [feedback_spec_format.md](../../feedback_spec_format.md) | MISSING HEADER |
| [feedback_spec_location_hermes.md](../../feedback_spec_location_hermes.md) | MISSING HEADER |
| [fix-double-system-message-spec.md](../../fix-double-system-message-spec.md) | Draft |
| [fix-system-prompt-mutation-spec.md](../../fix-system-prompt-mutation-spec.md) | Verified against source — ready to implement |
| [fix-tool-result-role-spec.md](../../fix-tool-result-role-spec.md) | Draft |
| [history-search-fix-spec.md](../../history-search-fix-spec.md) | MISSING HEADER |
| [m2-compact-layout-spec.md](../../m2-compact-layout-spec.md) | SPEC — not started |
| [m3-write-approval-diff-spec.md](../../m3-write-approval-diff-spec.md) | SPEC — not started |
| [m4-per-tool-spinner-identity-spec.md](../../m4-per-tool-spinner-identity-spec.md) | MISSING HEADER |
| [nested-tool-tree-spec.md](../../nested-tool-tree-spec.md) | MISSING HEADER |
| [project_drawbraille_split_spec.md](../../project_drawbraille_split_spec.md) | MISSING HEADER |
| [project_output_pane_spec.md](../../project_output_pane_spec.md) | MISSING HEADER |
| [project_spec0_except_tuple_cleanup.md](../../project_spec0_except_tuple_cleanup.md) | IMPLEMENTED |
| [project_spec_b_mount_order_axis_race.md](../../project_spec_b_mount_order_axis_race.md) | IMPLEMENTED |
| [project_spec_e_buffer_caps_perf.md](../../project_spec_e_buffer_caps_perf.md) | IMPLEMENTED |
| [project_tool_pipeline_spec_a.md](../../project_tool_pipeline_spec_a.md) | IMPLEMENTED |
| [schedule-fast-commands-spec.md](../../schedule-fast-commands-spec.md) | Draft |
| [sdf-morph-engine-spec.md](../../sdf-morph-engine-spec.md) | Draft 2 — 2026-04-18 |
| [skill-dollar-prefix-spec.md](../../skill-dollar-prefix-spec.md) | MISSING HEADER |
| [spec-chip-legend-f1.md](../../spec-chip-legend-f1.md) | IMPLEMENTED |
| [spec-cp-channels.md](../../spec-cp-channels.md) | DRAFT |
| [spec-cp-feedback.md](../../spec-cp-feedback.md) | IMPLEMENTED |
| [spec-cwd-statusbar.md](../../spec-cwd-statusbar.md) | IMPLEMENTED |
| [spec-dd-policy.md](../../spec-dd-policy.md) | IMPLEMENTED |
| [spec-ib-interactive.md](../../spec-ib-interactive.md) | IMPLEMENTED |
| [spec-ib-visibility.md](../../spec-ib-visibility.md) | IMPLEMENTED |
| [spec-iib-a11y.md](../../spec-iib-a11y.md) | DRAFT |
| [spec-iib-lifecycle.md](../../spec-iib-lifecycle.md) | IMPLEMENTED |
| [spec-kb-layout-parity.md](../../spec-kb-layout-parity.md) | IMPLEMENTED (2026-05-09) |
| [spec-kb-user-config.md](../../spec-kb-user-config.md) | DRAFT |
| [spec-lp-col-canonical-body-indent.md](../../spec-lp-col-canonical-body-indent.md) | IMPLEMENTED |
| [spec-lp-gutter-philosophy.md](../../spec-lp-gutter-philosophy.md) | IMPLEMENTED |
| [spec-lp-rhythm-vertical-margins.md](../../spec-lp-rhythm-vertical-margins.md) | IMPLEMENTED |
| [spec-med-residual-sweep.md](../../spec-med-residual-sweep.md) | IMPLEMENTED |
| [spec-mmp-lifecycle.md](../../spec-mmp-lifecycle.md) | IMPLEMENTED |
| [spec-os-h1-h2-h3-output-pane.md](../../spec-os-h1-h2-h3-output-pane.md) | IMPLEMENTED |
| [spec-ov-h1-h3-modal-arbiter.md](../../spec-ov-h1-h3-modal-arbiter.md) | IMPLEMENTED |
| [spec-ps-nonblocking.md](../../spec-ps-nonblocking.md) | IMPLEMENTED |
| [spec-ps-unify.md](../../spec-ps-unify.md) | IMPLEMENTED |
| [spec-skill-picker-descriptions.md](../../spec-skill-picker-descriptions.md) | IMPLEMENTED |
| [spec-svcaud-h1-h7-app-swallow-sweep.md](../../spec-svcaud-h1-h7-app-swallow-sweep.md) | IMPLEMENTED |
| [spec-tb-h1-toolgroup-state-err-sticky.md](../../spec-tb-h1-toolgroup-state-err-sticky.md) | IMPLEMENTED |
| [spec-tb-h2-view-state-history-index.md](../../spec-tb-h2-view-state-history-index.md) | IMPLEMENTED |
| [spec-tb-h3-h4-pressure-thresholds.md](../../spec-tb-h3-h4-pressure-thresholds.md) | IMPLEMENTED |
| [spec-template.md](../../spec-template.md) | DRAFT |
| [spec-x-consolidate.md](../../spec-x-consolidate.md) | IMPLEMENTED |
| [spec_apv_b_approval_fail_closed.md](../../spec_apv_b_approval_fail_closed.md) | IMPLEMENTED |
| [spec_apv_denied_marker.md](../../spec_apv_denied_marker.md) | IMPLEMENTED |
| [spec_apv_f_pilot_integration.md](../../spec_apv_f_pilot_integration.md) | IMPLEMENTED |
| [spec_aud3_al_app_lifecycle.md](../../spec_aud3_al_app_lifecycle.md) | IMPLEMENTED |
| [spec_aud4_al_app_lifecycle.md](../../spec_aud4_al_app_lifecycle.md) | IMPLEMENTED |
| [spec_aud4_sv_services.md](../../spec_aud4_sv_services.md) | IMPLEMENTED |
| [spec_aud_c_core_app_services.md](../../spec_aud_c_core_app_services.md) | IMPLEMENTED |
| [spec_aud_e_theme_registry.md](../../spec_aud_e_theme_registry.md) | IMPLEMENTED |
| [spec_aud_f_hygiene_coverage.md](../../spec_aud_f_hygiene_coverage.md) | IMPLEMENTED |
| [spec_aud_h_services_resource.md](../../spec_aud_h_services_resource.md) | IMPLEMENTED |
| [spec_aud_k_low_code.md](../../spec_aud_k_low_code.md) | APPROVED |
| [spec_aud_l_low_doc.md](../../spec_aud_l_low_doc.md) | IMPLEMENTED |
| [spec_axis_bus_sweep_v2.md](../../spec_axis_bus_sweep_v2.md) | IMPLEMENTED |
| [spec_br_nav_title_size.md](../../spec_br_nav_title_size.md) | IMPLEMENTED |
| [spec_chip_label_normalization.md](../../spec_chip_label_normalization.md) | IMPLEMENTED |
| [spec_committed_hr_resize.md](../../spec_committed_hr_resize.md) | IMPLEMENTED |
| [spec_crl_clear_contract.md](../../spec_crl_clear_contract.md) | IMPLEMENTED |
| [spec_da_a_thread_safety.md](../../spec_da_a_thread_safety.md) | IMPLEMENTED |
| [spec_da_b_error_taxonomy.md](../../spec_da_b_error_taxonomy.md) | IMPLEMENTED |
| [spec_da_g_widget_init_hygiene.md](../../spec_da_g_widget_init_hygiene.md) | IMPLEMENTED |
| [spec_da_h_exception_justification_quality.md](../../spec_da_h_exception_justification_quality.md) | IMPLEMENTED |
| [spec_da_i_unbounded_growth.md](../../spec_da_i_unbounded_growth.md) | IMPLEMENTED |
| [spec_da_j_dead_code_registry_drift.md](../../spec_da_j_dead_code_registry_drift.md) | IMPLEMENTED |
| [spec_decision_threading.md](../../spec_decision_threading.md) | IMPLEMENTED |
| [spec_denial_retry_policy.md](../../spec_denial_retry_policy.md) | IMPLEMENTED |
| [spec_eh_a_services.md](../../spec_eh_a_services.md) | IMPLEMENTED |
| [spec_eh_d_widgets.md](../../spec_eh_d_widgets.md) | IMPLEMENTED |
| [spec_eh_e_toplevel.md](../../spec_eh_e_toplevel.md) | IMPLEMENTED |
| [spec_emoji_shortcode_coverage.md](../../spec_emoji_shortcode_coverage.md) | IMPLEMENTED |
| [spec_emoji_shortcode_fallback.md](../../spec_emoji_shortcode_fallback.md) | IMPLEMENTED |
| [spec_env_truthy_unify.md](../../spec_env_truthy_unify.md) | IMPLEMENTED (2026-05-13) |
| [spec_eopd3_image_tail_dup.md](../../spec_eopd3_image_tail_dup.md) | IMPLEMENTED |
| [spec_eopd_exactly_once_paragraph_delivery.md](../../spec_eopd_exactly_once_paragraph_delivery.md) | IMPLEMENTED |
| [spec_exc_discipline_v2.md](../../spec_exc_discipline_v2.md) | IMPLEMENTED |
| [spec_execute_code_ux_fixes.md](../../spec_execute_code_ux_fixes.md) | IMPLEMENTED |
| [spec_failure_counter_reset.md](../../spec_failure_counter_reset.md) | IMPLEMENTED |
| [spec_footnote_divider_resize.md](../../spec_footnote_divider_resize.md) | IMPLEMENTED |
| [spec_group_header_freeze.md](../../spec_group_header_freeze.md) | IMPLEMENTED |
| [spec_gut_b_column_alignment.md](../../spec_gut_b_column_alignment.md) | IMPLEMENTED |
| [spec_gut_c_diff_gutter_unification.md](../../spec_gut_c_diff_gutter_unification.md) | APPROVED |
| [spec_gut_e_nested_rail_inheritance.md](../../spec_gut_e_nested_rail_inheritance.md) | IMPLEMENTED |
| [spec_il_gate_expansion.md](../../spec_il_gate_expansion.md) | IMPLEMENTED |
| [spec_lifecycle_timers_v2.md](../../spec_lifecycle_timers_v2.md) | IMPLEMENTED |
| [spec_logo_tte.md](../../spec_logo_tte.md) | IMPLEMENTED |
| [spec_md_block_resize.md](../../spec_md_block_resize.md) | IMPLEMENTED |
| [spec_mod_fix.md](../../spec_mod_fix.md) | IMPLEMENTED |
| [spec_mod_modal_arbiter.md](../../spec_mod_modal_arbiter.md) | IMPLEMENTED |
| [spec_mod_modal_arbiter_restore.md](../../spec_mod_modal_arbiter_restore.md) | IMPLEMENTED |
| [spec_msg_dedup_prefix.md](../../spec_msg_dedup_prefix.md) | IMPLEMENTED |
| [spec_msg_reflow.md](../../spec_msg_reflow.md) | IMPLEMENTED |
| [spec_r4_1_enter_binary_toggle.md](../../spec_r4_1_enter_binary_toggle.md) | IMPLEMENTED |
| [spec_rev_search_inline_ghost.md](../../spec_rev_search_inline_ghost.md) | APPROVED |
| [spec_rz_app_debounce.md](../../spec_rz_app_debounce.md) | IMPLEMENTED |
| [spec_rz_cleanup.md](../../spec_rz_cleanup.md) | IMPLEMENTED |
| [spec_rz_output_panel.md](../../spec_rz_output_panel.md) | IMPLEMENTED |
| [spec_screenshot_audit_2026-05-01.md](../../spec_screenshot_audit_2026-05-01.md) | IMPLEMENTED |
| [spec_search_json_routing_wrap.md](../../spec_search_json_routing_wrap.md) | IMPLEMENTED |
| [spec_stall_group_clear.md](../../spec_stall_group_clear.md) | IMPLEMENTED |
| [spec_status_line_uniformity.md](../../spec_status_line_uniformity.md) | IMPLEMENTED |
| [spec_svc_service_lifecycle_hardening.md](../../spec_svc_service_lifecycle_hardening.md) | IMPLEMENTED |
| [spec_tbc_concept_drift_fix.md](../../spec_tbc_concept_drift_fix.md) | IMPLEMENTED |
| [spec_tdb_a.md](../../spec_tdb_a.md) | IMPLEMENTED |
| [spec_tdb_b.md](../../spec_tdb_b.md) | IMPLEMENTED |
| [spec_tdb_c.md](../../spec_tdb_c.md) | IMPLEMENTED |
| [spec_tdb_d.md](../../spec_tdb_d.md) | IMPLEMENTED |
| [spec_tdb_e.md](../../spec_tdb_e.md) | IMPLEMENTED |
| [spec_tdb_f.md](../../spec_tdb_f.md) | IMPLEMENTED |
| [spec_tdb_g.md](../../spec_tdb_g.md) | IMPLEMENTED |
| [spec_tdb_h.md](../../spec_tdb_h.md) | IMPLEMENTED |
| [spec_tdb_i.md](../../spec_tdb_i.md) | IMPLEMENTED |
| [spec_tdb_j.md](../../spec_tdb_j.md) | IMPLEMENTED |
| [spec_term_retry_hygiene.md](../../spec_term_retry_hygiene.md) | IMPLEMENTED |
| [spec_term_status_markers.md](../../spec_term_status_markers.md) | IMPLEMENTED |
| [spec_tool_discoverability.md](../../spec_tool_discoverability.md) | IMPLEMENTED |
| [spec_tool_feedback_contract.md](../../spec_tool_feedback_contract.md) | IMPLEMENTED |
| [spec_tool_lifecycle_legibility.md](../../spec_tool_lifecycle_legibility.md) | IMPLEMENTED |
| [spec_tool_plan_group_sync.md](../../spec_tool_plan_group_sync.md) | IMPLEMENTED |
| [spec_tte_frame_cache.md](../../spec_tte_frame_cache.md) | IMPLEMENTED |
| [spec_twr_typewriter_pacing_fix.md](../../spec_twr_typewriter_pacing_fix.md) | IMPLEMENTED |
| [spec_war_agent_running_cascade.md](../../spec_war_agent_running_cascade.md) | IMPLEMENTED |
| [spec_wave5_callbacks_port.md](../../spec_wave5_callbacks_port.md) | APPROVED |
| [spec_wrk_worker_exception_discipline.md](../../spec_wrk_worker_exception_discipline.md) | IMPLEMENTED |
| [tw-progressive-reveal-spec.md](../../tw-progressive-reveal-spec.md) | IMPLEMENTED |
