# Decoded read-file body verification

RFB-1 implementation and AC1–AC11 pass on 2026-10-16. The source base is
`99d80d78f1d` plus the read-file changes committed with this report. The
[owning spec](../2026-10-16-read-file-body-spec.md) owns the requirements.

## Automated evidence

The environment is Linux with Python 3.11.13. The canonical wrapper uses four
workers, UTC, and its credential filters. Run the final mapped check with:

```bash
scripts/run_tests.sh tests/tui/test_read_file_body.py \
  tests/tui/test_tool_body_renderer_regression.py \
  tests/tui/test_renderer_registry_streaming.py \
  tests/tui/test_invariants.py \
  tests/tui/test_tool_call_state_machine.py \
  tests/tui/test_tool_call_lifecycle_regression.py
```

The mapped baseline passed 430 tests in 17.11 seconds with one warning. The
first baseline stopped at the user's request after 273 passes; that partial
run is not a passing baseline. The pre-fix mounted HAR regression failed in
all four archive/display combinations. The final command passed 462 tests
in 22.92 seconds with one warning, zero skips, and zero xfails.

Both baseline and final runs report an unawaited
`ToolRenderingService._discard_generation.<locals>.remove_generation`
coroutine in `TestWriteFallbacks::test_write_file_start_without_gen_creates_write_block`.
This warning remains outside RFB-1.

| Criteria | Passing evidence |
| --- | --- |
| AC1 | Four mounted HAR cases use real service start and CLI completion; header KIND stays JSON. |
| AC2 | Two archive-mode cases preserve literal source text and the trailing newline. |
| AC3 | Empty content keeps the empty message at DEFAULT and HERO. |
| AC4 | Eleven envelope cases preserve success, error, and fallback recognition. |
| AC5 | Four other tool names, including an MCP name, decline this renderer. |
| AC6 | Both archive modes cycle every density; DEFAULT keeps the decoded head and exact omission count. |
| AC7 | Completion replaces early stream lines and rejects a late chunk. |
| AC8 | JSON and TEXT overrides use the original envelope; revert restores decoded content. Missing-envelope previews keep their fallback. |
| AC9 | Both archive modes retain the original envelope. Body copy decodes without archives; archive snapshot, copy, and export keep producer bytes. Terminal archive cases also check bytes from actual capture. |
| AC10 | Accepted, capacity-refused, and already-paged cases keep the bounded widget or existing fallback. |

The first mapped post-change run found an ILMCP-1 exemption failure, with
459 passes. The exact-name contract needs the documented exemption because
MCP results have no built-in read envelope contract. Its exact test passes.
Focused node-ID runs also pass for empty content, density, overrides, copy,
and export. Later mapped runs supersede the intermediate results. The final
log is `/tmp/rfb-verified-final.log`; the durable results are recorded here.

The whole default suite is not run because project instructions require
mapped Textual checks and prohibit the whole TUI directory. No test framework
or dependency is added.

## Physical terminal evidence

Run the standalone matrix from the repository root:

```bash
venv/bin/python specs/read-file-body-verification/run_terminal_matrix.py
```

The matrix starts the supported `HermesApp`, echoes a synthetic user message,
starts an agent turn, waits for the start panel to mount, and calls the real
CLI completion callback from the worker. Producer dispatch and archive capture
remain active. The probe makes no model or network request. Each run uses a
temporary session database, then closes the test tmux session.

All 16 combinations pass: 80×24 and 160×48; archive on/off; normal/verbose;
default/expanded. The terminal is `xterm-256color` in tmux 3.4 on Linux
6.8.0-146-generic, with built-in skin defaults and reduced motion.
[Environment metadata](environment.json) records the environment and source
base. Each case has a matching `.json` assertion record and `.ansi` terminal
capture. Filenames encode size, archive, verbose, and expanded flags.

Every capture contains lines 150–152 once, with actual line breaks, one
source prefix, no outer content wrapper, and no transport newline escapes.
Archive cases also read the bound entry's stored result source and compare
it with the original producer envelope. This passes AC11.

Earlier harness attempts are rejected as acceptance evidence. Direct UI
calls bypassed producer capture. A later attempt assumed a `None` archive
attempt key instead of the bound view's `archive_entry_id`. Incomplete turn
startup also produced blank or duplicate bodies. The final harness uses
user-message and agent-turn startup and waits for the mounted start panel.
These rejected runs do not establish a production defect or passing behavior.
The original reported HAR and completion before initial panel mounting are
not tested by this synthetic procedure.

## Completion checks and limits

`git diff --check` and `~/.agents/bin/agents-links check` pass.
The TUI development skill records the decoder, local payload, empty clamp,
override source, slot registration, and terminal harness details.

Existing handlers with only a `pass` body remain unchanged: 15 in
`services/tools.py`, 21 in `tool_panel/_actions.py`, and one in
`body_renderers/__init__.py`. Their existing comments state fallback reasons.
The new renderer adds no error handler. This task changes no dependency,
archive schema, deployment, or durable source data. Recovery remains the
owning spec's renderer, registration, and envelope-handoff rollback.

Memory updates are skipped: the reusable details belong to the TUI skill,
and the remaining facts are in source, this evidence, or Git history. No
lasting user correction, external constraint, or new preference requires a
memory entry. Unrelated concurrent changes remain outside this commit.
