# hermes-agent project rules

## Testing

- Never run `python -m pytest tests/tui/` (full suite). Always times out (16+ min / 2900+ tests). No exceptions.
- Run only targeted test files relevant to changed modules. Examples:
  - Changed `drawbraille_overlay.py` → `test_anim_overlay.py`, `test_drawille_v2.py`
  - Changed `tool_blocks/` → `test_tool_blocks.py`, `test_tool_panel.py`, `test_invariants.py`
  - Changed `tool_panel/` → `test_tool_panel.py`, `test_density_resolver.py`, `test_invariants.py`
  - Changed `body_renderers/` → `test_tool_body_renderer_regression.py`, `test_renderer_registry_streaming.py`, `test_invariants.py`
  - Changed `body_renderers/browser_navigate*.py` → `test_br_navigate_renderer.py`, `test_br_nav_title_size.py`
  - Changed `body_renderers/browser_console*.py` → `test_br_console_renderer.py`
  - Changed `body_renderers/browser_snapshot*.py` → `test_br_snapshot_renderer.py`
  - Changed `services/tools.py` / `services/plan_sync.py` / `services/feedback.py` → `test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`, `test_invariants.py`
  - Changed `anim_engines/` → `test_anim_engines_new.py`, `test_animation.py`, `test_anim_orchestrator.py`
  - Changed `inline_media.py` / `image_bar.py` / `AttachmentBar` → `test_image_bar.py`, `test_image_bar_visual.py`, `test_image_bar_interactive.py`, `test_inline_image_bar_lifecycle.py`, `test_attachment_bar_unified.py`, `test_inline_media.py`
  - Changed `kb/` / keybindings → `test_kb_layout_parity.py`
  - Changed `agent/rich_output.py` → `test_markdown_typography.py` (typography & bullet rendering)
  - Changed `app.py` → `test_app.py` if it exists, NOT the whole suite
- If no test file exists yet, import-check only: `python3 -c "from hermes_cli.tui.xxx import Foo; print('OK')"`
- Single test to verify individual fix: `pytest path/to/test.py::TestClass::test_name`
- If full suite is truly needed: `timeout=1200000` minimum, `run_in_background=true`.

## Concept docs (multiple — do not assume `concept.md` is the only one)

The owner of the concept-doc list is the "Concept docs" table in `AGENTS.md`. Read it and the matching doc before working on a surface. Add new docs there, not here. Locally added: `docs/prompt-manager-concept.md` (DRAFT, product direction only), `docs/motion-concept.md` (DRAFT, version in the `AGENTS.md` row; animation frame; read before touching `anim_engines/`, `drawbraille_overlay.py`, `character_pacer.py`, `tte_runner.py`, `services/motion.py`, or chrome animations).

Audits, specs, and reviews must cite the **specific** concept doc whose clause is in play — quote the file, not a frame name.

## Tool call system

`docs/concept.md` is the canonical concept note for the tool call system (3-axis frame: PHASE × KIND × DENSITY, plus surrounding surfaces — PHASE transitions, placement stability, independent tool blocks, feedback contract, error recovery, hint pipeline, user overrides).

- Always read `docs/concept.md` before working on `tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`, or the renderer registry.
- Use the frame's vocabulary in specs and reviews ("which axis does this touch?", "is this a vocabulary or a resolver change?").
- Feel free to suggest updates/improvements to `docs/concept.md` as you work — when implementation drifts from the doc, when a new surface needs naming, or when the frame stops fitting cleanly. Flag drift to the user; don't edit silently.

### Concept doc changes (freeze lifted 2026-05-11; `docs/concept.md` is v3.12)

- Allowed without approval: typo fixes, broken cross-references, factual corrections, changelog entries.
- New clauses, contract surfaces, axis values, or a version bump **require explicit user approval** before any writing begins. Redirect requests to `specs/archive/tool_block_convergence_plan.md`.

### Tool block subsystem — definition of done

The subsystem is **done** (stop auditing, ship, only re-open under criterion (3) failure or an intentional version bump) when **all four** hold simultaneously for **14 consecutive days**:

1. **Invariant gates green.** `tests/tui/test_invariants.py` is the authoritative gate list; new gates are added there, not enumerated in this rule. The file must pass on every PR touching the six owner paths (`tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`).
2. **Concept doc unchanged.** `docs/concept.md` has had no edits other than typo fixes and changelog entries.
3. **Targeted tests green on every PR.** No skipped or xfail-tagged tests on the owner paths' targeted-test list (see Testing section above).
4. **Audit produces ≤3 MED, 0 HIGH** against the current concept.

When all four hold, the convergence plan (`specs/archive/tool_block_convergence_plan.md`) is closed. Re-open only when (3) fails or the concept is intentionally bumped to v3.7. This definition exists because "0 issues / 10/10" from a fresh reviewer is non-convergent — fresh reviewers always find something against a 1087-line doc; the four-criterion gate is the operational stop signal.

## UX audit freeze

As of April 28, 2026, UX audit Specs A, B, C, D, E, and F are all
`IMPLEMENTED`. All soft freezes are lifted. The concept doc freeze lifted
on 2026-05-11.

Concept doc changes follow the approval rule above, regardless of UX audit status.

## Specs

The owner of the spec rules is the "Specs" section of `AGENTS.md`: template path, location, status lifecycle, review loop, split criteria, and issue-section quality. Read it before writing or reviewing a spec. Add new spec rules there, not here.

## Skill and memory hygiene

Before working on TUI code, read `skills/tui-development/SKILL.md` and the reference files it cites.

