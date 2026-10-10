---
# ============================================================================
# Hermes Agent — Example Skin Template (DESIGN.md format)
# ============================================================================
#
# Copy this directory to ~/.hermes/skins/<name>/ to create a custom skin.
# Hermes reads only <name>/DESIGN.md; YAML-only skins (<name>.yaml) are not loaded.
# Missing values inherit from the default skin.
# Activate with: /skin <name>  or  display.skin: <name> in config.yaml
#
# Bundled skins under hermes_cli/skins/<name>/DESIGN.md show every key in use.
# See hermes_cli/skin_engine.py for the schema reference.
# ============================================================================
version: alpha
# Required: unique skin name (used in /skin command and config)
name: example
description: An example custom skin — copy and modify this template

# Token reveal animation for streaming output in the TUI. Overrides
# display.terminal.stream_effect in config.yaml. Effects:
#   none | flash | gradient_tail | glow_settle | decrypt | shimmer | breathe
#   glitch_morph | cascade | nier | zalgo | cosmic
# stream_effect: cascade

# ── Colors ──────────────────────────────────────────────────────────────────
# Hex values (#RRGGBB). Keys use hyphens; the loader maps them to the
# underscore names used by the CLI (banner-border -> banner_border).
colors:
  foreground: "#FFF8DC"
  background: "#1E1E1E"
  accent: "#FFBF00"

  # Banner panel (the startup welcome box)
  banner-border: "#CD7F32"        # Panel border
  banner-title: "#FFD700"         # Panel title text
  banner-accent: "#FFBF00"        # Section headers (Available Tools, Skills, etc.)
  banner-dim: "#B8860B"           # Dim/muted text (separators, model info)
  banner-text: "#FFF8DC"          # Body text (tool names, skill names)

  # UI elements
  ui-accent: "#FFBF00"            # General accent color
  ui-label: "#4dd0e1"             # Labels
  ui-ok: "#4caf50"                # Success indicators
  ui-error: "#ef5350"             # Error indicators
  ui-warn: "#ffa726"              # Warning indicators

  # Input area
  prompt: "#FFF8DC"               # Prompt text color
  input-rule: "#CD7F32"           # Horizontal rule around input

  # Response box
  response-border: "#FFD700"      # Response box border

  # Session display
  session-label: "#DAA520"        # Session label
  session-border: "#8B8682"       # Session ID dim color

  # TitledRule / PlainRule gradient tones (CLI + TUI)
  rule-start: "#555555"           # Gradient bright end
  rule-end: "#2A2A2A"             # Gradient dim end (should match app-bg)

