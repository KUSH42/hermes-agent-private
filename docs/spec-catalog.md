# Tracked spec catalog

Use this catalog to find tracked specs, plans, and evidence notes. Start with
[the current handover](../.handoff/HANDOVER.md) for active work and
[the workflow](spec-workflow.md) for document responsibilities. Use the
[concept template](concept-template.md) or [spec template](spec-template.md)
when drafting a new owner.

Snapshot date: 2026-10-16. Scope: Markdown paths under `specs/`, including
nested archives and evidence notes. This snapshot requires reconciliation
with tracked paths; it does not cover every tracked spec. Repository-relative
links work in other checkout locations.

Incremental update on 2026-10-20: rendering, reasoning copy, and persisted
geometry hints are IMPLEMENTED. The geometry index and range child are
APPROVED, with range acceptance unverified. The series index and startup
remain DRAFT. The linked evidence owns acceptance results and exclusions.
This update does not refresh other catalog status claims.

| Source file | First source status header |
| --- | --- |
| [TUI simplification assessment plan](../specs/2026-10-24-tui-simplification-assessment-plan.md) | DRAFT |
| [Session presentation index](../specs/2026-10-20-session-presentation-index.md) | DRAFT |
| [Resumed rendering](../specs/2026-10-20-session-rendering-spec.md) | IMPLEMENTED |
| [Reasoning regions and controls](../specs/2026-10-20-session-rendering-regions-spec.md) | IMPLEMENTED |
| [Complete reasoning copy](../specs/2026-10-20-session-reasoning-copy-spec.md) | IMPLEMENTED |
| [Saved geometry and scrolling](../specs/2026-10-20-transcript-geometry-spec.md) | APPROVED |
| [Persisted entry geometry hints](../specs/2026-10-20-transcript-geometry-hints-spec.md) | IMPLEMENTED |
| [Slot estimates and range corrections](../specs/2026-10-20-transcript-geometry-range-spec.md) | APPROVED |
| [Startup readiness](../specs/2026-10-20-startup-readiness-spec.md) | DRAFT |

Incremental addition on 2026-10-18: transcript visibility and viewport draft.
Incremental update on 2026-10-20: the native-tools styling child is APPROVED;
its local cache probe is indexed. Runtime acceptance remains unverified.
The remaining-issues index and its five DRAFT children are also added.
The transcript-history remediation index and its three DRAFT specs are added
on 2026-10-18. The index links existing visual owners without changing their
status. These additions do not refresh the other source status claims.

The native-tools index and its ten DRAFT child specs are added on
2026-10-18. The registry child becomes APPROVED on 2026-10-18 after review
and user approval of its NT-I2 clarification. Other native-tools children
remain DRAFT. This update does not refresh other source status claims.

Incremental update on 2026-10-19: the registry repair is IMPLEMENTED with
partial overall acceptance. Its verification report records scoped results and
broader regression limits. Other source claims retain their previous scope.

Incremental update on 2026-10-20: add the DRAFT delta diff integration
child. The existing native styling child remains DRAFT and owns shared theme
export and validation. This addition changes no unrelated status claim.

The status column copies the first `**Status:**` or `Status:` header found
by a source search. Statuses are unverified source claims. A file without a
matching header stays explicit. The catalog infers no approval, implementation,
or acceptance. It changes no source header and selects no owner between
files with the same basename.