After every implementation that touches TUI code, update the tui-development skill files **before** closing the task:

- `skills/tui-development/SKILL.md` is the canonical source to edit. Add a
  dated changelog entry for new APIs, changed behavior, gotchas, and test patterns.
  `~/.agents/skills/tui-development` links to the repo directory. The paths
  under `~/.claude`, `~/.codex`, and `~/.hermes` link through `~/.agents`.
  Do not copy between these paths. `~/.agents/bin/agents-links` owns the
  link table. Run `~/.agents/bin/agents-links check` to find drift.
  Cloud sessions use the repo directory directly.
- Any relevant reference files inside that skill dir (e.g. `reference_textual_impl_gotchas.md`, `reference_tui_facts.md`) — append new gotchas or API notes discovered during the work.
- Memory files (`~/.claude/projects/.../memory/`) — **do not** write a `project_spec_*.md` entry for an implemented spec (they become stale noise and are deleted during housekeeping). Only write a memory file if the work surfaced a non-obvious gotcha or a reusable pattern that future sessions genuinely need (e.g. a new mocking technique, a Textual API surprise, a non-obvious invariant exemption). Write a `feedback_*.md` for behavioral rules and `reference_*.md` for architecture facts.

What counts as "relevant stuff and valuable insights": new module-level constants/maps, changed dispatch logic, read-only property surprises, Rich/Textual API quirks, test patterns that required non-obvious workarounds.

## Exception handling

- **Never silently swallow exceptions.** Every `except` block must do exactly one of:
  1. Re-raise (`raise` or `raise ... from exc`) — let it crash
  2. Log with full traceback (`_log.exception(...)` or `_log.warning(..., exc_info=True)`) — scream loudly
  3. Have an explicit comment explaining why swallowing is correct (e.g. `# NoMatches is expected during startup before widget mounts`)

- `except Exception: pass` is **always wrong**. `except SomeNarrowType: pass` is OK only when that type is the *only* expected failure mode and swallowing is genuinely correct (e.g. `except NoMatches: pass` on a best-effort DOM query).

- `@work(thread=True)` bodies must wrap their top-level logic in a try/except that logs — worker exceptions are invisible to the event loop by default.

- "See log for details" in a user-facing message is a contract. If you write it, the `except` block above it **must** call `_log.exception(...)`.

- Every module that can raise must have `import logging; _log = logging.getLogger(__name__)` at the top. No module-level logger = no right to swallow exceptions.

- Use the right severity:
  - `_log.exception(msg)` — unexpected error; preserves full traceback automatically
  - `_log.error(msg, exc_info=True)` — same when you want custom message formatting
  - `_log.warning(msg, ...)` — expected-but-recoverable failure that leaves state inconsistent
  - `_log.debug(msg, ...)` — teardown/best-effort failure where partial failure is fine

---

### TUI specs & invariants (Spec 38 procedural fix)

- TUI specs must verify `tests/tui/test_invariants.py` is green before merge.
- Do not bypass CI invariant checks or local pre-push hooks (no `--no-verify`, no force-merge over RED CI).
- Every hygiene/gate-widening spec must list every site the widened gate newly flags **and either migrate or `il-*-exempt`-tag all of them in the same commit** (cite: `feedback_hygiene_pass_silent_deletions.md`).

---

### Static-analysis discipline (reactive-fix prevention)

The AUD4 audit surfaced a recurring failure mode: code added to satisfy a spec/contract but never wired in. Examples: `_format_hint` defined with zero callers, `_renderer_output_raw` read but never assigned, `QueueFull` handler unreachable because `call_soon_threadsafe(put_nowait, ...)` schedules the put inside the loop. These are all statically detectable.

**1. `ruff` is mandatory.** Run `ruff check --select=F841,F821,F811 hermes_cli/tui/` before commit. The invariant gate `test_ruff_f841_f821_baseline` pins the count — your PR must not increase it. Fix or exempt; don't grow the baseline.

**2. Banned thread-safety footgun.** Never write `loop.call_soon_threadsafe(queue.put_nowait, ...)` or `loop.call_soon_threadsafe(queue.put, ...)`. The `QueueFull` raises *inside* the loop, not in the calling worker — the `except` block is unreachable. Use `asyncio.run_coroutine_threadsafe(queue.put(...), loop)` if you need to surface the exception, or wrap in a `_put_or_drop` callable that handles `QueueFull` inside the scheduled work. Gate: `test_call_soon_threadsafe_put_banned`.

**3. `getattr(obj, "_name", ...)` literal-read gate.** Any `getattr` with a string-literal private attribute name must have a writer somewhere in `hermes_cli/tui/`. Pinned at baseline ≤ 48. Gate: `test_getattr_literal_name_has_writer_baseline`. New `getattr` reads with no writer = fail.

**4. Regression tests for every HIGH fix.** Every HIGH-severity audit fix must include a test named `test_regression_<issue_id>_<one_phrase>` (e.g. `test_regression_h_ic_1_paste_lock_holds_across_async_yield`). The test must fail against the pre-fix state and pass after. Test name carries the issue ID so it stays grep-able and is hard to silently delete. This blocks the "fixed twice and regressed" pattern (paste-lock = H-IC-1 fixed in AUD3, regressed to H-CMP-1 in AUD4 because no pinning test).

**5. Dead-code sweep.** Run `vulture hermes_cli/tui/ --min-confidence 80` as a manual check before declaring a spec IMPLEMENTED. Not gated (too many false positives for inheritance), but high-confidence hits should be triaged.
