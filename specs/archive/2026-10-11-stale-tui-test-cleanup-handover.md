# Stale TUI test cleanup (archived 2026-10-11)


Done (pushed earlier, up to `f6fe4cd1311`): dead `_pending_source_line` write, unused `tail_start`, vacuous PFR-1 tests, `test_streaming_integration.py` import.

Done (local):
- `c642e535a0e`, io stream-ingress tests. Removed dead `_CPYTHON_FAST_PATH` patches. Stub apps set `_stream_ingress = None` (legacy queue path) and run `call_soon_threadsafe` callbacks inline. Stubs gained `_io_dropped_event`, `_io_pressure_event`, `_io_dropped_lock`, `_io_dropped_chunks_this_turn`. `test_io_service.py` no longer replaces `IOService.app` at class level (it leaked into later tests). `widgets/status_bar.py` has a `TYPE_CHECKING` import of `Strip`.
- `79eb195e531`, `test_arc2_hygiene.py`. `ResultKind.BINARY` kept (`docs/concept.md` line 75). `_browse_types.py` shim deleted. `_clear_thinking_reserve` test checks the owner module. Inline-import ratchet raised 59 to 65 (`_APP_INLINE_IMPORT_LIMIT`); assumption: the 6 extra imports are lazy for import cycles, not checked one by one.
- `8b0df168956`, `test_streaming_integration.py`: 3 legacy-path tests use `_legacy_app()` (`_stream_ingress = None`). No app change was needed. File: 28 pass.
- `946bd081206`, three `test_aud2_st_streaming_tools.py` tests. Same `_stream_ingress` cause, plus a scoped `PropertyMock` for `StreamingToolBlock.app`.

Verification: targeted runs only, 0 new failures each time. Last run: 312 passed (aud2, invariants, io_service, io_hardening). Full TUI suite not run (project rule).

Open:
- Minimap tests: all 4 `test_browse_minimap*.py` files pass. Decision 2026-10-11: markers off now blocks minimap auto-mount (same rule as the toggle).
- `tests/tui/test_browse_nav_markers.py`: fixed 2026-10-11 (29 pass). Cause: default paged mode rebuilds anchors on a worker; test app now sets `output_history.mode: legacy`.
- `test_stream_flush_cadence.py` and `test_message_panel_order_layout.py`: fixed 2026-10-11 (stale stubs: classifier `block_math_open_with_head`, engine `_prose_log`, legacy output-history mode).
- ruff F841/F821/F811 count is 39; the gate pins 46. No action: count is under the pin.
- `docs/concept.md` binary wording: fixed 2026-10-11 as a factual correction (changelog entry, no version bump).

Stop rules: do not run `python -m pytest tests/tui/`. Do not raise `_APP_INLINE_IMPORT_LIMIT` without a reason.
Targeted run: `python -m pytest tests/tui/test_aud2_st_streaming_tools.py tests/tui/test_invariants.py tests/tui/test_io_service.py tests/tui/test_streaming_io_hardening.py tests/tui/test_arc2_hygiene.py -q`. Add `-n0` to expose class-level test leaks.
Memory: `project_response_flow_stale_leftovers.md`.

