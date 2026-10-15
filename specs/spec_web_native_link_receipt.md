# Web renderers — Native link receipt spec (WG-2)

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15 (split from `2026-10-13-web-markdown-acceptance-gap-spec.md`)
**Branch base:** `feat/textual-migration`
**Addresses:** WG-2 (native browser receipt for web links)
**Test file:** `tests/tui/test_web_markdown.py`
**Estimated tests:** 1
**Related specs:** `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1), `2026-10-13-web-renderers-markdown-spec.md` (WR-M1)
**Recommended profile:** H. The "Recommended implementation order and model guidance" section of `specs/tool-placement-completion-plan.md` (order 7) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: WG-2 text went through WG passes 1–3 inside the WG spec; pass-3
findings 2, 10, and 15 were applied at the split. Pass 1 of this file
(2026-10-15) found 2 HIGH, 9 MEDIUM, 4 LOW; all applied; none rejected.
Pass 2 (2026-10-15) found 0 HIGH, 13 MEDIUM, 3 LOW; all applied; none
rejected. Pass 3 (2026-10-15) found 0 HIGH, 9 MEDIUM, 4 LOW; all applied;
none rejected. Pass 4 (2026-10-15) found 0 HIGH, 5 MEDIUM, 2 LOW; all
applied; none rejected. Pass 5 (2026-10-15) found 1 HIGH, 4 MEDIUM, 2 LOW;
all applied; none rejected. Under the user's 2026-10-15 instruction, no
further pass starts until this spec is first in implementation order.

---

## Summary

Prove that valid web links in completed `web_search` and `web_extract`
results reach a native browser through each distinct opening mechanism
(the platform opener behind `safe_open_url`, and terminal OSC 8 hyperlinks),
and that unsafe destinations stay non-actionable. This spec adds test fixtures, a fixture option in a capture
script, and a local receipt server. It changes no production code, URL
policy, or opener behavior.

## Scope and contract owners

- `docs/web-renderers-concept.md:101–103`: W-4 (identity URLs display as
  literal text), W-5 (actionable entry URLs), and W-5a (inline Markdown
  URLs) own link presentation and actionability.
- `render_markdown_rows` (`hermes_cli/tui/body_renderers/web_markdown.py:189`)
  owns which inline destinations become actionable. Its check runs inside
  `_rewrite` (lines 79–122; the actionability check at lines 94–100) with
  the `allow_links` flag (line 185). This spec
  does not restate that check; it asks the renderer which destinations are
  actionable (WG-2 Fix step 2).
- `docs/reports/2026-10-13-web-markdown/README.md:60–70` records the current
  evidence boundary.

## WG-2 — Opener dispatch does not prove native receipt

### Problem

The report at `docs/reports/2026-10-13-web-markdown/README.md:60–70` verifies
opener dispatch and safe OSC 8 targets. Neither proves that a browser
received the destination. A completed web result has these activation
routes:

- The footer chip `o open first` (label formatter: `hermes_cli/tui/services/chip_format.py:31-32`):
  `_web_semantic_summary` (`hermes_cli/tui/tool_result_parse.py:813–816`)
  emits the action `open_first`, which maps to
  `ToolPanel.action_open_primary` (`hermes_cli/tui/tool_panel/_footer.py:66`). That action
  opens the first URL artifact (`hermes_cli/tui/tool_panel/_actions.py:217–258`) through
  `safe_open_url` (`hermes_cli/tui/io_boundary.py:370`), which dispatches the platform
  opener.
- The identity URL row of each entry, an OSC 8 hyperlink
  (`hermes_cli/tui/body_renderers/web_search.py:71`,
  `hermes_cli/tui/body_renderers/web_extract.py:71`).
- Inline Markdown links in entry content (W-5a), also OSC 8 hyperlinks.
- URL artifact chips (`--artifact-chip`,
  `hermes_cli/tui/tool_panel/_footer.py:994-1005`) and the `O` binding
  (`hermes_cli/tui/tool_panel/_core.py:205`, `action_open_url`,
  `hermes_cli/tui/tool_panel/_actions.py:296-318`). Both dispatch through the same `safe_open_url` as
  the `open first` chip. Their dispatch is covered by the existing
  opener-dispatch tests; this spec proves native receipt of `safe_open_url`
  once, through the `open first` chip, and does not repeat it per route.

A successful dispatch does not establish browser navigation.

### Fix

1. **Receipt server.** Add `scripts/web_receipt_server.py`.
   - Arguments: `--port PORT` (required) and `--log PATH` (required).
   - Binds to 127.0.0.1 only and serves one page for any GET target, with
     status 200, `Content-Type: text/html; charset=utf-8`, and
     `Cache-Control: no-store`.
   - Appends one line per request to `PATH`: a UTC RFC 3339 timestamp with
     millisecond precision and a `Z` suffix, a tab, and the request-target
     (the raw path and query of the request line).
   - The page shows the request path, the query, and `location.hash`. The
     page's script sets them with `textContent`, never as HTML.
   - No external network access; no personal browser profile is required.
2. **Fixture rebasing** in `tests/tui/test_web_markdown.py`, next to
   `raw_result` (line 55):
   - Add `rebase_fixture_url(base: str, tag: str) -> str`. It returns
     `f"{base}{tag}?case={tag}#{tag}"`. It raises `ValueError` unless `base`
     ends with `/` and `tag` is a nonempty string of ASCII letters and
     digits.
   - Add keyword `url_base: str | None = None` to `raw_result`. When it is
     `None`, its output is unchanged.
   - When it is set:
     - Each entry URL becomes `rebase_fixture_url(url_base, f"e{index}")`,
       where `index` is the entry's existing `range(count)` index.
     - The actionable inline destinations are `links(rows(source))`, using
       the module's existing helpers (lines 62–73), which call the production
       renderer. Sort that set. For position `k` with target `href`,
       replace the text `"](" + href + ")"` with
       `"](" + rebase_fixture_url(url_base, f"i{k}") + ")"` wherever that
       text is not the end of an image (`![...]`): find the `[` that the
       `]` closes by scanning left with bracket depth, skipping escaped
       brackets, and skip the occurrence if that `[` is preceded by `!`.
       Correctness check (binding), per occurrence and per set; on any
       mismatch raise `ValueError` naming the offending targets:
       - Per occurrence: for each replaced occurrence, take the link text
         from its opening `[` to its closing `)` and render that text
         alone; `links(rows(link_text))` must equal exactly the set that
         holds only its rebased `i{k}` URL. A replaced occurrence that the
         renderer leaves non-actionable fails this check.
       - Per set: `links(rows(rebased_source))` must equal exactly the set
         of rebased `i{k}` URLs. This rejects sources with autolinks,
       reference links, links with titles, normalized destinations, or an
       actionable `href` that also appears as a non-actionable destination
       (for example an empty-label link with the same `href`). Every other destination (for example
       `/rel`, `https://example.com/%1Bx`, links with empty labels, and
       anything the renderer leaves literal) stays unchanged.
     - The rebased source is used for every entry; tests use `count=1`.
