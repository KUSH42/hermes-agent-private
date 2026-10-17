# Archive-only test migration evidence

Base revision: `4654536db92`. Python 3.11.13; canonical wrapper; four
workers. The initial baseline is 410 passed, five failed, one xfailed.
`baseline-results.json` records every outcome. Baseline repairs and the
user-requested xfail fix land in `f3631226277`; see
[baseline fix evidence](preexisting-fixes-plan.md).

## Decisions and scope

The navigation setup-only trial returns 15 passes and 14 failures; the
baseline passes all 29. `browse-nav-results.json` retains failure output.
Archive indexing reads stored entries; archive jumps require an event loop.
The migration stops before adaptation. User decision on 2026-10-17:
"Authorize archive navigation test adaptation". The adapted file passes
28 tests; the legacy array-index clamp test is K2b.

The user selects "Use focused checks only" on 2026-10-17. ATM-T3's combined
regression comparison is unverified. No skip or xfail is added. The existing
xfail is replaced with passing mounted keymap cases in the baseline-fix
commit. No deployment or durable data change occurs; revert migration
commits to recover the test setup.

Session resume's setup-only run has five passes and two legacy failures.
The first screen-read check lacks archive flush/settle and fails. After
using the approved `produce`/`settle` setup, the focused output check passes.
Raw console logs remain local; tracked JSON preserves outcomes and failure output.

## Current classifications

This table covers migrated tests only. Remaining files are pending.

