# Chip Legend in ToolPanel Help Overlay

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** CL-1
**Test file:** `tests/tui/test_chip_legend.py`
**Estimated tests:** 6

---

## Summary

The ToolPanel `?` help overlay (`ToolPanelHelpOverlay`) shows keybindings but has no reference for the chips that appear in the tool block header row. Users see glyphs like `…STARTING`, `DONE`, `ERR`, `2m 3s`, and density labels without any legend. Adding a "Chip legend" section below the bindings table fixes this with zero new surfaces — it's a pure string edit.

---

## CL-1 — Add "Chip legend" section to ToolPanelHelpOverlay

### Problem

`hermes_cli/tui/overlays/_legacy.py:300–320`

The `_BINDINGS_TABLE` constant ends at `?  this help`. Nothing explains the header chips:

- Phase chips: `…STARTING` `…FINALIZING` `STREAMING` `DONE` `CANCELLED` `ERR`
- Duration chip: e.g. `2m 3s` (dim, appended to label after completion)
- Density tier badges: `HERO` `TRACE` `COMPACT` (shown in footer / drop-order trim)
- Flash feedback: `✓ copied`, `✓` prefix on flash messages

A first-time user watching a tool call complete has no way to know what `DONE` or `2m 3s` means without reading source.

### Fix

Append a second section to `_BINDINGS_TABLE` after the existing keybinding lines:

```python
_BINDINGS_TABLE = """\
[bold]ToolPanel key reference[/bold]

[bold]Enter[/bold]   toggle collapse
[bold]j / k[/bold]   scroll 1 line
[bold]J / K[/bold]   scroll page
[bold]< / >[/bold]   scroll top / end
[bold]c[/bold]       copy plain text
[bold]C[/bold]       copy ANSI colors
[bold]H[/bold]       copy HTML
[bold]I[/bold]       copy invocation
[bold]u[/bold]       copy URLs
[bold]o[/bold]       open file/URL
[bold]p[/bold]       copy file paths
[bold]e[/bold]       copy stderr
[bold]E[/bold]       edit command
[bold]O[/bold]       open URL
[bold]r[/bold]       retry on error
[bold]+/-/*[/bold]   expand/collapse/all lines
[bold]?[/bold]       this help

[bold]Header chips[/bold]

…STARTING    tool is initialising
STREAMING    output arriving
…FINALIZING  wrapping up
DONE         completed successfully
CANCELLED    cancelled by user
ERR          exited with error
2m 3s        elapsed time after finish
✓            action confirmed (copy/retry)
HERO         full detail view
TRACE        condensed view
COMPACT      minimal view
"""
```

Two string constant edits are required:

1. `_BINDINGS_TABLE` — append the chip legend section as shown above.
2. `DEFAULT_CSS` — add `overflow-y: auto; scrollbar-gutter: stable;` to the `ToolPanelHelpOverlay` block. Without this, the expanded string (33 content lines + 4 border/padding overhead = 37 rows) exceeds `max-height: 24` and the legend section is silently clipped. The `compose()` method itself needs no change.

### Behavior table

| Content | Expected |
|---------|----------|
| `?` pressed on focused ToolPanel | Overlay shows keybindings section AND chip legend section |
| Overlay width | `width: 50` (existing) — usable content area = 44 chars (−2 border, −4 padding); all chip label lines ≤ 44 chars, no wrap |
| Overlay scroll | `overflow-y: auto` added to `DEFAULT_CSS`; legend accessible by scrolling when terminal < 37 rows |
| No chips visible in current block | Legend still shown (it's static reference, not dynamic) |

### Tests (6)

- `test_bindings_table_has_header_chips_heading` — `_BINDINGS_TABLE` string contains `"Header chips"`
- `test_bindings_table_has_phase_chips` — string contains `"…STARTING"`, `"STREAMING"`, `"…FINALIZING"`, `"DONE"`, `"CANCELLED"`, `"ERR"`
- `test_bindings_table_has_duration_chip` — string contains `"2m 3s"` and `"elapsed time"`
- `test_bindings_table_has_density_chips` — string contains `"HERO"`, `"TRACE"`, `"COMPACT"`
- `test_original_bindings_preserved` — string still contains `"Enter"`, `"j / k"`, `"r"`, `"?"` (regression guard)
- `test_default_css_has_overflow_y_auto` — `ToolPanelHelpOverlay.DEFAULT_CSS` contains `"overflow-y: auto"` (prevents silent legend clipping)

---

## Implementation order

1. CL-1 only — two string constant edits (`_BINDINGS_TABLE` and `DEFAULT_CSS`); tests verify string content, no DOM required.

---

## Test file layout

```python
# tests/tui/test_chip_legend.py

from hermes_cli.tui.overlays._legacy import ToolPanelHelpOverlay

class TestChipLegend:  # 6 tests
    def test_bindings_table_has_header_chips_heading(self): ...
    def test_bindings_table_has_phase_chips(self): ...
    def test_bindings_table_has_duration_chip(self): ...
    def test_bindings_table_has_density_chips(self): ...
    def test_original_bindings_preserved(self): ...
    def test_default_css_has_overflow_y_auto(self): ...

# Total: 6 tests
```

All tests assert against `ToolPanelHelpOverlay._BINDINGS_TABLE` or `ToolPanelHelpOverlay.DEFAULT_CSS` directly — no mount, no pilot.
