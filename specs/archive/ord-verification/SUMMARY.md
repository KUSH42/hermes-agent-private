# ORD verification

ORD-2, ORD-3, ORD-5, and ORD-6 are implemented at `84f64d00fc5`. All scoped acceptance gates pass.
The detailed report is `../hermes-agent/docs/reports/2026-10-15-tool-mount-order.md`.

- Baseline: 555 passed in eleven targeted files, plus 6 store cases.
- First verification: 606 passed, one intermittent ownership failure.
- Both isolated retries of the failed test pass.
- The synchronized race regression fails before the lock and passes afterward.
- User-authorized final verification: 608 passed, zero failures or skips,
  one pre-existing RuntimeWarning. See `ord-verification-final.log`.
- Ruff: five baseline diagnostics, five final diagnostics, no added diagnostics
  under F821/F841/F811. New ORD tests also pass F401.
- Terminal: 69 captures with the write_file header preserve both earlier
  paragraphs. Sampling: 100 ms; arguments: 22,871 bytes; tmux-256color, 160x48,
  Linux 6.8.0-146-generic, x86_64, glibc 2.39. See `terminal-result.json` and
  `../tui-e2e-harness/evidence/ord-3/20261015T054718Z/`.
- SLI anchor/reload integration passes in `tests/tui/test_tool_mount_order.py`.

The whole TUI suite is prohibited and does not run. The repository-wide suite
is outside this TUI change. File execution after approval and a real model
request are unverified; ORD's terminal gate checks argument-generation order.
SLI's separate blocked-call terminal check remains pending.

Hygiene: the TUI skill source and mirror are updated, including source-only
notes from preceding work. Project memory and its required indexes are updated.
The pre-commit maintenance check needs no second entry. No reusable user
correction, new preference, or new external reference requires another memory.
The workstream is not archived because the archive-only follow-up is unwritten.
Existing edits in the outer workspace handover, SLI evidence/spec, and project
memory remain in the working tree; the ORD spec, runner, and evidence are
committed separately. No unrelated outer-workspace file is staged.