| Test | Class | Evidence or archive coverage |
| --- | --- | --- |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_empty` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_turn_start` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_code_block_complete` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_code_block_streaming` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_tool_header` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_document_order` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_diff_header_label` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_anchors_cursor_clamp` | K2b | Deleted: array-index clamping exists only in the legacy DOM branch. Archive cursors are durable entry sequences; no archive coverage of the obsolete clamp. |
| `tests/tui/test_browse_nav_markers.py::test_jump_anchor_forward_any` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_anchor_backward_any` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_anchor_forward_wrap` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_anchor_backward_wrap` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_code_block_filtered` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_code_block_no_blocks` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_turn_start_forward` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_jump_turn_start_backward` | K3 | User authorizes archive navigation adaptation on 2026-10-17; 28 retained tests pass in `browse-nav-adapted-results.json`. |
| `tests/tui/test_browse_nav_markers.py::test_focus_anchor_adds_class` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_focus_anchor_clears_previous` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_focus_anchor_scroll_called` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_clear_browse_highlight_removes_all` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_focus_anchor_unmounted_widget` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_tab_path_unchanged` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_browse_entry_no_anchors_allowed` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::test_rebuild_called_on_agent_stop` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::TestAltArrowNav::test_alt_up_noop_during_streaming` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::TestAltArrowNav::test_alt_down_noop_during_streaming` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::TestAltArrowNav::test_alt_up_delegates_to_jump_anchor` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::TestAltArrowNav::test_alt_down_delegates_to_jump_anchor` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_nav_markers.py::TestAltArrowNav::test_no_prev_turn_action_method` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_resume_clears_output_panel` | K2b | Deleted: AOD-1 R5 removes the disabled-archive branch in `sessions.py:75`. No archive coverage of deleting manually mounted legacy panels. |
| `tests/tui/test_session_resume.py::test_resume_banner_shows_title` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_resume_banner_shows_short_id_when_no_title` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_resume_banner_shows_turn_count` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_resume_sets_session_label` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_resume_sets_session_label_short_id_when_no_title` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_session_resume.py::test_regression_resume_keeps_live_line_and_thinking_for_recap_output` | K2a | Replaced live widget buffer reads with composed screen text; start a user turn and use `produce`/`settle`. `session-resume-settled-results.json`: one pass. |
| `tests/tui/test_output_history_single_mode.py::TestPolicyWithoutMode::test_regression_ohm_1_legacy_mode_value_keeps_custom_limits` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_output_history_single_mode.py::TestNonArchiveHelper::test_ohm_4_non_archive_helper_skips_capture` | K2b | Deleted as ATM-1 requires: helper-only purpose ends with helper removal; no archive coverage of the retired helper. |
| `tests/tui/test_frame_scheduler.py::test_app_status_subscriptions_follow_active_state` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_frame_scheduler.py::test_reduced_motion_preserves_thinking_elapsed_without_engine_frames` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestStateOwnership::test_service_exposes_anchors_and_cursor` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestStateOwnership::test_app_holds_no_duplicate_anchor_state` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestToggleSerialization::test_toggle_double_press_no_double_mount` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestToggleSerialization::test_toggle_mount_failure_reverts_flag` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestToggleSerialization::test_toggle_unmount_when_query_fails` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestUnifiedMountPath::test_default_mount_uses_unified_path` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestUnifiedMountPath::test_default_mount_failure_resets_flag` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestUnifiedMountPath::test_default_mount_skipped_when_markers_disabled` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestBlockedToggleHint::test_blocked_toggle_flashes_hint` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestBlockedToggleHint::test_blocked_toggle_does_not_mount` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap_lifecycle.py::TestBlockedToggleHint::test_unblocked_toggle_no_hint` | K1 | Archive setup passes; behavior assertions are unchanged. |
| `tests/tui/test_browse_minimap.py::test_minimap_mounts_on_backslash` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-results.json`. |
| `tests/tui/test_browse_minimap.py::test_minimap_unmounts_on_second_backslash` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-results.json`. |
| `tests/tui/test_browse_minimap.py::test_minimap_default_true_auto_mounts` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-results.json`. |
| `tests/tui/test_browse_minimap.py::test_minimap_blocked_when_markers_disabled` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-results.json`. |
| `tests/tui/test_browse_minimap_render.py::TestRefreshHooks::test_minimap_refresh_on_focus_anchor` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-render-results.json`. |
| `tests/tui/test_browse_minimap_render.py::TestRefreshHooks::test_minimap_refresh_on_rebuild` | K1 | Archive setup passes with unchanged behavior assertions; `minimap-render-results.json`. |
| `tests/tui/test_tool_grouping_removed.py::TestNoGrouping::test_regression_grp_1_second_shell_call_not_reparented` | K1 | Archive setup passes with unchanged behavior assertions; `tool-grouping-results.json`. |
| `tests/tui/test_tool_grouping_removed.py::TestNoGrouping::test_grp_1_prose_between_tools_stays_between` | K1 | Archive setup passes with unchanged behavior assertions; `tool-grouping-results.json`. |
| `tests/tui/test_tool_grouping_removed.py::TestGutterReserve::test_regression_grp_2_error_completion_does_not_shift_body` | K1 | Archive setup passes with unchanged behavior assertions; `tool-grouping-results.json`. |
| `tests/tui/test_tool_grouping_removed.py::TestGutterReserve::test_grp_2_late_plan_accent_does_not_shift_body` | K1 | Archive setup passes with unchanged behavior assertions; `tool-grouping-results.json`. |
| `tests/tui/test_tool_grouping_removed.py::TestGutterReserve::test_grp_2_child_panel_accent_and_error_keep_body_column` | K1 | Archive setup passes with unchanged behavior assertions; `tool-grouping-results.json`. |
| `tests/tui/test_mount_order.py::test_output_panel_initial_compose_order` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_new_message_goes_before_duo` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_echo_user_message_goes_before_duo` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_live_duo_always_last_after_messages` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_tool_block_mounts_before_duo` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_streaming_tool_block_mounts_before_duo` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_streaming_tool_block_is_in_output_panel_not_message_panel` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_completed_stb_stays_above_next_turn` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_multi_turn_order` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_scroll_guard_on_echo_user_message` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_scroll_guard_on_close_streaming_tool_block` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_mount_order.py::test_thinking_widget_activates_without_layout_shift` | K1 | Archive setup passes with unchanged assertions; `mount-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestTurnMountOrder::test_ump_precedes_message_panel_on_single_turn` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestTurnMountOrder::test_multi_turn_alternates_ump_and_mp` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestTurnMountOrder::test_new_message_after_ump_when_echo_lands_first` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestReasoningPlacement::test_reasoning_block_mounts_before_response_block_when_no_prose` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestReasoningPlacement::test_open_thinking_reuses_empty_prior_block` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestReasoningPlacement::test_open_thinking_creates_new_block_after_content` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestReasoningPlacement::test_reasoning_panel_super_chain_on_unmount` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestToolBlockGrouping::test_type_gap_spacer_between_differing_content_types` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestToolBlockGrouping::test_no_spacer_between_same_content_type` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestLayoutReflow::test_resize_preserves_child_order` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestLayoutReflow::test_new_message_inserts_before_live_anchor_when_no_ump` | K1 | Archive setup passes with unchanged assertions; `message-order-results.json`. |
| `tests/tui/test_message_panel_order_layout.py::TestLayoutReflow::test_eviction_keeps_recent_turns_in_order` | K2b | Deleted as ATM-1 requires. Archive residency coverage: `test_transcript_window.py::test_standalone_output_obeys_history_bounds`. |
| `tests/tui/test_transcript_capture.py::test_legacy_rollback_preserves_archived_history` | K2b | Deleted: disabled-capture preflight is retired by AOD-1. Durable content coverage: `test_transcript_store.py::test_batch_commit_preserves_content_and_order`. |
| `tests/tui/test_transcript_panel_integration.py::test_legacy_html_copy_returns_content_after_archive_fixture_repair` | K2b | Deleted: live HTML-copy fallback depends on disabled archive capture. Archive coverage: `test_transcript_panel_integration.py::test_archive_html_copy_returns_content_so_windowed_mode_cannot_skip`. |

