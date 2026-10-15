# Re-highlighting Historical Code Blocks on Skin Change

Date: 2026-04-13
Repo: /home/xush/.hermes/hermes-agent
Status: implementation note

## Review Findings

1. The earlier note treated `FLUSHED` blocks as if they might later call `complete()`. That is incorrect in the live code. `StreamingCodeBlock.flush()` transitions `STREAMING -> FLUSHED` permanently, so a skin-change API cannot rely on a later finalization pass.
2. The earlier note did not pin whether re-highlighting should reuse the originally resolved lexer or re-run language detection on every skin change. Re-detecting could change the language classification for the same historical block, which would be a behavioral change unrelated to theming.
3. The earlier tests were too vague about how to prove a completed block was actually re-rendered rather than merely having its cached theme field updated.

## Problem

When a new TUI skin is applied, only code blocks created after the skin change use the new syntax theme. Existing completed code blocks keep the `rich.Syntax` renderable generated during their original `complete()` call.

Current behavior split:
- `HermesApp.apply_skin()` updates CSS/theme state and widget caches.
- `ResponseFlowEngine.refresh_skin()` updates theme state for future code blocks only.
- `StreamingCodeBlock.complete()` renders `Syntax(...)` once and does not re-render on later skin changes.

## Goal

Applying a new skin should re-highlight already mounted historical code blocks in place, without remounting them and without changing scroll position.

## Scope

In scope:
- Historical `StreamingCodeBlock` widgets in `COMPLETE` state.
- Safe theme-state updates for `STREAMING` and `FLUSHED` blocks.
- Blocks created from fenced, indented, and source-like code paths.
- Newly created blocks must continue to use the newly applied theme.

Out of scope:
- Reprocessing prose markdown.
- Re-rendering tool blocks.
- Reconstructing blocks from conversation history.
- Any DOM remount/reorder of message content.
- Retheming already-flushed partial blocks unless we explicitly choose to add a plain-text rerender path later.

## Design

### 1. Persist canonical code-block state on the widget

`StreamingCodeBlock` should retain enough theme-independent state to re-render itself later:
- full plain code text, from the widget's canonical stored code lines
- requested language (`self._lang`)
- resolved lexer name used for the first completed render
- current block state (`STREAMING`, `COMPLETE`, `FLUSHED`)
- current pygments theme name

Notes:
- The widget already stores `_code_lines`; those remain the canonical source of truth.
- On first completion, the widget should freeze the resolved lexer name it actually used. Skin changes should reuse that frozen lexer instead of re-running `_detect_lang()`.

### 2. Add an explicit skin-refresh API on `StreamingCodeBlock`

Add a method such as:
- `refresh_skin(css_vars: dict[str, str]) -> None`

Behavior by state:
- `COMPLETE`: update the cached theme and rebuild the `Syntax(...)` renderable from the stored plain code, in place.
- `STREAMING`: update the cached theme only. New appended lines should use the new theme for per-line highlighting, and a later `complete()` should finalize with the new theme.
- `FLUSHED`: update the cached theme only. Do not attempt to re-render for this change.

Important details:
- Re-render must respect the existing collapsed state and footer state.
- Re-render must not remount the widget.
- Re-render must preserve the canonical copy text.

### 3. Keep lexer resolution stable

The first completed render should resolve and store the effective lexer name once:
- use `self._lang` if explicitly provided
- otherwise detect via `_detect_lang(code)`
- store the result on the widget, for example as `_resolved_lang`

Later skin changes should reuse `_resolved_lang`.

Rationale:
- Theme change should not also mutate language classification.
- This makes the refresh path deterministic and easy to test.

### 4. Fan out from `HermesApp.apply_skin()`

After theme manager application and existing cache invalidation, `HermesApp.apply_skin()` should walk mounted `StreamingCodeBlock` widgets and call their refresh API.

Rationale:
- `HermesApp.apply_skin()` is already the central runtime skin-change entry point.
- It avoids coupling `ResponseFlowEngine` to historical widgets it no longer owns.
- It updates both historical completed blocks and any still-mounted blocks outside the active response-engine path.

## Invariants

- No widget remounting.
- No message reorder.
- No scroll jump caused by the re-highlight pass.
- Footer controls remain intact.
- Collapsed blocks stay collapsed.
- Copy text stays identical before and after the skin change.
- Existing future-block behavior remains unchanged.

## Tests

Add or adjust TUI tests to cover:

1. Completed block re-highlights on skin change.
- Create a completed `StreamingCodeBlock` under theme A.
- Record the widget's resolved lexer, cached theme, and a signal that finalized rendering happened.
- Apply theme B.
- Assert cached theme changed, resolved lexer stayed the same, and the completed-render path ran again without changing `copy_content()`.

2. New blocks use the new theme.
- Apply a new skin.
- Create a later block.
- Assert completion uses the updated theme.

3. Streaming blocks update safely.
- Create a block in `STREAMING` state.
- Apply a new skin.
- Assert no crash, state remains `STREAMING`, and subsequent appended lines/final completion use the new cached theme.

4. Flushed blocks do not regress.
- Create a block, call `flush()`, then apply a new skin.
- Assert no crash, state remains `FLUSHED`, and copy text is unchanged.

## Notes

This is intentionally a narrow fix. The right abstraction is widget-local re-rendering of canonical code text, not global message reconstruction.
