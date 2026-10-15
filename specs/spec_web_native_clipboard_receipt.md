# Web renderers — Native clipboard receipt spec (WCR)

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15 (split from `2026-10-13-web-renderers-output-copy-spec.md`, WR-C1 criterion 4)
**Branch base:** `feat/textual-migration`
**Addresses:** WCR-1 (native clipboard receipt for the web "Copy output" control); completion plan row FU-4
**Test file:** `tests/tui/test_web_clipboard_receipt.py`
**Estimated tests:** 2
**Depends on:** `2026-10-13-web-renderers-output-copy-spec.md` (WR-C1 control) implemented
**Recommended profile:** M. The plan's "Recommended implementation order and model guidance" (order 8, `specs/tool-placement-completion-plan.md`) owns this profile and defines its model and reasoning effort. The profile approves nothing.

Review log: the criterion went through output-copy passes 7–9 inside WR-C1.
After pass 9 (1 HIGH, 6 MEDIUM, 5 LOW, all in this criterion and the plan),
it moved here by the split rule recorded on 2026-10-15; pass-9 findings are
applied here and in the plan. Pass 1 of this file (2026-10-15, with
output-copy pass 10) found 2 HIGH, 7 MEDIUM, 3 LOW here; all applied; none
rejected. Pass 2 (2026-10-15, with WG-2 pass 4) found 0 HIGH, 5 MEDIUM,
4 LOW; all applied; none rejected. Pass 3 (2026-10-15, with WG-2 pass 5)
found 0 HIGH, 4 MEDIUM, 3 LOW; all applied; none rejected. Under the user's
2026-10-15 instruction, no further pass starts until this spec is first in
implementation order.

---

## Summary

The user kept native clipboard receipt in scope on 2026-10-15. This spec
proves that the web result's compact "Copy output" control (WR-C1) puts the
expected bytes on the operating system clipboard in a physical terminal. It
adds a test plugin, payload fixtures, and evidence steps. It changes no copy
behavior; the output-copy spec owns the payload rules.

## Scope and contract owners

- `2026-10-13-web-renderers-output-copy-spec.md`, WR-C1, owns the control,
  its payload owners, and its feedback. This spec does not restate them.
- `hermes_cli/tui/osc52.py` owns the OSC 52 size cap (`_MAX_RAW_BYTES`,
  line 26) and the cut (`write`, lines 51-86). This spec imports the value;
  it never copies it.
- `services/theme.py:496-549` (`copy_text_with_hint`) owns the clipboard
  channels; `cli.py:17591-17613` owns their selection at startup.
- `CLAUDE.md`, rule 14, owns the timestamp format (UTC RFC 3339 with `Z`).

## WCR-1 — Copy dispatch does not prove clipboard receipt

### Problem

The output-copy spec's mounted tests capture the payload at a mocked
transport. They do not prove that the operating system clipboard received
it. OSC 52 (channel 1) always runs and cuts text at `_MAX_RAW_BYTES`
(`osc52.py:26`, `:68-86`); a helper (`wl-copy`, `xclip`, or `xsel`) or
Textual's `copy_to_clipboard` may also run, depending on startup
(`cli.py:17591-17613`). Inside tmux, OSC 52 is wrapped for passthrough
(`osc52.py:91-95`). Production keeps the archive enabled
(`services/transcript.py:187-188`).

### Fix

1. **Payload constants** in `tests/tui/test_web_clipboard_receipt.py`:
   `MARKER_SEARCH` (a `web_search` result), `MARKER_EXTRACT` (a `web_extract`
   result), and `LARGE_EXTRACT` (a `web_extract` result). Each is ASCII JSON
   with a distinct marker string. Module-level assertions import
   `_MAX_RAW_BYTES` (`osc52.py:26`) and `DEFAULT_RESULT_SIZE_CHARS`
   (`tools/budget_config.py:17`): the UTF-8 size of each marker constant is
   at most `_MAX_RAW_BYTES`, and the size of `LARGE_EXTRACT` is larger than
   `_MAX_RAW_BYTES` and at most `DEFAULT_RESULT_SIZE_CHARS` (the result limit
   that applies to a plugin tool without its own limit,
   `tools/registry.py:438-446`).