## Response-flow stop

The setup-only trial starts a synthetic user turn, retains terminal sizes,
and uses the existing archive drain/projection helpers. It changes no
assertion. Result: 31 failed, 20 passed in 31.84 seconds. All 51 tests pass
in the initial baseline. `response-flow-results.json` retains full failure
output, with home paths redacted; `response-flow-attempt.patch` retains the
trial as a patch without context lines (`git apply --unidiff-zero`).
The working test source is restored, so the committed migrations do
not introduce these trial failures.

The first blocking example is
`test_code_block_opens_streaming_block`: after `ready`, a user turn, a
code-fence write, and archive settle, `msg.query(StreamingCodeBlock)` is
empty; the unchanged assertion expects one widget. The queried widget is
outside ATM's listed legacy symbols. Archive rendering uses
`HistoricalSegment` under `docs/streaming-concept.md` I-1, but ATM does not
authorize changing this widget requirement without a K3 decision.

User decision, 2026-10-17: "Keep ATM stopped for review". No further
migration, product fix, assertion adaptation, or final combined test run
follows this decision. The 31 trial failures are findings for review, not
failures introduced by the committed test changes. No claim is made that
every failure is a product defect; the review must distinguish obsolete
widget expectations from missing archive behavior.

The following rows record the affected response-flow tests. Prose-log and
raw-capture failures can qualify for K2a; their rewrites remain pending at
the file's K3 stop. Missing widget and widget-control requirements are K3.

| Test | Class | Evidence or archive coverage |
| --- | --- | --- |
| `tests/tui/test_response_flow.py::test_markdown_disabled` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_horizontal_rule_emits_rich_rule` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_opens_streaming_block` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_streams_lines` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_complete_on_close` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_flush_incomplete` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_multiple_code_blocks_in_one_turn` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_fence_after_pending_prose` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_prose_after_code_block_in_new_section` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_multiple_fences_correct_prose_sections` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_all_prose_text_empty_sections` | K1 | Setup-only trial passes; source restored with the stopped file. |
| `tests/tui/test_response_flow.py::test_streaming_bold_visible_in_log` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_raw_response_text_preserves_unprocessed_tail` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_streams_live` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_finalizes_on_close` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_flush_on_agent_stop` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_copy_prose_plain_text` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_complete_code_block_has_syntax` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_footer_absent_during_streaming` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_copy_flashes_border_class` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_footer_toggle_collapses_code_log` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_block_toggle_collapsed_updates_footer_and_log` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_single_line_code_block_no_controls` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_followed_by_prose` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_indented_code_block_mounts_widget` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_source_like_prose_routes_to_prose_not_code` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_unfenced_source_and_bullets_all_route_to_prose` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_source_like_lines_followed_by_prose_all_route_to_prose` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_output_label_promotes_single_plain_line_to_code_block` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_inline_output_label_value_promotes_single_line_code_block` | K3 | New missing-widget or control requirement; user keeps ATM stopped for review. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_prenumbered_source_lines_route_to_prose` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_space_separated_prenumbered_lines_route_to_prose` | K2a | Legacy response-engine/raw-capture read; archive rewrite is pending at the K3 file stop. See `response-flow-results.json`. |
| `tests/tui/test_response_flow.py::test_code_block_copy_content_strips_ansi_sequences` | K1 | Setup-only trial passes; source restored with the stopped file. |

## Checkpoint and exclusions

Twelve files have passing focused evidence: navigation (28 tests), resume
(five setup passes plus one corrected output pass), history mode (seven),
scheduler (27), minimap lifecycle (14), minimap (nine), minimap rendering
(26), tool grouping (six), mount order (12), message order (11), transcript
capture (18), and transcript panel integration (81). These are separate
runs, not a passing combined suite. No new skip or xfail appears.

