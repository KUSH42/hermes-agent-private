# TUI — Output History Single Mode Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** partial <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** OHM-1..OHM-4 (remove the `legacy` and `paged` output-history modes)
**Test file:** `tests/tui/test_output_history_single_mode.py`
**Estimated tests:** 8 new; existing mode tests rewritten (OHM-4)
**Supersedes:** in
`/home/xush/.hermes/2026-10-09-output-history-C-navigation-sessions-spec.md`,
the OH-C4 rollback clause (lines 375-466) and the rollout summary at lines
487-492 ("explicit `legacy` and `paged` preserve rollback").

Review log: pass 1 (2026-10-15) found 1 HIGH, 8 MEDIUM, 6 LOW; all applied.
Pass 2 (2026-10-15) found 2 HIGH, 1 MEDIUM, 0 LOW; all applied; none rejected.
Pass 3 (2026-10-15) found 0 HIGH, 2 MEDIUM, 0 LOW; all applied; none rejected.
Pass 4 (2026-10-15) found 0 HIGH, 0 MEDIUM, 1 LOW; all applied; none rejected.
Pass 5 (2026-10-15) found 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED.

Implemented 2026-10-15 at `88586b71624` (hermes-agent). Unit and targeted tests pass; the OHM-1 real-start check in `tui-e2e-harness` is not run, so acceptance is partial. Spec drift: the class is `TranscriptWindowController`, not `HistoryWindowController`. The `{"mode": "invalid"}` case was removed from `test_policy_validation_prevents_unbounded_configuration`, because `mode` is no longer a limit.

---

## Summary