2. **Test plugin** `tests/fixtures/hermes_plugins/web_receipt/`, a
   directory plugin with `plugin.yaml` (name `web_receipt`) and
   `__init__.py` with `register(ctx)` (`hermes_cli/plugins.py:19-20`).
   - `register(ctx)` calls `ctx.register_tool` (`hermes_cli/plugins.py:317`)
     for `web_search` and `web_extract` with toolset `web` and the built-in
     schemas `WEB_SEARCH_SCHEMA` and `WEB_EXTRACT_SCHEMA` imported from
     `tools/web_tools.py`, and `check_fn=check_web_api_key` from the same
     module. A registration in the same toolset replaces the built-in entry
     (`tools/registry.py:284-331`; the shadowing rejection applies only to a
     different toolset).
   - `web_search`: a sync handler that returns `MARKER_SEARCH`.
     `web_extract`: `is_async=True` and an async handler that returns
     `LARGE_EXTRACT` when the first item of the `urls` argument contains
     `large`, and `MARKER_EXTRACT` otherwise.
   - Each handler call appends one line to
     `$HERMES_HOME/web_receipt_calls.log`: three tab-separated fields, a UTC
     RFC 3339 timestamp with millisecond precision and a `Z` suffix, the tool
     name, and the `query` or first URL.
   - Install: copy the directory to `$HERMES_HOME/plugins/web_receipt/` (the
     user plugin directory, `hermes_cli/plugins.py:840-842`) and run
     `hermes plugins enable web_receipt` (`hermes_cli/plugins_cmd.py:631`);
     user plugins load only when `plugins.enabled` lists them
     (`hermes_cli/plugins.py:930-946`).
   - Toolset availability: the `web` toolset check stays
     `check_web_api_key`. In the scratch `HERMES_HOME` config set
     `web.backend: exa` and in the environment set `EXA_API_KEY=wcr-dummy`,
     so `_is_backend_available("exa")` is True
     (`tools/web_tools.py:209-212`). No backend request happens, because the
     plugin replaced both handlers.
   The plugin replaces tool results only; it does not touch the copy path.
3. **Reference capture test** (WCR test 1): mounted, with the transcript
   service enabled as in production (`services/transcript.py:187-188`), so
   the live panel has `_history_entries` and copies the archive source; and
   with a captured transport (`theming.copy_text_with_hint` replaced by a
   recorder, as the output-copy tests do). For each constant:
   - complete it through `complete_tool_call` and activate the compact
     control on the live panel;
   - build its historical entry with `historical_factory`
     (`transcript/replay.py:500`) from the archive store's records of that
     call, the same factory the transcript window uses on reload and on
     session resume (`transcript/window.py:1151`, in `_admit_view`), and activate its compact
     control;
   - compute the OSC 52 reference: with `TMUX` removed from the environment
     (`monkeypatch.delenv`) and `hermes_cli.tui._osc_writer.write_osc`
     patched to capture its bytes, call `osc52.write(captured_payload,
     app=object())` (the `app` branch, `osc52.py:96-104`), and decode the
     base64 field of the captured `ESC ] 52 ; c ; <base64> BEL` sequence.
   Assertions: exactly one capture per activation; the live and historical
   captures equal the payload that the output-copy spec's WR-C1 owners
   define (the retained archive source,
   `2026-10-13-web-renderers-output-copy-spec.md`, WR-C1 "Fix"); for each
   marker, the OSC 52 reference equals the captured payload; for
   `LARGE_EXTRACT`, the OSC 52 reference differs from the payload and is at
   most `_MAX_RAW_BYTES` bytes (cut at a code-point boundary). Then write
   `docs/reports/2026-10-13-web-output-copy/wcr-references.md` (owned by this
   spec; the test overwrites the whole file each run). The file starts with
   the code revision (`git rev-parse HEAD`) and has one table row per path
   and constant, with the columns `path`, `constant`, `payload_sha256` (the
   captured payload), and `osc52_reference_sha256` (the decoded OSC 52
   reference).
