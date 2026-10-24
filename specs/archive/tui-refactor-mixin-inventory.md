# TUI Refactor — Mixin & Module Split Inventory
_Generated 2026-04-21_

## File Size Overview

| File | Lines | Priority |
|------|-------|----------|
| widgets.py | 3,992 | P0 — split into 4 |
| app.py | 2,911 | P1 — mixin split |
| tool_blocks.py | 1,103 | skip — already clean |
| drawille_overlay.py | 1,001 | skip — well-contained |
| input_widget.py | 908 | P1 — split into 3 |
| tool_panel.py | 876 | skip — well-factored |
| response_flow.py | 723 | skip — complex state machine |
| body_renderer.py | 472 | skip |
| execute_code_block.py | 458 | skip |
| tool_group.py | 447 | skip |
| perf.py | 441 | skip |

---

## P0: widgets.py → 4 files

widgets.py is 3,992 lines with 40+ widget classes. Split by widget family:

### message_panel.py (~500L)
- `MessagePanel`
- `ReasoningPanel`
- `UserMessagePanel`
- `ThinkingWidget`

### overlays.py (~600L)
- `ClarifyWidget`
- `ApprovalWidget`
- `SudoWidget`
- `SecretWidget`
- `UndoConfirmOverlay`
- `KeymapOverlay`
- `HistorySearchOverlay`

### renderers.py (~400L)
- `CopyableRichLog`
- `LiveLineWidget`
- `StreamingCodeBlock`
- code rendering utilities

### status_bar.py (~350L)
- `StatusBar`
- `HintBar`
- `VoiceStatusBar`
- `ImageBar`
- `AnimatedCounter`

**widgets.py residual:** `OutputPanel` + imports/re-exports (~150L)

---

## P1: app.py → mixins

app.py is 2,911 lines. HermesApp has 11 concern groups:

### app_spinner_mixin.py (~284L)
Methods: `_tick_spinner`, `_build_helix_frames`, `_tick_duration`, `_tick_fps`, + ~12 related
Lines: ~679–981

### app_tool_mixin.py (~281L)
Methods: `mount_tool_block`, `open_streaming_tool_block`, `open_reasoning`,
`_build_tool_block_menu_items`, + ~11 related
Lines: ~1644–2305 (non-contiguous)

### app_overlay_mixin.py (~151L)
Methods: `watch_clarify_state`, `watch_approval_state`, `watch_undo_state`,
`watch_sudo_state`, + ~7 related
Lines: ~1180–1418

### app_browse_mixin.py (~25L — small, optional)
Methods: `_apply_browse_focus`, `watch_browse_mode`, `watch_browse_index`, `_focus_tool_panel`
Lines: ~1854–1907

### app_io_mixin.py (~146L)
Methods: `write_output`, `play_tte`, `flush_output`, `play_effects_blocking`, + ~4 related
Lines: ~522–678

**app.py residual:** `__init__`, `compose`, `on_mount`, `on_unmount`, `on_key` (~800L)

Note: `on_key` alone is 295 lines (lines 2565–2859). It's a dispatcher — could become
`app_keyboard_mixin.py` but requires careful import ordering.

---

## P1: input_widget.py → 3 files

input_widget.py is 908 lines, 66 methods on `HermesInput`.

### path_completion_handler.py (~200L)
Methods: `_resolve_path_search_request`, `on_path_search_provider_batch`,
`_move_highlight`, + ~8 related

### autocomplete_engine_widget.py (~150L)
Methods: `_update_autocomplete`, `_show_slash_completions`, `update_suggestion`,
`action_completion_page_up/down`, `action_accept_autocomplete`

**input_widget.py residual:** core text input, history (`_load_history`, `_save_to_history`),
setup (`__init__`, `on_mount`, `on_unmount`), submit + history nav (~350L)

---

## Execution Order

1. widgets.py split (biggest win — 3992 → ~150 residual + 4 focused files)
2. input_widget.py split (908 → ~350 residual + 2 helpers)
3. app.py mixin split (2911 → ~800 residual + 5 mixins)

Each step: worktree → extract → fix imports → run targeted tests → merge.
One step per session to keep context clean.