The user decided on 2026-10-15 to keep one output-history mode, so that one
display path is maintained. This spec removes the `display.output_history.mode`
setting. The archive display (today's `windowed` mode) becomes the only
production display path. Stale `mode` values in user configs are ignored with
a warning and do not reset other limits. The code behind the old non-archive
path stays until a follow-up spec deletes it; until then, tests reach it
through one test-only helper (OHM-4). After this spec, an archive store that
cannot open leaves the existing storage error and Retry action as the only
recovery; no mode switch remains.

---

## OHM-1 — Remove the `mode` setting

### Problem

`display.output_history.mode` accepts three values
(`hermes_cli/tui/transcript/policy.py:9-10`):

| Mode | Archive capture | Reader-follow paging | Code difference |
|---|---|---|---|
| `windowed` (default) | yes | yes | — |
| `paged` | yes | no; only Earlier/Later controls | one check, `transcript/window.py:1398` |
| `legacy` | no; prose goes through `_output_queue`, `LiveLineWidget`, `MessagePanel._prose_blocks` | no | `TranscriptService.enabled` is False |

Readers of the setting:

| Site | Use |
|---|---|
| `transcript/policy.py:9-10` | `DEFAULT_MODE`, `MODES` |
| `transcript/policy.py:41` | field `mode: str = DEFAULT_MODE` |
| `transcript/policy.py:44` | positive-int check skips `mode` |
| `transcript/policy.py:46-47` | `mode not in MODES` check |
| `transcript/policy.py:127-128` | `config_defaults()` copies the field into `hermes_cli/config.py:1052` |
| `services/transcript.py:19` | imports `DEFAULT_MODE` |
| `services/transcript.py:187-188` | `self.mode`, `self.enabled` |
| `services/transcript.py:562-567` | preflight fallback resets `mode` and `enabled` |
| `transcript/window.py:1398` | `paged` check (OHM-2) |
| `cli.py:7320` | docstring "before paged-mode producers can start" |

`from_config` (`policy.py:111-125`) rejects the whole dictionary on any
unknown key and falls back to all defaults. Deleting the field without care
would reset every limit for users whose config file holds `mode`.

### Fix

1. `transcript/policy.py`: delete `DEFAULT_MODE` and `MODES` (lines 9-10), the
   `mode` field (line 41), the `if key != "mode"` filter (line 44; the
   comprehension becomes `for value in vars(self).values()`), and the
   `mode not in MODES` check (lines 46-47).
2. `from_config`: insert after line 115 (the non-dict wrap) and before line 116
   (`invalid = ...`), so `values` is always a dict here:

   ```python
   values = dict(values)
   removed = values.pop("mode", None)
   if removed not in (None, "windowed"):
       (logger or logging.getLogger(__name__)).warning(
           "display.output_history.mode=%r was removed; the archive display is the only mode", removed)
   ```

   `mode: windowed` is accepted silently, because earlier default configs
   wrote it.
3. `services/transcript.py`: remove `DEFAULT_MODE` from the import at line 19.
   Delete `self.mode` (line 187) and set `self.enabled = True` (line 188) with
   the comment
   `# Always True in production; OHM-4's test helper may set False. The follow-up spec removes it.`
   Delete lines 562-563 (the `mode`/`enabled` reset) and the now unreachable
   `if not self.enabled:` block at lines 565-567.
4. `cli.py:7320`: change the docstring to
   "Create the resolved CLI session before archive producers can start."
5. Config migration: none. `_config_version` is not bumped and
   `migrate_config` is not changed. A stale `mode: legacy` or `mode: paged`
   stays in the user's file and logs the WARNING once per app start. Reason:
   the key is harmless, and AGENTS.md "Adding Configuration" requires a bump
   only when an existing value must be transformed; nothing is transformed.

### Acceptance criteria

- Fixture: config `{"display": {"output_history": {"mode": "legacy",
  "read_page_bytes": 131072}}}`. Action: build `TranscriptService` through
  `HermesApp(cli=...)`. Result: `enabled is True`, `policy.read_page_bytes ==
  131072`, one WARNING naming `legacy`. Failure: any other value or no
  warning. Verification: unit test.
- Real start: run `hermes` with that config through
  `~/.hermes/tui-e2e-harness/` and a fake server that streams one reply.
  Pass: the history controller is active, the archived reply renders through
  `HistoricalSegment`, and the log holds one WARNING. Earlier/Later controls
  may remain hidden when no unloaded history exists. Record terminal type,
  size, and OS.

### Tests (4)

- `test_ohm_1_policy_has_no_mode_field` — `"mode" not in
  TranscriptPolicy().config_defaults()` and `not hasattr(policy_module,
  "MODES")`. Why: the setting must not reappear in new config files.
- `test_regression_ohm_1_legacy_mode_value_keeps_custom_limits` — the
  acceptance fixture through `from_config`. Why: removing a key must not
  reset a user's limits.
- `test_ohm_1_windowed_mode_value_accepted_silently` — `{"mode":
  "windowed"}` logs nothing. Why: old default configs hold this value.
- `test_ohm_1_empty_output_history_section_does_not_crash` —
  `from_config(None)` returns defaults with the existing warning and no
  exception. Why: YAML `output_history:` with no value yields `None`.

---

## OHM-2 — Remove the `paged` branch in the history window

### Problem

`HistoryWindowController.scroll_changed` (`transcript/window.py:1397-1399`):

```python
if self.closed or self.authored_scroll or self.policy.mode != "windowed":
    return
```

After OHM-1, `self.policy.mode` does not exist.

### Fix

```python
if self.closed or self.authored_scroll:
    return
```

### Tests (1)

- `test_ohm_2_scroll_changed_reads_no_mode` — source assertion:
  `"mode" not in inspect.getsource(HistoryWindowController.scroll_changed)`;
  then, with `cursor=None` and `direction="backward"` (so `_follows_reader()`
  is True, `window.py:655-657`), a scroll calls `_refill_soon` once. Why: the
  source check fails before the change, and the call proves reader-follow runs
  without a mode.

---

## OHM-3 — Documents, memory, and the superseded clauses

### Fix

1. In `/home/xush/.hermes/2026-10-09-output-history-C-navigation-sessions-spec.md`:
   - under the "OH-C4" heading (line 375), add:
     `Superseded 2026-10-15 by spec_output_history_single_mode.md: legacy and paged modes are removed; this rollback no longer exists.`
   - after line 492, add the same sentence.
   - Lines 56 and 290 describe legacy anchor and recap behavior; add
     `(legacy mode removed 2026-10-15)` at the end of each sentence.
   Do not change the status of spec C.
2. Docs:
   - `docs/output-history-a.md:5` and `:13` — remove "explicit rollback modes"
     and "mode names"; state that the archive display is the only mode.
   - `docs/output-history-b.md:4-5` — replace the instruction to set
     `display.output_history.mode` with "The archive display is the only
     output-history mode (`spec_output_history_single_mode.md`, 2026-10-15)."
   - `docs/output-history-c.md:3-6` — replace its opening owner statement with
     "The archive display is the only output-history display.
     `TranscriptPolicy` owns resource limits. `DEFAULT_CONFIG` derives its
     values from that owner." Remove the rollback instruction and the
     `paged` sentence; keep "Mode changes preserve archive and model data" as
     historical evidence only if reworded to past tense.
   - Measured results that name `paged` (for example
     `docs/output-history-b.md:96`) stay as historical evidence.
3. Memory: edit
   `/home/xush/.claude/projects/-home-xush--hermes-hermes-agent/memory/project_output_history_series.md`
   to state that rollback modes were removed on 2026-10-15. The copy under
   `/home/xush/.codex/memories/hermes-agent/` belongs to another tool; leave
   it. `docs/project-memory.md:491` ("C owns default rollout") stays: it
   describes history.
4. `spec_tool_mount_order.md` implementation order item 1 must read "removes
   the `legacy` setting", not "the legacy path".

### Tests (2)

- `test_ohm_3_docs_have_no_mode_instruction` — zero lines in
  `docs/output-history-a.md`, `-b.md`, and `-c.md` contain
  `output_history.mode`. Why: users must not be told to set a removed key.
- `test_ohm_3_config_default_has_no_mode` — `hermes_cli.config.DEFAULT_CONFIG
  ["display"]["output_history"]` has no `mode`. Why: `config.py:1052` copies
  the policy owner.

---

## OHM-4 — Tests that select a mode

### Problem

Tests under `tests/tui/` select a mode in three ways. All break or change
meaning after OHM-1.

1. **Non-archive path through a real app.** These fixtures build `HermesApp`
   with a `MagicMock` cli and `{"mode": "legacy"}`:
   `test_mount_order.py:37`, `test_response_flow.py:39`,
   `test_streaming_integration.py:24`, `test_output_panel.py:22`,
   `test_reasoning_panel.py:19`, `test_session_resume.py:23`,
   `test_browse_minimap.py:51`, `test_browse_minimap_lifecycle.py:25`,
   `test_browse_minimap_render.py:150,190`, `test_browse_nav_markers.py:31`,
   `test_message_panel_order_layout.py:39`, `test_stream_ingress.py:36`,
   `test_transcript_panel_integration.py:1022`,
   `test_transcript_capture.py:357`.
   After OHM-1 these apps run the archive path. Its preflight unpacks
   `cli.preflight_output_history()` (`services/transcript.py:553`), which
   fails on a `MagicMock` and gates input.
2. **`paged` fixtures.** `test_transcript_window.py:23,286`,
   `test_transcript_navigation.py:22`, `test_transcript_replay.py:219`,
   `test_transcript_capture.py:22,303` set `paged`.
   `replace(POLICY, mode=...)` (`test_transcript_window.py:23,286,387`,
   `test_transcript_resources.py:621`) raises `TypeError` once the field is
   gone.
3. **Mode assertions.** `test_transcript_rollout.py:15` imports
   `DEFAULT_MODE` (the whole file fails to collect), and lines 165, 175-176,
   232-235, 250 assert on `mode`. `test_transcript_resources.py:604`
   parametrizes a benchmark over `paged` and `windowed`.

### Fix

1. Add `tests/tui/_non_archive.py`, next to `_mock_factory.py`:

   ```python
   """Test-only route to the non-archive display path until the OHM follow-up deletes it."""
   from unittest.mock import MagicMock

   from hermes_cli.tui.app import HermesApp


   def make_non_archive_app(cli=None) -> HermesApp:
       """HermesApp whose transcript service skips archive capture (OHM-4)."""
       if cli is None:
           cli = MagicMock()
           cli.config = {"display": {}}
       app = HermesApp(cli=cli)
       service = app._svc_transcript
       service.enabled = False
       service.ready = True   # preflight returns early when not enabled (transcript.py:548-549)
       return app
   ```

   `TranscriptService` is built in `HermesApp.__init__` (`app.py:630`) and
   preflight runs at startup (`app.py:1346`), so the override lands before
   any capture. Use this helper only for real-app tests that require the non-archive path.
   Archive tests in these files keep `HermesApp(cli=cli)` and their configured
   preflight result; remove only their mode assignment. In particular,
   `test_output_panel.py::test_windowed_turn_keeps_question_reasoning_and_response_visible`
   keeps archive capture.

   Two group 1 fixtures build stub apps and must keep their existing setup:
   - `test_transcript_capture.py:357`: set `enabled=False` and `ready=True`
     on the service it constructs.
   - `test_stream_ingress.py::make_live`: remove `'mode': 'legacy'` from
     the config dictionary. Immediately after `TranscriptService(app)`, set
     `history.enabled=False` and `history.ready=True`. Preserve `HeldLoop`,
     the `SimpleNamespace` app, and ingress construction.
2. Group 2: remove `mode=` from every `replace(POLICY, ...)` and every
   `{"mode": "paged"}` config. In `test_transcript_window.py`, remove the mode replacements in
   `WindowStore.__init__` (line 23) and the store at line 286. For tests that
   drive only Earlier/Later controls, use a test-scoped `monkeypatch` fixture:
   `monkeypatch.setattr(HistoryWindowController, "scroll_changed", lambda *a, **k: None)`.
   Comment: "these tests drive paging through the Earlier/Later controls only."
   Do not patch `WindowStore` globally. Explicitly exclude
   `test_complete_history_keeps_output_when_user_scrolls`: retain its real
   `scroll_changed` call. Delete line 387's `replace(..., mode="windowed")`;
   it becomes a no-op.
3. Group 3:
   - `test_transcript_rollout.py`: remove the `DEFAULT_MODE` import. Rewrite
     `test_explicit_rollback_preserves_archive_and_model_history` (line 168) as
     `test_removed_mode_values_preserve_archive_and_model_history`: for
     `"paged"` and `"legacy"`, `from_config({"mode": value})` returns a
     policy without `mode`, and both storage owners are unchanged. Rewrite
     `test_default_mode_changes_only_after_complete_rollout` (line 229) to
     assert that `DEFAULT_CONFIG["display"]["output_history"]` has no `mode`.
     Delete the `mode` assertions at lines 165 and 250; keep the other
     assertions on those lines. `make_app(..., mode=...)` (line 20) drops its
     `mode` parameter. Update the module docstring (line 1) to state
     archive-only display, the line 155 test docstring to state input gating
     on archive failure, and the line 229 test docstring to state defaults
     without a mode setting. Remove obsolete explicit-rollback claims.
   - `test_transcript_resources.py`: remove the `mode` parameterization
     (line 604) and signature parameter (line 609). Construct
     `TranscriptStore(db, "synthetic-session", POLICY)` at line 621. Replace
     line 661's mode branch with its scrollbar branch. Set
     `event_contract="Scrollbar frozen range cursor"` at line 753. Remove
     `mode=mode` from the result dictionary (line 751) and `-{mode}` from the
     evidence filename (line 772). The benchmark runs once per remaining
     parameter combination. If the evidence format requires the `mode` key,
     retain the historical label `mode="windowed"`.
4. Run the targeted list below and list every changed test name in the PR.

### Tests (1)

- `test_ohm_4_non_archive_helper_skips_capture` — Pilot with
  `make_non_archive_app()`: one streamed reply lands in `MessagePanel`
  prose logs and `app._svc_transcript.enabled is False` after startup. Why:
  the non-archive tests must still reach the path they test until the
  follow-up deletes it.

---

## Follow-up (separate spec, not started)

[Archive-only display](spec_archive_only_display.md) owns this follow-up.

Delete the non-archive display path: the `enabled` checks (count with
`grep -rnE "enabled is True|enabled is False|history\.enabled|transcript\.enabled|_svc_transcript\.enabled|service\.enabled" hermes_cli/ cli.py`,
excluding `tests/`; record the output in that spec), the ingress
`live_output` and `apply_stream_output` route, `OutputPanel.evict_old_turns`,
and `tests/tui/_non_archive.py` with its callers. `ResponseFlowEngine` stays:
`ArchiveParser` subclasses it (`transcript/parser.py:7`, `128`). Startup output
before the first turn uses `_output_queue` while `capture_started` is False
(`services/io.py:85-88`); the follow-up must keep or replace that route.

---

## Implementation order

1. OHM-4 step 1 — add the helper first, so group 1 tests keep passing while
   the rest changes.
2. OHM-1 — removes the setting.
3. OHM-2 — depends on the removed field.
4. OHM-4 steps 2-3 — test updates.
5. OHM-3 — documents and memory.

Targeted test runs: `test_output_history_single_mode.py`,
`test_transcript_rollout.py`, `test_transcript_resources.py`,
`test_transcript_window.py`, `test_transcript_navigation.py`,
`test_transcript_replay.py`, `test_transcript_capture.py`,
`test_transcript_live.py`, `test_stream_ingress.py`, the group 1 files, and
`test_invariants.py`.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_output_history_single_mode.py

class TestPolicyWithoutMode: ...    # OHM-1, 4 tests
class TestWindowPaging: ...         # OHM-2, 1 test
class TestDocsAndDefaults: ...      # OHM-3, 2 tests
class TestNonArchiveHelper: ...     # OHM-4, 1 test
# Total: 8 tests
```