4. **Session.** Use the end-to-end harness that
   `skills/tui-development/references/output-history.md:347-348` names
   (`~/.hermes/tui-e2e-harness/`: a fake streaming model server and a
   scratch `HERMES_HOME`). Install and enable the step-2 plugin in that home,
   and set the step-2 toolset configuration. Start the fake server as its
   README says, with a model script that calls
   `web_search`, then `web_extract` with a normal URL, then `web_extract`
   with a URL that contains `large`. Launch `hermes` directly in the physical
   terminal with the harness environment, not through the harness's tmux
   driver, with `TMUX` unset. "Harness environment" means `HERMES_HOME` and
   the provider endpoint, model, and key variables that the harness README
   sets for the fake server; record each name and value (a dummy key value is
   not secret), plus `web.backend` and `EXA_API_KEY` from Fix step 2. Record
   the model script file in the evidence. The harness counts as unavailable
   when it is absent or when its README documents no way to script the
   three tool calls; then every case is unverified.
5. **Paths.**
   - Live: the result's live panel in the turn that ran the tool.
   - Historical: quit, then run `hermes --continue` in the same
     `HERMES_HOME`; the earlier turn renders through session replay as
     historical entries. `web_receipt_calls.log` must gain no line during
     the `--continue` session.

### Configurations

Run each configuration whose prerequisites hold.

| Config | Prerequisites | Expected clipboard content | Expected truncation hint (`services/theme.py:558-565`) |
|---|---|---|---|
| H (helper) | Linux desktop; `HERMES_CLIPBOARD` unset; OSC 52 clipboard writes disabled in the terminal's settings; `wl-copy`, `xclip`, or `xsel` installed | Full payload, every constant | Shown for `LARGE_EXTRACT` (channel 1 reports a cut even when the helper delivers the full text); not shown for the markers |
| O (OSC 52) | `HERMES_CLIPBOARD=1` (then startup selects no helper, `cli.py:17612-17613`); a terminal with OSC 52 clipboard writes enabled; Linux or macOS | Markers: full payload. `LARGE_EXTRACT`: the full payload or the cut reference; record which | Shown for `LARGE_EXTRACT`; not shown for the markers |

On macOS, H does not apply because its prerequisites require a Linux
desktop.

Derive the H helper from the `cli.py:17603-17611` rule and the recorded
`XDG_SESSION_TYPE`, `WAYLAND_DISPLAY`, `DISPLAY`, and installed helpers.
Read the clipboard with the reader that matches the selected clipboard:
`wl-paste --no-newline` for `wl-copy`; `xclip -o -selection clipboard` for
`xclip`; `xsel --clipboard --output` for `xsel`. In O, use the reader for the
session type (`wl-paste --no-newline` on Wayland, `xclip -o -selection
clipboard` on X11, `pbpaste` on macOS).

### Acceptance criteria

