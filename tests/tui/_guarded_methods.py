# Registry for ILGUARD-1 AST sweep.
# Each entry: (module_import_path, class_name, method_name)
GUARDED_METHODS: list[tuple[str, str, str]] = [
    ("hermes_cli.tui.widgets.inline_media", "InlineThumbnail", "_apply_strips"),
    ("hermes_cli.tui.tool_blocks._streaming", "StreamingToolBlock", "_remove_adopted"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_child_count"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_error_count"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_elapsed_ms"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_subtree_done"),
    ("hermes_cli.tui.completion_overlay", "SlashDescPanel", "_on_candidate"),
    ("hermes_cli.tui.preview_panel", "PreviewPanel", "on_preview_panel_preview_ready"),
    ("hermes_cli.tui.preview_panel", "PreviewPanel", "on_preview_panel_plain_ready"),
    ("hermes_cli.tui.widgets.plan_panel", "PlanPanel", "_on_collapse_changed"),
]
