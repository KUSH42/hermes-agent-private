# Native tools — Clipboard backend consolidation

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, CLIPBOARD_WRITE,
CLIPBOARD_READ, NT-I2, NT-I6, NT-I7; NT-F3
**Addresses:** NT-C; duplicate Linux probes; clipboard timeout and fallback
**Test file:** `tests/native_tools/test_clipboard.py` (proposed)
**Estimated tests:** 6

## Summary

Share Linux clipboard probes while retaining existing text, image, and
terminal-write behavior.

## Scope and owners

Migrate Linux native availability and execution through the registry. Keep
`osc52.py` as the protocol owner and preserve macOS, Windows, and WSL dispatch.
Depend on registry. No candidate spec may bypass these owners when copying a
selection.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-C — Clipboard backend consolidation

### Problem

`hermes_cli/services/clipboard.py:122` reads text through xclip/wl-paste.
`hermes_cli/clipboard.py:331` and `:451` probe image types separately.
`hermes_cli/tui/osc52.py:51` owns bounded terminal writes and CopyResult. The
concept proposes a success flag, which must not discard existing byte-count
metadata.

### Fix

Replace Linux native probe and subprocess duplication with registry backend
calls at these existing owners. Keep service return types at their public
boundaries. Adapt registry success/failure to CopyResult without losing
bytes_input, bytes_written, or truncation metadata. OSC 52 stays in its
serialized terminal writer path. Keep the caller's existing preferred write
path; when an attempted native write fails, allow the existing OSC 52 fallback.
Do not introduce OSC 52 terminal reads. A missing read backend returns the
current public unavailable result.

Use separate requests for text read and image MIME negotiation. Preserve the
current Linux image MIME preference, conversion owner, and PNG validation. Never
write clipboard bytes to logs or bench reports. Only publish a destination image
after a successful read and existing validation; remove this operation's
temporary file on failure. Registry timeouts and caps bound native reads; a
timeout falls through to the next supported backend. Keep all native work off
the Textual loop. Keep platform dispatch outside the Linux registry migration.
Document the existing CLI copy call sites during implementation before routing
them; do not edit messaging gateway paths.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Native copy succeeds | Return existing success metadata; do not emit duplicate OSC 52. |
| xclip hangs | Terminate child; try next existing path, then OSC 52 where supported. |
| No read backend | Return existing unavailable result; do not claim empty clipboard text. |
| Image conversion or validation fails | Keep destination unchanged; return failure. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-C-AC1:** With fake X11 and Wayland executors, invoke ClipboardService and
  save_clipboard_image. Assert shared Linux probes, preserved MIME order, no
  partial image, and unchanged public return types. Any clipboard payload in
  logs fails. Verify existing clipboard tests and save metadata-only traces.
  Evidence: `specs/native-tools-verification/clipboard/`.
- **NT-C-AC2:** With a hanging xclip, invoke the real copy entry point and
  observe the existing serialized OSC 52 writer. Assert timeout, child cleanup,
  one fallback write, and exact CopyResult counts. Verify targeted clipboard
  tests and a real PTY check; record OS, terminal type, and dimensions.
  Evidence: `specs/native-tools-verification/clipboard/`.
- **NT-C-AC3:** With macOS, Windows, WSL, and missing-read fixtures, invoke the
  public clipboard methods. Assert platform behavior and unavailable-read
  outcomes remain unchanged. Verify platform-mocked tests; keep physical
  clipboard checks unverified on platforms not exercised. Evidence:
  `specs/native-tools-verification/clipboard/`.

### Tests (6)

The proposed test file exercises public adapters and consumer entry points.

- `test_linux_clipboard_probes_share_host_registry` — Text and image consumers
  share Linux availability results.
- `test_xclip_timeout_falls_back_to_osc52` — A hung X server cannot block copy
  indefinitely.
- `test_image_read_never_uses_osc52_as_reader` — A write-only terminal protocol
  cannot fabricate clipboard reads.
- `test_unavailable_clipboard_preserves_failure_result` — Missing clipboard
  access is reported rather than empty success.
- `test_native_migration_keeps_platform_dispatch` — macOS, Windows, and WSL
  paths preserve existing behavior.
- `test_copy_result_preserves_byte_counts` — Truncated terminal writes retain
  honest CopyResult metadata.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-C-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_clipboard.py` plus the criterion procedure | `specs/native-tools-verification/clipboard/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-C-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_clipboard.py` plus the criterion procedure | `specs/native-tools-verification/clipboard/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-C-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_clipboard.py` plus the criterion procedure | `specs/native-tools-verification/clipboard/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

Run the existing targeted regression checks with the same source revision:

```bash
scripts/run_tests.sh tests/test_clipboard_service.py tests/tools/test_clipboard.py tests/tui/test_clipboard.py tests/tui/test_clipboard_integration.py tests/tui/test_clipboard_service_timer_cleanup.py
```

## Rollout and recovery

Enable shared Linux probes first, then migrate one text/image execution path at
a time. Stop on changed clipboard contents or incorrect success reporting.
Recover with the existing platform service paths; preserve the previous
destination image until the replacement validates.

## Open decisions

Confirm which public clipboard caller owns native-first versus OSC52-first
policy. Resolve the success-flag versus CopyResult adaptation before approval.
No new clipboard-read protocol is proposed.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 6 proposed cases in `tests/native_tools/test_clipboard.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.