Pending files: `test_response_flow.py` (trial restored),
`test_streaming_integration.py`, `test_output_panel.py`,
`test_reasoning_panel.py`, and `test_stream_ingress.py`. The helper
`tests/tui/_non_archive.py` remains until these callers migrate.
ATM-AC1 and ATM-AC2 therefore remain unverified/incomplete. The final
combined comparison and `test_invariants.py` are not run after migration;
ATM-AC3 is unverified. The classification table is partial (ATM-AC4).
The archive-only production deletion (AOD) does not start.

Memory hygiene is skipped: source, tests, and evidence own the discovered
facts. The TUI skill records reusable fixture and archive-navigation rules.
`agents-links check` passes. Existing expected `NoMatches` test catches
and documented best-effort application catches remain; this migration adds
no swallowing handler. No dependencies change. No concept changes occur.

## Resumed adaptation: code controls

On 2026-10-17, the user authorizes: "Authorize archive test adaptation
that preserves visible text and controls". This permits archive assertions;
it does not authorize production changes or removal of visible controls.

At `d2872d1dd65`, the current response-flow baseline passes all 51 tests
in 23.59 seconds with `scripts/run_tests.sh tests/tui/test_response_flow.py`.
Python 3.11.13; pytest 9.0.2; four workers; hermetic environment.
The original blocking code-open test also passes alone (4.39 seconds).

The adapted `test_footer_toggle_collapses_code_log` uses archive startup,
producer receipts, and the existing projection settle helper. It finds one
code entry and both source lines, then fails with
`AssertionError: Archive code must retain its collapse control`.
The entry contains zero collapse buttons. The single-test run reports
one failure in 4.74 seconds; no skips or xfails.

An earlier adapter attempt reads descriptor `kind` instead of metadata
`projection_kind` and fails before reaching the control. That adapter error
is corrected before the retained run. It is not a product finding.

`response-flow-controls.log` retains the failure output.
`response-flow-controls-attempt.patch` retains the corrected test trial.
The working test source is restored. No failing test change is committed.
`docs/streaming-concept.md` I-1 names the archive rendering owner.
`HistoricalEntry.compose` exposes code copy, but its toggle event path
handles reasoning entries only. Code collapse has no equivalent control.

ATM-R2 stops as K3: preserving visible controls requires a separately
authorized product fix, or an explicit decision to retire code collapse.
ATM acceptance remains partial. No combined run or production change occurs.
Skill and memory hygiene: no skill change is needed because this trial
changes no retained TUI implementation. Memory updates are skipped because
the code, retained patch, and this evidence own the finding.

## Resolved response-flow adaptation and remaining files — 2026-10-17

ACC is accepted, so its code controls exist. The user authorizes archive
test adaptation that preserves visible text and controls. The retained
setup-only trial is reapplied and each failing test is rewritten to read
archive entries (`tests/tui/_archive_stream.py` owns the helpers). Classes
below come from the assertions read and the post-change run, not from a
separate setup-only run per file. No skip, xfail, or lint exemption is added.

Focused runs, Python 3.11.13, `scripts/run_tests.sh`, four workers:
`test_response_flow.py` 51 passed; `test_streaming_integration.py` 26 passed;
`test_output_panel.py` 23 passed; `test_reasoning_panel.py` with the
streaming file 67 passed; `test_stream_ingress.py` 20 passed.

### Resolved K3 findings (2026-10-17)

The user asked for product fixes for all three findings. Each fix has regression
tests that fail on the previous code.

- **MARKDOWN-OFF-1.** `ArchiveParser._style_prose_line` now returns the line
  unchanged when `response_flow.MARKDOWN_ENABLED` is False or
  `app._markdown_enabled` is False (the `/markdown off` switch).
- **COPY-FLASH-1.** `copy_archive` calls `HistoricalEntry.flash_copy` after a
  completed copy. The entry gets `--copy-flash` (an outline, so geometry stays
  fixed) for 1.5 s. A failed copy does not flash.
- **REASONING-LAG-1.** `ArchiveParser(reasoning=True)` flushes the block buffer
  after each line, as `ReasoningFlowEngine.process_line` does. Setext headings
  and pipe tables in reasoning render as plain lines, the live behavior.

### ATM-2 finding for `make_live`