This snapshot replaces the 2026-10-08 outer-directory inventory and its web
supplement. The unresolved historical entries remain below without external
file links. The tracked spec template now lives in `docs/`, outside the
catalog's `specs/` scope. Refresh paths and headers under
[the workflow](spec-workflow.md#maintain-the-catalog).

## Active paths

This group is a partial catalog. Location alone proves no lifecycle state.

Incremental demo update on 2026-10-24: the stream-presentation library is
APPROVED; the STREAM demo and three CHROME documents are DRAFT. Their linked
runtime criteria remain unverified. This update changes no other catalog
status claim.

| Source file | First source status header |
| --- | --- |
| [Shared stream presentation library](../specs/2026-10-24-stream-presentation-library-spec.md) | IMPLEMENTED |
| [Stream-effects demo presentation](../specs/2026-10-24-stream-effects-demo-spec.md) | IMPLEMENTED |
| [CHROME motion demo index](../specs/2026-10-24-chrome-motion-demo-spec.md) | DRAFT |
| [CHROME motion demo host](../specs/2026-10-24-chrome-motion-demo-host-spec.md) | DRAFT |
| [Thinking motion demo](../specs/2026-10-24-thinking-motion-demo-spec.md) | DRAFT |
| [2026-10-18-native-tools-index.md](../specs/2026-10-18-native-tools-index.md) | DRAFT |
| [2026-10-18-native-tools-registry-spec.md](../specs/2026-10-18-native-tools-registry-spec.md) | IMPLEMENTED |
| [2026-10-18-native-tools-registry-repair-spec.md](../specs/2026-10-18-native-tools-registry-repair-spec.md) | IMPLEMENTED |
| [Registry repair verification](../specs/native-tools-verification/repairs/registry/report.md) | No status header |
| [2026-10-18-native-tools-install-spec.md](../specs/2026-10-18-native-tools-install-spec.md) | IMPLEMENTED |
| [2026-10-18-native-tools-bench-spec.md](../specs/2026-10-18-native-tools-bench-spec.md) | DRAFT |
| [2026-10-18-native-tools-search-spec.md](../specs/2026-10-18-native-tools-search-spec.md) | DRAFT |
| [2026-10-18-native-tools-clipboard-spec.md](../specs/2026-10-18-native-tools-clipboard-spec.md) | DRAFT |
| [2026-10-18-native-tools-styling-spec.md](../specs/2026-10-18-native-tools-styling-spec.md) | APPROVED |
| [Native theme cache contract probe](../specs/native-tools-verification/styling/theme-contract-review.md) | No status header |
| [2026-10-20-delta-diff-integration-spec.md](../specs/2026-10-20-delta-diff-integration-spec.md) | DRAFT |
| [2026-10-18-native-tools-interactive-spec.md](../specs/2026-10-18-native-tools-interactive-spec.md) | DRAFT |
| [2026-10-18-native-tools-previews-spec.md](../specs/2026-10-18-native-tools-previews-spec.md) | DRAFT |
| [2026-10-18-native-tools-export-spec.md](../specs/2026-10-18-native-tools-export-spec.md) | DRAFT |
| [2026-10-18-native-tools-structured-spec.md](../specs/2026-10-18-native-tools-structured-spec.md) | DRAFT |
| [2026-10-18-transcript-history-remediation-index.md](../specs/2026-10-18-transcript-history-remediation-index.md) | DRAFT |
| [2026-10-18-transcript-query-scaling-spec.md](../specs/2026-10-18-transcript-query-scaling-spec.md) | DRAFT |
| [2026-10-20-transcript-paint-checkpoints-spec.md](../specs/2026-10-20-transcript-paint-checkpoints-spec.md) | DRAFT |
| [2026-10-18-transcript-history-search-spec.md](../specs/2026-10-18-transcript-history-search-spec.md) | DRAFT |
| [2026-10-18-transcript-resume-readiness-spec.md](../specs/2026-10-18-transcript-resume-readiness-spec.md) | DRAFT |
| [2026-10-18-tvv-remaining-issues-index.md](../specs/2026-10-18-tvv-remaining-issues-index.md) | DRAFT |
| [2026-10-18-tvv-baseline-provenance-spec.md](../specs/2026-10-18-tvv-baseline-provenance-spec.md) | DRAFT |
| [2026-10-18-tvv-context-trigger-spec.md](../specs/2026-10-18-tvv-context-trigger-spec.md) | DRAFT |
| [2026-10-18-tvv-headless-input-spec.md](../specs/2026-10-18-tvv-headless-input-spec.md) | DRAFT |
| [2026-10-18-tvv-pinned-follow-spec.md](../specs/2026-10-18-tvv-pinned-follow-spec.md) | DRAFT |
| [2026-10-18-tvv-resize-diagnosis-spec.md](../specs/2026-10-18-tvv-resize-diagnosis-spec.md) | DRAFT |
| [2026-10-18-transcript-visibility-viewport-spec.md](../specs/2026-10-18-transcript-visibility-viewport-spec.md) | DRAFT |
| [2026-10-17-composer-key-order-spec.md](../specs/2026-10-17-composer-key-order-spec.md) | IMPLEMENTED |
| [2026-10-18-eaf1-verification-batch-b-spec.md](../specs/2026-10-18-eaf1-verification-batch-b-spec.md) | APPROVED |
| [2026-10-17-esc-abort-live-follow-spec.md](../specs/2026-10-17-esc-abort-live-follow-spec.md) | APPROVED |
| [2026-10-17-scroll-rejoin-pinned-downward-spec.md](../specs/2026-10-17-scroll-rejoin-pinned-downward-spec.md) | DRAFT |
| [2026-10-17-tui-hangup-exit-spec.md](../specs/2026-10-17-tui-hangup-exit-spec.md) | IMPLEMENTED |
| [2026-10-16-startup-optimization-plan.md](../specs/2026-10-16-startup-optimization-plan.md) | APPROVED |
| [2026-10-16-startup-banner-composition-spec.md](../specs/2026-10-16-startup-banner-composition-spec.md) | DRAFT |
| [2026-10-16-startup-launch-latency-spec.md](../specs/2026-10-16-startup-launch-latency-spec.md) | APPROVED |
| [2026-10-17-clear-timeout-plan.md](../specs/2026-10-17-clear-timeout-plan.md) | APPROVED |
| [2026-10-17-startup-launch-selection-spec.md](../specs/2026-10-17-startup-launch-selection-spec.md) | APPROVED |
| [2026-10-16-startup-tte-performance-spec.md](../specs/2026-10-16-startup-tte-performance-spec.md) | IMPLEMENTED |
| [2026-10-16-startup-tte-timing-spec.md](../specs/2026-10-16-startup-tte-timing-spec.md) | IMPLEMENTED |
| [startup-tte-verification/SUMMARY.md](../specs/startup-tte-verification/SUMMARY.md) | No status header |
| [2026-10-06-custom-provider-request-params-spec.md](../specs/2026-10-06-custom-provider-request-params-spec.md) | IMPLEMENTED |
| [2026-10-06-custom-provider-thinking-controls-spec.md](../specs/2026-10-06-custom-provider-thinking-controls-spec.md) | IMPLEMENTED |
| [2026-10-06-tool-envelope-rendering-spec.md](../specs/2026-10-06-tool-envelope-rendering-spec.md) | SUPERSEDED 2026-10-15 |
| [2026-10-08-tool-rendering-baseline-motion-theme-spec.md](../specs/2026-10-08-tool-rendering-baseline-motion-theme-spec.md) | IMPLEMENTED |
| [2026-10-08-tool-rendering-baseline-recovery-spec.md](../specs/2026-10-08-tool-rendering-baseline-recovery-spec.md) | IMPLEMENTED |
| [2026-10-08-tool-rendering-baseline-search-spec.md](../specs/2026-10-08-tool-rendering-baseline-search-spec.md) | IMPLEMENTED |
| [2026-10-08-tool-rendering-baseline-url-spec.md](../specs/2026-10-08-tool-rendering-baseline-url-spec.md) | IMPLEMENTED |
| [2026-10-08-tool-rendering-lifecycle-approval-spec.md](../specs/2026-10-08-tool-rendering-lifecycle-approval-spec.md) | IMPLEMENTED 2026-10-12 (approved 2026-10-11: user chose "approve now" after two review passes) |
| [2026-10-08-tool-rendering-lifecycle-retry-spec.md](../specs/2026-10-08-tool-rendering-lifecycle-retry-spec.md) | IMPLEMENTED (L-R1 only; L-R2 blocked) |
| [2026-10-08-tool-rendering-lifecycle-stale-events-spec.md](../specs/2026-10-08-tool-rendering-lifecycle-stale-events-spec.md) | IMPLEMENTED |
| [2026-10-08-tool-rendering-normalization-spec.md](../specs/2026-10-08-tool-rendering-normalization-spec.md) | IMPLEMENTED |
| [2026-10-09-output-history-A-store-replay-spec.md](../specs/2026-10-09-output-history-A-store-replay-spec.md) | IMPLEMENTED |
| [2026-10-09-output-history-B-window-resources-spec.md](../specs/2026-10-09-output-history-B-window-resources-spec.md) | IMPLEMENTED |
| [2026-10-09-output-history-C-navigation-sessions-spec.md](../specs/2026-10-09-output-history-C-navigation-sessions-spec.md) | IMPLEMENTED |
| [2026-10-09-tool-rendering-handover.md](../specs/2026-10-09-tool-rendering-handover.md) | No matching status header |
| [2026-10-09-tool-retry-runtime-spec.md](../specs/2026-10-09-tool-retry-runtime-spec.md) | IMPLEMENTED |
| [2026-10-10-a-tool-result-classification-spec.md](../specs/2026-10-10-a-tool-result-classification-spec.md) | IMPLEMENTED |
| [2026-10-10-b-terminal-result-parsing-spec.md](../specs/2026-10-10-b-terminal-result-parsing-spec.md) | IMPLEMENTED |
| [2026-10-10-output-pane-scroll-lock-spec.md](../specs/2026-10-10-output-pane-scroll-lock-spec.md) | APPROVED |
| [2026-10-10-textual-animation-workers-spec-C.md](../specs/2026-10-10-textual-animation-workers-spec-C.md) | IMPLEMENTED (set 2026-10-12 by user decision; adapters stay disabled) |
| [2026-10-10-textual-frame-pipeline-spec-B.md](../specs/2026-10-10-textual-frame-pipeline-spec-B.md) | IMPLEMENTED |
| [2026-10-10-textual-pipeline-handover.md](../specs/2026-10-10-textual-pipeline-handover.md) | No matching status header |
| [2026-10-10-textual-stream-isolation-spec-A.md](../specs/2026-10-10-textual-stream-isolation-spec-A.md) | IMPLEMENTED |
| [2026-10-10-upstream-gap-handover.md](../specs/2026-10-10-upstream-gap-handover.md) | No matching status header |
| [2026-10-10-web-extraction-budget-spec.md](../specs/2026-10-10-web-extraction-budget-spec.md) | IMPLEMENTED |
| [2026-10-11-approval-preview-investigation.md](../specs/2026-10-11-approval-preview-investigation.md) | No matching status header |
| [2026-10-11-c1b-amendment-Q-direct-render-lines.md](../specs/2026-10-11-c1b-amendment-Q-direct-render-lines.md) | IMPLEMENTED |
| [2026-10-11-code-recovery-ledger.md](../specs/2026-10-11-code-recovery-ledger.md) | No matching status header |
| [2026-10-11-textual-animation-workers-spec-C1b.md](../specs/2026-10-11-textual-animation-workers-spec-C1b.md) | APPROVED |
| [2026-10-11-textual-animation-workers-spec-C2.md](../specs/2026-10-11-textual-animation-workers-spec-C2.md) | DRAFT |
| [2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md](../specs/2026-10-11-tool-rendering-lifecycle-approval-callback-spec.md) | IMPLEMENTED |
| [2026-10-12-composer-locked-interrupt-text-spec.md](../specs/2026-10-12-composer-locked-interrupt-text-spec.md) | IMPLEMENTED |
| [2026-10-12-composer-queue-send-now-spec.md](../specs/2026-10-12-composer-queue-send-now-spec.md) | IMPLEMENTED |
| [2026-10-13-transcript-panel-integration-repair-spec.md](../specs/2026-10-13-transcript-panel-integration-repair-spec.md) | IMPLEMENTED |
| [2026-10-13-transcript-panel-open-items-spec.md](../specs/2026-10-13-transcript-panel-open-items-spec.md) | IMPLEMENTED |
| [2026-10-13-web-markdown-acceptance-gap-spec.md](../specs/2026-10-13-web-markdown-acceptance-gap-spec.md) | DRAFT |
| [2026-10-13-web-renderers-extraction-spec.md](../specs/2026-10-13-web-renderers-extraction-spec.md) | APPROVED |
| [2026-10-13-web-renderers-footer-wrap-spec.md](../specs/2026-10-13-web-renderers-footer-wrap-spec.md) | APPROVED |
| [2026-10-13-web-renderers-integration-spec.md](../specs/2026-10-13-web-renderers-integration-spec.md) | APPROVED |
| [2026-10-13-web-renderers-interpretation-spec.md](../specs/2026-10-13-web-renderers-interpretation-spec.md) | APPROVED |
| [2026-10-13-web-renderers-markdown-spec.md](../specs/2026-10-13-web-renderers-markdown-spec.md) | APPROVED |
| [2026-10-13-web-renderers-output-copy-spec.md](../specs/2026-10-13-web-renderers-output-copy-spec.md) | DRAFT |
| [2026-10-13-web-renderers-plan.md](../specs/2026-10-13-web-renderers-plan.md) | APPROVED |
| [2026-10-13-web-renderers-search-spec.md](../specs/2026-10-13-web-renderers-search-spec.md) | APPROVED |
| [2026-10-16-local-branch-consolidation-plan.md](../specs/2026-10-16-local-branch-consolidation-plan.md) | No matching status header |
| [2026-10-16-stream-effects-archive-spec.md](../specs/2026-10-16-stream-effects-archive-spec.md) | DRAFT |
| [2026-10-16-stream-effects-config-spec.md](../specs/2026-10-16-stream-effects-config-spec.md) | IMPLEMENTED |
| [2026-10-16-stream-effects-looping-spec.md](../specs/2026-10-16-stream-effects-looping-spec.md) | DRAFT |
| [2026-10-16-stream-effects-nameplate-spec.md](../specs/2026-10-16-stream-effects-nameplate-spec.md) | DRAFT |
| [2026-10-16-stream-effects-pacing-spec.md](../specs/2026-10-16-stream-effects-pacing-spec.md) | DRAFT |
| [2026-10-16-stream-effects-rendering-spec.md](../specs/2026-10-16-stream-effects-rendering-spec.md) | DRAFT |
| [2026-10-16-stream-effects-residue-spec.md](../specs/2026-10-16-stream-effects-residue-spec.md) | DRAFT |
| [2026-10-16-stream-effects-tte-spec.md](../specs/2026-10-16-stream-effects-tte-spec.md) | DRAFT |
| [2026-10-16-streaming-text-effects-plan.md](../specs/2026-10-16-streaming-text-effects-plan.md) | DRAFT |
| [2026-10-16-thinking-label-liveness-spec.md](../specs/2026-10-16-thinking-label-liveness-spec.md) | IMPLEMENTED |
| [agent-config-links-completion-plan.md](../specs/agent-config-links-completion-plan.md) | No matching status header |
| [fri-verification/SUMMARY.md](../specs/fri-verification/SUMMARY.md) | No matching status header |
| [order-1-verification/SUMMARY.md](../specs/order-1-verification/SUMMARY.md) | No matching status header |
| [order-2-verification/SUMMARY.md](../specs/order-2-verification/SUMMARY.md) | No matching status header |
| [order-3-verification/SUMMARY.md](../specs/order-3-verification/SUMMARY.md) | No matching status header |
| [stream-effects-verification/config.md](../specs/stream-effects-verification/config.md) | No matching status header |
| [stream-effects-verification/pacing.md](../specs/stream-effects-verification/pacing.md) | No matching status header |
| [spec_archive_only_display.md](../specs/spec_archive_only_display.md) | IMPLEMENTED |
| [spec_archive_code_controls.md](../specs/spec_archive_code_controls.md) | DRAFT |
| [spec_archive_only_test_migration.md](../specs/spec_archive_only_test_migration.md) | IMPLEMENTED |
| [spec_archive_pre_turn_capture.md](../specs/spec_archive_pre_turn_capture.md) | IMPLEMENTED |
| [spec_file_tool_result_interpretation.md](../specs/spec_file_tool_result_interpretation.md) | IMPLEMENTED |
| [spec_global_agents_context.md](../specs/spec_global_agents_context.md) | DRAFT |
| [spec_output_history_single_mode.md](../specs/spec_output_history_single_mode.md) | IMPLEMENTED |
| [spec_stream_partial_flush_integrity.md](../specs/spec_stream_partial_flush_integrity.md) | IMPLEMENTED |
| [spec_tool_blocked_slot_identity.md](../specs/spec_tool_blocked_slot_identity.md) | IMPLEMENTED |
| [spec_tool_generation_identity_contract.md](../specs/spec_tool_generation_identity_contract.md) | IMPLEMENTED |
| [spec_tool_generation_identity_projection.md](../specs/spec_tool_generation_identity_projection.md) | IMPLEMENTED |
| [spec_tool_generation_pairing.md](../specs/spec_tool_generation_pairing.md) | IMPLEMENTED |
| [spec_tool_group_adjacency.md](../specs/spec_tool_group_adjacency.md) | IMPLEMENTED |
| [spec_tool_mount_order.md](../specs/spec_tool_mount_order.md) | IMPLEMENTED |
| [spec_tool_panel_width_floor_resolver.md](../specs/spec_tool_panel_width_floor_resolver.md) | DRAFT |
| [spec_tool_patch_dedupe_removal.md](../specs/spec_tool_patch_dedupe_removal.md) | IMPLEMENTED |
| [spec_tool_response_boundaries.md](../specs/spec_tool_response_boundaries.md) | IMPLEMENTED |
| [spec_tool_response_close_failures.md](../specs/spec_tool_response_close_failures.md) | IMPLEMENTED |
| [spec_tool_response_identity_lifecycle.md](../specs/spec_tool_response_identity_lifecycle.md) | IMPLEMENTED |
| [spec_tui_destructive_slash_confirm.md](../specs/spec_tui_destructive_slash_confirm.md) | APPROVED |
| [spec_web_native_clipboard_receipt.md](../specs/spec_web_native_clipboard_receipt.md) | DRAFT |
| [spec_web_native_link_receipt.md](../specs/spec_web_native_link_receipt.md) | DRAFT |
| [spec_web_output_test_harness.md](../specs/spec_web_output_test_harness.md) | DRAFT |
| [tool-placement-completion-plan.md](../specs/tool-placement-completion-plan.md) | No matching status header |
| [archive/tool-placement-completion-records.md](../specs/archive/tool-placement-completion-records.md) | No matching status header |
| [tui-visual-concepts-brainstorm.md](../specs/tui-visual-concepts-brainstorm.md) | BRAINSTORM (not a spec; nothing here is approved or scheduled) |
| [tui_subagent_architecture_concept.md](../specs/tui_subagent_architecture_concept.md) | APPROVED |

## Archived paths

This group contains 884 tracked Markdown files. Location alone proves
no lifecycle state.

| Source file | First source status header |
| --- | --- |
| [archive/2026-04-05-terminal-output-interceptor-eval-expansion-spec.md](../specs/archive/2026-04-05-terminal-output-interceptor-eval-expansion-spec.md) | Draft |
| [archive/2026-04-05-terminal-output-interceptor-follow-up.md](../specs/archive/2026-04-05-terminal-output-interceptor-follow-up.md) | Draft |
| [archive/2026-04-05-terminal-output-interceptor-tier-1.md](../specs/archive/2026-04-05-terminal-output-interceptor-tier-1.md) | Draft |
| [archive/2026-04-22-anim-engines-new-spec.md](../specs/archive/2026-04-22-anim-engines-new-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-bash-passthrough-spec.md](../specs/archive/2026-04-22-bash-passthrough-spec.md) | No matching status header |
| [archive/2026-04-22-r7-session-strip-spec.md](../specs/archive/2026-04-22-r7-session-strip-spec.md) | Approved |
| [archive/2026-04-22-response-flow-parser-hardening-spec.md](../specs/archive/2026-04-22-response-flow-parser-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-thinking-widget-redesign-spec.md](../specs/archive/2026-04-22-thinking-widget-redesign-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tool-ux-audit-pass10-spec.md](../specs/archive/2026-04-22-tool-ux-audit-pass10-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tool-ux-audit-pass6-spec.md](../specs/archive/2026-04-22-tool-ux-audit-pass6-spec.md) | Approved |
| [archive/2026-04-22-tui-redesign-v2.md](../specs/archive/2026-04-22-tui-redesign-v2.md) | No matching status header |
| [archive/2026-04-22-tui-v2-R1-plan-panel-spec.md](../specs/archive/2026-04-22-tui-v2-R1-plan-panel-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-R2-panes-spec.md](../specs/archive/2026-04-22-tui-v2-R2-panes-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-R3-overlay-consolidation-spec.md](../specs/archive/2026-04-22-tui-v2-R3-overlay-consolidation-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-R4-services-refactor-spec.md](../specs/archive/2026-04-22-tui-v2-R4-services-refactor-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-RX1-feedback-service-spec.md](../specs/archive/2026-04-22-tui-v2-RX1-feedback-service-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-RX2-io-boundary-spec.md](../specs/archive/2026-04-22-tui-v2-RX2-io-boundary-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-RX3-css-var-single-source-spec.md](../specs/archive/2026-04-22-tui-v2-RX3-css-var-single-source-spec.md) | IMPLEMENTED |
| [archive/2026-04-22-tui-v2-RX4-lifecycle-hooks-spec.md](../specs/archive/2026-04-22-tui-v2-RX4-lifecycle-hooks-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-bar-snr-p0-spec.md](../specs/archive/2026-04-23-bar-snr-p0-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-bar-snr-p1p2-spec.md](../specs/archive/2026-04-23-bar-snr-p1p2-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-drawbraille-overlay-split-spec.md](../specs/archive/2026-04-23-drawbraille-overlay-split-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-error-recoverability-spec.md](../specs/archive/2026-04-23-error-recoverability-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-header-signal-hardening-spec.md](../specs/archive/2026-04-23-header-signal-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-input-feedback-completion-spec.md](../specs/archive/2026-04-23-input-feedback-completion-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-input-history-completion-audit.md](../specs/archive/2026-04-23-input-history-completion-audit.md) | No matching status header |
| [archive/2026-04-23-input-mode-safety-spec.md](../specs/archive/2026-04-23-input-mode-safety-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-interrupt-approval-audit.md](../specs/archive/2026-04-23-interrupt-approval-audit.md) | No matching status header |
| [archive/2026-04-23-interrupt-overlay-hardening-spec.md](../specs/archive/2026-04-23-interrupt-overlay-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-nameplate-thinking-spec.md](../specs/archive/2026-04-23-nameplate-thinking-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-omissionbar-childpanel-spec.md](../specs/archive/2026-04-23-omissionbar-childpanel-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-plan-panel-p0-fixes-spec.md](../specs/archive/2026-04-23-plan-panel-p0-fixes-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-plan-panel-p1-polish-spec.md](../specs/archive/2026-04-23-plan-panel-p1-polish-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-plan-panel-ux-audit.md](../specs/archive/2026-04-23-plan-panel-ux-audit.md) | No matching status header |
| [archive/2026-04-23-response-flow-refactor-spec.md](../specs/archive/2026-04-23-response-flow-refactor-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-startup-banner-polish-spec.md](../specs/archive/2026-04-23-startup-banner-polish-spec.md) | IMPLEMENTED |
| [archive/2026-04-23-startup-idle-states-audit-prompt.md](../specs/archive/2026-04-23-startup-idle-states-audit-prompt.md) | No matching status header |
| [archive/2026-04-23-startup-idle-states-audit.md](../specs/archive/2026-04-23-startup-idle-states-audit.md) | No matching status header |
| [archive/2026-04-23-status-bar-snr-audit.md](../specs/archive/2026-04-23-status-bar-snr-audit.md) | No matching status header |
| [archive/2026-04-23-tool-block-ux-audit.md](../specs/archive/2026-04-23-tool-block-ux-audit.md) | No matching status header |
| [archive/2026-04-23-tui-v2-R10-header-only-collapse-spec.md](../specs/archive/2026-04-23-tui-v2-R10-header-only-collapse-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-app-forwarder-removal-spec.md](../specs/archive/2026-04-24-app-forwarder-removal-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit1-error-prominence-spec.md](../specs/archive/2026-04-24-audit1-error-prominence-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit1-phase-legibility-spec.md](../specs/archive/2026-04-24-audit1-phase-legibility-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit1-quick-wins-spec.md](../specs/archive/2026-04-24-audit1-quick-wins-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit2-b2-spec.md](../specs/archive/2026-04-24-audit2-b2-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit2-discovery-affordances-spec.md](../specs/archive/2026-04-24-audit2-discovery-affordances-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit2-quick-wins-spec.md](../specs/archive/2026-04-24-audit2-quick-wins-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit2-structural-spec.md](../specs/archive/2026-04-24-audit2-structural-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit3-completion-accept-spec.md](../specs/archive/2026-04-24-audit3-completion-accept-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit3-draft-unification-spec.md](../specs/archive/2026-04-24-audit3-draft-unification-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit3-input-mode-enum-spec.md](../specs/archive/2026-04-24-audit3-input-mode-enum-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit3-input-quick-wins-spec.md](../specs/archive/2026-04-24-audit3-input-quick-wins-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit4-chrome-density-spec.md](../specs/archive/2026-04-24-audit4-chrome-density-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit4-interrupt-renderer-spec.md](../specs/archive/2026-04-24-audit4-interrupt-renderer-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit4-overlay-hardening-spec.md](../specs/archive/2026-04-24-audit4-overlay-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-audit4-quick-wins-spec.md](../specs/archive/2026-04-24-audit4-quick-wins-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md](../specs/archive/2026-04-24-design-md-skin-rework-dm-f-tcss-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-design-md-skin-rework-dm-j-export-spec.md](../specs/archive/2026-04-24-design-md-skin-rework-dm-j-export-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md](../specs/archive/2026-04-24-design-md-skin-rework-dm-k-deprecation-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-design-md-skin-rework-spec.md](../specs/archive/2026-04-24-design-md-skin-rework-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-error-logging-sweep-spec.md](../specs/archive/2026-04-24-error-logging-sweep-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-legacy-cleanup-spec.md](../specs/archive/2026-04-24-legacy-cleanup-spec.md) | PARTIALLY IMPLEMENTED - BLOCKERS PRESENT |
| [archive/2026-04-24-render-code-json-table-log-spec.md](../specs/archive/2026-04-24-render-code-json-table-log-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-render-diff-overhaul-spec.md](../specs/archive/2026-04-24-render-diff-overhaul-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-render-search-overhaul-spec.md](../specs/archive/2026-04-24-render-search-overhaul-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-render-shell-selection-streaming-spec.md](../specs/archive/2026-04-24-render-shell-selection-streaming-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-render-table-log-spec.md](../specs/archive/2026-04-24-render-table-log-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-render-visual-grammar-spec.md](../specs/archive/2026-04-24-render-visual-grammar-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-response-flow-audit.md](../specs/archive/2026-04-24-response-flow-audit.md) | No matching status header |
| [archive/2026-04-24-response-flow-fixes-a-spec.md](../specs/archive/2026-04-24-response-flow-fixes-a-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-response-flow-fixes-b-spec.md](../specs/archive/2026-04-24-response-flow-fixes-b-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-response-flow-fixes-c-spec.md](../specs/archive/2026-04-24-response-flow-fixes-c-spec.md) | DRAFT |
| [archive/2026-04-24-response-flow-fixes-spec.md](../specs/archive/2026-04-24-response-flow-fixes-spec.md) | SPLIT |
| [archive/2026-04-24-session-manager-hardening-spec.md](../specs/archive/2026-04-24-session-manager-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-skin-palette-spec.md](../specs/archive/2026-04-24-skin-palette-spec.md) | SUPERSEDED |
| [archive/2026-04-24-spec-a-header-tail-consolidation.md](../specs/archive/2026-04-24-spec-a-header-tail-consolidation.md) | IMPLEMENTED |
| [archive/2026-04-24-tool-body-compose-spec.md](../specs/archive/2026-04-24-tool-body-compose-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tool-call-state-machine-spec.md](../specs/archive/2026-04-24-tool-call-state-machine-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tool-pipeline-quick-wins-spec.md](../specs/archive/2026-04-24-tool-pipeline-quick-wins-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tool-render-high-spec.md](../specs/archive/2026-04-24-tool-render-high-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tool-render-medium-spec.md](../specs/archive/2026-04-24-tool-render-medium-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tui-audit-1-agent-state.md](../specs/archive/2026-04-24-tui-audit-1-agent-state.md) | No matching status header |
| [archive/2026-04-24-tui-audit-2-tool-call-surface.md](../specs/archive/2026-04-24-tui-audit-2-tool-call-surface.md) | No matching status header |
| [archive/2026-04-24-tui-audit-3-input-completion.md](../specs/archive/2026-04-24-tui-audit-3-input-completion.md) | No matching status header |
| [archive/2026-04-24-tui-audit-4-overlays-navigation-ia.md](../specs/archive/2026-04-24-tui-audit-4-overlays-navigation-ia.md) | No matching status header |
| [archive/2026-04-24-tui-audit5-screenshot-fixes-spec.md](../specs/archive/2026-04-24-tui-audit5-screenshot-fixes-spec.md) | DRAFT |
| [archive/2026-04-24-tui-dead-code-cleanup-spec.md](../specs/archive/2026-04-24-tui-dead-code-cleanup-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tui-design-01-tool-panel-affordances-spec.md](../specs/archive/2026-04-24-tui-design-01-tool-panel-affordances-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tui-design-02-overlay-interaction-fixes-spec.md](../specs/archive/2026-04-24-tui-design-02-overlay-interaction-fixes-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tui-design-03-input-status-plan-ux-spec.md](../specs/archive/2026-04-24-tui-design-03-input-status-plan-ux-spec.md) | IMPLEMENTED |
| [archive/2026-04-24-tui-design-04-motion-reduced-motion-spec.md](../specs/archive/2026-04-24-tui-design-04-motion-reduced-motion-spec.md) | DRAFT |
| [archive/2026-04-24-tui-design-05-css-responsive-polish-spec.md](../specs/archive/2026-04-24-tui-design-05-css-responsive-polish-spec.md) | DRAFT |
| [archive/2026-04-24-tui-design-quality-audit.md](../specs/archive/2026-04-24-tui-design-quality-audit.md) | No matching status header |
| [archive/2026-04-24-tui-v2-pane-wiring-spec.md](../specs/archive/2026-04-24-tui-v2-pane-wiring-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-axis-bus-view-state-spec.md](../specs/archive/2026-04-25-axis-bus-view-state-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-color-role-reassignment-spec.md](../specs/archive/2026-04-25-color-role-reassignment-spec.md) | DRAFT |
| [archive/2026-04-25-density-resolver-spec.md](../specs/archive/2026-04-25-density-resolver-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-header-tail-separator-polish-spec.md](../specs/archive/2026-04-25-header-tail-separator-polish-spec.md) | DRAFT |
| [archive/2026-04-25-logging-sweep-services-spec.md](../specs/archive/2026-04-25-logging-sweep-services-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-mech-sweep-A-exceptions-spec.md](../specs/archive/2026-04-25-mech-sweep-A-exceptions-spec.md) | IMPLEMENTED 2026-04-25 |
| [archive/2026-04-25-mech-sweep-B-dead-code-spec.md](../specs/archive/2026-04-25-mech-sweep-B-dead-code-spec.md) | IMPLEMENTED 2026-04-25 |
| [archive/2026-04-25-mech-sweep-C-perf-spec.md](../specs/archive/2026-04-25-mech-sweep-C-perf-spec.md) | IMPLEMENTED 2026-04-25 |
| [archive/2026-04-25-mech-sweep-D-css-skin-spec.md](../specs/archive/2026-04-25-mech-sweep-D-css-skin-spec.md) | IMPLEMENTED 2026-04-25 |
| [archive/2026-04-25-mech-sweep-E-threading-spec.md](../specs/archive/2026-04-25-mech-sweep-E-threading-spec.md) | IMPLEMENTED 2026-04-25 |
| [archive/2026-04-25-perf-instrumentation-gaps-spec.md](../specs/archive/2026-04-25-perf-instrumentation-gaps-spec.md) | IMPLEMENTED 2026-04-25; commit c3aa848e9; branch feat/perf-instrumentation-gaps |
| [archive/2026-04-25-plan-tool-bidirectional-focus-spec.md](../specs/archive/2026-04-25-plan-tool-bidirectional-focus-spec.md) | DRAFT |
| [archive/2026-04-25-r3-affordance-kind-override.md](../specs/archive/2026-04-25-r3-affordance-kind-override.md) | IMPLEMENTED |
| [archive/2026-04-25-r3-vocab-spec.md](../specs/archive/2026-04-25-r3-vocab-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-reasoning-tool-collapsed-unification-spec.md](../specs/archive/2026-04-25-reasoning-tool-collapsed-unification-spec.md) | DRAFT |
| [archive/2026-04-25-renderer-registry-2a-spec.md](../specs/archive/2026-04-25-renderer-registry-2a-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-renderer-registry-2b-spec.md](../specs/archive/2026-04-25-renderer-registry-2b-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-response-flow-deep-audit.md](../specs/archive/2026-04-25-response-flow-deep-audit.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-buffer-safety-spec.md](../specs/archive/2026-04-25-streaming-buffer-safety-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-engine-safety-spec.md](../specs/archive/2026-04-25-streaming-engine-safety-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-io-hardening-spec.md](../specs/archive/2026-04-25-streaming-io-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-typewriter-audit/00-README.md](../specs/archive/2026-04-25-streaming-typewriter-audit/00-README.md) | No matching status header |
| [archive/2026-04-25-streaming-typewriter-audit/spec-A-exception-sweep.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-A-exception-sweep.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-typewriter-audit/spec-B-mount-order-axis-race.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-B-mount-order-axis-race.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-typewriter-audit/spec-C-timer-pacer-lifecycle.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-C-timer-pacer-lifecycle.md) | APPROVED |
| [archive/2026-04-25-streaming-typewriter-audit/spec-D-reduced-motion-gate.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-D-reduced-motion-gate.md) | APPROVED |
| [archive/2026-04-25-streaming-typewriter-audit/spec-E-buffer-caps-perf.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-E-buffer-caps-perf.md) | IMPLEMENTED |
| [archive/2026-04-25-streaming-typewriter-audit/spec-F-polish.md](../specs/archive/2026-04-25-streaming-typewriter-audit/spec-F-polish.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec0-except-tuple-cleanup.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec0-except-tuple-cleanup.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec1-density-tier-realization.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec1-density-tier-realization.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec2-density-resolver-single-write-path.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec2-density-resolver-single-write-path.md) | APPROVED |
| [archive/2026-04-25-tool-block-axis-audit/spec3-header-affordance-widths.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec3-header-affordance-widths.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec4-kind-override-ux.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec4-kind-override-ux.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec5-hint-row-feedback-polish.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec5-hint-row-feedback-polish.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-block-axis-audit/spec6-axis-bus-completion.md](../specs/archive/2026-04-25-tool-block-axis-audit/spec6-axis-bus-completion.md) | APPROVED |
| [archive/2026-04-25-tool-block-chrome-reduction-spec.md](../specs/archive/2026-04-25-tool-block-chrome-reduction-spec.md) | DRAFT |
| [archive/2026-04-25-tool-block-visual-noise-spec.md](../specs/archive/2026-04-25-tool-block-visual-noise-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-body-renderer-regression-spec.md](../specs/archive/2026-04-25-tool-body-renderer-regression-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-call-lifecycle-regression-spec.md](../specs/archive/2026-04-25-tool-call-lifecycle-regression-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-call-state-machine-hardening-spec.md](../specs/archive/2026-04-25-tool-call-state-machine-hardening-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-call-system-audit-followup-spec.md](../specs/archive/2026-04-25-tool-call-system-audit-followup-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-call-system-audit-round3-axis-spec.md](../specs/archive/2026-04-25-tool-call-system-audit-round3-axis-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tool-call-system-audit-round3.md](../specs/archive/2026-04-25-tool-call-system-audit-round3.md) | APPROVED (audit findings; not a fix spec) |
| [archive/2026-04-25-tool-call-system-ux-audit.md](../specs/archive/2026-04-25-tool-call-system-ux-audit.md) | No matching status header |
| [archive/2026-04-25-tool-call-tui-design-exploration-prompt.md](../specs/archive/2026-04-25-tool-call-tui-design-exploration-prompt.md) | No matching status header |
| [archive/2026-04-25-tool-call-tui-design-exploration.md](../specs/archive/2026-04-25-tool-call-tui-design-exploration.md) | EXPLORATION — pending spec author review. |
| [archive/2026-04-25-tool-panel-accent-cleanup-spec.md](../specs/archive/2026-04-25-tool-panel-accent-cleanup-spec.md) | IMPLEMENTED |
| [archive/2026-04-25-tui-stream-reveal-unification-spec.md](../specs/archive/2026-04-25-tui-stream-reveal-unification-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-r3-low-deferred-spec.md](../specs/archive/2026-04-26-r3-low-deferred-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-r3-nested-density-spec.md](../specs/archive/2026-04-26-r3-nested-density-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-canonical-liveness-spec.md](../specs/archive/2026-04-26-tcs-canonical-liveness-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-density-footer-budget-spec.md](../specs/archive/2026-04-26-tcs-density-footer-budget-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-error-recovery-contract-spec.md](../specs/archive/2026-04-26-tcs-error-recovery-contract-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-glyph-vocab-spec.md](../specs/archive/2026-04-26-tcs-glyph-vocab-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-hint-pipeline-spec.md](../specs/archive/2026-04-26-tcs-hint-pipeline-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-mode-legibility-spec.md](../specs/archive/2026-04-26-tcs-mode-legibility-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tcs-polish-pass-spec.md](../specs/archive/2026-04-26-tcs-polish-pass-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tool-call-cleanup-spec.md](../specs/archive/2026-04-26-tool-call-cleanup-spec.md) | IMPLEMENTED |
| [archive/2026-04-26-tool-call-narrow-hint-hardening-spec.md](../specs/archive/2026-04-26-tool-call-narrow-hint-hardening-spec.md) | SUPERSEDED 2026-05-16 — predates concept doc v3.6→v3.7 bump and HERO rule 4 hint changes; references stale audit (`docs/audit_tool_call_system_2026-04-26_round2.md`). Re-spec post-2026-05-30 convergence if `+N more` opacity is still worth fixing. |
| [archive/2026-04-27-tcs-audit-01-err-cell-rule-spec.md](../specs/archive/2026-04-27-tcs-audit-01-err-cell-rule-spec.md) | IMPLEMENTED |
| [archive/2026-04-27-tcs-audit-02-truncation-bias-slow-renderer-spec.md](../specs/archive/2026-04-27-tcs-audit-02-truncation-bias-slow-renderer-spec.md) | IMPLEMENTED |
| [archive/2026-04-27-tcs-audit-03-density-cycle-completion-spec.md](../specs/archive/2026-04-27-tcs-audit-03-density-cycle-completion-spec.md) | IMPLEMENTED |
| [archive/2026-04-27-tcs-audit-04-focus-and-settled-spec.md](../specs/archive/2026-04-27-tcs-audit-04-focus-and-settled-spec.md) | IMPLEMENTED |
| [archive/2026-04-27-tcs-audit-05-streaming-skeleton-spec.md](../specs/archive/2026-04-27-tcs-audit-05-streaming-skeleton-spec.md) | IMPLEMENTED |
| [archive/2026-04-27-tcs-audit-06-microcopy-and-confidence-spec.md](../specs/archive/2026-04-27-tcs-audit-06-microcopy-and-confidence-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-audit-followup-spec.md](../specs/archive/2026-04-28-audit-followup-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-e2e-seed-plan.md](../specs/archive/2026-04-28-e2e-seed-plan.md) | DRAFT |
| [archive/2026-04-28-feedback-service-audit-spec.md](../specs/archive/2026-04-28-feedback-service-audit-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-flash-callsite-audit-FH-spec.md](../specs/archive/2026-04-28-flash-callsite-audit-FH-spec.md) | DRAFT |
| [archive/2026-04-28-focus-nav-concept.md](../specs/archive/2026-04-28-focus-nav-concept.md) | APPROVED v0.7 |
| [archive/2026-04-28-focus-nav-spec-h.md](../specs/archive/2026-04-28-focus-nav-spec-h.md) | IMPLEMENTED |
| [archive/2026-04-28-h1-h2-fix-spec.md](../specs/archive/2026-04-28-h1-h2-fix-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-live-audit-findings-r2.md](../specs/archive/2026-04-28-live-audit-findings-r2.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings-r3.md](../specs/archive/2026-04-28-live-audit-findings-r3.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings-r4.md](../specs/archive/2026-04-28-live-audit-findings-r4.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings-r5.md](../specs/archive/2026-04-28-live-audit-findings-r5.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings-r6.md](../specs/archive/2026-04-28-live-audit-findings-r6.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings-r7.md](../specs/archive/2026-04-28-live-audit-findings-r7.md) | DRAFT |
| [archive/2026-04-28-live-audit-findings.md](../specs/archive/2026-04-28-live-audit-findings.md) | DRAFT |
| [archive/2026-04-28-r2h1-thinking-color-fix-spec.md](../specs/archive/2026-04-28-r2h1-thinking-color-fix-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-r3-fix-spec.md](../specs/archive/2026-04-28-r3-fix-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-r4-th1-tte-banner-race-spec.md](../specs/archive/2026-04-28-r4-th1-tte-banner-race-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-r5-tm1-thinking-repr-leak-spec.md](../specs/archive/2026-04-28-r5-tm1-thinking-repr-leak-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-r7-tl1-tte-loop-closed-spec.md](../specs/archive/2026-04-28-r7-tl1-tte-loop-closed-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-tmux-audit-driver-spec.md](../specs/archive/2026-04-28-tmux-audit-driver-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-A-skin-hierarchy-consistency-spec.md](../specs/archive/2026-04-28-ux-audit-A-skin-hierarchy-consistency-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-B-density-truncation-spec.md](../specs/archive/2026-04-28-ux-audit-B-density-truncation-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-C-affordance-discoverability-spec.md](../specs/archive/2026-04-28-ux-audit-C-affordance-discoverability-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-D-motion-feedback-spec.md](../specs/archive/2026-04-28-ux-audit-D-motion-feedback-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-E-error-edge-states-spec.md](../specs/archive/2026-04-28-ux-audit-E-error-edge-states-spec.md) | IMPLEMENTED |
| [archive/2026-04-28-ux-audit-F-overlays-polish-spec.md](../specs/archive/2026-04-28-ux-audit-F-overlays-polish-spec.md) | IMPLEMENTED |
| [archive/2026-05-01-anim-api-guards-spec.md](../specs/archive/2026-05-01-anim-api-guards-spec.md) | IMPLEMENTED |
| [archive/2026-05-01-anim-eh-sweep-spec.md](../specs/archive/2026-05-01-anim-eh-sweep-spec.md) | IMPLEMENTED |
| [archive/2026-05-01-anim-timer-lifecycle-spec.md](../specs/archive/2026-05-01-anim-timer-lifecycle-spec.md) | IMPLEMENTED |
| [archive/2026-05-01-startup-banner-render-polish.md](../specs/archive/2026-05-01-startup-banner-render-polish.md) | IMPLEMENTED |
| [archive/2026-05-01-startup-tte-config-diagnostics.md](../specs/archive/2026-05-01-startup-tte-config-diagnostics.md) | IMPLEMENTED |
| [archive/2026-05-01-startup-tte-pipeline-correctness.md](../specs/archive/2026-05-01-startup-tte-pipeline-correctness.md) | IMPLEMENTED |
| [archive/2026-05-01-thinking-widget-anim-improvements-spec.md](../specs/archive/2026-05-01-thinking-widget-anim-improvements-spec.md) | IMPLEMENTED |
| [archive/2026-05-02-thinking-widget-gradient-randomization-spec.md](../specs/archive/2026-05-02-thinking-widget-gradient-randomization-spec.md) | IMPLEMENTED |
| [archive/2026-05-04-bundled-hero-gradient-parity-spec.md](../specs/archive/2026-05-04-bundled-hero-gradient-parity-spec.md) | IMPLEMENTED |
| [archive/2026-05-04-bundled-tte-gradient-stops-spec.md](../specs/archive/2026-05-04-bundled-tte-gradient-stops-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-bash-toolblock-header-completeness-spec.md](../specs/archive/2026-05-09-bash-toolblock-header-completeness-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-code-block-phase-glyph-spec.md](../specs/archive/2026-05-09-code-block-phase-glyph-spec.md) | BLOCKED-BY-FREEZE |
| [archive/2026-05-09-drawille-skin-palette-spec.md](../specs/archive/2026-05-09-drawille-skin-palette-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-liveness-signal-single-source-spec.md](../specs/archive/2026-05-09-liveness-signal-single-source-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-markdown-typography-and-code-phase-spec.md](../specs/archive/2026-05-09-markdown-typography-and-code-phase-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-screenshot-audit-report.md](../specs/archive/2026-05-09-screenshot-audit-report.md) | No matching status header |
| [archive/2026-05-09-stream-code-rightedge-clip-spec.md](../specs/archive/2026-05-09-stream-code-rightedge-clip-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-stream-content-duplication-spec.md](../specs/archive/2026-05-09-stream-content-duplication-spec.md) | IMPLEMENTED (2026-05-09) |
| [archive/2026-05-09-stream-dedup-emoji-suffix-spec.md](../specs/archive/2026-05-09-stream-dedup-emoji-suffix-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-stream-dedup-followup-spec.md](../specs/archive/2026-05-09-stream-dedup-followup-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-stream-heading-rule-split-spec.md](../specs/archive/2026-05-09-stream-heading-rule-split-spec.md) | IMPLEMENTED |
| [archive/2026-05-09-streaming-render-audit.md](../specs/archive/2026-05-09-streaming-render-audit.md) | No matching status header |
| [archive/2026-05-09-thinking-widget-emoji-wrap-spec.md](../specs/archive/2026-05-09-thinking-widget-emoji-wrap-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-browser-tool-header-completeness-spec.md](../specs/archive/2026-05-10-browser-tool-header-completeness-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-esf-missed-branches-spec.md](../specs/archive/2026-05-10-esf-missed-branches-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-footer-phase-glyph-spec.md](../specs/archive/2026-05-10-footer-phase-glyph-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-nameplate-and-emoji-dedup-polish-spec.md](../specs/archive/2026-05-10-nameplate-and-emoji-dedup-polish-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-prose-fence-routing-hardening-spec.md](../specs/archive/2026-05-10-prose-fence-routing-hardening-spec.md) | IMPLEMENTED (2026-05-10) |
| [archive/2026-05-10-screenshot-audit-news-session.md](../specs/archive/2026-05-10-screenshot-audit-news-session.md) | FINDINGS |
| [archive/2026-05-10-section-rule-wrap-and-spacing-spec.md](../specs/archive/2026-05-10-section-rule-wrap-and-spacing-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-startup-banner-and-skills-panel-spec.md](../specs/archive/2026-05-10-startup-banner-and-skills-panel-spec.md) | IMPLEMENTED |
| [archive/2026-05-10-stream-cumulative-prefix-dedup-spec.md](../specs/archive/2026-05-10-stream-cumulative-prefix-dedup-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-aff1-affordance-gating-spec.md](../specs/archive/2026-05-11-aff1-affordance-gating-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-brf1-browser-snapshot-renderer-spec.md](../specs/archive/2026-05-11-brf1-browser-snapshot-renderer-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-cross-section-dup-prefix-tolerance-spec.md](../specs/archive/2026-05-11-cross-section-dup-prefix-tolerance-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-csdp2-trailing-emoji-dedup-spec.md](../specs/archive/2026-05-11-csdp2-trailing-emoji-dedup-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-intra-section-prose-dup-spec.md](../specs/archive/2026-05-11-intra-section-prose-dup-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-mcl1-microcopy-leak-spec.md](../specs/archive/2026-05-11-mcl1-microcopy-leak-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-screenshot-audit-news-session.md](../specs/archive/2026-05-11-screenshot-audit-news-session.md) | No matching status header |
| [archive/2026-05-11-screenshot-audit-report.md](../specs/archive/2026-05-11-screenshot-audit-report.md) | No matching status header |
| [archive/2026-05-11-shortcode-line-boundary-spec.md](../specs/archive/2026-05-11-shortcode-line-boundary-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-stall-coalesce-spec.md](../specs/archive/2026-05-11-stall-coalesce-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-stall-escalation-spec.md](../specs/archive/2026-05-11-stall-escalation-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-stalled-flock-audit.md](../specs/archive/2026-05-11-stalled-flock-audit.md) | No matching status header |
| [archive/2026-05-11-tfb1-tool-fallback-body-spec.md](../specs/archive/2026-05-11-tfb1-tool-fallback-body-spec.md) | IMPLEMENTED |
| [archive/2026-05-11-tool-hallucination-affordance-spec.md](../specs/archive/2026-05-11-tool-hallucination-affordance-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-animation-crossfade-spec.md](../specs/archive/2026-05-12-animation-crossfade-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-animation-eh-promotion-spec.md](../specs/archive/2026-05-12-animation-eh-promotion-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-app-startup-thread-spec.md](../specs/archive/2026-05-12-app-startup-thread-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-composer-residue-spec.md](../specs/archive/2026-05-12-composer-residue-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-exception-coverage-spec.md](../specs/archive/2026-05-12-exception-coverage-spec.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-12-jeu-1-json-escape-unwrap-spec.md](../specs/archive/2026-05-12-jeu-1-json-escape-unwrap-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-lifecycle-timers-spec.md](../specs/archive/2026-05-12-lifecycle-timers-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-mnav-1-mcp-navigate-suffix-match-spec.md](../specs/archive/2026-05-12-mnav-1-mcp-navigate-suffix-match-spec.md) | IMPLEMENTED (2026-05-12) |
| [archive/2026-05-12-output-panel-spec-reconcile-spec.md](../specs/archive/2026-05-12-output-panel-spec-reconcile-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-preview-worker-eh-spec.md](../specs/archive/2026-05-12-preview-worker-eh-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-prose-renderline-perf-spec.md](../specs/archive/2026-05-12-prose-renderline-perf-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-skin-generator-reconcile-spec.md](../specs/archive/2026-05-12-skin-generator-reconcile-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-stall-perception-budget-spec.md](../specs/archive/2026-05-12-stall-perception-budget-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-swf-1-result-key-suppression-spec.md](../specs/archive/2026-05-12-swf-1-result-key-suppression-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-tlw-1-tool-loop-warning-banner-spec.md](../specs/archive/2026-05-12-tlw-1-tool-loop-warning-banner-spec.md) | IMPLEMENTED (2026-05-12) |
| [archive/2026-05-12-tool-block-er-body-spec.md](../specs/archive/2026-05-12-tool-block-er-body-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-tool-block-microcopy-skin-spec.md](../specs/archive/2026-05-12-tool-block-microcopy-skin-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-tool-block-overrides-spec.md](../specs/archive/2026-05-12-tool-block-overrides-spec.md) | IMPLEMENTED |
| [archive/2026-05-12-tool-body-ux-audit.md](../specs/archive/2026-05-12-tool-body-ux-audit.md) | This may be intentional (single-nameplate-per-turn). Calling out as **LOW** because the concept doc (`concept.md` §4 redundant signals) explicitly says role nameplate is per-turn not per-block. Including here only to confirm we don't want to revisit. |
| [archive/2026-05-12-urlr-1-snapshot-url-highlight-scope-spec.md](../specs/archive/2026-05-12-urlr-1-snapshot-url-highlight-scope-spec.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-deep-audit-v2.md](../specs/archive/2026-05-13-tui-deep-audit-v2.md) | No matching status header |
| [archive/2026-05-13-tui-deep-audit.md](../specs/archive/2026-05-13-tui-deep-audit.md) | No matching status header |
| [archive/2026-05-13-tui-spec-01-ansi-unify.md](../specs/archive/2026-05-13-tui-spec-01-ansi-unify.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-02-mcp-name-parser.md](../specs/archive/2026-05-13-tui-spec-02-mcp-name-parser.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-03-anim-engine-registry.md](../specs/archive/2026-05-13-tui-spec-03-anim-engine-registry.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-04-app-shrink.md](../specs/archive/2026-05-13-tui-spec-04-app-shrink.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-05-thread-state-discipline.md](../specs/archive/2026-05-13-tui-spec-05-thread-state-discipline.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-06-is-mounted-sweep.md](../specs/archive/2026-05-13-tui-spec-06-is-mounted-sweep.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md](../specs/archive/2026-05-13-tui-spec-07-renderer-swap-and-emoji-dedup.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-08-flush-state-reset.md](../specs/archive/2026-05-13-tui-spec-08-flush-state-reset.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-09-microcopy-and-dead-branches.md](../specs/archive/2026-05-13-tui-spec-09-microcopy-and-dead-branches.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-10-tool-header-mixin-mro.md](../specs/archive/2026-05-13-tui-spec-10-tool-header-mixin-mro.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-11-modal-arbiter-consistency.md](../specs/archive/2026-05-13-tui-spec-11-modal-arbiter-consistency.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-12-skin-correctness-and-drift-gates.md](../specs/archive/2026-05-13-tui-spec-12-skin-correctness-and-drift-gates.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-13-perf-and-io.md](../specs/archive/2026-05-13-tui-spec-13-perf-and-io.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-14-architecture-hygiene.md](../specs/archive/2026-05-13-tui-spec-14-architecture-hygiene.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-15-lifecycle-ii.md](../specs/archive/2026-05-13-tui-spec-15-lifecycle-ii.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-16-streaming-gaps-ii.md](../specs/archive/2026-05-13-tui-spec-16-streaming-gaps-ii.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-17-modal-arbiter-assist-ii.md](../specs/archive/2026-05-13-tui-spec-17-modal-arbiter-assist-ii.md) | IMPLEMENTED (2026-05-13) |
| [archive/2026-05-13-tui-spec-18-skin-animation-ii.md](../specs/archive/2026-05-13-tui-spec-18-skin-animation-ii.md) | IMPLEMENTED |
| [archive/2026-05-13-tui-spec-19-io-exc-test-discipline.md](../specs/archive/2026-05-13-tui-spec-19-io-exc-test-discipline.md) | IMPLEMENTED |
| [archive/2026-05-14-tui-deep-audit-v3.md](../specs/archive/2026-05-14-tui-deep-audit-v3.md) | DRAFT (audit only — fix specs to follow) |
| [archive/2026-05-14-tui-deep-audit-v4.md](../specs/archive/2026-05-14-tui-deep-audit-v4.md) | DRAFT (audit only — fix specs to follow) |
| [archive/2026-05-14-tui-spec-20-streaming-gaps-iii.md](../specs/archive/2026-05-14-tui-spec-20-streaming-gaps-iii.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-21-tool-blocks-iii.md](../specs/archive/2026-05-14-tui-spec-21-tool-blocks-iii.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-22-skin-animation-iii.md](../specs/archive/2026-05-14-tui-spec-22-skin-animation-iii.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-23-composer-overlays-iii.md](../specs/archive/2026-05-14-tui-spec-23-composer-overlays-iii.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-24-app-services-iii.md](../specs/archive/2026-05-14-tui-spec-24-app-services-iii.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-25-hygiene-iii.md](../specs/archive/2026-05-14-tui-spec-25-hygiene-iii.md) | IMPLEMENTED (2026-05-16) |
| [archive/2026-05-14-tui-spec-26-streaming-iv.md](../specs/archive/2026-05-14-tui-spec-26-streaming-iv.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-27-tool-blocks-iv.md](../specs/archive/2026-05-14-tui-spec-27-tool-blocks-iv.md) | IMPLEMENTED |
| [archive/2026-05-14-tui-spec-28-skin-animation-iv.md](../specs/archive/2026-05-14-tui-spec-28-skin-animation-iv.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-29-composer-overlays-iv.md](../specs/archive/2026-05-14-tui-spec-29-composer-overlays-iv.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-30-app-services-iv.md](../specs/archive/2026-05-14-tui-spec-30-app-services-iv.md) | IMPLEMENTED (2026-05-14) |
| [archive/2026-05-14-tui-spec-31-hygiene-iv.md](../specs/archive/2026-05-14-tui-spec-31-hygiene-iv.md) | IMPLEMENTED |
| [archive/2026-05-15-tui-deep-audit-v5.md](../specs/archive/2026-05-15-tui-deep-audit-v5.md) | DRAFT (audit only — fix specs 32-37 to follow) |
| [archive/2026-05-15-tui-spec-32-streaming-v.md](../specs/archive/2026-05-15-tui-spec-32-streaming-v.md) | IMPLEMENTED (2026-05-15) |
| [archive/2026-05-15-tui-spec-33-tool-blocks-v.md](../specs/archive/2026-05-15-tui-spec-33-tool-blocks-v.md) | IMPLEMENTED |
| [archive/2026-05-15-tui-spec-34-skin-animation-v.md](../specs/archive/2026-05-15-tui-spec-34-skin-animation-v.md) | IMPLEMENTED |
| [archive/2026-05-15-tui-spec-35-composer-overlays-v.md](../specs/archive/2026-05-15-tui-spec-35-composer-overlays-v.md) | IMPLEMENTED |
| [archive/2026-05-15-tui-spec-36-app-services-v.md](../specs/archive/2026-05-15-tui-spec-36-app-services-v.md) | IMPLEMENTED (2026-05-15) |
| [archive/2026-05-15-tui-spec-37-hygiene-v.md](../specs/archive/2026-05-15-tui-spec-37-hygiene-v.md) | IMPLEMENTED |
| [archive/2026-05-15-tui-spec-38-v6-cleanup.md](../specs/archive/2026-05-15-tui-spec-38-v6-cleanup.md) | APPROVED (rev. 6 — closes pass-6 R6.1–R6.2; six review passes converged, 0 HIGH/0 MED remaining) |
| [archive/2026-05-15-tui-spec-39-deferred-gate-widenings.md](../specs/archive/2026-05-15-tui-spec-39-deferred-gate-widenings.md) | IMPLEMENTED (commits `7227f4793` + `13f5c51a3` + `92a0b6b89`; merged to feat/textual-migration 2026-05-16) |
| [archive/2026-05-16-app-workspace-service-migration-spec.md](../specs/archive/2026-05-16-app-workspace-service-migration-spec.md) | APPROVED |
| [archive/2026-05-16-composer-rollback-races-spec.md](../specs/archive/2026-05-16-composer-rollback-races-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-composer-smell-refactors-spec.md](../specs/archive/2026-05-16-composer-smell-refactors-spec.md) | DRAFT |
| [archive/2026-05-16-exception-discipline-pass-spec.md](../specs/archive/2026-05-16-exception-discipline-pass-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-misc-med-app-composer-spec.md](../specs/archive/2026-05-16-misc-med-app-composer-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-misc-med-overlays-spec.md](../specs/archive/2026-05-16-misc-med-overlays-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-misc-med-skin-spec.md](../specs/archive/2026-05-16-misc-med-skin-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-misc-med-spec.md](../specs/archive/2026-05-16-misc-med-spec.md) | IMPLEMENTED — all 4 sub-specs closed (skin 761fbb428, widgets dcc40e7d0, overlays 05b927818, app-composer 0213591a1) |
| [archive/2026-05-16-misc-med-widgets-spec.md](../specs/archive/2026-05-16-misc-med-widgets-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-osc-writer-svc3-8-enforcement-spec.md](../specs/archive/2026-05-16-osc-writer-svc3-8-enforcement-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-output-stream-gate-flush-spec.md](../specs/archive/2026-05-16-output-stream-gate-flush-spec.md) | DRAFT |
| [archive/2026-05-16-overlays-high-spec.md](../specs/archive/2026-05-16-overlays-high-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-plan-panel-chokepoint-spec.md](../specs/archive/2026-05-16-plan-panel-chokepoint-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-services-logging-bash-worker-spec.md](../specs/archive/2026-05-16-services-logging-bash-worker-spec.md) | DRAFT |
| [archive/2026-05-16-skin-thread-safety-spec.md](../specs/archive/2026-05-16-skin-thread-safety-spec.md) | IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382. |
| [archive/2026-05-16-skin-token-bypass-elimination-spec.md](../specs/archive/2026-05-16-skin-token-bypass-elimination-spec.md) | APPROVED |
| [archive/2026-05-16-skin-validator-revival-spec.md](../specs/archive/2026-05-16-skin-validator-revival-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-subagent-display-A-event-vocabulary-spec.md](../specs/archive/2026-05-16-subagent-display-A-event-vocabulary-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-subagent-display-B-tui-routing-spec.md](../specs/archive/2026-05-16-subagent-display-B-tui-routing-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-subagent-display-C-tui-nesting-spec.md](../specs/archive/2026-05-16-subagent-display-C-tui-nesting-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tool-block-high-spec.md](../specs/archive/2026-05-16-tool-block-high-spec.md) | IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382. |
| [archive/2026-05-16-tool-block-med-spec.md](../specs/archive/2026-05-16-tool-block-med-spec.md) | IMPLEMENTED — Part A (e30b0c26a..e4a3fd807) + Part B (concept v3.7 doc, 48b427abc); 38+9+14 tests pass |
| [archive/2026-05-16-tool-block-v37-drift-fixups-spec.md](../specs/archive/2026-05-16-tool-block-v37-drift-fixups-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-app-services-cleanup-spec.md](../specs/archive/2026-05-16-tui-audit-app-services-cleanup-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-composer-polish-spec.md](../specs/archive/2026-05-16-tui-audit-composer-polish-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-overlay-bindings-spec.md](../specs/archive/2026-05-16-tui-audit-overlay-bindings-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-skin-thread-safety-spec.md](../specs/archive/2026-05-16-tui-audit-skin-thread-safety-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-spec-set.md](../specs/archive/2026-05-16-tui-audit-spec-set.md) | No matching status header |
| [archive/2026-05-16-tui-audit-tool-block-reconciliation-spec.md](../specs/archive/2026-05-16-tui-audit-tool-block-reconciliation-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-audit-widget-leaks-spec.md](../specs/archive/2026-05-16-tui-audit-widget-leaks-spec.md) | IMPLEMENTED |
| [archive/2026-05-16-tui-deep-audit.md](../specs/archive/2026-05-16-tui-deep-audit.md) | No matching status header |
| [archive/2026-05-16-tui-lifecycle-timer-hygiene-spec.md](../specs/archive/2026-05-16-tui-lifecycle-timer-hygiene-spec.md) | DRAFT |
| [archive/2026-05-16-widgets-high-spec.md](../specs/archive/2026-05-16-widgets-high-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-skill-tool-renderer-spec.md](../specs/archive/2026-05-17-skill-tool-renderer-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-A-invariant-restore-spec.md](../specs/archive/2026-05-17-tui-deep-fix-A-invariant-restore-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-B-composer-defects-spec.md](../specs/archive/2026-05-17-tui-deep-fix-B-composer-defects-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-C-output-mount-spec.md](../specs/archive/2026-05-17-tui-deep-fix-C-output-mount-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-D-core-lifecycle-spec.md](../specs/archive/2026-05-17-tui-deep-fix-D-core-lifecycle-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-E-overlay-anim-spec.md](../specs/archive/2026-05-17-tui-deep-fix-E-overlay-anim-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-F-skin-theme-spec.md](../specs/archive/2026-05-17-tui-deep-fix-F-skin-theme-spec.md) | IMPLEMENTED |
| [archive/2026-05-17-tui-deep-fix-G-exception-hygiene-spec.md](../specs/archive/2026-05-17-tui-deep-fix-G-exception-hygiene-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-a-app-lifecycle-spec.md](../specs/archive/2026-05-18-aud2-a-app-lifecycle-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-b-streaming-tools-spec.md](../specs/archive/2026-05-18-aud2-b-streaming-tools-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-c-body-renderers-spec.md](../specs/archive/2026-05-18-aud2-c-body-renderers-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-d-input-composer-spec.md](../specs/archive/2026-05-18-aud2-d-input-composer-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-e-overlays-spec.md](../specs/archive/2026-05-18-aud2-e-overlays-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-f-animation-spec.md](../specs/archive/2026-05-18-aud2-f-animation-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-g-theme-skin-spec.md](../specs/archive/2026-05-18-aud2-g-theme-skin-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud2-h-services-misc-spec.md](../specs/archive/2026-05-18-aud2-h-services-misc-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud7-arg-args-row-restate-spec.md](../specs/archive/2026-05-18-aud7-arg-args-row-restate-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud7-json-tool-block-streaming-leak-spec.md](../specs/archive/2026-05-18-aud7-json-tool-block-streaming-leak-spec.md) | IMPLEMENTED |
| [archive/2026-05-18-aud7-md-markdown-typography-spec.md](../specs/archive/2026-05-18-aud7-md-markdown-typography-spec.md) | IMPLEMENTED |
| [archive/2026-05-19-screenshot-audit.md](../specs/archive/2026-05-19-screenshot-audit.md) | DRAFT |
| [archive/2026-05-19-skin-banner-figlet-art-spec.md](../specs/archive/2026-05-19-skin-banner-figlet-art-spec.md) | IMPLEMENTED |
| [archive/2026-10-10-upstream-gap-follow-up.md](../specs/archive/2026-10-10-upstream-gap-follow-up.md) | No matching status header |
| [archive/2026-10-11-markdown-branch-triage-handover.md](../specs/archive/2026-10-11-markdown-branch-triage-handover.md) | ALL DONE 2026-10-11. Steps 1 to 3 triage; step 4 port committed (366 pass, 1 pre-existing failure). |
| [archive/2026-10-11-stale-test-cleanup-handover.md](../specs/archive/2026-10-11-stale-test-cleanup-handover.md) | PARTLY DONE 2026-10-11. Three commits are local and not pushed. |
| [archive/2026-10-11-stale-tui-test-cleanup-handover.md](../specs/archive/2026-10-11-stale-tui-test-cleanup-handover.md) | No matching status header |
| [archive/2026-10-11-upstream-29-disposition.md](../specs/archive/2026-10-11-upstream-29-disposition.md) | No matching status header |
| [archive/AUDIT_imagebar_paste_drop_2026-05-09.md](../specs/archive/AUDIT_imagebar_paste_drop_2026-05-09.md) | DRAFT |
| [archive/SPEC-KM-REFRESH.md](../specs/archive/SPEC-KM-REFRESH.md) | IMPLEMENTED |
| [archive/SPEC-STARTUP-OPT-1-PARALLEL-TTE.md](../specs/archive/SPEC-STARTUP-OPT-1-PARALLEL-TTE.md) | IMPLEMENTED |
| [archive/SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER.md](../specs/archive/SPEC-STARTUP-OPT-2-PRELAUNCH-WORKER.md) | IMPLEMENTED |
| [archive/SPEC-STARTUP-OPT-3-BANNER-GEO-CACHE.md](../specs/archive/SPEC-STARTUP-OPT-3-BANNER-GEO-CACHE.md) | IMPLEMENTED |
| [archive/SPEC-STARTUP-OPT-4-DEFERRED-BANNER-DATA.md](../specs/archive/SPEC-STARTUP-OPT-4-DEFERRED-BANNER-DATA.md) | IMPLEMENTED |
| [archive/SPEC-TTE-POST-FADE.md](../specs/archive/SPEC-TTE-POST-FADE.md) | IMPLEMENTED |
| [archive/SPEC-TTE-SETTLE-DIRECTION.md](../specs/archive/SPEC-TTE-SETTLE-DIRECTION.md) | IMPLEMENTED |
| [archive/SPEC-TTE-per-skin-startup.md](../specs/archive/SPEC-TTE-per-skin-startup.md) | IMPLEMENTED |
| [archive/anim-perf-notes.md](../specs/archive/anim-perf-notes.md) | No matching status header |
| [archive/aud3_app_lifecycle.md](../specs/archive/aud3_app_lifecycle.md) | No matching status header |
| [archive/aud3_composer.md](../specs/archive/aud3_composer.md) | No matching status header |
| [archive/aud3_overlays_widgets.md](../specs/archive/aud3_overlays_widgets.md) | No matching status header |
| [archive/aud3_services_skin.md](../specs/archive/aud3_services_skin.md) | No matching status header |
| [archive/aud3_streaming.md](../specs/archive/aud3_streaming.md) | No matching status header |
| [archive/aud3_tool_blocks.md](../specs/archive/aud3_tool_blocks.md) | No matching status header |
| [archive/aud5-scrollbar-browser-renderer-spec.md](../specs/archive/aud5-scrollbar-browser-renderer-spec.md) | IMPLEMENTED |
| [archive/aud5-tool-body-rendering-spec.md](../specs/archive/aud5-tool-body-rendering-spec.md) | IMPLEMENTED |
| [archive/aud6-arg-preview-redundancy-spec.md](../specs/archive/aud6-arg-preview-redundancy-spec.md) | IMPLEMENTED |
| [archive/aud6-renderer-swap-early-return-spec.md](../specs/archive/aud6-renderer-swap-early-return-spec.md) | IMPLEMENTED |
| [archive/aud7-custom-renderer-hardening-spec.md](../specs/archive/aud7-custom-renderer-hardening-spec.md) | IMPLEMENTED |
| [archive/aud8-md-spec.md](../specs/archive/aud8-md-spec.md) | IMPLEMENTED |
| [archive/aud8-skl-spec.md](../specs/archive/aud8-skl-spec.md) | IMPLEMENTED |
| [archive/aud8-snp-spec.md](../specs/archive/aud8-snp-spec.md) | IMPLEMENTED |
| [archive/audit-v3-2026-05-14/app_services.md](../specs/archive/audit-v3-2026-05-14/app_services.md) | No matching status header |
| [archive/audit-v3-2026-05-14/composer_overlays.md](../specs/archive/audit-v3-2026-05-14/composer_overlays.md) | No matching status header |
| [archive/audit-v3-2026-05-14/hygiene_widgets.md](../specs/archive/audit-v3-2026-05-14/hygiene_widgets.md) | No matching status header |
| [archive/audit-v3-2026-05-14/skin_animation.md](../specs/archive/audit-v3-2026-05-14/skin_animation.md) | No matching status header |
| [archive/audit-v3-2026-05-14/streaming.md](../specs/archive/audit-v3-2026-05-14/streaming.md) | No matching status header |
| [archive/audit-v3-2026-05-14/tool_blocks.md](../specs/archive/audit-v3-2026-05-14/tool_blocks.md) | No matching status header |
| [archive/audit-v4-2026-05-14/app_services.md](../specs/archive/audit-v4-2026-05-14/app_services.md) | No matching status header |
| [archive/audit-v4-2026-05-14/composer_overlays.md](../specs/archive/audit-v4-2026-05-14/composer_overlays.md) | No matching status header |
| [archive/audit-v4-2026-05-14/hygiene_widgets.md](../specs/archive/audit-v4-2026-05-14/hygiene_widgets.md) | No matching status header |
| [archive/audit-v4-2026-05-14/skin_animation.md](../specs/archive/audit-v4-2026-05-14/skin_animation.md) | No matching status header |
| [archive/audit-v4-2026-05-14/streaming.md](../specs/archive/audit-v4-2026-05-14/streaming.md) | No matching status header |
| [archive/audit-v4-2026-05-14/tool_blocks.md](../specs/archive/audit-v4-2026-05-14/tool_blocks.md) | No matching status header |
| [archive/audit-v5-2026-05-15/app_services.md](../specs/archive/audit-v5-2026-05-15/app_services.md) | No matching status header |
| [archive/audit-v5-2026-05-15/composer_overlays.md](../specs/archive/audit-v5-2026-05-15/composer_overlays.md) | No matching status header |
| [archive/audit-v5-2026-05-15/hygiene_widgets.md](../specs/archive/audit-v5-2026-05-15/hygiene_widgets.md) | No matching status header |
| [archive/audit-v5-2026-05-15/skin_animation.md](../specs/archive/audit-v5-2026-05-15/skin_animation.md) | No matching status header |
| [archive/audit-v5-2026-05-15/streaming.md](../specs/archive/audit-v5-2026-05-15/streaming.md) | No matching status header |
| [archive/audit-v5-2026-05-15/tool_blocks.md](../specs/archive/audit-v5-2026-05-15/tool_blocks.md) | No matching status header |
| [archive/audit-v6-2026-05-15/app_services.md](../specs/archive/audit-v6-2026-05-15/app_services.md) | No matching status header |
| [archive/audit-v6-2026-05-15/composer_overlays.md](../specs/archive/audit-v6-2026-05-15/composer_overlays.md) | No matching status header |
| [archive/audit-v6-2026-05-15/hygiene_widgets.md](../specs/archive/audit-v6-2026-05-15/hygiene_widgets.md) | No matching status header |
| [archive/audit-v6-2026-05-15/skin_animation.md](../specs/archive/audit-v6-2026-05-15/skin_animation.md) | No matching status header |
| [archive/audit-v6-2026-05-15/streaming.md](../specs/archive/audit-v6-2026-05-15/streaming.md) | No matching status header |
| [archive/audit-v6-2026-05-15/tool_blocks.md](../specs/archive/audit-v6-2026-05-15/tool_blocks.md) | No matching status header |
| [archive/audit_2026-05-03_FINAL.md](../specs/archive/audit_2026-05-03_FINAL.md) | No matching status header |
| [archive/audit_2026-05-03_anim_skin_tte.md](../specs/archive/audit_2026-05-03_anim_skin_tte.md) | No matching status header |
| [archive/audit_2026-05-03_composer.md](../specs/archive/audit_2026-05-03_composer.md) | No matching status header |
| [archive/audit_2026-05-03_output_streaming.md](../specs/archive/audit_2026-05-03_output_streaming.md) | No matching status header |
| [archive/audit_2026-05-03_overlays_focus.md](../specs/archive/audit_2026-05-03_overlays_focus.md) | No matching status header |
| [archive/audit_2026-05-03_services_lifecycle.md](../specs/archive/audit_2026-05-03_services_lifecycle.md) | No matching status header |
| [archive/audit_2026-05-03_tool_blocks.md](../specs/archive/audit_2026-05-03_tool_blocks.md) | No matching status header |
| [archive/audit_2026-05-03_tool_blocks_round2.md](../specs/archive/audit_2026-05-03_tool_blocks_round2.md) | No matching status header |
| [archive/audit_2026-05-09_browser_news_session.md](../specs/archive/audit_2026-05-09_browser_news_session.md) | No matching status header |
| [archive/audit_2026-05-16_app_services.md](../specs/archive/audit_2026-05-16_app_services.md) | No matching status header |
| [archive/audit_2026-05-16_composer.md](../specs/archive/audit_2026-05-16_composer.md) | No matching status header |
| [archive/audit_2026-05-16_overlays.md](../specs/archive/audit_2026-05-16_overlays.md) | No matching status header |
| [archive/audit_2026-05-16_post_v3.7_baseline.md](../specs/archive/audit_2026-05-16_post_v3.7_baseline.md) | No matching status header |
| [archive/audit_2026-05-16_skin.md](../specs/archive/audit_2026-05-16_skin.md) | No matching status header |
| [archive/audit_2026-05-16_tool_blocks.md](../specs/archive/audit_2026-05-16_tool_blocks.md) | No matching status header |
| [archive/audit_2026-05-16_widgets.md](../specs/archive/audit_2026-05-16_widgets.md) | No matching status header |
| [archive/audit_2026_05_17_TUI_DEEP.md](../specs/archive/audit_2026_05_17_TUI_DEEP.md) | **ALL 7 SPECS IMPLEMENTED 2026-05-17** — see §7 below |
| [archive/audit_2026_05_17_part_anim_overlays.md](../specs/archive/audit_2026_05_17_part_anim_overlays.md) | No matching status header |
| [archive/audit_2026_05_17_part_composer.md](../specs/archive/audit_2026_05_17_part_composer.md) | No matching status header |
| [archive/audit_2026_05_17_part_core.md](../specs/archive/audit_2026_05_17_part_core.md) | No matching status header |
| [archive/audit_2026_05_17_part_output_rendering.md](../specs/archive/audit_2026_05_17_part_output_rendering.md) | No matching status header |
| [archive/audit_2026_05_17_part_skin_theme.md](../specs/archive/audit_2026_05_17_part_skin_theme.md) | No matching status header |
| [archive/audit_2026_05_17_part_tool_blocks.md](../specs/archive/audit_2026_05_17_part_tool_blocks.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_animation.md](../specs/archive/audit_2026_05_18_v2/partial_animation.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_app_lifecycle.md](../specs/archive/audit_2026_05_18_v2/partial_app_lifecycle.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_input_composer.md](../specs/archive/audit_2026_05_18_v2/partial_input_composer.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_overlays.md](../specs/archive/audit_2026_05_18_v2/partial_overlays.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_services.md](../specs/archive/audit_2026_05_18_v2/partial_services.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_skin.md](../specs/archive/audit_2026_05_18_v2/partial_skin.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_streaming.md](../specs/archive/audit_2026_05_18_v2/partial_streaming.md) | No matching status header |
| [archive/audit_2026_05_18_v2/partial_tool_blocks.md](../specs/archive/audit_2026_05_18_v2/partial_tool_blocks.md) | No matching status header |
| [archive/audit_composer_2026-04-28-status.md](../specs/archive/audit_composer_2026-04-28-status.md) | No matching status header |
| [archive/audit_composer_2026-04-28.md](../specs/archive/audit_composer_2026-04-28.md) | IMPLEMENTED (2026-04-28) |
| [archive/audit_layout_output_message_panels_2026-05-09.md](../specs/archive/audit_layout_output_message_panels_2026-05-09.md) | No matching status header |
| [archive/axis_bus_sweep.md](../specs/archive/axis_bus_sweep.md) | IMPLEMENTED (commit 9786046ad, 2026-04-27) |
| [archive/boid-spatial-grid-spec.md](../specs/archive/boid-spatial-grid-spec.md) | No matching status header |
| [archive/bottom-bar-design-spec.md](../specs/archive/bottom-bar-design-spec.md) | Design Reference v4.0 |
| [archive/claude-derived-project-rules.md](../specs/archive/claude-derived-project-rules.md) | No matching status header |
| [archive/commands-overlay-filter-spec.md](../specs/archive/commands-overlay-filter-spec.md) | No matching status header |
| [archive/completion-ui-design-spec.md](../specs/archive/completion-ui-design-spec.md) | Design Reference v2.0 |
| [archive/config-panel-fix-spec.md](../specs/archive/config-panel-fix-spec.md) | IMPLEMENTED |
| [archive/consolidationplan.md](../specs/archive/consolidationplan.md) | No matching status header |
| [archive/deferred-items-from-specs.md](../specs/archive/deferred-items-from-specs.md) | No matching status header |
| [archive/drawille-anim-perf-spec.md](../specs/archive/drawille-anim-perf-spec.md) | No matching status header |
| [archive/drawille-animations-v2-spec.md](../specs/archive/drawille-animations-v2-spec.md) | Draft 1 — 2026-04-18 |
| [archive/drawille-overlay-spec.md](../specs/archive/drawille-overlay-spec.md) | Draft |
| [archive/drawille-overlay-v2-spec.md](../specs/archive/drawille-overlay-v2-spec.md) | Draft 4 |
| [archive/execute-code-block-spec.md](../specs/archive/execute-code-block-spec.md) | Implemented |
| [archive/fix-double-system-message-spec.md](../specs/archive/fix-double-system-message-spec.md) | Draft |
| [archive/fix-system-prompt-mutation-spec.md](../specs/archive/fix-system-prompt-mutation-spec.md) | Verified against source — ready to implement |
| [archive/fix-tool-result-role-spec.md](../specs/archive/fix-tool-result-role-spec.md) | Draft |
| [archive/gh.md](../specs/archive/gh.md) | No matching status header |
| [archive/github-issue-double-system-message.md](../specs/archive/github-issue-double-system-message.md) | No matching status header |
| [archive/github-issue-system-prompt-mutation.md](../specs/archive/github-issue-system-prompt-mutation.md) | No matching status header |
| [archive/github-issue-tool-result-role.md](../specs/archive/github-issue-tool-result-role.md) | No matching status header |
| [archive/github-pr-local-model-context-fixes.md](../specs/archive/github-pr-local-model-context-fixes.md) | No matching status header |
| [archive/gutter_audit_2026_05_19.md](../specs/archive/gutter_audit_2026_05_19.md) | No matching status header |
| [archive/hermes-agent-backport-status.md](../specs/archive/hermes-agent-backport-status.md) | No matching status header |
| [archive/history-search-fix-spec.md](../specs/archive/history-search-fix-spec.md) | No matching status header |
| [archive/input-bar-undo.md](../specs/archive/input-bar-undo.md) | Implemented |
| [archive/invariant_lint_gates.md](../specs/archive/invariant_lint_gates.md) | IMPLEMENTED |
| [archive/keystroke_log_step6a.md](../specs/archive/keystroke_log_step6a.md) | IMPLEMENTED |
| [archive/kitty-graphics-charts.md](../specs/archive/kitty-graphics-charts.md) | Spec v7 (final) |
| [archive/m2-compact-layout-spec.md](../specs/archive/m2-compact-layout-spec.md) | SPEC — not started |
| [archive/m3-write-approval-diff-spec.md](../specs/archive/m3-write-approval-diff-spec.md) | SPEC — not started |
| [archive/m4-per-tool-spinner-identity-spec.md](../specs/archive/m4-per-tool-spinner-identity-spec.md) | No matching status header |
| [archive/main-sync-plan.md](../specs/archive/main-sync-plan.md) | No matching status header |
| [archive/markdown-demos.md](../specs/archive/markdown-demos.md) | No matching status header |
| [archive/multiline-input-spec.md](../specs/archive/multiline-input-spec.md) | Ready for implementation |
| [archive/nameplate_idle_animation_spec.md](../specs/archive/nameplate_idle_animation_spec.md) | IMPLEMENTED |
| [archive/nested-tool-tree-spec.md](../specs/archive/nested-tool-tree-spec.md) | No matching status header |
| [archive/note.md](../specs/archive/note.md) | No matching status header |
| [archive/ord-verification/SUMMARY.md](../specs/archive/ord-verification/SUMMARY.md) | No matching status header |
| [archive/output-pane-design-spec.md](../specs/archive/output-pane-design-spec.md) | Design Reference v1.0 |
| [archive/overlay-design-spec.md](../specs/archive/overlay-design-spec.md) | Design Reference v2.0 |
| [archive/perf_gaps_pm04_pm12.md](../specs/archive/perf_gaps_pm04_pm12.md) | IMPLEMENTED |
| [archive/picker-overlay-base-spec.md](../specs/archive/picker-overlay-base-spec.md) | No matching status header |
| [archive/preexisting.md](../specs/archive/preexisting.md) | No matching status header |
| [archive/prompt-design-md-skin-rework.md](../specs/archive/prompt-design-md-skin-rework.md) | DRAFT |
| [archive/quick_wins_a_visual_polish.md](../specs/archive/quick_wins_a_visual_polish.md) | IMPLEMENTED |
| [archive/quick_wins_b_footer_header.md](../specs/archive/quick_wins_b_footer_header.md) | IMPLEMENTED — commit c9d64f58a on worktree-worktree-quick-wins-b, merged into feat/textual-migration |
| [archive/quick_wins_c_services_contract.md](../specs/archive/quick_wins_c_services_contract.md) | IMPLEMENTED — commit 4d6565e38, branch feat/textual-migration, 2026-04-27 |
| [archive/re-highlighting-historical-code-blocks-skin-change.md](../specs/archive/re-highlighting-historical-code-blocks-skin-change.md) | implementation note |
| [archive/reasoning-flow-spec.md](../specs/archive/reasoning-flow-spec.md) | Draft 2026-04-17 (rev 2 — 8 issues fixed) |
| [archive/reasoning-truncation-spec.md](../specs/archive/reasoning-truncation-spec.md) | No matching status header |
| [archive/render_test_prompt.md](../specs/archive/render_test_prompt.md) | No matching status header |
| [archive/rendereraudit.md](../specs/archive/rendereraudit.md) | No matching status header |
| [archive/response-flow-chunk-spec.md](../specs/archive/response-flow-chunk-spec.md) | Implemented |
| [archive/rev-search-cleanup.md](../specs/archive/rev-search-cleanup.md) | IMPLEMENTED |
| [archive/rich_output_test_prompts (copy).md](../specs/archive/rich_output_test_prompts%20%28copy%29.md) | No matching status header |
| [archive/rich_output_test_prompts.md](../specs/archive/rich_output_test_prompts.md) | No matching status header |
| [archive/schedule-fast-commands-spec.md](../specs/archive/schedule-fast-commands-spec.md) | Draft |
| [archive/sdf-morph-engine-spec.md](../specs/archive/sdf-morph-engine-spec.md) | Draft 2 — 2026-04-18 |
| [archive/skill-dollar-prefix-spec.md](../specs/archive/skill-dollar-prefix-spec.md) | No matching status header |
| [archive/skin-tabbed-picker-spec.md](../specs/archive/skin-tabbed-picker-spec.md) | READY |
| [archive/slash-command-tui-integration.md](../specs/archive/slash-command-tui-integration.md) | Draft |
| [archive/slot-identity-verification/SUMMARY.md](../specs/archive/slot-identity-verification/SUMMARY.md) | No matching status header |
| [archive/spec-ac-skill-inline-completion.md](../specs/archive/spec-ac-skill-inline-completion.md) | IMPLEMENTED |
| [archive/spec-anim-panel-wiring.md](../specs/archive/spec-anim-panel-wiring.md) | IMPLEMENTED |
| [archive/spec-ansk-h2-h3-h4-anim-tte-fixes.md](../specs/archive/spec-ansk-h2-h3-h4-anim-tte-fixes.md) | IMPLEMENTED |
| [archive/spec-banner-hierarchy-2026-05-01.md](../specs/archive/spec-banner-hierarchy-2026-05-01.md) | IMPLEMENTED |
| [archive/spec-banner-layout-2026-05-01.md](../specs/archive/spec-banner-layout-2026-05-01.md) | IMPLEMENTED |
| [archive/spec-banner-truncation-2026-05-01.md](../specs/archive/spec-banner-truncation-2026-05-01.md) | IMPLEMENTED |
| [archive/spec-bottom-chrome-consolidation.md](../specs/archive/spec-bottom-chrome-consolidation.md) | IMPLEMENTED |
| [archive/spec-builtin-skins-migration.md](../specs/archive/spec-builtin-skins-migration.md) | IMPLEMENTED |
| [archive/spec-cd-h1-h4-composer-dispatch-picker.md](../specs/archive/spec-cd-h1-h4-composer-dispatch-picker.md) | IMPLEMENTED |
| [archive/spec-cd-h2-h3-composer-assist-mode-sync.md](../specs/archive/spec-cd-h2-h3-composer-assist-mode-sync.md) | IMPLEMENTED |
| [archive/spec-chip-legend-f1.md](../specs/archive/spec-chip-legend-f1.md) | IMPLEMENTED |
| [archive/spec-composer-status-polish-2026-05-01.md](../specs/archive/spec-composer-status-polish-2026-05-01.md) | IMPLEMENTED |
| [archive/spec-cp-channels.md](../specs/archive/spec-cp-channels.md) | DRAFT |
| [archive/spec-cp-feedback.md](../specs/archive/spec-cp-feedback.md) | IMPLEMENTED |
| [archive/spec-cwd-statusbar.md](../specs/archive/spec-cwd-statusbar.md) | IMPLEMENTED |
| [archive/spec-dd-policy.md](../specs/archive/spec-dd-policy.md) | IMPLEMENTED |
| [archive/spec-hint-bar-startup-hs1-hs2.md](../specs/archive/spec-hint-bar-startup-hs1-hs2.md) | IMPLEMENTED |
| [archive/spec-ib-interactive.md](../specs/archive/spec-ib-interactive.md) | IMPLEMENTED |
| [archive/spec-ib-visibility.md](../specs/archive/spec-ib-visibility.md) | IMPLEMENTED |
| [archive/spec-ib-visual.md](../specs/archive/spec-ib-visual.md) | IMPLEMENTED |
| [archive/spec-iib-a11y.md](../specs/archive/spec-iib-a11y.md) | DRAFT |
| [archive/spec-iib-lifecycle.md](../specs/archive/spec-iib-lifecycle.md) | IMPLEMENTED |
| [archive/spec-kb-layout-parity.md](../specs/archive/spec-kb-layout-parity.md) | IMPLEMENTED (2026-05-09) |
| [archive/spec-kb-user-config.md](../specs/archive/spec-kb-user-config.md) | DRAFT |
| [archive/spec-lp-col-canonical-body-indent.md](../specs/archive/spec-lp-col-canonical-body-indent.md) | IMPLEMENTED |
| [archive/spec-lp-gutter-philosophy.md](../specs/archive/spec-lp-gutter-philosophy.md) | IMPLEMENTED |
| [archive/spec-lp-rhythm-vertical-margins.md](../specs/archive/spec-lp-rhythm-vertical-margins.md) | IMPLEMENTED |
| [archive/spec-med-residual-sweep.md](../specs/archive/spec-med-residual-sweep.md) | IMPLEMENTED |
| [archive/spec-mmp-lifecycle.md](../specs/archive/spec-mmp-lifecycle.md) | IMPLEMENTED |
| [archive/spec-mmp-render.md](../specs/archive/spec-mmp-render.md) | IMPLEMENTED |
| [archive/spec-mmp-viewport.md](../specs/archive/spec-mmp-viewport.md) | IMPLEMENTED |
| [archive/spec-os-h1-h2-h3-output-pane.md](../specs/archive/spec-os-h1-h2-h3-output-pane.md) | IMPLEMENTED |
| [archive/spec-os-h4-scroll-state-jumped.md](../specs/archive/spec-os-h4-scroll-state-jumped.md) | IMPLEMENTED |
| [archive/spec-ov-h1-h3-modal-arbiter.md](../specs/archive/spec-ov-h1-h3-modal-arbiter.md) | IMPLEMENTED |
| [archive/spec-ov-h4-tool-panel-help-overlay.md](../specs/archive/spec-ov-h4-tool-panel-help-overlay.md) | IMPLEMENTED |
| [archive/spec-ps-nonblocking.md](../specs/archive/spec-ps-nonblocking.md) | IMPLEMENTED |
| [archive/spec-ps-unify.md](../specs/archive/spec-ps-unify.md) | IMPLEMENTED |
| [archive/spec-skill-picker-descriptions.md](../specs/archive/spec-skill-picker-descriptions.md) | IMPLEMENTED |
| [archive/spec-svcaud-h1-h7-app-swallow-sweep.md](../specs/archive/spec-svcaud-h1-h7-app-swallow-sweep.md) | IMPLEMENTED |
| [archive/spec-tb-convergence-sweep.md](../specs/archive/spec-tb-convergence-sweep.md) | IMPLEMENTED |
| [archive/spec-tb-h1-toolgroup-state-err-sticky.md](../specs/archive/spec-tb-h1-toolgroup-state-err-sticky.md) | IMPLEMENTED |
| [archive/spec-tb-h2-view-state-history-index.md](../specs/archive/spec-tb-h2-view-state-history-index.md) | IMPLEMENTED |
| [archive/spec-tb-h3-h4-pressure-thresholds.md](../specs/archive/spec-tb-h3-h4-pressure-thresholds.md) | IMPLEMENTED |
| [archive/spec-workspace-autopop.md](../specs/archive/spec-workspace-autopop.md) | IMPLEMENTED |
| [archive/spec-workspace-stat-autopop.md](../specs/archive/spec-workspace-stat-autopop.md) | DRAFT |
| [archive/spec-workspace-stat.md](../specs/archive/spec-workspace-stat.md) | IMPLEMENTED |
| [archive/spec-x-consolidate.md](../specs/archive/spec-x-consolidate.md) | IMPLEMENTED |
| [archive/spec-x-design-tokens.md](../specs/archive/spec-x-design-tokens.md) | IMPLEMENTED |
| [archive/spec_ac_desc_completion_preview.md](../specs/archive/spec_ac_desc_completion_preview.md) | IMPLEMENTED |
| [archive/spec_anim_persist_defaults.md](../specs/archive/spec_anim_persist_defaults.md) | IMPLEMENTED |
| [archive/spec_anm_animation_safety.md](../specs/archive/spec_anm_animation_safety.md) | IMPLEMENTED |
| [archive/spec_approval_overlay_mask.md](../specs/archive/spec_approval_overlay_mask.md) | IMPLEMENTED |
| [archive/spec_apv_a_approval_overlay_render.md](../specs/archive/spec_apv_a_approval_overlay_render.md) | IMPLEMENTED |
| [archive/spec_apv_b_approval_fail_closed.md](../specs/archive/spec_apv_b_approval_fail_closed.md) | IMPLEMENTED |
| [archive/spec_apv_c_tool_block_approval_state.md](../specs/archive/spec_apv_c_tool_block_approval_state.md) | IMPLEMENTED |
| [archive/spec_apv_d_reasoning_and_separators.md](../specs/archive/spec_apv_d_reasoning_and_separators.md) | IMPLEMENTED |
| [archive/spec_apv_denied_marker.md](../specs/archive/spec_apv_denied_marker.md) | IMPLEMENTED |
| [archive/spec_apv_e_file_renderer_awaiting.md](../specs/archive/spec_apv_e_file_renderer_awaiting.md) | IMPLEMENTED |
| [archive/spec_apv_f_pilot_integration.md](../specs/archive/spec_apv_f_pilot_integration.md) | IMPLEMENTED |
| [archive/spec_apv_f_reasoning_routing.md](../specs/archive/spec_apv_f_reasoning_routing.md) | IMPLEMENTED |
| [archive/spec_apv_open_proposed_hint.md](../specs/archive/spec_apv_open_proposed_hint.md) | IMPLEMENTED |
| [archive/spec_ass_composer_assist_consolidation.md](../specs/archive/spec_ass_composer_assist_consolidation.md) | IMPLEMENTED |
| [archive/spec_aud3_al_app_lifecycle.md](../specs/archive/spec_aud3_al_app_lifecycle.md) | IMPLEMENTED |
| [archive/spec_aud3_ic_composer.md](../specs/archive/spec_aud3_ic_composer.md) | IMPLEMENTED |
| [archive/spec_aud3_ow_overlays.md](../specs/archive/spec_aud3_ow_overlays.md) | IMPLEMENTED |
| [archive/spec_aud3_sk_services_skin.md](../specs/archive/spec_aud3_sk_services_skin.md) | IMPLEMENTED |
| [archive/spec_aud3_st_streaming.md](../specs/archive/spec_aud3_st_streaming.md) | IMPLEMENTED |
| [archive/spec_aud3_tb_tool_blocks.md](../specs/archive/spec_aud3_tb_tool_blocks.md) | IMPLEMENTED |
| [archive/spec_aud4_al_app_lifecycle.md](../specs/archive/spec_aud4_al_app_lifecycle.md) | IMPLEMENTED |
| [archive/spec_aud4_an_animation.md](../specs/archive/spec_aud4_an_animation.md) | IMPLEMENTED |
| [archive/spec_aud4_ic1_composer_high_med.md](../specs/archive/spec_aud4_ic1_composer_high_med.md) | IMPLEMENTED |
| [archive/spec_aud4_ic2_composer_low.md](../specs/archive/spec_aud4_ic2_composer_low.md) | IMPLEMENTED |
| [archive/spec_aud4_ow_overlays.md](../specs/archive/spec_aud4_ow_overlays.md) | IMPLEMENTED |
| [archive/spec_aud4_sk_skin.md](../specs/archive/spec_aud4_sk_skin.md) | IMPLEMENTED |
| [archive/spec_aud4_st_streaming.md](../specs/archive/spec_aud4_st_streaming.md) | IMPLEMENTED |
| [archive/spec_aud4_sv_services.md](../specs/archive/spec_aud4_sv_services.md) | IMPLEMENTED |
| [archive/spec_aud4_tb_tool_blocks.md](../specs/archive/spec_aud4_tb_tool_blocks.md) | IMPLEMENTED |
| [archive/spec_aud_a_streaming_inline.md](../specs/archive/spec_aud_a_streaming_inline.md) | IMPLEMENTED |
| [archive/spec_aud_b_input_composer.md](../specs/archive/spec_aud_b_input_composer.md) | IMPLEMENTED |
| [archive/spec_aud_c_core_app_services.md](../specs/archive/spec_aud_c_core_app_services.md) | IMPLEMENTED |
| [archive/spec_aud_d_tool_block_wiring.md](../specs/archive/spec_aud_d_tool_block_wiring.md) | IMPLEMENTED |
| [archive/spec_aud_e_theme_registry.md](../specs/archive/spec_aud_e_theme_registry.md) | IMPLEMENTED |
| [archive/spec_aud_f_hygiene_coverage.md](../specs/archive/spec_aud_f_hygiene_coverage.md) | IMPLEMENTED |
| [archive/spec_aud_g_streaming_toolblock.md](../specs/archive/spec_aud_g_streaming_toolblock.md) | IMPLEMENTED |
| [archive/spec_aud_h_services_resource.md](../specs/archive/spec_aud_h_services_resource.md) | IMPLEMENTED |
| [archive/spec_aud_i_input_overlay.md](../specs/archive/spec_aud_i_input_overlay.md) | IMPLEMENTED |
| [archive/spec_aud_j_anim_hygiene.md](../specs/archive/spec_aud_j_anim_hygiene.md) | IMPLEMENTED |
| [archive/spec_aud_k_low_code.md](../specs/archive/spec_aud_k_low_code.md) | APPROVED |
| [archive/spec_aud_l_low_doc.md](../specs/archive/spec_aud_l_low_doc.md) | IMPLEMENTED |
| [archive/spec_axis_bus_sweep_v2.md](../specs/archive/spec_axis_bus_sweep_v2.md) | IMPLEMENTED |
| [archive/spec_br_console_renderer.md](../specs/archive/spec_br_console_renderer.md) | IMPLEMENTED |
| [archive/spec_br_nav_title_size.md](../specs/archive/spec_br_nav_title_size.md) | IMPLEMENTED |
| [archive/spec_br_navigate_renderer.md](../specs/archive/spec_br_navigate_renderer.md) | IMPLEMENTED |
| [archive/spec_br_snapshot_renderer.md](../specs/archive/spec_br_snapshot_renderer.md) | IMPLEMENTED |
| [archive/spec_chip_label_normalization.md](../specs/archive/spec_chip_label_normalization.md) | IMPLEMENTED |
| [archive/spec_chrome_dedup.md](../specs/archive/spec_chrome_dedup.md) | IMPLEMENTED |
| [archive/spec_clipboard_copy_paste.md](../specs/archive/spec_clipboard_copy_paste.md) | IMPLEMENTED |
| [archive/spec_committed_hr_resize.md](../specs/archive/spec_committed_hr_resize.md) | IMPLEMENTED |
| [archive/spec_composer_single_hint_row.md](../specs/archive/spec_composer_single_hint_row.md) | IMPLEMENTED |
| [archive/spec_crl_clear_contract.md](../specs/archive/spec_crl_clear_contract.md) | IMPLEMENTED |
| [archive/spec_css_skin_var_diagnostics.md](../specs/archive/spec_css_skin_var_diagnostics.md) | IMPLEMENTED |
| [archive/spec_da_a_thread_safety.md](../specs/archive/spec_da_a_thread_safety.md) | **IMPLEMENTED** |
| [archive/spec_da_b_error_taxonomy.md](../specs/archive/spec_da_b_error_taxonomy.md) | **IMPLEMENTED** |
| [archive/spec_da_c_tool_block_state_coverage.md](../specs/archive/spec_da_c_tool_block_state_coverage.md) | **IMPLEMENTED** |
| [archive/spec_da_d_skin_token_discipline.md](../specs/archive/spec_da_d_skin_token_discipline.md) | **IMPLEMENTED** |
| [archive/spec_da_e_overlay_lifecycle.md](../specs/archive/spec_da_e_overlay_lifecycle.md) | **IMPLEMENTED** |
| [archive/spec_da_f_composer_input.md](../specs/archive/spec_da_f_composer_input.md) | **IMPLEMENTED** |
| [archive/spec_da_g_widget_init_hygiene.md](../specs/archive/spec_da_g_widget_init_hygiene.md) | **IMPLEMENTED** |
| [archive/spec_da_h_exception_justification_quality.md](../specs/archive/spec_da_h_exception_justification_quality.md) | **IMPLEMENTED** |
| [archive/spec_da_i_unbounded_growth.md](../specs/archive/spec_da_i_unbounded_growth.md) | **IMPLEMENTED** |
| [archive/spec_da_j_dead_code_registry_drift.md](../specs/archive/spec_da_j_dead_code_registry_drift.md) | IMPLEMENTED |
| [archive/spec_decision_threading.md](../specs/archive/spec_decision_threading.md) | IMPLEMENTED |
| [archive/spec_denial_retry_policy.md](../specs/archive/spec_denial_retry_policy.md) | IMPLEMENTED |
| [archive/spec_eh_a_services.md](../specs/archive/spec_eh_a_services.md) | IMPLEMENTED |
| [archive/spec_eh_b_tool_blocks.md](../specs/archive/spec_eh_b_tool_blocks.md) | IMPLEMENTED |
| [archive/spec_eh_c_overlays.md](../specs/archive/spec_eh_c_overlays.md) | IMPLEMENTED |
| [archive/spec_eh_d_widgets.md](../specs/archive/spec_eh_d_widgets.md) | IMPLEMENTED |
| [archive/spec_eh_e_toplevel.md](../specs/archive/spec_eh_e_toplevel.md) | IMPLEMENTED |
| [archive/spec_emoji_shortcode_coverage.md](../specs/archive/spec_emoji_shortcode_coverage.md) | IMPLEMENTED |
| [archive/spec_emoji_shortcode_fallback.md](../specs/archive/spec_emoji_shortcode_fallback.md) | IMPLEMENTED |
| [archive/spec_env_truthy_unify.md](../specs/archive/spec_env_truthy_unify.md) | IMPLEMENTED (2026-05-13) |
| [archive/spec_eopd3_image_tail_dup.md](../specs/archive/spec_eopd3_image_tail_dup.md) | IMPLEMENTED |
| [archive/spec_eopd_exactly_once_paragraph_delivery.md](../specs/archive/spec_eopd_exactly_once_paragraph_delivery.md) | IMPLEMENTED |
| [archive/spec_exc_discipline_v2.md](../specs/archive/spec_exc_discipline_v2.md) | IMPLEMENTED |
| [archive/spec_execute_code_live_stream.md](../specs/archive/spec_execute_code_live_stream.md) | IMPLEMENTED |
| [archive/spec_execute_code_output_render.md](../specs/archive/spec_execute_code_output_render.md) | IMPLEMENTED |
| [archive/spec_execute_code_ux_fixes.md](../specs/archive/spec_execute_code_ux_fixes.md) | IMPLEMENTED |
| [archive/spec_failure_counter_reset.md](../specs/archive/spec_failure_counter_reset.md) | IMPLEMENTED |
| [archive/spec_fg_input_focus_guard.md](../specs/archive/spec_fg_input_focus_guard.md) | IMPLEMENTED |
| [archive/spec_file_renderer_no_double_render.md](../specs/archive/spec_file_renderer_no_double_render.md) | IMPLEMENTED |
| [archive/spec_footnote_divider_resize.md](../specs/archive/spec_footnote_divider_resize.md) | IMPLEMENTED |
| [archive/spec_group_header_freeze.md](../specs/archive/spec_group_header_freeze.md) | IMPLEMENTED |
| [archive/spec_gut_a_focus_redundant_signal.md](../specs/archive/spec_gut_a_focus_redundant_signal.md) | IMPLEMENTED |
| [archive/spec_gut_b_column_alignment.md](../specs/archive/spec_gut_b_column_alignment.md) | IMPLEMENTED |
| [archive/spec_gut_c_diff_gutter_unification.md](../specs/archive/spec_gut_c_diff_gutter_unification.md) | APPROVED |
| [archive/spec_gut_d_browse_pip_rail.md](../specs/archive/spec_gut_d_browse_pip_rail.md) | IMPLEMENTED |
| [archive/spec_gut_e_nested_rail_inheritance.md](../specs/archive/spec_gut_e_nested_rail_inheritance.md) | IMPLEMENTED |
| [archive/spec_hb1_hint_channel_discipline.md](../specs/archive/spec_hb1_hint_channel_discipline.md) | IMPLEMENTED |
| [archive/spec_hb2_hintbar_render.md](../specs/archive/spec_hb2_hintbar_render.md) | IMPLEMENTED |
| [archive/spec_il_gate_expansion.md](../specs/archive/spec_il_gate_expansion.md) | IMPLEMENTED |
| [archive/spec_inline_media_prose_split.md](../specs/archive/spec_inline_media_prose_split.md) | IMPLEMENTED |
| [archive/spec_lifecycle_timers_v2.md](../specs/archive/spec_lifecycle_timers_v2.md) | IMPLEMENTED |
| [archive/spec_logo_tte.md](../specs/archive/spec_logo_tte.md) | IMPLEMENTED |
| [archive/spec_md_block_resize.md](../specs/archive/spec_md_block_resize.md) | IMPLEMENTED |
| [archive/spec_mod_fix.md](../specs/archive/spec_mod_fix.md) | IMPLEMENTED |
| [archive/spec_mod_legacy_overlay_migration.md](../specs/archive/spec_mod_legacy_overlay_migration.md) | IMPLEMENTED |
| [archive/spec_mod_modal_arbiter.md](../specs/archive/spec_mod_modal_arbiter.md) | IMPLEMENTED |
| [archive/spec_mod_modal_arbiter_restore.md](../specs/archive/spec_mod_modal_arbiter_restore.md) | IMPLEMENTED |
| [archive/spec_msg_dedup_prefix.md](../specs/archive/spec_msg_dedup_prefix.md) | IMPLEMENTED |
| [archive/spec_msg_dedup_streaming.md](../specs/archive/spec_msg_dedup_streaming.md) | IMPLEMENTED |
| [archive/spec_msg_reflow.md](../specs/archive/spec_msg_reflow.md) | IMPLEMENTED |
| [archive/spec_prose_output_polish.md](../specs/archive/spec_prose_output_polish.md) | IMPLEMENTED |
| [archive/spec_r4_1_enter_binary_toggle.md](../specs/archive/spec_r4_1_enter_binary_toggle.md) | IMPLEMENTED |
| [archive/spec_r4_skin_contract_round2.md](../specs/archive/spec_r4_skin_contract_round2.md) | DRAFT |
| [archive/spec_reasoning_hr_resize.md](../specs/archive/spec_reasoning_hr_resize.md) | IMPLEMENTED |
| [archive/spec_render_emoji_indent.md](../specs/archive/spec_render_emoji_indent.md) | IMPLEMENTED |
| [archive/spec_renderer_swap_hardening.md](../specs/archive/spec_renderer_swap_hardening.md) | IMPLEMENTED |
| [archive/spec_renderers_concept_audit_fixes.md](../specs/archive/spec_renderers_concept_audit_fixes.md) | IMPLEMENTED |
| [archive/spec_response_flow_exception_hardening.md](../specs/archive/spec_response_flow_exception_hardening.md) | IMPLEMENTED |
| [archive/spec_rev_search_inline_ghost.md](../specs/archive/spec_rev_search_inline_ghost.md) | APPROVED |
| [archive/spec_rz_app_debounce.md](../specs/archive/spec_rz_app_debounce.md) | IMPLEMENTED |
| [archive/spec_rz_cleanup.md](../specs/archive/spec_rz_cleanup.md) | IMPLEMENTED |
| [archive/spec_rz_media_prose.md](../specs/archive/spec_rz_media_prose.md) | IMPLEMENTED |
| [archive/spec_rz_output_panel.md](../specs/archive/spec_rz_output_panel.md) | IMPLEMENTED |
| [archive/spec_rz_overlays.md](../specs/archive/spec_rz_overlays.md) | IMPLEMENTED |
| [archive/spec_screenshot_audit_2026-05-01.md](../specs/archive/spec_screenshot_audit_2026-05-01.md) | IMPLEMENTED |
| [archive/spec_scroll_chip.md](../specs/archive/spec_scroll_chip.md) | IMPLEMENTED |
| [archive/spec_se_stream_effects_wire.md](../specs/archive/spec_se_stream_effects_wire.md) | IMPLEMENTED |
| [archive/spec_search_json_routing_wrap.md](../specs/archive/spec_search_json_routing_wrap.md) | IMPLEMENTED |
| [archive/spec_session_overlay_polish.md](../specs/archive/spec_session_overlay_polish.md) | IMPLEMENTED |
| [archive/spec_stall_group_clear.md](../specs/archive/spec_stall_group_clear.md) | IMPLEMENTED |
| [archive/spec_status_line_uniformity.md](../specs/archive/spec_status_line_uniformity.md) | IMPLEMENTED |
| [archive/spec_str_streaming_hardening.md](../specs/archive/spec_str_streaming_hardening.md) | IMPLEMENTED |
| [archive/spec_stream_dup_inline_rewrite.md](../specs/archive/spec_stream_dup_inline_rewrite.md) | IMPLEMENTED |
| [archive/spec_streaming_dup_shrink_resize.md](../specs/archive/spec_streaming_dup_shrink_resize.md) | IMPLEMENTED |
| [archive/spec_streaming_dup_wide_width.md](../specs/archive/spec_streaming_dup_wide_width.md) | IMPLEMENTED |
| [archive/spec_streaming_legibility_rhythm.md](../specs/archive/spec_streaming_legibility_rhythm.md) | IMPLEMENTED |
| [archive/spec_streaming_status_phrasing.md](../specs/archive/spec_streaming_status_phrasing.md) | IMPLEMENTED |
| [archive/spec_subc_desc_completion_preview.md](../specs/archive/spec_subc_desc_completion_preview.md) | IMPLEMENTED |
| [archive/spec_svc_service_lifecycle_hardening.md](../specs/archive/spec_svc_service_lifecycle_hardening.md) | IMPLEMENTED |
| [archive/spec_tbc_concept_drift_fix.md](../specs/archive/spec_tbc_concept_drift_fix.md) | IMPLEMENTED |
| [archive/spec_tbm_tool_block_med_cleanup.md](../specs/archive/spec_tbm_tool_block_med_cleanup.md) | IMPLEMENTED |
| [archive/spec_tbv_body_footer_hygiene.md](../specs/archive/spec_tbv_body_footer_hygiene.md) | IMPLEMENTED |
| [archive/spec_tbv_footer_focus_gate.md](../specs/archive/spec_tbv_footer_focus_gate.md) | IMPLEMENTED |
| [archive/spec_tcs_hint_row_polish.md](../specs/archive/spec_tcs_hint_row_polish.md) | IMPLEMENTED 2026-04-27 (worktree-tcs-hint-row-polish @ 205787f2f, unmerged into feat/textual-migration — base checked out elsewhere) |
| [archive/spec_tcs_microcopy_consistency.md](../specs/archive/spec_tcs_microcopy_consistency.md) | IMPLEMENTED |
| [archive/spec_tcs_skin_contract_tightening.md](../specs/archive/spec_tcs_skin_contract_tightening.md) | IMPLEMENTED |
| [archive/spec_tdb_a.md](../specs/archive/spec_tdb_a.md) | IMPLEMENTED |
| [archive/spec_tdb_b.md](../specs/archive/spec_tdb_b.md) | IMPLEMENTED |
| [archive/spec_tdb_c.md](../specs/archive/spec_tdb_c.md) | IMPLEMENTED |
| [archive/spec_tdb_d.md](../specs/archive/spec_tdb_d.md) | IMPLEMENTED |
| [archive/spec_tdb_e.md](../specs/archive/spec_tdb_e.md) | IMPLEMENTED |
| [archive/spec_tdb_f.md](../specs/archive/spec_tdb_f.md) | IMPLEMENTED |
| [archive/spec_tdb_g.md](../specs/archive/spec_tdb_g.md) | IMPLEMENTED |
| [archive/spec_tdb_h.md](../specs/archive/spec_tdb_h.md) | IMPLEMENTED |
| [archive/spec_tdb_i.md](../specs/archive/spec_tdb_i.md) | IMPLEMENTED |
| [archive/spec_tdb_j.md](../specs/archive/spec_tdb_j.md) | IMPLEMENTED |
| [archive/spec_term_8_streaming_callback_registry.md](../specs/archive/spec_term_8_streaming_callback_registry.md) | IMPLEMENTED |
| [archive/spec_term_live_completion_fallback.md](../specs/archive/spec_term_live_completion_fallback.md) | IMPLEMENTED |
| [archive/spec_term_retry_hygiene.md](../specs/archive/spec_term_retry_hygiene.md) | IMPLEMENTED |
| [archive/spec_term_status_markers.md](../specs/archive/spec_term_status_markers.md) | IMPLEMENTED |
| [archive/spec_term_stream_safe_redact.md](../specs/archive/spec_term_stream_safe_redact.md) | IMPLEMENTED |
| [archive/spec_tool_block_chrome.md](../specs/archive/spec_tool_block_chrome.md) | IMPLEMENTED |
| [archive/spec_tool_block_terminal_caption.md](../specs/archive/spec_tool_block_terminal_caption.md) | IMPLEMENTED |
| [archive/spec_tool_density_unification.md](../specs/archive/spec_tool_density_unification.md) | IMPLEMENTED |
| [archive/spec_tool_discoverability.md](../specs/archive/spec_tool_discoverability.md) | IMPLEMENTED |
| [archive/spec_tool_feedback_contract.md](../specs/archive/spec_tool_feedback_contract.md) | IMPLEMENTED |
| [archive/spec_tool_lifecycle_legibility.md](../specs/archive/spec_tool_lifecycle_legibility.md) | IMPLEMENTED |
| [archive/spec_tool_plan_group_sync.md](../specs/archive/spec_tool_plan_group_sync.md) | IMPLEMENTED |
| [archive/spec_tool_renderer_framing.md](../specs/archive/spec_tool_renderer_framing.md) | IMPLEMENTED |
| [archive/spec_tool_skin_contract_audit.md](../specs/archive/spec_tool_skin_contract_audit.md) | IMPLEMENTED |
| [archive/spec_tte_frame_cache.md](../specs/archive/spec_tte_frame_cache.md) | IMPLEMENTED |
| [archive/spec_tui_async_delegate_helper.md](../specs/archive/spec_tui_async_delegate_helper.md) | APPROVED |
| [archive/spec_tui_wire_13b_gquota.md](../specs/archive/spec_tui_wire_13b_gquota.md) | IMPLEMENTED |
| [archive/spec_tui_wire_1a_status_info_slashes.md](../specs/archive/spec_tui_wire_1a_status_info_slashes.md) | IMPLEMENTED |
| [archive/spec_tui_wire_1b_action_slashes.md](../specs/archive/spec_tui_wire_1b_action_slashes.md) | IMPLEMENTED |
| [archive/spec_tui_wire_1c_agentic_slashes.md](../specs/archive/spec_tui_wire_1c_agentic_slashes.md) | IMPLEMENTED |
| [archive/spec_tui_wire_5_kanban_overlay.md](../specs/archive/spec_tui_wire_5_kanban_overlay.md) | IMPLEMENTED |
| [archive/spec_tui_wire_6_curator_overlay.md](../specs/archive/spec_tui_wire_6_curator_overlay.md) | IMPLEMENTED |
| [archive/spec_tui_wire_cron_overlay.md](../specs/archive/spec_tui_wire_cron_overlay.md) | IMPLEMENTED |
| [archive/spec_tui_wire_help_keymap_reconcile.md](../specs/archive/spec_tui_wire_help_keymap_reconcile.md) | IMPLEMENTED |
| [archive/spec_tui_wire_mcp_picker_overlay.md](../specs/archive/spec_tui_wire_mcp_picker_overlay.md) | IMPLEMENTED |
| [archive/spec_tui_wire_paste_preview_and_error_detail.md](../specs/archive/spec_tui_wire_paste_preview_and_error_detail.md) | IMPLEMENTED |
| [archive/spec_tui_wire_plan_panel_mutations.md](../specs/archive/spec_tui_wire_plan_panel_mutations.md) | IMPLEMENTED |
| [archive/spec_tui_wire_settings_plugins_effects.md](../specs/archive/spec_tui_wire_settings_plugins_effects.md) | IMPLEMENTED |
| [archive/spec_tui_wire_skills_slash_entry.md](../specs/archive/spec_tui_wire_skills_slash_entry.md) | IMPLEMENTED |
| [archive/spec_tui_wire_unknown_slash_ux.md](../specs/archive/spec_tui_wire_unknown_slash_ux.md) | IMPLEMENTED |
| [archive/spec_twr_typewriter_pacing_fix.md](../specs/archive/spec_twr_typewriter_pacing_fix.md) | IMPLEMENTED |
| [archive/spec_viewport_fill_diag.md](../specs/archive/spec_viewport_fill_diag.md) | IMPLEMENTED |
| [archive/spec_war_agent_running_cascade.md](../specs/archive/spec_war_agent_running_cascade.md) | IMPLEMENTED |
| [archive/spec_wave5_callbacks_port.md](../specs/archive/spec_wave5_callbacks_port.md) | APPROVED |
| [archive/spec_wrk_worker_exception_discipline.md](../specs/archive/spec_wrk_worker_exception_discipline.md) | IMPLEMENTED |
| [archive/specs-legacy/model-picker-cache.md](../specs/archive/specs-legacy/model-picker-cache.md) | IMPLEMENTED |
| [archive/specs-legacy/tool-block-browse-mode.md](../specs/archive/specs-legacy/tool-block-browse-mode.md) | Approved |
| [archive/specs-legacy/tool-output-streamline.md](../specs/archive/specs-legacy/tool-output-streamline.md) | Approved |
| [archive/specs-legacy/tui-agent-running-ux.md](../specs/archive/specs-legacy/tui-agent-running-ux.md) | Implemented 2026-04-11 |
| [archive/specs-legacy/tui-animation-novel-techniques.md](../specs/archive/specs-legacy/tui-animation-novel-techniques.md) | Draft |
| [archive/specs-legacy/tui-capabilities-roadmap.md](../specs/archive/specs-legacy/tui-capabilities-roadmap.md) | Done. Steps 21–25 of `specs/tool-output-streamline.md` §8. Step 26 (nested delegation) deferred. |
| [archive/specs-legacy/tui-context-menu.md](../specs/archive/specs-legacy/tui-context-menu.md) | Implemented (2026-04-11) |
| [archive/specs-legacy/tui-history-search-spec.md](../specs/archive/specs-legacy/tui-history-search-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/specs-legacy/tui-osc52-capability-detection-spec.md](../specs/archive/specs-legacy/tui-osc52-capability-detection-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/specs-legacy/tui-streaming-typewriter.md](../specs/archive/specs-legacy/tui-streaming-typewriter.md) | Implemented 2026-04-11 — 392 tests passing (25 in test_typewriter.py); config bug fixed 2026-04-11 |
| [archive/specs-legacy/tui-text-effects.md](../specs/archive/specs-legacy/tui-text-effects.md) | Implemented (2026-04-11) |
| [archive/specs-legacy/tui-toolblock-click-toggle-spec.md](../specs/archive/specs-legacy/tui-toolblock-click-toggle-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/specs-legacy/tui-turn-undo-retry-spec.md](../specs/archive/specs-legacy/tui-turn-undo-retry-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/startup-banner-texteffect-spec.md](../specs/archive/startup-banner-texteffect-spec.md) | No matching status header |
| [archive/stream-effects-spec.md](../specs/archive/stream-effects-spec.md) | Implemented |
| [archive/stream_flush_cadence.md](../specs/archive/stream_flush_cadence.md) | IMPLEMENTED |
| [archive/taud1-worker-exception-hardening.md](../specs/archive/taud1-worker-exception-hardening.md) | IMPLEMENTED |
| [archive/taud10-tcss-python-alignment.md](../specs/archive/taud10-tcss-python-alignment.md) | IMPLEMENTED |
| [archive/taud11-sdf-cache-thread-safety.md](../specs/archive/taud11-sdf-cache-thread-safety.md) | APPROVED |
| [archive/taud12-path-search-batch-key.md](../specs/archive/taud12-path-search-batch-key.md) | APPROVED |
| [archive/taud13-submit-slash-validation.md](../specs/archive/taud13-submit-slash-validation.md) | IMPLEMENTED |
| [archive/taud14-dead-code-sweep.md](../specs/archive/taud14-dead-code-sweep.md) | IMPLEMENTED |
| [archive/taud15-exception-handling-enforcement.md](../specs/archive/taud15-exception-handling-enforcement.md) | IMPLEMENTED |
| [archive/taud16-composer-concept-drift.md](../specs/archive/taud16-composer-concept-drift.md) | IMPLEMENTED |
| [archive/taud17-microcopy-chokepoint-invariant.md](../specs/archive/taud17-microcopy-chokepoint-invariant.md) | APPROVED |
| [archive/taud18-perf-renderer-caching.md](../specs/archive/taud18-perf-renderer-caching.md) | IMPLEMENTED |
| [archive/taud2-widget-lifecycle-teardown.md](../specs/archive/taud2-widget-lifecycle-teardown.md) | IMPLEMENTED |
| [archive/taud3-gen-block-index-pairing.md](../specs/archive/taud3-gen-block-index-pairing.md) | IMPLEMENTED |
| [archive/taud4-streaming-state-recovery.md](../specs/archive/taud4-streaming-state-recovery.md) | IMPLEMENTED |
| [archive/taud5-ghost-channel-wiring.md](../specs/archive/taud5-ghost-channel-wiring.md) | IMPLEMENTED |
| [archive/taud6-assist-single-write-site.md](../specs/archive/taud6-assist-single-write-site.md) | IMPLEMENTED |
| [archive/taud7-alt-up-routing.md](../specs/archive/taud7-alt-up-routing.md) | IMPLEMENTED |
| [archive/taud8-tool-footer-fallback.md](../specs/archive/taud8-tool-footer-fallback.md) | IMPLEMENTED |
| [archive/taud9-layout-resolver-config-fallback.md](../specs/archive/taud9-layout-resolver-config-fallback.md) | APPROVED |
| [archive/terminal_tool_audit_2026_05_20.md](../specs/archive/terminal_tool_audit_2026_05_20.md) | No matching status header |
| [archive/tex.md](../specs/archive/tex.md) | No matching status header |
| [archive/textual-migration.md](../specs/archive/textual-migration.md) | Implemented (2026-04-10) — 149 tests passing; autocomplete engine added 2026-04-11 bringing total to 280 tests |
| [archive/textual-vs-ink.md](../specs/archive/textual-vs-ink.md) | No matching status header |
| [archive/tool-block-browse-mode.md](../specs/archive/tool-block-browse-mode.md) | Approved |
| [archive/tool-nerdfont-glyph-spec.md](../specs/archive/tool-nerdfont-glyph-spec.md) | No matching status header |
| [archive/tool-output-streamline.md](../specs/archive/tool-output-streamline.md) | No matching status header |
| [archive/tool-pipeline-audit.md](../specs/archive/tool-pipeline-audit.md) | No matching status header |
| [archive/tool-ux-status.md](../specs/archive/tool-ux-status.md) | No matching status header |
| [archive/tool_block_convergence_plan.md](../specs/archive/tool_block_convergence_plan.md) | No matching status header |
| [archive/tools_lifecycle_hygiene.md](../specs/archive/tools_lifecycle_hygiene.md) | IMPLEMENTED |
| [archive/transcript-panel-integration-handover.md](../specs/archive/transcript-panel-integration-handover.md) | No matching status header |
| [archive/transferable_components.md](../specs/archive/transferable_components.md) | No matching status header |
| [archive/tui-anim-overlay-spec.md](../specs/archive/tui-anim-overlay-spec.md) | Draft 5 — 2026-04-20 |
| [archive/tui-animation-novel-techniques.md](../specs/archive/tui-animation-novel-techniques.md) | No matching status header |
| [archive/tui-audit-2026-04-24.md](../specs/archive/tui-audit-2026-04-24.md) | Partial migration; some overlays remain here |
| [archive/tui-audit-2026-05-12.md](../specs/archive/tui-audit-2026-05-12.md) | No matching status header |
| [archive/tui-audit-perf-fixes-spec.md](../specs/archive/tui-audit-perf-fixes-spec.md) | IMPLEMENTED |
| [archive/tui-audit-ux-polish-spec.md](../specs/archive/tui-audit-ux-polish-spec.md) | IMPLEMENTED |
| [archive/tui-autocomplete-engine-spec.md](../specs/archive/tui-autocomplete-engine-spec.md) | Implemented 2026-04-11 — 280 tests passing, all 6 phases complete |
| [archive/tui-body-renderers-migration-spec.md](../specs/archive/tui-body-renderers-migration-spec.md) | No matching status header |
| [archive/tui-browse-mode-markers-spec.md](../specs/archive/tui-browse-mode-markers-spec.md) | APPROVED v3 |
| [archive/tui-browse-mode-nav-markers-spec.md](../specs/archive/tui-browse-mode-nav-markers-spec.md) | Implemented |
| [archive/tui-capabilities-roadmap.md](../specs/archive/tui-capabilities-roadmap.md) | Draft — 2026-04-11 |
| [archive/tui-citations-sourcesbar-spec.md](../specs/archive/tui-citations-sourcesbar-spec.md) | Draft v2 (reviewed, 8 issues fixed) |
| [archive/tui-clipboard-selection-spec.md](../specs/archive/tui-clipboard-selection-spec.md) | No matching status header |
| [archive/tui-config-picker-overlays-spec.md](../specs/archive/tui-config-picker-overlays-spec.md) | No matching status header |
| [archive/tui-crush-deferred.md](../specs/archive/tui-crush-deferred.md) | No matching status header |
| [archive/tui-crush-easy-wins-spec.md](../specs/archive/tui-crush-easy-wins-spec.md) | No matching status header |
| [archive/tui-custom-emoji-spec.md](../specs/archive/tui-custom-emoji-spec.md) | Draft v2 (reviewed) |
| [archive/tui-deep-audit-2026-05-17.md](../specs/archive/tui-deep-audit-2026-05-17.md) | No matching status header |
| [archive/tui-drag-drop-file-link-upload-spec.md](../specs/archive/tui-drag-drop-file-link-upload-spec.md) | No matching status header |
| [archive/tui-footnotes-citations-spec.md](../specs/archive/tui-footnotes-citations-spec.md) | Spec v2 |
| [archive/tui-history-search-spec.md](../specs/archive/tui-history-search-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/tui-history-session-ux-spec.md](../specs/archive/tui-history-session-ux-spec.md) | Draft 2 — 2026-04-20 |
| [archive/tui-inline-media-spec.md](../specs/archive/tui-inline-media-spec.md) | Draft 7 — 2026-04-19 |
| [archive/tui-inline-prose-log-spec.md](../specs/archive/tui-inline-prose-log-spec.md) | Draft (rev 3 — review complete, 0 issues) |
| [archive/tui-input-completion-ux-spec.md](../specs/archive/tui-input-completion-ux-spec.md) | No matching status header |
| [archive/tui-integration-tests-spec.md](../specs/archive/tui-integration-tests-spec.md) | Implemented 2026-04-12 |
| [archive/tui-interrupt-abort-cancel-spec.md](../specs/archive/tui-interrupt-abort-cancel-spec.md) | No matching status header |
| [archive/tui-math-charts-spec.md](../specs/archive/tui-math-charts-spec.md) | Approved |
| [archive/tui-media-extensions-spec.md](../specs/archive/tui-media-extensions-spec.md) | Spec v3 |
| [archive/tui-mixin-cleanup-spec.md](../specs/archive/tui-mixin-cleanup-spec.md) | No matching status header |
| [archive/tui-mouse-ux-f1-spec.md](../specs/archive/tui-mouse-ux-f1-spec.md) | No matching status header |
| [archive/tui-mouse-ux-spec.md](../specs/archive/tui-mouse-ux-spec.md) | No matching status header |
| [archive/tui-multi-thinking-blocks-spec.md](../specs/archive/tui-multi-thinking-blocks-spec.md) | No matching status header |
| [archive/tui-nameplate-effects-spec.md](../specs/archive/tui-nameplate-effects-spec.md) | Draft 3 — 2026-04-20 |
| [archive/tui-omission-controls-spec.md](../specs/archive/tui-omission-controls-spec.md) | Draft v2 |
| [archive/tui-osc52-capability-detection-spec.md](../specs/archive/tui-osc52-capability-detection-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/tui-p1-gap-closure-spec.md](../specs/archive/tui-p1-gap-closure-spec.md) | Draft 2026-04-12 |
| [archive/tui-p2-tests-spec.md](../specs/archive/tui-p2-tests-spec.md) | Draft |
| [archive/tui-parallel-sessions-spec.md](../specs/archive/tui-parallel-sessions-spec.md) | Draft 3 (reviewed) |
| [archive/tui-perf-theme-spec.md](../specs/archive/tui-perf-theme-spec.md) | Implemented 2026-04-11 |
| [archive/tui-polish-spec.md](../specs/archive/tui-polish-spec.md) | IMPLEMENTED |
| [archive/tui-queue-btw-fix-spec.md](../specs/archive/tui-queue-btw-fix-spec.md) | No matching status header |
| [archive/tui-refactor-mixin-inventory.md](../specs/archive/tui-refactor-mixin-inventory.md) | No matching status header |
| [archive/tui-resize-spec.md](../specs/archive/tui-resize-spec.md) | Draft 3 — 2026-04-20 |
| [archive/tui-response-flow-spec.md](../specs/archive/tui-response-flow-spec.md) | Draft 2026-04-12 (rev 5) |
| [archive/tui-sdf-crossfade-spec.md](../specs/archive/tui-sdf-crossfade-spec.md) | Draft 1 — 2026-04-19 |
| [archive/tui-slash-command-overhaul-spec.md](../specs/archive/tui-slash-command-overhaul-spec.md) | No matching status header |
| [archive/tui-stream-effects-v2-spec.md](../specs/archive/tui-stream-effects-v2-spec.md) | Draft v1 |
| [archive/tui-streaming-perf-bench.md](../specs/archive/tui-streaming-perf-bench.md) | Reviewed |
| [archive/tui-streaming-typewriter.md](../specs/archive/tui-streaming-typewriter.md) | Implemented 2026-04-11 — 392 tests passing (25 in test_typewriter.py); config bug fixed 2026-04-11 |
| [archive/tui-syntax-hot-reload-spec.md](../specs/archive/tui-syntax-hot-reload-spec.md) | No matching status header |
| [archive/tui-tool-block-click-links-spec.md](../specs/archive/tui-tool-block-click-links-spec.md) | Reviewed — issues addressed |
| [archive/tui-tool-block-path-ux-spec.md](../specs/archive/tui-tool-block-path-ux-spec.md) | Design |
| [archive/tui-tool-call-ux-audit-spec.md](../specs/archive/tui-tool-call-ux-audit-spec.md) | No matching status header |
| [archive/tui-tool-call-ux-review-2026-04-20.md](../specs/archive/tui-tool-call-ux-review-2026-04-20.md) | No matching status header |
| [archive/tui-tool-call-ux-review-pass4-2026-04-20.md](../specs/archive/tui-tool-call-ux-review-pass4-2026-04-20.md) | No matching status header |
| [archive/tui-tool-panel-spec-binary-collapse.md](../specs/archive/tui-tool-panel-spec-binary-collapse.md) | Draft 5 — 2026-04-19 |
| [archive/tui-tool-panel-v2-spec.md](../specs/archive/tui-tool-panel-v2-spec.md) | Implemented (All 3 phases complete) |
| [archive/tui-tool-panel-v3-spec.md](../specs/archive/tui-tool-panel-v3-spec.md) | Draft 3 — 2026-04-18 |
| [archive/tui-tool-panel-v4-A-orchestrator-hooks.md](../specs/archive/tui-tool-panel-v4-A-orchestrator-hooks.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-panel-v4-B-classifier-mcp.md](../specs/archive/tui-tool-panel-v4-B-classifier-mcp.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-panel-v4-C-result-parsers.md](../specs/archive/tui-tool-panel-v4-C-result-parsers.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-panel-v4-D-toolgroup.md](../specs/archive/tui-tool-panel-v4-D-toolgroup.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-panel-v4-E-tools-overlay.md](../specs/archive/tui-tool-panel-v4-E-tools-overlay.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-panel-v4-skill-notes.md](../specs/archive/tui-tool-panel-v4-skill-notes.md) | No matching status header |
| [archive/tui-tool-panel-v4-spec.md](../specs/archive/tui-tool-panel-v4-spec.md) | Draft 1 — 2026-04-19 |
| [archive/tui-tool-ux-audit-pass5-spec.md](../specs/archive/tui-tool-ux-audit-pass5-spec.md) | No matching status header |
| [archive/tui-tool-ux-audit-pass7-spec.md](../specs/archive/tui-tool-ux-audit-pass7-spec.md) | No matching status header |
| [archive/tui-tool-ux-audit-pass8-spec.md](../specs/archive/tui-tool-ux-audit-pass8-spec.md) | No matching status header |
| [archive/tui-tool-ux-pass2-spec.md](../specs/archive/tui-tool-ux-pass2-spec.md) | No matching status header |
| [archive/tui-tool-ux-pass3-impl-spec.md](../specs/archive/tui-tool-ux-pass3-impl-spec.md) | Draft v1 — spec verified correct, ready to implement |
| [archive/tui-tool-ux-pass3-spec.md](../specs/archive/tui-tool-ux-pass3-spec.md) | Draft v1 |
| [archive/tui-toolblock-click-toggle-spec.md](../specs/archive/tui-toolblock-click-toggle-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/tui-turn-undo-retry-spec.md](../specs/archive/tui-turn-undo-retry-spec.md) | IMPLEMENTED 2026-04-11 |
| [archive/tui-unified-tool-display-spec.md](../specs/archive/tui-unified-tool-display-spec.md) | Draft |
| [archive/tui-ux-agent-running.md](../specs/archive/tui-ux-agent-running.md) | Implemented 2026-04-11 |
| [archive/tui-ux-audit-full-spec.md](../specs/archive/tui-ux-audit-full-spec.md) | No matching status header |
| [archive/tui-ux-audit-full2-spec.md](../specs/archive/tui-ux-audit-full2-spec.md) | No matching status header |
| [archive/tui-ux-audit-pass5-spec.md](../specs/archive/tui-ux-audit-pass5-spec.md) | No matching status header |
| [archive/tui-ux-audit-pass6-spec.md](../specs/archive/tui-ux-audit-pass6-spec.md) | No matching status header |
| [archive/tui-ux-audit-pass9-spec.md](../specs/archive/tui-ux-audit-pass9-spec.md) | No matching status header |
| [archive/tui-ux-audit-prompt.md](../specs/archive/tui-ux-audit-prompt.md) | No matching status header |
| [archive/tui-ux-audit-spec.md](../specs/archive/tui-ux-audit-spec.md) | Pending implementation. |
| [archive/tui-ux-deficiency-fix-spec.md](../specs/archive/tui-ux-deficiency-fix-spec.md) | Draft v3 — pending review |
| [archive/tui-ux-gap-spec.md](../specs/archive/tui-ux-gap-spec.md) | Draft — 2026-04-11 |
| [archive/tui-visual-redesign-spec.md](../specs/archive/tui-visual-redesign-spec.md) | IMPLEMENTED |
| [archive/tui_audit_2026-05-02_spec_index.md](../specs/archive/tui_audit_2026-05-02_spec_index.md) | No matching status header |
| [archive/tui_audit_2026-05-12.md](../specs/archive/tui_audit_2026-05-12.md) | No matching status header |
| [archive/tui_audit_report.md](../specs/archive/tui_audit_report.md) | DRAFT — pending spec assignment |
| [archive/tui_audit_report_2026_05_18.md](../specs/archive/tui_audit_report_2026_05_18.md) | No matching status header |
| [archive/tui_audit_report_2026_05_18_aud3.md](../specs/archive/tui_audit_report_2026_05_18_aud3.md) | No matching status header |
| [archive/tui_audit_report_2026_05_18_aud4.md](../specs/archive/tui_audit_report_2026_05_18_aud4.md) | No matching status header |
| [archive/tui_audit_report_2026_05_18_v2.md](../specs/archive/tui_audit_report_2026_05_18_v2.md) | No matching status header |
| [archive/tui_audit_report_2026_05_19_screenshot.md](../specs/archive/tui_audit_report_2026_05_19_screenshot.md) | No matching status header |
| [archive/tui_deep_audit_2026-05-02.md](../specs/archive/tui_deep_audit_2026-05-02.md) | No matching status header |
| [archive/tui_deep_audit_2026-05-13.md](../specs/archive/tui_deep_audit_2026-05-13.md) | No matching status header |
| [archive/tui_deep_audit_2026-05-14.md](../specs/archive/tui_deep_audit_2026-05-14.md) | No matching status header |
| [archive/tui_deep_audit_2026-05-16.md](../specs/archive/tui_deep_audit_2026-05-16.md) | No matching status header |
| [archive/tui_design_audit_2026-05-14.md](../specs/archive/tui_design_audit_2026-05-14.md) | No matching status header |
| [archive/tw-progressive-reveal-spec.md](../specs/archive/tw-progressive-reveal-spec.md) | IMPLEMENTED |
| [archive/typewriter_streaming.md](../specs/archive/typewriter_streaming.md) | No matching status header |
| [archive/ump-glyph-sep-spec.md](../specs/archive/ump-glyph-sep-spec.md) | IMPLEMENTED (2026-05-10) |
| [archive/usage-overlay-chart-spec.md](../specs/archive/usage-overlay-chart-spec.md) | Reviewed ✓ |
| [archive/v4a_patch_hardening.md](../specs/archive/v4a_patch_hardening.md) | No matching status header |
| [archive/workspace-overlay-spec.md](../specs/archive/workspace-overlay-spec.md) | Draft 3 — 2026-04-18 |

## Unresolved historical entries

These ten entries came from the old outer-directory inventory. No tracked
Markdown file has the same basename. The names and historical status claims
remain for discovery; they have no external file links and are excluded from
the tracked counts. This refresh does not restore, approve, or delete them.

| Historical filename | Historical status claim | Current disposition |
| --- | --- | --- |
| `project_spec_f_streaming_polish.md` | IMPLEMENTED | No tracked match; unresolved. |
| `project_tui_polish_spec.md` | MISSING HEADER | No tracked match; unresolved. |
| `feedback_hermesapp_css_varspec_crash.md` | MISSING HEADER | No tracked match; unresolved. |
| `feedback_spec_format.md` | MISSING HEADER | No tracked match; unresolved. |
| `feedback_spec_location_hermes.md` | MISSING HEADER | No tracked match; unresolved. |
| `project_drawbraille_split_spec.md` | MISSING HEADER | No tracked match; unresolved. |
| `project_spec0_except_tuple_cleanup.md` | IMPLEMENTED | No tracked match; unresolved. |
| `project_spec_b_mount_order_axis_race.md` | IMPLEMENTED | No tracked match; unresolved. |
| `project_spec_e_buffer_caps_perf.md` | IMPLEMENTED | No tracked match; unresolved. |
| `project_tool_pipeline_spec_a.md` | IMPLEMENTED | No tracked match; unresolved. |