x-hermes:
  # ── Spinner ───────────────────────────────────────────────────────────────
  spinner:
    # Style options: dots|bounce|grow|arrows|star|moon|pulse|clock|none
    # Omit to use the display.spinner_style config value.
    style: dots
    waiting_faces: ["(｡◕‿◕｡)", "(◕‿◕✿)", "٩(◕‿◕｡)۶"]
    thinking_faces: ["(｡•́︿•̀｡)", "(◔_◔)", "(¬‿¬)"]
    thinking_verbs: ["pondering", "contemplating", "musing", "ruminating"]
    # Optional [left, right] decorations around the spinner:
    # wings:
    #   - ["⟪⚔", "⚔⟫"]
    #   - ["⟪▲", "▲⟫"]

  # ── Branding ──────────────────────────────────────────────────────────────
  branding:
    agent_name: "Hermes Agent"      # Banner title, about display
    welcome: "Welcome! Type your message or /help for commands."
    goodbye: "Goodbye! ⚕"           # Exit message
    response_label: " ⚕ Hermes "    # Response box header label
    prompt_symbol: "❯ "             # Input prompt symbol
    help_header: "(^_^)? Available Commands"

  # ── Tool output ───────────────────────────────────────────────────────────
  # Prefix for tool output lines. Alternatives: "╎" "▏" "│" "┃"
  tool_prefix: "┊"
  # Per-tool glyph overrides (Nerd Font glyphs preferred):
  # tool_icons:
  #   terminal: ""
  #   web_search: ""

  # ── Banner art ────────────────────────────────────────────────────────────
  # Rich-markup ASCII art. Pad lines to equal length before the closing [/].
  # banner_logo: |
  #   [bold #FFD700]MY LOGO[/]
  # banner_hero: |
  #   [bold #FFD700]  /\  [/]
  #   [bold #FFBF00] /  \ [/]

  # ── Syntax highlighting ───────────────────────────────────────────────────
  # Schemes: hermes | monokai | dracula | one-dark | github-dark | nord
  #          catppuccin | tokyo-night | gruvbox | solarized-dark
  # Token names for overrides: keyword, keyword_type, name, name_builtin,
  #   name_class, name_function, name_function_magic, name_decorator,
  #   name_exception, comment, string, string_doc, string_escape, string_regex,
  #   number, operator, operator_word, error, diff_deleted, diff_inserted
  syntax:
    scheme: monokai
    # overrides:
    #   keyword: "bold #FF79C6"
    #   comment: "italic #6272A4"

  # ── Diff renderer colors ──────────────────────────────────────────────────
  # *_bg / *_fg values MUST be 6-digit hex. Style keys accept Rich styles.
  # diff:
  #   deletion_bg: "#781414"
  #   addition_bg: "#145a14"
  #   deletion_fg: "#ffffff"
  #   addition_fg: "#ffffff"
  #   intra_del_bg: "#9b1c1c"
  #   intra_add_bg: "#166534"
  #   intra_del_fg: "#ff8080"
  #   intra_add_fg: "#80ff80"
  #   line_number: "dim"
  #   hunk_header: "bold cyan"
  #   filename: "bold bright_white"
  #   file_path_fg: "#B4A0FF"
  #   hunk_fg: "#787882"
  #   context_fg: "#969696"

  # ── Markdown rendering styles (Rich style strings) ────────────────────────
  # markdown:
  #   link: "#58A6FF underline"
  #   code_span: "bright_white"
  #   heading_1: "bold bright_white"
  #   heading_2: "bold white"
  #   heading_3: "bold"
  #   heading_4_6: "bold dim"
  #   blockquote: "dim"
  #   blockquote_marker: "▌"
  #   hr: "dim"
  #   task_checked: "bold #4caf50"
  #   task_unchecked: "dim"
  #   strike: "strike"
  #   image_alt: "dim"
  #   bullets: ["•", "◦", "▸", "·"]
  #   ol_numeral: "dim"

  # ── Extended UI colors ────────────────────────────────────────────────────
  # ui_ext:
  #   context_bar_normal: "#5f87d7"
  #   context_bar_warn: "#ffa726"
  #   context_bar_crit: "#ef5350"
  #   tool_error_prefix: "red"
  #   tool_disabled: "red"
  #   tool_lazy: "yellow"
  #   menu_cursor: ["fg_green", "bold"]
  #   menu_highlight: ["fg_green"]
  #   table_header: "bold"
  #   table_col_accent: "bold cyan"
  #   table_col_dim: "dim"
  #   panel_border: "cyan"

  # ── TUI component variables ───────────────────────────────────────────────
  # Textual CSS variable overrides injected into hermes.tcss by ThemeManager.
  # Omitted keys use COMPONENT_VAR_DEFAULTS from theme_manager.py.
  # rule-bg-color MUST match app-bg so rules fade into the background.
  component-vars:
    app-bg: "#1E1E1E"
    rule-bg-color: "#1E1E1E"
    cursor-color: "#FFF8DC"
    # cursor-selection-bg: "#3A5A8C"
    # cursor-placeholder: "#555555"
    # ghost-text-color: "#555555"
    # chevron-base: "#FFF8DC"
    # chevron-file: "#FFBF00"
    # chevron-stream: "#6EA8D4"
    # chevron-shell: "#A8D46E"
    # chevron-done: "#4CAF50"
    # chevron-error: "#E06C75"
    # fuzzy-match-color: "#FFD866"
    # status-running-color: "#FFBF00"
    # status-error-color: "#ef5350"
    # status-warn-color: "#FFA726"
    # status-context-color: "#5f87d7"
    # running-indicator-hi-color: "#FFA726"   # running indicator bright phase
    # user-echo-bullet-color: "#FFBF00"
    # completion-empty-bg: "#2A2A2A"
    # rule-dim-color: "#888888"
    # rule-accent-color: "#FFD700"
    # fps-hud-bg: "#1a1a2e"
    # drawbraille-canvas-color: "#00d7ff"     # braille animation overlay base color
    # scrollbar: "#5f87d7"                    # Textual scrollbar thumb color
    # brand-glyph-color: "#FFD700"            # agent glyph / logo accent in TUI chrome
---

# Example

An example custom skin. Copy this directory to `~/.hermes/skins/<name>/` and edit.