3. **Capture option.** Add `--fixture-url-base URL` to
   `scripts/capture_web_markdown.py` (argument parser at line 29).
   - `MarkdownCaptureApp` gains keyword `url_base: str | None = None` in its
     constructor, stored as `self.url_base`; `main` passes the option value.
   - When set, `MarkdownCaptureApp._complete_fixture` (lines 17–25) passes it
     to `raw_result` as `url_base`, and replaces the appended `Control
     evidence` entry URL (`https://example.com/controls`, line 23) with
     `rebase_fixture_url(url_base, "c0")`. The entry's control-character
     description stays unchanged.
   - When absent, `_complete_fixture` passes JSON identical to today's to
     `self.complete`.
4. **Terminal path.** Run WG-2 directly in the native terminal emulator,
   without tmux, so that OSC 8 activation reaches the terminal. The terminal
   must support OSC 8 hyperlinks. Capture one byte file per tool with
   `script`, started before that tool's three activations: on Linux,
   util-linux `script -q -e -c '<capture command>' <bytes file>`; on macOS,
   BSD `script -q <bytes file> <capture command>`. The capture command sets
   the shim `PATH` (criterion 1) through `env`, because BSD `script` runs its
   arguments with no shell:
   `env PATH=<shim dir>:$PATH python3 scripts/capture_web_markdown.py --tool <tool> --fixture-url-base http://127.0.0.1:P/`.
5. **Option scope.** `--fixture-url-base` applies only to
   `MarkdownCaptureApp`. If `--floor-scene`
   (`spec_web_output_test_harness.md`, WH-2) is also given, `main` stops
   with `parser.error`.