Removing `history.enabled` from `make_live` (`test_stream_ingress.py:39`) makes
six tests fail: the bare namespace app has no archive store, so admission calls
`_writer_failed` and `_show_failure` reads the missing `app._output_panel`.
**Decision (2026-10-17): real store.** `make_live` now builds a `SessionDB`
in `tmp_path`, a `TranscriptStore`, and an `ArchiveWriter`, and the bare app
gets `_svc_tools` and `_output_panel` stubs for the projection path. A store
alone was not enough: projection also reads `app._svc_tools`. The `enabled`
line is gone. ATM-AC2 reports only `test_thinking_label_liveness.py:48`.

`test_legacy_transition_drains_live_delivery_before_session_mutation` tested
the storage-disabled branch of `prepare_session_transition`. Class K2b: the
test is deleted. Archive coverage: `test_transcript_sessions.py`,
`test_transcript_rollout.py`, and `test_stream_storage_isolation.py`.
Result: `test_stream_ingress.py` 19 passed. Five failures in
`test_stream_storage_isolation.py` existed without this change (stash check).
Cause: `StreamIngress._capture` gained an `item` argument and five test
wrappers took only `event`. The wrappers now pass `item` and return the result.
Run: `test_invariants.py`, `test_output_history_single_mode.py`,
`test_stream_ingress.py`, `test_stream_storage_isolation.py`: 288 passed.

### Per-test classes