1. **Native receipt.**
   - Precondition: the session (Fix steps 4-5) in a configuration whose
     prerequisites hold; WCR test 1 has written the references at the same
     code revision (`git rev-parse HEAD`) that `terminal-checks.md` records
     for the native run. A reference file from another revision does not
     count; rerun WCR test 1 first.
   - A case is one configuration × path × constant, named
     `<config>-<path>-<constant>` (for example `H-live-LARGE_EXTRACT`).
   - Action, per case: write the sentinel `WCR-SENTINEL-<case>` to the
     clipboard with the selected helper (in O, with the native writer for
     the session type: `wl-copy`, `xclip -i -selection clipboard`, or
     `pbcopy`); start a screen recording of the terminal; focus the compact
     control and press Enter through real keyboard input; keep recording
     after Enter for the helper timeout plus the truncation hint duration
     plus 0.8 s, with both values read from their owner
     `services/theme.py` (`copy_text_with_hint`, lines 496-565) at the
     recorded revision; read the clipboard into
     `docs/reports/2026-10-13-web-output-copy/receipt-<config>-<path>-<constant>.bin`.
   - Result: the file's SHA-256 equals the expected reference for the path
     and constant (table above: `payload_sha256` for a full payload,
     `osc52_reference_sha256` for the cut reference, both from
     `wcr-references.md`), and
     the recording shows or does not show the truncation hint at any time in
     its window, as the table expects.
   - Failure: the sentinel read back, a hash that matches no expected
     result, or a hint that differs from the table. A
     `web_receipt_calls.log` line during a `--continue` session fails every
     historical case of that configuration.
   - Verification: `docs/reports/2026-10-13-web-output-copy/terminal-checks.md`
     records, per case, the file hash, the reference hash, the recording
     path, the observed hint text, and the environment, as the plan's "Final
     acceptance and completion" section requires: the code revision
     (`git rev-parse HEAD`), the terminal size (`tput cols; tput lines`), OS
     and desktop
     session, terminal name and version, the terminal's OSC 52 setting,
     `HERMES_CLIPBOARD`, `TMUX` (unset), `web.backend`, `EXA_API_KEY`
     (dummy value), `XDG_SESSION_TYPE`,
     `WAYLAND_DISPLAY`, `DISPLAY`, installed helpers, the derived helper,
     the reader and writer commands, the harness commands, and timestamps.

If a configuration's prerequisites do not hold, or the environment lacks a
desktop, a clipboard reader, the harness, or a physical terminal, mark each
affected case unverified, or "not applicable" for H on macOS. Applicable
cases are all cases not marked "not applicable". Set `Acceptance` in this
order of precedence: `failed` if any case failed; `passed` if every
applicable case passed; `partial` if at least one case passed and the other
applicable cases are unverified; `unverified` otherwise. A transport mock or callback spy between
control activation and the OS clipboard never satisfies this criterion.

### Tests (2)

- `test_wcr_reference_payloads_recorded_for_live_and_historical_paths` —
  Fix step 3, including the OSC 52 reference per constant. Why: native hashes need fixed references from the same copy
  owners.
- `test_wcr_plugin_replaces_builtin_web_tools` — with a temporary
  `HERMES_HOME` holding the installed plugin, `plugins.enabled:
  [web_receipt]`, `web.backend: exa`, and `EXA_API_KEY=wcr-dummy`, and with
  the built-in web tools already registered (import `tools.web_tools`), run
  plugin discovery through the plugin manager. Assert that the registry's
  `web_search` and `web_extract` handlers are the plugin's, that
  `registry.is_toolset_available("web")` is True, that dispatching
  `web_search`, `web_extract` with a normal URL, and `web_extract` with a
  `large` URL returns the three constants (the async path included), and
  that three log lines are written. Repeat with the plugin not enabled:
  the built-in handlers remain. Each half starts from a clean state: snapshot
  and restore the `web_search` and `web_extract` registry entries around the
  half, and run discovery with `discover_plugins(force=True)`
  (`hermes_cli/plugins.py:1395`), because the manager is a process singleton
  (`plugins.py:1384-1392`) that otherwise skips rediscovery. Why: an unloaded, gated, or sync-broken
  plugin makes every native case unjudgeable.

## Implementation order

1. Implement after WR-C1 is implemented.
2. Add the constants, the plugin, and both tests.
3. Run the native checks.

## Verification procedure

1. Baseline before change: the target list in the output-copy spec,
   "Implementation order and verification", Step 2 (owner of the list),
   run through `scripts/run_tests.sh`.
2. Run both new tests with the single-test syntax.
3. Run the step-1 files again; no new failure is allowed.

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. Implementation requires explicit user instruction.

## Test file layout

```python
# tests/tui/test_web_clipboard_receipt.py — 2 module-level test functions (WCR-1)
# plus the payload constants and their size assertions
# Total: 2 tests
```