### Behavior table

Run each positive action for both `web_search` and `web_extract` at 100×35.
After the fixture completes, press `h` (HERO), `e` (scroll end), and `b`
(scroll start), the `CaptureApp` bindings (`scripts/capture_web_renderers.py:37-39`),
so every entry row, including `Control evidence`, is drawn at least once.

| Case | Action | Expected destination |
|---|---|---|
| footer | Scroll until the `o open first` chip is visible, then click it (not the `o` key, which bypasses the chip, `hermes_cli/tui/tool_panel/_core.py:192`) | `e0` |
| identity | Activate entry 0's identity URL row (OSC 8) | `e0` |
| inline | Activate the inline `Guide` link (OSC 8) | the `i{k}` destination for `https://example.com/inline` |
| negative | Inspect all OSC 8 targets in the byte file | exactly the rebased `e0`, `i{k}`, and `c0` targets; no unsafe or `evil.example` target |

### Acceptance criteria

1. **Positive receipt.**
   - Precondition: the receipt server runs, started with
     `python3 scripts/web_receipt_server.py --port P --log L` (the project's interpreter; record its path); the
     measured terminal size is 100×35 (otherwise every case of the run is
     unverified); the browser has session restore turned off and no open
     tabs on `127.0.0.1:P`; the desktop's default URL handler (`xdg-open` on Linux, `open` on macOS) is
     the browser recorded below; the terminal's link handler opens that same
     browser.
   - Action: in the terminal, run `tput cols; tput lines` and record the
     size. For each tool, start one `script` session running the capture
     command of Fix step 4, press `h`, `e`, `b`, then perform the three
     positive cases in table order. For the identity and inline cases,
     use the terminal's documented hyperlink gesture while the app's mouse
     reporting is active (for example Ctrl+click), and record the gesture.
     Opener shim: before changing `PATH`, resolve the real opener's
     absolute path (`command -v xdg-open` on Linux, `command -v open` on
     macOS) and record it. Create a shim directory that holds one script
     with the opener's name; the script appends one line to
     `opener-shim.log` (a UTC RFC 3339 timestamp with millisecond precision
     and a `Z` suffix, a tab, and the arguments) and then runs
     `exec <recorded absolute path> "$@"`. Do not set `BROWSER`:
     `safe_open_url` runs only the platform opener
     (`hermes_cli/tui/io_boundary.py:388-399`). If the real `xdg-open`
     falls back to `$BROWSER`, that program is not shimmed, so it writes no
     shim line. The terminal's own hyperlink handler is not launched from
     the app's environment, so it does not use the shim. Immediately before each activation, record the
     activation timestamp with `date -u +%Y-%m-%dT%H:%M:%S.%3NZ` in a second
     terminal (on macOS, `gdate` from GNU coreutils), then activate through
     real user input. A case ends at its matching log line in `L` (Result
     below) or 30 s after its activation timestamp, whichever comes first.
     Start the next activation only after the previous case has ended and
     its browser tab is closed.
   - Result: the first log line in `L` whose timestamp is at or after that
     activation timestamp (millisecond comparison) and whose request-target
     contains `case=` (other lines, such as `/favicon.ico`, are skipped) has
     a request-target
     equal to the expected destination's path and query; the browser page shows the expected
     path, query, and fragment (compared after parsing, which tolerates
     address-bar normalization).
   - Failure: no such log line before the case ends, a different
     request-target, a fragment mismatch, or an `opener-shim.log` line whose
     timestamp falls between the activation timestamp and the end of an
     identity or inline case (the app, not the terminal, opened the URL).
     The footer case must write exactly one shim line in the same window.
   - Verification: one evidence file per case,
     `docs/reports/2026-10-13-web-markdown-acceptance-gap/receipt-<tool>-<case>.md`,
     holding the expected URL, the activation timestamp, the log line, a
     terminal screenshot, and a browser screenshot. Also record the code
     revision (`git rev-parse HEAD`, as the plan's "Final acceptance and
     completion" section requires), `opener-shim.log`, the measured
     terminal size, OS, desktop
     session, terminal name and version, browser version, skin, the fixture,
     server, and `script` commands, and the activation gesture, with UTC
     RFC 3339 timestamps.
2. **OSC 8 target set.**
   - Precondition: the per-tool `script` byte file from criterion 1.
   - Action: extract every OSC 8 target with the pattern
     `\x1b]8;[^;]*;([^\x07\x1b]*)(\x07|\x1b\\)` and drop empty targets
     (link ends).
   - Result: the set of targets equals the set of rebased destinations the
     fixture produced (`e0`, each `i{k}`, and `c0`). For the hyperlink cases,
     each target equals its rebased URL exactly.
   - Failure: any expected target missing, or any other target, including a
     relative, `%1B`, or `evil.example` destination.
   - Verification: `docs/reports/2026-10-13-web-markdown-acceptance-gap/receipt-osc8-<tool>.md`
     with the code revision, the extraction command and the target list, and
     the gzip-compressed
     byte file beside it (`receipt-osc8-<tool>.bytes.gz`). Do not open unsafe
     destinations to prove the negative case.

If the environment lacks a browser, a desktop, or an OSC 8 terminal, mark
each affected case unverified. Set `Acceptance` in this order of precedence:
`failed` if any case failed; `passed` if every case passed; `partial` if at
least one case passed and the rest are unverified; `unverified` otherwise.

### Tests (1)

- `test_raw_result_url_base_rebases_only_actionable_destinations` —
  parameterized over `web_search` and `web_extract`, with a test-local
  `source` that holds one safe inline link `[Guide](https://example.com/inline)`,
  one image `![pic](https://example.com/inline)` with the same destination,
  one relative link `/rel`, one `https://example.com/%1Bx` link, and one
  empty-label link `[](https://example.com/empty)`:
  - `raw_result(name, source, url_base="http://127.0.0.1:8765/")` gives entry
    URL `http://127.0.0.1:8765/e0?case=e0#e0`, rebases only the `Guide` link
    to the `i0` URL, and leaves the image and the other three destinations
    unchanged.
  - `raw_result(name, source)` gives entry URL `https://example.com/0` and
    the unchanged `source` in every text field.
  - `rebase_fixture_url("http://127.0.0.1:8765", "e0")` and
    `rebase_fixture_url("http://127.0.0.1:8765/", "e-0")` raise `ValueError`;
    a source with only an autolink `<https://example.com/a>` makes
    `raw_result(..., url_base=...)` raise `ValueError`; a source with
    `[Guide](https://example.com/inline)` and the empty-label link
    `[](https://example.com/inline)` makes `raw_result(..., url_base=...)`
    raise `ValueError` (per-occurrence check).
  Why: native evidence is worthless if the fixture emits different targets
  than the server serves, or rebases a destination that must stay unsafe.

Existing link-policy and opener-dispatch tests continue to protect routing.
They do not substitute for native receipt.

## Implementation order

1. Add `rebase_fixture_url`, `url_base`, and the test.
2. Add `--fixture-url-base` and `scripts/web_receipt_server.py`.
3. Run the native checks. Record results independently of WG-1, so a missing
   desktop cannot hide WG-1 evidence.

## Verification procedure

1. Baseline before change: `tests/tui/test_web_markdown.py` and
   `tests/tui/test_invariants.py` through `scripts/run_tests.sh`.
2. Run the new test with the single-test syntax.
3. Run the step-1 file and `tests/tui/test_invariants.py` again; no new
   failure is allowed. The invariants gate applies to every TUI spec
   (`.claude/CLAUDE.md`, "TUI specs & invariants"), including one that
   changes only tests and scripts.
4. Check in the diff that `_complete_fixture` builds the same JSON as today
   when `--fixture-url-base` is absent (Fix step 3); the test's
   `url_base=None` assertion covers `raw_result`. With the option set, the
   `c0` URL must appear in criterion 2's OSC 8 target list; that list is the
   evidence.
5. Start the receipt server, send one request with
   `curl -i 'http://127.0.0.1:P/e0?case=e0'`, and check: status 200, the
   `Content-Type` and `Cache-Control` headers from Fix step 1, a listening
   socket on 127.0.0.1 only (`ss -ltn` or `lsof -i`), one log line in the
   Fix step 1 format with a `Z` timestamp, and page source that sets the
   displayed values with `textContent`. Record the output in
   `docs/reports/2026-10-13-web-markdown-acceptance-gap/receipt-server-check.md`.

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. Implementation requires explicit user instruction.

## Test file layout

```python
# tests/tui/test_web_markdown.py — 1 module-level test function (WG-2)
# Total: 1 test
```
