# TUI UI Redesign — Pending: PT Mode Fade Rules

## What's done (TUI)

- **TitledRule** and **PlainRule** now use `_fade_rule()` — the `─` chars softly fade from accent color to near-background using Rich's built-in `blend_rgb` (no new deps)
- TitledRule: left pad is dim, title is accent-colored, right fill fades `#CD7F32` → `#3A3A3A`
- PlainRule: full-width fade `#555555` → `#2A2A2A`
- ReasoningPanel: `▌` left gutter marker (dim italic text), no box border
- MessagePanel: TitledRule response header (hidden until first content), no bottom rule
- StatusBar: background matches app background
- All rounded corners removed (`╭╮╰╯`, `┌┐└┘`, `border: round`)

## What's pending (PT mode)

PT mode (`cli.py`) still uses flat two-tone rules for response box open:
```python
_cprint(f"\n{_DIM}{'─' * left_pad}{_RST}{_resp_border_ansi()} {label} {_RST}{_DIM}{'─' * right}{_RST}")
```

**TODO:** Apply the same fade-out to PT mode rules. Same interpolation logic but outputting per-char ANSI truecolor escapes (`\033[38;2;R;G;Bm─`) instead of Rich Text objects. Could extract `_fade_rule_ansi(count, start_hex, end_hex) -> str` helper in `cli.py` using the same `blend_rgb` from Rich.

Affected locations in `cli.py`:
- Response box open (~line 2552) — right-fill `─` chars should fade
- TTS streaming box open (~line 7269) — same pattern
- `_dim_lines()` gutter prefix is fine as-is (no fade needed on `▌`)

## Files changed this session
- `hermes_cli/tui/widgets.py` — ReasoningPanel gutter, MessagePanel response rule, TitledRule/PlainRule fade
- `hermes_cli/tui/hermes.tcss` — removed reasoning border, StatusBar background
- `hermes_cli/tui/app.py` — PlainRule import + compose
- `cli.py` — PT mode box rendering (no corners), `_dim_lines()` gutter prefix
- Tests: 149 passing (updated line counts for no-header reasoning)
