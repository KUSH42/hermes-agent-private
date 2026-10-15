# Tool rendering — Mounted search style safety spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** B-S
**Test file:** `tests/tui/test_render_search_overhaul.py`
**Estimated tests:** 2 new; retain 7 recorded tests

## Summary

Mounted search style safety closes the bounded issues below. Deferred work has explicit blockers.
An approved header covers only the included fixes, not deferred policy choices.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `10bfb2a8546`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the concept's `render` reference is
stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## B-S — Supply a Rich style for every search segment

### Problem

`body_renderers/search.py:295–324` renders noncursor strips with segments whose
style can be None. Stage 3 reproduces a crash in Textual's monochrome filter.
Seven navigation/footer/sticky-header tests fail before their assertions.

### Fix

In `VirtualSearchList.on_mount`, normalize each cached segment with
`Segment(segment.text, segment.style or Style(), segment.control)` before
constructing the strip. Keep existing nonempty ANSI styles and control data.
Do not disable monochrome filtering. Keep cursor reversal in `render_line`.
Do not change navigation, footer, sticky headers, or the search parser.
This is visual-channel safety, not axis vocabulary or resolver work.

### Behavior table

Every rendered segment has a defined style.

| Segment | Expected |
| --- | --- |
| Plain, noncursor | Defined empty Rich style |
| ANSI styled | Original style preserved |
| Cursor | Original style plus reversal |
| Control segment | Original control data preserved |

### Tests (2)

Add `test_plain_search_rows_survive_supported_monochrome_filter`, using a
mounted list, the real monochrome filter, and at least one noncursor plain row.
Assert mount succeeds, segment styles exist, and text remains readable.
Add `test_search_style_normalization_preserves_color_and_cursor_selection`,
using colored and control segments on the normal color path. Assert original
style/control data survive and reversal is restricted to the cursor.
Retain all seven Stage 3 S-group tests and their original behavioral assertions.

## Implementation order and verification

Normalize cached strips before adding regression assertions. Run
`test_render_search_overhaul.py`, `test_tool_body_renderer_regression.py`,
`test_renderer_registry_streaming.py`, and `test_invariants.py` through the
wrapper for baseline and verification. Run the new monochrome test separately
between those passes. No dependency on normalization or lifecycle specs exists.

## Review record

Current-session review: zero HIGH, MEDIUM, or LOW issues. The segment
normalization preserves control data and cursor style. The two tests cover
monochrome mounting and the normal color path. Scope APPROVED.
No production changes or tests run during review.
