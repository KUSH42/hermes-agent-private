# Tool rendering — HTTP and browser URL fixtures spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** B-U
**Test file:** `tests/tui/test_tool_result_parse.py`
**Estimated tests:** 4 changed/new

## Summary

HTTP and browser URL fixtures closes the bounded issues below. Deferred work has explicit blockers.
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

## B-U — Test each URL action on its owning parser branch

### Problem

`test_tool_result_parse.py:66–89` defaults to `browser_scroll` but expects the
HTTP-only `open_url` action. Stage 3 observes `web_extract` exposes open_url;
structured browser URL results expose an artifact and `open_first` instead.
`tool_result_parse.py:749–808,880,906` owns those separate branches.

### Fix

Pass `name="web_extract"` explicitly in the HTTP positive and negative URL
fixtures. Keep the shared helper default unchanged for unrelated browser tests.
Use synthetic `https://example.invalid` URLs. Preserve no-URL and copy-body
assertions. Add browser acceptance for structured URL artifacts and open_first.
Do not change production URL extraction or require raw browser text to expose
URL actions. That optional policy remains deferred, not silently approved.

### Behavior table

The existing parser branches define these cases.

| Input | Expected |
| --- | --- |
| web_extract body contains URL | open_url and copy_body |
| web_extract body has no URL | No open_url; copy_body remains |
| browser_scroll structured url | Exact URL artifact and open_first |
| browser_scroll raw URL text | Existing copy_body; no new URL action |

### Tests (4)

Keep `test_web_result_open_url_shown_when_url_present` and
`test_web_result_open_url_hidden_when_no_url_in_body`, with explicit HTTP names.
Add `test_structured_browser_url_remains_openable` and
`test_browser_raw_text_keeps_current_action_contract`, asserting the browser
rows. Keep `test_web_result_copy_body_always_present` unchanged.

## Implementation order and verification

Correct the two HTTP fixtures, then add browser tests. Run the complete
`test_tool_result_parse.py` owner file before and after the test-only change.
Run the positive HTTP URL node separately between those passes. No production
file or dependency changes. No dependency on other follow-up specs exists.

## Review record

Current-session review: zero HIGH, MEDIUM, or LOW issues. Explicit HTTP
fixtures preserve URL discoverability and copy assertions. Browser assertions
cover the current structured branch. Scope APPROVED; raw-browser extraction
policy stays deferred. No production changes or tests run during review.