| Test | Class | Evidence or archive coverage |
| --- | --- | --- |
| `tests/tui/test_response_flow.py::test_markdown_disabled` | K2b | Product gap fixed 2026-10-17; legacy test deleted. Archive coverage: `test_regression_markdown_off_1_kill_switch_keeps_raw_markup`, `test_regression_markdown_off_1_markdown_command_off_keeps_raw_markup`. |
| `tests/tui/test_response_flow.py::test_horizontal_rule_emits_rich_rule` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_opens_streaming_block` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_streams_lines` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_complete_on_close` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_flush_incomplete` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_multiple_code_blocks_in_one_turn` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_fence_after_pending_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_prose_after_code_block_in_new_section` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_multiple_fences_correct_prose_sections` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_all_prose_text_empty_sections` | K1 | Passes on the archive setup; assertions read archive entries or an unchanged widget. |
| `tests/tui/test_response_flow.py::test_streaming_bold_visible_in_log` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_raw_response_text_preserves_unprocessed_tail` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_streams_live` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_finalizes_on_close` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_flush_on_agent_stop` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_copy_prose_plain_text` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_complete_code_block_has_syntax` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_footer_absent_during_streaming` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_copy_flashes_border_class` | K2b | Product gap fixed 2026-10-17; legacy test deleted. Archive coverage: `test_regression_copy_flash_1_completed_code_copy_flashes_entry`, `test_regression_copy_flash_1_failed_copy_does_not_flash`. |
| `tests/tui/test_response_flow.py::test_footer_toggle_collapses_code_log` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_block_toggle_collapsed_updates_footer_and_log` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_single_line_code_block_no_controls` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_followed_by_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_indented_code_block_mounts_widget` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_source_like_prose_routes_to_prose_not_code` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_unfenced_source_and_bullets_all_route_to_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_source_like_lines_followed_by_prose_all_route_to_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_output_label_promotes_single_plain_line_to_code_block` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_inline_output_label_value_promotes_single_line_code_block` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_prenumbered_source_lines_route_to_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_space_separated_prenumbered_lines_route_to_prose` | K2a | Rewritten to read archive entries and controls through `_archive_stream.py`; passes. |
| `tests/tui/test_response_flow.py::test_code_block_copy_content_strips_ansi_sequences` | K1 | Passes on the archive setup; assertions read archive entries or an unchanged widget. |
| `tests/tui/test_streaming_integration.py::test_complete_line_committed_to_richlog` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_partial_line_stays_in_live_buffer` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_mixed_complete_and_partial_lines` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_streaming_token_by_token` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_cprint_auto_appends_newline_for_tui` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_flush_commits_partial_line` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_flush_is_idempotent` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_flush_after_complete_lines` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_output_creates_message_panel_on_demand` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_agent_running_creates_new_message_panel` | K1 | Setup changed only; passes. |
| `tests/tui/test_streaming_integration.py::test_multiple_turns_create_separate_panels` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_output_immediately_after_turn_start` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_reasoning_panel_hidden_by_default` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_reasoning_open_close_lifecycle` | K2b | Product gap fixed 2026-10-17; legacy test deleted. Archive coverage: `test_regression_reasoning_lag_1_completed_lines_commit_without_next_line`. |
| `tests/tui/test_streaming_integration.py::test_reasoning_partial_line_buffering` | K2b | Product gap fixed 2026-10-17; legacy test deleted. Archive coverage: `test_regression_reasoning_lag_1_completed_lines_commit_without_next_line`. |
| `tests/tui/test_streaming_integration.py::test_reasoning_close_flushes_partial` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_reasoning_via_app_helpers` | K2b | Product gap fixed 2026-10-17; legacy test deleted. Archive coverage: `test_regression_reasoning_lag_1_completed_lines_commit_without_next_line`. |
| `tests/tui/test_streaming_integration.py::test_reasoning_then_response_streaming` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_rapid_streaming_does_not_lose_content` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_interleaved_output_and_flush` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_chunks_render_incrementally_on_new_message` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_write_output_uses_call_soon_threadsafe` | K2b | Deleted: legacy queue and `_stream_ingress=None` path. Archive coverage: `test_stream_ingress.py::test_all_stream_callbacks_avoid_ui_waits`. |
| `tests/tui/test_streaming_integration.py::test_echo_user_message_mounts_panel` | K1 | Setup changed only; passes. |
| `tests/tui/test_streaming_integration.py::test_echo_user_message_before_response` | K1 | Setup changed only; passes. |
| `tests/tui/test_streaming_integration.py::test_user_echo_has_no_plain_rules` | K1 | Setup changed only; passes. |
| `tests/tui/test_streaming_integration.py::test_user_echo_does_not_pollute_response_log` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_streaming_integration.py::test_backpressure_does_not_crash` | K2b | Deleted: legacy queue and `_stream_ingress=None` path. Archive coverage: `test_stream_ingress.py::test_one_wake_bounds_ui_message_growth`. |
| `tests/tui/test_streaming_integration.py::test_write_output_before_event_loop` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_layout_scroll_does_not_navigate_away_from_live_messages` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_output_panel_composes_children` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_cprint_routes_to_queue` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_output_panel.py::test_queue_sentinel_flushes_live_line` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_live_line_commits_complete_lines` | K2a | Rewritten to read archive entries; passes. |
| `tests/tui/test_output_panel.py::test_queue_backpressure_does_not_crash` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_hidden_by_default` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_activates_on_submit` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_deactivates_on_first_chunk` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_deactivate_idempotent` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_deactivates_on_flush_live` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_render_line_width` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_thinking_widget_render_line_nonzero_y` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_message_panel_fade_in_starts_at_zero` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_message_panel_fade_in_completes` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_submit_activates_shimmer_first_chunk_hides_it` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_agent_running_triggers_pulse` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_copyable_rich_log_render_line_has_offsets` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_copyable_rich_log_widget_and_offset_resolves` | K1 | Setup changed only; passes. |
| `tests/tui/test_output_panel.py::test_evict_old_turns_no_eviction_under_threshold` | K2b | Deleted as ATM-1 requires. Archive residency coverage: `test_transcript_window.py::test_standalone_output_obeys_history_bounds`. |
| `tests/tui/test_output_panel.py::test_evict_old_turns_removes_beyond_threshold` | K2b | Deleted as ATM-1 requires. Archive residency coverage: `test_transcript_window.py::test_standalone_output_obeys_history_bounds`. |
| `tests/tui/test_output_panel.py::test_output_panel_content_width_stable_when_overflow_starts` | K1 | Setup changed only; passes. |
| `tests/tui/test_reasoning_panel.py::test_app_reasoning_helpers` | K2a | Rewritten to read archive reasoning entries; passes. |
| `tests/tui/test_stream_ingress.py::test_live_output_keeps_its_charge_until_the_consumer_finishes` | K2b | Deleted as ATM-1 requires: it reads `LiveOutput`. Ledger release coverage: `test_ui_stall_cannot_hold_reader`. |
| `tests/tui/test_stream_ingress.py::test_textual_projection_preserves_tool_arguments_without_duplicate_capture` | K1 | Rebuilt with `make_app` and `ready` as ATM-2 step 3 requires; passes. |

### Open after this checkpoint

The three K3 findings are fixed and their five legacy tests are deleted.
ATM-AC1 and ATM-AC2 pass (log: `atm-ac1-ac2.log`). ATM-AC3 passes
(2026-10-17, `5cac01cfae3`): 662 passed, no skip or xfail
(`atm-t3-final.log`).
