# Terminal/bash tool audit — 2026-05-20

**Scope:** `tools/terminal_tool.py` (the only registered shell tool;
`bash` is a TUI service / label mapping, not a separate tool).
Triggered by ECO-1/ECO-2 review of `execute_code`; auditing for the
same issue classes.

**Base:** `feat/textual-migration` HEAD post-ECO-2 (commit `8a828c5bf`).

---

## Findings

| ID | Sev | Surface | Summary |
|---|---|---|---|
| TERM-1 | HIGH | cli.py | Non-local backends (docker/ssh/modal/singularity) — `_use_streaming` is False, no completion-blob fallback for terminal → TUI body empty for ALL non-local terminal calls. Same regression class ECO-1 closed for execute_code. |
| TERM-2 | HIGH | tools/terminal_tool.py + tools/code_execution_tool.py + tools/environments/local.py | TUI live stream shows raw output (no ANSI strip, no `redact_sensitive_text`). LLM sees the redacted/stripped version. Secrets leak to the TUI body that the LLM never sees. Affects BOTH `terminal` AND `execute_code` (ECO-2 introduced the gap on the execute_code side). Security/privacy. |
| TERM-3 | MED | tools/terminal_tool.py + tools/environments/local.py | Status markers — timeout (`Command timed out after Ns`), interrupted (`[Command interrupted]`), truncation notice — appended to the JSON blob's `output` but never streamed live. TUI body misses them. Same gap ECO-2-C closed for execute_code. |
| TERM-4 | MED | tools/terminal_tool.py | Retry loop (lines 2047–2074) re-runs `env.execute_streaming` after a transient error. First attempt's lines already streamed to TUI; retry streams them again. Duplicate body. |
| TERM-5 | LOW | tools/terminal_tool.py:2113 | Bare `except Exception: pass` swallowing `transform_terminal_output` hook errors. Project-rule violation. |
| TERM-6 | LOW | tools/terminal_tool.py:2098–2113 | `transform_terminal_output` plugin output replacement (lines 2098–2113) runs AFTER live streaming, so plugin transforms don't reach the TUI body. Same direction as TERM-2 but for non-security transforms. |
| TERM-7 | LOW | tools/terminal_tool.py (background path) | Background terminal — no live stream, by design. `notify_on_complete` is async event, not body content. Worth documenting as a known UX limit. |
| TERM-8 | (note) | tools/terminal_tool.py (registration) | Concurrent-batch ContextVar collision — single-slot `_streaming_line_callback` means two parallel terminal calls in the same batch route both subprocesses to the last block. Pre-existing; already documented in ECO-2 Non-goal #7. No new spec needed. |

---

## Proposed specs (DRAFTs to follow)

| Spec | Addresses | Files touched |
|---|---|---|
| TERM-LIVE | TERM-1 | cli.py only (1 file, ~15 lines) |
| TERM-STREAM-SAFE | TERM-2 | tools/terminal_tool.py + tools/code_execution_tool.py + tools/environments/local.py (3 files; security-critical; covers both terminal and execute_code) |
| TERM-MARKERS | TERM-3 | tools/terminal_tool.py + tools/environments/local.py (2 files) |
| TERM-RETRY | TERM-4 + TERM-5 + TERM-6 | tools/terminal_tool.py only (small) |

TERM-7 + TERM-8 documented as Non-goals in the specs above; no
dedicated spec.

---

## Priority

1. **TERM-STREAM-SAFE first.** It's security-relevant and affects
   both tools post-ECO-2. The longer it sits, the more session
   recordings / screen-shares could leak secrets that the LLM-bound
   JSON correctly redacts.
2. **TERM-LIVE second.** User-visible regression on every non-local
   terminal call; affects anyone running with docker/ssh/modal
   backends.
3. **TERM-MARKERS third.** UX completeness; matches what ECO-2-C did
   for execute_code.
4. **TERM-RETRY last.** Annoying but rare (transient errors are
   uncommon); bundle with the small hygiene fixes.

---

## Coverage cross-check

The pre-existing test files most exposed to these changes:
- `tests/tui/test_execute_code_live_stream.py` (ECO-2 tests)
- `tests/tui/test_execute_code_output_render.py` (ECO-1 tests)
- `tests/tui/test_invariants.py`

No existing terminal-stream tests assert un-redacted live output —
fixing TERM-2 will not break green tests.
